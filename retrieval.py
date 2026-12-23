"""Single-upload hybrid retrieval. Index scope includes content and model version."""
from pathlib import Path
from functools import lru_cache
from hashlib import sha256
import json
import os

import numpy as np
import psycopg
from redis import RedisError

ROOT = Path(__file__).parent
MODEL = Path(os.getenv("BGE_DIR", ROOT/".weights"/"bge"))
VERSION = "bge-small-zh-v1.5-int8-v1"


@lru_cache(maxsize=1)
def encoder():
    from tokenizers import Tokenizer
    import onnxruntime as ort
    tokenizer = Tokenizer.from_file(str(MODEL/"tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    session = ort.InferenceSession(str(MODEL/"model_quantized.onnx"),opts,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session


def encode(texts):
    tokenizer, model = encoder()
    batches = []
    for i in range(0,len(texts),16):
        items = tokenizer.encode_batch(texts[i:i+16])
        data = {name:np.asarray([getattr(x,attr) for x in items],dtype=np.int64)
                for name,attr in (("input_ids","ids"),("attention_mask","attention_mask"),
                                 ("token_type_ids","type_ids"))}
        cls = model.run(None,data)[0][:,0,:]
        batches.append(cls/np.maximum(np.linalg.norm(cls,axis=1,keepdims=True),1e-9))
    return np.vstack(batches)


def chunks(rows,text):
    docs = [("media",line,a,b) for a,b,line in rows if line.strip()]
    for line in text.splitlines():
        if line.strip():
            docs.extend(("text",line[i:i+360],None,None) for i in range(0,len(line),360))
    if len(docs)>1500:
        raise ValueError("Too many chunks")
    return docs


def vector(v):
    return json.dumps(v.tolist(),allow_nan=False)


def pg_search(url,corpus,docs,q):
    with psycopg.connect(url,connect_timeout=4) as db:
        db.execute((ROOT/"init.sql").read_text(encoding="utf-8-sig"))
        count = db.execute("SELECT count(*) FROM omni_chunks WHERE corpus=%s",(corpus,)).fetchone()[0]
        if count != len(docs):
            values = encode([d[1] for d in docs])
            with db.cursor() as cur:
                for i,(doc,v) in enumerate(zip(docs,values)):
                    cur.execute("""INSERT INTO omni_chunks VALUES (%s,%s,%s,%s,%s,%s,%s::vector)
                                   ON CONFLICT (corpus,pos) DO NOTHING""",(corpus,i,*doc,vector(v)))
        pairs = db.execute("""SELECT pos, 1-(embedding <=> %s::vector) AS similarity
                            FROM omni_chunks WHERE corpus=%s
                            ORDER BY similarity DESC,pos LIMIT 20""",(vector(q),corpus)).fetchall()
        return pairs, count==len(docs)


def hybrid(rows,text,term,cache,db):
    docs = chunks(rows,text)
    if not docs:
        return dict(term=term,hits=[],references=[],backend="empty")
    corpus = sha256(json.dumps([VERSION,docs],ensure_ascii=False).encode()).hexdigest()
    backend = "pgvector" if db else "numpy"
    key = f"omni:hybrid:v1:{backend}:{corpus}:"+sha256(term.encode()).hexdigest()
    status = "disabled"
    if cache is not None:
        try:
            value = cache.get(key)
            if value:
                return dict(json.loads(value),cache="hit",index_reused=None)
            status = "miss"
        except RedisError:
            status = "unavailable"
    q = encode(["为这个句子生成表示以用于检索相关文章："+term])[0]
    if db:
        pairs,reused = pg_search(db,corpus,docs,q)
    else:
        sim = encode([d[1] for d in docs]) @ q
        pairs,reused = [(int(i),float(sim[i])) for i in np.argsort(-sim)[:20]],False
    norm = lambda t: "".join(t.casefold().split())
    exact = [i for i,d in enumerate(docs) if norm(term) in norm(d[1])]
    # Reciprocal rank fusion. Threshold is a demo setting, not a probability.
    scores = {}
    for ranking in [exact,[i for i,score in pairs if score>=0.55]]:
        for rank,i in enumerate(ranking,1):
            scores[i] = scores.get(i,0)+1/(60+rank)
    hits,refs,matches = [],[],[]
    for i in sorted(scores,key=scores.get,reverse=True):
        source,line,a,b = docs[i]
        target = hits if source=="media" else refs
        if len(target)>=4:
            continue
        target.append([a,b,line] if source=="media" else line)
        matches.append(dict(source=source,index=len(target)-1,exact=i in exact,
                            cosine=round(dict(pairs)[i],4) if i in dict(pairs) else None))
    result = dict(term=term,hits=hits,references=refs,backend=backend,
                  matches=matches,index_reused=reused,chunks=len(docs))
    if cache is not None and status=="miss":
        try:
            cache.setex(key,3600,json.dumps(result))
        except RedisError:
            status = "write_failed"
    return dict(result,cache=status)


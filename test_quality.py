from evaluation.dataset import load
from evaluation.trajectory import inspect, counts
from evaluation.quality import quality
from evaluation.scorer import evidence
from evaluation.runner import prepare


def trace(names):
    rows=[]
    for name in names:
        rows.extend([dict(type="decision",tool=name,allowed=[name],args={}),
                     dict(type="tool",tool=name)])
    return rows+[dict(type="final")]


def test_independent_order_and_dependency():
    spec=dict(tools=["black","silence","overlap"])
    assert inspect(spec,trace(["silence","black","overlap"]))["trajectory"]
    wrong=inspect(spec,trace(["black","overlap","silence"]))
    assert wrong["selection"] and not wrong["order"]
    spec=dict(tools=["transcribe","read_text","search","finish"],keyword="abc")
    events=trace(["read_text","transcribe","search","finish"])
    events[4]["args"]={"term":"ABC"}
    assert inspect(spec,events)["trajectory"]
    events[5]["tool"]="clip"
    assert not inspect(spec,events)["trajectory"]


def test_redundant_and_missing():
    spec=dict(tools=["black","silence"],id="t")
    rows=trace(["black","black","overlap"])
    c=counts(spec,rows)
    assert (c["tp"],c["pred"],c["gold"],c["duplicate"])==(1,3,2,1)
    q=quality([dict(spec=spec,negative=False,events=rows,status="fail",checks={})])
    assert (q["tool_precision"],q["tool_recall"],q["tool_f1"])==(.3333,.5,.4)
    assert q["per_tool"]["silence"]["recall"]==0 and q["argument_accuracy"] is None


def test_repeat_and_negative():
    spec=dict(tools=["black"],id="t")
    rows=[dict(spec=spec,negative=False,events=trace(["black"]),status=s,checks={})
          for s in ("fail","pass")]
    q=quality(rows+[dict(spec=spec,negative=True,status="pass")])
    assert q["pass_at_k"]==1 and q["tool_counts"]["pred"]==2


def test_datasets_and_query_isolation():
    assert len(load(suite="regression"))==30
    assert len(load(suite="challenge"))==70
    full=load()
    assert len(full)==100
    case=next(c for c in full if c.get("pair")=="doc0")
    _,data,files=prepare(None,case)
    assert data["keyword"]=="" and len(files["document"][1])>4096
    assert prepare(None,dict(case,online=True))[1]["online"]
    empty=next(c for c in full if c.get("pair")=="doc0" and not c["refs"])
    assert not evidence(empty,dict(evidence=dict(term="wrong",references=[],hits=[])))


def test_argument_error_is_not_selection_error():
    spec=dict(tools=["transcribe","search","frame","finish"],index=1,keyword="x")
    rows=trace(spec["tools"])
    rows[2]["args"]={"term":"x"}
    rows[4]["args"]={"index":0}
    result=inspect(spec,rows)
    assert result["selection"] and result["order"] and not result["trajectory"]
    assert counts(spec,rows)["arg_ok"]==1

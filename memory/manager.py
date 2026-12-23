from harness.agent import targets


def prepare(store, task, thread, path, digest, question, resume):
    if resume:
        saved = store.access("task_"+task)
        if not saved or (saved["digest"],saved["question"],saved["thread_id"]) != (digest,question,thread):
            raise ValueError("mismatched checkpoint")
        saved.update(path=str(path),feedback="")
        return saved
    history = store.access("history_"+thread) or []
    return dict(task_id=task,thread_id=thread,question=question,path=str(path),
                digest=digest,targets=targets(question, history),history=history,
                results={},steps=0,retries=0,tokens=0,feedback="")


def remember(store,s):
    key = "history_"+s["thread_id"]
    items = [item for item in store.access(key) or [] if item["task"]!=s["task_id"]]
    items.append(dict(task=s["task_id"], question=s["question"][:120], targets=s["targets"],
                      counts={k:len(v) for k,v in s["results"].items()}))
    store.access(key,items[-5:])

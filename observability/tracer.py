from uuid import uuid4
from time import perf_counter
from .metrics import summarize


class Trace:
    def __init__(self, task, thread):
        self.start = perf_counter()
        self.id = uuid4().hex
        self.task = task
        self.thread = thread
        self.events = []

    def add(self, event, start):
        now = perf_counter()
        item = dict(event, trace_id=self.id, task_id=self.task, thread_id=self.thread,
                    span_id=uuid4().hex,parent_span_id=self.id,seq=len(self.events)+1,
                    ms=round((now-start)*1000,3))
        if item["type"] in ("error","final"):
            item.update(total_ms=round((now-self.start)*1000,3),metrics=summarize([*self.events,item]))
        self.events.append(item)
        return item

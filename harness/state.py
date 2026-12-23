from typing import TypedDict


class State(TypedDict, total=False):
    video_client: object
    task_id: str
    thread_id: str
    path: str
    digest: str
    question: str
    history: list
    targets: list[str]
    results: dict
    action: str
    args: dict
    steps: int
    retries: int
    tokens: int
    event: dict
    feedback: str
    route: str

"""What happens before the agent of a review starts, as steps the app can list."""
import queue, time
from concurrent.futures import ThreadPoolExecutor, wait

STEPS = {"Checking out the pull request": "checkout", "Indexing the code": "index"}


def ready(prepare, gather, emit, total: int) -> tuple:
    """Runs both side by side. Returns their results and the seconds they took."""
    began, heard = time.monotonic(), queue.SimpleQueue()
    spent = lambda: int(time.monotonic() - began)
    seen = []

    def step(kind):
        seen.append(kind)
        emit({"type": "step", "kind": kind, "text": "", "words": "", "seconds": spent()})

    step("setup")
    with ThreadPoolExecutor(2) as pool:
        place, rest = pool.submit(prepare, heard.put), pool.submit(gather)
        while True:
            finished, placed = place.done() and rest.done(), place.done()
            while not heard.empty():
                kind = STEPS.get(heard.get()["text"])
                if kind:
                    step(kind)
            if placed and "index" in seen and "unindexed" not in seen and not place.result()[1]:
                step("unindexed")
            if placed and not finished and "others" not in seen:
                step("others")
            emit({"type": "progress", "done": 0, "total": total, "notes": 0, "seconds": spent()})
            if finished:
                return place.result(), rest.result(), spent()
            wait([rest if placed else place], timeout=0.5)


def later(emit, seconds: int):
    """The same stream, with a clock that also counts the time before the agent started."""
    def tell(event):
        emit({**event, "seconds": event["seconds"] + seconds} if "seconds" in event else event)

    tell.closed = getattr(emit, "closed", lambda: False)
    return tell

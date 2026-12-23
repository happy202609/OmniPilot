import subprocess
import time
import httpx


def failure(s, exc, stage, **details):
    transient = isinstance(exc, (TimeoutError, subprocess.TimeoutExpired, httpx.TransportError))
    if isinstance(exc, httpx.HTTPStatusError):
        transient = exc.response.status_code in (408,429,500,502,503,504)
    replan = details.get("mode") == "model" and stage == "decision" and isinstance(exc, (KeyError, ValueError, IndexError, TypeError))
    retry = (transient or replan) and s["retries"] < 2
    error = type(exc).__name__
    if retry:
        time.sleep(.1 * 2**s["retries"])
    route = stage if retry else "end"
    return dict(route=route, retries=s["retries"]+int(retry), feedback=error,
                event=dict(type="retry" if retry else "error", stage=stage,
                           error=error, attempt=s["retries"]+1, **details))


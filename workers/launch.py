"""Start a local worker and HTTP service together. Ctrl+C shuts down both."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def main():
    os.chdir(ROOT)
    os.environ["OMNI_QUEUE"]="1"
    from settings import load_settings
    load_settings()
    from workers.jobs import app,db
    db.ping()
    port=int(os.getenv("OMNI_PORT","8020"))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1",port))
    count=int(os.getenv("OMNI_CONCURRENCY","2"))
    if not 1 <= count <= 8:
        raise ValueError("OMNI_CONCURRENCY must be 1..8")
    processes=[]
    try:
        node=f"omni{port}@localhost"
        worker=subprocess.Popen([sys.executable,"-m","celery","-A","workers.jobs:app",
            "worker","-P","threads","-c",str(count),"-n",node,"--without-gossip",
            "--without-mingle","--loglevel=WARNING"])
        processes.append(worker)
        for _ in range(30):
            if worker.poll() is not None:
                raise RuntimeError("Worker stopped during startup")
            if app.control.ping(destination=[node],timeout=1):
                break
        else:
            raise RuntimeError("Worker unavailable")
        processes.append(subprocess.Popen([sys.executable,"-m","uvicorn","main:app",
                        "--host","127.0.0.1","--port",str(port)]))
        while all(p.poll() is None for p in processes):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=10)


if __name__=="__main__":
    main()

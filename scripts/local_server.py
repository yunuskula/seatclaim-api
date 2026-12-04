"""Start the actual API in a disposable loopback server process."""
from contextlib import contextmanager
from multiprocessing import get_context
import os
import socket
import time

import httpx2


def _serve(path, address):
    import uvicorn

    os.environ["SEATCLAIM_DB"] = str(path)
    config = uvicorn.Config("seatclaim.app:app", log_level="warning", access_log=False)
    with socket.socket() as listener, address:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        address.send(listener.getsockname()[1])
        uvicorn.Server(config).run(sockets=[listener])


@contextmanager
def local_server(path, readiness_workshop):
    context = get_context("spawn")
    reader, writer = context.Pipe(duplex=False)
    with reader, writer:
        process = context.Process(target=_serve, args=(path, writer))
        process.start()
        writer.close()
        try:
            if not reader.poll(20):
                raise RuntimeError("Server did not bind its socket")
            url = f"http://127.0.0.1:{reader.recv()}"
            deadline = time.monotonic() + 20
            with httpx2.Client(base_url=url, trust_env=False, timeout=1) as client:
                while process.is_alive() and time.monotonic() < deadline:
                    try:
                        if client.get(f"/v1/workshops/{readiness_workshop}").status_code == 200:
                            break
                    except httpx2.TransportError:
                        pass
                    time.sleep(0.05)
                else:
                    raise RuntimeError(f"Server did not become ready (exit={process.exitcode})")
            yield url
        finally:
            if process.is_alive():
                process.terminate()
            process.join(5)
            if process.is_alive():
                process.kill()
                process.join(5)
            process.close()

"""Threads may ask for the GPU at the same time (emtk.gpu.native, emtk.wgpu_host)."""
from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest

wgpu = pytest.importorskip("wgpu")

#: In a process of its own: without the lock wgpu's EGL code aborts, and pytest with it. One round
#: rarely hits it; ten rounds died in 5 of 6 runs (Linux, Mesa).
PROBE = r"""
import sys, threading
from emtk import wgpu_host
from emtk.gpu import native
start, got, failed = threading.Barrier(3), [], []
def ask():
    try:
        for _ in range(ROUNDS):
            start.wait()
            found = ASK()
        got.append(found)
    except Exception as exc:
        failed.append(repr(exc))
        start.abort()
threads = [threading.Thread(target=ask) for _ in range(3)]
[t.start() for t in threads]
[t.join() for t in threads]
if failed or None in got:
    print("@@none", failed)
else:
    print("@@" + str(len({id(g) for g in got})))
"""


def _three_threads(ask: str, rounds: int) -> str:
    probe = PROBE.replace("ASK()", ask).replace("ROUNDS", str(rounds))
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, f"the process died ({done.returncode}): {done.stderr[-1500:]}"
    answer = next(ln[2:] for ln in done.stdout.splitlines() if ln.startswith("@@"))
    if answer.startswith("none"):
        pytest.skip(f"no GPU adapter here: {answer}")
    return answer


def test_threads_get_an_adapter_each():
    assert _three_threads("native.request_adapter_sync()", rounds=10) == "3"


def test_threads_share_the_default_device():
    assert _three_threads("wgpu_host.default_device()", rounds=1) == "1"


def test_adapter_requests_do_not_overlap(monkeypatch):
    """The same without a GPU, on the systems where an overlap does no visible harm."""
    from emtk.gpu import native

    pytest.importorskip("wgpu.backends.wgpu_native")  # loading it replaces ``wgpu.gpu``
    running, most = [], []

    def slow_request(**_):
        running.append(1)
        most.append(len(running))
        time.sleep(0.05)
        running.pop()
        return object()

    monkeypatch.setattr(wgpu.gpu, "request_adapter_sync", slow_request, raising=False)
    threads = [threading.Thread(target=native.request_adapter_sync) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == [1, 1, 1]

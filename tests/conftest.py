"""Run individual programs against loopback with isolated working directories."""

import contextlib
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def eventually(probe, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := probe():
            return result
        time.sleep(0.03)
    pytest.fail(f"Condition not met in {timeout}s: {probe}")


@pytest.fixture
def launch(tmp_path):
    with contextlib.ExitStack() as stack:

        def start(script, *args, ready=None):
            path = tmp_path / f"{script.replace('/', '-')}-{time.monotonic_ns()}.log"
            log = stack.enter_context(path.open("w"))
            proc = subprocess.Popen(
                [sys.executable, "-u", ROOT / script, *map(str, args)],
                cwd=tmp_path,
                stdout=log,
                stderr=subprocess.STDOUT,
            )

            def stop():
                if proc.poll() is None:
                    proc.send_signal(signal.SIGINT)
                    try:
                        proc.wait(5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                        pytest.fail(f"{script} failed to stop\n{path.read_text()}")
                assert proc.returncode == 0, path.read_text()

            stack.callback(stop)

            def output():
                text = path.read_text()
                assert proc.poll() is None, text
                return text

            if ready:
                eventually(lambda: ready in output())
            return output

        yield start


def free_port():
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

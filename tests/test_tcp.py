import re
import socket
import subprocess
import sys
import threading

import pytest
from conftest import ROOT

from tcp_sort import client, server


@pytest.mark.integration
def test_overlapping_connections(monkeypatch, tmp_path):
    # A join in the accept loop would leave the first worker stuck at the barrier.
    barrier = threading.Barrier(2, timeout=3)
    original = server.NumberHandler.handle

    def simultaneous(self):
        barrier.wait()
        original(self)

    monkeypatch.setattr(server.NumberHandler, "handle", simultaneous)
    with server.NumberServer(("127.0.0.1", 0), numbers=32, max_clients=2) as tcp:
        thread = threading.Thread(target=tcp.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            client.download_unsorted_files(tcp.server_address, tmp_path, 2, 32, 2)
        finally:
            tcp.shutdown()
            thread.join()
    assert len(list(tmp_path.glob("*.txt"))) == 2


@pytest.mark.integration
def test_uneven_batch_and_numeric_sort(launch, tmp_path):
    logs = launch(
        "tcp_sort/server.py",
        "--host",
        "127.0.0.1",
        "--port",
        0,
        "--max-clients",
        2,
        "--numbers",
        8193,
        ready="Listening",
    )
    port = re.search(r":(\d+)", logs())[1]
    result = subprocess.run(
        [
            sys.executable,
            ROOT / "tcp_sort/client.py",
            "--port",
            port,
            "--files",
            "7",
            "--numbers",
            "8193",
            "--threads",
            "4",
            "--processes",
            "3",
        ],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        timeout=30,
        text=True,
    )
    assert "Files download time:" in result.stdout and "Sorting time:" in result.stdout
    for i in range(7):
        raw = (tmp_path / f"unsorted_files/{i}.txt").read_text()
        assert not any(c.isspace() for c in raw)
        values = list(map(int, raw.split(",")))
        assert len(values) == 8193
        assert min(values) >= -server.LIMIT and max(values) <= server.LIMIT
        actual = (tmp_path / f"sorted_files/{i}.txt").read_text()
        assert list(map(int, actual.split(","))) == sorted(values)


def test_worker_errors_reach_main_thread(tmp_path, monkeypatch):
    def fail(*args):
        raise TimeoutError("no response")

    monkeypatch.setattr(client, "download", fail)
    with pytest.raises(RuntimeError, match="no response"):
        client.download_unsorted_files(("localhost", 0), tmp_path, 3, 10, 4)


def test_truncated_download_retries_without_publishing(tmp_path, monkeypatch):
    destination = tmp_path / "input.txt"
    destination.write_bytes(b"old")
    replies = iter([b"10,", b"10", b"10,-6,25"])

    def connect(*args, **kwargs):
        assert destination.read_bytes() == b"old"
        reader, writer = socket.socketpair()
        with writer:
            writer.sendall(next(replies))
        return reader

    monkeypatch.setattr(socket, "create_connection", connect)
    client.download(("localhost", 0), destination, 3)
    assert destination.read_bytes() == b"10,-6,25"
    assert not list(tmp_path.glob("*.part"))


def test_seeded_batches_ignore_completion_order():
    with (
        server.NumberServer(("127.0.0.1", 0), seed=12) as a,
        server.NumberServer(("127.0.0.1", 0), seed=12) as b,
    ):
        first, second = a.generator(), a.generator()
        draws = [b.generator().random() for _ in range(2)]
        assert second.random() == draws[1]
        assert first.random() == draws[0]
        assert draws[0] != draws[1]

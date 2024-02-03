import re
import socket
import time

import pytest

from udp_transfer.server import Receiver

A, B = ("127.0.0.1", 1), ("127.0.0.1", 2)


def test_lost_ack_during_and_after_transfer(tmp_path, capsys):
    old = tmp_path / "image"
    old.write_bytes(b"old")
    server = Receiver(tmp_path, 1, A)
    start = b"s|0|image|6"
    assert server.handle(A, start) == b"a|1"
    assert server.handle(B, b"s|0|next|0") == b"n|1"
    chunk = b"d|1|\xff|\x00"
    assert server.handle(A, chunk) == b"a|0"
    assert server.handle(A, start) == b"a|1"
    assert server.handle(A, chunk) == b"a|0"
    assert old.read_bytes() == b"old"
    assert server.handle(A, b"d|0|abc") == b"a|1"
    assert server.handle(B, b"s|0|next|0") == b"a|1"
    assert server.handle(A, b"d|0|abc") == b"a|1"
    assert old.read_bytes() == b"\xff|\x00abc"
    assert (tmp_path / "next").stat().st_size == 0
    assert "Overwriting image." in capsys.readouterr().out
    assert not server.active


def test_reject_invalid_names_and_expire_partial(tmp_path):
    server = Receiver(tmp_path, 1, A)
    for packet in [b"bad", b"s|0|../escape|3", b"s|0|\xff|1", b"s|0|a|-1", b"d|0|oops"]:
        assert server.handle(A, packet) in (None, b"n|1")
    assert server.handle(A, b"s|0|data|2") == b"a|1"
    assert server.handle(A, b"d|1|abc") == b"n|0"
    server.expire(time.monotonic() + 61)
    assert not list(tmp_path.iterdir())
    assert server.handle(B, b"s|0|data|0") == b"a|1"


@pytest.mark.integration
def test_two_udp_senders_and_interleaved_retries(launch, tmp_path):
    logs = launch("udp_transfer/server.py", 0, 2, "--host", "127.0.0.1", ready="Listening")
    port = int(re.search(r", (\d+)\)", logs())[1])
    with socket.socket(type=socket.SOCK_DGRAM) as a, socket.socket(type=socket.SOCK_DGRAM) as b:
        for sock in (a, b):
            sock.settimeout(2)
            sock.connect(("127.0.0.1", port))

        def exchange(sock, packet, expected):
            sock.send(packet)
            assert sock.recv(256) == expected

        exchange(a, b"s|0|large|20478", b"a|1")
        exchange(b, b"s|0|small|1", b"a|1")
        chunk = b"\x80|\xff\0" * 5119
        for _ in range(2):
            exchange(a, b"d|1|" + chunk, b"a|0")
        exchange(b, b"d|1|B", b"a|0")
        for _ in range(2):
            exchange(a, b"d|0|ok", b"a|1")
        assert (tmp_path / "large").read_bytes() == chunk + b"ok"
        assert (tmp_path / "small").read_bytes() == b"B"


@pytest.mark.integration
def test_delay_and_packet_loss(launch, tmp_path):
    """Force retries on a real link without changing the host's network settings."""
    import heapq
    import select
    from concurrent.futures import ThreadPoolExecutor

    from udp_transfer.client import upload

    logs = launch("udp_transfer/server.py", 0, 1, "--host", "127.0.0.1", ready="Listening")
    server = ("127.0.0.1", int(re.search(r", (\d+)\)", logs())[1]))
    source = tmp_path / "source" / "sample.bin"
    source.parent.mkdir()
    source.write_bytes(bytes(range(256)) * 252)
    target = tmp_path / source.name
    target.write_bytes(b"previous contents")
    with socket.socket(type=socket.SOCK_DGRAM) as link, ThreadPoolExecutor(1) as pool:
        link.bind(("127.0.0.1", 0))
        pending = []
        client = None
        dropped = set()
        transfer = pool.submit(upload, link.getsockname(), source)
        while not transfer.done():
            while pending and pending[0][0] <= time.monotonic():
                _, packet, destination = heapq.heappop(pending)
                link.sendto(packet, destination)
            if not select.select([link], [], [], 0.02)[0]:
                continue
            packet, origin = link.recvfrom(20480)
            if origin == server:
                destination = client
                label = "final ack" if target.stat().st_size == source.stat().st_size else "ack"
            else:
                client = origin
                destination = server
                label = "data" if packet.startswith(b"d|") else "start"
            if label in {"data", "ack", "final ack"} and label not in dropped:
                dropped.add(label)
                continue
            heapq.heappush(pending, (time.monotonic() + 1.1, packet, destination))
        transfer.result()
    assert dropped == {"data", "ack", "final ack"}
    assert target.read_bytes() == source.read_bytes()
    assert logs().count("Received sample.bin.") == 1


def test_empty_retry_is_acknowledged_without_replacing_file(tmp_path, capsys, monkeypatch):
    now = 100
    monkeypatch.setattr(time, "monotonic", lambda: now)
    receiver = Receiver(tmp_path, 1, A, timeout=15)
    empty = b"s|0|empty.bin|0"
    assert receiver.handle(A, empty) == b"a|1"
    original = (tmp_path / "empty.bin").stat()
    assert receiver.handle(B, b"s|0|busy|1") == b"a|1"
    now += 1
    assert receiver.handle(A, empty) == b"a|1"
    assert receiver.handle(B, b"d|1|x") == b"a|0"
    assert receiver.handle(A, empty) == b"a|1"
    assert (tmp_path / "empty.bin").stat().st_ino == original.st_ino
    log = capsys.readouterr().out
    assert log.count("Received empty.bin.") == 1
    assert "Overwriting" not in log
    now += 14
    assert receiver.handle(A, empty) == b"a|1"
    assert "Overwriting empty.bin." in capsys.readouterr().out
    assert receiver.handle(A, b"s|0|other|0") == b"a|1"
    assert (tmp_path / "other").exists()

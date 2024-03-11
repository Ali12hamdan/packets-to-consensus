"""Record real loopback uploads while deliberately withholding the last ACK."""

import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from demos.support import execute
from udp_transfer.client import upload
from udp_transfer.server import BUFFER_SIZE, Receiver


def transfer(root, payload, lose_ack):
    name = "binary.bin" if payload else "empty.bin"
    source = root / name
    source.write_bytes(payload)
    destination = root / "received" / name
    events = []
    dropped = False
    completions = 0
    written = 0
    with socket.socket(type=socket.SOCK_DGRAM) as sock, ThreadPoolExecutor(1) as pool:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(3)
        receiver = Receiver(destination.parent, 1, sock.getsockname())
        future = pool.submit(upload, sock.getsockname(), source, 0.25)
        try:
            while True:
                packet, addr = sock.recvfrom(BUFFER_SIZE)
                kind, bit, _ = packet.split(b"|", 2)
                previous = receiver.finished.get(addr)
                reply = receiver.handle(addr, packet)
                if not reply or not reply.startswith(b"a|"):
                    raise RuntimeError(f"Unexpected reply {reply!r}")
                completed = addr in receiver.finished
                if completed and receiver.finished[addr] is not previous:
                    completions += 1
                size = (
                    destination.stat().st_size
                    if completed
                    else receiver.active[addr].stream.tell()
                )
                discard = completed and lose_ack and not dropped
                event = dict(
                    packet="START" if kind == b"s" else "DATA",
                    bit=int(bit),
                    ack=int(reply[-1:]),
                    dropped=discard,
                    added=size - written,
                    written=size,
                    published=completed,
                )
                events.append(event)
                print(
                    f"{event['packet']} {int(bit)}  +{size - written} bytes  "
                    f"{reply.decode()} {'lost' if discard else 'delivered'}"
                )
                written = size
                if discard:
                    dropped = True
                    continue
                sock.sendto(reply, addr)
                if completed:
                    break
            future.result(timeout=3)
        finally:
            receiver.close()
    if destination.read_bytes() != payload or completions != 1 or lose_ack != dropped:
        raise RuntimeError("The upload failed the byte or completion check")
    print(f"Verified {written:,} bytes and exactly one completion.")
    return dict(bytes=written, completions=completions, events=events)


def run():
    binary = bytes(range(256)) * 96
    evidence = {}
    for case, payload, drop in (
        ("normal", binary, False),
        ("lost", binary, True),
        ("empty", b"", True),
    ):
        with TemporaryDirectory() as work:
            evidence[case] = transfer(Path(work), payload, drop)
    return evidence


if __name__ == "__main__":
    execute(run, __doc__)

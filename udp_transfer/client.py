"""Upload a file with alternating sequence bits and bounded retransmission."""

import argparse
import os
import socket
import time
from pathlib import Path


def exchange(sock: socket.socket, packet: bytes, timeout: float, attempts: int = 15):
    expected = str(1 - int(packet[2:3])).encode()
    for _ in range(attempts):
        sock.send(packet)
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                reply = sock.recv(256)
            except TimeoutError:
                break
            if reply == b"a|" + expected:
                return
            if reply == b"n|" + expected:
                raise ConnectionRefusedError("Server rejected the upload")
    raise TimeoutError("No matching acknowledgement")


def upload(address: tuple[str, int], path: Path, timeout: float = 1.0):
    with path.open("rb") as stream, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect(address)
        size = os.fstat(stream.fileno()).st_size
        exchange(sock, f"s|0|{path.name}|{size}".encode(), timeout)
        bit = 1
        while chunk := stream.read(20_476):
            exchange(sock, f"d|{bit}|".encode() + chunk, timeout)
            bit ^= 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", help="HOST:PORT")
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        host, port = args.server.rsplit(":", 1)
        upload((host, int(port)), args.file)
        print(f"Sent {args.file.name}.")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Upload failed: {exc}\n")

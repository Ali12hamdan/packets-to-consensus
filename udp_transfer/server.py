"""Receive stop-and-wait uploads. Only the start header contains text."""

import argparse
import socket
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO

BUFFER_SIZE = 20_480
Address = tuple[str, int]


@dataclass
class Upload:
    path: Path
    stream: BinaryIO
    size: int
    touched: float
    chunks: int = 0

    @property
    def expected(self) -> int:
        return (self.chunks + 1) % 2

    def discard(self):
        try:
            self.stream.close()
        finally:
            Path(self.stream.name).unlink(missing_ok=True)


@dataclass(frozen=True)
class Completion:
    at: float
    final_bit: int | None
    empty_path: Path | None


class Receiver:
    """One event loop owns all active files, indexed by source IP and port."""

    def __init__(self, directory: Path, limit: int, address: Address, timeout: float = 60):
        if limit < 1:
            raise ValueError("max_clients must be positive")
        directory.mkdir(parents=True, exist_ok=True)
        self.directory, self.limit = directory, limit
        self.address, self.timeout = address, timeout
        self.active: dict[Address, Upload] = {}
        # A lost final ACK must still be repeatable after releasing the slot.
        self.finished: OrderedDict[Address, Completion] = OrderedDict()

    def expire(self, now: float):
        for addr, upload in list(self.active.items()):
            if now - upload.touched >= self.timeout:
                self.active.pop(addr).discard()
                print(f"{addr}: Transfer timed out.")
        while self.finished and now - next(iter(self.finished.values())).at >= self.timeout:
            self.finished.popitem(last=False)

    def close(self):
        for upload in self.active.values():
            upload.discard()
        self.active.clear()

    def _finish(self, addr: Address, upload: Upload):
        upload.stream.close()
        if upload.path.exists():
            print(f"{self.address}: Overwriting {upload.path.name}.")
        Path(upload.stream.name).replace(upload.path)
        del self.active[addr]
        self.finished[addr] = Completion(
            upload.touched,
            1 - upload.expected if upload.size else None,
            None if upload.size else upload.path,
        )
        if len(self.finished) > max(1024, self.limit):
            self.finished.popitem(last=False)
        print(f"{self.address}: Received {upload.path.name}.")

    def _start(self, addr: Address, header: bytes, now: float) -> bytes:
        raw_name, _, raw_size = header.rpartition(b"|")
        name = raw_name.decode("utf-8")
        if (
            not name.isprintable()
            or name in {"", ".", ".."}
            or "/" in name
            or "\\" in name
            or len(raw_name) > 255
            or not raw_size.isdigit()
            or len(raw_size) > 20
        ):
            return b"n|1"
        path, size = self.directory / name, int(raw_size)
        print(f"{addr}: s|0|{name}|{size}")
        if addr in self.active:
            current = self.active[addr]
            if (current.path, current.size) == (path, size):
                current.touched = now
                return b"a|1"
            return b"n|1"
        # Empty transfers finish in the START packet. A lost ACK causes a
        # second START from the same socket, even if all slots are now busy.
        last = self.finished.get(addr)
        if size == 0 and last and last.empty_path == path:
            return b"a|1"
        if len(self.active) >= self.limit or any(u.path == path for u in self.active.values()):
            return b"n|1"
        if path.is_dir() or path.is_symlink():
            return b"n|1"

        stream = NamedTemporaryFile(dir=self.directory, suffix=".part", delete=False)
        self.finished.pop(addr, None)
        upload = self.active[addr] = Upload(path, stream, size, now)
        if size == 0:
            self._finish(addr, upload)
        return b"a|1"

    def handle(self, addr: Address, packet: bytes) -> bytes | None:
        now = time.monotonic()
        self.expire(now)
        kind, sep, rest = packet.partition(b"|")
        seq, delim, payload = rest.partition(b"|")
        if not sep or not delim or seq not in {b"0", b"1"} or len(packet) > BUFFER_SIZE:
            return None
        bit = int(seq)
        try:
            if kind == b"s" and bit == 0:
                return self._start(addr, payload, now)
            if kind != b"d" or not payload:
                return None
            upload = self.active.get(addr)
            if upload is None:
                last = self.finished.get(addr)
                return f"a|{1 - bit}".encode() if last and last.final_bit == bit else None
            if bit != upload.expected:
                return f"a|{upload.expected}".encode()
            if upload.stream.tell() + len(payload) > upload.size:
                return f"n|{1 - bit}".encode()

            upload.stream.write(payload)
            upload.chunks += 1
            upload.touched = now
            print(f"{addr}: d|{bit}|chunk{upload.chunks}")
            if upload.stream.tell() == upload.size:
                self._finish(addr, upload)
            return f"a|{upload.expected}".encode()
        except UnicodeDecodeError:
            return b"n|1"
        except OSError as error:
            print(f"{addr}: File error: {error}")
            if addr in self.active:
                self.active.pop(addr).discard()
            return f"n|{1 - bit}".encode()


def serve(host: str, port: int, max_clients: int, directory: Path):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((host, port))
        sock.settimeout(1)
        receiver = Receiver(directory, max_clients, sock.getsockname())
        print(f"{receiver.address}: Listening...", flush=True)
        try:
            while True:
                try:
                    packet, _, flags, addr = sock.recvmsg(BUFFER_SIZE)
                    if flags & socket.MSG_TRUNC:
                        continue
                except TimeoutError:
                    receiver.expire(time.monotonic())
                    continue
                reply = receiver.handle(addr, packet)
                if reply is not None:
                    sock.sendto(reply, addr)
        except KeyboardInterrupt:
            print(f"{receiver.address}: Shutting down...")
        finally:
            receiver.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("max_clients", type=int)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--directory", type=Path, default=Path.cwd())
    args = parser.parse_args()
    if args.max_clients < 1 or not 0 <= args.port <= 65535:
        parser.error("Use a valid port and a positive connection limit")
    serve(args.host, args.port, args.max_clients, args.directory)

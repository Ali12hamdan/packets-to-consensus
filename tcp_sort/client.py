"""Download concurrently, then use a bounded process pool for numeric sorting."""

import argparse
import multiprocessing
import os
import queue
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

NUMBER_COUNT = 250_000
FILE_COUNT = 100
CPU_COUNT = getattr(os, "process_cpu_count", os.cpu_count)() or 1


@contextmanager
def atomic_output(destination: Path):
    """Keep the previous output intact until this worker has finished."""
    stream = NamedTemporaryFile(dir=destination.parent, suffix=".part", delete=False)
    partial = Path(stream.name)
    try:
        with stream:
            yield stream
        partial.replace(destination)
    finally:
        partial.unlink(missing_ok=True)


def download(address: tuple[str, int], path: Path, numbers: int):
    for attempt in range(3):
        try:
            with (
                socket.create_connection(address, timeout=30) as sock,
                atomic_output(path) as out,
            ):
                commas, size = 0, 0
                trailing_comma = False
                while block := sock.recv(65536):
                    size += len(block)
                    if size > 11 * numbers:
                        raise ValueError("Response exceeds the expected list size")
                    commas += block.count(b",")
                    trailing_comma = block.endswith(b",")
                    out.write(block)
                # The original wire format delimits the stream with EOF.
                if size == 0 or commas != numbers - 1 or trailing_comma:
                    raise ConnectionError("Incomplete list")
            return
        except (ConnectionError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(0.1 * (attempt + 1))


def download_unsorted_files(address, directory: Path, count: int, numbers: int, threads: int):
    pending = queue.Queue()
    failures = queue.SimpleQueue()
    for i in range(count):
        pending.put(directory / f"{i}.txt")

    def worker():
        while failures.empty():
            try:
                path = pending.get_nowait()
            except queue.Empty:
                return
            try:
                download(address, path, numbers)
            except Exception as error:
                failures.put((path, error))
                return

    workers = [threading.Thread(target=worker) for _ in range(min(threads, count))]
    for thread in workers:
        thread.start()
    for thread in workers:
        thread.join()
    if not failures.empty():
        path, error = failures.get()
        raise RuntimeError(f"Download failed for {path}: {error}") from error


def create_sorted_file(paths: tuple[Path, Path]):
    source, destination = paths
    values = sorted(map(int, source.read_bytes().split(b",")))
    with atomic_output(destination) as out:
        out.write(",".join(map(str, values)).encode("ascii"))


def run(address, root: Path, count: int, numbers: int, threads: int, processes: int):
    if min(count, numbers, threads, processes) <= 0:
        raise ValueError("Use positive list sizes and worker counts")
    unsorted_dir, sorted_dir = root / "unsorted_files", root / "sorted_files"
    for folder in (unsorted_dir, sorted_dir):
        folder.mkdir(parents=True, exist_ok=True)

    started = time.monotonic()
    download_unsorted_files(address, unsorted_dir, count, numbers, threads)
    downloaded = time.monotonic() - started
    print(f"Files download time: {downloaded:.3f}", flush=True)

    started = time.monotonic()
    pairs = [(unsorted_dir / f"{i}.txt", sorted_dir / f"{i}.txt") for i in range(count)]
    with multiprocessing.get_context("spawn").Pool(min(CPU_COUNT, count, processes)) as pool:
        pool.map(create_sorted_file, pairs, chunksize=1)
    sorted_in = time.monotonic() - started
    print(f"Sorting time: {sorted_in:.3f}")
    return downloaded, sorted_in


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=12345)
    parser.add_argument("--files", type=int, default=FILE_COUNT)
    parser.add_argument("--numbers", type=int, default=NUMBER_COUNT)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--processes", type=int, default=min(4, CPU_COUNT))
    parser.add_argument("--output", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        run(
            (args.host, args.port),
            args.output,
            args.files,
            args.numbers,
            args.threads,
            args.processes,
        )
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")

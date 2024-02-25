"""Compare worker counts using the same input lists in every loopback trial."""

import argparse
import hashlib
import json
import platform
import threading
from collections import Counter
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from tcp_sort.client import CPU_COUNT, run
from tcp_sort.server import NumberServer


def verify(folder, count, size):
    """Check each output and fingerprint the batch independent of arrival order."""
    batch = Counter()
    for i in range(count):
        raw = (folder / "unsorted_files" / f"{i}.txt").read_bytes()
        result = (folder / "sorted_files" / f"{i}.txt").read_bytes()
        values = sorted(map(int, raw.split(b",")))
        if len(values) != size or result != ",".join(map(str, values)).encode():
            raise ValueError(f"Incorrect list or output in pair {i}")
        batch[hashlib.sha256(raw).hexdigest(), hashlib.sha256(result).hexdigest()] += 1
    return hashlib.sha256(json.dumps(sorted(batch.items())).encode()).hexdigest()


def trial(count, size, seed, threads, processes):
    with TemporaryDirectory() as work:
        root = Path(work)
        with NumberServer(("127.0.0.1", 0), numbers=size, seed=seed) as server:
            worker = threading.Thread(target=server.serve_forever, args=(0.02,))
            worker.start()
            try:
                download, sorting = run(
                    server.server_address, root, count, size, threads, processes
                )
            finally:
                server.shutdown()
                worker.join()
            if server.sequence != count:
                raise RuntimeError("Unexpected extra TCP connection during timed trial")
        return {"download": round(download, 6), "sort": round(sorting, 6)}, verify(
            root, count, size
        )


def benchmark(count=24, size=100_000, rounds=5, seed=2024):
    modes = [
        dict(name="Sequential", threads=1, processes=1, trials=[]),
        dict(
            name="Parallel",
            threads=min(count, 6),
            processes=min(count, CPU_COUNT, 4),
            trials=[],
        ),
    ]
    reference = None
    for i in range(rounds):
        for mode in modes[:: 1 if i % 2 == 0 else -1]:
            times, digest = trial(count, size, seed, mode["threads"], mode["processes"])
            if reference is not None and digest != reference:
                raise RuntimeError("Input and output batches differed between trials")
            reference = digest
            mode["trials"].append(times)
    print(f"Verified the same {count} lists of {size:,} integers in all {2 * rounds} runs.")
    for mode in modes:
        for phase in ("download", "sort"):
            times = [observation[phase] for observation in mode["trials"]]
            print(
                f"{mode['name']} {phase} median {median(times):.3f}s "
                f"(range {min(times):.3f}–{max(times):.3f}s)"
            )
    return dict(
        files=count,
        numbers=size,
        seed=seed,
        rounds=rounds,
        batch_sha256=reference,
        modes=modes,
        environment=f"{platform.system()} {platform.machine()}, Python {platform.python_version()}, "
        f"{CPU_COUNT} logical CPUs visible",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="One small pair of runs")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    evidence = benchmark(8, 25_000, 1) if args.quick else benchmark()
    if args.output:
        args.output.write_text(json.dumps(evidence, indent=2) + "\n")


if __name__ == "__main__":
    main()

"""Exercise the default 25 million integers on loopback and verify every result."""

import signal
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        with subprocess.Popen(
            [
                sys.executable,
                "-u",
                ROOT / "tcp_sort/server.py",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
            ],
            cwd=root,
            stdout=subprocess.PIPE,
            text=True,
        ) as server:
            try:
                port = server.stdout.readline().strip().split(":")[-1]
                subprocess.run(
                    [sys.executable, ROOT / "tcp_sort/client.py", "--port", port],
                    cwd=root,
                    check=True,
                    timeout=240,
                )
                for i in range(100):
                    raw = (root / f"unsorted_files/{i}.txt").read_bytes()
                    values = sorted(map(int, raw.split(b",")))
                    result = (root / f"sorted_files/{i}.txt").read_bytes()
                    if (
                        len(values) != 250_000
                        or values[0] < -999_999_999
                        or values[-1] > 999_999_999
                        or result != ",".join(map(str, values)).encode()
                    ):
                        raise RuntimeError(f"Mismatch in pair {i}")
                print("Verified 100 pairs, 25,000,000 integers and every sorted output.")
            finally:
                server.send_signal(signal.SIGINT)
                server.wait(timeout=10)


if __name__ == "__main__":
    main()

"""Start a local topology in one terminal. Ctrl+C stops every child."""

import argparse
import signal
import subprocess
import sys
import time
from pathlib import Path

from chord.ring import CHORD, M, Ring

ROOT = Path(__file__).resolve().parent


def commands(args):
    if args.system == "weather":
        return [
            ["weather/process_co2.py", "--station", args.station],
            ["weather/process_weather.py", "--station", args.station, "--bind", args.reporter],
            ["weather/weather_station.py", "--bind", args.station],
        ]
    if args.system == "chord":
        ring = Ring(tuple(int(n) for n in args.ring.split(",")), args.bits, args.base_port)
        options = [
            "--ring",
            args.ring,
            "--bits",
            str(ring.bits),
            "--base-port",
            str(ring.base_port),
        ]
        return [["chord/node.py", str(i), *options] for i in range(len(ring.members))]
    ids = [line.partition("#")[0].split() for line in args.config.read_text().splitlines()]
    result = [["raft/node.py", parts[0], "--config", args.config] for parts in ids if parts]
    if not result:
        raise ValueError("The cluster is empty")
    return result


def launch(topology):
    children = []
    try:
        for script, *args in topology:
            children.append(
                subprocess.Popen(
                    [sys.executable, "-u", ROOT / script, *args],
                    start_new_session=True,
                )
            )
        while True:
            for child in children:
                if child.poll() is not None:
                    raise SystemExit(
                        f"{child.args[2]} exited unexpectedly ({child.returncode})"
                    )
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("Stopping local services...")
    finally:
        for child in children:
            if child.poll() is None:
                child.send_signal(signal.SIGINT)
        for child in children:
            try:
                child.wait(timeout=4)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def interrupted(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    parser = argparse.ArgumentParser(description=__doc__)
    systems = parser.add_subparsers(dest="system", required=True)
    weather = systems.add_parser("weather", help="Station, weather queries and CO2 alerts")
    weather.add_argument("--station", default="tcp://127.0.0.1:5555")
    weather.add_argument("--reporter", default="tcp://127.0.0.1:5556")
    chord = systems.add_parser("chord", help="Static hash ring")
    chord.add_argument("--ring", default=",".join(map(str, CHORD)))
    chord.add_argument("--bits", type=int, default=M)
    chord.add_argument("--base-port", type=int, default=5000)
    raft = systems.add_parser("raft", help="Replicated counter")
    raft.add_argument("--config", type=Path, default=ROOT / "raft/config.conf")
    try:
        launch(commands(parser.parse_args()))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

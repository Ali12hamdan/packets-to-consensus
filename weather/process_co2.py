"""Log the CO2 topic and report crossings of the simulated alert threshold."""

import argparse
import threading
from pathlib import Path

import zmq
from streams import STATION, readings


def alert(ppm: float) -> bool:
    """Simulated event for the topic demo."""
    return ppm > 400


def monitor(station: str, path: Path):
    with zmq.Context() as ctx:
        for _, data in readings(ctx, station, "co2", path, threading.Event()):
            if alert(data["co2"]):
                print("Danger Zone! Please do not leave home", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", default=STATION)
    parser.add_argument("--log", type=Path, default=Path("co2_data.log"))
    args = parser.parse_args()
    try:
        monitor(args.station, args.log)
    except KeyboardInterrupt:
        print("Terminating data_processor")

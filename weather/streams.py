"""Common wire format for the station and its topic-specific consumers."""

import json
import math
import threading
from datetime import datetime
from pathlib import Path

import zmq

STATION = "tcp://127.0.0.1:5555"
REPORTER = "tcp://127.0.0.1:5556"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def parse(payload: str, topic: str):
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    timestamp = datetime.strptime(data["time"], TIME_FORMAT).timestamp()
    keys = ("temperature", "humidity") if topic == "weather" else ("co2",)
    for key in keys:
        value = data[key]
        if isinstance(value, bool) or not math.isfinite(value):
            raise ValueError(f"Bad measurement: {key}")
    return timestamp, data


def readings(ctx: zmq.Context, endpoint: str, topic: str, path: Path, stop: threading.Event):
    """Create, poll and close the SUB socket on its owning thread."""
    prefix = topic + " "
    with ctx.socket(zmq.SUB) as sub, path.open("a", encoding="utf-8") as log:
        sub.setsockopt_string(zmq.SUBSCRIBE, prefix)
        sub.connect(endpoint)
        while not stop.is_set():
            if not sub.poll(100):
                continue
            try:
                payload = sub.recv_string()[len(prefix) :]
                timestamp, data = parse(payload, topic)
            except (ValueError, KeyError, TypeError, OverflowError, OSError):
                print(f"Ignoring malformed {topic} message")
                continue
            print(f"Received weather data: {prefix}{payload}")
            print(json.dumps(data), file=log, flush=True)
            yield timestamp, data

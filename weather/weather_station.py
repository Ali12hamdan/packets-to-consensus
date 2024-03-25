"""Publish paired weather and CO2 measurements every two seconds."""

import argparse
import json
import random
import time
from datetime import datetime

import zmq
from streams import STATION, TIME_FORMAT


def sample():
    stamp = datetime.now().strftime(TIME_FORMAT)
    yield (
        "weather",
        {
            "time": stamp,
            "temperature": round(random.uniform(5, 40), 1),
            "humidity": round(random.uniform(40, 100), 1),
        },
    )
    yield "co2", {"time": stamp, "co2": round(random.uniform(300, 500), 1)}


def publish(endpoint: str, interval: float):
    with zmq.Context() as ctx, ctx.socket(zmq.PUB) as pub:
        pub.bind(endpoint)
        print(f"Publishing on {endpoint}", flush=True)
        while True:
            time.sleep(interval)
            for topic, data in sample():
                payload = json.dumps(data)
                pub.send_string(f"{topic} {payload}")
                name = "Weather" if topic == "weather" else "CO2"
                print(f"{name} is sent from WS1 {payload}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default=STATION)
    parser.add_argument("--interval", type=float, default=2)
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("Use a positive sampling interval")
    try:
        publish(args.bind, args.interval)
    except KeyboardInterrupt:
        print("Terminating weather station")

"""Feed two real ZeroMQ subscriptions with a repeatable, simulated clock."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import zmq
from streams import TIME_FORMAT, readings

from demos.support import execute
from weather.process_co2 import alert
from weather.process_weather import WeatherWindow

EVENTS = [
    (0, "weather", {"temperature": 8, "humidity": 70}),
    (10, "co2", {"co2": 400}),
    (20, "weather", {"temperature": 28, "humidity": 50}),
    (25, "co2", {"co2": 400.1}),
]


def receive():
    endpoint = "inproc://station"
    stop = threading.Event()
    with TemporaryDirectory() as work, zmq.Context() as ctx, ctx.socket(zmq.XPUB) as pub:
        pub.bind(endpoint)

        def collect(topic):
            log = Path(work) / f"{topic}.log"
            return list(readings(ctx, endpoint, topic, log, stop))

        with ThreadPoolExecutor(2) as pool:
            jobs = {topic: pool.submit(collect, topic) for topic in ("weather", "co2")}
            try:
                subscriptions = set()
                for _ in jobs:
                    if not pub.poll(3000):
                        raise TimeoutError("Subscriber did not connect")
                    subscriptions.add(pub.recv())
                if subscriptions != {b"\x01weather ", b"\x01co2 "}:
                    raise RuntimeError("Unexpected subscription")
                for second, topic, fields in EVENTS:
                    stamp = datetime(2024, 1, 1, 12, 0, second).strftime(TIME_FORMAT)
                    pub.send_string(topic + " " + json.dumps(dict(time=stamp, **fields)))
                # The subscribers flush each validated message before yielding it.
                paths = [Path(work) / f"{topic}.log" for topic in jobs]
                for _ in range(300):
                    if all(p.exists() and len(p.read_text().splitlines()) == 2 for p in paths):
                        break
                    stop.wait(0.01)
                else:
                    raise TimeoutError("Missing topic data")
            finally:
                stop.set()
            return {topic: job.result() for topic, job in jobs.items()}


def run():
    topics = receive()
    clock = 0
    window = WeatherWindow(lambda: clock)
    samples, alarms, steps = [], [], []
    for _, data in topics["co2"]:
        second = datetime.strptime(data["time"], TIME_FORMAT).second
        alarms.append(dict(second=second, ppm=data["co2"], alert=alert(data["co2"])))
    for _, data in topics["weather"]:
        clock = datetime.strptime(data["time"], TIME_FORMAT).second
        samples.append(
            dict(second=clock, temperature=data["temperature"], humidity=data["humidity"])
        )
        window.add(clock, data["temperature"], data["humidity"])
    for clock in range(25, 51):
        mean = window.average()
        steps.append(
            dict(
                second=clock,
                average=mean,
                active=[s[0] for s in window.samples],
                advice=window.answer("Fashion"),
            )
        )
        if clock in (29, 30, 50):
            print(f"{clock}s  {window.answer('Weather')}  {window.answer('Fashion')}")
    if [steps[i]["average"] for i in (4, 5, -1)] != [(18, 60), (28, 50), None]:
        raise RuntimeError("Unexpected rolling window")
    if [a["alert"] for a in alarms] != [False, True]:
        raise RuntimeError("Unexpected alert state")
    return dict(samples=samples, alarms=alarms, steps=steps)


if __name__ == "__main__":
    execute(run, __doc__)

"""Answer each request from a consistent 30-second window of observations."""

import argparse
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from statistics import fmean

import zmq
from streams import REPORTER, STATION, readings


class WeatherWindow:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.samples: list[tuple[float, float, float]] = []

    def _expire(self, now: float):
        # A late measurement can be older than the one before it.
        self.samples = [row for row in self.samples if 0 <= now - row[0] < 30]

    def add(self, timestamp: float, temperature: float, humidity: float):
        with self.lock:
            self.samples.append((timestamp, temperature, humidity))
            self._expire(self.clock())

    def average(self):
        with self.lock:
            self._expire(self.clock())
            if not self.samples:
                return None
            return fmean(row[1] for row in self.samples), fmean(row[2] for row in self.samples)

    def answer(self, request: str) -> str:
        if request not in ("Weather", "Fashion"):
            return "Query Not Found"
        average = self.average()
        if average is None:
            return "No recent weather data"
        temp, humidity = average
        if request == "Weather":
            return (
                f"The last 30 sec average Temperature is {temp:.2f} and Humidity {humidity:.2f}"
            )
        if temp < 10:
            return "Wear warm clothes"
        if temp <= 25:
            return "Wear spring/autumn clothes"
        return "Wear light clothes"


def serve(station: str, bind: str, path: Path):
    window = WeatherWindow()
    stop = threading.Event()

    def collect(ctx):
        for timestamp, data in readings(ctx, station, "weather", path, stop):
            window.add(timestamp, data["temperature"], data["humidity"])

    def report(ctx):
        with ctx.socket(zmq.REP) as responder:
            responder.setsockopt(zmq.LINGER, 0)
            responder.bind(bind)
            print(f"Weather queries on {bind}", flush=True)
            while not stop.is_set():
                if responder.poll(100):
                    request = responder.recv().decode("utf-8", errors="replace")
                    reply = window.answer(request)
                    responder.send_string(reply)
                    print(reply)

    with zmq.Context() as ctx, ThreadPoolExecutor(max_workers=2) as pool:
        workers = [pool.submit(fn, ctx) for fn in (collect, report)]
        try:
            done, _ = wait(workers, return_when=FIRST_COMPLETED)
            for future in done:
                future.result()
        finally:
            stop.set()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", default=STATION)
    parser.add_argument("--bind", default=REPORTER)
    parser.add_argument("--log", type=Path, default=Path("weather_data.log"))
    args = parser.parse_args()
    try:
        serve(args.station, args.bind, args.log)
    except KeyboardInterrupt:
        print("Terminating process_weather")

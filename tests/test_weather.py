import json
from datetime import datetime

import pytest
import zmq
from conftest import eventually, free_port
from streams import TIME_FORMAT

from weather.client import ask
from weather.process_weather import WeatherWindow
from weather.weather_station import sample


def test_window_follows_sample_times_and_request_time():
    now = 100
    window = WeatherWindow(lambda: now)
    assert window.answer("Weather") == "No recent weather data"
    window.add(100, 8, 40)
    assert window.answer("Fashion") == "Wear warm clothes"
    window.add(71, 22, 90)
    window.add(70, 32, 90)
    assert window.average() == (15, 65)
    assert window.answer("Weather").endswith("15.00 and Humidity 65.00")
    now = 101
    assert window.average() == (8, 40)
    now = 130
    assert window.answer("Fashion") == "No recent weather data"
    assert window.answer("Other") == "Query Not Found"


@pytest.mark.parametrize(
    ("temp", "advice"), [(9.9, "warm"), (10, "spring"), (25, "spring"), (25.1, "light")]
)
def test_thresholds(temp, advice):
    window = WeatherWindow(lambda: 100)
    window.add(100, temp, 50)
    assert advice in window.answer("Fashion")


def test_station_ranges():
    for _ in range(100):
        readings = dict(sample())
        assert 5 <= readings["weather"]["temperature"] <= 40
        assert 40 <= readings["weather"]["humidity"] <= 100
        assert 300 <= readings["co2"]["co2"] <= 500
        assert readings["weather"]["time"] == readings["co2"]["time"]


@pytest.mark.integration
def test_topics_logs_and_live_updates(launch, tmp_path):
    with zmq.Context() as ctx, ctx.socket(zmq.XPUB) as pub:
        port = pub.bind_to_random_port("tcp://127.0.0.1")
        station = f"tcp://127.0.0.1:{port}"
        endpoint = f"tcp://127.0.0.1:{free_port()}"
        launch(
            "weather/process_weather.py",
            "--station",
            station,
            "--bind",
            endpoint,
            ready="Weather queries",
        )
        co2 = launch("weather/process_co2.py", "--station", station)
        subscriptions = set()
        for _ in range(2):
            assert pub.poll(4000)
            subscriptions.add(pub.recv())
        assert subscriptions == {b"\x01weather ", b"\x01co2 "}
        assert ask(endpoint, "Weather") == "No recent weather data"
        stamp = datetime.now().strftime(TIME_FORMAT)
        pub.send_string("weather invalid")
        for value in (400, 400.1):
            pub.send_string("co2 " + json.dumps({"time": stamp, "co2": value}))
        for t, h in ((10, 70), (30, 80)):
            pub.send_string(
                "weather " + json.dumps({"time": stamp, "temperature": t, "humidity": h})
            )
        eventually(lambda: ask(endpoint, "Weather").endswith("20.00 and Humidity 75.00"))
        assert "spring" in ask(endpoint, "Fashion")
        assert ask(endpoint, "other") == "Query Not Found"
        eventually(lambda: "Danger Zone!" in co2())
        assert co2().count("Danger Zone!") == 1
        for topic in ("weather", "co2"):
            rows = (tmp_path / f"{topic}_data.log").read_text().splitlines()
            assert len(rows) == 2
            assert all(("co2" in json.loads(row)) == (topic == "co2") for row in rows)

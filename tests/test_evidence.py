"""Keep the claims in the public walkthroughs tied to executable examples."""

from scripts.site import build_data


def test_recorded_examples():
    data = build_data()
    for case, run in data["udp"].items():
        assert run["completions"] == 1
        assert sum(event["added"] for event in run["events"]) == run["bytes"]
        assert sum(event["dropped"] for event in run["events"]) == int(case != "normal")
        if case != "normal":
            assert run["events"][-1]["added"] == 0
    assert data["tcp"]["rounds"] >= 3
    assert len(data["tcp"]["modes"]) == 2
    readings = {s["second"]: s["average"] for s in data["weather"]["steps"]}
    assert (readings[29], readings[30], readings[50]) == ([18, 60], [28, 50], None)
    assert [a["alert"] for a in data["weather"]["alarms"]] == [False, True]
    assert len(data["games"]["boards"]) == 16
    for board in data["games"]["boards"]:
        assert board["requests"].count("OK") == 1
        assert board["requests"].count("FAILED_PRECONDITION") == 7
    assert [event["result"] for event in data["chord"]["events"]] == [
        "Saved",
        "city",
        "Removed",
        "Missing",
    ]
    assert data["election"][0]["votes"] == [0, 1, 0, 1]
    assert data["election"][-1]["values"] == [5, 5, 5, 5]
    assert data["trace"][2]["values"] == [3, None, None]
    assert data["trace"][-1]["values"] == [6, 6, 6]

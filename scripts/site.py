"""Build the static explorer from the Python router and verified local recordings."""

import json
import shutil
from itertools import pairwise
from pathlib import Path
from statistics import median

from chord.ring import Ring, Router

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/site"
EXAMPLES = [(2, "Kazan"), (31, "echo"), (16, "relay"), (24, "network"), (25, "packet")]


def route(ring, start, target):
    path = [start]
    while True:
        hop = Router(ring, path[-1]).next_hop(target)
        if hop == path[-1]:
            if hop != ring.find_successor(target):
                raise ValueError(f"Incorrect owner for slot {target} from {start}")
            return path
        if hop in path:
            raise ValueError(f"Cycle for slot {target} from {start}")
        path.append(hop)


def build_data():
    ring = Ring()
    routes = {
        node: [route(ring, node, slot) for slot in range(ring.size)] for node in ring.ordered
    }
    examples = [
        {"start": start, "key": key, "slot": ring.get_target_id(key)} for start, key in EXAMPLES
    ]
    records = {
        name: json.loads((ROOT / "docs/evidence" / f"{name}.json").read_text())
        for name in ("udp", "tcp", "weather", "games", "chord", "election", "quorum")
    }
    trace = records.pop("quorum")
    if len(trace) != 5 or any(len(step["values"]) != 3 for step in trace):
        raise ValueError("The replay needs five readings from three nodes")
    if any(b["ms"] < a["ms"] for a, b in pairwise(trace)):
        raise ValueError("Trace events are out of order")
    for event in records["chord"]["events"]:
        path = event["route"]
        if path != routes[path[0]][ring.get_target_id(records["chord"]["key"])]:
            raise ValueError(f"Recorded gRPC route disagrees with router: {path}")
    for mode in records["tcp"]["modes"]:
        for phase in ("download", "sort"):
            times = [trial[phase] for trial in mode["trials"]]
            if len(times) != records["tcp"]["rounds"] or min(times) <= 0:
                raise ValueError("Missing or invalid benchmark samples")
            mode[phase] = dict(low=min(times), high=max(times), median=median(times))
    return dict(
        nodes=ring.ordered,
        routes=routes,
        examples=examples,
        trace=trace,
        fingers={node: ring.fingers(node) for node in ring.ordered},
        **records,
    )


def main():
    data = build_data()
    OUT.mkdir(parents=True, exist_ok=True)
    for name in (
        "index.html",
        "style.css",
        "experiments.css",
        "app.js",
        "experiments.js",
        "mark.svg",
        "social.png",
    ):
        shutil.copyfile(ROOT / "site" / name, OUT / name)
    (OUT / "data.js").write_text(f"const observations = {json.dumps(data)};\n")
    print(f"Built {sum(map(len, data['routes'].values()))} routes and six system demos")


if __name__ == "__main__":
    main()

"""Build the static explorer from the Python router and a recorded gRPC run."""

import json
import shutil
from itertools import pairwise
from pathlib import Path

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
    trace = json.loads((ROOT / "docs/evidence/quorum.json").read_text())
    if len(trace) != 5 or any(len(step["values"]) != 3 for step in trace):
        raise ValueError("The replay needs five readings from three nodes")
    if any(b["ms"] < a["ms"] for a, b in pairwise(trace)):
        raise ValueError("Trace events are out of order")
    return {"nodes": ring.ordered, "routes": routes, "examples": examples, "trace": trace}


def main():
    data = build_data()
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "style.css", "app.js", "mark.svg", "social.png"):
        shutil.copyfile(ROOT / "site" / name, OUT / name)
    (OUT / "data.js").write_text(f"const observations = {json.dumps(data)};\n")
    print(f"Built {sum(map(len, data['routes'].values()))} routes and a three-node replay")


if __name__ == "__main__":
    main()

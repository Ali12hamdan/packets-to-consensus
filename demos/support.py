"""Small helpers shared by the standalone demonstrations."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import grpc


def execute(scenario, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--output", type=Path, help="Save the observed events as JSON")
    args = parser.parse_args()
    evidence = scenario()
    if args.output:
        args.output.write_text(json.dumps(evidence, indent=2) + "\n")


@contextmanager
def endpoint():
    """Reserve a loopback port before wiring peers. The caller registers and starts it."""
    with ThreadPoolExecutor(max_workers=10) as pool:
        server = grpc.server(pool, options=[("grpc.so_reuseport", 0)])
        port = server.add_insecure_port("127.0.0.1:0")
        try:
            yield server, f"127.0.0.1:{port}"
        finally:
            server.stop(0).wait()

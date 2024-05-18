"""Run a reproducible loss-of-quorum scenario against three local processes."""

import argparse
import json
import signal
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import grpc
import raft_pb2 as pb
import raft_pb2_grpc as rpc


def stop(child):
    if child.poll() is None:
        child.send_signal(signal.SIGINT)
    try:
        child.wait(timeout=4)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


@contextmanager
def cluster():
    with TemporaryDirectory() as folder, ExitStack() as stack:
        with ExitStack() as ports:
            sockets = [ports.enter_context(socket.socket()) for _ in range(3)]
            for listener in sockets:
                listener.bind(("127.0.0.1", 0))
            addresses = [f"127.0.0.1:{s.getsockname()[1]}" for s in sockets]
            config = Path(folder) / "peers.conf"
            config.write_text("".join(f"{i} {addr}\n" for i, addr in enumerate(addresses)))

        for i in range(3):
            child = subprocess.Popen(
                [
                    sys.executable,
                    Path(__file__).with_name("node.py"),
                    str(i),
                    "--config",
                    config,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            stack.callback(stop, child)
        channels = [stack.enter_context(grpc.insecure_channel(addr)) for addr in addresses]
        for channel in channels:
            grpc.channel_ready_future(channel).result(timeout=10)
        yield [rpc.RaftNodeStub(channel) for channel in channels]


def elect(nodes):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            votes = {node.GetLeader(pb.GetLeaderArgs(), timeout=1).leader_id for node in nodes}
            if len(votes) == 1:
                return votes.pop()
        except grpc.RpcError as error:
            if error.code() != grpc.StatusCode.UNAVAILABLE:
                raise
        time.sleep(0.05)
    raise TimeoutError("The three nodes did not agree on a leader")


def read(node):
    try:
        return node.GetValue(pb.GetValueArgs(), timeout=1).value
    except grpc.RpcError as error:
        if error.code() != grpc.StatusCode.UNAVAILABLE:
            raise
        return None


def run(nodes):
    leader_id = elect(nodes)
    leader = nodes[leader_id]
    a, b = [node for node in nodes if node is not leader]
    started = time.monotonic()
    steps = []
    total = 0

    def add(node, amount):
        nonlocal total
        node.AddValue(pb.AddValueArgs(value_to_add=amount), timeout=2)
        total += amount

    def record(action, expected):
        deadline = time.monotonic() + 8
        while (values := [read(node) for node in (leader, a, b)]) != expected:
            if time.monotonic() > deadline:
                raise TimeoutError(f"{action} expected {expected}, observed {values}")
            time.sleep(0.05)
        elapsed = round(1000 * (time.monotonic() - started))
        steps.append({"action": action, "ms": elapsed, "proposed": total, "values": values})
        row = "".join(f"{str(v) if v is not None else 'off':>9}" for v in values)
        print(f"{action:<27}{total:>9}{row}", flush=True)

    print("Three nodes elected a leader. Columns show the last committed values.")
    print(f"{'Action':<27}{'Proposed':>9}{'Leader':>9}{'A':>9}{'B':>9}")
    add(a, 2)
    record("Add 2 through A", [2, 2, 2])
    a.Suspend(pb.SuspendArgs(), timeout=1)
    add(b, 1)
    record("Pause A and add 1", [3, None, 3])
    b.Suspend(pb.SuspendArgs(), timeout=1)
    add(leader, 3)
    # Check the value throughout several heartbeat rounds, not just at submission.
    for _ in range(6):
        time.sleep(0.2)
        if read(leader) != 3:
            raise RuntimeError("The isolated leader did not retain the last committed value")
    record("Pause B and add 3", [3, None, None])
    a.Resume(pb.ResumeArgs(), timeout=1)
    record("Resume A", [6, 6, None])
    b.Resume(pb.ResumeArgs(), timeout=1)
    record("Resume B", [6, 6, 6])
    return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Save observations to a JSON file")
    options = parser.parse_args()
    with cluster() as nodes:
        steps = run(nodes)
    if options.output:
        options.output.write_text(json.dumps(steps, indent=2) + "\n")
    print("All nodes agree on 6. The isolated leader kept serving 3.")


if __name__ == "__main__":
    main()

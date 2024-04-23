"""In-memory Raft-style counter with elections and quorum-based replication."""

import argparse
import logging
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import grpc
import raft_pb2 as pb2
import raft_pb2_grpc as rpc

ELECTION_TIMEOUT = (2.0, 4.0)
APPEND_ENTRIES_TIMEOUT = 0.4
RPC_TIMEOUT = 0.32
LOG = logging.getLogger("raft")


def read_config(path: Path) -> dict[int, str]:
    peers = {}
    for number, line in enumerate(path.read_text().splitlines(), 1):
        line = line.partition("#")[0].strip()
        if not line:
            continue
        try:
            raw_id, address = line.split()
            node_id = int(raw_id)
            host, port = address.rsplit(":", 1)
            if (
                not host
                or not 1 <= int(port) <= 65535
                or not 0 <= node_id < 2**31
                or node_id in peers
                or address in peers.values()
            ):
                raise ValueError
        except ValueError as exc:
            raise ValueError(f"{path}:{number}: expected a unique ID and HOST:PORT") from exc
        peers[node_id] = address
    if not peers:
        raise ValueError("The cluster is empty")
    return peers


class Handler(rpc.RaftNodeServicer):
    """Serialize state transitions under a condition. RPC waits always happen outside it."""

    def __init__(self, node_id: int, servers: dict[int, str]):
        if node_id not in servers:
            raise ValueError(f"Node {node_id} is absent from the configuration")
        self.id = node_id
        self.quorum = len(servers) // 2 + 1
        self.channels = {
            peer: grpc.insecure_channel(address)
            for peer, address in servers.items()
            if peer != self.id
        }
        self.peers = {
            peer: rpc.RaftNodeStub(channel) for peer, channel in self.channels.items()
        }
        self.changed = threading.Condition()
        self.stopping = False
        self.suspended = False
        self.state = "Follower"
        self.term = 0
        self.voted_for: int | None = None
        self.leader: int | None = None
        self.committed = 0
        self.pending = 0
        self.accepted_term = 0
        self.deadline = 0.0
        self.worker = threading.Thread(target=self._run, name=f"raft-{node_id}")

    def start(self):
        with self.changed:
            self._follow(self.term)
        self.worker.start()

    def close(self):
        with self.changed:
            self.stopping = True
            self.changed.notify_all()
        if self.worker.is_alive():
            self.worker.join()
        for channel in self.channels.values():
            channel.close()

    def _active(self, context):
        if self.suspended or self.stopping:
            context.abort(grpc.StatusCode.UNAVAILABLE, "Server suspended")

    def _schedule(self, delay):
        self.deadline = time.monotonic() + delay
        self.changed.notify_all()

    def _follow(self, term, leader=None):
        if term > self.term:
            self.voted_for = None
        if self.state != "Follower" or self.term != term or self.leader != leader:
            LOG.info("STATE: Follower | TERM: %s | Leader: %s", term, leader)
        self.term, self.leader, self.state = term, leader, "Follower"
        self._schedule(random.uniform(*ELECTION_TIMEOUT))

    def _prepare(self):
        if self.state == "Leader":
            self._schedule(APPEND_ENTRIES_TIMEOUT)
            return pb2.AppendEntriesArgs(
                leader_id=self.id,
                leader_term=self.term,
                committed_value=self.committed,
                uncommitted_value=self.pending,
            ), ()

        self.term += 1
        self.state, self.voted_for, self.leader = "Candidate", self.id, None
        LOG.info("TIMEOUT Expired | STATE: Candidate | TERM: %s", self.term)
        LOG.info("Voted for NODE %s", self.id)
        # The fixed request schema has no log fields. Peers attach snapshot
        # freshness as optional gRPC metadata, leaving the public RPCs unchanged.
        metadata = (("accepted-term", str(self.accepted_term)), ("counter", str(self.pending)))
        return pb2.RequestVoteArgs(candidate_id=self.id, candidate_term=self.term), metadata

    @staticmethod
    def _call(stub, election, request, metadata):
        method = stub.RequestVote if election else stub.AppendEntries
        try:
            return method(request, metadata=metadata, timeout=RPC_TIMEOUT)
        except grpc.RpcError:
            return None

    def _complete(self, term, state, request, responses):
        if self.suspended or self.stopping:
            return
        highest = max((r.term for r in responses), default=term)
        if highest > self.term:
            self._follow(highest)
            return
        if self.term != term or self.state != state:
            return
        # Each peer contributes at most one reply to this snapshot. Count self once.
        if state == "Candidate":
            votes = 1 + sum(r.term == term and r.vote_result for r in responses)
            if votes >= self.quorum:
                self.state, self.leader = "Leader", self.id
                LOG.info("Votes aggregated: %s | STATE: Leader | TERM: %s", votes, term)
                self._schedule(0)
            else:
                LOG.info("No election majority (%s votes)", votes)
                self._follow(term)
            return

        accepted = 1 + sum(r.term == term and r.heartbeat_result for r in responses)
        # AddValue may have changed pending while the RPCs were in flight.
        if accepted >= self.quorum and request.uncommitted_value > self.committed:
            self.committed = request.uncommitted_value
            LOG.info("Committed %s with %s acknowledgements", self.committed, accepted)
            self._schedule(0)  # propagate the commit without waiting for another period

    def _run(self):
        # A single scheduler prevents overlapping rounds and orphaned Timer callbacks.
        with ThreadPoolExecutor(max_workers=max(1, len(self.peers))) as pool:
            while True:
                with self.changed:
                    while not self.stopping:
                        wait = self.deadline - time.monotonic()
                        if not self.suspended and wait <= 0:
                            break
                        self.changed.wait(None if self.suspended else wait)
                    if self.stopping:
                        return
                    request, metadata = self._prepare()
                    term, state = self.term, self.state
                calls = [
                    pool.submit(self._call, stub, state == "Candidate", request, metadata)
                    for stub in self.peers.values()
                ]
                replies = [reply for call in calls if (reply := call.result()) is not None]
                with self.changed:
                    self._complete(term, state, request, replies)

    def RequestVote(self, request, context):
        candidate, term = request.candidate_id, request.candidate_term
        LOG.info(
            "RPC[RequestVote] Invoked | candidate_id: %s | candidate_term: %s", candidate, term
        )
        meta = dict(context.invocation_metadata())
        try:
            snapshot = (
                (int(meta["accepted-term"]), int(meta["counter"]))
                if "counter" in meta
                else None
            )
        except (ValueError, KeyError):
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid snapshot metadata")
        with self.changed:
            self._active(context)
            valid = candidate in self.peers and term >= self.term and term > 0
            if valid and term > self.term:
                self._follow(term)
            fresh = snapshot is None or snapshot >= (self.accepted_term, self.pending)
            grant = (
                valid
                and fresh
                and self.voted_for in (None, candidate)
                and self.leader in (None, candidate)
            )
            if grant:
                self.voted_for = candidate
                self._schedule(random.uniform(*ELECTION_TIMEOUT))
                LOG.info("Voted for NODE %s", candidate)
            return pb2.RequestVoteResponse(term=self.term, vote_result=grant)

    def AppendEntries(self, request, context):
        leader, term = request.leader_id, request.leader_term
        committed, pending = request.committed_value, request.uncommitted_value
        with self.changed:
            self._active(context)
            if (
                leader not in self.peers
                or term < self.term
                or term <= 0
                or (term == self.term and self.leader not in (None, leader))
                or not 0 <= committed <= pending
            ):
                return pb2.AppendEntriesResponse(term=self.term, heartbeat_result=False)
            if term > self.term:
                self._follow(term)
            if pending < self.committed or (
                term == self.accepted_term and pending < self.pending
            ):
                return pb2.AppendEntriesResponse(term=self.term, heartbeat_result=False)
            self._follow(term, leader)
            self.accepted_term = term
            self.pending = pending
            if committed > self.committed:
                self.committed = committed
                LOG.info("Applied committed value %s", committed)
            return pb2.AppendEntriesResponse(term=self.term, heartbeat_result=True)

    def GetLeader(self, request, context):
        LOG.info("RPC[GetLeader] Invoked")
        with self.changed:
            self._active(context)
            if self.leader is None:
                context.abort(grpc.StatusCode.UNAVAILABLE, "Election in progress")
            return pb2.GetLeaderResponse(leader_id=self.leader)

    def GetValue(self, request, context):
        LOG.info("RPC[GetValue] Invoked")
        with self.changed:
            self._active(context)
            return pb2.GetValueResponse(value=self.committed)

    def AddValue(self, request, context):
        amount = request.value_to_add
        LOG.info("RPC[AddValue] Invoked | value_to_add: %s", amount)
        with self.changed:
            self._active(context)
            if amount < 0:
                context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT, "Counter increments cannot be negative"
                )
            if self.state == "Leader":
                if self.pending + amount >= 2**31:
                    context.abort(grpc.StatusCode.OUT_OF_RANGE, "Counter exceeds int32")
                self.pending += amount
                self.accepted_term = self.term
                self._schedule(0)
                return pb2.AddValueResponse()
            if self.leader is None or "forwarded-by" in dict(context.invocation_metadata()):
                context.abort(grpc.StatusCode.UNAVAILABLE, "Leader is changing")
            destination = self.peers[self.leader]
        try:
            return destination.AddValue(
                request, timeout=1, metadata=(("forwarded-by", str(self.id)),)
            )
        except grpc.RpcError as exc:
            context.abort(exc.code(), exc.details())

    def Suspend(self, request, context):
        LOG.info("RPC[Suspend] Invoked")
        with self.changed:
            self._active(context)
            self.suspended = True
            self.changed.notify_all()
        return pb2.SuspendResponse()

    def Resume(self, request, context):
        LOG.info("RPC[Resume] Invoked")
        with self.changed:
            if self.suspended:
                self.suspended = False
                self._follow(self.term)
                LOG.info("Resumed as Follower | TERM: %s", self.term)
        return pb2.ResumeResponse()


def serve(node_id, servers):
    handler = Handler(node_id, servers)
    address = servers[node_id]
    server = grpc.server(ThreadPoolExecutor(max_workers=12), options=[("grpc.so_reuseport", 0)])
    rpc.add_RaftNodeServicer_to_server(handler, server)
    server.add_insecure_port(address)
    server.start()
    LOG.info("NODE %s | %s", node_id, address)
    LOG.info("STATE: Follower | TERM: 0")
    handler.start()
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        LOG.info("Shutting down...")
    finally:
        server.stop(0).wait()
        handler.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("node_id", type=int)
    default = Path("config.conf")
    parser.add_argument(
        "--config",
        type=Path,
        default=default if default.exists() else Path(__file__).with_name("config.conf"),
    )
    args = parser.parse_args()
    try:
        serve(args.node_id, read_config(args.config))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

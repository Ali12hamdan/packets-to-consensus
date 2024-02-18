import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

import grpc
import pytest
import raft_pb2 as pb
import raft_pb2_grpc as rpc
from conftest import eventually, free_port

from raft.node import Handler, read_config


@pytest.fixture
def cluster(launch, tmp_path):
    with ExitStack() as stack:

        def start(ids):
            peers = {}
            for node_id in ids:
                while (port := free_port()) in peers.values():
                    pass
                peers[node_id] = port
            config = tmp_path / "nodes.conf"
            config.write_text("".join(f"{n} 127.0.0.1:{port}\n" for n, port in peers.items()))
            stubs = {}
            for n, address in read_config(config).items():
                launch("raft/node.py", n, "--config", config, ready="STATE: Follower")
                channel = stack.enter_context(grpc.insecure_channel(address))
                stubs[n] = rpc.RaftNodeStub(channel)
            return stubs

        yield start


def leader(stubs):
    def agreed():
        try:
            leaders = {
                s.GetLeader(pb.GetLeaderArgs(), timeout=1).leader_id for s in stubs.values()
            }
        except grpc.RpcError as error:
            if error.code() != grpc.StatusCode.UNAVAILABLE:
                raise
            return None
        if len(leaders) == 1 and leaders.issubset(stubs):
            return list(leaders)
        return None

    return eventually(agreed, timeout=14)[0]


def get(stub):
    return stub.GetValue(pb.GetValueArgs(), timeout=1).value


def add(stub, amount):
    stub.AddValue(pb.AddValueArgs(value_to_add=amount), timeout=2)


def suspend(stub):
    stub.Suspend(pb.SuspendArgs(), timeout=1)


def resume(stub):
    stub.Resume(pb.ResumeArgs(), timeout=1)


@pytest.mark.integration
def test_two_of_three_commit_and_isolated_leader_does_not(cluster):
    stubs = cluster([0, 1, 2])
    primary = leader(stubs)
    head = stubs[primary]
    a, b = [s for node, s in stubs.items() if node != primary]
    add(a, 2)
    eventually(lambda: all(get(s) == 2 for s in stubs.values()))
    suspend(a)
    with pytest.raises(grpc.RpcError) as exc:
        get(a)
    assert exc.value.code() == grpc.StatusCode.UNAVAILABLE
    add(b, 1)
    eventually(lambda: get(head) == 3 and get(b) == 3)
    suspend(b)
    add(head, 3)
    time.sleep(1.2)  # Allow several heartbeat rounds to elapse without a quorum.
    assert get(head) == 3
    resume(a)
    eventually(lambda: get(head) == 6 and get(a) == 6)
    resume(b)
    eventually(lambda: get(b) == 6)


@pytest.mark.integration
def test_leader_replacement_and_concurrent_forwarding(cluster):
    stubs = cluster([5, 12, 23])
    old = leader(stubs)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda s: add(s, 1), list(stubs.values()) * 8))
    eventually(lambda: all(get(s) == 24 for s in stubs.values()))
    suspend(stubs[old])
    live = {k: s for k, s in stubs.items() if k != old}
    elected = leader(live)
    add(live[elected], 4)
    eventually(lambda: all(get(s) == 28 for s in live.values()))
    resume(stubs[old])
    assert leader(stubs) == elected
    eventually(lambda: get(stubs[old]) == 28)


@pytest.mark.integration
def test_single_node_resume_restarts_election(cluster):
    stubs = cluster([0])
    node = stubs[0]
    assert leader(stubs) == 0
    suspend(node)
    resume(node)
    assert leader(stubs) == 0
    add(node, 4)
    eventually(lambda: get(node) == 4)
    with pytest.raises(grpc.RpcError) as exc:
        add(node, -1)
    assert exc.value.code() == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.integration
def test_one_vote_per_term_and_no_stale_heartbeats(launch, tmp_path):
    config = tmp_path / "nodes.conf"
    address = f"127.0.0.1:{free_port()}"
    config.write_text(f"0 {address}\n1 127.0.0.1:1\n2 127.0.0.1:2\n")
    launch("raft/node.py", 0, "--config", config, ready="STATE: Follower")
    with grpc.insecure_channel(address) as channel:
        stub = rpc.RaftNodeStub(channel)

        def vote(n, t):
            return stub.RequestVote(
                pb.RequestVoteArgs(candidate_id=n, candidate_term=t), timeout=2
            )

        def beat(n, t, value):
            return stub.AppendEntries(
                pb.AppendEntriesArgs(
                    leader_id=n, leader_term=t, committed_value=value, uncommitted_value=value
                ),
                timeout=2,
            )

        assert vote(1, 4).vote_result
        assert vote(1, 4).vote_result
        assert not vote(2, 4).vote_result
        assert not vote(2, 3).vote_result
        assert beat(1, 4, 9).heartbeat_result
        assert not beat(2, 4, 12).heartbeat_result
        assert not beat(2, 1, 4).heartbeat_result
        assert not beat(9, 8, 24).heartbeat_result
        assert get(stub) == 9
        assert vote(2, 5).vote_result


@pytest.mark.parametrize(("size", "quorum"), [(1, 1), (2, 2), (3, 2), (4, 3), (5, 3), (6, 4)])
def test_majority_and_commit_exact_snapshot(size, quorum):
    handler = Handler(0, {n: f"127.0.0.1:{6000 + n}" for n in range(size)})
    try:
        assert handler.quorum == quorum
        with handler.changed:
            req, _ = handler._prepare()
            if size > 1:
                votes = [
                    pb.RequestVoteResponse(term=1, vote_result=True) for _ in range(quorum - 2)
                ]
                handler._complete(1, "Candidate", req, votes)
                assert handler.state == "Follower"
                req, _ = handler._prepare()
            term = handler.term
            votes = [
                pb.RequestVoteResponse(term=term, vote_result=True) for _ in range(quorum - 1)
            ]
            handler._complete(term, "Candidate", req, votes)
            assert handler.state == "Leader"
            handler.pending = 7
            req, _ = handler._prepare()
            handler.pending = 10
            acks = [
                pb.AppendEntriesResponse(term=term, heartbeat_result=True)
                for _ in range(quorum - 1)
            ]
            if size > 1:
                handler._complete(term, "Leader", req, acks[:-1])
                assert handler.committed == 0
            handler._complete(term, "Leader", req, acks)
            assert handler.committed == 7
            reject = pb.AppendEntriesResponse(term=term + 1, heartbeat_result=False)
            handler._complete(term, "Leader", req, [reject])
            assert handler.state == "Follower" and handler.term == term + 1
    finally:
        handler.close()


@pytest.mark.integration
def test_split_vote_then_failover_over_grpc():
    from demos.election import run

    split, lost, first, paused, second, healed = run()
    assert split["votes"] == [0, 1, 0, 1]
    assert split["roles"].count("Candidate") == 2
    assert lost["roles"] == ["Follower"] * 4
    assert lost["terms"] == [1, 1, 1, 1]
    assert first["roles"] == ["Leader", "Follower", "Follower", "Follower"]
    assert first["terms"] == [2] * 4 and first["values"] == [3] * 4
    assert paused["roles"][0] == "Paused"
    assert second["roles"] == ["Paused", "Follower", "Leader", "Follower"]
    assert second["votes"] == [None, 2, 2, 2]
    assert second["values"] == [None, 5, 5, 5]
    assert healed["terms"] == [3] * 4 and healed["values"] == [5] * 4
    assert healed["roles"] == ["Follower", "Follower", "Leader", "Follower"]

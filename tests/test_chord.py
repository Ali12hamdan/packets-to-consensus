import socket
from contextlib import ExitStack
from itertools import combinations

import chord_pb2 as pb2
import chord_pb2_grpc as rpc
import grpc
import pytest

from chord.ring import CHORD, Ring, Router


def route(ring, start, target):
    hops = [start]
    while True:
        hop = Router(ring, hops[-1]).next_hop(target)
        if hop == hops[-1]:
            return hops
        assert hop not in hops
        hops.append(hop)


def test_all_small_rings_and_every_five_bit_key():
    rings = [Ring(), Ring((30, 2, 8, 11)), Ring((0,)), Ring((30, 28, 27, 4))]
    for n in range(1, 9):
        rings.extend(Ring(ids, 3) for ids in combinations(range(8), n))
    for ring in rings:
        for target in range(ring.size):
            expected = min(ring.members, key=lambda member: (member - target) % ring.size)
            for start in ring.members:
                assert route(ring, start, target)[-1] == expected


def test_example_routes_and_boundaries():
    ring = Ring()
    assert Router(ring, 31).fingers == (2, 2, 16, 16, 16)
    assert ring.get_target_id("Kazan") == 22
    assert route(ring, 2, 22) == [2, 16, 24]
    assert route(ring, 16, ring.get_target_id("chord_week")) == [16, 24, 26, 31]
    assert [route(ring, 24, k)[-1] for k in (31, 0, 1, 2, 3)] == [31, 2, 2, 2, 16]


def port_block(n):
    for _ in range(100):
        with ExitStack() as stack:
            first = stack.enter_context(socket.socket())
            first.bind(("127.0.0.1", 0))
            base = first.getsockname()[1]
            if base + n > 65536:
                continue
            try:
                for i in range(1, n):
                    stack.enter_context(socket.socket()).bind(("127.0.0.1", base + i))
                return base
            except OSError:
                continue
    pytest.fail("Could not reserve a port range")


@pytest.mark.integration
@pytest.mark.parametrize("ids", [CHORD, (11, 0, 27, 6)])
def test_ring_over_grpc(launch, ids):
    ring = Ring(ids, 5, port_block(len(ids)))
    with ExitStack() as stack:
        stubs = []
        logs = {}
        for serial, node_id in enumerate(ids):
            logs[node_id] = launch(
                "chord/node.py",
                serial,
                "--base-port",
                ring.base_port,
                "--ring",
                ",".join(map(str, ids)),
                ready="finger table",
            )
            ch = stack.enter_context(grpc.insecure_channel(ring.address(serial)))
            stubs.append(rpc.ChordStub(ch))
        for serial, node_id in enumerate(ids):
            table = stubs[serial].GetFingerTable(pb2.GetFingerTableMessage(), timeout=3)
            assert table.finger_table == str(list(ring.fingers(node_id)))
        for rpc_method, request in (
            (stubs[0].SaveData, pb2.SaveDataMessage(key="", text="test")),
            (stubs[0].FindData, pb2.FindDataMessage(key="")),
            (stubs[0].RemoveData, pb2.RemoveDataMessage(key="")),
        ):
            with pytest.raises(grpc.RpcError) as error:
                rpc_method(request, timeout=3)
            assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT
        for target in range(32):
            key = chr(64 + (target - 1) % 32)
            assert ring.get_target_id(key) == target
            text = "" if target == 0 else f"value {target}"
            dest = ring.find_successor(target)
            reply = stubs[-1].SaveData(pb2.SaveDataMessage(key=key, text=text), timeout=4)
            assert reply.status and reply.node_id == dest
            for stub in stubs:
                found = stub.FindData(pb2.FindDataMessage(key=key), timeout=4)
                assert found.found and found.node_id == dest and found.data == text
            for ok in (True, False):
                removed = stubs[1].RemoveData(pb2.RemoveDataMessage(key=key), timeout=4)
                assert removed.status == ok and removed.node_id == dest
            assert not stubs[0].FindData(pb2.FindDataMessage(key=key), timeout=4).found
        if ids == CHORD:
            reply = stubs[0].SaveData(pb2.SaveDataMessage(key="Kazan", text="city"), timeout=4)
            assert reply.node_id == 24
            assert "Save from 2 to 16" in logs[2]()
            assert "Save from 16 to 24" in logs[16]()

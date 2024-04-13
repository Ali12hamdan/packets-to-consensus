"""Interactive client for a static Chord ring."""

import argparse

import chord_pb2 as pb2
import chord_pb2_grpc as rpc
import grpc
from ring import topology


def execute(stub, parts):
    match parts:
        case ["get_finger_table"]:
            return stub.GetFingerTable(pb2.GetFingerTableMessage(), timeout=4).finger_table
        case ["save", key, text]:
            res = stub.SaveData(pb2.SaveDataMessage(key=key, text=text), timeout=4)
            if res.status:
                return f"Success, {key} was saved in node {res.node_id}"
            return "Failure, key was not saved"
        case ["find", key]:
            res = stub.FindData(pb2.FindDataMessage(key=key), timeout=4)
            if res.found or res.data:
                return f"Success, {key} was found in node {res.node_id} with data {res.data}"
            return "Failure, data was not found"
        case ["remove", key]:
            res = stub.RemoveData(pb2.RemoveDataMessage(key=key), timeout=4)
            if res.status:
                return f"Success, {key} was removed from node {res.node_id}"
            return "Failure, key was not removed"
        case _:
            return "Commands: connect SERIAL, get_finger_table, save KEY TEXT, find KEY, remove KEY, quit"


def main(ring):
    address = None
    while True:
        try:
            parts = input("> ").strip().split(maxsplit=2)
            if parts == ["quit"]:
                return
            if len(parts) == 2 and parts[0] == "connect":
                address = ring.address(int(parts[1]))
                print(f"Connected To Node {parts[1]}")
            elif address is None:
                print("Connect to a node first with connect SERIAL")
            else:
                with grpc.insecure_channel(address) as channel:
                    print(execute(rpc.ChordStub(channel), parts))
        except (KeyboardInterrupt, EOFError):
            return
        except ValueError as error:
            print(error)
        except grpc.RpcError as error:
            print(f"{error.code().name}: {error.details()}")


if __name__ == "__main__":
    _, ring = topology(argparse.ArgumentParser(description=__doc__))
    main(ring)
    print("Shutting Down")

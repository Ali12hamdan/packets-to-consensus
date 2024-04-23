"""Talk to a counter cluster with a bounded wait for each operation."""

import argparse

import grpc
import raft_pb2 as pb2
import raft_pb2_grpc as rpc


def execute(stub, parts):
    match parts:
        case ["getleader"]:
            leader = stub.GetLeader(pb2.GetLeaderArgs(), timeout=2).leader_id
            return f"GetLeader: [ LeaderID = {leader} ]"
        case ["add", amount]:
            stub.AddValue(pb2.AddValueArgs(value_to_add=int(amount)), timeout=2)
            return "Accepted. Use get to check the committed value."
        case ["get"]:
            value = stub.GetValue(pb2.GetValueArgs(), timeout=2).value
            return f"Get: [ Value = {value} ]"
        case ["suspend"]:
            stub.Suspend(pb2.SuspendArgs(), timeout=2)
            return "Suspended"
        case ["resume"]:
            stub.Resume(pb2.ResumeArgs(), timeout=2)
            return "Resumed"
        case _:
            raise ValueError(
                "Commands: connect HOST:PORT, getleader, add N, get, suspend, resume, quit"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default="127.0.0.1:50000")
    parser.add_argument("command", nargs="*")
    args = parser.parse_args()
    address = args.server
    while True:
        try:
            parts = args.command or input("> ").split()
            match parts:
                case ["quit"]:
                    return
                case ["connect", target]:
                    address = target
                    print(f"Using {address}")
                case _:
                    with grpc.insecure_channel(address) as ch:
                        print(execute(rpc.RaftNodeStub(ch), parts))
        except (KeyboardInterrupt, EOFError):
            return
        except (grpc.RpcError, ValueError) as error:
            message = error.details() if isinstance(error, grpc.RpcError) else str(error)
            if args.command:
                parser.exit(1, f"{message}\n")
            print(message)
        if args.command:
            break


if __name__ == "__main__":
    main()

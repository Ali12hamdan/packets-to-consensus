"""Schedule a four-node split vote, election and failover over loopback gRPC."""

from contextlib import ExitStack

import grpc
import raft_pb2 as pb
import raft_pb2_grpc as rpc

from demos.support import endpoint, execute
from raft.node import Handler


def run():
    # Keep the actual handlers and RPCs. Drive rounds explicitly in place of
    # their background timers so the first two candidacies always coincide.
    with ExitStack() as stack:
        peers = [stack.enter_context(endpoint()) for _ in range(4)]
        addresses = {i: address for i, (_, address) in enumerate(peers)}
        members, clients = [], []
        for i, (server, address) in enumerate(peers):
            member = Handler(i, addresses)
            stack.callback(member.close)
            rpc.add_RaftNodeServicer_to_server(member, server)
            server.start()
            members.append(member)
            channel = stack.enter_context(grpc.insecure_channel(address))
            clients.append(rpc.RaftNodeStub(channel))
        return schedule(members, clients)


def schedule(members, clients):
    steps = []

    def observe(action):
        roles = ["Paused" if m.suspended else m.state for m in members]
        votes = [None if m.suspended else m.voted_for for m in members]
        values = [
            None if m.suspended else c.GetValue(pb.GetValueArgs(), timeout=2).value
            for m, c in zip(members, clients, strict=True)
        ]
        terms = [m.term for m in members]
        steps.append(dict(action=action, roles=roles, votes=votes, values=values, terms=terms))
        print(f"{action:<23} terms {terms}   votes {votes}   committed {values}   {roles}")

    def prepare(i):
        with members[i].changed:
            return members[i]._prepare()

    def finish(i, request, replies):
        member = members[i]
        with member.changed:
            member._complete(member.term, member.state, request, replies)

    def ballot(target, request):
        args, metadata = request
        return clients[target].RequestVote(args, metadata=metadata, timeout=2)

    def elect(i, voters):
        request = prepare(i)
        replies = [ballot(target, request) for target in voters]
        finish(i, request[0], replies)
        if members[i].state != "Leader":
            raise RuntimeError(f"Node {i} failed to get a majority")

    def replicate(i, followers):
        # The second heartbeat advertises the commit made in the first round.
        for _ in range(2):
            request, _ = prepare(i)
            replies = [clients[j].AppendEntries(request, timeout=2) for j in followers]
            finish(i, request, replies)

    first, second = prepare(0), prepare(1)
    left = [ballot(2, first)]
    right = [ballot(3, second)]
    left.extend(ballot(n, first) for n in (1, 3))
    right.extend(ballot(n, second) for n in (0, 2))
    observe("Split the vote")
    finish(0, first[0], left)
    finish(1, second[0], right)
    observe("Neither wins")
    elect(0, (1, 2, 3))
    clients[0].AddValue(pb.AddValueArgs(value_to_add=3), timeout=2)
    replicate(0, (1, 2, 3))
    observe("Elect 0 and add 3")
    clients[0].Suspend(pb.SuspendArgs(), timeout=2)
    observe("Pause leader 0")
    elect(2, (1, 3))
    clients[2].AddValue(pb.AddValueArgs(value_to_add=2), timeout=2)
    replicate(2, (1, 3))
    observe("Elect 2 and add 2")
    clients[0].Resume(pb.ResumeArgs(), timeout=2)
    replicate(2, (0, 1, 3))
    observe("Rejoin node 0")
    return steps


if __name__ == "__main__":
    execute(run, __doc__)

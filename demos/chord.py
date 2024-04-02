"""Follow a key through six real gRPC endpoints with different entry nodes."""

import asyncio
from contextlib import AsyncExitStack

import chord_pb2 as pb
import chord_pb2_grpc as rpc
import grpc

from chord.node import NodeHandler
from chord.ring import Ring
from demos.support import execute


async def scenario():
    ring = Ring()
    visits = []

    class ObservedNode(NodeHandler):
        async def _route(self, action, request, context):
            # One request at a time, all handlers on the same event loop.
            visits.append(self.id)
            return await super()._route(action, request, context)

    async with AsyncExitStack() as stack:
        servers = [grpc.aio.server() for _ in ring.members]
        addresses = []
        for server in servers:
            port = server.add_insecure_port("127.0.0.1:0")
            addresses.append(f"127.0.0.1:{port}")
        stubs = {}
        for i, server in enumerate(servers):
            handler = ObservedNode(ring, i, endpoints=addresses)
            stack.push_async_callback(handler.close)
            rpc.add_ChordServicer_to_server(handler, server)
            await server.start()
            stack.push_async_callback(server.stop, 0)
            channel = await stack.enter_async_context(grpc.aio.insecure_channel(addresses[i]))
            stubs[handler.id] = rpc.ChordStub(channel)

        key, value = "Kazan", "city"
        target = ring.get_target_id(key)
        events = []
        for entry, action, request in (
            (2, "Save", pb.SaveDataMessage(key=key, text=value)),
            (31, "Find", pb.FindDataMessage(key=key)),
            (16, "Remove", pb.RemoveDataMessage(key=key)),
            (25, "Find", pb.FindDataMessage(key=key)),
        ):
            visits.clear()
            method = getattr(stubs[entry], action + "Data")
            reply = await method(request, timeout=4)
            if visits[-1] != ring.find_successor(target) or reply.node_id != visits[-1]:
                raise RuntimeError(f"Incorrect route for {action}")
            if action == "Find":
                result = reply.data if reply.found else "Missing"
            else:
                result = (
                    ("Saved" if action == "Save" else "Removed") if reply.status else "Error"
                )
            events.append(dict(action=action, route=visits.copy(), result=result))
            print(f"{action} {key} via {visits} → {result}")
        if [e["result"] for e in events] != ["Saved", value, "Removed", "Missing"]:
            raise RuntimeError("The key did not complete its expected lifecycle")
        return dict(key=key, value=value, slot=target, events=events)


def run():
    return asyncio.run(scenario())


if __name__ == "__main__":
    execute(run, __doc__)

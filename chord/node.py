"""Serve one static Chord member and forward each request through its fingers."""

import argparse
import asyncio

import chord_pb2 as pb2
import chord_pb2_grpc as rpc
import grpc
from ring import Ring, Router, topology


class NodeHandler(rpc.ChordServicer):
    def __init__(self, ring: Ring, serial: int, *, endpoints: list[str] | None = None):
        self.router = Router(ring, ring.members[serial])
        self.id = self.router.id
        self.data: dict[str, str] = {}
        self.channels = {
            peer: grpc.aio.insecure_channel(
                endpoints[index] if endpoints is not None else ring.address(index)
            )
            for index, peer in enumerate(ring.members)
            if peer in self.router.fingers and peer != self.id
        }
        self.peers = {peer: rpc.ChordStub(ch) for peer, ch in self.channels.items()}

    async def close(self):
        for channel in self.channels.values():
            await channel.close()

    async def _route(self, action, request, context):
        key = request.key
        if not key:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Key cannot be empty")
        target = self.router.ring.get_target_id(key)
        hop = self.router.next_hop(target)
        if hop != self.id:
            print(f"Node {self.id} says: {action} from {self.id} to {hop}")
            call = getattr(self.peers[hop], action + "Data")
            remaining = context.time_remaining()
            try:
                return await call(
                    request, timeout=3 if remaining is None else min(3, remaining)
                )
            except grpc.aio.AioRpcError as exc:
                await context.abort(exc.code(), f"Node {hop}: {exc.details()}")

        # No await during local operations. The event loop serializes mutations.
        if action == "Save":
            self.data[key] = request.text
            print(f"Node {self.id} says: Saved {key}")
            return pb2.NodeResponse(node_id=self.id, status=True)
        found = key in self.data
        if action == "Remove":
            self.data.pop(key, None)
            print(f"Node {self.id} says: {'Removed' if found else 'Missing'} {key}")
            return pb2.NodeResponse(node_id=self.id, status=found)
        print(f"Node {self.id} says: {'Found' if found else 'Missing'} {key}")
        return pb2.DataResponse(data=self.data.get(key, ""), node_id=self.id, found=found)

    async def SaveData(self, request, context):
        return await self._route("Save", request, context)

    async def FindData(self, request, context):
        return await self._route("Find", request, context)

    async def RemoveData(self, request, context):
        return await self._route("Remove", request, context)

    async def GetFingerTable(self, request, context):
        table = str(list(self.router.fingers))
        print(f"Node {self.id} says: Finger table {table}")
        return pb2.FingerTableResponse(finger_table=table)


async def serve(ring: Ring, serial: int):
    server = grpc.aio.server(options=[("grpc.so_reuseport", 0)])
    handler = NodeHandler(ring, serial)
    rpc.add_ChordServicer_to_server(handler, server)
    server.add_insecure_port(ring.address(serial))
    await server.start()
    print(f"Node {handler.id}\t finger table {list(handler.router.fingers)}", flush=True)
    try:
        await server.wait_for_termination()
    finally:
        await server.stop(0)
        await handler.close()


if __name__ == "__main__":
    args, ring = topology(argparse.ArgumentParser(description=__doc__), node=True)
    try:
        asyncio.run(serve(ring, args.serial))
    except KeyboardInterrupt:
        print("Shutting down")

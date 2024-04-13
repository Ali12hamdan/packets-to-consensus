"""Static Chord topology. Process serials follow input order, routing follows ring order."""

import argparse
import zlib
from bisect import bisect_left
from dataclasses import dataclass, field

CHORD = (2, 16, 24, 25, 26, 31)
M = 5


@dataclass(frozen=True)
class Ring:
    members: tuple[int, ...] = CHORD
    bits: int = M
    base_port: int = 5000
    ordered: tuple[int, ...] = field(init=False)

    def __post_init__(self):
        if not 1 <= self.bits <= 31:
            raise ValueError("Choose 1 to 31 identifier bits")
        if not self.members or len(set(self.members)) != len(self.members):
            raise ValueError("Each node needs a distinct ID")
        if not all(0 <= n < self.size for n in self.members):
            raise ValueError(f"Node IDs must be in [0, {self.size})")
        if not 1 <= self.base_port <= 65536 - len(self.members):
            raise ValueError("The chosen port range is invalid")
        object.__setattr__(self, "ordered", tuple(sorted(self.members)))

    @property
    def size(self):
        return 1 << self.bits

    def address(self, serial: int) -> str:
        if not 0 <= serial < len(self.members):
            raise ValueError("Unknown node serial")
        return f"127.0.0.1:{self.base_port + serial}"

    def get_target_id(self, key: str) -> int:
        return zlib.adler32(key.encode()) % self.size

    def find_successor(self, target: int) -> int:
        index = bisect_left(self.ordered, target % self.size)
        return self.ordered[index % len(self.ordered)]

    def find_predecessor(self, target: int) -> int:
        return self.ordered[bisect_left(self.ordered, target % self.size) - 1]

    def fingers(self, node_id: int) -> tuple[int, ...]:
        return tuple(self.find_successor(node_id + (1 << i)) for i in range(self.bits))

    def contains(self, left: int, value: int, right: int) -> bool:
        """The clockwise interval (left, right] spans the ring if both ends coincide."""
        return left == right or 0 < (value - left) % self.size <= (right - left) % self.size


class Router:
    def __init__(self, ring: Ring, node_id: int):
        if node_id not in ring.members:
            raise ValueError("Node is outside this ring")
        self.ring = ring
        self.id = node_id
        self.predecessor = ring.find_predecessor(node_id)
        self.fingers = ring.fingers(node_id)

    def next_hop(self, target: int) -> int:
        if self.ring.contains(self.predecessor, target, self.id):
            return self.id
        successor = self.fingers[0]
        if self.ring.contains(self.id, target, successor):
            return successor
        # Every hop must advance clockwise without jumping over the target.
        for finger in reversed(self.fingers):
            if finger != self.id and self.ring.contains(self.id, finger, target):
                return finger
        return successor


def topology(parser: argparse.ArgumentParser, node=False):
    if node:
        parser.add_argument("serial", type=int, help="Zero-based position in --ring")
    parser.add_argument(
        "--ring", default=",".join(map(str, CHORD)), help="Comma-separated Chord IDs"
    )
    parser.add_argument("--bits", type=int, default=M)
    parser.add_argument("--base-port", type=int, default=5000)
    args = parser.parse_args()
    try:
        ring = Ring(tuple(int(n) for n in args.ring.split(",")), args.bits, args.base_port)
        if node:
            ring.address(args.serial)
    except ValueError as exc:
        parser.error(str(exc))
    return args, ring

"""Serve one comma-separated list per TCP connection."""

import argparse
import random
import socket
import socketserver
import threading

NUMBER_COUNT = 250_000
LIMIT = 999_999_999


class NumberHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(30)
        draw = random.Random().randint
        try:
            # Bound peak memory per connection even for very large lists.
            for start in range(0, self.server.numbers, 8192):
                count = min(8192, self.server.numbers - start)
                block = ",".join(str(draw(-LIMIT, LIMIT)) for _ in range(count))
                self.request.sendall((("," if start else "") + block).encode("ascii"))
        except OSError as error:
            print(f"Disconnected {self.client_address}: {error}")
            return
        print(f"Sent a file to {self.client_address}")


class NumberServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    request_queue_size = socket.SOMAXCONN

    def __init__(self, address, numbers=NUMBER_COUNT, max_clients=16):
        if numbers <= 0 or max_clients <= 0:
            raise ValueError("Both numbers and max_clients must be positive")
        self.numbers = numbers
        self.slots = threading.BoundedSemaphore(max_clients)
        super().__init__(address, NumberHandler)

    def process_request(self, request, client_address):
        self.slots.acquire()
        try:
            # ThreadingTCPServer starts a worker and immediately returns to accept().
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=12345)
    parser.add_argument("--numbers", type=int, default=NUMBER_COUNT)
    parser.add_argument("--max-clients", type=int, default=16)
    args = parser.parse_args()
    with NumberServer((args.host, args.port), args.numbers, args.max_clients) as server:
        host, port = server.server_address
        print(f"Listening on {host}:{port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Server shutting down...")

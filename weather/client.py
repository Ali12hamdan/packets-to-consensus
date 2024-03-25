"""Query the reporter once or use the interactive prompt."""

import argparse

import zmq
from streams import REPORTER


def ask(endpoint: str, query: str):
    with zmq.Context() as ctx, ctx.socket(zmq.REQ) as sock:
        sock.setsockopt(zmq.LINGER, 0)
        sock.connect(endpoint)
        sock.send_string(query)
        if not sock.poll(3000):
            raise TimeoutError("Weather service did not respond")
        return sock.recv_string()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default=REPORTER)
    parser.add_argument("query", nargs="?", choices=("Weather", "Fashion"))
    args = parser.parse_args()
    try:
        while True:
            request = args.query or input("Enter your query (Fashion/Weather): ").strip()
            if request not in {"Fashion", "Weather"}:
                print("Choose Weather or Fashion.")
                continue
            print(ask(args.server, request))
            if args.query:
                break
    except (KeyboardInterrupt, EOFError):
        print("Terminating client")
    except TimeoutError as error:
        parser.exit(1, f"{error}\n")

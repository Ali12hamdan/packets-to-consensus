# Run the six systems

[Overview](README.md) · [Verification notes](VERIFICATION.md)

On Linux, install [uv](https://docs.astral.sh/uv/) and GNU Make. Use Python 3.11–3.14.
From the repository root, run `make setup`. This creates `.venv` and generates
client and server bindings for the three gRPC services.

For a first run in one terminal, use `make demo`. It starts a temporary
three-node counter, pauses two followers and brings them back. The leader
keeps reading 3 while isolated and commits 6 when a follower returns.
The command stops all three processes at the end.

| Transport | Request and reply | Distributed state |
| --- | --- | --- |
| [UDP transfer](#reliable-udp) | [Weather streams](#weather-streams) | [Chord](#chord) |
| [TCP sorting](#concurrent-tcp) | [Multiplayer games](#multiplayer-tic-tac-toe) | [Replicated counter](#replicated-counter) |

## Run individual systems

In each terminal, change to this directory and run `source .venv/bin/activate`. Keep the server running in one terminal and open another for the client. Press Ctrl+C to stop the server. These examples use loopback and plaintext protocols. Use them on a trusted local machine.

### Reliable UDP

```sh
# Server
python udp_transfer/server.py 8080 4 --host 127.0.0.1 --directory received
```

```sh
# Client
python udp_transfer/client.py 127.0.0.1:8080 README.md
cmp README.md received/README.md
```

The second positional argument limits simultaneous uploads. A transfer uses the original filename and replaces an existing destination only after receiving the advertised byte count. The server defaults to the current directory and all interfaces when the flags are omitted. Use a dedicated output directory.

### Concurrent TCP

```sh
# Server
python tcp_sort/server.py --host 127.0.0.1 --numbers 10000
```

```sh
# Client
python tcp_sort/client.py --numbers 10000 --files 8 --threads 4 --processes 2 --output build/lists
```

Both sides must agree on the list length. Look in `build/lists/unsorted_files` and `build/lists/sorted_files` for matching file numbers. The client prints download and sort times separately.

### Weather streams

```sh
# Station and both processors
make weather
```

```sh
# Client, after the first sample
python weather/client.py Weather
python weather/client.py Fashion
```

The publisher sends two topics every two seconds on port 5555. The reporter serves queries on 5556. Each processor logs only its own topic. The CO2 alert uses a simulated threshold and is for demonstration only.

### Multiplayer Tic-Tac-Toe

```sh
# Server
python tic_tac_toe/server.py 5050 --host 127.0.0.1
```

```sh
# Player one creates a game
python tic_tac_toe/client.py 127.0.0.1:5050 X
```

```sh
# Player two uses the ID printed in the first player's terminal
python tic_tac_toe/client.py 127.0.0.1:5050 O --game 1
```

Cross plays first. Cells are numbered left to right, then top to bottom. Try the sequence X5, O1, X3, O2, X7 to win on the diagonal.

### Chord

Start the six-node ring with `make chord`. In another terminal run `python chord/client.py` and enter these commands.

```text
connect 0
save Kazan city
connect 2
get_finger_table
find Kazan
remove Kazan
quit
```

Client connections use zero-based process serials. Serial 0 is Chord ID 2. Watch the node logs as the save travels from 2 through 16 to 24. A custom ring can be started with `python launch.py chord --ring 11,0,27,6 --bits 5 --base-port 6100`. Use the same options on the client.

### Replicated counter

Start three nodes with `make raft`. Allow a few seconds for the first election. In a second terminal run `python raft/client.py`.

```text
connect 127.0.0.1:50000
getleader
add 2
get
```

An accepted increment can still be pending. Repeat `get` to see the committed result. Connections can target any member. The [configuration](raft/config.conf) maps IDs 0, 1 and 2 to ports 50000, 50001 and 50002.

To try failover, connect to the reported leader and enter `suspend`. Connect to another member and run `getleader` after the next election. Reconnect to the original leader and enter `resume`. It rejoins as a follower. Enter `quit` to leave the client.

## Troubleshooting

- If a Python import fails, check that `which python` points into `.venv`. Run `make setup` again after changing a schema.
- If an address is busy, stop the earlier server or choose another port on both the client and the server. For the counter, pass `--config PATH` to `python launch.py raft` with a copy of the peer list.
- If a weather query returns no data, allow the subscriber to connect and wait for the next measurement. A paused publisher will eventually leave the window empty.

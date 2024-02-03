# Verification notes

The suite runs Python programs in separate processes on loopback. It uses temporary storage and preselected inputs where timing or message order matters. Each network test shuts down its own servers. The default runs remove generated data. The manual examples in the [run guide](RUN.md) keep their output for inspection.

[View automated checks](https://github.com/Ali12hamdan/packets-to-consensus/actions/workflows/verify.yml) · [Source history](docs/history.md)

## Reproduce the checks

| Command | Scope |
| --- | --- |
| `make setup` | Install the locked environment and compile all three gRPC schemas |
| `make check` | Check formatting, lint and run the entire test suite |
| `.venv/bin/python -m pytest -m "not integration"` | Fast checks of local logic |
| `.venv/bin/python -m pytest -m integration` | Real sockets, client requests and failure scenarios |
| `make demo` | Reproduce the [three-node trace](docs/evidence/quorum.json) on temporary ports |
| `make full` | Separate 100-file TCP run with an independent check of every sorted output |

On Linux, all 35 tests passed under CPython 3.11.15, 3.12.13 and 3.14.6. A clean setup regenerated the bindings from the schemas before testing. The original clients were also exercised separately against the revised programs. They are outside this source tree.

## UDP transfer

The server reads 20,480-byte datagrams. Only the start header is decoded. A data payload may contain zero bytes, invalid UTF-8 and the separator itself. The receiver tracks the next sequence bit per sender. Duplicate packets receive another acknowledgement without a second write. The final acknowledgement remains available after the sender's active slot is released.

The [loss test](tests/test_udp.py) delays traffic by 1.1 seconds **in each direction** and discards a data packet, a regular acknowledgement and a final acknowledgement. It checks every received byte and counts the completion log entries. A separate run used the original client with a 64,511-byte PNG. After 12 retransmissions, the output matched the input byte for byte.

An upload is staged next to the destination and atomically renamed on completion. Idle partial transfers expire after 60 seconds. Final acknowledgement records also expire and have a capacity limit. For a zero-byte upload the start packet is also the last packet. While the completion record exists, repeating the same empty filename from the same sender address and port is treated as a retry. The packet format cannot distinguish an intentional identical upload in that interval. Use a fresh socket to start a new one. The one-bit protocol assumes a packet cannot arrive a full sequence cycle late. It has no transfer identifier or authentication.

## TCP sorting

The [server](tcp_sort/server.py) caps live worker threads independently of the listen backlog. A barrier test requires two connections to enter their handlers together. The client queues filenames, streams each response to a temporary file and uses a separate pool of processes for sorting. It retries interrupted transfers and fails the run if a worker cannot finish.

One Linux loopback comparison used 100 lists of 250,000 random integers per run on the same server.

| Client | Download | Numeric sort |
| --- | ---: | ---: |
| Original sequential reference | 20.317 s | 13.087 s |
| Revised client with six download threads and four sort processes | 8.744 s | 5.250 s |

Both runs produced 100 matching input and output pairs. These are individual measurements on different random inputs. The change includes buffering and file handling as well as concurrency. The sequential reference is outside this tree. The [full check](scripts/full_sort.py) repeats the revised workload.

## Weather streams

The [publisher](weather/weather_station.py) sends timestamped JSON under separate weather and CO2 topics. Each ZeroMQ socket stays on its owning thread. The query handler locks the window and removes expired samples before calculating the mean. This works even if the station pauses or a measurement arrives out of order.

[Tests](tests/test_weather.py) check the exclusive 30-second cutoff, empty windows, topic separation, both log files, invalid queries and the clothing thresholds. A reading of 400 produces no alert. A reading of 400.1 produces one. The example uses local wall-clock timestamps, so separate hosts would need consistent clocks and timezones.

## Multiplayer games

A registry lock protects ID allocation. Each match has its own lock for validation and update. The [server](tic_tac_toe/server.py) publishes a new protobuf snapshot for each accepted move so serialization of an older response remains safe.

The [concurrency test](tests/test_games.py) races 128 opening requests across 16 games and checks that every game records exactly one move. Other tests cover both winning marks, all eight winning lines, draws, error codes, logging and field presence. Finished games have no turn. A draw omits the winner. The service stores games in memory and trusts the mark supplied by each player.

## Chord routing

The [router](chord/ring.py) compares clockwise distances modulo the ring size. The owner of a key is the first member at or after its identifier, wrapping to the first node when needed. For the default ring, node 2 owns IDs 0, 1 and 2. Node 31 owns ID 31.

The [routing checks](tests/test_chord.py) compare each path against an independent nearest-clockwise calculation and reject cycles. They cover all 255 nonempty subsets of an eight-position ring. Live gRPC runs cover every key position on two 32-position rings, including empty values and repeated removal.

| Operation | Key ID | Route |
| --- | ---: | --- |
| Save `Kazan` via serial 0 | 22 | 2 → 16 → 24 |
| Save `chord_week` via serial 1 | 28 | 16 → 24 → 26 → 31 |

Membership is fixed at startup. Each key has one in-memory owner. An unavailable hop returns an RPC error. There is no background rebalancing or replication.

## Replicated counter

The [node](raft/node.py) requires `floor(N / 2) + 1` votes or acknowledgements, including itself exactly once. It sends peer requests in parallel with deadlines and releases the state lock during network calls. A reply can advance the committed value only to the snapshot acknowledged in that round. A later addition waits for its own majority.

| Three-node scenario | Proposed total | Committed total |
| --- | ---: | ---: |
| All nodes available, add 2 through a follower | 2 | 2 |
| One follower suspended, add 1 | 3 | 3 |
| Both followers suspended, add 3 | 6 | 3 |
| One follower returns and acknowledges the proposal | 6 | 6 |

The [recorded run](docs/evidence/quorum.json) contains the five observations behind the [quorum replay](https://ali12hamdan.github.io/packets-to-consensus/#quorum). Each row lists the committed values reported by the leader, follower A and follower B, in that order. A suspended node returns `UNAVAILABLE` and appears as `null`. Elapsed times begin after the election and vary between runs. To capture a new trace, use `.venv/bin/python raft/demo.py --output /tmp/quorum.json` after setup.

The [tests](tests/test_raft.py) also cover concurrent additions, stale terms, repeated votes, failed elections, leader replacement, a single node resuming and cluster sizes one through six. In a separate five-node run, the current leader and one follower were suspended in each of four rounds. All five counters agreed after every recovery.

This is a fixed-membership, in-memory counter. Only nonnegative increments fitting a signed 32-bit total are accepted. Nodes exchange snapshot freshness in optional vote metadata while keeping the original [protocol](raft/raft.proto) unchanged. A successful add means the leader accepted a proposal. Reads return the contacted node's latest committed total, which can lag during replication. An uncommitted proposal may be lost on failover. The implementation has no durable log, linearizable read protocol or client retry deduplication.

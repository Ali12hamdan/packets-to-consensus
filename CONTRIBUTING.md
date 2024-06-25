# Contributing

Run `make setup` from the repository root on Linux. For commands to start
individual servers and clients, see the [run guide](RUN.md).

## Change a protocol

1. Reproduce the behavior in the matching file under [tests](tests/). Use temporary paths and loopback ports for new network tests. Mark tests that start processes or open sockets with `@pytest.mark.integration`.
2. Edit the Python implementation and, when needed, the service's `.proto` schema. Preserve existing message field numbers. Run `make proto` to refresh generated bindings locally.
3. Run `make check`. While iterating, use a focused command such as `.venv/bin/python -m pytest -q tests/test_chord.py`.
4. Update the [verification notes](VERIFICATION.md) if the guarantees change. For TCP workload changes run `make full`. For replication changes run `make demo` and compare the committed values.

## Work on the explorer

```sh
make site
python3 -m http.server 8000 --bind 127.0.0.1 --directory build/site
```

Open [the local preview](http://127.0.0.1:8000). The [site builder](scripts/site.py)
enumerates every entry node and slot with the same router used by the servers.
It loads the [counter trace](docs/evidence/quorum.json) from a recorded run.

With Google Chrome installed, `make browser` checks the static site in a headless
browser. Use `make cover` to refresh the repository preview after visual changes.
The [cover styles](docs/cover.css) frame the same diagram used on the live page.

## Review checklist

Describe the observable behavior, include commands to reproduce it and
identify any limitations. Keep temporary transfers, generated code and
machine-specific logs outside the change.

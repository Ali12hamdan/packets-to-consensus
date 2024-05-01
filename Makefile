.PHONY: setup proto lint test check full

setup:
	uv sync --locked
	$(MAKE) proto

PY := .venv/bin/python

proto:
	@set -e; for dir in $(patsubst %/,%,$(dir $(wildcard */*.proto))); do \
		$(PY) -m grpc_tools.protoc -I$$dir --python_out=$$dir --pyi_out=$$dir \
			--grpc_python_out=$$dir $$dir/*.proto; \
	done

lint:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .

test: proto
	$(PY) -m pytest -q

check: lint test

full:
	$(PY) scripts/full_sort.py

.PHONY: weather chord raft
weather:
	$(PY) launch.py weather

chord raft: proto
	$(PY) launch.py $@

.PHONY: demo
demo: proto
	$(PY) raft/demo.py

.PHONY: site
site:
	python3 -m scripts.site

.PHONY: browser cover
browser: site
	uv run --locked --group browser python -m scripts.browser

cover: site
	uv run --locked --group browser python -m scripts.browser --cover

.PHONY: help
help:
	@echo "make setup    Install locked dependencies and compile gRPC schemas"
	@echo "make demo     Run a three-node loss-of-quorum scenario"
	@echo "make check    Run Ruff and all unit and network tests"
	@echo "make full     Sort and verify 25 million integers over TCP"
	@echo "make weather  Start the publisher and both subscribers"
	@echo "make chord    Start a six-node hash ring"
	@echo "make raft     Start a three-node replicated counter"
	@echo "make site     Build the static explorer in build/site"
	@echo "make browser  Exercise the site in local Chrome"
	@echo "make cover    Refresh the repository preview image"
	@echo "See RUN.md for the server and client commands for each system."

# Standalone demos import generated bindings from each service directory.
DEMO := PYTHONPATH=chord:raft:tic_tac_toe:weather $(PY) -m
.PHONY: demo-election
demo-election: proto
	$(DEMO) demos.election $(ARGS)

.PHONY: demo-tcp benchmark
demo-tcp:
	$(PY) -m demos.tcp --quick $(ARGS)

benchmark:
	$(PY) -m demos.tcp $(ARGS)

.PHONY: demo-udp
demo-udp:
	$(DEMO) demos.udp $(ARGS)

.PHONY: demo-weather
demo-weather:
	$(DEMO) demos.weather $(ARGS)

.PHONY: demo-games
demo-games: proto
	$(DEMO) demos.games $(ARGS)

.PHONY: demo-chord demo-raft demos
demo-chord: proto
	$(DEMO) demos.chord $(ARGS)

demo-raft: demo demo-election

demos: demo-udp demo-tcp demo-weather demo-games demo-chord demo-raft

.PHONY: screenshots
screenshots: site
	uv run --locked --group browser python -m scripts.browser --screenshots

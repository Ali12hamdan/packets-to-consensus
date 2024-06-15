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

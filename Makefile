PY := .venv/bin/python

.PHONY: setup lint test check

setup:
	uv sync --locked

lint:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .

test:
	$(PY) -m pytest -q

check: lint test

.PHONY: full
full:
	$(PY) scripts/full_sort.py

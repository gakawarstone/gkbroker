.PHONY: dev build test bench

dev:
	blood run

build:
	blood build -o ./gkbroker

test: build
	blood check
	blood lint
	blood test
	uv run pytest

# Add NAME=COMMAND servers to compare against, see bench/run.py.
bench: build
	python3 bench/run.py blood=./gkbroker $(SERVERS)

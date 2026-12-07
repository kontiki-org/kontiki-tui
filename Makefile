.PHONY: install run shell test test-observer cov fmt lint check clean stack-up stack-down run-simple-event-example run-rpc-example

PY ?= poetry run python

install:
	$(PY) -m pip install -U pip setuptools wheel
	poetry install

run:
	poetry run kontiki-tui

shell:
	poetry shell

test:
	$(PY) -m pytest -q

test-observer:
	$(MAKE) -C observer test

fmt:
	$(PY) -m isort . --skip observer
	$(PY) -m black . --extend-exclude observer

lint:
	$(PY) -m flake8 . --exclude .venv,dist,build,observer --jobs 1

check: fmt lint

clean:
	rm -rf .venv .mypy_cache .pytest_cache .ruff_cache .coverage dist build

run-simple-event-example:
	@echo "Running simple event example..."
	PYTHONPATH=. $(PY) -m examples.simple_example

run-rpc-example:
	@echo "Running RPC example..."
	PYTHONPATH=. $(PY) -m examples.rpc_example


# -----------------------------------------------------------------------------
# Docker stack (LavinMQ + GHCR registry, monitor, Boomerang + example services)
# -----------------------------------------------------------------------------
stack-up:
	mkdir -p logs observer/data
	@if [ ! -w logs ] || [ ! -w observer/data ]; then \
		echo "logs/ or observer/data is not writable by $$(id -un)."; \
		echo "sudo chown -R $$(id -u):$$(id -g) logs observer/data"; \
		exit 1; \
	fi
	UID=$$(id -u) GID=$$(id -g) docker compose -f docker-compose.stack.yaml up -d --build

stack-down:
	docker compose -f docker-compose.stack.yaml down

PYTHON ?= python

.PHONY: install test run lint

install:
	$(PYTHON) -m pip install -r requirements.txt

test:
	$(PYTHON) -m pytest

run:
	$(PYTHON) -m uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

lint:
	$(PYTHON) -m ruff check src tests

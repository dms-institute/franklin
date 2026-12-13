.PHONY: test benchmark
PYTHON ?= python3

test:
	$(PYTHON) -m pytest

benchmark:
	PYTHONPATH=src $(PYTHON) -m physical_agent benchmark benchmarks/printer_axis/scenario.json --episodes 12

# Standard-library protocol tests and compiled model gate/dial checks; no RF hardware.
PYTHON ?= python3
.PHONY: all test
all: test
test:
	$(PYTHON) -m unittest discover -s . -p 'test_*.py'

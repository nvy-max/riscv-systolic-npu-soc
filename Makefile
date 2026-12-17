.DEFAULT_GOAL := check
.NOTPARALLEL:
FIG_PY ?= $(if $(wildcard $(HOME)/.venvs/tinyriscv-digits/bin/python),$(HOME)/.venvs/tinyriscv-digits/bin/python,python3)
.PHONY: all prepare check npu difftest sweep figures audit ppa ai-demo pnr
all: check
prepare:
	python3 tools/prepare.py --isa
ppa: prepare
	$(MAKE) -C sim/upgrade ppa-check
ai-demo: prepare
	$(MAKE) -C sim/upgrade ai-check
pnr: prepare
	$(MAKE) -C sim/upgrade pnr
check: npu difftest sweep
npu:
	$(MAKE) -C sim/upgrade all
	python3 -c "from pathlib import Path as P; import sys; sys.exit(0 if P('docs/npu_profile.csv').read_bytes().splitlines() == P('sim/upgrade/build/profile.csv').read_bytes().splitlines() else 'SoC profile mismatch')"
difftest:
	bash tools/run_difftest.sh
sweep:
	$(MAKE) -C sim/upgrade sweep
figures:
	$(FIG_PY) tools/plot_benchmarks.py
	$(FIG_PY) tools/plot_ppa.py
audit:
	python3 tools/audit_release.py

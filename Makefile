.DEFAULT_GOAL := check
.NOTPARALLEL:
.PHONY: check npu difftest sweep figures audit
check: npu difftest sweep
npu:
	$(MAKE) -C sim/upgrade all
	python3 -c "from pathlib import Path as P; import sys; sys.exit(0 if P('docs/npu_profile.csv').read_bytes().splitlines() == P('sim/upgrade/build/profile.csv').read_bytes().splitlines() else 'SoC profile mismatch')"
difftest:
	bash tools/run_difftest.sh
sweep:
	$(MAKE) -C sim/upgrade sweep
figures:
	python3 tools/plot_benchmarks.py
audit:
	python3 tools/audit_release.py

.DEFAULT_GOAL := all
.NOTPARALLEL:
.PHONY: all tools synth route report render verify archive
tools:
	bash prepare.sh
synth: tools
	python3 -B synth4.py
route: synth
	bash run.sh route
report:
	bash run.sh report
render:
	bash run.sh render
verify:
	bash run.sh verify
archive:
	python3 check_archive.py
all: route
	bash run.sh report
	bash run.sh render
	bash run.sh verify

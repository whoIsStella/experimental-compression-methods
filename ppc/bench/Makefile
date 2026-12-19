PYTHON ?= python3
CORPUS ?= bench/corpus
OUT ?= out_bench
PPC ?= ./build/ppc
WARMUPS ?= 1
TRIALS ?= 5
BASELINES ?= gzip,zstd

.PHONY: bench bench-warm bench-test corpus

bench:
	$(PYTHON) bench/run.py --corpus "$(CORPUS)" --outdir "$(OUT)" --ppc "$(PPC)" --baselines "$(BASELINES)" --warmups $(WARMUPS) --trials $(TRIALS)

bench-warm: WARMUPS = 2
bench-warm: TRIALS = 7
bench-warm: bench

bench-test:
	$(PYTHON) -m unittest discover -s bench -p test_benchmark.py -v

corpus:
	$(PYTHON) bench/generate_fixture_corpus.py "$(CORPUS)"

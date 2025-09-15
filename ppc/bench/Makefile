CORPUS ?= corpora/mix
OUT    ?= out_bench
PPC    ?= ./ppc

bench:
\tpython3 bench/run.py --corpus $(CORPUS) --outdir $(OUT) --ppc $(PPC) --use-perf

bench-warm:
\tpython3 bench/run.py --corpus $(CORPUS) --outdir $(OUT) --ppc $(PPC) --use-perf --warmups 2 --trials 7
	
STREAM_CHUNK ?= 64
ENERGY ?= 0

bench-stream:
\tpython3 bench/run.py --corpus $(CORPUS) --outdir $(OUT) --ppc $(PPC) --stream --chunk-kib $(STREAM_CHUNK) $(if $(findstring 1,$(ENERGY)),--use-perf --energy,)

bench-energy:
\tpython3 bench/run.py --corpus $(CORPUS) --outdir $(OUT) --ppc $(PPC) --use-perf --energy


plots:
\t@echo "Plots live in $(OUT)/plots and embedded in $(OUT)/weissman_dashboard.md"

clean:
\trm -rf $(OUT)

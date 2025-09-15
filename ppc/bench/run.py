#!/usr/bin/env python3
import argparse, json, math, os, shutil, subprocess, time, select, sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ----------------------------
# Small utils
# ----------------------------
def has_cmd(name:str)->bool:
    return shutil.which(name) is not None

def run_blocking(cmd:list[str]):
    t0 = time.perf_counter()
    cp = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    dt = time.perf_counter() - t0
    return dt, cp.returncode, cp.stdout, cp.stderr

def weissman(r_c, t_c, r_b, t_b):
    if r_c <= 1 or r_b <= 1 or t_c <= 0 or t_b <= 0:
        return float("nan")
    return (math.log(r_c)/t_c) / (math.log(r_b)/t_b)

def percentile(arr, p):
    if len(arr)==0: return float("nan")
    return float(np.percentile(arr, p))

def mib_per_s(nbytes, seconds):
    if seconds <= 0: return float("inf")
    return (nbytes / (1<<20)) / seconds

# ----------------------------
# perf stat helpers (Linux)
# ----------------------------
DEF_EVENTS = [
    "task-clock", "cycles", "instructions", "branches", "branch-misses",
    "cache-references", "cache-misses", "LLC-loads", "LLC-load-misses"
]
ENERGY_EVENTS = ["power/energy-cores/", "power/energy-pkg/"]   # Joules if available

def perf_stat(cmd:list[str], want_energy:bool) -> dict:
    if not has_cmd("perf"):
        return {}
    events = DEF_EVENTS + (ENERGY_EVENTS if want_energy else [])
    perf_cmd = ["perf", "stat", "-x,", "-e", ",".join(events), "--"] + cmd
    cp = subprocess.run(perf_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    metrics = {}
    for line in cp.stderr.splitlines():
        parts = line.strip().split(",")
        # format: <value>,<unit>,<event>,...
        if len(parts) < 3: 
            continue
        val, unit, name = parts[:3]
        try:
            metrics[name] = float(val)
        except:
            # Some counters may report <not supported>
            pass
    if metrics.get("LLC-loads", 0) > 0:
        metrics["llc_miss_pct"] = 100.0 * metrics.get("LLC-load-misses", 0) / metrics["LLC-loads"]
    if metrics.get("cycles", 0) > 0:
        metrics["ipc"] = metrics.get("instructions", 0) / metrics["cycles"]
    return metrics

def time_cmd(cmd:list[str], warmups:int, trials:int, use_perf:bool, want_energy:bool):
    # Warmups (don’t collect stats)
    for _ in range(max(0, warmups)):
        _ = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    times = []
    perf_aggr = []
    for _ in range(trials):
        if use_perf:
            t0 = time.perf_counter()
            m = perf_stat(cmd, want_energy)
            dt = time.perf_counter() - t0
            # Prefer task-clock as CPU time proxy if present
            if "task-clock" in m and m["task-clock"]>0:
                m["elapsed_ms"] = m["task-clock"]  # CPU ms
            times.append(dt)
            perf_aggr.append(m)
        else:
            dt, rc, *_ = run_blocking(cmd)
            times.append(dt)
    return np.array(times), perf_aggr

# ----------------------------
# Streaming mode (TTFB)
# ----------------------------
def stream_encode_with_ttfb(ppc_path:str, infile:Path, out_path:Path, chunk_kib:int):
    """
    Run:  ppc c - -   (read stdin, write stdout)
    We feed infile to stdin in chunks; we read the first byte from stdout to measure TTFB.
    We also drain the whole stream to out_path (or /dev/null).
    Returns: (elapsed_s, ttfb_s, returncode)
    """
    chunk = chunk_kib * 1024
    # Use stdout PIPE so we can detect first byte
    proc = subprocess.Popen(
        [ppc_path, "c", "-", "-"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0
    )

    t0 = time.perf_counter()
    ttfb = None
    first_byte_seen = False

    with open(infile, "rb") as f, open(out_path, "wb") as sink:
        # Use non-blocking poll on stdout for TTFB
        stdout_fd = proc.stdout.fileno()
        os.set_blocking(stdout_fd, False)

        while True:
            data = f.read(chunk)
            if not data:
                proc.stdin.close()
                break
            proc.stdin.write(data)
            proc.stdin.flush()

            # After each chunk, check if any byte is ready on stdout
            ready, _, _ = select.select([stdout_fd], [], [], 0)
            if ready:
                try:
                    buf = proc.stdout.read(65536)
                    if buf:
                        if not first_byte_seen:
                            ttfb = time.perf_counter() - t0
                            first_byte_seen = True
                        sink.write(buf)
                except BlockingIOError:
                    pass

        # Drain remaining stdout
        while True:
            try:
                buf = proc.stdout.read(65536)
                if not buf:
                    break
                if not first_byte_seen and buf:
                    ttfb = time.perf_counter() - t0
                    first_byte_seen = True
                sink.write(buf)
            except BlockingIOError:
                break

    rc = proc.wait()
    elapsed = time.perf_counter() - t0
    return elapsed, (ttfb if ttfb is not None else float("nan")), rc

# ----------------------------
# Pareto frontier (convex hull)
# ----------------------------
def pareto_front(points):
    """
    points: list of (x, y) = (speed, ratio)
    Returns points on the upper-right convex frontier using monotone chain.
    """
    P = sorted(points)  # sort by x (speed), then y
    if len(P) <= 1:
        return P
    def cross(o,a,b): return (a[0]-o[0])*(b[1]-o[1]) - (a[1]-o[1])*(b[0]-o[0])
    lower=[]
    for p in P:
        while len(lower)>=2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper=[]
    for p in reversed(P):
        while len(upper)>=2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    # Keep only the "north-east" frontier (increasing speed & ratio)
    hull = sorted(set(hull))
    filtered=[]
    best_y=-1.0
    for x,y in hull:
        if y > best_y:
            filtered.append((x,y))
            best_y = y
    return filtered

# ----------------------------
# Main
# ----------------------------
def main():
    ap = argparse.ArgumentParser(description="PPC bench: real-world metrics (perf, energy, TTFB, Pareto frontier).")
    ap.add_argument("--corpus", required=True, help="Folder with input files (non-recursive).")
    ap.add_argument("--outdir", default="out_bench", help="Output directory.")
    ap.add_argument("--ppc", default="./ppc", help="Path to ppc CLI.")
    ap.add_argument("--impl", choices=["cpp","rust"], default="cpp")
    ap.add_argument("--core", choices=["lz","bitplane"], default="lz")
    ap.add_argument("--warmups", type=int, default=1)
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--use-perf", action="store_true", help="Use Linux perf stat.")
    ap.add_argument("--energy", action="store_true", help="Also collect RAPL energy via perf (if supported).")
    ap.add_argument("--baselines", default="gzip,zstd", help="Comma-separated: gzip,zstd")
    ap.add_argument("--stream", action="store_true", help="Enable streaming test (chunked stdin/stdout) with TTFB.")
    ap.add_argument("--chunk-kib", type=int, default=64, help="Chunk size for streaming mode.")
    args = ap.parse_args()

    outdir = Path(args.outdir); outdir.mkdir(parents=True, exist_ok=True)
    plots_dir = outdir / "plots"; plots_dir.mkdir(exist_ok=True)
    results_path = outdir / "metrics.jsonl"
    dash_path = outdir / "weissman_dashboard.md"

    files = [p for p in Path(args.corpus).glob("*") if p.is_file()]
    if not files:
        print("No files found in corpus."); return

    baselines = set([b.strip() for b in args.baselines.split(",") if b.strip()])
    have_gzip = "gzip" in baselines and has_cmd("gzip")
    have_zstd = "zstd" in baselines and has_cmd("zstd")

    rows=[]
    for f in files:
        size_in = f.stat().st_size
        out_ppc = outdir / f"{f.name}.ppc"

        # -------- Candidate: Encode --------
        if not args.stream:
            enc_cmd = [args.ppc, "c", str(f), str(out_ppc)]
            enc_times, enc_perf = time_cmd(enc_cmd, args.warmups, args.trials, args.use_perf, args.energy)
            ttfb = float("nan")
        else:
            # Streaming encode with TTFB; run once per trial
            enc_times = []
            enc_perf  = []
            ttfb_list = []
            for _ in range(args.trials):
                # perf+streaming are tricky together; prefer functional TTFB measurement
                elapsed, ttfb_val, rc = stream_encode_with_ttfb(args.ppc, f, out_ppc, args.chunk_kib)
                enc_times.append(elapsed); ttfb_list.append(ttfb_val)
            enc_times = np.array(enc_times)
            ttfb = float(np.nanmedian(ttfb_list))

        if not out_ppc.exists():
            print(f"[warn] no output: {out_ppc}")
            continue

        size_out = out_ppc.stat().st_size
        ratio = size_in / size_out if size_out>0 else float("inf")

        # -------- Candidate: Decode --------
        dec_cmd = [args.ppc, "d", str(out_ppc), os.devnull]
        dec_times, dec_perf = time_cmd(dec_cmd, args.warmups, args.trials, args.use_perf, args.energy)

        # -------- Baselines (ratio + dec time proxy) --------
        baseline_stats = {}
        if have_gzip:
            _ = subprocess.run(["gzip","-9","-k","-f",str(f)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            gz = Path(str(f)+".gz")
            if gz.exists():
                tb, _, _, _ = run_blocking(["gzip","-d","-k","-f",str(gz)])
                baseline_stats["gzip"] = {"ratio": size_in / gz.stat().st_size, "dtime_s": tb}
                gz.unlink(missing_ok=True)
        if have_zstd:
            _ = subprocess.run(["zstd","-19","-k","-f",str(f)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            zst = Path(str(f)+".zst")
            if zst.exists():
                tb, _, _, _ = run_blocking(["zstd","-d","-k","-f",str(zst)])
                baseline_stats["zstd"] = {"ratio": size_in / zst.stat().st_size, "dtime_s": tb}
                zst.unlink(missing_ok=True)

        # -------- Stats --------
        enc_p50 = percentile(enc_times, 50); enc_p95 = percentile(enc_times, 95)
        dec_p50 = percentile(dec_times, 50); dec_p95 = percentile(dec_times, 95)
        enc_mib_s_p50 = mib_per_s(size_in, enc_p50); enc_mib_s_p95 = mib_per_s(size_in, enc_p95)
        dec_mib_s_p50 = mib_per_s(size_in, dec_p50); dec_mib_s_p95 = mib_per_s(size_in, dec_p95)

        # Weissman vs best available (prefer zstd)
        w = None
        if "zstd" in baseline_stats and baseline_stats["zstd"]["ratio"]>1:
            w = weissman(ratio, enc_p50, baseline_stats["zstd"]["ratio"], max(1e-9, baseline_stats["zstd"]["dtime_s"]))
        elif "gzip" in baseline_stats and baseline_stats["gzip"]["ratio"]>1:
            w = weissman(ratio, enc_p50, baseline_stats["gzip"]["ratio"], max(1e-9, baseline_stats["gzip"]["dtime_s"]))

        def agg_perf(perf_list, prefix):
            if not perf_list: return {}
            df = pd.DataFrame(perf_list)
            out = {}
            for k in df.columns:
                if df[k].dtype!=object:
                    out[f"{prefix}{k}"] = float(df[k].median())
            return out

        row = {
            "file": f.name, "impl": args.impl, "core": args.core,
            "size_in": size_in, "size_out": size_out, "ratio": ratio,
            "enc_p50_s": enc_p50, "enc_p95_s": enc_p95,
            "dec_p50_s": dec_p50, "dec_p95_s": dec_p95,
            "enc_mib_s_p50": enc_mib_s_p50, "enc_mib_s_p95": enc_mib_s_p95,
            "dec_mib_s_p50": dec_mib_s_p50, "dec_mib_s_p95": dec_mib_s_p95,
            "weissman": w, "ttfb_s": ttfb,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        row.update(agg_perf(enc_perf, "enc_perf_"))
        row.update(agg_perf(dec_perf, "dec_perf_"))
        row["baseline"] = baseline_stats

        rows.append(row)
        with open(results_path, "a") as fo:
            fo.write(json.dumps(row) + "\n")

    # ----------------------------
    # Aggregates & Plots
    # ----------------------------
    df = pd.DataFrame(rows)
    plots = []

    # Pareto (ratio vs encode P50), with frontier
    plt.figure()
    speeds = df["enc_mib_s_p50"].to_list()
    ratios = df["ratio"].to_list()
    plt.scatter(speeds, ratios, s=30, label="samples")
    pts = list(zip(speeds, ratios))
    frontier = pareto_front(pts)
    if frontier:
        fx, fy = zip(*frontier)
        plt.plot(fx, fy, linewidth=2, label="Pareto frontier")
    plt.xlabel("Encode throughput (MiB/s, P50)")
    plt.ylabel("Compression ratio (|in|/|out|)")
    plt.legend()
    pareto_png = plots_dir / "pareto_frontier.png"
    plt.tight_layout(); plt.savefig(pareto_png, dpi=130); plt.close()
    plots.append(pareto_png)

    # Throughput box
    plt.figure()
    df.boxplot(column=["enc_mib_s_p50"])
    plt.ylabel("Encode throughput (MiB/s, P50)")
    th_png = plots_dir / "throughput_box.png"
    plt.tight_layout(); plt.savefig(th_png, dpi=130); plt.close()
    plots.append(th_png)

    # TTFB histogram (if streaming)
    if df["ttfb_s"].notna().any():
        plt.figure()
        df["ttfb_s"].replace([np.inf, -np.inf], np.nan, inplace=True)
        df["ttfb_s"].dropna().plot(kind="hist", bins=20)
        plt.xlabel("Time to First Byte (s)")
        ttfb_png = plots_dir / "ttfb_hist.png"
        plt.tight_layout(); plt.savefig(ttfb_png, dpi=130); plt.close()
        plots.append(ttfb_png)

    w_mean = float(df["weissman"].dropna().mean()) if "weissman" in df else float("nan")

    # Dashboard
    with open(dash_path, "w") as md:
        md.write("# Weissman Dashboard\n\n")
        md.write(f"- Timestamp: **{time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}**\n")
        md.write(f"- Impl/Core: **{args.impl}/{args.core}**\n")
        md.write(f"- Trials/Warmups: **{args.trials}/{args.warmups}**\n")
        md.write(f"- Files: **{len(df)}**\n")
        if args.stream:
            md.write(f"- Streaming chunk: **{args.chunk_kib} KiB** (TTFB measured)\n")
        md.write(f"- Mean Weissman: **{w_mean:.3f}** (vs first available baseline)\n\n")

        if plots:
            md.write("## Plots\n\n")
            for p in plots:
                md.write(f"![{p.name}]({p.name})\n\n")

        md.write("## Top by Ratio\n\n")
        top = df.sort_values("ratio", ascending=False).head(10)[["file","ratio","enc_mib_s_p50","dec_mib_s_p50","weissman","ttfb_s"]]
        md.write(top.to_markdown(index=False)); md.write("\n\n")

        md.write("## Raw sample (first 10)\n\n")
        md.write(df.head(10).to_markdown(index=False)); md.write("\n")

    print(f"\nWrote:\n- {results_path}\n- {dash_path}\n- Plots in {plots_dir}\n")

if __name__ == "__main__":
    main()

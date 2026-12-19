"""Freeze an external corpus before comparing exact ACR1 schedules.

Run with PYTHONPATH=ppc/research. Use a different output location from
the corpus. Reports contain the sampled input bytes and all selected frames.
The caller is responsible for separating held-out inputs from development data.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path

from verify_cache_results import check_row

from .cache_experiment import MODEL, measure
from .cache_search import DIRECTIONAL

CATEGORIES = ("source", "structured", "binary")
WINDOWS = (2, 4, 8)
K = 4
BEST = {"best_fixed": ("LR", "RL"), "best_directional": DIRECTIONAL}


def _json(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _inventory(corpus, lengths):
    """Collect bytes during preflight so no corpus file is reopened by the solver."""
    if (not isinstance(lengths, list) or not lengths
            or any(type(n) is not int or not 32 <= n <= 64 for n in lengths)
            or sorted(set(lengths)) != lengths):
        raise ValueError("lengths must be distinct increasing integers from 32 through 64")
    if corpus.is_symlink() or {p.name for p in corpus.iterdir()} != set(CATEGORIES):
        raise ValueError(f"expected only these corpus directories: {CATEGORIES}")
    files, samples, seen = [], [], set()
    for category in CATEGORIES:
        directory = corpus / category
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"expected a directory: {category}")
        before = len(files)
        for path in sorted(directory.rglob("*")):
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError(f"unexpected file type: {path}")
            if path.is_dir():
                continue
            name = path.relative_to(corpus).as_posix()
            fragments = []
            with path.open("rb") as stream:
                size = stream.seek(0, 2)
                if size < lengths[-1]:
                    raise ValueError(f"file too short: {name}")
                stream.seek(0)
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if digest in seen:
                    raise ValueError(f"duplicate file content: {name}")
                seen.add(digest)
                for n in lengths:
                    key = f"{digest}:{n}".encode("ascii")
                    offset = int(_digest(key), 16) % (size - n + 1)
                    stream.seek(offset)
                    data = stream.read(n)
                    if len(data) != n:
                        raise ValueError(f"file changed during sampling: {name}")
                    fragments.append(dict(offset=offset, length=n, sha256=_digest(data)))
                    samples.append((name, offset, data))
            files.append(dict(path=name, size=size, sha256=digest, fragments=fragments))
        if len(files) == before:
            raise ValueError(f"no files in {category}")
    return dict(schema="acr1-corpus-v1", model=MODEL, anchor_length=K, min_match=4,
                windows=WINDOWS, lengths=lengths, files=files,
                sampling="One slice per file and length n. Interpret SHA256 of ASCII "
                         "'lowercase_file_sha256_hex:decimal_n' as a big-endian integer "
                         "modulo (file_size - n + 1). Slices may overlap."), samples


def _check_destination(corpus, destination):
    if destination.resolve().is_relative_to(corpus.resolve()):
        raise ValueError("keep manifests and results outside the corpus")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"refusing to overwrite {destination}")


def freeze(corpus, manifest, lengths):
    _check_destination(corpus, manifest)
    plan, _ = _inventory(corpus, lengths)
    encoded = _json(plan)
    with manifest.open("xb") as stream:
        stream.write(encoded)
    return _digest(encoded)


def _measure_sample(job):
    name, offset, data, window = job
    row = measure(data, window=window, anchor_length=K, label=name)
    decoded, _ = check_row(row)
    if decoded != data or row["window"] != window or row["anchor_length"] != K:
        raise ValueError(f"sample mismatch at {name} offset {offset}")
    return dict(row, offset=offset)


def summarize(rows):
    """Select controls independently on each row, then aggregate effective bytes."""
    totals, raw, pairs = {}, {}, {}
    joint_wins = 0
    for row in rows:
        modes = row["modes"].copy()
        for name, choices in BEST.items():
            # Tied controls use the first in declared order for raw counts.
            modes[name] = min((modes[c] for c in choices), key=lambda m: m["effective_frame_bytes"])
        candidate = modes["anchor"]["effective_frame_bytes"]
        joint_wins += all(candidate < modes[c]["effective_frame_bytes"] for c in BEST)
        for name, mode in modes.items():
            size = mode["effective_frame_bytes"]
            totals[name] = totals.get(name, 0) + size
            raw[name] = raw.get(name, 0) + int(mode["raw_selected"])
            if name != "anchor":
                pair = pairs.setdefault(name, dict(wins=0, ties=0, losses=0, bytes_saved=0))
                pair["wins" if candidate < size else "losses" if candidate > size else "ties"] += 1
                pair["bytes_saved"] += size - candidate
    return dict(fragments=len(rows), input_bytes=sum(r["size"] for r in rows),
                effective_frame_bytes=totals, raw_selections=raw, joint_wins=joint_wins,
                adaptive_vs=pairs)


def _inputs(corpus, manifest, manifest_sha256):
    encoded = manifest.read_bytes()
    digest = _digest(encoded)
    if manifest_sha256 is not None and manifest_sha256 != digest:
        raise ValueError("manifest digest mismatch")
    plan, samples = _inventory(corpus, json.loads(encoded)["lengths"])
    if encoded != _json(plan):
        raise ValueError("manifest or corpus changed since freeze")
    tasks = [(name, offset, data, w) for name, offset, data in samples for w in WINDOWS]
    return plan, digest, tasks


def _report(plan, digest, rows):
    windows = {}
    for w in WINDOWS:
        group = [r for r in rows if r["window"] == w]
        by_file = {f["path"]: summarize([r for r in group if r["label"] == f["path"]])
                   for f in plan["files"]}
        windows[str(w)] = dict(summarize(group), by_file=by_file)
    here = Path(__file__).resolve().parent
    sources = [here / n for n in ("heldout.py", "cache_experiment.py", "cache_search.py",
                                  "cache_format.py", "model.py")]
    sources.append(here.parent / "verify_cache_results.py")
    return dict(schema="acr1-evaluation-v1", manifest=plan, manifest_sha256=digest,
                  source_sha256={p.name: _digest(p.read_bytes()) for p in sources},
                  controls_in_tie_order=BEST, windows=windows, rows=rows)


def evaluate(corpus, manifest, output, *, manifest_sha256=None, jobs=1):
    _check_destination(corpus, output)
    plan, digest, tasks = _inputs(corpus, manifest, manifest_sha256)
    if jobs == 1:
        rows = list(map(_measure_sample, tasks))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            rows = list(pool.map(_measure_sample, tasks))
    report = _report(plan, digest, rows)
    with output.open("xb") as stream:
        stream.write(_json(report))
    return report["windows"]


def verify(corpus, manifest, output, *, manifest_sha256):
    """Replay every saved frame and recheck summaries with the generating sources."""
    plan, digest, tasks = _inputs(corpus, manifest, manifest_sha256)
    encoded = output.read_bytes()
    rows = json.loads(encoded)["rows"]
    if not isinstance(rows, list) or len(rows) != len(tasks):
        raise ValueError("missing or extra rows")
    for row, (name, offset, data, window) in zip(rows, tasks, strict=True):
        if (row["label"], row["offset"], row["window"], row["anchor_length"]) != (
                name, offset, window, K) or check_row(row)[0] != data:
            raise ValueError("row differs from the frozen sample")
    report = _report(plan, digest, rows)
    if encoded != _json(report):
        raise ValueError("report, summaries or source hashes do not match")
    return report["windows"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("freeze")
    run = commands.add_parser("evaluate")
    replay = commands.add_parser("verify")
    for command in (start, run, replay):
        command.add_argument("--corpus", type=Path, required=True)
        command.add_argument("--manifest", type=Path, required=True)
    start.add_argument("--lengths", nargs="+", type=int, default=[32, 48, 64])
    for command in (run, replay):
        command.add_argument("--manifest-sha256", required=True, help="digest printed by freeze")
        command.add_argument("--output", type=Path, required=True)
    run.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    if args.command == "freeze":
        print(freeze(args.corpus, args.manifest, args.lengths))
    else:
        if args.command == "verify":
            windows = verify(args.corpus, args.manifest, args.output, manifest_sha256=args.manifest_sha256)
        else:
            windows = evaluate(args.corpus, args.manifest, args.output,
                               manifest_sha256=args.manifest_sha256, jobs=args.jobs)
        print(json.dumps({w: {k: row[k] for k in ("fragments", "joint_wins", "effective_frame_bytes")}
                          for w, row in windows.items()}, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

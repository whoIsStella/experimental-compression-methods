"""Audit archived rows and check extremal witnesses with the independent oracle.

Run explicitly, not as part of the fast unittest suite.
"""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import time

from test_middle_out_oracle import recurrence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('refusing to overwrite verification evidence')
    started = time.perf_counter()
    checked_rows = checked_profiles = 0
    directories = sorted(args.results_root.glob('r1-binary-*'))
    if not directories:
        parser.error('no sweep directories found')
    for directory in directories:
        reports = [json.loads(p.read_text()) for p in sorted(directory.glob('n*.json'))]
        if not reports:
            parser.error(f'no completed lengths in {directory}')
        assert [r['length'] for r in reports] == list(range(reports[0]['anchor_length'], reports[0]['max_length'] + 1))
    inputs = {}
    for path in sorted(args.results_root.glob('r1-binary-*/n*.json')):
        summary = json.loads(path.read_text())
        raw = path.parent / summary['raw_file']
        digest = hashlib.sha256(raw.read_bytes()).hexdigest()
        assert digest == summary['raw_sha256']
        k, m, n = summary['anchor_length'], summary['min_match'], summary['length']
        with gzip.open(raw, 'rt') as handle:
            rows = list(map(json.loads, handle))
        assert len(rows) == 2 ** n == summary['strings']
        assert [r['string'] for r in rows] == sorted({r['string'] for r in rows})
        assert all(len(r['string']) == n and set(r['string']) <= {'A', 'B'} for r in rows)
        selected = set()
        for metric, record in summary['metrics'].items():
            def value(row):
                return (str(Fraction(row['split_work'], row['split_span']))
                        if metric == 'split_parallelism' else str(row[metric]))
            counts = Counter(value(r) for r in rows)
            assert counts == record['histogram']
            first = {}
            for row in rows:
                first.setdefault(value(row), row['string'])
            assert first == record['first_witness_by_value']
            maximum = max(counts, key=Fraction)
            assert maximum == str(record['max'])
            assert first[maximum] == record['max_witness']
            selected.add(record['max_witness'])
            if metric in ('seq_gain', 'split_gain', 'split_gap'):
                selected.update(first.values())
        for prefix in ('seq', 'split'):
            gains = [r[f'{prefix}_gain'] for r in rows]
            assert sum(g > 0 for g in gains) == summary['counts'][f'{prefix}_better']
            assert sum(g == 0 for g in gains) == summary['counts'][f'{prefix}_equal']
            assert sum(g < 0 for g in gains) == summary['counts'][f'{prefix}_worse']
        for row in rows:
            if row['string'] not in selected:
                continue
            data = row['string'].encode()
            assert row['forward'] == recurrence(data, 0, 0, m)
            for a, (seq, split) in enumerate(zip(row['seq_cost_by_anchor'], row['split_cost_by_anchor'])):
                assert seq == recurrence(data, a, a + k, m)
                assert split == recurrence(data, a, a + k, m, split=True)
                checked_profiles += 1
        checked_rows += len(rows)
        inputs[str(path.relative_to(args.results_root))] = {
            'raw_sha256': digest, 'independent_witnesses': len(selected)}
        print(f'verified {path.parent.name} n={n}: {len(rows)} rows, {len(selected)} witnesses', flush=True)
    result = {
        'commit_sha': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
        'verification_source_sha256': {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), Path(__file__).with_name('test_middle_out_oracle.py'))},
        'raw_rows_checked': checked_rows, 'independent_anchor_profiles_checked': checked_profiles,
        'elapsed_seconds': time.perf_counter() - started, 'inputs': inputs,
        'scope': 'All raw hashes, enumeration coverage, histograms, counts and first witnesses; independent explicit-source recurrence for every anchor of per-length extrema and gain/gap witnesses. Not all rows independently reparsed.',
    }
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    main()

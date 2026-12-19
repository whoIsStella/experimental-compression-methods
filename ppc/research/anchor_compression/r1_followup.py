"""Reproducible family probes and independent controls for R1 raw sweeps."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

from .characterize import measure, provenance, representatives
from .search import exact_forward_parse

BINARY = str.maketrans('01', 'AB')


def controls(directory):
    result = []
    for path in sorted(directory.glob('n*.json')):
        report = json.loads(path.read_text())
        raw = path.with_suffix('.jsonl.gz')
        if (report['raw_file'] != raw.name
                or hashlib.sha256(raw.read_bytes()).hexdigest() != report['raw_sha256']):
            raise ValueError(f'{path}: raw file or SHA256 mismatch')
        with gzip.open(raw, 'rt') as handle:
            rows = {}
            n = report['length']
            for index, row in enumerate(map(json.loads, handle)):
                if index >= 2 ** n or row['string'] != format(index, f'0{n}b').translate(BINARY):
                    raise ValueError(f'{path}: wrong binary enumeration at row {index}')
                rows[row['string']] = row
        if len(rows) != 2 ** n:
            raise ValueError(f'{path}: incomplete binary domain')
        stats = {'length': report['length'], 'strings': len(rows),
                 'raw_sha256': report['raw_sha256']}
        for mode, prefix in (('sequential', 'seq'), ('split', 'split')):
            winners = []
            density_misses = []
            density_hits = 0
            for text, row in rows.items():
                reverse = rows[text[::-1]]
                complement = rows[text.translate(str.maketrans('AB', 'BA'))]
                profile = row[f'{prefix}_cost_by_anchor']
                if (len(profile) != n - report['anchor_length'] + 1
                        or profile != list(reversed(reverse[f'{prefix}_cost_by_anchor']))
                        or profile != complement[f'{prefix}_cost_by_anchor']
                        or row['forward'] != complement['forward']):
                    raise ValueError(f'{path}: {mode} symmetry or profile mismatch at {text}')
                if row[mode] < min(row['forward'], reverse['forward']):
                    winners.append(text)
                k = report['anchor_length']
                seeds = [text[a:a+k] for a in range(len(text)-k+1)]
                density = [seeds.count(seed) for seed in seeds]  # includes overlapping occurrences
                top = max(density)
                if any(c == row[mode] and d == top for c, d in zip(profile, density)):
                    density_hits += 1
                else:
                    density_misses.append(text)
            stats[mode] = {
                'strictly_beats_both_directions': len(winners),
                'first_both_direction_witness': winners[0] if winners else None,
                'max_occurrence_anchor_contains_an_optimum': density_hits,
                'first_max_occurrence_miss': density_misses[0] if density_misses else None,
            }
        split_winners = [r for r in rows.values() if r['split_gain'] > 0]
        stats['split']['strict_forward_winners_with_two_nonempty_streams'] = sum(
            r['split_work'] > r['split_span'] for r in split_winners)
        stats['split']['strict_forward_winners_with_one_empty_stream'] = sum(
            r['split_work'] == r['split_span'] for r in split_winners)
        result.append(stats)
    return result


def families():
    probes = (
        ('unary', lambda r: b'A' * r, range(2, 34)),
        ('alternating', lambda r: b'AB' * r, range(2, 17)),
        ('repeated_witness', lambda r: b'ABBABA' * r, range(1, 9)),
        ('two_frontier_seed', lambda r: b'ABB' + b'AB' * r + b'AAB', (*range(1, 25), 31, 32, 33)),
        ('interior_seed_control', lambda r: b'AAB' + b'ABA' * r, range(1, 13)),
        ('mirrored_control', lambda r: b'AB' * r + b'BA' * r, range(1, 9)),
    )
    rows = []
    for name, build, parameters in probes:
        for r in parameters:
            data = build(r)
            row = measure(data)
            row.update(family=name, parameter=r,
                       reverse_forward=exact_forward_parse(data[::-1], min_match=2).phrase_count)
            rows.append(row)
    return rows


def traces(strings):
    output = []
    for text in strings:
        data = text.encode('ascii')
        seq, split, seqs, splits = representatives(data, 2, 2)
        mid = (len(data) - 2) // 2
        output.append(dict(string=text, forward=exact_forward_parse(data, min_match=2).as_dict(),
                           reverse_forward=exact_forward_parse(data[::-1], min_match=2).as_dict(),
                           sequential=seq.as_dict(), split=split.as_dict(),
                           midpoint_sequential=seqs[mid].as_dict(), midpoint_split=splits[mid].as_dict()))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sweep-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('refusing to overwrite existing results')
    reports = [json.loads(p.read_text()) for p in sorted(args.sweep_dir.glob('n*.json'))]
    if not reports or any(r['anchor_length'] != 2 or r['min_match'] != 2 for r in reports):
        parser.error('followup requires a completed k=2,m=2 sweep')
    if [r['length'] for r in reports] != list(range(2, reports[0]['max_length'] + 1)):
        parser.error('sweep has missing or incomplete lengths')
    control_rows = controls(args.sweep_dir)
    strings = {'AAAA', 'ABBABA', 'ABBABAAB', 'ABBABABAAB', 'AABBABAABA'}
    for report in reports:
        for metric in report['metrics'].values():
            strings.add(metric['max_witness'])
            strings.update(metric['first_witness_by_value'].values())
    for row in control_rows:
        for mode in ('sequential', 'split'):
            for key in ('first_both_direction_witness', 'first_max_occurrence_miss'):
                if row[mode][key] is not None:
                    strings.add(row[mode][key])
    result = dict(configuration=provenance(2, 2, max(r['length'] for r in reports)),
                  controls=control_rows, families=families(),
                  witnesses=traces(sorted(strings, key=lambda s: (len(s), s))))
    encoded = (json.dumps(result, indent=2, sort_keys=True) + '\n').encode()
    args.output.write_bytes(gzip.compress(encoded, mtime=0)
                            if args.output.suffix == '.gz' else encoded)


if __name__ == '__main__':
    main()

"""Exploratory mirrored distinct-block probes, separate from the frozen grid.

This grid follows an independently proposed q=8, r=3 witness; it is not held
out validation and cannot establish a universal or asymptotic separation.
"""
import argparse
from pathlib import Path

from .cache_experiment import measure, provenance, write_run


def mirrors():
    for width in (4, 8):
        for count in (1, 2, 3):
            blocks = [bytes(range(width*i, width*(i+1))) for i in range(count)]
            data = b''.join(reversed(blocks)) + bytes((128,129,130,131)) + b''.join(blocks)
            yield f'mirror-q{width}-r{count}', data, width


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    rows = (measure(data, window=width, label=name) for name,data,width in mirrors())
    write_run(args.output_dir, 'exploratory-mirrors', rows, {
        **provenance(), 'domain': 'exploratory mirrored distinct blocks',
        'anchor_length': 4, 'block_widths': [4,8], 'block_counts': [1,2,3],
        'window_rule': 'block width', 'exhaustive': False,
        'note_selection': 'Grid specified after a targeted q8 r3 exact witness. Not held-out evidence.'})


if __name__ == '__main__':
    main()

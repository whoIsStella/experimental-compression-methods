# Directional controls and shared frontier capacity

The original ACR1 anchor parser must keep its four-byte seed and store the
first and last W bytes of the decoded interval. The windows can overlap the
seed while a frontier is short. A rolling control can devote all 4 + 2W
positions to a contiguous run. The best directional control is selected per
fragment from rolling and pinned parsers in either direction.

## Reproduce on a frozen report

Use a Python 3.11+ environment and a C++17 compiler. Start in the repository
root with the [held-out corpus procedure](../README.md) complete. Keep the
digest saved at freeze time. Use new output paths.

```sh
export PYTHONPATH=ppc/research
python3 -m anchor_compression.directional_costs observed.json \
  --manifest-sha256 "$digest" --output costs.json
build=$(mktemp -d)
c++ -std=c++17 -O3 ppc/research/diagnostics/oracle.cc -o "$build/oracle"
python3 -m diagnostics.lending observed.json --oracle "$build/oracle" \
  --manifest-sha256 "$digest" --output lending.json
```

Only the oracle binary compiled from trusted source should be passed to
`--oracle`. The two tools need the original report, including sampled bytes.
Use `heldout verify` to check the whole corpus before extracting a report.
Reports can contain sensitive data. Keep the original files and their
samples outside the code tree.

## Interpret the comparison

Positive gaps are excess adaptive bytes. All sums charge complete frames,
including checksum and raw fallback on ties. The diagnostic starts at the
best directional control, then reoptimizes after each change.

1. Restrict the choices to rolling forward and reverse.
2. Force a separate initial literal run of exactly four bytes.
3. Pin the seed and keep a single active window of size 2W.
4. Use the original two endpoint windows of size W.
5. Charge two bits for each tag instead of one. This adds a byte only when
   the length crosses a variable-length field boundary.
6. Add the anchor coordinate.
7. Allow all seed positions with either fixed extension order.
8. Allow arbitrary interleaving.

These deltas telescope. Changing their order can change their individual
magnitudes. The unrestricted loss floor sums the positive residuals after
removing reference limits while keeping the grammar. The selectors replay
existing ACR1 frames, with directionals first, then fixed orders, then the
adaptive schedule. Their marginal savings assume complete search.

## Sharing unused positions

Let L and R be the lengths decoded to the left and right of the seed. Retain
the seed, the first min(L, max(W, 2W − R)) bytes on the left and the last
min(R, max(W, 2W − L)) bytes on the right. The allocation depends only on the
current interval and seed. Advancing a frontier moves its retained edge
outward and cannot increase the opposite side's allowance. A previously
evicted byte cannot reenter. When W exceeds the seed length the old rule
can reach across the seed. Sharing can lose those distant bytes.

The C++ oracle solves every seed and schedule by dynamic programming on
decoded intervals. It intersects a mask of matching positions with a mask
of consecutive resident bytes. This model is restricted to 32–64 bytes,
W in {2, 4, 8}, and seed and minimum match lengths of four. Each legal
source fits in one byte. The Python decoder builds its own resident
dictionary and checks the recovered plans against the original input.

ACL1 uses ACR1 anchor field sizes, a distinct magic and the new retention
policy. ACY1 uses the same policy with one header byte. Codes 1–183 encode
1 + 61 × window index + seed offset. In the compact comparison the directional
controls use the same one-byte price for their mode and parameters, with
codes 184–195, and raw uses code zero. All formats keep the four-byte magic,
length fields, CRC and token stream. Compact pricing saves three bytes per
forced anchor, two per pinned control and one per rolling control. Each
mode's price reduction is constant across its plans. Reapply raw fallback
and choose the best directional control after repricing. The prototype
decoder here accepts only lending frames. Use the original decoder for ACR1.

The memory limit counts reference positions only. It excludes the output
sink, temporary token data, indexing, and the optimizer's working memory.
This experiment measures byte cost on small blocks. It gives no speed or
total memory guarantee.

## Bounded selection

The [short-block selector](selector/README.md) tries at most two adaptive
plans after finding the best directional frame. It includes a standalone
encoder, a compact decoder and paired CPU and byte comparisons against
the exact solvers.

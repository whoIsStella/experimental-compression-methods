# Bounded short-block selector

Use the experimental selector on **one 32–64 byte block** at a time. A window
of 2, 4 or 8 gives a reference limit of 8, 12 or 20 bytes. This excludes
output, scratch, indices, encoder memory and metadata. The compact wire
formats are experimental. The ACR1 decoder is unchanged.

## Round trip

Run from the repository root with Python 3.11+, a C++17 compiler, zlib
headers and the zlib library. The benchmark additionally needs Linux with
GCC or Clang. Choose new file paths for redirected output.

```sh
export PYTHONPATH=ppc/research
d=$PYTHONPATH/diagnostics/selector
build=$(mktemp -d)
c++ -std=c++17 -O3 "$d/encode.cc" -lz -o "$build/encode"
"$build/encode" 4 < block.bin > "$build/frame"
python3 -m diagnostics.selector.decode < "$build/frame" > "$build/restored"
cmp block.bin "$build/restored"
```

In C++, include `codec.hpp` and call `acr::encode(data, length, w)`. Use only
the first `size` bytes of the returned frame. `attempts` counts the number of
greedy candidates tried. The encoder has no dynamic containers. In Python
`diagnostics.selector.decode.decode(frame)` recovers the block directly.

## Selection

1. Build an index of disjoint equal four-byte strings. Verify each hash
   collision against the data. Return framed raw if no match is possible.
2. Minimize bytes exactly for rolling and pinned directional parsers in both
   directions. Skip a parser when no source fits its reference set. Keep
   raw on a tie. All source fields occupy one byte on this domain.
3. For each repeated four-byte prefix at j, consider its earliest disjoint
   occurrence i. Require j − i > 4 + 2W. Extend equality up to length 2W.
   Require at least five bytes when W exceeds two.
4. Score each candidate by the literal bytes it replaces, less its two-byte
   copy token and the tags on its three surrounding literal runs. Retain
   the two best distinct seed positions within three bytes of the current
   directional saving. This slack allows for an additional match.
5. Place the four-byte seed at i + length. Fill right through the end of the
   second occurrence, then copy left from j. The source is in the seed and
   right window because the left side is still empty. Finish left, then
   right. Use longest available resident matches during the fills. Emit a
   candidate only if its entire frame is strictly shorter.

The bounded parser explores a subset of valid adaptive schedules. It can
miss better schedules. The directional incumbent makes a size regression
impossible under the same compact grammar. Sharing follows the
[frontier allocation rule](../README.md). ACX1 encodes raw and directionals.
ACY1 encodes shared-window schedules. The 11 common bytes include magic,
two lengths, a checksum and the one-byte header. No free mode flag or
external decoder hint is used.

## Reference comparisons

Prepare one lowercase hexadecimal input block per line. Default measurement
output includes directional, selector, exact adaptive alone and exhaustive
best-of-both frames. The standalone encoder above avoids the exact adaptive
search. The separate verifier compares exact sizes with the independent
bit-mask oracle and checks decoder residency, coverage, CRC and tie rules.

```sh
g++ -std=c++17 -O3 -DNDEBUG -fno-ipa-cp-clone -fstack-usage \
  "$d/measure.cc" -lz -o "$build/measure"
"$build/measure" < blocks.hex > "$build/frames.tsv"
python3 -BO "$d/verify.py" --inputs blocks.hex < "$build/frames.tsv"
"$build/measure" --paired 32 < blocks.hex > "$build/paired.tsv"
"$build/measure" --bench 8 < blocks.hex > "$build/broad.tsv"
python3 -BO -m unittest discover -s ppc/research/tests -p test_selector.py
```

Each paired round uses six alternating ABBA groups, with a common
deterministic shuffle and pass count within each group. Divide total time
by repeats times blocks. Calculate selector/directional CPU ratios within
each round before taking the median. The broad benchmark includes all four
paths and independently calibrates pass counts. Input parsing and output
I/O are outside the timers. Indexing, checksums and serialization are
inside. Inspect the generated stack usage file for this compiler and build.
Time and stack usage depend on the host and compiler.

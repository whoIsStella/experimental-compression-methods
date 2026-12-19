# PPC1 format

PPC1 is deliberately small and deterministic. It is a research baseline, not a frozen public standard.

## Header

All integers are little-endian.

| Offset | Size | Field |
| ---: | ---: | --- |
| 0 | 4 | ASCII magic `PPC1` |
| 4 | 8 | uncompressed byte length |

Token bytes begin at offset 12.

## Literal token

A tag with bit 7 clear is a literal run.

```text
tag = literal_length - 1
```

The lower seven bits therefore encode lengths 1 through 128.

The tag is followed by exactly `literal_length` literal bytes.

## Match token

A tag with bit 7 set is a backward match.

```text
match_length = (tag & 0x7f) + 4
```

The tag is followed by an unsigned 16-bit little-endian distance.

Valid match lengths are 4 through 131 bytes. Valid distances are 1 through 65,535 bytes.

Matches may overlap their source, as in ordinary LZ decoding.

## End condition

There is no end token.

Decoding ends when the output length equals the uncompressed byte length in the header. The decoder rejects:

- truncated headers or tokens;
- bad magic;
- zero or out-of-range match distances;
- tokens that would exceed the declared output size;
- trailing bytes after the declared output has been reconstructed.

## Determinism

Given the same input and parameters, the C++ and Rust encoders must produce byte-identical PPC1 streams.

The deterministic match-selection rule is shared by the C++ and Rust implementations. Cross-decoding and byte comparison are useful checks when changing either implementation.

Each encoder looks up the most recent identical four-byte prefix before
evicting the position at the window boundary. It indexes every position
covered by a match. A newer position for the same prefix survives eviction
of an older one. This bounds live entries and keeps a match exactly 65,535
bytes away legal.

## Decoder limits

The CLI, C ABI and native libraries limit decoded output to 268,435,456 bytes
by default. This is a runtime setting. Existing streams keep their original
header and token syntax. The inclusive limit can be zero for empty output.
The decoder first verifies sizes, token extents, distances and the end
condition. It then allocates output and emits bytes in a second pass.

| Interface | Explicit limit |
| --- | --- |
| Both CLIs | `d --max-output-bytes N INPUT OUTPUT` |
| C ABI | `ppc_decode_limited(in, out, N)` |
| C++ | `ppc::decode_lz_limited(data, size, output, error, N)` |
| Rust | `ppc_core::decode_limited(data, N)` |

The limit covers decoded bytes only. Memory also includes the full input,
temporary storage and, for the C ABI, the returned buffer. Consume C output
only after `PPC_OK`. Release codec-allocated memory with the same library's
`ppc_free`. See [ppc.h](../include/ppc/ppc.h) for buffer sizing. Rust callers
that need to handle encoder allocation failure can use `try_encode`.

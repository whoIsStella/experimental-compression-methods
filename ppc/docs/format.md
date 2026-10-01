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

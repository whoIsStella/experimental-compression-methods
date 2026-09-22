# Compression research tools

This directory contains deliberately slow reference implementations used to answer structural questions before optimized codec work begins.

## PPC-MO

Run tests from `ppc/`:

```bash
PYTHONPATH=research python3 -m unittest discover -s research/tests -v
```

Analyze a file slice:

```bash
PYTHONPATH=research python3 -m middle_out.cli FILE \
  --length 48 \
  --anchor-length 4
```

Run an exhaustive binary-string sweep:

```bash
PYTHONPATH=research python3 -m middle_out.exhaustive \
  --max-length 8 \
  --anchor-length 2 \
  --min-match 2
```

The reference search reports structural phrase costs and dependency metrics. It does not claim production compression ratios until a PPC-MO wire format exists.

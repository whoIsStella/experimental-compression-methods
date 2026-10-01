# Experimental Compression Methods

This default branch retains the original compression prototype. Its entropy coder is a stub, and its decoder does not yet reconstruct the original byte order; it is not a verified lossless codec.

Current work is on separate research branches:

- [Codec baseline and parity harness](https://github.com/whoIsStella/compress_research/tree/research/codec-rehab): the intended C++/Rust byte contract and correctness checks. Rust compilation and cross-language parity remain unverified.
- [Anchor compression and LLM efficiency experiments](https://github.com/whoIsStella/compress_research/tree/research/ppc-mo-reference): reference implementations, retained experimental evidence, and documented limitations. The anchor baseline includes negative performance results; the state/history LLM experiment is paused before scored inference.

These branches contain experimental work, not a validated general-purpose codec or a demonstrated real-model speed or energy improvement.

```mermaid
flowchart LR
  CLI-->LIB-->CORE-->ENT-->CTR
```

```math
W=\frac{\log r_c / t_c}{\log r_b / t_b}
```

The expression above is an exploratory ratio/speed score, not a verified result.

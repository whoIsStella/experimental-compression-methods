# Anchor-based compression reference model

Anchor-based compression is a research model for **monotone anchor-based dictionary compression**.

The model measures structural phrase cost, not serialized byte size. Its definitions do not specify a wire format or establish novelty.

## 1. Input and anchor

Let the input be a byte string

$$
T = T[0..n).
$$

Choose a non-empty anchor interval

$$
A = T[a..b), \quad 0 \le a < b \le n.
$$

The anchor is available first as raw data. The decoded set initially contains exactly the contiguous interval

$$
D_0 = [a,b).
$$

At every later step the decoded set must remain one contiguous interval

$$
D_i = [L_i,R_i).
$$

A phrase may only extend the left frontier or the right frontier.

## 2. Phrase types

The structural reference model has two phrase types.

### Literal

A literal contributes one new byte adjacent to a frontier.

Left literal:

$$
[L-1,L)
$$

Right literal:

$$
[R,R+1)
$$

Literals are one byte in the reference model so phrase-count comparisons do not hide arbitrary raw runs inside one token.

### Match

A match copies a target interval adjacent to one frontier from a source interval that is already decoded.

For a source

$$
S=[s,s+\ell)
$$

we require

$$
L \le s, \quad s+\ell \le R.
$$

The source therefore lies entirely inside the decoded interval **before** the phrase executes.

The target is either

$$
[L-\ell,L)
$$

or

$$
[R,R+\ell).
$$

The source and target bytes must be equal.

This source rule forbids cyclic references by construction.

## 3. Anchor-Sequential

**Anchor-Sequential** uses the general rule above.

At every state the parser may choose either frontier. A new phrase may reference any bytes already inside the current decoded interval, including bytes that arrived from the opposite frontier earlier.

Properties:

- decoded coverage is monotone and contiguous;
- reference cycles are impossible;
- the parser can adaptively switch frontiers;
- the two frontier streams are not necessarily independent.

The exact reference parser searches states of the form

$$
(L,R).
$$

Because each transition strictly increases

$$
R-L,
$$

the state graph is acyclic.

## 4. Anchor-Split

**Anchor-Split** is stricter.

Both sides share the raw anchor, but after that:

- a left phrase may reference only the anchor and bytes previously produced by the left stream;
- a right phrase may reference only the anchor and bytes previously produced by the right stream.

Therefore, once the anchor is available, the two streams are independently decodable.

This is the model used to measure the structural price of clean two-way parallel decode.

## 5. Forward control

The reference code also implements a forward no-overlap dictionary parse.

At position $p$, a match source must lie entirely in

$$
[0,p).
$$

Literals are one byte.

This is a structural control, not a replacement for zstd, gzip, LZ4, or a production LZ implementation.

## 6. Structural cost

For forward parsing:

$$
C_F(T) = \text{number of phrases}.
$$

For anchor-based parsing with a fixed anchor length $k$:

$$
C_{MO}(T,A) = k + \text{number of extension phrases}.
$$

The $k$ term charges one literal-equivalent for each raw anchor byte. Without this charge, choosing the entire input as the anchor would trivially win.

For a fixed anchor length:

$$
C^*_{MO,k}(T)
=
\min_{A:|A|=k} C_{MO}(T,A).
$$

The exact search code computes this quantity for small inputs.

## 7. Reference depth

Anchor and literal bytes have reference depth 0.

A match has depth

$$
1 + \max(\text{depth of every source byte}).
$$

The maximum byte depth of a parse measures the longest reference chain in the reconstructed data.

This is distinct from phrase count and encoded byte size.

## 8. Structural parallel span

For Anchor-Split, let

$$
P_L
$$

and

$$
P_R
$$

be the number of extension phrases on the left and right streams.

We define the idealized phrase span

$$
S_{split}=k+\max(P_L,P_R)
$$

and sequential phrase work

$$
W_{split}=k+P_L+P_R.
$$

The structural parallelism ratio is

$$
\Pi = \frac{W_{split}}{S_{split}}.
$$

This is **not** a runtime speedup claim. It measures dependency structure; actual decoder speed also depends on implementation and hardware.

## 9. Exact-search scope

The Python reference implementation is intentionally slow.

Its job is to provide:

- exact small-input phrase-count ground truth;
- optimal-anchor ground truth for fixed anchor length;
- counterexamples for heuristics;
- witnesses for theory work;
- a correctness oracle for comparison with heuristic parsers.

Production-scale data belongs in heuristic parsers, not the exhaustive reference search.


## 10. Prefix-simulation lemma

Under the structural reference model, let the minimum match length be $m$, and choose an anchor length $k$ such that

$$
1 \le k \le m.
$$

In the forward control, positions before $k$ cannot begin a match of length $m$, because fewer than $m$ decoded source bytes exist. Those first $k$ bytes therefore cost $k$ literal phrases.

Choose the anchor-based compression anchor to be the prefix

$$
A=T[0..k).
$$

The anchor is charged exactly $k$ literal-equivalents. From that state, both Anchor-Sequential and Anchor-Split may keep the left side empty and reproduce every remaining forward phrase on the right frontier.

Therefore:

$$
C^*_{MO\text{-}Seq,k}(T) \le C_F(T)
$$

and

$$
C^*_{MO\text{-}Split,k}(T) \le C_F(T).
$$

This is a property of the **structural phrase model**, not a compressed-byte theorem. A real wire format may add anchor metadata or encode phrases differently.

Scientific consequence: comparing best-anchor anchor-based compression against the forward phrase count is primarily a search for **strict improvements**, not a symmetric win/loss contest. Prefix-anchor cost should be reported explicitly as a control.

## 11. Exactness and secondary metrics

The BFS oracle minimizes **phrase count only**. It retains the first discovered
path per decoded interval and the first matching source position per target.
`best_*_anchor` then applies its documented tie breaks to one representative
per anchor. Its depth and switch preferences do not optimize those quantities
across all cost-optimal parses. Reported maxima over selected representatives
are witnessed values, not worst-case bounds over the full parse space.

Split span is minimized among cost-optimal split anchors: at a fixed anchor the
two independent streams each have minimum phrase count, fixing their lengths.
This does not minimize span across higher-cost parses, nor globally optimize
reference depth. None of these metrics measures execution time.

## 12. Anchor-length invariance for Anchor-Sequential

**Model property, with a direct proof (not machine-formalized).** For
`1 <= k <= min(m,n)`, optimal Anchor-Sequential cost is independent of `k`.
If `n < m`, no match can execute and every parse costs `n`. Otherwise, before
the decoded interval reaches length `m`, all extensions must be literals:
there is not enough decoded source data for a match. Replace this initial
literal phase by its length-`m` interval as the raw anchor; its cost is still
`m`. Conversely, start with any length-`k` subinterval of a length-`m` anchor
and add literals until that anchor exists, again paying `m`. Subsequent
sequential phrases have exactly the same permitted sources.

This proof does **not** apply to Anchor-Split: a literal produced by one stream
cannot become shared anchor data for the other. `ABBABABAAB` with `m=2` has
best split costs 7 for `k=1` and 6 for `k=2`.

## 13. Unary family and an unbounded midpoint split penalty

**Model properties, with direct proofs (not machine-formalized).** Assume
`k=m=2`, no maximum match length, and unary input `A^n`, `n>=2`.
An extension can at most double the amount of known data. Thus every parse
needs at least `ceil(log2(n/2))` extensions. A prefix anchor attains this bound
on unary data by doubling and then copying the remainder (or a one-byte
literal). Consequently

```
C_F(A^n) = C*_Seq,2(A^n) = C*_Split,2(A^n) = 1 + ceil(log2(n)).
```

For a fixed split anchor starting at `a`, each stream has a separate doubling
bound, independently attainable on unary data:

```
C_Split(A^n,a) = 2 + ceil(log2((a+2)/2)) + ceil(log2((n-a)/2)).
```

For `n=2^q`, `q>=2`, the midpoint is `a=2^(q-1)-1`. Both ceiling terms equal
`q-1`, so midpoint cost is `2q`, whereas best cost is `q+1`. Midpoint split
regret is therefore `q-1`, which is unbounded even on unary inputs.

Moreover, every cost-optimal split parse of `A^(2^q)` grows only one side.
With `p` left and `t` right extensions it can cover at most
`2*(2^p + 2^t - 1)` bytes. The optimal budget is `p+t=q-1`. For `q>=3`, requiring
both `p,t>=1` limits coverage to at most `2^(q-1)+2 < 2^q`; for `q=2` there is
only one extension. Thus its structural parallelism is exactly 1. This is a
cost-versus-parallelism conflict, not a decoder runtime measurement.

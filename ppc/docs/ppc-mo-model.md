# PPC-MO reference model

PPC-MO is a research model for **monotone center-out dictionary compression**.

This document defines the object we are testing. It is not a novelty claim and it is not yet a wire format.

## 1. Input and anchor

Let the input be a byte string

\[
T = T[0..n).
\]

Choose a non-empty anchor interval

\[
A = T[a..b), \quad 0 \le a < b \le n.
\]

The anchor is available first as raw data. The decoded set initially contains exactly the contiguous interval

\[
D_0 = [a,b).
\]

At every later step the decoded set must remain one contiguous interval

\[
D_i = [L_i,R_i).
\]

A phrase may only extend the left frontier or the right frontier.

## 2. Phrase types

The structural reference model has two phrase types.

### Literal

A literal contributes one new byte adjacent to a frontier.

Left literal:

\[
[L-1,L)
\]

Right literal:

\[
[R,R+1)
\]

Literals are one byte in the reference model so phrase-count comparisons do not hide arbitrary raw runs inside one token.

### Match

A match copies a target interval adjacent to one frontier from a source interval that is already decoded.

For a source

\[
S=[s,s+\ell)
\]

we require

\[
L \le s, \quad s+\ell \le R.
\]

The source therefore lies entirely inside the decoded interval **before** the phrase executes.

The target is either

\[
[L-\ell,L)
\]

or

\[
[R,R+\ell).
\]

The source and target bytes must be equal.

This source rule forbids cyclic references by construction.

## 3. MO-Sequential

**MO-Sequential** uses the general rule above.

At every state the parser may choose either frontier. A new phrase may reference any bytes already inside the current decoded interval, including bytes that arrived from the opposite frontier earlier.

Properties:

- decoded coverage is monotone and contiguous;
- reference cycles are impossible;
- the parser can adaptively switch frontiers;
- the two frontier streams are not necessarily independent.

The exact reference parser searches states of the form

\[
(L,R).
\]

Because each transition strictly increases

\[
R-L,
\]

the state graph is acyclic.

## 4. MO-Split

**MO-Split** is stricter.

Both sides share the raw anchor, but after that:

- a left phrase may reference only the anchor and bytes previously produced by the left stream;
- a right phrase may reference only the anchor and bytes previously produced by the right stream.

Therefore, once the anchor is available, the two streams are independently decodable.

This is the model used to measure the structural price of clean two-way parallel decode.

## 5. Forward control

The reference code also implements a forward no-overlap dictionary parse.

At position \(p\), a match source must lie entirely in

\[
[0,p).
\]

Literals are one byte.

This is a structural control, not a replacement for zstd, gzip, LZ4, or a production LZ implementation.

## 6. Structural cost

For forward parsing:

\[
C_F(T) = \text{number of phrases}.
\]

For middle-out parsing with a fixed anchor length \(k\):

\[
C_{MO}(T,A) = k + \text{number of extension phrases}.
\]

The \(k\) term charges one literal-equivalent for each raw anchor byte. Without this charge, choosing the entire input as the anchor would trivially win.

For a fixed anchor length:

\[
C^*_{MO,k}(T)
=
\min_{A:|A|=k} C_{MO}(T,A).
\]

The exact search code computes this quantity for small inputs.

## 7. Reference depth

Anchor and literal bytes have reference depth 0.

A match has depth

\[
1 + \max(\text{depth of every source byte}).
\]

The maximum byte depth of a parse measures the longest reference chain in the reconstructed data.

This is distinct from phrase count and encoded byte size.

## 8. Structural parallel span

For MO-Split, let

\[
P_L
\]

and

\[
P_R
\]

be the number of extension phrases on the left and right streams.

We define the idealized phrase span

\[
S_{split}=k+\max(P_L,P_R)
\]

and sequential phrase work

\[
W_{split}=k+P_L+P_R.
\]

The structural parallelism ratio is

\[
\Pi = \frac{W_{split}}{S_{split}}.
\]

This is **not** a runtime speedup claim. It is a dependency-structure metric that future parallel implementations can compare against measured speedup.

## 9. Exact-search scope

The Python reference implementation is intentionally slow.

Its job is to provide:

- exact small-input phrase-count ground truth;
- optimal-anchor ground truth for fixed anchor length;
- counterexamples for heuristics;
- witnesses for theory work;
- a correctness oracle for future fast implementations.

Production-scale data belongs in heuristic parsers, not the exhaustive reference search.

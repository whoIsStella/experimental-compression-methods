# A bounded-switch normal form for narrow frontier windows

This is a direct mathematical proof for the resident-cache model specified in
[the experiment contract](resident-cache-experiment.md). It is not a novelty
claim, a tightness claim, or a machine-formalized proof. Its relationship to
prior work remains unreviewed.

## Assumptions

Fix a nonempty anchor `A=[a,b)` in `T[0,n)`, an integer window width `W>=0`,
and a minimum match length `m>=1`, with **`W<m`**. A decoded state is `[L,R)`
containing the anchor. Its resident positions are

```
A union [L,min(L+W,R)) union [max(L,R-W),R).
```

Each positive-length phrase extends one frontier. A match copies a contiguous
source interval, without overlap, wholly resident before that phrase. The
anchor stays pinned. Literal bytes and source coordinates are fixed by the
phrase. Costs are additive and depend only on the individual phrase and fixed
format parameters, as with the experiment's static source-coordinate token
costs. There is no adaptive entropy model, last-source history, side-switch
charge, or other history-dependent state. Headers depend only on the fixed
input size, anchor, and window, not on the schedule.

The claims concern cached anchor parsing. They do not apply to the
unrestricted control or arbitrary replacement policies.

## Separation and commutation

Call a state **strictly separated** when

```
a-L > W  and  R-b > W.
```

At such a state, the two frontier windows have positive gaps from the anchor
and from each other. Each window has length `W<m`, so no match source can lie
inside one. A contiguous resident match source cannot cross an evicted gap.
Consequently every match source must lie wholly inside `A`.

Both distances from the anchor can only increase as decoding proceeds, so
strict separation persists. Every later match therefore also uses only `A`.
After strict separation, moving a left phrase past a right phrase changes
neither phrase's target, source, legality, nor cost. Keeping each side's
internal phrase order preserves contiguous frontier growth. Thus any suffix
can be reordered into left-then-right or right-then-left with the same tokens,
decoded bytes, and additive cost.

In particular, the optimal remaining token cost factors into the sum of two
independent one-sided costs. Either fixed order attains that sum. This is a
claim about the suffix after separation, not about the optimal initial
schedule when `W>0`.

## Bounded-switch normal form

**Proposition.** Every valid parse under these assumptions has a same-cost
parse with at most `2W+2` changes of frontier. Therefore a byte-optimal parse
exists within this switch bound, independently of input length.

Suppose first that a strictly separated state occurs. Take the earliest such
state. Its last phrase grows one side, call it `S`, from distance at most `W`
to distance greater than `W`; the other side was already farther than `W`.
Before that crossing phrase, side `S` has produced at most `W` bytes. Since
every phrase has positive integer length, it has used at most `W` phrases.
Including the crossing phrase, the prefix contains at most `W+1` phrases on
side `S`, and ends on `S`.

A two-symbol side sequence ending on `S` with at most `W+1` occurrences of
`S` has at most `2W+1` changes. Reorder the separated suffix to finish side
`S` first and the opposite side second. This adds at most one change, giving
at most `2W+2` overall. Empty suffix portions do not increase the bound.

If no strictly separated state ever occurs, the terminal state also fails
strict separation. Hence at least one entire flank has at most `W` bytes and
at most `W` phrases. A side sequence with at most `W` occurrences of one side
has at most `2W` changes. No transformation is needed in this case.

The rearrangement preserves token costs and fixed headers, so it also
preserves the forced coded frame length. Applying the same raw-fallback rule
preserves the selected frame length. This argument does not establish that
the bound is tight or that finding the optimal bounded-switch parse is fast.

## Zero-width windows and the touching boundary

For `W=0`, both frontier windows are empty from the beginning. All match
sources always lie in `A`, so the entire parse commutes by side. The bound
sharpens to at most one change, and adaptive, left-then-right, and
right-then-left have identical optimal byte costs for every fixed anchor.

For positive `W`, the strict inequalities matter. Disjoint half-open intervals
can still touch and form a contiguous resident source. For example, take
`A=[2,6)`, `W=2`, `m=4`, and state `[L,R)=[0,10)`. The left window `[0,2)`
touches the anchor, so source `[0,4)` is legal even though it is not contained
in `A`. The concrete input `ABCDEFghijABCD` reaches this state by loading seed
`CDEF`, then literal `AB` on the left and literal `ghij` on the right. Its
final four bytes can copy `[0,4)`. Replacing `>` with `>=` would invalidate
the anchor-only-source assertion.

## Bounded implementation evidence

The independent oracle test file
[`test_cache_oracle.py`](../research/tests/test_cache_oracle.py) contains a
regression that starts with a valid nine-switch parse, normalizes its suffix
for `W=0,1,2,3` and `m=4`, and independently serializes and replays both forms.
It checks unchanged forced cost and frame length, decoded-byte equality, and
the appropriate switch bound. It also checks zero-width optimum equality and
the touching-window fixture above. These finite checks support the
implementation; the universal statement rests on the written proof.

"""Exact byte-cost search for resident-cache-byte-v1, separate from R1.

Only fixed, additive token prices are optimized. This is a deliberately small
DAG oracle, not the ABC1 matcher and not an optimized compression encoder.
"""
from functools import lru_cache

from .cache_format import CachePlan
from .model import Phrase

MODES = ('anchor', 'unrestricted', 'forward', 'reverse', 'pinned-forward', 'pinned-reverse')
DIRECTIONAL = ('forward', 'reverse', 'pinned-forward', 'pinned-reverse')
REVERSE = ('reverse', 'pinned-reverse')


def u_size(value):
    if type(value) is not int or not 0 <= value < 2**64:
        raise ValueError('varint argument must be uint64')
    return max(1, (value.bit_length() + 6) // 7)


def frame_size(size, payload_size):
    return 8 + u_size(size) + u_size(payload_size) + payload_size


def _token_cost(phrase, mode, n):
    shift = 1 if mode in DIRECTIONAL else 2
    tag = int(phrase.kind == 'match') if shift == 1 else (
        2 * int(phrase.kind == 'match') + int(phrase.side == 'right'))
    cost = u_size((phrase.length << shift) | tag)
    if phrase.kind == 'literal':
        return cost + phrase.length
    source = phrase.source_start
    if mode in REVERSE:
        source = n - phrase.source_end
    return cost + u_size(source)


def _header_cost(mode, a, k, parameter):
    if mode in ('anchor', 'unrestricted'):
        return 1 + u_size(a) + u_size(k) + u_size(parameter) + k
    if mode in ('pinned-forward', 'pinned-reverse'):
        return 1 + u_size(k) + u_size(parameter) + k
    return 1 + u_size(parameter)


def token_payload_cost(plan):
    """Forced payload bytes, excluding the shared frame envelope/raw fallback."""
    return (_header_cost(plan.mode, plan.anchor_start, plan.anchor_length, plan.parameter)
            + sum(_token_cost(p, plan.mode, plan.size) for p in plan.phrases))


def _merged(intervals):
    result = []
    for lo, hi in sorted(intervals):
        if lo == hi:
            continue
        if result and lo <= result[-1][1]:
            result[-1] = (result[-1][0], max(hi, result[-1][1]))
        else:
            result.append((lo, hi))
    return result


def _sources(mode, left, right, a, k, parameter, n):
    if mode == 'unrestricted':
        return [(left, right)] if left != right else []
    if mode == 'forward':
        return [(max(0, right - parameter), right)] if right else []
    if mode == 'reverse':
        return [(left, min(n, left + parameter))] if left < n else []
    width = parameter
    if mode == 'pinned-forward':
        return _merged([(a, a+k), (max(k, right-2*width), right)])
    if mode == 'pinned-reverse':
        return _merged([(a, a+k), (left, min(a, left+2*width))])
    return _merged([(a, a+k), (left, min(left+width, right)),
                    (max(left, right-width), right)])


def _source(data, target, segments, reverse):
    # U(s) is monotone: the cheapest source in an interval is its first
    # occurrence (last occurrence in original coordinates for reverse).
    candidates = []
    for lo, hi in segments:
        source = data.rfind(target, lo, hi) if reverse else data.find(target, lo, hi)
        if source >= 0:
            candidates.append(source)
    if not candidates:
        return None
    return max(candidates) if reverse else min(candidates)


def exact_parse(data, *, mode='anchor', anchor_start=0, anchor_length=4,
                parameter=2, schedule='adaptive'):
    """Minimize forced coded payload for one mode, anchor and schedule.

    Literal runs and all legal match lengths are examined. Source choice is
    reduced only by monotonicity of the static unsigned source-position price.
    """
    if not isinstance(data, bytes):
        raise TypeError('data must be bytes')
    n = len(data)
    if mode not in MODES or schedule not in ('adaptive', 'LR', 'RL'):
        raise ValueError('unknown mode or schedule')
    u_size(parameter)
    if mode in ('forward', 'reverse'):
        if parameter < 1:
            raise ValueError('rolling capacity must be positive')
        a, k = (n if mode == 'reverse' else 0), 0
    else:
        k = anchor_length
        if type(k) is not int or not 1 <= k <= n:
            raise ValueError('anchor length outside input')
        a = (0 if mode == 'pinned-forward' else n-k if mode == 'pinned-reverse'
             else anchor_start)
        if type(a) is not int or not 0 <= a <= n-k:
            raise ValueError('anchor outside input')
    reverse = mode in REVERSE

    @lru_cache(None)
    def solve(left, right):
        if left == 0 and right == n:
            return 0, None
        segments = _sources(mode, left, right, a, k, parameter, n)
        cap = max((hi-lo for lo, hi in segments), default=0)
        if mode in ('forward', 'pinned-forward'):
            sides = ('right',)
        elif reverse:
            sides = ('left',)
        elif schedule == 'LR':
            sides = ('left',) if left else ('right',)
        elif schedule == 'RL':
            sides = ('right',) if right < n else ('left',)
        else:
            sides = ('left', 'right')
        best = None
        chosen = None
        for side in sides:
            available = left if side == 'left' else n-right
            # Match before literal, longer before shorter. Sources use the
            # smallest encoded coordinate. Strict comparison preserves ties.
            for kind in ('match', 'literal'):
                lengths = (range(min(available, cap), 3, -1) if kind == 'match'
                           else range(available, 0, -1))
                for length in lengths:
                    start = left-length if side == 'left' else right
                    end = start+length
                    source = None
                    if kind == 'match':
                        source = _source(data, data[start:end], segments, reverse)
                        if source is None:
                            continue
                    phrase = Phrase(side=side, kind=kind, target_start=start, target_end=end,
                                    source_start=source,
                                    source_end=None if source is None else source+length)
                    after = (start, right) if side == 'left' else (left, end)
                    cost = _token_cost(phrase, mode, n) + solve(*after)[0]
                    if best is None or cost < best:
                        best, chosen = cost, phrase
        if chosen is None:
            raise RuntimeError("no valid extension from a nonterminal interval")
        return best, chosen

    left, right = a, a+k
    optimum = solve(left, right)[0]
    phrases = []
    while (left, right) != (0, n):
        phrase = solve(left, right)[1]
        phrases.append(phrase)
        if phrase.side == 'left':
            left = phrase.target_start
        else:
            right = phrase.target_end
    result = CachePlan(size=n, mode=mode, parameter=parameter,
                       anchor_start=a, anchor_length=k, phrases=tuple(phrases))
    if token_payload_cost(result) != _header_cost(mode, a, k, parameter) + optimum:
        raise RuntimeError("recovered plan differs from the optimal cost")
    return result


def exact_best_anchor(data, *, anchor_length=4, parameter=2, schedule='adaptive', mode='anchor'):
    if mode not in ('anchor', 'unrestricted'):
        raise ValueError('best anchor applies only to anchor models')
    if not 1 <= anchor_length <= len(data):
        raise ValueError('anchor length outside input')
    return min((exact_parse(data, mode=mode, anchor_start=a, anchor_length=anchor_length,
                            parameter=parameter, schedule=schedule)
                for a in range(len(data)-anchor_length+1)), key=token_payload_cost)

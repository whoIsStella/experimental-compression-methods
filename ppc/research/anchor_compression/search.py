from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .model import ForwardParse, Phrase, SequentialParse, SplitParse


def _check_anchor(data: bytes, anchor_start: int, anchor_length: int) -> tuple[int, int]:
    if not data:
        raise ValueError("anchor-based parsing requires a non-empty input")
    if anchor_length < 1 or anchor_length > len(data):
        raise ValueError("anchor_length must be between 1 and len(data)")
    anchor_end = anchor_start + anchor_length
    if anchor_start < 0 or anchor_end > len(data):
        raise ValueError("anchor is outside the input")
    return anchor_start, anchor_end


def midpoint_anchor_start(size: int, anchor_length: int) -> int:
    if anchor_length < 1 or anchor_length > size:
        raise ValueError("anchor_length must be between 1 and size")
    return (size - anchor_length) // 2


def _source_for(
    data: bytes,
    known_start: int,
    known_end: int,
    target_start: int,
    target_end: int,
) -> int | None:
    target = data[target_start:target_end]
    source = data.find(target, known_start, known_end)
    if source == -1:
        return None
    if source + len(target) > known_end:
        return None
    return source


def exact_forward_parse(
    data: bytes,
    *,
    min_match: int = 4,
    max_match: int | None = None,
) -> ForwardParse:
    """Minimum-phrase forward parse under the same no-overlap source rule.

    A literal consumes one byte. A match may copy any target substring whose
    source lies entirely inside the already-decoded prefix.
    """
    n = len(data)
    if n == 0:
        return ForwardParse(size=0, phrases=())

    queue = deque([0])
    previous: dict[int, tuple[int, Phrase] | None] = {0: None}

    while queue:
        pos = queue.popleft()
        if pos == n:
            break

        transitions: list[tuple[int, Phrase]] = []
        known_len = pos
        remaining = n - pos
        match_cap = min(known_len, remaining)
        if max_match is not None:
            match_cap = min(match_cap, max_match)

        for length in range(match_cap, min_match - 1, -1):
            source = _source_for(data, 0, pos, pos, pos + length)
            if source is None:
                continue
            transitions.append(
                (
                    pos + length,
                    Phrase(
                        side="right",
                        kind="match",
                        target_start=pos,
                        target_end=pos + length,
                        source_start=source,
                        source_end=source + length,
                    ),
                )
            )

        transitions.append(
            (
                pos + 1,
                Phrase(
                    side="right",
                    kind="literal",
                    target_start=pos,
                    target_end=pos + 1,
                ),
            )
        )

        for next_pos, phrase in transitions:
            if next_pos in previous:
                continue
            previous[next_pos] = (pos, phrase)
            queue.append(next_pos)

    phrases: list[Phrase] = []
    cursor = n
    while cursor != 0:
        item = previous[cursor]
        assert item is not None
        cursor, phrase = item
        phrases.append(phrase)
    phrases.reverse()

    result = ForwardParse(size=n, phrases=tuple(phrases))
    validate_forward(data, result)
    return result


def _sequential_transitions(
    data: bytes,
    left: int,
    right: int,
    *,
    min_match: int,
    max_match: int | None,
) -> list[tuple[tuple[int, int], Phrase]]:
    n = len(data)
    known_len = right - left
    transitions: list[tuple[tuple[int, int], Phrase]] = []

    if left > 0:
        cap = min(left, known_len)
        if max_match is not None:
            cap = min(cap, max_match)
        for length in range(cap, min_match - 1, -1):
            target_start = left - length
            source = _source_for(
                data,
                left,
                right,
                target_start,
                left,
            )
            if source is None:
                continue
            transitions.append(
                (
                    (target_start, right),
                    Phrase(
                        side="left",
                        kind="match",
                        target_start=target_start,
                        target_end=left,
                        source_start=source,
                        source_end=source + length,
                    ),
                )
            )

    if right < n:
        cap = min(n - right, known_len)
        if max_match is not None:
            cap = min(cap, max_match)
        for length in range(cap, min_match - 1, -1):
            source = _source_for(
                data,
                left,
                right,
                right,
                right + length,
            )
            if source is None:
                continue
            transitions.append(
                (
                    (left, right + length),
                    Phrase(
                        side="right",
                        kind="match",
                        target_start=right,
                        target_end=right + length,
                        source_start=source,
                        source_end=source + length,
                    ),
                )
            )

    # Literals are deliberately one byte in the structural reference model.
    if left > 0:
        transitions.append(
            (
                (left - 1, right),
                Phrase(
                    side="left",
                    kind="literal",
                    target_start=left - 1,
                    target_end=left,
                ),
            )
        )
    if right < n:
        transitions.append(
            (
                (left, right + 1),
                Phrase(
                    side="right",
                    kind="literal",
                    target_start=right,
                    target_end=right + 1,
                ),
            )
        )

    return transitions


def exact_sequential_parse(
    data: bytes,
    *,
    anchor_start: int,
    anchor_length: int,
    min_match: int = 4,
    max_match: int | None = None,
) -> SequentialParse:
    """Exact minimum-extension-phrase Anchor-Sequential parse.

    State is only the decoded interval [left, right). Each step extends one
    frontier and a match source must lie entirely in that already-decoded
    interval. Because every transition increases interval length, the state
    graph is acyclic; BFS is exact for the unit phrase-cost model.
    """
    anchor_start, anchor_end = _check_anchor(data, anchor_start, anchor_length)
    start = (anchor_start, anchor_end)
    goal = (0, len(data))

    queue = deque([start])
    previous: dict[
        tuple[int, int],
        tuple[tuple[int, int], Phrase] | None,
    ] = {start: None}

    while queue:
        state = queue.popleft()
        if state == goal:
            break
        left, right = state

        for next_state, phrase in _sequential_transitions(
            data,
            left,
            right,
            min_match=min_match,
            max_match=max_match,
        ):
            if next_state in previous:
                continue
            previous[next_state] = (state, phrase)
            queue.append(next_state)

    if goal not in previous:
        raise RuntimeError("no anchor-based parse found")

    phrases: list[Phrase] = []
    cursor = goal
    while cursor != start:
        item = previous[cursor]
        assert item is not None
        cursor, phrase = item
        phrases.append(phrase)
    phrases.reverse()

    result = SequentialParse(
        size=len(data),
        anchor_start=anchor_start,
        anchor_end=anchor_end,
        phrases=tuple(phrases),
    )
    validate_sequential(data, result)
    return result


def _exact_left_stream(
    data: bytes,
    *,
    anchor_start: int,
    anchor_end: int,
    min_match: int,
    max_match: int | None,
) -> tuple[Phrase, ...]:
    queue = deque([anchor_start])
    previous: dict[int, tuple[int, Phrase] | None] = {anchor_start: None}

    while queue:
        left = queue.popleft()
        if left == 0:
            break

        known_end = anchor_end
        known_len = known_end - left
        cap = min(left, known_len)
        if max_match is not None:
            cap = min(cap, max_match)

        transitions: list[tuple[int, Phrase]] = []
        for length in range(cap, min_match - 1, -1):
            target_start = left - length
            source = _source_for(
                data,
                left,
                known_end,
                target_start,
                left,
            )
            if source is None:
                continue
            transitions.append(
                (
                    target_start,
                    Phrase(
                        side="left",
                        kind="match",
                        target_start=target_start,
                        target_end=left,
                        source_start=source,
                        source_end=source + length,
                    ),
                )
            )

        transitions.append(
            (
                left - 1,
                Phrase(
                    side="left",
                    kind="literal",
                    target_start=left - 1,
                    target_end=left,
                ),
            )
        )

        for next_left, phrase in transitions:
            if next_left in previous:
                continue
            previous[next_left] = (left, phrase)
            queue.append(next_left)

    phrases: list[Phrase] = []
    cursor = 0
    while cursor != anchor_start:
        item = previous[cursor]
        assert item is not None
        cursor, phrase = item
        phrases.append(phrase)
    phrases.reverse()
    return tuple(phrases)


def _exact_right_stream(
    data: bytes,
    *,
    anchor_start: int,
    anchor_end: int,
    min_match: int,
    max_match: int | None,
) -> tuple[Phrase, ...]:
    n = len(data)
    queue = deque([anchor_end])
    previous: dict[int, tuple[int, Phrase] | None] = {anchor_end: None}

    while queue:
        right = queue.popleft()
        if right == n:
            break

        known_start = anchor_start
        known_len = right - known_start
        cap = min(n - right, known_len)
        if max_match is not None:
            cap = min(cap, max_match)

        transitions: list[tuple[int, Phrase]] = []
        for length in range(cap, min_match - 1, -1):
            source = _source_for(
                data,
                known_start,
                right,
                right,
                right + length,
            )
            if source is None:
                continue
            transitions.append(
                (
                    right + length,
                    Phrase(
                        side="right",
                        kind="match",
                        target_start=right,
                        target_end=right + length,
                        source_start=source,
                        source_end=source + length,
                    ),
                )
            )

        transitions.append(
            (
                right + 1,
                Phrase(
                    side="right",
                    kind="literal",
                    target_start=right,
                    target_end=right + 1,
                ),
            )
        )

        for next_right, phrase in transitions:
            if next_right in previous:
                continue
            previous[next_right] = (right, phrase)
            queue.append(next_right)

    phrases: list[Phrase] = []
    cursor = n
    while cursor != anchor_end:
        item = previous[cursor]
        assert item is not None
        cursor, phrase = item
        phrases.append(phrase)
    phrases.reverse()
    return tuple(phrases)


def exact_split_parse(
    data: bytes,
    *,
    anchor_start: int,
    anchor_length: int,
    min_match: int = 4,
    max_match: int | None = None,
) -> SplitParse:
    """Exact independent two-frontier parse from a shared raw anchor.

    The left stream may reference only the anchor and bytes already decoded by
    the left stream. The right stream has the symmetric rule. The streams are
    therefore independently decodable once the anchor is available.
    """
    anchor_start, anchor_end = _check_anchor(data, anchor_start, anchor_length)

    result = SplitParse(
        size=len(data),
        anchor_start=anchor_start,
        anchor_end=anchor_end,
        left_phrases=_exact_left_stream(
            data,
            anchor_start=anchor_start,
            anchor_end=anchor_end,
            min_match=min_match,
            max_match=max_match,
        ),
        right_phrases=_exact_right_stream(
            data,
            anchor_start=anchor_start,
            anchor_end=anchor_end,
            min_match=min_match,
            max_match=max_match,
        ),
    )
    validate_split(data, result)
    return result


def best_sequential_anchor(
    data: bytes,
    *,
    anchor_length: int,
    min_match: int = 4,
    max_match: int | None = None,
) -> SequentialParse:
    candidates = [
        exact_sequential_parse(
            data,
            anchor_start=start,
            anchor_length=anchor_length,
            min_match=min_match,
            max_match=max_match,
        )
        for start in range(len(data) - anchor_length + 1)
    ]

    midpoint = (len(data) - anchor_length) / 2
    return min(
        candidates,
        key=lambda result: (
            result.phrase_equivalent_count,
            result.max_reference_depth(),
            result.frontier_switches,
            abs(result.anchor_start - midpoint),
            result.anchor_start,
        ),
    )


def best_split_anchor(
    data: bytes,
    *,
    anchor_length: int,
    min_match: int = 4,
    max_match: int | None = None,
) -> SplitParse:
    candidates = [
        exact_split_parse(
            data,
            anchor_start=start,
            anchor_length=anchor_length,
            min_match=min_match,
            max_match=max_match,
        )
        for start in range(len(data) - anchor_length + 1)
    ]

    midpoint = (len(data) - anchor_length) / 2
    return min(
        candidates,
        key=lambda result: (
            result.phrase_equivalent_count,
            result.ideal_parallel_phrase_span,
            result.max_reference_depth,
            abs(result.anchor_start - midpoint),
            result.anchor_start,
        ),
    )


def validate_forward(data: bytes, result: ForwardParse) -> None:
    output = bytearray()
    for phrase in result.phrases:
        if phrase.target_start != len(output):
            raise ValueError("forward parse has a non-contiguous target")
        if phrase.kind == "literal":
            if phrase.length != 1:
                raise ValueError("reference literals must be one byte")
            output.extend(data[phrase.target_start : phrase.target_end])
            continue

        assert phrase.source_start is not None
        assert phrase.source_end is not None
        if phrase.source_start < 0 or phrase.source_end > len(output):
            raise ValueError("forward match references undecoded bytes")
        source = bytes(output[phrase.source_start : phrase.source_end])
        output.extend(source)
        if bytes(output[phrase.target_start : phrase.target_end]) != data[
            phrase.target_start : phrase.target_end
        ]:
            raise ValueError("forward match reconstructs the wrong bytes")

    if bytes(output) != data:
        raise ValueError("forward parse does not reconstruct the input")


def validate_sequential(data: bytes, result: SequentialParse) -> None:
    output: list[int | None] = [None] * len(data)
    for i in range(result.anchor_start, result.anchor_end):
        output[i] = data[i]

    left = result.anchor_start
    right = result.anchor_end

    for phrase in result.phrases:
        if phrase.side == "left":
            if phrase.target_end != left:
                raise ValueError("left phrase does not extend the frontier")
        else:
            if phrase.target_start != right:
                raise ValueError("right phrase does not extend the frontier")

        if phrase.kind == "literal":
            if phrase.length != 1:
                raise ValueError("reference literals must be one byte")
            decoded = data[phrase.target_start : phrase.target_end]
        else:
            assert phrase.source_start is not None
            assert phrase.source_end is not None
            if phrase.source_start < left or phrase.source_end > right:
                raise ValueError("match source is outside the decoded interval")
            source = output[phrase.source_start : phrase.source_end]
            if any(item is None for item in source):
                raise ValueError("match references undecoded bytes")
            decoded = bytes(int(item) for item in source)

        expected = data[phrase.target_start : phrase.target_end]
        if decoded != expected:
            raise ValueError("phrase reconstructs the wrong bytes")

        for offset, value in enumerate(decoded):
            output[phrase.target_start + offset] = value

        left = min(left, phrase.target_start)
        right = max(right, phrase.target_end)

    if left != 0 or right != len(data):
        raise ValueError("parse did not reach both ends")
    if bytes(int(item) for item in output if item is not None) != data:
        raise ValueError("parse does not reconstruct the input")


def validate_split(data: bytes, result: SplitParse) -> None:
    def run_stream(phrases: tuple[Phrase, ...], side: str) -> list[int | None]:
        output: list[int | None] = [None] * len(data)
        for i in range(result.anchor_start, result.anchor_end):
            output[i] = data[i]

        left = result.anchor_start
        right = result.anchor_end

        for phrase in phrases:
            if phrase.side != side:
                raise ValueError("phrase is in the wrong split stream")

            if side == "left" and phrase.target_end != left:
                raise ValueError("left split phrase does not extend left frontier")
            if side == "right" and phrase.target_start != right:
                raise ValueError("right split phrase does not extend right frontier")

            if phrase.kind == "literal":
                decoded = data[phrase.target_start : phrase.target_end]
            else:
                assert phrase.source_start is not None
                assert phrase.source_end is not None

                if side == "left":
                    allowed_start, allowed_end = left, result.anchor_end
                else:
                    allowed_start, allowed_end = result.anchor_start, right

                if (
                    phrase.source_start < allowed_start
                    or phrase.source_end > allowed_end
                ):
                    raise ValueError("split match crosses into the other stream")

                source = output[phrase.source_start : phrase.source_end]
                if any(item is None for item in source):
                    raise ValueError("split match references undecoded bytes")
                decoded = bytes(int(item) for item in source)

            if decoded != data[phrase.target_start : phrase.target_end]:
                raise ValueError("split phrase reconstructs the wrong bytes")

            for offset, value in enumerate(decoded):
                output[phrase.target_start + offset] = value

            left = min(left, phrase.target_start)
            right = max(right, phrase.target_end)

        return output

    left_output = run_stream(result.left_phrases, "left")
    right_output = run_stream(result.right_phrases, "right")

    merged = bytearray(data[result.anchor_start : result.anchor_end])
    reconstructed: list[int | None] = [None] * len(data)
    for i in range(result.anchor_start, result.anchor_end):
        reconstructed[i] = data[i]

    for i in range(0, result.anchor_start):
        reconstructed[i] = left_output[i]
    for i in range(result.anchor_end, len(data)):
        reconstructed[i] = right_output[i]

    if any(item is None for item in reconstructed):
        raise ValueError("split parse left an undecoded byte")
    if bytes(int(item) for item in reconstructed) != data:
        raise ValueError("split parse does not reconstruct the input")

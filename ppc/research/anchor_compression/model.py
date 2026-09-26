from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


Side = Literal["left", "right"]
Kind = Literal["literal", "match"]


@dataclass(frozen=True)
class Phrase:
    side: Side
    kind: Kind
    target_start: int
    target_end: int
    source_start: int | None = None
    source_end: int | None = None

    @property
    def length(self) -> int:
        return self.target_end - self.target_start

    def as_dict(self) -> dict:
        return {
            "side": self.side,
            "kind": self.kind,
            "target": [self.target_start, self.target_end],
            "source": (
                [self.source_start, self.source_end]
                if self.source_start is not None
                else None
            ),
            "length": self.length,
        }


@dataclass(frozen=True)
class ForwardParse:
    size: int
    phrases: tuple[Phrase, ...]

    @property
    def phrase_count(self) -> int:
        return len(self.phrases)

    @property
    def literal_phrases(self) -> int:
        return sum(phrase.kind == "literal" for phrase in self.phrases)

    @property
    def match_phrases(self) -> int:
        return sum(phrase.kind == "match" for phrase in self.phrases)

    def as_dict(self) -> dict:
        return {
            "model": "forward",
            "size": self.size,
            "phrase_count": self.phrase_count,
            "literal_phrases": self.literal_phrases,
            "match_phrases": self.match_phrases,
            "phrases": [phrase.as_dict() for phrase in self.phrases],
        }


@dataclass(frozen=True)
class SequentialParse:
    size: int
    anchor_start: int
    anchor_end: int
    phrases: tuple[Phrase, ...]

    @property
    def anchor_length(self) -> int:
        return self.anchor_end - self.anchor_start

    @property
    def extension_phrase_count(self) -> int:
        return len(self.phrases)

    @property
    def phrase_equivalent_count(self) -> int:
        # Structural comparison against forward parsing:
        # charge one literal-equivalent per raw anchor byte.
        return self.anchor_length + self.extension_phrase_count

    @property
    def literal_phrases(self) -> int:
        return sum(phrase.kind == "literal" for phrase in self.phrases)

    @property
    def match_phrases(self) -> int:
        return sum(phrase.kind == "match" for phrase in self.phrases)

    @property
    def frontier_switches(self) -> int:
        sides = [phrase.side for phrase in self.phrases]
        return sum(a != b for a, b in zip(sides, sides[1:]))

    def max_reference_depth(self) -> int:
        depth: list[int | None] = [None] * self.size
        for i in range(self.anchor_start, self.anchor_end):
            depth[i] = 0

        maximum = 0
        for phrase in self.phrases:
            if phrase.kind == "literal":
                phrase_depth = 0
            else:
                assert phrase.source_start is not None
                assert phrase.source_end is not None
                source_depths = depth[phrase.source_start : phrase.source_end]
                if any(item is None for item in source_depths):
                    raise ValueError("parse references undecoded bytes")
                phrase_depth = 1 + max(int(item) for item in source_depths)
                maximum = max(maximum, phrase_depth)

            for i in range(phrase.target_start, phrase.target_end):
                depth[i] = phrase_depth

        if any(item is None for item in depth):
            raise ValueError("parse did not decode the entire input")
        return maximum

    def as_dict(self) -> dict:
        return {
            "model": "mo-sequential",
            "size": self.size,
            "anchor": [self.anchor_start, self.anchor_end],
            "anchor_length": self.anchor_length,
            "extension_phrase_count": self.extension_phrase_count,
            "phrase_equivalent_count": self.phrase_equivalent_count,
            "literal_phrases": self.literal_phrases,
            "match_phrases": self.match_phrases,
            "frontier_switches": self.frontier_switches,
            "max_reference_depth": self.max_reference_depth(),
            "phrases": [phrase.as_dict() for phrase in self.phrases],
        }


@dataclass(frozen=True)
class SplitParse:
    size: int
    anchor_start: int
    anchor_end: int
    left_phrases: tuple[Phrase, ...]
    right_phrases: tuple[Phrase, ...]

    @property
    def anchor_length(self) -> int:
        return self.anchor_end - self.anchor_start

    @property
    def extension_phrase_count(self) -> int:
        return len(self.left_phrases) + len(self.right_phrases)

    @property
    def phrase_equivalent_count(self) -> int:
        return self.anchor_length + self.extension_phrase_count

    @property
    def ideal_parallel_phrase_span(self) -> int:
        # Anchor bytes must be available first. After that, the two streams are
        # independent by construction.
        return self.anchor_length + max(
            len(self.left_phrases),
            len(self.right_phrases),
        )

    @property
    def sequential_phrase_span(self) -> int:
        return self.phrase_equivalent_count

    @property
    def structural_parallelism(self) -> float:
        if self.ideal_parallel_phrase_span == 0:
            return 1.0
        return self.sequential_phrase_span / self.ideal_parallel_phrase_span

    def _stream_reference_depth(
        self,
        phrases: tuple[Phrase, ...],
    ) -> int:
        depth: list[int | None] = [None] * self.size
        for i in range(self.anchor_start, self.anchor_end):
            depth[i] = 0

        maximum = 0
        for phrase in phrases:
            if phrase.kind == "literal":
                phrase_depth = 0
            else:
                assert phrase.source_start is not None
                assert phrase.source_end is not None
                source_depths = depth[phrase.source_start : phrase.source_end]
                if any(item is None for item in source_depths):
                    raise ValueError("split stream crosses an unresolved dependency")
                phrase_depth = 1 + max(int(item) for item in source_depths)
                maximum = max(maximum, phrase_depth)

            for i in range(phrase.target_start, phrase.target_end):
                depth[i] = phrase_depth

        return maximum

    @property
    def max_reference_depth(self) -> int:
        return max(
            self._stream_reference_depth(self.left_phrases),
            self._stream_reference_depth(self.right_phrases),
        )

    def as_dict(self) -> dict:
        return {
            "model": "mo-split",
            "size": self.size,
            "anchor": [self.anchor_start, self.anchor_end],
            "anchor_length": self.anchor_length,
            "extension_phrase_count": self.extension_phrase_count,
            "phrase_equivalent_count": self.phrase_equivalent_count,
            "ideal_parallel_phrase_span": self.ideal_parallel_phrase_span,
            "sequential_phrase_span": self.sequential_phrase_span,
            "structural_parallelism": self.structural_parallelism,
            "max_reference_depth": self.max_reference_depth,
            "left_phrases": [phrase.as_dict() for phrase in self.left_phrases],
            "right_phrases": [phrase.as_dict() for phrase in self.right_phrases],
        }

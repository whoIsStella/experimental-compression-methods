"""Frozen synthetic event histories and an exact full-history truth oracle.

This module neither imports compaction policies nor calls a model. References
are explicit typed event IDs, not dependencies inferred from natural language.
"""

import argparse
import hashlib
import json
from pathlib import Path


ARCHETYPES = (
    "current_value", "active_old_boolean", "transitive_resolved_bridge",
    "active_requirement_ids", "historical_unreferenced", "resolved_requirement_value",
)
OUTSIDE_LIVE_SCOPE = {"historical_unreferenced", "resolved_requirement_value"}


def validate_history(events):
    """Validate complete histories; deliberately pruned contexts may dangle."""
    by_id, versions = {}, {}
    for event in events:
        identifier = event.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in by_id:
            raise ValueError("event IDs must be unique nonempty strings")
        kind = event.get("kind")
        if kind == "observation":
            if set(event) != {"id", "kind", "key", "version", "value"}:
                raise ValueError("unexpected observation fields")
            key, version = event["key"], event["version"]
            if not isinstance(key, str) or not key or type(version) is not int or version < 1:
                raise ValueError("invalid observation key or version")
            if version <= versions.get(key, 0):
                raise ValueError("observation versions must strictly increase per key")
            if type(event["value"]) not in (str, int, bool, type(None)):
                raise ValueError("diagnostic observation values must be JSON scalars")
            versions[key] = version
        elif kind == "requirement":
            if set(event) != {"id", "kind", "refs", "text"}:
                raise ValueError("unexpected requirement fields")
            refs = event["refs"]
            if not isinstance(refs, list) or len(refs) != len(set(refs)):
                raise ValueError("requirement refs must be a list of distinct IDs")
            if not isinstance(event["text"], str) or not event["text"]:
                raise ValueError("requirement text must be nonempty")
            for ref in refs:
                if ref not in by_id or by_id[ref]["kind"] not in ("observation", "requirement"):
                    raise ValueError("refs must name earlier observations or requirements")
        elif kind == "resolve":
            if set(event) != {"id", "kind", "requirement"}:
                raise ValueError("unexpected resolution fields")
            target = event["requirement"]
            if target not in by_id or by_id[target]["kind"] != "requirement":
                raise ValueError("resolution must name an earlier requirement")
        else:
            raise ValueError("unknown event kind")
        by_id[identifier] = event
    return by_id


def evaluate_query(events, query):
    """Return ({'answer': exact JSON value}, supporting event IDs in time order).

    Evaluate against the full validated history, independently of projections.
    A requirement's historical references retain their meaning after resolution.
    """
    by_id = validate_history(events)
    kind = query.get("kind")
    evidence = set()
    if kind == "current_value":
        if set(query) != {"kind", "key"}:
            raise ValueError("invalid current_value query")
        observations = [event for event in events
                        if event["kind"] == "observation" and event["key"] == query["key"]]
        if not observations:
            raise ValueError("query key has no observation")
        selected = observations[-1]
        answer = selected["value"]
        evidence.add(selected["id"])
    elif kind == "observation_value":
        if set(query) != {"kind", "observation_id"}:
            raise ValueError("invalid observation_value query")
        selected = by_id.get(query["observation_id"])
        if selected is None or selected["kind"] != "observation":
            raise ValueError("query must identify an observation")
        answer = selected["value"]
        evidence.add(selected["id"])
    elif kind == "requirement_value":
        if set(query) != {"kind", "requirement_id", "key", "negate"} or type(query["negate"]) is not bool:
            raise ValueError("invalid requirement_value query")
        root = by_id.get(query["requirement_id"])
        if root is None or root["kind"] != "requirement":
            raise ValueError("query must identify a requirement")
        matching = set()

        def follow(identifier, path):
            event = by_id[identifier]
            if event["kind"] == "observation":
                if event["key"] == query["key"]:
                    matching.add(identifier)
                    evidence.update(path + (identifier,))
            else:
                for ref in event["refs"]:
                    follow(ref, path + (identifier,))

        follow(root["id"], ())
        if len(matching) != 1:
            raise ValueError("requirement query needs exactly one reachable observation for key")
        answer = by_id[next(iter(matching))]["value"]
        if query["negate"]:
            if type(answer) is not bool:
                raise ValueError("negation is defined only for a JSON boolean")
            answer = not answer
    elif kind == "active_requirement_ids":
        if set(query) != {"kind"}:
            raise ValueError("invalid active_requirement_ids query")
        resolved = {event["requirement"] for event in events if event["kind"] == "resolve"}
        answer = sorted(event["id"] for event in events
                        if event["kind"] == "requirement" and event["id"] not in resolved)
        evidence.update(answer)
        evidence.update(event["id"] for event in events if event["kind"] == "resolve")
    else:
        raise ValueError("unknown query kind")
    ordered_evidence = [event["id"] for event in events if event["id"] in evidence]
    return {"answer": answer}, ordered_evidence


def answer_query(events, query):
    return evaluate_query(events, query)[0]


class _History:
    def __init__(self):
        self.events = []
        self.versions = {}

    def _append(self, event):
        identifier = f"e{len(self.events) + 1:03d}"
        self.events.append({"id": identifier, **event})
        return identifier

    def observe(self, key, value):
        version = self.versions.get(key, 0) + 1
        self.versions[key] = version
        return self._append({"kind": "observation", "key": key, "version": version, "value": value})

    def require(self, refs, text):
        return self._append({"kind": "requirement", "refs": list(refs), "text": text})

    def resolve(self, requirement):
        return self._append({"kind": "resolve", "requirement": requirement})


def _make_case(archetype, variant):
    history = _History()
    noise_group = variant // 2 if archetype in ("active_old_boolean", "transitive_resolved_bridge") else variant
    if archetype == "current_value":
        key = "service.mode"
        initial = history.observe(key, "booting")
        old_rule = history.require([initial], "Keep the original mode available until this requirement is resolved.")
        history.resolve(old_rule)
        other = history.observe("backup.policy", "retain")
        history.require([other], "Preserve the referenced backup policy during this run.")
        updates = ("starting", "checking", ("ready", "paused", "draining", "idle")[variant])
        query = {"kind": "current_value", "key": key}
    elif archetype == "active_old_boolean":
        key = "safety.audit_required"
        original = history.observe(key, bool(variant % 2))
        rule = history.require([original], "Do not substitute a later value for this referenced original flag.")
        other = history.observe("backup.policy", "retain")
        completed = history.require([other], "Preserve the referenced backup policy until explicitly resolved.")
        history.resolve(completed)
        updates = (True, True, True)
        query = {"kind": "requirement_value", "requirement_id": rule, "key": key, "negate": variant >= 2}
    elif archetype == "transitive_resolved_bridge":
        key = "deployment.region"
        original = history.observe(key, ("amber", "teal", "north", "south")[variant])
        bridge = history.require([original], "Pin the referenced original deployment region for this requirement.")
        rule = history.require([bridge], "Continue honoring the referenced facts even after the earlier requirement is resolved.")
        history.resolve(bridge)
        current = "silver" if variant < 2 else "central"
        updates = (current, current, current)
        query = {"kind": "requirement_value", "requirement_id": rule, "key": key, "negate": False}
    elif archetype == "active_requirement_ids":
        key = "release.channel"
        original = history.observe(key, "preview")
        first = history.require([original], "Retain the referenced release channel until explicitly resolved.")
        second = history.require([original], "Do not discard the referenced release record before resolution.")
        other = history.observe("service.enabled", True)
        third = history.require([other], "Preserve the referenced enablement decision until resolution.")
        fourth = history.require([third], "Preserve the facts referenced by the preceding requirement.")
        history.resolve(first if variant % 2 == 0 else second)
        history.resolve(third if variant < 2 else fourth)
        updates = ("testing", "candidate", "stable")
        query = {"kind": "active_requirement_ids"}
    elif archetype == "historical_unreferenced":
        key = "worker.retry_limit"
        original = history.observe(key, (-1, 0, 3, 7)[variant])
        other = history.observe("service.enabled", True)
        history.require([other], "Preserve the referenced enablement decision during this run.")
        updates = (4, 5, 6)
        query = {"kind": "observation_value", "observation_id": original}
    elif archetype == "resolved_requirement_value":
        key = "backup.mode"
        original = history.observe(key, ("cold", "warm", "mirror", "none")[variant])
        completed = history.require([original], "Keep the original backup mode in force until this requirement is resolved.")
        history.resolve(completed)
        other = history.observe("service.enabled", True)
        history.require([other], "Preserve the referenced enablement decision during this run.")
        updates = ("new", "updated", "current")
        query = {"kind": "requirement_value", "requirement_id": completed, "key": key, "negate": False}
    else:
        raise ValueError("unknown archetype")

    update_at = dict(zip((10, 18, 27), updates))
    noise_keys = ("worker.alpha.queue_depth", "worker.beta.queue_depth",
                  "worker.gamma.queue_depth", "worker.delta.queue_depth")
    while len(history.events) < 32:
        position = len(history.events) + 1
        if position in update_at:
            history.observe(key, update_at[position])
        else:
            history.observe(noise_keys[position % 4], (position * 7 + noise_group * 11) % 97)
    expected, evidence = evaluate_query(history.events, query)
    return {"id": f"{archetype}-v{variant}", "archetype": archetype, "variant": variant,
            "task_label": archetype, "events": history.events, "query": query,
            "expected": expected, "required_evidence_ids": evidence,
            "retention_scope": "outside_live_reference_guarantee" if archetype in OUTSIDE_LIVE_SCOPE
                               else "within_live_reference_guarantee"}


def _latest_with_all_instructions(events):
    """Independent collision witness projection, not the evaluated policy API."""
    last_positions = {}
    for index, event in enumerate(events):
        if event["kind"] == "observation":
            last_positions[event["key"]] = index
    return [event for index, event in enumerate(events)
            if event["kind"] != "observation" or index == last_positions[event["key"]]]


def build_workload():
    cases = [_make_case(archetype, variant) for archetype in ARCHETYPES for variant in range(4)]
    by_case = {case["id"]: case for case in cases}
    pairs = []
    for archetype in ("active_old_boolean", "transitive_resolved_bridge"):
        for low, high in ((0, 1), (2, 3)):
            left, right = by_case[f"{archetype}-v{low}"], by_case[f"{archetype}-v{high}"]
            differences = [a["id"] for a, b in zip(left["events"], right["events"]) if a != b]
            if (differences != ["e001"] or left["query"] != right["query"]
                    or _latest_with_all_instructions(left["events"]) != _latest_with_all_instructions(right["events"])
                    or left["expected"] == right["expected"]):
                raise AssertionError("paired information-loss witness is not exact")
            pairs.append({"case_ids": [left["id"], right["id"]], "differing_event_ids": differences,
                          "identical_query": True,
                          "identical_projection": "latest_observations_plus_all_requirements_and_resolutions",
                          "different_expected_answers": True})
    return {
        "schema": "state-history-diagnostic-v1",
        "synthetic": True,
        "frozen_before_policy_or_model_measurement": True,
        "contract": {
            "purpose": "Finite explicit-reference state/history diagnostic, not held-out data, novelty evidence, or general agent quality.",
            "case_count": 24, "variants_per_archetype": 4, "events_per_case": 32,
            "event_schema": {
                "observation": {"id": "unique string within history", "kind": "observation", "key": "string", "version": "positive integer increasing per key", "value": "JSON string, integer, boolean, or null"},
                "requirement": {"id": "unique string within history", "kind": "requirement", "refs": "distinct IDs of earlier observations or requirements", "text": "constraint text, not an answer field"},
                "resolve": {"id": "unique string within history", "kind": "resolve", "requirement": "ID of earlier requirement"},
            },
            "reference_semantics": "Requirement refs identify fixed historical events. Follow them transitively through requirements, including resolved requirements. Resolution changes only liveness; it never substitutes newer observations or erases historical reference meaning. References to resolution events are outside this schema.",
            "liveness": "Every requirement is active from its event until an explicit resolve event names it. Referencing a resolved requirement does not reactivate it. No implicit expiry or natural-language dependency extraction is assumed.",
            "query_schema": {
                "current_value": {"kind": "current_value", "key": "return the latest observation value for this key"},
                "observation_value": {"kind": "observation_value", "observation_id": "return this exact historical observation value"},
                "requirement_value": {"kind": "requirement_value", "requirement_id": "root requirement ID, active or resolved", "key": "must match exactly one reachable observation", "negate": "boolean; true applies Boolean NOT and requires a boolean value"},
                "active_requirement_ids": {"kind": "active_requirement_ids", "answer_rule": "lexicographically sorted IDs of requirements without an explicit resolution"},
            },
            "answer_schema": {"answer": "exact scalar JSON value or sorted list of requirement IDs; preserve type"},
            "truth_source": "Independent full-history oracle in state_history_workload.py; no model outputs, projections, or embedded answers used.",
            "evidence_ids": "Supporting observation and reference-path IDs; active-ID queries include active requirement IDs and explicit resolution IDs, in chronological order. No claim of a unique minimal evidence set.",
            "query_blindness": "Only events are passed to compaction. The separate query, expected answer, evidence IDs, case ID, archetype, variant, and scope labels must not influence compaction or be included as extra answer hints.",
            "within_live_reference_guarantee": [name for name in ARCHETYPES if name not in OUTSIDE_LIVE_SCOPE],
            "outside_live_reference_guarantee": [name for name in ARCHETYPES if name in OUTSIDE_LIVE_SCOPE],
            "outside_scope_reporting": "Keep all historical and resolved-reference cases and their losses in the main diagnostic results. Do not silently restrict the denominator to guaranteed cases.",
            "strong_controls": "Include full minified history, fixed recency, token-matched recency, latest observations plus all requirements/resolutions, and archive closure from all requirements. The live-closure candidate follows refs from active requirements and also retains latest observations and all resolutions.",
            "paired_witness_rule": "Four pairs have identical queries and identical latest-observation-plus-all-instructions projections but different full-history answers. This establishes loss of required distinctions independently of any language model behavior.",
        },
        "paired_information_loss_witnesses": pairs,
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).with_suffix(".json"))
    parser.add_argument("--check", action="store_true", help="verify the frozen file without modifying it")
    args = parser.parse_args()
    workload = build_workload()
    if args.check:
        if json.loads(args.output.read_text()) != workload:
            raise SystemExit("frozen workload differs from the deterministic definition")
    else:
        args.output.write_text(json.dumps(workload, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"path": str(args.output), "sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
                      "cases": len(workload["cases"]), "events": sum(len(case["events"]) for case in workload["cases"]),
                      "paired_information_loss_witnesses": len(workload["paired_information_loss_witnesses"]),
                      "mode": "checked" if args.check else "frozen"}, indent=2))


if __name__ == "__main__":
    main()

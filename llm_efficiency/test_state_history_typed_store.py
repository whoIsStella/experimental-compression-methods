"""Independent supported-query checks for the materialized-binding control."""

import copy
import json
from pathlib import Path
import unittest

from state_history_typed_store import materialize


def _read_store(store, query):
    """Test-only lookup using the declared store schema, not the history oracle."""
    kind = query["kind"]
    if kind == "current_value":
        found = [event for event in store["current"] if event["key"] == query["key"]]
    elif kind == "requirement_value":
        roots = [root for root in store["active_requirements"] if root["id"] == query["requirement_id"]]
        if not roots:
            return {"answer": "UNKNOWN"}
        found = [event for event in roots[0]["bindings"] if event["key"] == query["key"]]
    elif kind == "active_requirement_ids":
        return {"answer": sorted(root["id"] for root in store["active_requirements"])}
    elif kind == "observation_value":
        all_records = store["current"] + [event for root in store["active_requirements"] for event in root["bindings"]]
        by_id = {event["id"]: event for event in all_records}
        found = [by_id[query["observation_id"]]] if query["observation_id"] in by_id else []
    else:
        raise AssertionError("unexpected diagnostic query")
    if len(found) != 1:
        return {"answer": "UNKNOWN"}
    answer = found[0]["value"]
    if query.get("negate", False):
        if type(answer) is not bool:
            raise AssertionError("negation must preserve strict JSON boolean semantics")
        answer = not answer
    return {"answer": answer}


class TypedStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workload = json.loads(Path(__file__).with_name("state_history_workload.json").read_text())

    def test_resolved_bridge_is_traversed_and_shared_bindings_are_unique(self):
        events = [
            {"id": "old", "kind": "observation", "key": "flag", "version": 1, "value": False},
            {"id": "bridge", "kind": "requirement", "refs": ["old"], "text": "Keep the original flag."},
            {"id": "new", "kind": "observation", "key": "flag", "version": 2, "value": True},
            {"id": "first", "kind": "requirement", "refs": ["bridge"], "text": "Preserve these facts."},
            {"id": "done", "kind": "resolve", "requirement": "bridge"},
            {"id": "second", "kind": "requirement", "refs": ["bridge", "first"], "text": "Preserve both references."},
        ]
        result = materialize(events)
        self.assertEqual(result["current"], [events[2]])
        self.assertEqual(result["active_requirements"], [
            {"id": "first", "bindings": [events[0]]},
            {"id": "second", "bindings": [events[0]]},
        ])
        self.assertIs(type(result["active_requirements"][0]["bindings"][0]["value"]), bool)

    def test_original_record_order_and_input_are_preserved(self):
        events = [
            {"id": "a1", "kind": "observation", "key": "a", "version": 1, "value": 0},
            {"id": "b1", "kind": "observation", "key": "b", "version": 1, "value": False},
            {"id": "r", "kind": "requirement", "refs": ["b1", "a1"], "text": "Keep both records."},
            {"id": "a2", "kind": "observation", "key": "a", "version": 2, "value": "0"},
        ]
        before = copy.deepcopy(events)
        result = materialize(events)
        self.assertEqual(result["current"], [events[1], events[3]])
        self.assertEqual(result["active_requirements"][0]["bindings"], events[:2])
        self.assertEqual(events, before)
        self.assertIs(type(result["active_requirements"][0]["bindings"][0]["value"]), int)
        self.assertIs(type(result["active_requirements"][0]["bindings"][1]["value"]), bool)
        with self.assertRaises(TypeError):
            materialize(events, query={"kind": "current_value", "key": "a"})

    def test_all_sixteen_supported_answers_equal_frozen_truth(self):
        checked = 0
        for case in self.workload["cases"]:
            if case["retention_scope"] != "within_live_reference_guarantee":
                continue
            actual = _read_store(materialize(case["events"]), case["query"])
            # Canonical JSON distinguishes boolean true from numeric 1.
            self.assertEqual(json.dumps(actual, sort_keys=True), json.dumps(case["expected"], sort_keys=True), case["id"])
            checked += 1
        self.assertEqual(checked, 16)

    def test_all_four_paired_histories_remain_distinguishable(self):
        cases = {case["id"]: case for case in self.workload["cases"]}
        checked = 0
        for witness in self.workload["paired_information_loss_witnesses"]:
            left, right = (cases[identifier] for identifier in witness["case_ids"])
            self.assertEqual(left["query"], right["query"])
            left_store, right_store = materialize(left["events"]), materialize(right["events"])
            self.assertNotEqual(left_store, right_store)
            self.assertNotEqual(_read_store(left_store, left["query"]), _read_store(right_store, right["query"]))
            checked += 1
        self.assertEqual(checked, 4)

    def test_eight_outside_scope_cases_are_retained_as_unsupported(self):
        checked = 0
        for case in self.workload["cases"]:
            if case["retention_scope"] != "outside_live_reference_guarantee":
                continue
            self.assertEqual(_read_store(materialize(case["events"]), case["query"]), {"answer": "UNKNOWN"})
            self.assertNotEqual(case["expected"], {"answer": "UNKNOWN"})
            checked += 1
        self.assertEqual(checked, 8)

    def test_invalid_forward_reference_and_version_regression_are_rejected(self):
        with self.assertRaises(ValueError):
            materialize([{"id": "r", "kind": "requirement", "refs": ["future"], "text": "Invalid reference."}])
        with self.assertRaises(ValueError):
            materialize([
                {"id": "a", "kind": "observation", "key": "flag", "version": 2, "value": True},
                {"id": "b", "kind": "observation", "key": "flag", "version": 1, "value": False},
            ])


if __name__ == "__main__":
    unittest.main()

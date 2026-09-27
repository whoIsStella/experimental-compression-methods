"""Independent scope and preservation checks for partial-history projections."""
import copy
import inspect
import json
from pathlib import Path
import unittest

import tiktoken

from state_history import POLICIES, exact_answer_equal, project, serialize


MISSING = object()
GUARANTEED = {"current_value", "active_old_boolean", "transitive_resolved_bridge",
              "active_requirement_ids"}


def partial_answer(events, query):
    """Answer from supplied records only; allow dangling edges in partial history."""
    lookup = {event["id"]: event for event in events}
    kind = query["kind"]
    if kind == "active_requirement_ids":
        resolved = {event["requirement"] for event in events if event["kind"] == "resolve"}
        return {"answer": sorted(event["id"] for event in events
                                 if event["kind"] == "requirement" and event["id"] not in resolved)}
    if kind == "current_value":
        records = [event for event in events if event["kind"] == "observation" and event["key"] == query["key"]]
        if not records:
            return MISSING
        return {"answer": max(records, key=lambda record: record["version"])["value"]}
    if kind == "observation_value":
        record = lookup.get(query["observation_id"])
        return {"answer": record["value"]} if record and record["kind"] == "observation" else MISSING
    if kind != "requirement_value" or query["requirement_id"] not in lookup:
        return MISSING
    needed = {query["requirement_id"]}
    observations = {}
    processed = set()
    while needed - processed:
        identifier = next(iter(needed - processed))
        processed.add(identifier)
        record = lookup.get(identifier)
        if record is None:
            return MISSING
        if record["kind"] == "requirement":
            needed.update(record["refs"])
        elif record["kind"] == "observation" and record["key"] == query["key"]:
            observations[identifier] = record["value"]
    if len(observations) != 1:
        return MISSING
    answer = next(iter(observations.values()))
    if query.get("negate", False):
        if type(answer) is not bool:
            return MISSING
        answer = not answer
    return {"answer": answer}


def independently_needed(events, archive=False):
    """Fixed-point scan, independently of the policy's stack-based closure."""
    resolved = {event["requirement"] for event in events if event["kind"] == "resolve"}
    roots = {event["id"] for event in events if event["kind"] == "requirement"
             and (archive or event["id"] not in resolved)}
    needed = set(roots)
    while True:
        expanded = needed | {ref for event in events if event["id"] in needed
                             and event["kind"] == "requirement" for ref in event["refs"]}
        if expanded == needed:
            break
        needed = expanded
    keys = {event["key"] for event in events if event["kind"] == "observation"}
    for key in keys:
        record = max((event for event in events if event["kind"] == "observation" and event["key"] == key),
                     key=lambda event: event["version"])
        needed.add(record["id"])
    needed.update(event["id"] for event in events if event["kind"] == "resolve")
    return needed


class StateHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workload = json.loads(Path(__file__).with_name("state_history_workload.json").read_text())
        cls.cases = cls.workload["cases"]
        cls.encoding = tiktoken.get_encoding("o200k_base")

    def selected(self, case, policy):
        return project(case["events"], policy, encoding=self.encoding)

    def test_complete_frozen_domain_and_independent_full_history_answers(self):
        self.assertEqual(len(self.cases), 24)
        self.assertEqual(len({case["id"] for case in self.cases}), 24)
        self.assertEqual(len({case["archetype"] for case in self.cases}), 6)
        self.assertEqual(set(self.workload["contract"]["within_live_reference_guarantee"]), GUARANTEED)
        for case in self.cases:
            with self.subTest(case=case["id"]):
                self.assertEqual(len(case["events"]), 32)
                scope = ("within_live_reference_guarantee" if case["archetype"] in GUARANTEED
                         else "outside_live_reference_guarantee")
                self.assertEqual(case["retention_scope"], scope)
                self.assertTrue(exact_answer_equal(partial_answer(case["events"], case["query"]), case["expected"]))
                self.assertTrue(set(case["required_evidence_ids"]) <= {event["id"] for event in case["events"]})

    def test_every_policy_preserves_selected_records_order_and_source_history(self):
        for case in self.cases:
            original = copy.deepcopy(case["events"])
            lookup = {event["id"]: event for event in case["events"]}
            for policy in POLICIES:
                with self.subTest(case=case["id"], policy=policy):
                    selected = self.selected(case, policy)
                    positions = [case["events"].index(event) for event in selected]
                    self.assertEqual(positions, sorted(set(positions)))
                    self.assertTrue(all(event is lookup[event["id"]] for event in selected))
                    self.assertEqual(case["events"], original)
                    self.assertEqual(json.loads(serialize(selected)), {"events": selected})
            self.assertEqual(self.selected(case, "full"), original)
            self.assertEqual(self.selected(case, "recent8"), original[-8:])

    def test_matched_recency_is_the_largest_suffix_within_actual_token_budget(self):
        for case in self.cases:
            events = case["events"]
            count = lambda records: len(self.encoding.encode_ordinary(
                json.dumps({"events": records}, ensure_ascii=False, separators=(",", ":"))))
            budget = count(self.selected(case, "live_closure"))
            selected = self.selected(case, "recent_matched")
            self.assertLessEqual(count(selected), budget)
            self.assertEqual(selected, events[len(events) - len(selected):])
            for length in range(len(selected) + 1, len(events) + 1):
                self.assertGreater(count(events[-length:]), budget)

    def test_live_and_archive_match_independent_transitive_closures(self):
        for case in self.cases:
            with self.subTest(case=case["id"]):
                live = {event["id"] for event in self.selected(case, "live_closure")}
                archive = {event["id"] for event in self.selected(case, "archive_closure")}
                self.assertEqual(live, independently_needed(case["events"]))
                self.assertEqual(archive, independently_needed(case["events"], archive=True))
                self.assertLessEqual(live, archive)
                self.assertLessEqual({event["id"] for event in self.selected(case, "latest_all_instructions")}, archive)
                events = case["events"]
                latest = {}
                for event in events:
                    if event["kind"] == "observation":
                        latest[event["key"]] = event["id"]
                latest_control = set(latest.values()) | {event["id"] for event in events if event["kind"] != "observation"}
                self.assertEqual({event["id"] for event in self.selected(case, "latest_all_instructions")}, latest_control)
                resolutions = {event["id"] for event in case["events"] if event["kind"] == "resolve"}
                self.assertLessEqual(resolutions, live)
                self.assertLessEqual(resolutions, archive)

    def test_resolved_dependency_bridges_and_their_resolution_are_kept(self):
        checked = 0
        for case in self.cases:
            if case["archetype"] != "transitive_resolved_bridge":
                continue
            events = case["events"]
            live = {event["id"]: event for event in self.selected(case, "live_closure")}
            bridges = {event["requirement"] for event in events if event["kind"] == "resolve"}
            retained = bridges & {identifier for identifier, event in live.items() if event["kind"] == "requirement"}
            self.assertTrue(retained)
            for event in events:
                if event["kind"] == "resolve" and event["requirement"] in retained:
                    self.assertIn(event["id"], live)
            self.assertTrue(exact_answer_equal(partial_answer(list(live.values()), case["query"]), case["expected"]))
            checked += 1
        self.assertEqual(checked, 4)

    def test_declared_sufficiency_without_promising_arbitrary_history_recovery(self):
        guaranteed = unsupported = archived = 0
        for case in self.cases:
            live = partial_answer(self.selected(case, "live_closure"), case["query"])
            archive = partial_answer(self.selected(case, "archive_closure"), case["query"])
            if case["archetype"] in GUARANTEED:
                self.assertTrue(exact_answer_equal(live, case["expected"]), case["id"])
                self.assertTrue(exact_answer_equal(archive, case["expected"]), case["id"])
                guaranteed += 1
            elif case["archetype"] == "historical_unreferenced":
                self.assertIs(live, MISSING)
                self.assertIs(archive, MISSING)
                unsupported += 1
            elif case["archetype"] == "resolved_requirement_value":
                self.assertIs(live, MISSING)
                self.assertTrue(exact_answer_equal(archive, case["expected"]), case["id"])
                archived += 1
            else:
                self.fail("unclassified sufficiency scope")
        self.assertEqual((guaranteed, unsupported, archived), (16, 4, 4))

    def test_latest_projection_has_exact_paired_collisions_closed_by_dependencies(self):
        for archetype in ("active_old_boolean", "transitive_resolved_bridge"):
            group = sorted((case for case in self.cases if case["archetype"] == archetype),
                           key=lambda case: case["variant"])
            self.assertEqual(len(group), 4)
            for left, right in (group[:2], group[2:]):
                with self.subTest(archetype=archetype, pair=(left["id"], right["id"])):
                    self.assertEqual(left["query"], right["query"])
                    self.assertEqual([a["id"] for a, b in zip(left["events"], right["events"]) if a != b], ["e001"])
                    self.assertFalse(exact_answer_equal(left["expected"], right["expected"]))
                    self.assertEqual(serialize(self.selected(left, "latest_all_instructions")),
                                     serialize(self.selected(right, "latest_all_instructions")))
                    self.assertNotEqual(serialize(self.selected(left, "live_closure")),
                                        serialize(self.selected(right, "live_closure")))

    def test_projection_api_is_query_blind(self):
        self.assertNotIn("query", inspect.signature(project).parameters)
        for case in self.cases:
            for policy in POLICIES:
                before = serialize(self.selected(case, policy))
                changed = {**case, "query": {"kind": "observation_value", "observation_id": "hidden-canary"},
                           "expected": {"answer": "hidden-answer-canary"}}
                self.assertEqual(before, serialize(self.selected(changed, policy)))
        with self.assertRaises(TypeError):
            project(self.cases[0]["events"], "live_closure", query=self.cases[0]["query"])

    def test_exact_answer_typing_rejects_boolean_number_aliases_recursively(self):
        for left, right in ((False, 0), (True, 1), ({"answer": False}, {"answer": 0}),
                            ({"answer": [False, 1]}, {"answer": [0, 1]}),
                            ({"answer": None}, {"answer": "null"}),
                            ({"answer": "0"}, {"answer": 0})):
            self.assertFalse(exact_answer_equal(left, right))
        for value in (False, 0, True, 1, None, "false", {"answer": [False, 0, None]}):
            self.assertTrue(exact_answer_equal(value, copy.deepcopy(value)))


if __name__ == "__main__":
    unittest.main()

"""Established query-blind materialized-binding control for explicit event refs.

This store preserves the diagnostic's current-value, active-ID, and active
reference-value queries. It does not preserve arbitrary requirement prose or
promise historical/resolved-query coverage. No query is accepted by the API.
"""


def materialize(events):
    """Return latest observations and flattened bindings of active requirements.

    Original observation records are retained unchanged, including their IDs,
    versions, and JSON value types. Resolved intermediate requirements remain
    traversable; resolution filters roots, not historical reference meaning.
    """
    by_id, latest, requirements, resolved = {}, {}, {}, set()
    for event in events:
        identifier = event.get("id")
        if not isinstance(identifier, str) or not identifier or identifier in by_id:
            raise ValueError("event IDs must be unique nonempty strings")
        kind = event.get("kind")
        if kind == "observation":
            key, version = event.get("key"), event.get("version")
            if not isinstance(key, str) or not key or type(version) is not int or version < 1:
                raise ValueError("invalid observation key or version")
            if key in latest and version <= latest[key]["version"]:
                raise ValueError("observation versions must increase per key")
            if "value" not in event:
                raise ValueError("observation has no value")
            latest[key] = event
        elif kind == "requirement":
            refs = event.get("refs")
            if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
                raise ValueError("requirement refs must be a list of event IDs")
            if len(set(refs)) != len(refs):
                raise ValueError("duplicate requirement reference")
            if any(ref not in by_id or by_id[ref]["kind"] not in ("observation", "requirement")
                   for ref in refs):
                raise ValueError("refs must name earlier observations or requirements")
            requirements[identifier] = event
        elif kind == "resolve":
            if event.get("requirement") not in requirements:
                raise ValueError("resolution must name an earlier requirement")
            resolved.add(event["requirement"])
        else:
            raise ValueError("unknown event kind")
        by_id[identifier] = event

    current_ids = {event["id"] for event in latest.values()}
    current = [event for event in events if event["id"] in current_ids]
    active = []
    for root_id, requirement in requirements.items():
        if root_id in resolved:
            continue
        observations, visited = set(), set()
        pending = list(requirement["refs"])
        while pending:
            identifier = pending.pop()
            if identifier in visited:
                continue
            visited.add(identifier)
            event = by_id[identifier]
            if event["kind"] == "observation":
                observations.add(identifier)
            else:
                pending.extend(event["refs"])
        active.append({"id": root_id,
                       "bindings": [event for event in events if event["id"] in observations]})
    return {"current": current, "active_requirements": active}

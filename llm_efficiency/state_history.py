"""Query-agnostic event projections for the frozen state/history diagnostic.

Explicit typed references make dependency closure decidable here. This is
not an extractor of dependencies from arbitrary natural-language text.
"""
import json

POLICIES = ('full', 'recent8', 'recent_matched', 'latest_all_instructions',
            'live_closure', 'archive_closure')


def serialize(events):
    return json.dumps({'events': events}, ensure_ascii=False, separators=(',', ':'))


def index_events(events):
    by_id, latest, requirements, resolved = {}, {}, {}, set()
    for event in events:
        identifier = event['id']
        if identifier in by_id:
            raise ValueError('duplicate event ID')
        kind = event['kind']
        if kind == 'observation':
            key = event['key']
            if key in latest and event['version'] <= latest[key]['version']:
                raise ValueError('observation versions must increase per key')
            latest[key] = event
        elif kind == 'requirement':
            if any(ref not in by_id or by_id[ref]['kind'] not in ('observation', 'requirement')
                   for ref in event['refs']):
                raise ValueError('requirements must reference earlier observations/requirements')
            requirements[identifier] = event
        elif kind == 'resolve':
            if event['requirement'] not in requirements:
                raise ValueError('resolution must target an earlier requirement')
            resolved.add(event['requirement'])
        else:
            raise ValueError('unknown event kind')
        by_id[identifier] = event
    return by_id, latest, requirements, resolved


def closure(by_id, roots):
    needed = set(roots)
    pending = list(needed)
    while pending:
        event = by_id[pending.pop()]
        for ref in event.get('refs', ()):
            if ref not in needed:
                needed.add(ref)
                pending.append(ref)
    return needed


def project(events, policy, *, encoding=None):
    """Return original events in original order, without access to a query."""
    if policy not in POLICIES:
        raise ValueError('unknown policy')
    by_id, latest, requirements, resolved = index_events(events)
    if policy == 'full':
        return list(events)
    if policy == 'recent8':
        return list(events[-8:])
    if policy == 'recent_matched':
        if encoding is None:
            raise ValueError('matched recency needs its declared tokenizer')
        budget = len(encoding.encode_ordinary(serialize(project(events, 'live_closure'))))
        admissible = [list(events[start:]) for start in range(len(events)+1)
                      if len(encoding.encode_ordinary(serialize(events[start:]))) <= budget]
        return max(admissible, key=len)
    roots = set(requirements) if policy in ('latest_all_instructions', 'archive_closure') else set(requirements)-resolved
    needed = {event['id'] for event in latest.values()} | roots
    if policy in ('live_closure', 'archive_closure'):
        needed |= closure(by_id, roots)
    # Preserve explicit closure status, including resolved requirements reached
    # from an active root. Keeping all resolution records is a charged choice.
    needed |= {event['id'] for event in events if event['kind'] == 'resolve'}
    return [event for event in events if event['id'] in needed]


SYSTEM = '''Answer the query using only the supplied chronological event records.
An observation gives a key's value at its numbered version. Current value means
the latest available version for that key. A requirement's refs point to fixed
earlier observations or requirements. To answer requirement_value, recursively
follow refs and return the single referenced observation value for the queried
key; later observations do not replace it. negate=true means boolean NOT of
that value. A resolve event deactivates its named requirement; it does not
alter what that requirement historically referenced. active_requirement_ids
means all supplied requirements without a matching resolve, sorted by ID.
observation_value asks for the value of the named observation event itself.
An alternative typed_store representation gives current observations and
active_requirements. Each active requirement's bindings already contain its
transitively referenced observation records; use their original values, not
newer current values. Its active_requirements list is the complete active set.
For observation_value in a typed store, find the named ID among its current
observations or bindings. A missing historical requirement is UNKNOWN.
If records required for an answer are missing, answer "UNKNOWN"; do not guess.
Return only a JSON object with exactly one field, "answer". Preserve its JSON
type: number, boolean, string, null, or sorted array of requirement IDs.'''


def prompt(events, query):
    return serialize(events) + '\nQUERY\n' + json.dumps(query, ensure_ascii=False, separators=(',', ':'))


def exact_answer_equal(actual, expected):
    # bool is an int subclass in Python; do not accept true as numeric 1.
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(exact_answer_equal(a,b) for a,b in zip(actual,expected))
    if isinstance(actual, dict):
        return actual.keys() == expected.keys() and all(exact_answer_equal(actual[k], expected[k]) for k in actual)
    return actual == expected

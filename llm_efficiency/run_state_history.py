"""Run the frozen diagnostic on an existing local Ollama model.

One call per policy/case. No automatic retries, paid API, or hidden compactor.
Completed responses are durably appended before the next request starts.
"""
import argparse
from collections import defaultdict
import hashlib
import importlib.metadata
import json
import os
import math
from pathlib import Path
import platform
import random
import subprocess
import time
import urllib.request


from baseline import vocabulary_hash
from state_history import POLICIES, SYSTEM, exact_answer_equal, project, serialize
from state_history_typed_store import materialize
from state_history_workload import answer_query

BASE = 'http://127.0.0.1:11434'
MODEL = 'qwen3.5:0.8b'
DIGEST = 'f3817196d142eaf72ce79dfebe53dcb20bd21da87ce13e138a8f8e10a866b3a4'
OPTIONS = dict(temperature=0, seed=20260927, num_predict=96, num_ctx=8192,
               top_k=1, top_p=1, presence_penalty=0)
FORMAT = {'type':'object', 'properties':{'answer':{'type':['string','number','boolean','null','array'],
          'items':{'type':'string'}}}, 'required':['answer'], 'additionalProperties':False}
RUN_POLICIES = POLICIES + ('typed_store',)
WORKLOAD_SHA256 = 'd311430b73a881bb324de5ba46b52f9301abe6ef2aa52b70b701f6ab1f31d6af'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def context_for(events, policy, encoding):
    if policy != 'typed_store':
        selected=project(events,policy,encoding=encoding)
        return serialize(selected),[event['id'] for event in selected]
    view=materialize(events)
    shown={event['id'] for event in view['current']}
    for requirement in view['active_requirements']:
        shown.add(requirement['id'])
        shown.update(event['id'] for event in requirement['bindings'])
    text=json.dumps({'typed_store':view},ensure_ascii=False,separators=(',',':'))
    return text,[event['id'] for event in events if event['id'] in shown]


def api(path, body=None):
    request = urllib.request.Request(BASE+path, data=None if body is None else json.dumps(body).encode(),
                                     headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.load(response)


def reject_constant(value):
    raise ValueError('non-JSON numeric constant: '+value)


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate answer field")
    return result


def finite_number(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("nonfinite answer")
    return value


def grade(response, expected):
    try:
        value = json.loads(response, parse_constant=reject_constant, parse_float=finite_number,
                           object_pairs_hook=unique_fields)
    except (ValueError, TypeError):
        return None, False, 'invalid_json'
    if not isinstance(value, dict) or set(value) != {'answer'}:
        return value, False, 'invalid_answer_schema'
    return value, exact_answer_equal(value, expected), 'parsed'


def summarize(rows):
    groups = defaultdict(lambda:dict(cases=0,correct=0,unknown=0,prompt_tokens=0,
                                    output_tokens=0,projection_seconds=0.0,request_seconds=0.0,
                                    retained_events=0,by_archetype={}))
    for row in rows:
        entry=groups[row['policy']]
        entry['cases']+=1
        entry['correct']+=row['correct']
        entry['unknown']+=row['answer']=={'answer':'UNKNOWN'}
        entry['prompt_tokens']+=row['response']['prompt_eval_count']
        entry['output_tokens']+=row['response']['eval_count']
        entry['projection_seconds']+=row['projection_seconds']
        entry['request_seconds']+=row['request_seconds']
        entry['retained_events']+=len(row['shown_event_ids'])
        subgroup=entry['by_archetype'].setdefault(row['archetype'],dict(cases=0,correct=0))
        subgroup['cases']+=1
        subgroup['correct']+=row['correct']
    for entry in groups.values():
        entry['input_plus_output_tokens']=entry['prompt_tokens']+entry['output_tokens']
    return dict(groups)


def paired_vs_full(rows):
    indexed = {(r["case_id"], r["policy"]): r for r in rows}
    ids = {r["case_id"] for r in rows}
    if (len(ids) != 24 or len(rows) != len(indexed)
            or set(indexed) != {(case, policy) for case in ids for policy in RUN_POLICIES}):
        raise ValueError("incomplete or duplicate case/policy matrix")
    pairs = {}
    for policy in RUN_POLICIES[1:]:
        changes = dict(wins=0, ties=0, losses=0, prompt_tokens_saved=0, output_tokens_saved=0)
        for case in ids:
            arm, full = indexed[case, policy], indexed[case, "full"]
            delta = int(arm["correct"]) - int(full["correct"])
            changes[{-1: "losses", 0: "ties", 1: "wins"}[delta]] += 1
            changes["prompt_tokens_saved"] += full["response"]["prompt_eval_count"] - arm["response"]["prompt_eval_count"]
            changes["output_tokens_saved"] += full["response"]["eval_count"] - arm["response"]["eval_count"]
        pairs[policy] = changes
    return pairs


def load_encoding():
    import tiktoken
    if importlib.metadata.version("tiktoken") != "0.12.0":
        raise ValueError("the frozen protocol requires tiktoken 0.12.0")
    return tiktoken.get_encoding("o200k_base")


def append_record(stream, record):
    stream.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


def run(output_dir):
    here = Path(__file__).resolve().parent
    root = here.parent
    raw = (here / 'state_history_workload.json').read_bytes()
    if digest(raw) != WORKLOAD_SHA256:
        raise ValueError('frozen workload digest mismatch')
    cases = json.loads(raw)['cases']
    if len(cases) != 24 or len({case['id'] for case in cases}) != 24:
        raise ValueError('expected 24 distinct cases')
    for case in cases:
        if not exact_answer_equal(answer_query(case['events'], case['query']), case['expected']):
            raise ValueError('full-history truth mismatch')
    output_dir.mkdir(parents=True, exist_ok=False)
    models=api('/api/tags')['models']
    selected=next((m for m in models if m['name']==MODEL),None)
    if selected is None or selected['digest']!=DIGEST:
        raise ValueError('required installed local model digest does not match')
    encoding = load_encoding()
    sources=['baseline.py','state_history.py','state_history_typed_store.py','run_state_history.py','state_history_workload.py','state_history_workload.json']
    manifest=dict(schema='state-history-live-v1', model=selected,server=api('/api/version'),
                  options=OPTIONS,think=False,format=FORMAT,system=SYSTEM,
                  encoding_for_matched_recency='o200k_base',tiktoken=importlib.metadata.version('tiktoken'),
                  matched_recency_vocabulary_sha256=vocabulary_hash(encoding),
                  matched_recency_regex_sha256=digest(encoding._pat_str.encode()),
                  python=platform.python_version(),platform=platform.platform(),
                  source_sha256={name:digest((here/name).read_bytes()) for name in sources},
                  commit_sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
                  policy_order=list(RUN_POLICIES),case_order_seed=20260927,cases=len(cases),
                  expected_calls=len(cases)*len(RUN_POLICIES),start_time_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
                  request_policy='One local call per case/policy; case order shuffled; policy order cyclically rotated per case. No retries or recovery.',
                  evidence_boundary='Synthetic exact-answer diagnostic, one local quantized model. Prompt counts are reported by Ollama. Missing cached-token counters remain null. Timing is recorded, not a controlled latency comparison. No energy or general agent-performance claim.')
    with (output_dir/'manifest.json').open('x', encoding='utf-8') as stream:
        append_record(stream, manifest)
    order=list(cases)
    random.Random(20260927).shuffle(order)
    rows=[]
    with (output_dir/'responses.jsonl').open('x') as stream:
        for case_number,case in enumerate(order):
            shift=case_number%len(RUN_POLICIES)
            for policy in RUN_POLICIES[shift:]+RUN_POLICIES[:shift]:
                started=time.process_time()
                context_text,shown_ids=context_for(case['events'],policy,encoding)
                projection_seconds=time.process_time()-started
                text=context_text+'\nQUERY\n'+json.dumps(case['query'],ensure_ascii=False,separators=(',',':'))
                request=dict(model=MODEL,system=SYSTEM,prompt=text,format=FORMAT,stream=False,
                             think=False,keep_alive='5m',options=OPTIONS)
                request_hash=digest(json.dumps(request,sort_keys=True,separators=(',',':')).encode())
                inflight=dict(case_id=case['id'],policy=policy,pid=os.getpid(),request_sha256=request_hash)
                row = dict(case_id=case['id'], archetype=case['archetype'], policy=policy,
                           shown_event_ids=shown_ids, prompt=text,
                           context_o200k_tokens=len(encoding.encode_ordinary(context_text)),
                           request_sha256=request_hash, prompt_sha256=digest(text.encode()),
                           projection_seconds=projection_seconds, response=None)
                with (output_dir/'inflight.json').open('x', encoding='utf-8') as marker:
                    append_record(marker, inflight)
                started = time.perf_counter()
                try:
                    response = api('/api/generate', request)
                    row['request_seconds'] = time.perf_counter() - started
                    row['response'] = response
                    if (not isinstance(response, dict) or response.get('done') is not True
                            or not isinstance(response.get('response'), str)):
                        raise ValueError('incomplete generation')
                    # Preserve the generated text, counters and timings. The context
                    # token vector duplicates the prompt and is excluded by protocol.
                    response.pop('context', None)
                    response.setdefault('prompt_eval_cached_count', None)
                    for field in ('prompt_eval_count', 'eval_count', 'prompt_eval_cached_count'):
                        if field == 'prompt_eval_cached_count' and response[field] is None:
                            continue
                        if type(response.get(field)) is not int or response[field] < 0:
                            raise ValueError(f'invalid or missing counter {field}')
                    value, correct, status = grade(response.get('response'), case['expected'])
                    row.update(answer=value, correct=correct, parse_status=status)
                except (Exception, KeyboardInterrupt, SystemExit) as error:
                    row.setdefault('request_seconds', time.perf_counter() - started)
                    row['failure'] = dict(kind=type(error).__name__, message=str(error))
                    append_record(stream, row)
                    raise
                append_record(stream, row)
                rows.append(row)
                (output_dir/'inflight.json').unlink()
                print(json.dumps(dict(completed=len(rows),expected=manifest['expected_calls'],
                                      case=case['id'],policy=policy,correct=correct)),flush=True)
    summary=dict(status='complete',calls=len(rows),paired_vs_full=paired_vs_full(rows),
                 policies=summarize(rows),
                 responses_sha256=digest((output_dir/'responses.jsonl').read_bytes()),
                 manifest_sha256=digest((output_dir/'manifest.json').read_bytes()))
    with (output_dir/'summary.json').open('x', encoding='utf-8') as stream:
        append_record(stream, summary)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(run(args.output_dir),indent=2))

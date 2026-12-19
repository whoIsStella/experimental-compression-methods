"""Reproducible exact resident-cache byte experiments; no production speed claim."""
import argparse
from collections import Counter
import gzip
import hashlib
import itertools
import json
from pathlib import Path
import platform
import subprocess
import time

from .cache_format import decode_frame, encode_plan, encode_raw
from .cache_search import exact_parse, frame_size, token_payload_cost

MODEL = 'resident-cache-byte-v1'
METRICS = ('gain_vs_rolling', 'gain_vs_all_directional', 'adaptive_gain_vs_fixed',
           'forced_adaptive_gain_vs_fixed', 'cache_penalty', 'forced_cache_penalty',
           'gain_vs_prefix', 'gain_vs_midpoint')


def inspect_plan(data, plan):
    encoded = encode_plan(data, plan)
    decoded, stats = decode_frame(encoded)
    if decoded != data:
        raise ValueError("serialized plan did not reproduce the input")
    payload = token_payload_cost(plan)
    if len(encoded) != frame_size(len(data), payload):
        raise ValueError("frame size differs from the cost model")
    raw = encode_raw(data)
    raw_selected = len(raw) <= len(encoded)
    if plan.mode != 'unrestricted':
        budget = plan.parameter if plan.mode in ('forward', 'reverse') else plan.anchor_length+2*plan.parameter
        if stats.peak_reference_bytes > budget:
            raise ValueError("replay exceeded the reference budget")
    else:
        budget = None
    return dict(anchor_start=plan.anchor_start, forced_payload_bytes=payload,
                forced_frame_bytes=len(encoded), effective_frame_bytes=min(len(encoded),len(raw)),
                raw_selected=raw_selected, forced_peak_reference_bytes=stats.peak_reference_bytes,
                effective_peak_reference_bytes=0 if raw_selected else stats.peak_reference_bytes,
                reference_budget=budget, output_bytes=len(data),
                phrase_count=len(plan.phrases),
                frontier_switches=sum(a.side != b.side for a,b in zip(plan.phrases,plan.phrases[1:])),
                forced_frame_hex=encoded.hex())


def measure(data, *, window=2, anchor_length=4, label=None):
    n, k = len(data), anchor_length
    if not 1 <= k <= n:
        raise ValueError('input must contain anchor')
    options = dict(anchor_length=k, parameter=window)
    profiles = {}
    selected = {}
    for key, mode, schedule in (('anchor','anchor','adaptive'), ('LR','anchor','LR'),
                                ('RL','anchor','RL'), ('unrestricted','unrestricted','adaptive')):
        plans = [exact_parse(data, mode=mode, schedule=schedule, anchor_start=a, **options)
                 for a in range(n-k+1)]
        profiles[key] = [token_payload_cost(p) for p in plans]
        selected[key] = min(plans, key=token_payload_cost)
        if key == 'anchor':
            for name, a in (('prefix',0), ('midpoint',(n-k)//2), ('suffix',n-k)):
                selected[name] = plans[a]
    for mode in ('forward', 'reverse', 'pinned-forward', 'pinned-reverse'):
        selected[mode] = exact_parse(data, mode=mode, anchor_length=k,
                                     parameter=k+2*window if mode in ('forward','reverse') else window)
    modes = {key:inspect_plan(data, plan) for key,plan in selected.items()}
    effective = {key:r['effective_frame_bytes'] for key,r in modes.items()}
    forced = {key:r['forced_frame_bytes'] for key,r in modes.items()}
    if not all(u <= x <= min(y, z) for x, y, z, u in zip(
        profiles['anchor'], profiles['LR'], profiles['RL'], profiles['unrestricted'], strict=True
    )):
        raise ValueError("schedule profiles violate the optimal cost ordering")
    metrics = dict(
        gain_vs_rolling=min(effective['forward'],effective['reverse'])-effective['anchor'],
        gain_vs_all_directional=min(effective[x] for x in ('forward','reverse','pinned-forward','pinned-reverse'))-effective['anchor'],
        adaptive_gain_vs_fixed=min(effective['LR'],effective['RL'])-effective['anchor'],
        forced_adaptive_gain_vs_fixed=min(forced['LR'],forced['RL'])-forced['anchor'],
        cache_penalty=effective['anchor']-effective['unrestricted'],
        forced_cache_penalty=forced['anchor']-forced['unrestricted'],
        gain_vs_prefix=effective['prefix']-effective['anchor'],
        gain_vs_midpoint=effective['midpoint']-effective['anchor'])
    return dict(label=data.hex() if label is None else label, data_hex=data.hex(),
                data_sha256=hashlib.sha256(data).hexdigest(), size=n, anchor_length=k,
                window=window, reference_budget=k+2*window,
                raw_frame_bytes=len(encode_raw(data)), metrics=metrics,
                payload_cost_by_anchor=profiles, modes=modes)


def fixtures():
    result=[]
    for n in (16,32,64):
        result.extend([(f'unary-{n}', b'A'*n), (f'period4-{n}', b'ABCD'*(n//4))])
    for witness in ('ABBABAAB','ABBABABAAB'):
        base=b''.join(b'AB' if x=='A' else b'CD' for x in witness)
        for repeats in (1,2):
            result.append((f'scaled-{witness}-repeat{repeats}',base*repeats))
    for repeats in (2,4):
        result.append((f'separated-seed-{repeats}',b''.join(
            b'ABCD'+bytes(range(128+8*i,136+8*i)) for i in range(repeats))))
    result.append(('interior-seed',bytes(range(128,144))+b'ABCDABCD'+bytes(range(144,160))))
    for n in (16,32):
        result.append((f'distinct-{n}',bytes(range(n))))
        result.append((f'hash-{n}',hashlib.sha256(b'resident-cache-byte-v1:'+str(n).encode()).digest()[:n]))
    if len(result) != 17:
        raise ValueError("incomplete family grid")
    return result


def provenance():
    root=Path(__file__).resolve().parents[3]
    sources=list(Path(__file__).parent.glob('cache_*.py'))+[root/'ppc/docs/resident-cache-experiment.md']
    return dict(model=MODEL, min_match=4,
        commit_sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),
        source_sha256={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(sources)},
        python=platform.python_version(), platform=platform.platform(),
        note='Exact static-byte diagnostic model; logical reference bytes exclude sink, encoded input and Python overhead. Timings include instrumentation; not throughput benchmarks.')


def summarize(rows):
    hist={k:Counter() for k in METRICS}
    witnesses={k:{} for k in METRICS}
    modes={}
    total=0
    for row in rows:
        total+=1
        for metric in METRICS:
            value=row['metrics'][metric]
            hist[metric][value]+=1
            witnesses[metric].setdefault(value,row['label'])
        for mode,r in row['modes'].items():
            entry=modes.setdefault(mode,dict(effective_frame_bytes_sum=0,forced_frame_bytes_sum=0,
                                             raw_selected=0,max_forced_reference_bytes=0))
            for key in ('effective_frame_bytes','forced_frame_bytes'):
                entry[key+'_sum']+=r[key]
            entry['raw_selected']+=r['raw_selected']
            entry['max_forced_reference_bytes']=max(entry['max_forced_reference_bytes'],r['forced_peak_reference_bytes'])
    return dict(inputs=total, metrics={key:dict(histogram={str(k):v for k,v in sorted(hist[key].items())},
        first_witness_by_value={str(k):v for k,v in sorted(witnesses[key].items())}) for key in METRICS}, modes=modes)


def write_run(directory,name,rows,config):
    raw_path=directory/(name+'.jsonl.gz')
    summary_path=directory/(name+'.json')
    if raw_path.exists() or summary_path.exists():
        raise ValueError(f'refusing to overwrite {name}')
    started=time.perf_counter()
    with raw_path.open('wb') as handle, gzip.GzipFile(fileobj=handle,mode='wb',mtime=0,filename='') as raw:
        def stream():
            for row in rows:
                raw.write((json.dumps(row,sort_keys=True)+'\n').encode())
                yield row
        summary=summarize(stream())
    summary.update(config)
    summary.update(raw_file=raw_path.name, raw_sha256=hashlib.sha256(raw_path.read_bytes()).hexdigest(),
                   elapsed_seconds=time.perf_counter()-started)
    summary_path.write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
    print(json.dumps(dict(run=name,inputs=summary['inputs'],seconds=summary['elapsed_seconds'],
                         metrics=summary['metrics'])),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--max-length',type=int,default=12)
    parser.add_argument('--families',action='store_true')
    args=parser.parse_args()
    if not 4<=args.max_length<=16:
        parser.error('exhaustive maximum must be 4..16')
    args.output_dir.mkdir(parents=True,exist_ok=True)
    config=provenance()
    if args.families:
        for w in (0,2,4):
            rows=(measure(data,window=w,label=name) for name,data in fixtures())
            write_run(args.output_dir,f'families-w{w}',rows,{**config,'domain':'predetermined families',
                      'anchor_length':4,'window':w,'max_input_length':64,'exhaustive':False})
    else:
        for n in range(4,args.max_length+1):
            rows=(measure(bytes(s),label=bytes(s).decode('ascii')) for s in itertools.product(b'AB',repeat=n))
            write_run(args.output_dir,f'n{n:02}',rows,{**config,'domain':'all binary strings','alphabet':['A','B'],
                      'anchor_length':4,'window':2,'length':n,'max_length':args.max_length,'exhaustive':True})


if __name__=='__main__':
    main()

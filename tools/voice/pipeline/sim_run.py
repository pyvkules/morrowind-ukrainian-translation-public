# -*- coding: utf-8 -*-
import json, os, sys, collections, numpy as np, warnings; warnings.filterwarnings('ignore')
sys.path.insert(0, sys.argv[1]); S = sys.argv[1]
from vsim import Sim, act_feats
from vtable_build import measure
sim = Sim(S)
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
byorig = {(t.get('orig') or '').lower(): t for t in T}
for d in sys.argv[2:]:
    lines = open(os.path.join(d, 'тексти.txt'), encoding='utf-8').read().split('\n')
    rows = [(l.split(' | ')[0], byorig[l.split(' | ')[1].replace('оригінал: ', '').lower()]) for l in lines]
    # норма нашого голосу раси: медіана по згенерованих репліках цієї раси/статі
    meas = {n: measure(os.path.join(d, n)) for n, _ in rows}
    ours = collections.defaultdict(lambda: collections.defaultdict(list))
    for n, t in rows:
        for k in ('f0', 'rng', 'rms'):
            if meas[n].get(k) is not None: ours['%s|%s' % (t['race'], t['sex'])][k].append(meas[n][k])
    allb = {k: float(np.median([x for v in ours.values() for x in v[k]])) for k in ('f0', 'rng', 'rms')}
    res = []
    for n, t in rows:
        b = {k: float(np.median(v)) for k, v in ours['%s|%s' % (t['race'], t['sex'])].items()} if len(ours['%s|%s' % (t['race'], t['sex'])]['f0']) > 2 else allb
        r = sim.compare(t, os.path.join(d, n), b); r['name'] = n; res.append(r)
    keys = sorted({k for r in res for k in r if k not in ('name', 'score')})
    print(os.path.basename(d), 'схожість, середня %.1f' % np.mean([r['score'] for r in res if r['score'] is not None]))
    print('   ' + '  '.join('%s=%.2f' % (k, np.mean([r[k] for r in res if k in r])) for k in keys))
    json.dump(res, open(os.path.join(d, 'sim.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

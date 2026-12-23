# -*- coding: utf-8 -*-
import json, sys, os, collections, numpy as np
S = sys.argv[1]
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
L = {'en': 'm', 'de': 'm_de', 'fr': 'm_fr'}
def voice(t): return '%s|%s' % (t['race'], t['sex']) if t['race'] and t['sex'] in (0, 1) else None
base = {l: collections.defaultdict(lambda: collections.defaultdict(list)) for l in L}
for t in T:
    v = voice(t)
    if not v: continue
    for l, k in L.items():
        m = t.get(k)
        if not m: continue
        for f in ('f0', 'rng', 'rms'):
            if m.get(f) is not None: base[l][v][f].append(m[f])
B = {l: {v: {f: np.median(x) for f, x in d.items()} for v, d in base[l].items()} for l in L}
rows = []
for t in T:
    v = voice(t)
    if not v or not all(t.get(k) and t[k].get('f0') for k in L.values()): continue
    r = {'dial': t['dial'], 'kind': t['kind']}
    for l, k in L.items():
        m = t[k]; b = B[l][v]
        r['emo_' + l] = 12 * np.log2(m['f0'] / b['f0']); r['loud_' + l] = m['rms'] - b['rms']; r['rng_' + l] = m['rng'] / b['rng']
        r['dur_' + l] = m['dur']
    rows.append(r)
print('реплік з усіма трьома мовами:', len(rows))
def corr(a, b): return np.corrcoef([r[a] for r in rows], [r[b] for r in rows])[0, 1]
for f in ('emo', 'loud', 'rng', 'dur'):
    print('%-5s кореляція en-de %.2f  en-fr %.2f  de-fr %.2f' % (f, corr(f + '_en', f + '_de'), corr(f + '_en', f + '_fr'), corr(f + '_de', f + '_fr')))
g = collections.defaultdict(list)
for r in rows: g[r['dial'] if r['dial'] in ('Attack', 'Hit', 'Flee', 'Thief', 'Intruder', 'Idle', 'Hello') else 'інше'].append(r)
print('\n%-9s %5s | %s' % ('тип', 'n', '  емоція en/de/fr (півтони)   гучність en/de/fr (дБ)'))
for k, lst in sorted(g.items(), key=lambda kv: -len(kv[1])):
    e = [np.median([r['emo_' + l] for r in lst]) for l in L]; d = [np.median([r['loud_' + l] for r in lst]) for l in L]
    print('%-9s %5d | %+5.1f %+5.1f %+5.1f        %+5.1f %+5.1f %+5.1f' % (k, len(lst), *e, *d))
# згода: частка реплік, де всі три мови тягнуть в один бік (|emo|>2)
agree = sum(1 for r in rows if (all(r['emo_' + l] > 2 for l in L) or all(r['emo_' + l] < -2 for l in L)))
strong = sum(1 for r in rows if abs(r['emo_en']) > 2)
print('\nсильна емоція в англ.: %d; з них усі три мови в один бік: %d' % (strong, agree))
json.dump(B, open(os.path.join(S, 'voice_baselines_lang.json'), 'w', encoding='utf-8'), ensure_ascii=False, default=float)

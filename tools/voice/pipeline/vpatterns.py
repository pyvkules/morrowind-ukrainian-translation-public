# -*- coding: utf-8 -*-
import json, sys, os, collections
import numpy as np
S = sys.argv[1]
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
def vkey(t):
    # голос = раса+стать; для реплік без раси - персонаж або тека файла
    if t['race'] and t['sex'] in (0, 1): return '%s|%d' % (t['race'], t['sex'])
    if t['npc']: return 'npc:' + t['npc']
    return 'dir:' + '/'.join(t['file'].split('/')[2:-1])
for t in T: t['voice'] = vkey(t)
base = collections.defaultdict(lambda: collections.defaultdict(list))
for t in T:
    m = t['m']
    for k in ('f0', 'rng', 'rms', 'en_rate_', 'cent'):
        v = t.get('en_rate') if k == 'en_rate_' else m.get(k)
        if v is not None: base[t['voice']][k].append(v)
B = {v: {k: float(np.median(x)) for k, x in d.items()} for v, d in base.items()}
for t in T:
    m = t['m']; b = B[t['voice']]
    if m.get('f0') and b.get('f0'): t['emo'] = 12 * np.log2(m['f0'] / b['f0'])
    if m.get('rng') and b.get('rng'): t['rngf'] = m['rng'] / b['rng']
    if m.get('rms') is not None and b.get('rms') is not None: t['loud'] = m['rms'] - b['rms']
    if t.get('en_rate') and b.get('en_rate_'): t['tempo'] = t['en_rate'] / b['en_rate_']
def summ(group):
    g = collections.defaultdict(list)
    for t in T: g[group(t)].append(t)
    rows = []
    for k, lst in g.items():
        if len(lst) < 25: continue
        def med(f): 
            x = [t[f] for t in lst if t.get(f) is not None]; return np.median(x) if x else float('nan')
        es = [t['m']['end_slope'] for t in lst if t['m'].get('end_slope') is not None]
        rows.append((k, len(lst), med('emo'), med('rngf'), med('loud'), med('tempo'), np.median(es) if es else float('nan'), np.median([t['m'].get('pause_total', 0) for t in lst])))
    rows.sort(key=lambda r: -r[1])
    print('%-26s %5s %6s %5s %6s %5s %7s %6s' % ('група', 'n', 'емоц.', 'діап', 'гучн', 'темп', 'кінець', 'паузи'))
    for r in rows: print('%-26s %5d %+6.1f %5.2f %+6.1f %5.2f %+7.1f %6.2f' % r)
    print()
print('ТИП РЕПЛІКИ'); summ(lambda t: t['dial'] if t['dial'] in ('Attack','Hit','Flee','Thief','Intruder','Idle','Hello','Greeting 0','Greeting 1') else ('Voice-інше' if t['plugin'] in ('Morrowind.esm','Tribunal.esm','Bloodmoon.esm') and t['race'] else 'тема/квест'))
print('РОЗДІЛОВИЙ ЗНАК'); summ(lambda t: t['kind'])
print('ДОВЖИНА'); summ(lambda t: 'коротка <25' if t['en_letters'] < 25 else 'середня <80' if t['en_letters'] < 80 else 'довга')
print('ГОЛОСИ БЕЗ РАСИ (найбільші):')
c = collections.Counter(t['voice'] for t in T if not t['voice'].count('|'))
print(c.most_common(25))
json.dump(B, open(os.path.join(S, 'voice_baselines.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump(T, open(os.path.join(S, 'voice_table.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)

# -*- coding: utf-8 -*-
import json, os, sys
from multiprocessing import Pool
sys.path.insert(0, sys.argv[1]); S = sys.argv[1]
from vtable_build import job, letters
DEP = {'m': None, 'm_de': r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22322\Data Files',
       'm_fr': r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22323\Data Files'}
if __name__ == '__main__':
    vfs = {k.lower(): p for k, p in json.load(open(os.path.join(S, 'vfs.json'), encoding='utf-8'))['vfs'].items()}
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    have = {t['file'] for t in T}
    rows = json.load(open(os.path.join(S, 'sayrows.json'), encoding='utf-8'))
    new = []
    for r in rows:
        f = r['file']
        if f.endswith('.wav') and f not in vfs: f = f[:-4] + '.mp3'
        if f in have or f not in vfs or not r['uk']: continue
        new.append(dict(file=f, orig=vfs[f], plugin=r['plugin'], dial='Say', race='', sex=255, npc=r['actor'], cls='', fac='',
                        en=r['en'], uk=r['uk'], uses=1, uk_variants=1, en_letters=letters(r['en']), uk_letters=letters(r['uk']),
                        kind='question' if r['en'].rstrip().endswith('?') else 'exclaim' if r['en'].rstrip().endswith('!') else 'statement'))
    idx = {}
    for key, root in DEP.items():
        if not root: continue
        d = {}
        for rr, _, fs in os.walk(os.path.join(root, 'Sound')):
            for fn in fs: d[os.path.relpath(os.path.join(rr, fn), root).replace('\\', '/').lower()] = os.path.join(rr, fn)
        idx[key] = d
    with Pool(11) as pool:
        for key in DEP:
            items = [(t['file'], t['orig'] if key == 'm' else idx[key].get(t['file'])) for t in new]
            items = [i for i in items if i[1]]
            res = dict(pool.map(job, items, chunksize=8))
            for t in new:
                if t['file'] in res: t[key] = res[t['file']]
    for t in new:
        t.setdefault('m', {})
        if t['m'].get('speech'): t['en_rate'] = t['en_letters'] / t['m']['speech']
    T += new
    json.dump(T, open(os.path.join(S, 'voice_table.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('додано', len(new), 'усього', len(T), 'з нім.', sum(1 for t in new if t.get('m_de')), 'з фр.', sum(1 for t in new if t.get('m_fr')))
    print([t['file'] for t in new if 'misc' in t['file']][:30])

# -*- coding: utf-8 -*-
import json, sys, os
from multiprocessing import Pool
sys.path.insert(0, sys.argv[1])
from vtable_build import measure, job
S = sys.argv[1]
DEP = {'de': r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22322\Data Files',
       'fr': r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22323\Data Files'}
if __name__ == '__main__':
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    for lang, root in DEP.items():
        idx = {}
        for r, _, fs in os.walk(os.path.join(root, 'Sound')):
            for f in fs:
                idx[os.path.relpath(os.path.join(r, f), root).replace('\\', '/').lower()] = os.path.join(r, f)
        items = [(t['file'], idx[t['file']]) for t in T if t['file'] in idx]
        with Pool(11) as pool:
            meas = dict(pool.map(job, items, chunksize=40))
        for t in T:
            if t['file'] in meas: t['m_' + lang] = meas[t['file']]
        print(lang, len(items))
    json.dump(T, open(os.path.join(S, 'voice_table.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)

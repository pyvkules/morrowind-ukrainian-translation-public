# -*- coding: utf-8 -*-
import json, os, sys, wave
sys.path.insert(0, sys.argv[1]); S = sys.argv[1]
from voicegen3 import Gen4 as Gen2
g = Gen2(S)
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
byorig = {(t.get('orig') or '').lower(): t for t in T}
out = []
for l in open(os.path.join(S, 'pilot3', 'тексти.txt'), encoding='utf-8').read().split('\n'):
    name, src, text = l.split(' | ', 2); src = src.replace('оригінал: ', '')
    t = byorig.get(src.lower())
    if not t: print('нема', src); continue
    y, fs, info = g.render(t)
    with wave.open(os.path.join(S, 'pilot6', name), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(fs); w.writeframes(y.tobytes())
    out.append('%s | оригінал: %s | %s' % (name, src, t['uk']))
    print(name, info, t['spoken'][:60])
open(os.path.join(S, 'pilot6', 'тексти.txt'), 'w', encoding='utf-8').write('\n'.join(out))

# -*- coding: utf-8 -*-
import json, os, sys, wave, warnings; warnings.filterwarnings('ignore')
sys.path.insert(0, sys.argv[1]); S = sys.argv[1]
import torch; torch.set_grad_enabled(False)
from voicegen5 import Gen5
a, b, out = float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
g = Gen5(S, alpha=a, beta=b)
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
byorig = {(t.get('orig') or '').lower(): t for t in T}
os.makedirs(os.path.join(S, out), exist_ok=True)
lines = []
for l in open(os.path.join(S, 'pilot3', 'тексти.txt'), encoding='utf-8').read().split('\n'):
    name, src, text = l.split(' | ', 2); src = src.replace('оригінал: ', '')
    t = byorig[src.lower()]
    y, fs, info = g.render(t)
    with wave.open(os.path.join(S, out, name), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(fs); w.writeframes(y.tobytes())
    lines.append('%s | оригінал: %s | %s' % (name, src, t['uk']))
    print(name, flush=True)
open(os.path.join(S, out, 'тексти.txt'), 'w', encoding='utf-8').write('\n'.join(lines))

# -*- coding: utf-8 -*-
import os, sys, json, random, warnings; warnings.filterwarnings('ignore')
import numpy as np, torch, soundfile as sf, pyworld as pw
S = sys.argv[1]
from holos.models import HolosTTS
from ipa_uk import ipa
m = HolosTTS(device='cpu', voices_path=os.path.join(S, 'opentts', 'no_presets.pt'))
V = torch.load(os.path.join(S, 'opentts', 'voices_consented.pt'))
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
random.seed(5); texts = [t['spoken'] for t in random.sample([t for t in T if 40 < len(t['spoken']) < 110], 8)]
def feats(x, fs):
    x = x.astype(np.float64); f0, tt = pw.dio(x, fs, frame_period=10); f0 = pw.stonemask(x, f0, tt, fs); v = f0[f0 > 0]
    sp = pw.cheaptrick(x, f0, tt, fs); fr = np.linspace(0, fs / 2, sp.shape[1]); vm = f0 > 0; b = fr < 8000
    return np.median(v), 12 * np.log2(np.percentile(v, 90) / np.percentile(v, 10)), np.mean((sp[vm][:, b] * fr[b]).sum(1) / sp[vm][:, b].sum(1))
blends = {'lada': {'lada': 1}, 'tetiana': {'tetiana': 1}, 'mykyta': {'mykyta': 1}, 'oleksa': {'oleksa': 1},
          'm50': {'mykyta': .5, 'oleksa': .5}, 'f50': {'lada': .5, 'tetiana': .5},
          'm_ext_my': {'mykyta': 1.3, 'oleksa': -.3}, 'm_ext_ol': {'oleksa': 1.3, 'mykyta': -.3},
          'f_ext_la': {'lada': 1.3, 'tetiana': -.3}, 'f_ext_te': {'tetiana': 1.3, 'lada': -.3}}
res = {}
os.makedirs(os.path.join(S, 'holos_map'), exist_ok=True)
for name, w in blends.items():
    vec = sum(k * V[s] for s, k in w.items())
    F = []
    for i, t in enumerate(texts):
        a = m.generate(ipa(t), voice=vec, speed=1.0).squeeze().cpu().numpy()
        F.append(feats(a, 24000))
        if i == 0: sf.write(os.path.join(S, 'holos_map', name + '.wav'), a, 24000)
    f0, rng, cent = np.median(F, axis=0); res[name] = dict(f0=float(f0), rng=float(rng), cent=float(cent))
    print('%-10s f0=%5.0f rng=%4.1f cent=%5.0f' % (name, f0, rng, cent))
json.dump(res, open(os.path.join(S, 'holos_map', 'map.json'), 'w'), indent=1)

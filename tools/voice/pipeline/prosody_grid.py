# -*- coding: utf-8 -*-
import json, os, sys, random, warnings, itertools; warnings.filterwarnings('ignore')
import numpy as np, torch
sys.path.insert(0, sys.argv[1]); S = sys.argv[1]
torch.set_grad_enabled(False)
from voicegen3 import Gen3, TYPE, clamp
from prosody_check import stress_ok
g = Gen3(S)
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
random.seed(11)
rows = random.sample([t for t in T if t['race'] and t['sex'] in (0, 1) and 25 < len(t['spoken']) < 160], 80)
def toks(ph, pred, f0, en):
    chars = [None] + list(ph) + [None]; d = pred.numpy(); f = f0.squeeze().numpy(); e = en.squeeze().numpy()
    st = np.concatenate([[0], np.cumsum(d)[:-1]]) * 2; out = []
    for i, c in enumerate(chars):
        a, b = int(st[i]), int(st[i] + d[i] * 2); sf = f[a:b]; sf = sf[sf > 1]
        out.append(dict(c=c, dur=float(d[i]), f0=float(np.log(np.median(sf))) if len(sf) else np.nan, en=float(np.mean(e[a:b])) if b > a else np.nan))
    return out
prep = []
for t in rows:
    vec, p = g.voice(t['race'], t['sex']); emo, _ = g.emotion(t, p); ty = TYPE.get(t['dial'], dict(rng=1.0, loud=0.0))
    dur = t['m'].get('dur'); tgt = dur * clamp(t['uk_letters'] / max(t['en_letters'], 1), 0.85, 1.25) if dur and dur > 0.5 else None
    prep.append((g.phon(t['spoken']), vec, tgt, emo, p, ty, t['sex']))
print('frame ms', g.spf / 24)
for sl, ss, sp in itertools.product((1.0, 1.3, 1.5), (0.0, 1.5, 3.0), (0.0, 0.3, 1.0)):
    g.stress_len, g.stress_st, g.space = sl, ss, sp
    oks, ns, spc = [], [], []
    for ph, vec, tgt, emo, p, ty, sex in prep:
        aln, f0, en, vac, wl, pred, kind = g.encode(ph, vec, tgt, emo, p, ty, sex)
        ok, n = stress_ok(toks(ph, pred, f0, en)); oks.append(ok); ns.append(n)
        spc += [int(pred[i]) for i, k in enumerate(kind) if k == 'space']
    print('наголос x%.1f +%.1fst пробіл %.1f  ->  наголос на місці %4.1f%%  пробіл медіана %.0f кадр' % (sl, ss, sp, 100 * np.average(oks, weights=ns), np.median(spc)))

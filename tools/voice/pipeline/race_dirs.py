# -*- coding: utf-8 -*-
"""Напрямок раси в просторі голосу HolosTTS, спільний для трьох мов (трьох різних акторів)."""
import json, os, sys, random, collections, tempfile, warnings; warnings.filterwarnings('ignore')
import numpy as np, torch, miniaudio, soundfile as sf
S = sys.argv[1]
from holos.models import VoiceEncoder
enc = VoiceEncoder(device='cpu')
DEP = {'en': None, 'de': r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22322\Data Files',
       'fr': r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22323\Data Files'}
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
idx = {}
for lang, root in DEP.items():
    if not root: continue
    d = {}
    for rr, _, fs in os.walk(os.path.join(root, 'Sound')):
        for fn in fs: d[os.path.relpath(os.path.join(rr, fn), root).replace('\\', '/').lower()] = os.path.join(rr, fn)
    idx[lang] = d
groups = collections.defaultdict(list)
for t in T:
    if t['race'] and t['sex'] in (0, 1) and t['dial'] in ('Hello', 'Idle') and (t['m'].get('dur') or 0) > 1.5:
        groups['%s|%d' % (t['race'], t['sex'])].append(t)
races = [g for g, l in groups.items() if len(l) >= 30 and not g.startswith('T_')]
random.seed(7)
tmp = os.path.join(S, 'tmp_ref.wav')
E = {}
for g in races:
    picks = random.sample(groups[g], min(24, len(groups[g])))
    for lang in DEP:
        xs = []
        for t in picks:
            p = t['orig'] if lang == 'en' else idx[lang].get(t['file'])
            if not p: continue
            d = miniaudio.decode(open(p, 'rb').read(), output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=24000)
            xs.append(np.asarray(d.samples)); xs.append(np.zeros(4800, dtype=np.float32))
        if not xs: continue
        # кілька зразків по ~25 с, щоб вектор не залежав від однієї фрази
        y = np.concatenate(xs); vecs = []
        for i in range(0, max(len(y) - 24000 * 10, 1), 24000 * 25):
            sf.write(tmp, y[i:i + 24000 * 25], 24000); vecs.append(enc(tmp, max_sec=30).squeeze(0).numpy())
        E['%s|%s' % (g, lang)] = np.mean(vecs, axis=0)
    print(g, 'ok')
np.save(os.path.join(S, 'race_emb.npy'), E, allow_pickle=True)
# напрямки й згода мов
def cos(a, b): return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
dirs = {}
for part, sl in (('тембр', slice(0, 128)), ('манера', slice(128, 256))):
    print('\n' + part)
    for g in races:
        sex = g[-1]; ds = []
        for lang in DEP:
            k = '%s|%s' % (g, lang)
            if k not in E: continue
            mean = np.mean([E['%s|%s' % (h, lang)][sl] for h in races if h.endswith(sex) and '%s|%s' % (h, lang) in E], axis=0)
            ds.append(E[k][sl] - mean)
        if len(ds) < 3: continue
        c = [cos(ds[0], ds[1]), cos(ds[0], ds[2]), cos(ds[1], ds[2])]
        avg = np.mean(ds, axis=0)
        # частка спільного: довжина середнього напрямку відносно середньої довжини окремих
        shared = np.linalg.norm(avg) / np.mean([np.linalg.norm(d) for d in ds])
        dirs.setdefault(g, {})[part] = avg.tolist()
        print('  %-12s згода мов (косинуси en-de en-fr de-fr) %+.2f %+.2f %+.2f   спільна частка %.2f' % (g, *c, shared))
json.dump(dirs, open(os.path.join(S, 'race_dirs.json'), 'w'))

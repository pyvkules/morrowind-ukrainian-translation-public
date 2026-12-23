# -*- coding: utf-8 -*-
"""Еталонні зразки чотирьох дикторів opentts-uk (Apache-2.0) -> вектори голосу HolosTTS."""
import io, os, sys, warnings; warnings.filterwarnings('ignore')
import numpy as np, pyarrow.parquet as pq, soundfile as sf, torch
S = sys.argv[1]
from holos.models import VoiceEncoder
enc = VoiceEncoder(device='cpu')
vecs = {}
for v in ('lada', 'tetiana', 'mykyta', 'oleksa'):
    t = pq.read_table(os.path.join(S, 'opentts', v + '.parquet'))
    cols = t.column_names
    rows = t.to_pylist()
    rows.sort(key=lambda r: -(r.get('duration') or 0))
    acc, total = [], 0.0
    for r in rows:
        a = r['audio']; b = a['bytes'] if isinstance(a, dict) else a
        x, fs = sf.read(io.BytesIO(b))
        if x.ndim > 1: x = x[:, 0]
        acc.append(x); acc.append(np.zeros(int(fs * 0.3))); total += len(x) / fs
        if total > 25: break
    y = np.concatenate(acc)
    p = os.path.join(S, 'opentts', v + '_ref.wav'); sf.write(p, y, fs)
    vecs[v] = enc(p, max_sec=30).squeeze(0).cpu()
    print(v, cols if v == 'lada' else '', 'fs', fs, 'sec %.1f' % total, tuple(vecs[v].shape))
torch.save(vecs, os.path.join(S, 'opentts', 'voices_consented.pt'))
torch.save({}, os.path.join(S, 'opentts', 'no_presets.pt'))

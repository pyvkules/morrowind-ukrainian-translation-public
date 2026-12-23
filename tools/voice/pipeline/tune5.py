# -*- coding: utf-8 -*-
import json, os, sys, random, itertools, collections, warnings; warnings.filterwarnings('ignore')
import numpy as np, torch, soundfile as sf, torchaudio
sys.path.insert(0, sys.argv[1]); S = sys.argv[1]
torch.set_grad_enabled(False)
from voicegen5 import Gen5
from vqc import cer
from holos.models import VoiceEncoder
from faster_whisper import WhisperModel
g = Gen5(S); enc = VoiceEncoder(device='cpu')
asr = WhisperModel('large-v3-turbo', device='cpu', compute_type='int8', cpu_threads=10)
sq = torchaudio.pipelines.SQUIM_OBJECTIVE.get_model()
T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
dirs = json.load(open(os.path.join(S, 'race_dirs.json')))
random.seed(21)
groups = collections.defaultdict(list)
for t in T:
    if t['race'] and t['sex'] in (0, 1) and t['dial'] in ('Hello', 'Idle') and 30 < len(t['uk']) < 120:
        groups['%s|%d' % (t['race'], t['sex'])].append(t)
val = {gk: random.sample(groups[gk], 3) for gk in dirs if gk in groups}
tmp = os.path.join(S, 'tune_tmp'); os.makedirs(tmp, exist_ok=True)
def cos(a, b): return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
res = []
for a, b in itertools.product((0.0, 0.75, 1.5, 2.5), (0.0, 1.0, 2.0)):
    g.alpha, g.beta = a, b
    emb, cers, pq = {}, [], []
    for gk, rows in val.items():
        ys = []
        for i, t in enumerate(rows):
            y, fs, _ = g.render(t); x = y.astype(np.float32) / 32768
            p = os.path.join(tmp, '%d.wav' % i); sf.write(p, x, fs)
            segs, _ = asr.transcribe(p, language='uk', beam_size=1); cers.append(cer(t['uk'], ' '.join(s.text for s in segs)))
            with torch.no_grad(): pq.append(float(sq(torchaudio.functional.resample(torch.from_numpy(x).unsqueeze(0), fs, 16000))[1]))
            ys += [x, np.zeros(4800, np.float32)]
        sf.write(os.path.join(tmp, 'cat.wav'), np.concatenate(ys), 24000)
        emb[gk] = enc(os.path.join(tmp, 'cat.wav'), max_sec=30).squeeze(0).numpy()
    match = {'тембр': [], 'манера': []}
    for gk in val:
        sex = gk[-1]
        for part, sl in (('тембр', slice(0, 128)), ('манера', slice(128, 256))):
            mean = np.mean([emb[h][sl] for h in val if h.endswith(sex)], axis=0)
            match[part].append(cos(emb[gk][sl] - mean, np.array(dirs[gk][part])))
    r = dict(alpha=a, beta=b, timbre=float(np.mean(match['тембр'])), manner=float(np.mean(match['манера'])),
             cer=float(np.mean(cers)), pesq=float(np.mean(pq)))
    res.append(r)
    print('α=%.2f β=%.1f   збіг раси: тембр %+.2f  манера %+.2f   помилки %.3f   PESQ %.2f' % (a, b, r['timbre'], r['manner'], r['cer'], r['pesq']), flush=True)
json.dump(res, open(os.path.join(S, 'tune5.json'), 'w'), indent=1)

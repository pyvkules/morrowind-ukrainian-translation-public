# -*- coding: utf-8 -*-
"""Підбір сили напрямку раси: крок 1 без Whisper, запис після кожної комбінації."""
import json, os, sys, random, itertools, collections, time, warnings; warnings.filterwarnings('ignore')
import numpy as np, torch, soundfile as sf, torchaudio
sys.path.insert(0, sys.argv[1]); S = sys.argv[1]
torch.set_grad_enabled(False)
from voicegen5 import Gen5
from holos.models import VoiceEncoder
MODE = sys.argv[2] if len(sys.argv) > 2 else 'screen'
g = Gen5(S); enc = VoiceEncoder(device='cpu')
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
out = os.path.join(S, 'tune6.jsonl')
def cos(a, b): return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
def run(a, b, with_asr=None):
    g.alpha, g.beta = a, b
    emb, pq, cers = {}, [], []
    t0 = time.time()
    for gk, rows in val.items():
        ys = []
        for i, t in enumerate(rows):
            y, fs, _ = g.render(t); x = y.astype(np.float32) / 32768
            pq.append(float(sq(torchaudio.functional.resample(torch.from_numpy(x).unsqueeze(0), fs, 16000))[1]))
            if with_asr:
                p = os.path.join(tmp, 'a.wav'); sf.write(p, x, fs)
                segs, _ = with_asr[0].transcribe(p, language='uk', beam_size=1); cers.append(with_asr[1](t['uk'], ' '.join(s.text for s in segs)))
            ys += [x, np.zeros(4800, np.float32)]
        sf.write(os.path.join(tmp, 'cat.wav'), np.concatenate(ys), 24000)
        emb[gk] = enc(os.path.join(tmp, 'cat.wav'), max_sec=30).squeeze(0).numpy()
    m = {'тембр': [], 'манера': []}
    for gk in val:
        sex = gk[-1]
        for part, sl in (('тембр', slice(0, 128)), ('манера', slice(128, 256))):
            mean = np.mean([emb[h][sl] for h in val if h.endswith(sex)], axis=0)
            m[part].append(cos(emb[gk][sl] - mean, np.array(dirs[gk][part])))
    r = dict(alpha=a, beta=b, timbre=float(np.mean(m['тембр'])), manner=float(np.mean(m['манера'])),
             pesq=float(np.mean(pq)), sec=round(time.time() - t0, 1))
    if with_asr: r['cer'] = float(np.mean(cers))
    return r
if MODE == 'screen':
    done = set()
    if os.path.isfile(out):
        for l in open(out, encoding='utf-8'):
            d = json.loads(l); done.add((d['alpha'], d['beta']))
    for a, b in itertools.product((0.0, 0.75, 1.5, 2.5), (0.0, 1.0, 2.0)):
        if (a, b) in done: continue
        r = run(a, b)
        open(out, 'a', encoding='utf-8').write(json.dumps(r, ensure_ascii=False) + '\n')
        print('α=%.2f β=%.1f  тембр %+.2f  манера %+.2f  PESQ %.2f  (%.0f с)' % (a, b, r['timbre'], r['manner'], r['pesq'], r['sec']), flush=True)
else:   # final: Whisper на найкращих
    from faster_whisper import WhisperModel
    from vqc import cer
    asr = (WhisperModel('large-v3-turbo', device='cpu', compute_type='int8', cpu_threads=10), cer)
    rows = [json.loads(l) for l in open(out, encoding='utf-8') if 'cer' not in json.loads(l)]
    rows.sort(key=lambda r: -(r['timbre'] + r['manner'] + (r['pesq'] - 3.5)))
    base = next(r for r in rows if r['alpha'] == 0 and r['beta'] == 0)
    done = {(json.loads(l)['alpha'], json.loads(l)['beta']) for l in open(out, encoding='utf-8') if json.loads(l).get('final')}
    for r in [base] + [r for r in rows if r is not base][:3]:
        if (r['alpha'], r['beta']) in done:
            continue                      # уже заміряно в попередньому запуску
        rr = run(r['alpha'], r['beta'], asr); rr['final'] = True
        open(out, 'a', encoding='utf-8').write(json.dumps(rr, ensure_ascii=False) + '\n')
        print('ФІНАЛ α=%.2f β=%.1f  тембр %+.2f  манера %+.2f  PESQ %.2f  помилки %.3f  (%.0f с)' % (rr['alpha'], rr['beta'], rr['timbre'], rr['manner'], rr['pesq'], rr['cer'], rr['sec']), flush=True)

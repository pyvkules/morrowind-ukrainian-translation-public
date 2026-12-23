# -*- coding: utf-8 -*-
"""Автоматична перевірка згенерованої озвучки.

Для кожного файла:
  * cer   - частка помилок розпізнавання (Whisper, українська) проти тексту:
            нерозбірливе, перекручене чи обрізане дає високу цифру;
  * mos   - PESQ без еталона (torchaudio SQUIM, 1..4.5): ловить металевий
            призвук, хрипіння, артефакти;
  * акустика: перевантаження, тиша на краях, частка озвученого.
"""
import json, os, re, sys, unicodedata, wave, warnings
warnings.filterwarnings('ignore')
import numpy as np


def norm(s):
    s = unicodedata.normalize('NFD', s.lower())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')       # наголоси, бреве
    s = unicodedata.normalize('NFC', s).replace('ґ', 'г').replace('’', "'")
    return re.sub(r"[^а-яіїєa-z0-9' ]+", ' ', s).split()


def cer(ref, hyp):
    r, h = ' '.join(norm(ref)), ' '.join(norm(hyp))
    if not r:
        return 0.0
    prev = list(range(len(h) + 1))
    for i, a in enumerate(r, 1):
        cur = [i]
        for j, b in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a != b)))
        prev = cur
    return prev[-1] / len(r)


class QC:
    def __init__(self):
        import torch
        from faster_whisper import WhisperModel
        self.torch = torch
        self.asr = WhisperModel('large-v3-turbo', device='cpu', compute_type='int8', cpu_threads=10)
        import torchaudio
        b = torchaudio.pipelines.SQUIM_OBJECTIVE
        self.squim = b.get_model()

    def load(self, path):
        with wave.open(path) as w:
            fs = w.getframerate(); x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        return x, fs

    def check(self, path, text):
        x, fs = self.load(path)
        segs, _ = self.asr.transcribe(path, language='uk', beam_size=1, vad_filter=False)
        hyp = ' '.join(s.text for s in segs).strip()
        import torchaudio.functional as AF
        t = self.torch.from_numpy(x).unsqueeze(0)
        t16 = AF.resample(t, fs, 16000)
        with self.torch.no_grad():
            stoi, pesq, sisdr = self.squim(t16)
        mos = float(pesq.item())
        fr = int(fs * 0.02); n = len(x) // fr
        e = 20 * np.log10(np.sqrt(np.mean(x[:n * fr].reshape(n, fr) ** 2, axis=1)) + 1e-9)
        sp = np.where(e > e.max() - 35)[0]
        return dict(hyp=hyp, cer=round(cer(text, hyp), 3), mos=round(mos, 2),
                    clip=float(np.mean(np.abs(x) > 0.99)), lead=float(sp[0] * 0.02) if len(sp) else 0.0,
                    tail=float((n - 1 - sp[-1]) * 0.02) if len(sp) else 0.0, dur=len(x) / fs)


if __name__ == '__main__':
    q = QC()
    for d in sys.argv[1:]:
        lines = open(os.path.join(d, 'тексти.txt'), encoding='utf-8').read().split('\n')
        res = []
        for l in lines:
            name, _, text = l.split(' | ', 2)
            r = q.check(os.path.join(d, name), text); r['name'] = name; res.append(r)
            print('%-30s cer=%.2f mos=%.2f | %s' % (name, r['cer'], r['mos'], r['hyp'][:70]))
        print('%s: середній mos %.2f, cer %.3f' % (os.path.basename(d), np.mean([r['mos'] for r in res]), np.mean([r['cer'] for r in res])))
        json.dump(res, open(os.path.join(d, 'qc.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

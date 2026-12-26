# -*- coding: utf-8 -*-
"""Перегенерувати підозрілі файли пакета слабшим напрямком раси.

Напрямок раси (α 2.5, β 2) іноді виводить модель туди, де вона звучить
брудно або ковтає слова. Для таких файлів пробуємо α 1.5 β 1.5, тоді
голос без напрямку раси (0, 0), і лишаємо найкращий за оцінкою
mos - 5·cer. Результат дописується в <out>/fix.jsonl.

    python fix_flagged.py <S> <out>
"""
import json, os, sys, warnings
warnings.filterwarnings('ignore')
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from qc_all import QCmp3, MOS_MIN, CER_MAX, suspicious

TRIES = [(1.5, 1.5), (0.0, 0.0)]


def main():
    S, out = sys.argv[1], sys.argv[2]
    import torch, soundfile as sf
    torch.set_grad_enabled(False)
    from voicegen6 import Gen6
    T = {t['file']: t for t in json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))}
    logs = {}
    for n in os.listdir(out):
        if n.startswith('log.') and n.endswith('.jsonl'):
            for l in open(os.path.join(out, n), encoding='utf-8'):
                r = json.loads(l); logs[r['file']] = r
    qc = {}
    for l in open(os.path.join(out, 'qc.jsonl'), encoding='utf-8'):
        r = json.loads(l); qc[r['file']] = r
    fp = os.path.join(out, 'fix.jsonl')
    done = {json.loads(l)['file'] for l in open(fp, encoding='utf-8')} if os.path.exists(fp) else set()
    bad = [f for f, r in qc.items() if suspicious(r) and f not in done]
    print('підозрілих до виправлення', len(bad), flush=True)
    g = Gen6(S); q = QCmp3(); log = open(fp, 'a', encoding='utf-8')
    score = lambda r: r['mos'] - 5 * r['cer']
    for f in bad:
        lg = logs[f]; t = T[f.lower()]
        row = dict(t, race=lg['race'], sex=lg['sex'])
        best = dict(qc[f], a=2.5, b=2.0); path = os.path.join(out, f)
        for a, b in TRIES:
            g.alpha, g.beta = a, b
            y, fs, _ = g.render(row)
            tmp = path + '.try.mp3'
            sf.write(tmp, y.astype(np.float32) / 32768, fs, format='MP3', subtype='MPEG_LAYER_III')
            r = q.check(tmp, lg['uk'])
            for k in ('mos_orig', 'cer_orig'):
                if k in qc[f]: r[k] = qc[f][k]
            if score(r) > score(best):
                os.replace(tmp, path); best = dict(r, a=a, b=b)
            else:
                os.remove(tmp)
            if not suspicious(best):
                break
        best['file'] = f
        log.write(json.dumps(best, ensure_ascii=False) + '\n'); log.flush()
        print(f, best['a'], best['b'], best['mos'], best['cer'], flush=True)


if __name__ == '__main__':
    main()

# -*- coding: utf-8 -*-
"""Перевірка всього пакета озвучки: розбірливість (Whisper) і чистота (SQUIM).

Читає <out>/log.*.jsonl від gen_all.py, пише <out>/qc.jsonl по рядку на файл
одразу після перевірки; перезапуск продовжує. Наприкінці друкує, скільки
файлів підозрілі: чистота нижче MOS_MIN або помилки розпізнавання вище
CER_MAX. Їх перегенерує fix_flagged.py.

    python qc_all.py <out>
"""
import glob, json, os, sys, time, warnings
warnings.filterwarnings('ignore')
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vqc import QC, cer

MOS_MIN, CER_MAX = 3.0, 0.2


class QCmp3(QC):
    def load(self, path):
        import soundfile as sf
        x, fs = sf.read(path, dtype='float32')
        return (x if x.ndim == 1 else x.mean(1)), fs


def main():
    out = sys.argv[1]
    rows = {}
    for p in sorted(glob.glob(os.path.join(out, 'log.*.jsonl'))):
        for l in open(p, encoding='utf-8'):
            r = json.loads(l); rows[r['file']] = r
    qp = os.path.join(out, 'qc.jsonl')
    done = set()
    if os.path.exists(qp):
        done = {json.loads(l)['file'] for l in open(qp, encoding='utf-8')}
    todo = [r for f, r in rows.items() if f not in done]
    print('файлів %d, перевірено раніше %d, лишилось %d' % (len(rows), len(done), len(todo)), flush=True)
    q = QCmp3(); f = open(qp, 'a', encoding='utf-8'); t0 = time.time()
    for i, r in enumerate(todo, 1):
        res = q.check(os.path.join(out, r['file']), r['uk'])
        res['file'] = r['file']
        f.write(json.dumps(res, ensure_ascii=False) + '\n'); f.flush()
        if i % 25 == 0:
            print('%d/%d  %.1f с/файл' % (i, len(todo), (time.time() - t0) / i), flush=True)
    allq = [json.loads(l) for l in open(qp, encoding='utf-8')]
    bad = [x for x in allq if x['mos'] < MOS_MIN or x['cer'] > CER_MAX]
    print('усього %d: середній mos %.2f, cer %.3f; підозрілих %d' % (
        len(allq), np.mean([x['mos'] for x in allq]), np.mean([x['cer'] for x in allq]), len(bad)), flush=True)


if __name__ == '__main__':
    main()

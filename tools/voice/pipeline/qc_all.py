# -*- coding: utf-8 -*-
"""Перевірка всього пакета озвучки: розбірливість (Whisper) і чистота (SQUIM).

Читає <out>/log.*.jsonl від gen_all.py, пише <out>/qc.jsonl по рядку на файл
одразу після перевірки; перезапуск продовжує. Їх перегенерує fix_flagged.py.

Мірило - оригінал, а не стала межа: частина англійських реплік навмисно
нечиста (пошепки, п'яні, привиди, оброблений голос Даготь Ура).
  * чистота: SQUIM міряється й на оригіналі; файл підозрілий, лише коли він
    нижче MOS_MIN і гірший за оригінал більш як на MOS_GAP;
  * розбірливість: українську з англійською напряму не порівняти, тож для
    файлів з помилками розпізнавання вище CER_MAX англійський Whisper
    слухає оригінал. Якщо й оригінал нерозбірливий (вище CER_MAX), це задум.

    python qc_all.py <S> <out>
"""
import glob, json, os, sys, time, warnings
warnings.filterwarnings('ignore')
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vqc import QC, cer

MOS_MIN, CER_MAX, MOS_GAP = 3.0, 0.2, 0.3


class QCmp3(QC):
    def load(self, path):
        import soundfile as sf
        x, fs = sf.read(path, dtype='float32')
        return (x if x.ndim == 1 else x.mean(1)), fs

    def mos_of(self, path):
        import miniaudio, torch
        d = miniaudio.decode_file(path, output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=16000)
        t = torch.from_numpy(np.asarray(d.samples, dtype=np.float32)).unsqueeze(0)
        with torch.no_grad():
            return round(float(self.squim(t)[1].item()), 2)

    def cer_en(self, path, text):
        segs, _ = self.asr.transcribe(path, language='en', beam_size=1, vad_filter=False)
        return round(cer(text, ' '.join(s.text for s in segs)), 3)


def suspicious(x):
    """Чи гірший файл за оригінал. Поля mos_orig і cer_orig пише main."""
    bad_mos = x['mos'] < MOS_MIN and x['mos'] < x.get('mos_orig', 9) - MOS_GAP
    bad_cer = x['cer'] > CER_MAX and x.get('cer_orig', 0) <= CER_MAX
    return bad_mos or bad_cer


def main():
    S, out = sys.argv[1], sys.argv[2]
    T = {t['file']: t for t in json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))}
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
        t = T.get(r['file'].lower(), {})
        if t.get('orig') and os.path.isfile(t['orig']):
            res['mos_orig'] = q.mos_of(t['orig'])
            if res['cer'] > CER_MAX:
                res['cer_orig'] = q.cer_en(t['orig'], t['en'])
        f.write(json.dumps(res, ensure_ascii=False) + '\n'); f.flush()
        if i % 25 == 0:
            print('%d/%d  %.1f с/файл' % (i, len(todo), (time.time() - t0) / i), flush=True)
    allq = [json.loads(l) for l in open(qp, encoding='utf-8')]
    bad = [x for x in allq if suspicious(x)]
    print('усього %d: середній mos %.2f, cer %.3f; підозрілих %d' % (
        len(allq), np.mean([x['mos'] for x in allq]), np.mean([x['cer'] for x in allq]), len(bad)), flush=True)


if __name__ == '__main__':
    main()

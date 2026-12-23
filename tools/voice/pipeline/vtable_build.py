# -*- coding: utf-8 -*-
"""Таблиця озвучки: один рядок на звуковий файл, заміри оригінального запису."""
import json, sys, os, re, collections, csv
from multiprocessing import Pool
import numpy as np

S = sys.argv[1]


def measure(path):
    import miniaudio, pyworld as pw
    d = miniaudio.decode(open(path, 'rb').read(), output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=16000)
    x = np.asarray(d.samples, dtype=np.float64); fs = 16000
    out = dict(dur=len(x) / fs)
    if len(x) < fs * 0.15:
        return out
    # енергія по 20-мс кадрах: паузи, гучність, обрізані краї
    fr = int(fs * 0.02); n = len(x) // fr
    e = 20 * np.log10(np.sqrt(np.mean(x[:n * fr].reshape(n, fr) ** 2, axis=1)) + 1e-9)
    thr = max(e.max() - 35, -60)
    sp = e > thr
    idx = np.where(sp)[0]
    out['rms'] = float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9))
    out['peak_db'] = float(e.max())
    if len(idx):
        out['lead'] = float(idx[0] * 0.02); out['tail'] = float((n - 1 - idx[-1]) * 0.02)
        inner = sp[idx[0]:idx[-1] + 1]
        # паузи довші за 150 мс усередині фрази
        runs, cur = [], 0
        for v in inner:
            if not v: cur += 1
            else:
                if cur * 0.02 >= 0.15: runs.append(cur * 0.02)
                cur = 0
        out['pauses'] = len(runs); out['pause_total'] = float(sum(runs))
        out['speech'] = float((idx[-1] - idx[0] + 1) * 0.02 - sum(runs))
    f0, t = pw.dio(x, fs, frame_period=10); f0 = pw.stonemask(x, f0, t, fs)
    v = f0[f0 > 0]
    out['voiced'] = float((f0 > 0).mean())
    if len(v) >= 10:
        out['f0'] = float(np.median(v)); out['f0_p10'] = float(np.percentile(v, 10)); out['f0_p90'] = float(np.percentile(v, 90))
        out['rng'] = float(12 * np.log2(out['f0_p90'] / out['f0_p10']))
        # контур кінця фрази: остання третина озвучених кадрів, півтони на секунду
        vi = np.where(f0 > 0)[0]; tail = vi[int(len(vi) * 0.66):]
        if len(tail) >= 5:
            st = 12 * np.log2(f0[tail] / out['f0'])
            out['end_slope'] = float(np.polyfit(tail * 0.01, st, 1)[0])
            out['end_level'] = float(np.median(st[-5:]))
        sp_ = pw.cheaptrick(x, f0, t, fs); ap = pw.d4c(x, f0, t, fs)
        frq = np.linspace(0, fs / 2, sp_.shape[1]); vm = f0 > 0
        out['cent'] = float(np.mean((sp_[vm] * frq).sum(1) / sp_[vm].sum(1)))
        out['aper'] = float(np.mean(ap[vm][:, (frq > 1000) & (frq < 4000)]))
    return out


def job(item):
    key, path = item
    try:
        return key, measure(path)
    except Exception as ex:
        return key, {'error': str(ex)[:100]}


def letters(s):
    return len([c for c in (s or '') if c.isalpha()])


if __name__ == '__main__':
    rows = json.load(open(os.path.join(S, 'voxrows.json'), encoding='utf-8'))
    vfs = {k.lower(): p for k, p in json.load(open(os.path.join(S, 'vfs.json'), encoding='utf-8'))['vfs'].items()}
    order = {}
    for i, r in enumerate(rows):
        order.setdefault(r['plugin'], i)
    by = collections.defaultdict(list)
    for r in rows:
        by[r['snd'].replace('\\', '/').lower()].append(r)
    table = []
    for k, lst in by.items():
        lst.sort(key=lambda r: order[r['plugin']])
        r = dict(lst[0])
        r['file'] = 'sound/' + k
        r['orig'] = vfs.get(r['file'])
        r['uses'] = len(lst)
        r['uk_variants'] = len(set(x['uk'] for x in lst))
        r['en_letters'] = letters(r['en']); r['uk_letters'] = letters(r['uk'])
        r['kind'] = ('question' if r['en'].rstrip().endswith('?') else 'exclaim' if r['en'].rstrip().endswith('!') else 'statement')
        table.append(r)
    items = [(t['file'], t['orig']) for t in table if t['orig']]
    with Pool(11) as pool:
        meas = dict(pool.map(job, items, chunksize=40))
    for t in table:
        m = meas.get(t['file'], {})
        t['m'] = m
        if m.get('speech'):
            t['en_rate'] = t['en_letters'] / m['speech']
    json.dump(table, open(os.path.join(S, 'voice_table.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    cols = ['file', 'plugin', 'dial', 'race', 'sex', 'npc', 'kind', 'uses', 'uk_variants', 'en_letters', 'uk_letters', 'en_rate']
    mcols = ['dur', 'speech', 'lead', 'tail', 'pauses', 'pause_total', 'rms', 'peak_db', 'voiced', 'f0', 'f0_p10', 'f0_p90', 'rng', 'end_slope', 'end_level', 'cent', 'aper']
    with open(os.path.join(S, 'voice_table.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols + mcols + ['en', 'uk'])
        for t in table:
            w.writerow([t.get(c, '') for c in cols] + [('%.3f' % t['m'][c]) if isinstance(t['m'].get(c), float) else t['m'].get(c, '') for c in mcols] + [t['en'], t['uk']])
    print(len(table), 'errors', sum(1 for t in table if 'error' in t['m']))

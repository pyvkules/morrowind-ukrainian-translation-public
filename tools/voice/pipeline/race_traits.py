# -*- coding: utf-8 -*-
"""Характер голосу раси в оригіналах трьох мов: шипіння, муркотіння, хрип, форманти."""
import json, os, sys, random, collections, warnings
warnings.filterwarnings('ignore')
from multiprocessing import Pool
import numpy as np

S = sys.argv[1]
DEP = {'en': None, 'de': r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22322\Data Files',
       'fr': r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22323\Data Files'}


def traits(path):
    import miniaudio, parselmouth
    from parselmouth.praat import call
    d = miniaudio.decode(open(path, 'rb').read(), output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=22050)
    x = np.asarray(d.samples, dtype=np.float64); fs = 22050
    if len(x) < fs * 0.6: return None
    snd = parselmouth.Sound(x, sampling_frequency=fs)
    out = {}
    # спектр по кадрах 20 мс
    fr = int(fs * 0.02); n = len(x) // fr
    X = np.abs(np.fft.rfft(x[:n * fr].reshape(n, fr) * np.hanning(fr), axis=1)) ** 2
    f = np.fft.rfftfreq(fr, 1 / fs)
    tot = X.sum(1) + 1e-12; act = 10 * np.log10(tot) > 10 * np.log10(tot.max()) - 35
    hf = X[:, (f > 4000) & (f < 9000)].sum(1) / tot
    out['sib_ratio'] = float(np.mean(hf[act]))                          # частка 4-9 кГц
    sib = act & (hf > 0.35)
    out['sib_frac'] = float(sib.sum() / max(act.sum(), 1))              # частка кадрів-шиплячих
    # модуляція гучності 20-40 Гц (муркотіння, гарчання) у кадрах по 5 мс
    hop = int(fs * 0.005); m = len(x) // hop
    env = np.sqrt(np.mean(x[:m * hop].reshape(m, hop) ** 2, axis=1))
    env = env - np.convolve(env, np.ones(20) / 20, mode='same')
    E = np.abs(np.fft.rfft(env * np.hanning(len(env)))) ** 2; ef = np.fft.rfftfreq(len(env), 0.005)
    out['am_20_40'] = float(E[(ef > 20) & (ef < 40)].sum() / (E[(ef > 2) & (ef < 80)].sum() + 1e-12))
    # хрип: джитер, шимер, HNR
    pp = call(snd, 'To PointProcess (periodic, cc)', 60, 500)
    out['jitter'] = float(call(pp, 'Get jitter (local)', 0, 0, 0.0001, 0.02, 1.3))
    out['shimmer'] = float(call([snd, pp], 'Get shimmer (local)', 0, 0, 0.0001, 0.02, 1.3, 1.6))
    h = call(snd, 'To Harmonicity (cc)', 0.01, 60, 0.1, 1.0)
    out['hnr'] = float(call(h, 'Get mean', 0, 0))
    # форманти голосних
    fm = call(snd, 'To Formant (burg)', 0.0, 5, 5500, 0.025, 50)
    for k in (1, 2, 3):
        out['F%d' % k] = float(call(fm, 'Get quantile', k, 0, 0, 'hertz', 0.5))
    return {k: v for k, v in out.items() if v == v}


def job(item):
    key, path = item
    try: return key, traits(path)
    except Exception: return key, None


if __name__ == '__main__':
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
        if t['race'] and t['sex'] in (0, 1) and t['dial'] in ('Hello', 'Idle'): groups['%s|%d' % (t['race'], t['sex'])].append(t)
    random.seed(3)
    items = []
    for g, lst in groups.items():
        if len(lst) < 40: continue
        for t in random.sample(lst, min(60, len(lst))):
            for lang in DEP:
                p = t['orig'] if lang == 'en' else idx[lang].get(t['file'])
                if p: items.append(((g, lang, t['file']), p))
    with Pool(11) as pool:
        res = pool.map(job, items, chunksize=6)
    agg = collections.defaultdict(lambda: collections.defaultdict(list))
    for (g, lang, f), r in res:
        if r:
            for k, v in r.items(): agg[(g, lang)][k].append(v)
    out = {'%s|%s' % k: {kk: float(np.median(vv)) for kk, vv in d.items()} | {'n': len(d['hnr'])} for k, d in agg.items()}
    json.dump(out, open(os.path.join(S, 'race_traits.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    # z-оцінки відносно своєї статі й мови, і згода мов
    keys = ['sib_ratio', 'sib_frac', 'am_20_40', 'jitter', 'shimmer', 'hnr', 'F1', 'F2', 'F3']
    races = sorted({k.rsplit('|', 2)[0] + '|' + k.rsplit('|', 2)[1] for k in out})
    print('%-22s ' % 'раса|стать' + ' '.join('%9s' % k for k in keys))
    for r in races:
        sex = r.rsplit('|', 1)[1]
        cells = []
        for k in keys:
            zs = []
            for lang in DEP:
                pool_ = [v[k] for kk, v in out.items() if kk.endswith('|%s|%s' % (sex, lang)) and k in v]
                me = out.get('%s|%s' % (r, lang))
                if me and k in me and len(pool_) > 3:
                    zs.append((me[k] - np.mean(pool_)) / (np.std(pool_) + 1e-9))
            cells.append('%+4.1f/%d' % (np.mean(zs), sum(1 for z in zs if np.sign(z) == np.sign(np.mean(zs)) and abs(z) > 0.5)) if zs else '   -  ')
        print('%-22s ' % r + ' '.join('%9s' % c for c in cells))

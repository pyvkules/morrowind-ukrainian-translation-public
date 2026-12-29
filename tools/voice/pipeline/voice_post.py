# -*- coding: utf-8 -*-
"""Обробка згенерованої озвучки під характер звуку оригіналу.

Що підганяємо (лише міряні величини, не голос актора):
  * паузи: тихі проміжки всередині репліки в нас удвічі довші, ніж в
    акторів (медіана 0.6 с проти 0.2-0.35 с). Вкорочуємо кожну паузу в
    стільки разів, у скільки наша медіана довша за оригінальну для цього
    голосу, але не коротше MIN_PAUSE;
  * спектр широкими смугами: у нас на 250-500 Гц на 1.5-6.7 дБ більше
    низу, ніж в оригіналах. Поправка по октавах (125 Гц - 8 кГц) - різниця
    середніх спектрів оригіналу й нашого для голосу, обмежена ±MAX_EQ дБ.
    Октави ширші за форманти, тож упізнаваність голосу актора не
    переноситься;
  * придих: в оригіналах гармонік менше відносно шуму (HNR бретонки 11 дБ
    проти наших 15, данмера 1.6 проти 10). Підмішуємо шум зі спектром
    самого голосу лише там, де звучить голос, щоб HNR наблизився до
    оригіналу на BREATH_SHARE різниці.

  Сила придиху добирається калібруванням: найсильніший шум, за якого
  чистота SQUIM нашого файла не нижча за медіану оригіналів цього голосу
  більш як на MOS_SLACK. Перша спроба з придихом «за HNR» давала
  аргоніанину 1.1 при 3.0 в оригіналів: SQUIM карає шум, і хриплий
  оригінал данмера (1.4) - єдиний, де такий рівень доречний.

    python voice_post.py profile <S> <тека пакета> <профілі.json>
    python voice_post.py calibrate <S> <тека пакета> <профілі.json>
    python voice_post.py apply <профілі.json> <раса|стать> <вхід.wav|mp3> <вихід.wav>
    python voice_post.py pack <профілі.json> <сирий пакет> <готовий пакет>
      (весь пакет; раса й стать - з log.*.jsonl генерації; продовжує з місця
      зупинки; сирий пакет лишається, щоб можна було обробити інакше)
"""
import json, os, random, sys
import numpy as np

FS = 24000
BANDS = [125, 250, 500, 1000, 2000, 4000, 8000]
MIN_PAUSE, MAX_EQ, BREATH_SHARE = 0.12, 6.0, 0.6
MOS_SLACK = 0.2
BREATH_TOP, BREATH_TRIM = 3000.0, -6.0   # Гц; дБ поверх каліброваного
BREATH = False   # 28.12.2026 користувач обрав варіант без шуму (7f); --breath вмикає придих
LEVELS = [-30, -25, -21, -18, -15, -12, -9, -6]


def load(p):
    import miniaudio
    d = miniaudio.decode(open(p, 'rb').read(), output_format=miniaudio.SampleFormat.FLOAT32,
                         nchannels=1, sample_rate=FS)
    return np.asarray(d.samples, dtype=np.float64)


def frames_db(x, hop=0.01):
    n = int(FS * hop); m = len(x) // n
    return 20 * np.log10(np.sqrt((x[:m * n].reshape(m, n) ** 2).mean(1)) + 1e-9), n


def pauses(x):
    """[(початок, кінець)] у відліках: тиша > 120 мс усередині репліки."""
    e, n = frames_db(x); sp = e > e.max() - 35; idx = np.where(sp)[0]
    out = []
    if not len(idx):
        return out
    start = None
    for i in range(idx[0], idx[-1] + 1):
        if not sp[i] and start is None:
            start = i
        elif sp[i] and start is not None:
            if i - start >= 12:
                out.append((start * n, i * n))
            start = None
    return out


def octaves(x):
    n = 1024; w = np.hanning(n)
    fr = np.array([np.abs(np.fft.rfft(x[i:i + n] * w)) ** 2 for i in range(0, len(x) - n, 256)])
    e = 10 * np.log10(fr.sum(1) + 1e-12); P = fr[e > e.max() - 35].mean(0)
    f = np.fft.rfftfreq(n, 1 / FS)
    o = np.array([10 * np.log10(P[(f >= b / np.sqrt(2)) & (f < b * np.sqrt(2))].sum() + 1e-12) for b in BANDS])
    return o - o[3]


def hnr(x):
    import parselmouth
    h = parselmouth.Sound(x, FS).to_harmonicity_cc().values
    h = h[h > -100]
    return float(np.median(h)) if len(h) else np.nan


def profile(S, pack, out):
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    groups = {}
    for t in T:
        if t.get('race') and t.get('sex') in (0, 1) and t['dial'] == 'Hello' and 40 < len(t['en']) < 160:
            groups.setdefault('%s|%d' % (t['race'], t['sex']), []).append(t)
    random.seed(3); res = {}
    if os.path.exists(out):
        res = json.load(open(out, encoding='utf-8'))
    for g, rows in sorted(groups.items()):
        if g in res:
            continue
        rows = random.sample(rows, min(30, len(rows)))
        O, U, ho, hu, po, pu = [], [], [], [], [], []
        for t in rows:
            ours = os.path.join(pack, t['file'])
            if not (os.path.isfile(t['orig']) and os.path.isfile(ours)):
                continue
            a, b = load(t['orig']), load(ours)
            O.append(octaves(a)); U.append(octaves(b)); ho.append(hnr(a)); hu.append(hnr(b))
            po += [(e - s) / FS for s, e in pauses(a)]; pu += [(e - s) / FS for s, e in pauses(b)]
        if len(O) < 5:
            continue
        eq = np.clip(np.mean(O, 0) - np.mean(U, 0), -MAX_EQ, MAX_EQ)
        res[g] = dict(n=len(O), eq=[round(float(v), 2) for v in eq],
                      hnr_orig=round(float(np.nanmedian(ho)), 1), hnr_ours=round(float(np.nanmedian(hu)), 1),
                      pause_orig=round(float(np.median(po)), 3) if po else None,
                      pause_ours=round(float(np.median(pu)), 3) if pu else None)
        print(g, res[g], flush=True)
        json.dump(res, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def calibrate(S, pack, out):
    import torch, torchaudio
    sq = torchaudio.pipelines.SQUIM_OBJECTIVE.get_model()
    def mos(x):
        t = torchaudio.functional.resample(torch.from_numpy(x.astype(np.float32)).unsqueeze(0), FS, 16000)
        with torch.no_grad():
            return float(sq(t)[1])
    prof = json.load(open(out, encoding='utf-8'))
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    om = {}
    for l in open(os.path.join(S, 'orig_measure.jsonl'), encoding='utf-8'):
        r = json.loads(l); om[r['file']] = r.get('mos')
    random.seed(11)
    for g, p in prof.items():
        if 'breath_db' in p:
            continue
        race, sx = g.rsplit('|', 1)
        rows = [t for t in T if t.get('race') == race and t.get('sex') == int(sx) and t['dial'] == 'Hello'
                and 40 < len(t['en']) < 160 and os.path.isfile(os.path.join(pack, t['file']))]
        if not rows:
            continue
        target = float(np.median([om[t['file']] for t in rows if om.get(t['file'])]))
        smp = random.sample(rows, min(5, len(rows)))
        base = []
        for t in smp:
            x = load(os.path.join(pack, t['file']))
            if p.get('pause_orig') and p.get('pause_ours'):
                x = shorten_pauses(x, p['pause_orig'] / p['pause_ours'])
            base.append(equalize(x, p['eq']))
        best = -60
        for db in LEVELS:
            m = float(np.median([mos(add_breath(x, db)) for x in base]))
            if m < target - MOS_SLACK:
                break
            best = db
        p['breath_db'] = best; p['mos_orig'] = round(target, 2)
        print(g, 'чистота оригіналів %.2f -> придих %d дБ' % (target, best), flush=True)
        json.dump(prof, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def shorten_pauses(x, ratio):
    if ratio >= 1:
        return x
    out, last = [], 0
    for s, e in pauses(x):
        L = e - s; keep = max(int(MIN_PAUSE * FS), int(L * ratio))
        if keep >= L:
            continue
        cut = (L - keep) // 2
        out.append(x[last:s + cut]); last = e - (L - keep - cut)
    out.append(x[last:])
    return np.concatenate(out)


def equalize(x, eq):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / FS)
    lf = np.log2(np.maximum(f, 1)); g = np.interp(lf, np.log2(BANDS), eq)
    return np.fft.irfft(X * 10 ** (g / 20), n=len(x))


def add_breath(x, db):
    """Придих: шум лише в смузі подиху й лише на голосних.

    Перша версія (шум зі спектром усієї репліки, обвідна від повної
    гучності) звучала як шипіння в усіх записах, найбільше в данмера
    (відгук користувача 28.12.2026): шум сягав 4-11 кГц і йшов ще й за
    свистячими. Тепер шум обрізано вище BREATH_TOP Гц, а гучність його
    йде за енергією нижче 1 кГц, тобто за голосними.
    """
    if db <= -60:
        return x
    rng = np.random.default_rng(7)
    N = np.fft.rfft(rng.standard_normal(len(x))); f = np.fft.rfftfreq(len(x), 1 / FS)
    X = np.abs(np.fft.rfft(x)); env = np.convolve(X, np.ones(64) / 64, mode='same')
    lp = np.clip((BREATH_TOP * 1.5 - f) / (BREATH_TOP * 0.5), 0, 1)       # 1 до BREATH_TOP, 0 від 1.5x
    noise = np.fft.irfft(N * env * lp, n=len(x)); noise /= (np.sqrt((noise ** 2).mean()) + 1e-12)
    low = np.fft.irfft(np.fft.rfft(x) * (f < 1000), n=len(x))             # голосні, без свистячих
    w = int(FS * 0.02); a = np.sqrt(np.convolve(low ** 2, np.ones(w) / w, mode='same'))
    a *= np.sqrt((x ** 2).mean()) / (np.sqrt((low ** 2).mean()) + 1e-12)
    return x + noise * a * 10 ** ((db + BREATH_TRIM) / 20)


def apply(prof, voice, x):
    p = prof.get(voice)
    if not p:
        return x
    if p.get('pause_orig') and p.get('pause_ours'):
        x = shorten_pauses(x, p['pause_orig'] / p['pause_ours'])
    x = equalize(x, p['eq'])
    if BREATH and 'breath_db' in p:
        x = add_breath(x, p['breath_db'])
    pk = np.max(np.abs(x))
    if pk > 0.97:
        x *= 0.97 / pk
    return x


def pack(prof_path, src, dst):
    import glob, time
    import soundfile as sf
    prof = json.load(open(prof_path, encoding='utf-8'))
    rows = {}
    for p in glob.glob(os.path.join(src, 'log.*.jsonl')):
        for l in open(p, encoding='utf-8'):
            r = json.loads(l); rows[r['file']] = r
    t0 = time.time(); done = 0
    for f, r in rows.items():
        out = os.path.join(dst, f)
        if os.path.exists(out):
            continue
        inp = os.path.join(src, f)
        if not os.path.isfile(inp):
            continue
        x = apply(prof, '%s|%d' % (r['race'], r['sex']), load(inp))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = out + '.part'
        sf.write(tmp, np.clip(x, -1, 1).astype(np.float32), FS, format='MP3', subtype='MPEG_LAYER_III')
        os.replace(tmp, out); done += 1
        if done % 200 == 0:
            print('%d/%d  %.2f с/файл' % (done, len(rows), (time.time() - t0) / done), flush=True)
    print('готово', done, flush=True)


def main():
    if sys.argv[1] == 'pack':
        pack(*sys.argv[2:5]); return
    if sys.argv[1] == 'profile':
        profile(*sys.argv[2:5])
    elif sys.argv[1] == 'calibrate':
        calibrate(*sys.argv[2:5])
    elif sys.argv[1] == 'apply':
        global BREATH
        BREATH = '--breath' in sys.argv
        prof = json.load(open(sys.argv[2], encoding='utf-8'))
        x = apply(prof, sys.argv[3], load(sys.argv[4]))
        import wave
        with wave.open(sys.argv[5], 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(FS)
            w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


if __name__ == '__main__':
    main()

# -*- coding: utf-8 -*-
"""Характер раси шарами, як у Krotos Dehumaniser: вільна заміна під наш пакет.

Навіщо. Голос liltts передає гру (емоції, наголоси), але всі раси звучать
однаково. Насичення, полиці й доданий шум (проби `race_ab` 2 і 3) користувач
відкинув: «лише робить звук гучнішим, немає того гарчання». Практики ігрового
звуку роблять істот не ефектом поверх голосу, а шарами, зліпленими з ним, і
ніколи не тягнуть висоту разом з формантами. Тут так само:

  formant  - деформація обвідної спектра в STFT (висота не рухається);
  pitch    - зсув висоти з поверненням формант на місце;
  world=1  - висота, форманти, breath (неперіодичність, хрип) і jitter через
             вокодер WORLD: природніше на великих зсувах; там само f0_range
             (розмах інтонації), ap_low (<1 - періодичніший низ), env_eq (дБ по
             смугах LTAS - вирівнювання до оригіналу раси), h1 (дБ, тихіша перша
             гармоніка - напружений голос);
  sub      - копія голосу на октаву нижче з тими самими формантами (маса);
  subharm  - субгармоніка: сусідні періоди голосу по черзі гучніші й тихіші
             (коливання на f0/2, як у несправжніх голосових складок);
  growl    - гарчання: майже періодичні м'які поштовхи на f0/2 з шумом у їхньому ритмі,
             пропущене крізь обвідну цього ж голосу, лише на голосних, тож
             воно вимовляє ті самі звуки, а не шумить поверх;
  rough    - шорсткість: випадкова модуляція 15-45 Гц на голосних, розмиває
             гармоніки, як хрип в оригіналах;
  drive    - тепле перевантаження лише шару гарчання (0..1);
  fry      - вокальний фрай (рипіння) з імпульсами 40-70 Гц, найбільше в
             кінцях фраз;
  purr     - муркотіння: модуляція гучності 20-28 Гц на голосних;
  hiss     - шипіння: підсилення 4-10 кГц на шиплячих;
  low      - вага: полиця низу, дБ.
Рівні шарів - у дБ відносно голосу (None - шару нема). Пресети - RACE нижче,
стартові, доводяться на слух.

    python creature.py <in.wav> <out.wav> --voice "Orc|0" [--set growl=-10 ...]
    python creature.py --batch <тека_in> <тека_out> --table <voice_table.json>
"""
import argparse, json, math, os, sys
import numpy as np
import soundfile as sf
from scipy.signal import lfilter, butter, sosfiltfilt

N_FFT, HOP = 1024, 256

# стартові пресети: голос раси -> шари
RACE = {
    # Orc|0 підігнано за замірами 30 реплік (research/voice/growl_anatomy.py, 02.01.2027):
    # висота, розмах, субгармоніки, HNR і усереднений спектр - як в оригіналі
    'Orc|0':      dict(world=1, pitch=-8, formant=1.0, f0_range=1.25, ap_low=0.6, h1=3.5, subharm=0.28,
                       env_eq=[-4, -3, -4.6, -5.3, -4.0, -3.8, -4.2, -2.5, -1.4, -1.7, -2.4, -3.0, -2.3,
                               -0.1, 0.5, -1.9, -2.9, -0.4, 2.1, -0.7, -2.0, 0]),
    'Orc|1':      dict(formant=0.95, subharm=0.3, growl=-12, rough=0.1, fry=0.2, low=1.5),
    'Dark Elf|0': dict(formant=0.97, subharm=0.35, growl=-6, rough=0.2, fry=0.4),
    'Dark Elf|1': dict(formant=0.99, subharm=0.1, growl=-15, fry=0.2),
    'Nord|0':     dict(formant=0.93, subharm=0.15, low=2),
    'Nord|1':     dict(formant=0.97),
    'Khajiit|0':  dict(formant=1.04, purr=0.35, subharm=0.2, growl=-10),
    'Khajiit|1':  dict(formant=1.05, purr=0.25, growl=-16),
    'Argonian|0': dict(formant=1.05, hiss=6, subharm=0.25, growl=-9, rough=0.2, fry=0.2),
    'Argonian|1': dict(formant=1.06, hiss=5, growl=-14, rough=0.1),
    'Redguard|0': dict(formant=0.95, low=1.5, subharm=0.08),
    'Redguard|1': dict(formant=0.98),
    'High Elf|0': dict(formant=1.02),
    'High Elf|1': dict(formant=1.03),
    'Wood Elf|0': dict(formant=1.03),
    'Wood Elf|1': dict(formant=1.04),
}


# ---------- аналіз ----------

def stft(x):
    w = np.hanning(N_FFT)
    pad = np.concatenate([np.zeros(N_FFT // 2), x, np.zeros(N_FFT)])
    n = 1 + (len(pad) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    return np.fft.rfft(pad[idx] * w, axis=1)


def istft(X, length):
    w = np.hanning(N_FFT)
    frames = np.fft.irfft(X, N_FFT, axis=1) * w
    out = np.zeros(HOP * (len(X) - 1) + N_FFT); norm = np.zeros_like(out)
    for i, f in enumerate(frames):
        out[i * HOP:i * HOP + N_FFT] += f; norm[i * HOP:i * HOP + N_FFT] += w * w
    out = out / np.maximum(norm, 1e-6)
    return out[N_FFT // 2:N_FFT // 2 + length]


def envelope(mag, order=40):
    """Обвідна спектра кепстральним згладжуванням (на кадр)."""
    c = np.fft.irfft(np.log(mag + 1e-9), axis=1)
    c[:, order:-order] = 0
    return np.exp(np.fft.rfft(c, axis=1).real)


def warp(env, ratio):
    """Обвідна, зсунута по частоті в ratio разів (ratio<1 - довший тракт, нижче)."""
    k = np.arange(env.shape[1])
    src = k / ratio
    return np.stack([np.interp(src, k, e, right=e[-1]) for e in env])


def voicing(x, sr):
    """Частка голосу й гучність по кадрах HOP (простий автокорелятор)."""
    n = 1 + len(x) // HOP
    rms = np.zeros(n); vo = np.zeros(n); f0 = np.zeros(n)
    win = int(0.04 * sr)
    for i in range(n):
        seg = x[i * HOP:i * HOP + win]
        if len(seg) < win // 2:
            continue
        seg = seg - seg.mean(); rms[i] = np.sqrt(np.mean(seg ** 2))
        ac = np.correlate(seg, seg, 'full')[len(seg) - 1:]
        lo, hi = int(sr / 400), min(int(sr / 60), len(ac) - 1)
        if ac[0] <= 0 or hi <= lo:
            continue
        j = lo + int(np.argmax(ac[lo:hi])); r = ac[j] / ac[0]
        vo[i] = r; f0[i] = sr / j if r > 0.45 else 0
    loud = rms > rms.max() * 0.05
    return rms, (vo > 0.45) & loud, f0


def frames_to_samples(v, length):
    t = np.arange(length) / HOP
    return np.interp(t, np.arange(len(v)), v.astype(float))


# ---------- шари ----------

def formant_shift(x, ratio):
    if abs(ratio - 1) < 1e-3:
        return x
    X = stft(x); mag = np.abs(X)
    env = envelope(mag)
    Y = X / env * warp(env, ratio)
    return istft(Y, len(x))


def time_stretch(x, rate):
    """Фазовий вокодер: rate<1 - довше, висота та сама."""
    X = stft(x)
    steps = np.arange(0, len(X) - 1, rate)
    omega = 2 * np.pi * HOP * np.arange(X.shape[1]) / N_FFT
    phase = np.angle(X[0]); out = np.empty((len(steps), X.shape[1]), complex)
    for j, t in enumerate(steps):
        i = int(t); fr = t - i
        mag = (1 - fr) * np.abs(X[i]) + fr * np.abs(X[i + 1])
        out[j] = mag * np.exp(1j * phase)
        d = np.angle(X[i + 1]) - np.angle(X[i]) - omega
        d -= 2 * np.pi * np.round(d / (2 * np.pi))
        phase = phase + omega + d
    return istft(out, int(len(x) / rate))


def resample_shift(x, semis):
    """Висота й форманти разом (як плівка): розтяг фазовим вокодером, тоді зміна швидкості."""
    from fractions import Fraction
    from scipy.signal import resample_poly
    r = 2 ** (semis / 12)
    y = time_stretch(x, 1 / r)                                   # у r разів довше
    fr = Fraction(1 / r).limit_denominator(200)
    y = resample_poly(y, fr.numerator, fr.denominator)          # назад до довжини, висота ×r
    y = y[:len(x)] if len(y) >= len(x) else np.pad(y, (0, len(x) - len(y)))
    return y, r


def pitch_shift(x, semis, sr=24000):
    """Висота без формант: перекладення періодів (PSOLA у Praat), без фазового
    вокодера, що дає металевий призвук."""
    if abs(semis) < 0.05:
        return x
    import parselmouth
    from parselmouth.praat import call
    snd = parselmouth.Sound(x, sampling_frequency=sr)
    pitch = snd.to_pitch(pitch_floor=50, pitch_ceiling=500).selected_array['frequency']
    med = float(np.median(pitch[pitch > 0])) if (pitch > 0).any() else 120.0
    y = call(snd, 'Change gender', 50, 500, 1.0, med * 2 ** (semis / 12), 1.0, 1.0).values[0]
    return y[:len(x)] if len(y) >= len(x) else np.pad(y, (0, len(x) - len(y)))


THIRD = 100 * 2 ** (np.arange(0, 22) / 3)          # смуги LTAS з growl_anatomy.py


def world(x, sr, semis=0.0, formant=1.0, breath=0.0, jitter=0.0, seed=0,
          f0_range=1.0, ap_low=1.0, env_eq=None, h1=0.0):
    """Перебудова голосу вокодером WORLD: висота, форманти й неперіодичність
    окремо. Великі зсуви висоти звучать природніше, ніж PSOLA; хрип -
    підняття неперіодичності самого голосу (breath 0..1), а не доданий шум;
    jitter - нерівність висоти від періоду до періоду (частка)."""
    import pyworld as pw
    x = np.ascontiguousarray(x, dtype=np.float64)
    f0, t = pw.harvest(x, sr, f0_floor=50, f0_ceil=500, frame_period=5.0)
    sp = pw.cheaptrick(x, f0, t, sr)
    ap = pw.d4c(x, f0, t, sr)
    f = f0 * 2 ** (semis / 12)
    if f0_range != 1.0 and (f > 0).any():             # розмах інтонації навколо медіани
        med = np.median(f[f > 0])
        f = np.where(f > 0, med * (f / med) ** f0_range, 0)
    if jitter:                                   # плавне тремтіння (згладжене), а не дзижчання
        rng = np.random.default_rng(seed + 4)
        j = np.convolve(rng.standard_normal(len(f)), np.hanning(7) / np.hanning(7).sum(), 'same')
        f = np.where(f > 0, f * (1 + jitter * 2.2 * j), 0)
    if abs(formant - 1) > 1e-3:
        k = np.arange(sp.shape[1]); src = k / formant
        sp = np.stack([np.interp(src, k, row, right=row[-1]) for row in sp])
    if breath:
        ap = np.clip(ap + breath * (1 - ap) * 0.6, 0, 0.999)   # ближче до шуму, але голос лишається
    fr = np.fft.rfftfreq((sp.shape[1] - 1) * 2, 1 / sr)
    if ap_low != 1.0:                                 # періодичніший (ap_low<1) чи шумніший низ до 2 кГц
        lo = fr < 2000
        ap[:, lo] = np.clip(ap[:, lo] * ap_low, 0.001, 0.999)
    if env_eq is not None:                            # вирівнювання усередненого спектра: дБ по смугах THIRD
        g = np.interp(np.log(np.maximum(fr, 50)), np.log(THIRD), np.asarray(env_eq, float))
        sp = sp * 10 ** (g / 10)
    if h1:                                            # напружений голос: тихіша перша гармоніка
        for i in range(len(f)):
            if f[i] > 0:
                sp[i] *= 10 ** (-h1 * np.exp(-0.5 * ((fr - f[i]) / (0.35 * f[i])) ** 2) / 10)
    # верх понад 4 кГц не лишаємо строго періодичним: саме він дзижчить у WORLD
    hi = np.fft.rfftfreq((sp.shape[1] - 1) * 2, 1 / sr) > 4000
    ap[:, hi] = np.maximum(ap[:, hi], 0.55)
    y = pw.synthesize(np.ascontiguousarray(f), np.ascontiguousarray(sp), np.ascontiguousarray(ap), sr, frame_period=5.0)
    return y[:len(x)] if len(y) >= len(x) else np.pad(y, (0, len(x) - len(y)))


def sub_layer(x):
    """Октава нижче з тими самими формантами - маса."""
    return pitch_shift(x, -12)


def growl_layer(x, sr, voiced, rms, seed, f0=None, drive=0.0, noise=0.12):
    """Шум з нерівними поштовхами 30-60 Гц крізь обвідну голосу, лише на голосних."""
    rng = np.random.default_rng(seed)
    n = len(x)
    # поштовхи: імпульси з нерівним кроком, розмиті до 2-3 мс
    ff = f0_track(f0, voiced, n) if f0 is not None else np.full(n, 110.0)
    # майже періодичні м'які поштовхи на f0/2 (розкид кроку 4%): рівна пилка
    # звучала електрично, розкид 15% - булькав; шум лише в ритмі поштовхів
    # (як у справжніх складок), а не рівним шипінням - воно хрипіло
    pulses = np.zeros(n); t = 0.0
    while t < n:
        pulses[int(t)] = max(0.0, 1.0 + 0.15 * rng.standard_normal())
        t += sr / (ff[int(t)] / 2) * (1 + 0.04 * rng.standard_normal())
    k = np.hanning(int(0.006 * sr) | 1); pulses = np.convolve(pulses, k / k.max(), 'same')
    pulses /= (pulses.max() + 1e-9)
    exc = rng.standard_normal(n) * (noise + pulses) + 0.5 * pulses
    # крос-синтез: збудження з обвідною голосу
    E = stft(exc); X = stft(x)
    env = envelope(np.abs(X))
    Y = E / (envelope(np.abs(E)) + 1e-9) * env
    y = istft(Y, n)
    y = sosfiltfilt(butter(4, [150, 1800], btype='band', fs=sr, output='sos'), y)   # смуга гарчання, без дзвону згори
    if drive:                                    # тепле перевантаження лише шару гарчання
        pk = np.abs(y).max() + 1e-9
        y = np.tanh((1 + 5 * drive) * y / pk) * pk
    gate = frames_to_samples(voiced.astype(float), n)
    gate = np.convolve(gate, np.hanning(int(0.02 * sr)) / (0.01 * sr), 'same')
    return y * np.clip(gate, 0, 1)


def fry(x, sr, voiced, amount, seed):
    """Рипіння: глибока модуляція імпульсами 40-70 Гц, сильніше в кінцях фраз."""
    if not amount:
        return x
    rng = np.random.default_rng(seed + 1)
    n = len(x)
    v = frames_to_samples(voiced.astype(float), n) > 0.5
    # вага: кінець кожного голосного відрізка (останні 350 мс) - повна, решта - третина
    w = np.full(n, 0.33)
    edges = np.flatnonzero(np.diff(v.astype(int)) == -1)
    for e in edges:
        a = max(0, e - int(0.35 * sr)); w[a:e] = np.linspace(0.33, 1.0, e - a)
    w *= v
    pulses = np.zeros(n); t = 0
    while t < n:
        pulses[int(t)] = 1.0
        t += sr / rng.uniform(40, 70)
    k = np.hanning(int(0.012 * sr) | 1); env = np.convolve(pulses, k / k.max(), 'same')
    mod = 1 - amount * w * (1 - np.clip(env, 0, 1))
    return x * mod


def f0_track(f0, voiced, n):
    """Висота на кожен відлік: голосні - з аналізу, паузи - остання відома."""
    f = f0.astype(float).copy()
    last = float(np.median(f[f > 0])) if (f > 0).any() else 120.0
    for i in range(len(f)):
        if f[i] > 0: last = f[i]
        else: f[i] = last
    return frames_to_samples(f, n)


def subharm(x, sr, voiced, f0, depth, seed, ratio=2):
    """Субгармоніка гарчання: сусідні періоди голосу по черзі гучніші й тихіші
    (коливання на f0/2, як у несправжніх голосових складок). Глибина пливе."""
    if not depth:
        return x
    n = len(x); rng = np.random.default_rng(seed + 3)
    ff = f0_track(f0, voiced, n)
    ph = 2 * np.pi * np.cumsum(ff / ratio) / sr
    slow = sosfiltfilt(butter(2, 2, fs=sr, output='sos'), rng.standard_normal(n))
    slow = 0.85 + 0.15 * slow / (np.abs(slow).max() + 1e-9)     # пливе помірно: сильно - булькає, стала - електрично
    v = np.clip(np.convolve(frames_to_samples(voiced.astype(float), n), np.hanning(int(0.03 * sr)) / (0.015 * sr), 'same'), 0, 1)
    return x * (1 + depth * slow * v * np.cos(ph))


def rough(x, sr, voiced, amount, seed):
    """Шорсткість: випадкова модуляція 50-150 Гц на голосних розмиває гармоніки
    (бокові смуги між ними) - так звучить хрип у спектрі оригіналів."""
    if not amount:
        return x
    rng = np.random.default_rng(seed + 2)
    n = len(x)
    sos = butter(2, [15, 45], btype='band', fs=sr, output='sos')
    m = sosfiltfilt(sos, rng.standard_normal(n)); m /= (np.std(m) + 1e-9)
    v = np.clip(np.convolve(frames_to_samples(voiced.astype(float), n), np.hanning(int(0.02 * sr)) / (0.01 * sr), 'same'), 0, 1)
    return x * (1 + amount * v * np.clip(m, -2.5, 2.5) * 0.5)


def purr(x, sr, voiced, depth):
    if not depth:
        return x
    n = len(x); t = np.arange(n) / sr
    f = 24 + 3 * np.sin(2 * np.pi * 0.7 * t)                      # 21-27 Гц, пливе
    ph = 2 * np.pi * np.cumsum(f) / sr
    v = np.clip(np.convolve(frames_to_samples(voiced.astype(float), n), np.hanning(int(0.03 * sr)) / (0.015 * sr), 'same'), 0, 1)
    return x * (1 - depth * v * 0.5 * (1 - np.cos(ph)))


def hiss(x, sr, voiced, db):
    """Шиплячі: смуга 4-10 кГц на неголосних кадрах із перевагою верху."""
    if not db:
        return x
    sos = butter(4, [4000, min(10000, sr / 2 - 200)], btype='band', fs=sr, output='sos')
    band = sosfiltfilt(sos, x)
    X = stft(x); mag = np.abs(X) ** 2; f = np.fft.rfftfreq(N_FFT, 1 / sr)
    hi = mag[:, f > 4000].sum(1) / (mag.sum(1) + 1e-12)
    sib = (hi > 0.35)
    g = frames_to_samples(sib.astype(float), len(x))
    g = np.convolve(g, np.hanning(int(0.01 * sr)) / (0.005 * sr), 'same')
    return x + (10 ** (db / 20) - 1) * band * np.clip(g, 0, 1)


def low_shelf(x, sr, db, f0=160):
    if not db:
        return x
    A = 10 ** (db / 40); w = 2 * math.pi * f0 / sr; c, s = math.cos(w), math.sin(w)
    al = s / 2 * math.sqrt(2); sA = 2 * math.sqrt(A) * al
    b = [A * ((A + 1) - (A - 1) * c + sA), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - sA)]
    a = [(A + 1) + (A - 1) * c + sA, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - sA]
    return lfilter(np.array(b) / a[0], np.array(a) / a[0], x)


def db(v):
    return 0.0 if v is None else 10 ** (v / 20)


def process(x, sr, p, seed=0):
    """x - float64 моно; p - пресет. Вихід тієї ж гучності (RMS), що й вхід."""
    rms0 = np.sqrt(np.mean(x ** 2)) + 1e-9
    x = x.astype(np.float64)
    if p.get('engine') == 'world' or p.get('world'):
        x = world(x, sr, p.get('pitch', 0.0), p.get('formant', 1.0), p.get('breath', 0.0), p.get('jitter', 0.0), seed,
                  p.get('f0_range', 1.0), p.get('ap_low', 1.0), p.get('env_eq'), p.get('h1', 0.0))
    else:
        if p.get('pitch'):
            x = pitch_shift(x, p['pitch'], sr)
        if p.get('formant', 1.0) != 1.0:
            x = formant_shift(x, p['formant'])
    rms, voiced, f0 = voicing(x, sr)
    y = x.copy()
    if p.get('sub') is not None:
        s = sub_layer(x); y = y + db(p['sub']) * s * (np.sqrt(np.mean(x ** 2)) / (np.sqrt(np.mean(s ** 2)) + 1e-9))
    if p.get('growl') is not None:
        g = growl_layer(x, sr, voiced, rms, seed, f0, p.get('drive', 0.0))
        y = y + db(p['growl']) * g * (np.sqrt(np.mean(x ** 2)) / (np.sqrt(np.mean(g ** 2)) + 1e-9))
    y = subharm(y, sr, voiced, f0, p.get('subharm', 0), seed)
    y = rough(y, sr, voiced, p.get('rough', 0), seed)
    y = fry(y, sr, voiced, p.get('fry', 0), seed)
    y = purr(y, sr, voiced, p.get('purr', 0))
    y = hiss(y, sr, voiced, p.get('hiss', 0))
    y = low_shelf(y, sr, p.get('low', 0))
    y = y * (rms0 / (np.sqrt(np.mean(y ** 2)) + 1e-9))
    peak = np.abs(y).max()
    if peak > 0.98:
        y = y * 0.98 / peak
    return y


def parse_set(items):
    out = {}
    for it in items or []:
        k, v = it.split('=')
        out[k] = None if v.lower() == 'none' else float(v)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inp', nargs='?'); ap.add_argument('out', nargs='?')
    ap.add_argument('--voice', default=''); ap.add_argument('--set', nargs='*')
    ap.add_argument('--batch', nargs=2); ap.add_argument('--table')
    a = ap.parse_args()
    if a.batch:
        src, dst = a.batch
        T = {t['file']: t for t in json.load(open(a.table, encoding='utf-8'))}
        for root, _, files in os.walk(src):
            for fn in files:
                if not fn.lower().endswith(('.wav', '.mp3')):
                    continue
                rel = os.path.relpath(os.path.join(root, fn), src).replace('\\', '/')
                t = T.get(rel.lower()) or {}
                key = '%s|%s' % (t.get('race'), t.get('sex'))
                p = dict(RACE.get(key, {})); p.update(parse_set(a.set))
                x, sr = sf.read(os.path.join(root, fn), dtype='float64', always_2d=True)
                y = process(x.mean(1), sr, p, seed=hash(rel) & 0xffff) if p else x.mean(1)
                out = os.path.join(dst, rel); os.makedirs(os.path.dirname(out), exist_ok=True)
                sf.write(out, y, sr)
        return
    p = dict(RACE.get(a.voice, {})); p.update(parse_set(a.set))
    x, sr = sf.read(a.inp, dtype='float64', always_2d=True)
    sf.write(a.out, process(x.mean(1), sr, p), sr)
    print(a.voice, p)


if __name__ == '__main__':
    main()

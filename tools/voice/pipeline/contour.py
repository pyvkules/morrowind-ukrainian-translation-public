# -*- coding: utf-8 -*-
"""Малюнок інтонації оригіналу на нашому записі.

Актор грає фразу висотою: підйом наприкінці питання, спад утоми, злий
наголос на початку. Голос (тембр) у нас інший, але цей малюнок можна
перенести, не чіпаючи тембру: міняємо лише висоту (PSOLA, Praat), форманти
лишаються дикторові.

Переносимо не все: склади в українській і англійській різні, наголоси
падають в інших місцях. Тож криву висоти кожного запису (півтони відносно
медіани, по відносному часу від першого до останнього озвученого кадру)
розкладаємо на кілька нижніх косинусних складових (K): це плавний малюнок
усієї фрази. Наші вищі складові - акценти наших складів - лишаються, а
нижні замінюємо оригінальними з вагою ALPHA. Медіана висоти лишається
нашою (стать і вік диктора).
"""
import numpy as np

K = 4            # скільки нижніх складових - «малюнок фрази»
ALPHA = 0.7      # частка оригінального малюнку
FS_STEP = 0.01


def _pitch(x, fs, lo, hi):
    import parselmouth
    p = parselmouth.Sound(x, fs).to_pitch(time_step=FS_STEP, pitch_floor=lo, pitch_ceiling=hi)
    f = p.selected_array['frequency']; t = p.xs()
    return t, f


def _shape(t, f):
    """(низькі косинусні коефіцієнти кривої в півтонах, медіана Гц, t0, t1) або None."""
    v = f > 0
    if v.sum() < 8:
        return None
    med = float(np.median(f[v]))
    tv, st = t[v], 12 * np.log2(f[v] / med)
    t0, t1 = tv[0], tv[-1]
    if t1 - t0 < 0.15:
        return None
    u = (tv - t0) / (t1 - t0)
    B = np.cos(np.pi * np.outer(u, np.arange(K)))
    c, *_ = np.linalg.lstsq(B, st, rcond=None)
    return c, med, t0, t1


def transfer(ours, orig, fs, f0_hint, alpha=None):
    """ours, orig - сигнали (orig може бути на іншій частоті, тоді вже переведений
    у fs). Повертає наш сигнал з малюнком оригіналу або None, якщо нема з чого."""
    import parselmouth
    from parselmouth.praat import call
    alpha = ALPHA if alpha is None else alpha
    lo, hi = (60, 300) if f0_hint < 170 else (100, 500)
    to, fo = _pitch(orig, fs, 60, 500)
    so = _shape(to, fo)
    snd = parselmouth.Sound(ours, fs)
    man = call(snd, 'To Manipulation', FS_STEP, lo, hi)
    pt = call(man, 'Extract pitch tier')
    n = int(call(pt, 'Get number of points'))
    if so is None or n < 8:
        return None
    tt = np.array([call(pt, 'Get time from index', i + 1) for i in range(n)])
    ff = np.array([call(pt, 'Get value at index', i + 1) for i in range(n)])
    su = _shape(tt, ff)
    if su is None:
        return None
    cu, med, t0, t1 = su
    co = so[0]
    u = np.clip((tt - t0) / (t1 - t0), 0, 1)
    B = np.cos(np.pi * np.outer(u, np.arange(K)))
    st = 12 * np.log2(ff / med)
    d = B @ (alpha * (co - cu))
    d -= np.median(d)                      # медіана висоти лишається нашою
    new = med * 2 ** ((st + d) / 12)
    call(pt, 'Remove points between', 0, float(snd.xmax))
    for a, b in zip(tt, new):
        call(pt, 'Add point', float(a), float(np.clip(b, lo * 0.8, hi * 1.2)))
    call([pt, man], 'Replace pitch tier')
    y = call(man, 'Get resynthesis (overlap-add)')
    y = np.asarray(y.values[0], dtype=np.float64)
    m = len(ours)
    return y[:m] if len(y) >= m else np.pad(y, (0, m - len(y)))


# --- темп ---------------------------------------------------------------------

TEMPO_TARGET = 0.05      # лог-відношення мовлення до оригіналу, як у дубляжів (медіана)
TEMPO_MIN = 0.85         # не швидше: далі PSOLA чути


def tempo(x, fs, f0_hint, ratio_log):
    """Стиснути мовлення в часі (висота й тембр ті самі)."""
    import parselmouth
    from parselmouth.praat import call
    k = float(np.clip(np.exp(TEMPO_TARGET - ratio_log), TEMPO_MIN, 1.0))
    if k > 0.98:
        return None, 1.0
    lo, hi = (60, 300) if f0_hint < 170 else (100, 500)
    y = call(parselmouth.Sound(x, fs), 'Lengthen (overlap-add)', lo, hi, k)
    return np.asarray(y.values[0], dtype=np.float64), k


# --- малюнок гучності ---------------------------------------------------------

EK, EALPHA, EMAX = 3, 0.6, 6.0     # складових, частка оригіналу, дБ найбільше


def _env(x, fs, hop=0.02):
    n = int(fs * hop); m = len(x) // n
    e = 20 * np.log10(np.sqrt((x[:m * n].reshape(m, n) ** 2).mean(1)) + 1e-9)
    sp = np.where(e > e.max() - 30)[0]
    return e, n, sp


def _eshape(e, sp):
    if len(sp) < 6:
        return None
    a, b = sp[0], sp[-1]
    idx = np.arange(a, b + 1); keep = e[idx] > e.max() - 30
    u = (idx[keep] - a) / max(b - a, 1)
    B = np.cos(np.pi * np.outer(u, np.arange(EK)))
    c, *_ = np.linalg.lstsq(B, e[idx][keep] - np.median(e[idx][keep]), rcond=None)
    return c, a, b


def energy(ours, orig, fs):
    """Підсилення по фразі: де актор голосніше й де стихає, з оригіналу."""
    eu, n, spu = _env(ours, fs); eo, _, spo = _env(orig, fs)
    su, so = _eshape(eu, spu), _eshape(eo, spo)
    if su is None or so is None:
        return None
    cu, a, b = su
    d = EALPHA * (so[0] - cu); d[0] = 0.0
    m = len(ours)
    t = np.arange(m) / float(n)                      # у кадрах
    u = np.clip((t - a) / max(b - a, 1), 0, 1)
    g = np.cos(np.pi * np.outer(u, np.arange(EK))) @ d
    g = np.clip(g - np.median(g), -EMAX, EMAX)
    return ours * 10 ** (g / 20)


# --- луна (реверберація) ---------------------------------------------------------

def decay_rt60(x, fs, hop=0.01):
    """Час згасання після кінців фраз (с, на 60 дБ), медіана; None, якщо нема з чого.

    Беремо кадри, де гучність спадає з рівня мовлення, і нахил спаду в дБ за
    секунду на перших 150-400 мс після нього (до шуму чи нового звуку)."""
    n = int(fs * hop); m = len(x) // n
    if m < 30:
        return None
    e = 20 * np.log10(np.sqrt((x[:m * n].reshape(m, n) ** 2).mean(1)) + 1e-9)
    top = np.percentile(e, 95); floor = max(np.percentile(e, 5), top - 60)
    rts = []
    k = 1
    while k < m - 15:
        if e[k - 1] > top - 15 and e[k] < e[k - 1] - 3:       # спад після звуку
            seg = []
            for j in range(k, min(m, k + 40)):
                if e[j] < floor + 6 or (j > k + 2 and e[j] > e[j - 1] + 3):
                    break
                seg.append(e[j])
            if len(seg) >= 6 and seg[0] - seg[-1] > 10:
                sl = np.polyfit(np.arange(len(seg)) * hop, seg, 1)[0]
                if sl < -20:
                    rts.append(60.0 / -sl)
            k += max(len(seg), 1)
        k += 1
    return float(np.median(rts)) if len(rts) >= 3 else None


def _ir(rt60, fs, seed=3):
    """Штучна кімната: експоненційно згасаючий шум з ранніми відбиттями,
    верхи згасають швидше (одно-полюсний НЧ-фільтр)."""
    n = int(fs * min(max(rt60 * 1.3, 0.1), 2.5))
    rng = np.random.default_rng(seed)
    t = np.arange(n) / fs
    ir = rng.standard_normal(n) * 10 ** (-3 * t / rt60)        # -60 дБ за rt60
    ir[:int(fs * 0.008)] = 0                                    # передзатримка 8 мс
    a = 0.35; y = np.empty_like(ir); acc = 0.0
    for i in range(n):                                          # м'якший верх
        acc = (1 - a) * ir[i] + a * acc; y[i] = acc
    return y / (np.sqrt((y ** 2).sum()) + 1e-12)


def add_room(x, fs, rt60, wet):
    ir = _ir(rt60, fs)
    m = len(x) + len(ir) - 1
    L = 1 << int(np.ceil(np.log2(m)))
    rv = np.fft.irfft(np.fft.rfft(x, L) * np.fft.rfft(ir, L), L)[:len(x) + int(fs * rt60 * 0.5)]
    y = np.concatenate([x, np.zeros(len(rv) - len(x))]) + wet * rv
    r0 = np.sqrt((x ** 2).mean()) + 1e-12; r1 = np.sqrt((y[:len(x)] ** 2).mean()) + 1e-12
    return y * (r0 / r1)


def room(x, fs, target):
    """Луна, з якою згасання запису дорівнює оригінальному (target, с). (y, wet) або (None, 0)."""
    r0 = decay_rt60(x, fs)
    if target is None or r0 is None or target < r0 + 0.06:
        return None, 0.0
    lo, hi, best = 0.02, 0.6, None          # більше 0.6 - тоне в луні навіть за похибки виміру
    for _ in range(7):
        mid = (lo + hi) / 2
        y = add_room(x, fs, target * 1.1, mid); r = decay_rt60(y, fs)
        if r is None:
            hi = mid; continue
        best = (y, mid)
        if r < target:
            lo = mid
        else:
            hi = mid
    return best if best else (None, 0.0)


def stretch_pauses(x, fs, ratio, pauses_fn):
    """Подовжити паузи в ratio разів, заповнюючи їх фоном цього ж запису."""
    out, last = [], 0
    for s, e in pauses_fn(x):
        L = e - s; extra = int(L * (ratio - 1))
        if extra <= 0:
            continue
        mid = x[s + L // 4: e - L // 4]
        if len(mid) < 16:
            continue
        fill = np.tile(mid, extra // len(mid) + 1)[:extra]
        out.append(x[last:s + L // 2]); out.append(fill); last = s + L // 2
    out.append(x[last:])
    return np.concatenate(out)


# --- крик -----------------------------------------------------------------------

SHOUT_DIALS = ('Flee', 'Hit', 'Attack', 'Thief')
SHOUT_MIN, SHOUT_SHARE, SHOUT_MAX = 5.0, 0.7, 8.0   # півтонів: поріг, частка різниці, найбільше


def shout_shift(orig_f0, ours_f0):
    """На скільки півтонів підняти (опустити) голос у крику, або 0."""
    if not orig_f0 or not ours_f0:
        return 0.0
    d = 12 * np.log2(orig_f0 / ours_f0)
    if abs(d) < SHOUT_MIN:
        return 0.0
    return float(np.clip(SHOUT_SHARE * d, -SHOUT_MAX / 2, SHOUT_MAX))


def shift_pitch(x, fs, f0, st):
    """Висота на st півтонів, форманти ті самі (Praat «Change gender»)."""
    import parselmouth
    from parselmouth.praat import call
    lo, hi = (60, 300) if f0 < 170 else (100, 500)
    y = call(parselmouth.Sound(x, fs), 'Change gender', lo, hi * 2, 1.0, float(f0 * 2 ** (st / 12)), 1.0, 1.0)
    y = np.asarray(y.values[0], dtype=np.float64)
    return y[:len(x)] if len(y) >= len(x) else np.pad(y, (0, len(x) - len(y)))


# --- тремтіння голосу ---------------------------------------------------------------

def tremor(x, fs):
    """(висота, гучність): глибина коливань 3-9 Гц - півтони й дБ (СКВ), або None.

    Ниття, плач, старечий голос тремтять; рівний синтез - ні. Криву висоти
    (озвучені відрізки ≥ 0.25 с) і гучності фільтруємо до 3-9 Гц і беремо
    середньоквадратичне."""
    import parselmouth
    p = parselmouth.Sound(x, fs).to_pitch(time_step=0.01, pitch_floor=60, pitch_ceiling=600)
    f = p.selected_array['frequency']
    def band(sig):
        if len(sig) < 25:
            return None
        S = np.fft.rfft(sig - np.mean(sig)); fr = np.fft.rfftfreq(len(sig), 0.01)
        S[(fr < 3) | (fr > 9)] = 0
        return float(np.sqrt(np.mean(np.fft.irfft(S, len(sig)) ** 2)))
    segs, cur = [], []
    for v in f:
        if v > 0:
            cur.append(v)
        else:
            if len(cur) >= 25:
                segs.append(np.array(cur))
            cur = []
    if len(cur) >= 25:
        segs.append(np.array(cur))
    pt = [band(12 * np.log2(s / np.median(s))) for s in segs]
    pt = [v for v in pt if v is not None]
    n = int(fs * 0.01); m = len(x) // n
    e = 20 * np.log10(np.sqrt((x[:m * n].reshape(m, n) ** 2).mean(1)) + 1e-9)
    sp = e > e.max() - 25
    et = band(e[sp]) if sp.sum() >= 25 else None
    return (float(np.median(pt)) if pt else None, et)


TREMOR_MIN, TREMOR_MAX = 0.25, 1.5     # півтонів: поріг різниці й найбільше додане


def add_tremor(x, fs, f0_hint, add_st, seed=5):
    """Додати тремтіння висоти: шум 3.5-7 Гц із СКВ add_st півтонів (PSOLA)."""
    import parselmouth
    from parselmouth.praat import call
    lo, hi = (60, 300) if f0_hint < 170 else (100, 500)
    snd = parselmouth.Sound(x, fs)
    man = call(snd, 'To Manipulation', FS_STEP, lo, hi)
    pt = call(man, 'Extract pitch tier')
    n = int(call(pt, 'Get number of points'))
    if n < 8:
        return None
    tt = np.array([call(pt, 'Get time from index', i + 1) for i in range(n)])
    ff = np.array([call(pt, 'Get value at index', i + 1) for i in range(n)])
    grid = np.arange(0, float(snd.xmax) + 0.01, 0.01)
    rng = np.random.default_rng(seed)
    S = np.fft.rfft(rng.standard_normal(len(grid))); fr = np.fft.rfftfreq(len(grid), 0.01)
    S[(fr < 3.5) | (fr > 7)] = 0
    w = np.fft.irfft(S, len(grid)); w *= add_st / (np.sqrt(np.mean(w ** 2)) + 1e-12)
    d = np.interp(tt, grid, w)
    call(pt, 'Remove points between', 0, float(snd.xmax))
    for a, b in zip(tt, ff * 2 ** (d / 12)):
        call(pt, 'Add point', float(a), float(np.clip(b, lo * 0.8, hi * 1.2)))
    call([pt, man], 'Replace pitch tier')
    y = np.asarray(call(man, 'Get resynthesis (overlap-add)').values[0], dtype=np.float64)
    return y[:len(x)] if len(y) >= len(x) else np.pad(y, (0, len(x) - len(y)))


# --- гнів -----------------------------------------------------------------------
# Ознаки гніву в голосі (Juslin & Laukka 2003, огляд 104 досліджень): вища й
# рухливіша висота, більша гучність і різкіші атаки, яскравіший спектр
# (більше енергії вгорі), швидший темп. Тембр і голос диктора не чіпаємо.

def anger(x, fs, f0_hint, k):
    """Гнів сили k (0..1): висота +4k пт, темп ×(1-0.08k), яскравість +3k дБ/окт
    від 1 кГц, стискання динаміки й різкіші атаки."""
    import parselmouth
    from parselmouth.praat import call
    lo, hi = (60, 300) if f0_hint < 170 else (100, 500)
    snd = parselmouth.Sound(x, fs)
    y = call(snd, 'Change gender', lo, hi * 2, 1.0, float(f0_hint * 2 ** (4 * k / 12)), 1.0 + 0.4 * k, 1.0 - 0.08 * k)
    y = np.asarray(y.values[0], dtype=np.float64)
    X = np.fft.rfft(y); f = np.fft.rfftfreq(len(y), 1 / fs)
    oc = np.log2(np.clip(f, 1000, 6000) / 1000)
    y = np.fft.irfft(X * 10 ** (3 * k * oc / 20), n=len(y))
    # компресор: обвідна 10 мс, стискаємо гучне до тихого 1:(1+2k), атаки різкіші
    n = int(fs * 0.01); env = np.sqrt(np.convolve(y ** 2, np.ones(n) / n, mode='same')) + 1e-6
    ref = np.percentile(env, 90)
    g = (env / ref) ** (-(1 - 1 / (1 + 2 * k)))
    y = y * np.clip(g, 0.5, 3.0)
    r0 = np.sqrt(np.mean(x ** 2)) + 1e-12; r1 = np.sqrt(np.mean(y ** 2)) + 1e-12
    y = y * (r0 / r1) * 10 ** (2 * k / 20)                   # трохи голосніше за вихідний
    pk = np.max(np.abs(y))
    return y * (0.97 / pk) if pk > 0.97 else y

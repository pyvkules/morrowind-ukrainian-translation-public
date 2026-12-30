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

# -*- coding: utf-8 -*-
"""Перевірки conform_fix.py на синтетичному сигналі, без моделей і аудіо гри.

  * brighten() доводить центроїд до цілі в обидва боки (темніше теж:
    до 31.12.2026 при від'ємній поправці межі пошуку йшли не туди);
  * choose(): якщо жоден рівень драбини не пройшов перевірку чистоти,
    лишається запис без поправок, а не остання невдала спроба.

    python test_conform_fix.py        (потрібні лише numpy; вихід 1 - щось упало)
"""
import math, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv = sys.argv[:1]
import conform_fix as cf

FAIL = []


def check(name, ok, note=''):
    print('%-4s %s%s' % ('ОК' if ok else 'ПАДЕ', name, '' if ok else '  <- ' + note))
    if not ok:
        FAIL.append(name)


def main():
    rng = np.random.default_rng(1)
    fs = cf.FS
    x = rng.standard_normal(fs) * 0.1
    # рожевіший шум: центроїд посередині, є куди йти в обидва боки
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / fs)
    x = np.fft.irfft(X / np.sqrt(np.maximum(f, 50) / 50), n=len(x))
    c0 = cf.centroid(x)
    for r in (0.25, -0.25, 0.1, -0.1):
        want = c0 * math.exp(r)
        y, db = cf.brighten(x, r)
        c = cf.centroid(y)
        reach = min(abs(want - c0), abs(c - c0)) / abs(want - c0)
        ok = (c - c0) * r > 0 and (abs(c - want) / want < 0.03 or db in (cf.TILT_MAX, -cf.TILT_MAX))
        check('brighten r=%+.2f: ціль %.0f Гц, вийшло %.0f (нахил %+.2f)' % (r, want, c, db), ok,
              'не туди' if (c - c0) * r <= 0 else 'далеко від цілі')

    base = np.zeros(100)
    ladder = (('bright',), ('pause',))
    calls = []
    orig_correct = cf.correct

    def fake_correct(b, fx, ours, orig=None):
        calls.append(tuple(sorted(fx)))
        return b + 1.0, {'tried': tuple(sorted(fx))}
    cf.correct = fake_correct
    try:
        y, done, m1 = cf.choose(base, {'bright': 0.1, 'pause': 0.5}, {}, None, ladder, 4.0, lambda s: 1.0)
        check('усі рівні гірші - лишається запис без поправок', np.all(y == base) and done.get('kept') == 'base', str(done))
        check('усі рівні спробувано', len(calls) == 2, str(calls))
        y, done, m1 = cf.choose(base, {'bright': 0.1, 'pause': 0.5}, {}, None, ladder, 4.0, lambda s: 3.95)
        check('перший прийнятний рівень береться', np.all(y == base + 1) and done.get('step') == 0, str(done))
    finally:
        cf.correct = orig_correct
    print()
    print('перевірок упало: %d' % len(FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())

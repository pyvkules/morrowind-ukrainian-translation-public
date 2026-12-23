# -*- coding: utf-8 -*-
"""Перевірка наголосів і пауз за внутрішніми кривими HolosTTS.

Для кожного токена фонем модель передбачає тривалість; кадри дають висоту й
енергію. Для кожного слова: чи наголошена голосна найвиразніша серед голосних
слова (тривалість + висота + енергія, у z-оцінках). Для пробілів і розділових
знаків - тривалість паузи.
"""
import json, os, sys, warnings
warnings.filterwarnings('ignore')
import numpy as np, torch
sys.path.insert(0, sys.argv[1]); S = sys.argv[1]
from voicegen2 import Gen2
from ipa_uk import ipa

VOW = set('aeiouɐɛɔɪʊæɑ')


def analyse(g, ph, vec, speed, f0_fn=None):
    tokens, v, lens = g.m._prepare_inputs(ph, vec)
    aln, f0, en, vac, wl, dur = g.m._encode(tokens, v, lens, speed)
    if f0_fn: f0 = f0_fn(f0)
    d = dur.detach().cpu().numpy(); f = f0.detach().squeeze().cpu().numpy(); e = en.detach().squeeze().cpu().numpy()
    chars = [None] + list(ph) + [None]                      # токени: 0 + символи + 0
    # кадри f0/енергії вдвічі частіші за кадри вирівнювання
    starts = np.concatenate([[0], np.cumsum(d)[:-1]]) * 2
    tok = []
    for i, c in enumerate(chars):
        a, b = int(starts[i]), int(starts[i] + d[i] * 2)
        seg_f = f[a:b]; seg_f = seg_f[seg_f > 1]
        tok.append(dict(c=c, dur=float(d[i]), f0=float(np.log(np.median(seg_f))) if len(seg_f) else np.nan,
                        en=float(np.mean(e[a:b])) if b > a else np.nan))
    return tok


def words(tok):
    """Розбиває токени на слова; для кожного - голосні з позначкою наголосу."""
    out, cur, stressed_next = [], [], False
    for t in tok[1:-1]:
        c = t['c']
        if c in ' ,.!?—-:;':
            if cur: out.append(cur); cur = []
            continue
        if c == 'ˈ':
            stressed_next = True; continue
        if c in VOW:
            t = dict(t); t['st'] = stressed_next; stressed_next = False; cur.append(t)
    if cur: out.append(cur)
    return out


def stress_ok(tok):
    ws = [w for w in words(tok) if len(w) > 1 and any(v['st'] for v in w)]
    allv = [v for w in ws for v in w]
    if not allv: return 1.0, 0
    def z(k):
        x = np.array([v[k] for v in allv], dtype=float); m, s = np.nanmean(x), np.nanstd(x) + 1e-6
        return {id(v): (v[k] - m) / s for v in allv}
    zd, zf, ze = z('dur'), z('f0'), z('en')
    good = 0
    for w in ws:
        sc = [np.nansum([zd[id(v)], zf[id(v)], ze[id(v)]]) for v in w]
        good += w[int(np.argmax(sc))]['st']
    return good / len(ws), len(ws)


def pauses(tok):
    """Паузи (кадри вирівнювання, 1 кадр = 25 мс) на пробілах і розділових знаках."""
    sp, pu = [], []
    for t in tok[1:-1]:
        if t['c'] == ' ': sp.append(t['dur'])
        elif t['c'] in ',.!?—:;': pu.append(t['dur'])
    return sp, pu


if __name__ == "__main__":
    torch.set_grad_enabled(False)
    g = Gen2(S)
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    by = {t['uk']: t for t in T}
    lines = [l.split(' | ', 2)[2] for l in open(os.path.join(S, 'pilot5', 'тексти.txt'), encoding='utf-8').read().split('\n')]
    rows = {k: [] for k in ('сирий', 'темп 1.25', 'висота+діапазон', 'усе разом')}
    for uk in lines:
        t = by[uk]; vec, p = g.voice(t['race'], t['sex'] if t['sex'] in (0, 1) else 0)
        ph = ipa(t['spoken'])
        def wide(f0, k=1.6):
            f = f0.clone(); vm = f > 1
            if vm.sum() > 5:
                lf = torch.log(f[vm]); med = torch.median(lf); f[vm] = torch.exp(med + k * (lf - med))
            return f
        for name, speed, fn in (('сирий', 1.0, None), ('темп 1.25', 1.25, None), ('висота+діапазон', 1.0, wide), ('усе разом', 1.25, wide)):
            tok = analyse(g, ph, vec, speed, fn)
            ok, n = stress_ok(tok); sp, pu = pauses(tok)
            rows[name].append((ok, n, sp, pu))
    for name, r in rows.items():
        ok = np.average([x[0] for x in r], weights=[x[1] for x in r])
        sp = np.concatenate([x[2] for x in r]); pu = np.concatenate([x[3] for x in r])
        print('%-16s наголос на місці: %4.0f%%   пробіл: медіана %.1f кадр., >3 кадрів %d%%   розд. знак: медіана %.1f' % (
            name, ok * 100, np.median(sp), 100 * np.mean(sp > 3), np.median(pu)))

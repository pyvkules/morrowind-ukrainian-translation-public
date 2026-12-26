# -*- coding: utf-8 -*-
"""Gen5 із виправленнями вад проби 7b.

Вади й причини:
  * «як ся» проковтнуто, «вгадаю», «безглузде» змазано: пробіл стискався до
    0.3 своєї тривалості, а вся репліка ще й підганялася під довжину
    англійського запису аж до 0.8. Короткі службові слова між пробілами
    зникали. Тепер пробіл 0.5, а стискати репліку можна лише до 0.92.
  * «Варта!» звучить як «Варто!»: остання голосна перед знаком чи кінцем
    фрази коротка й нечітка. У живому мовленні кінець фрази подовжується,
    тож подовжуємо останню голосну фрази.
  * каджит «Здаюся! Залиш мене жити!» з найгіршою чистотою: емоційний зсув
    до +8 півтонів разом із напрямком раси виводить модель за межі, де вона
    звучить чисто. Зсув обмежено +5.
"""
import numpy as np, torch
from voicegen3 import TYPE, clamp, VOW, PUNCT
from voicegen5 import Gen5


class Gen6(Gen5):
    def __init__(self, S, space=0.5, squeeze_min=0.92, final_len=1.35, emo_max=5.0, **kw):
        super().__init__(S, **kw)
        self.space, self.squeeze_min, self.final_len, self.emo_max = space, squeeze_min, final_len, emo_max

    def marks(self, ph):
        kind = super().marks(ph)
        # остання голосна перед розділовим знаком або кінцем фрази
        last = None
        for i, c in enumerate(ph + '.'):
            if c in VOW and i < len(ph):
                last = i
            elif (c in PUNCT or i == len(ph)) and last is not None:
                if kind[last] is None:
                    kind[last] = 'final'
                elif kind[last] == 'stress':
                    kind[last] = 'stress_final'
                last = None
        return kind

    def emotion(self, row, p):
        emo, nl = super().emotion(row, p)
        return min(emo, self.emo_max), nl

    @torch.no_grad()
    def encode(self, ph, vec, target_sec=None, emo=0.0, p=None, ty=None, sex=0):
        m = self.m
        tokens, v, lens = m._prepare_inputs(ph, vec)
        kind = [None] + self.marks(ph) + [None]
        vac, vpr = v[:, :128], v[:, 128:]
        t_en = m.prosodic_text_encoder(tokens, lens); d_en = t_en.transpose(1, 2)
        d = m.duration_predictor(d_en, vpr, lens)
        dur = torch.sigmoid(d).sum(axis=-1)[0].clone()
        for i, k in enumerate(kind):
            if k == 'space': dur[i] = dur[i] * self.space
            elif k == 'stress': dur[i] = dur[i] * self.stress_len
            elif k == 'final': dur[i] = dur[i] * self.final_len
            elif k == 'stress_final': dur[i] = dur[i] * max(self.stress_len, self.final_len)
        if target_sec:
            speech = torch.tensor([k not in ('space', 'punct') for k in kind])
            have = float(dur.sum()) * self.spf / 24000
            f = clamp(target_sec / have, self.squeeze_min, 1.25)
            dur[speech] = dur[speech] * f
        pred = torch.round(dur).long()
        aln_m = m.onnx_alignment(pred, d_en.size(1))
        en_ = d_en.transpose(-1, -2) @ aln_m
        wl = pred.sum(dim=0, keepdim=True) * 2
        f0, energy = m.prosodic_predictor(en_, vpr, wl)
        aln = m.text_encoder(tokens, lens) @ aln_m
        if p is not None:
            f = f0.clone(); vm = f > 1
            if vm.sum() > 5:
                lf = torch.log(f[vm]); med = torch.median(lf)
                k = clamp(ty['rng'] * p['rng'] / max(self.map['m50' if sex == 0 else 'f50']['rng'], 1e-3), 0.8, self.rng_max)
                f[vm] = torch.exp(np.log(p['f0']) + emo * np.log(2) / 12 + k * (lf - med))
            starts = torch.cat([torch.zeros(1, dtype=torch.long), torch.cumsum(pred, 0)[:-1]]) * 2
            bump = 2 ** (self.stress_st / 12)
            for i, kd in enumerate(kind):
                if kd in ('stress', 'stress_final') and pred[i] > 0:
                    a, b = int(starts[i]), int(starts[i] + pred[i] * 2)
                    seg = f[..., a:b]; f[..., a:b] = torch.where(seg > 1, seg * bump, seg)
            f0 = f
        return aln, f0, energy, vac, wl, pred, kind

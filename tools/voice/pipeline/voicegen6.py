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

Відгук користувача на пробу 7c (28.12.2026):
  * у питальному реченні головний наголос має падати на останнє слово, а
    падав десь усередині. Тепер наголошена голосна останнього слова перед
    «?» дістає більший підйом тону, що наростає по голосній, а решта
    наголосів у цьому реченні слабшає;
  * «поді́лися думками» замість «поділи́ся»: словник поправок наголосів
    (tools/voice/stress.json) тепер застосовується й поверх уже
    наголошеного тексту таблиці;
  * норд-жінка й босмерка звучать металево, у каджита трохи дзеленчить:
    для цих голосів слабший напрямок раси (TWEAK);
  * бретонка в оригіналі плавніша, м'якша й вкрадлива: голос трохи нижчий,
    вужчий за висотою, тихіший і повільніший.
"""
import json, os, re
import numpy as np, torch
from voicegen3 import TYPE, clamp, VOW, PUNCT
from voicegen5 import Gen5


# раса|стать -> поправки голосу: alpha/beta (сила напрямку раси), f0 і rng
# (множники висоти й діапазону), loud (дБ), tempo (множник тривалості)
TWEAK = {
    'Nord|1': dict(alpha=1.0, beta=1.0, rng=0.7),   # 28.12: дрижання - діапазон висоти тягнув і тремтіння моделі
    'Wood Elf|1': dict(alpha=1.0, beta=1.0),
    'Khajiit|0': dict(alpha=2.0, beta=1.6),
    'Breton|1': dict(f0=0.95, rng=0.8, loud=-2.0, tempo=1.08),
}
Q_ST, SOFT_ST = 6.0, 1.5          # підйом тону: питальний наголос і решта в питанні
HERE = os.path.dirname(os.path.abspath(__file__))
ACC = '\u0301'


class Gen6(Gen5):
    def __init__(self, S, space=0.5, squeeze_min=0.92, final_len=1.35, emo_max=5.0, **kw):
        super().__init__(S, **kw)
        self.space, self.squeeze_min, self.final_len, self.emo_max = space, squeeze_min, final_len, emo_max
        fix = json.load(open(os.path.join(HERE, '..', 'stress.json'), encoding='utf-8'))
        self.fix_words = fix.get('words', {})
        self.fix_stems = sorted(fix.get('stems', {}).items(), key=lambda kv: -len(kv[0]))
        self._tempo = 1.0

    def fix_spoken(self, spoken):
        """Словник поправок поверх наголосів, уже проставлених у таблиці."""
        def one(m):
            w = m.group(0); bare = w.replace(ACC, '')
            new = self.fix_words.get(bare)
            if new is None:
                for st, acc in self.fix_stems:
                    if bare.startswith(st) and len(bare) > len(st):
                        new = acc + bare[len(st):]
                        break
            return new if new else w
        return re.sub("[а-яіїєґ'’" + ACC + "]+", one, spoken)

    def voice(self, race, sex):
        t = TWEAK.get('%s|%d' % (race, sex), {})
        a, b = self.alpha, self.beta
        self.alpha, self.beta = t.get('alpha', a), t.get('beta', b)
        try:
            v, p = super().voice(race, sex)
        finally:
            self.alpha, self.beta = a, b
        if t:
            p = dict(p)
            p['f0'] = p['f0'] * t.get('f0', 1.0)
            p['rng'] = p['rng'] * t.get('rng', 1.0)
            p['rms'] = p['rms'] + t.get('loud', 0.0)
        self._tempo = t.get('tempo', 1.0)
        return v, p

    def render(self, row):
        return super().render(dict(row, spoken=self.fix_spoken(row['spoken'])))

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
        # питання: головний наголос на останньому слові, решта слабша
        start = 0
        for i, c in enumerate(ph):
            if c in '.!?':
                if c == '?':
                    st = [j for j in range(start, i) if kind[j] in ('stress', 'stress_final')]
                    for j in st[:-1]:
                        kind[j] = 'stress_soft'
                    if st:
                        kind[st[-1]] = 'qstress'
                start = i + 1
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
            elif k == 'qstress': dur[i] = dur[i] * max(self.stress_len, self.final_len) * 1.1
            elif k == 'stress_soft': dur[i] = dur[i] * self.stress_len
        if target_sec:
            target_sec = target_sec * self._tempo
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
                if pred[i] <= 0:
                    continue
                a, b = int(starts[i]), int(starts[i] + pred[i] * 2)
                seg = f[..., a:b]
                if kd in ('stress', 'stress_final'):
                    f[..., a:b] = torch.where(seg > 1, seg * bump, seg)
                elif kd == 'stress_soft':
                    f[..., a:b] = torch.where(seg > 1, seg * 2 ** (SOFT_ST / 12), seg)
                elif kd == 'qstress':
                    # тон наростає по голосній: питальний підйом
                    ramp = torch.linspace(0, Q_ST, max(b - a, 1)) / 12
                    f[..., a:b] = torch.where(seg > 1, seg * torch.pow(2.0, ramp), seg)
            f0 = f
        return aln, f0, energy, vac, wl, pred, kind

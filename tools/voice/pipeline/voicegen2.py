# -*- coding: utf-8 -*-
"""Озвучка на HolosTTS з голосами лише від дикторів зі згодою (opentts-uk, Apache-2.0).

Голос раси - суміш векторів дикторів (тембр і манера окремо); висота, ширина
інтонації й темп - зміною кривих усередині моделі, без постобробки висоти.
Гра кожної репліки - консенсус англійської, німецької й французької версій.
"""
import json, os, warnings
warnings.filterwarnings('ignore')
import numpy as np, torch
from holos.models import HolosTTS
from ipa_uk import ipa

TYPE = {  # закономірності типу репліки, спільні для трьох мов (таблиця vcross)
    'Hit': dict(rng=1.14, loud=2.0), 'Intruder': dict(rng=1.3, loud=1.5), 'Thief': dict(rng=1.1, loud=1.0),
    'Flee': dict(rng=1.0, loud=1.0), 'Attack': dict(rng=1.0, loud=0.5), 'Idle': dict(rng=0.95, loud=-1.0),
}


def clamp(x, a, b):
    return max(a, min(b, x))


class Gen2:
    def __init__(self, S):
        self.m = HolosTTS(device='cpu', voices_path=os.path.join(S, 'opentts', 'no_presets.pt'))
        self.V = torch.load(os.path.join(S, 'opentts', 'voices_consented.pt'))
        self.map = json.load(open(os.path.join(S, 'holos_map', 'map.json')))
        self.stats = json.load(open(os.path.join(S, 'voice_stats.json'), encoding='utf-8'))
        self.lb = json.load(open(os.path.join(S, 'voice_baselines_lang.json'), encoding='utf-8'))
        c = {0: [], 1: []}
        for k, v in self.stats.items():
            r, s = k.rsplit('|', 1); c[int(s)].append(v['cent'])
        self.cent_rng = {s: (np.percentile(x, 10), np.percentile(x, 90)) for s, x in c.items()}

    def voice(self, race, sex):
        p = self.stats.get('%s|%d' % (race, sex)) or self.stats['Imperial|%d' % sex]
        lo, hi = self.cent_rng[sex]
        rel = clamp((p['cent'] - lo) / (hi - lo + 1e-9), 0, 1)          # 0 - глухий, 1 - яскравий
        if sex == 0:
            w = -0.3 + 1.6 * rel                                          # частка Олекси (яскравіший)
            ac = (1 - w) * self.V['mykyta'] + w * self.V['oleksa']
            pr = 0.5 * self.V['mykyta'] + 0.5 * self.V['oleksa']
        else:
            # висоту жінок дає суміш Тетяни (163 Гц) і Лади (281 Гц)
            ft, fl = self.map['tetiana']['f0'], self.map['lada']['f0']
            w = clamp(np.log(p['f0'] / ft) / np.log(fl / ft), -0.3, 1.0)
            ac = (1 - w) * self.V['tetiana'] + w * self.V['lada']
            pr = ac
        v = torch.cat([ac[:128], pr[128:]])
        return v, p

    def emotion(self, row, p):
        """Емоційний зсув репліки в півтонах: середнє трьох мов відносно норми голосу."""
        vals = []
        key = '%s|%s' % (row.get('race'), row.get('sex'))
        for lang, mk in (('en', 'm'), ('de', 'm_de'), ('fr', 'm_fr')):
            m = row.get(mk) or {}
            b = self.lb.get(lang, {}).get(key)
            if m.get('f0') and b and b.get('f0'):
                vals.append(12 * np.log2(m['f0'] / b['f0']))
        if not vals:
            return 0.0, 0
        return clamp(float(np.mean(vals)), -5, 8), len(vals)

    @torch.no_grad()
    def render(self, row):
        race, sex = row['race'], row['sex'] if row['sex'] in (0, 1) else 0
        vec, p = self.voice(race, sex)
        emo, nl = self.emotion(row, p)
        ty = TYPE.get(row.get('dial'), dict(rng=1.0, loud=0.0))
        ph = ipa(row['spoken'])
        tokens, v, lens = self.m._prepare_inputs(ph, vec)
        # темп: під тривалість оригіналу з поправкою на довжину тексту
        speed = 1.0
        aln, f0, en, vac, wl, dur = self.m._encode(tokens, v, lens, speed)
        spf = 2 * int(self.m.decoder.generator.total_upsample)          # відліків на кадр вирівнювання
        have = float(dur.sum()) * spf / 24000
        dur_orig = (row.get('m') or {}).get('dur')
        if dur_orig and dur_orig > 0.5:
            want = dur_orig * clamp((row.get('uk_letters') or 1) / max(row.get('en_letters') or 1, 1), 0.85, 1.25)
            speed = clamp(have / want, 0.8, 1.25)
            if abs(speed - 1) > 0.05:
                aln, f0, en, vac, wl, dur = self.m._encode(tokens, v, lens, speed)
        # висота: медіана -> ціль раси з емоцією, ширина інтонації за типом репліки
        f = f0.clone(); vm = f > 1
        if vm.sum() > 5:
            lf = torch.log(f[vm]); med = torch.median(lf)
            target = np.log(p['f0']) + emo * np.log(2) / 12
            k = clamp(ty['rng'] * p['rng'] / max(self.map['m50' if sex == 0 else 'f50']['rng'], 1e-3), 0.6, 1.8)
            f[vm] = torch.exp(target + k * (lf - med))
        wave = self.m.decoder(aln, f, en, vac, wl).squeeze().cpu().numpy().astype(np.float64)
        # гучність: рівень раси + тип репліки
        rms = np.sqrt(np.mean(wave ** 2)) + 1e-9
        level = 10 ** ((p['rms'] + ty['loud'] + 2) / 20)
        wave = wave * level / rms
        pk = np.max(np.abs(wave))
        if pk > 0.97:
            wave *= 0.97 / pk
        return (wave * 32767).astype(np.int16), 24000, dict(emo=round(emo, 2), langs=nl, speed=round(speed, 3))

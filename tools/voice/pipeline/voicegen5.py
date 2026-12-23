# -*- coding: utf-8 -*-
"""Голос = дозволені диктори + напрямок раси, спільний для трьох мов. Без накладених ефектів."""
import json, os, numpy as np, torch
from voicegen3 import Gen3, TYPE, clamp


class Gen5(Gen3):
    def __init__(self, S, alpha=1.0, beta=1.0, **kw):
        super().__init__(S, **kw)
        self.alpha, self.beta = alpha, beta
        self.dirs = {k: {p: torch.tensor(v) for p, v in d.items()} for k, d in json.load(open(os.path.join(S, 'race_dirs.json'))).items()}
        self.agree = json.load(open(os.path.join(S, 'race_agree.json'))) if os.path.isfile(os.path.join(S, 'race_agree.json')) else {}

    def voice(self, race, sex):
        v, p = super().voice(race, sex)
        d = self.dirs.get('%s|%d' % (race, sex))
        if d:
            w = self.agree.get('%s|%d' % (race, sex), {'тембр': 1.0, 'манера': 1.0})
            v = v.clone()
            v[:128] = v[:128] + self.alpha * w['тембр'] * d['тембр']
            v[128:] = v[128:] + self.beta * w['манера'] * d['манера']
        return v, p

    @torch.no_grad()
    def render(self, row):
        sex = row['sex'] if row['sex'] in (0, 1) else 0
        vec, p = self.voice(row['race'], sex)
        emo, nl = self.emotion(row, p)
        ty = TYPE.get(row.get('dial'), dict(rng=1.0, loud=0.0))
        ph = self.phon(row['spoken'])
        dur_orig = (row.get('m') or {}).get('dur'); target = None
        if dur_orig and dur_orig > 0.5:
            target = dur_orig * clamp((row.get('uk_letters') or 1) / max(row.get('en_letters') or 1, 1), 0.85, 1.25)
        aln, f0, en, vac, wl, pred, kind = self.encode(ph, vec, target, emo, p, ty, sex)
        wave = self.m.decoder(aln, f0, en, vac, wl).squeeze().cpu().numpy().astype(np.float64)
        rms = np.sqrt(np.mean(wave ** 2)) + 1e-9
        wave = wave * (10 ** ((p['rms'] + ty['loud'] + 2) / 20)) / rms
        pk = np.max(np.abs(wave))
        if pk > 0.97: wave *= 0.97 / pk
        return (wave * 32767).astype(np.int16), 24000, dict(emo=round(emo, 2), langs=nl)

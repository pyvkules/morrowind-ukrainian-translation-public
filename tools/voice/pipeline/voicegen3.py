# -*- coding: utf-8 -*-
"""HolosTTS з керованою просодією: паузи лише на розділових знаках, наголос
TinyAccentor підкріплено тривалістю й висотою, темп без рівномірного стискання."""
import numpy as np, torch
from voicegen2 import Gen2, TYPE, clamp
from ipa_uk import ipa

VOW = set('aeiouɐɛɔɪʊæɑ')
PUNCT = set(',.!?—:;…')


class Gen3(Gen2):
    def __init__(self, S, stress_len=1.3, stress_st=3.0, space=0.3, rng_max=1.3):
        super().__init__(S)
        self.stress_len, self.stress_st, self.space, self.rng_max = stress_len, stress_st, space, rng_max
        self.spf = 2 * int(self.m.decoder.generator.total_upsample)

    def phon(self, spoken):
        ph = ipa(spoken)
        ph = ''.join(c for c in ph if c in self.m.tokenizer.dict)      # як і токенізатор
        ph = ph.replace('—', ',')
        return ph

    def marks(self, ph):
        """Для кожного символу: 'space' (пробіл усередині фрази), 'punct', 'stress' (наголошена голосна)."""
        kind = [None] * len(ph); pend = False
        for i, c in enumerate(ph):
            if c == 'ˈ':
                pend = True
            elif c in VOW and pend:
                kind[i] = 'stress'; pend = False
            elif c in PUNCT:
                kind[i] = 'punct'
            elif c == ' ':
                nb = (ph[i - 1] if i else '') + (ph[i + 1] if i + 1 < len(ph) else '')
                kind[i] = 'punct' if any(x in PUNCT for x in nb) else 'space'
        return kind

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
        if target_sec:
            speech = torch.tensor([k not in ('space', 'punct') for k in kind])
            have = float(dur.sum()) * self.spf / 24000
            f = clamp(target_sec / have, 0.8, 1.25)
            dur[speech] = dur[speech] * f
        pred = torch.round(dur).long()
        aln_m = m.onnx_alignment(pred, d_en.size(1))
        en_ = d_en.transpose(-1, -2) @ aln_m
        wl = pred.sum(dim=0, keepdim=True) * 2
        f0, energy = m.prosodic_predictor(en_, vpr, wl)
        aln = m.text_encoder(tokens, lens) @ aln_m
        # висота: ціль раси + емоція, помірна ширина, тоді підйом на наголошених голосних
        if p is not None:
            f = f0.clone(); vm = f > 1
            if vm.sum() > 5:
                lf = torch.log(f[vm]); med = torch.median(lf)
                k = clamp(ty['rng'] * p['rng'] / max(self.map['m50' if sex == 0 else 'f50']['rng'], 1e-3), 0.8, self.rng_max)
                f[vm] = torch.exp(np.log(p['f0']) + emo * np.log(2) / 12 + k * (lf - med))
            starts = torch.cat([torch.zeros(1, dtype=torch.long), torch.cumsum(pred, 0)[:-1]]) * 2
            bump = 2 ** (self.stress_st / 12)
            for i, kd in enumerate(kind):
                if kd == 'stress' and pred[i] > 0:
                    a, b = int(starts[i]), int(starts[i] + pred[i] * 2)
                    seg = f[..., a:b]; f[..., a:b] = torch.where(seg > 1, seg * bump, seg)
            f0 = f
        return aln, f0, energy, vac, wl, pred, kind

    @torch.no_grad()
    def render(self, row):
        sex = row['sex'] if row['sex'] in (0, 1) else 0
        vec, p = self.voice(row['race'], sex)
        emo, nl = self.emotion(row, p)
        ty = TYPE.get(row.get('dial'), dict(rng=1.0, loud=0.0))
        ph = self.phon(row['spoken'])
        dur_orig = (row.get('m') or {}).get('dur')
        target = None
        if dur_orig and dur_orig > 0.5:
            target = dur_orig * clamp((row.get('uk_letters') or 1) / max(row.get('en_letters') or 1, 1), 0.85, 1.25)
        aln, f0, en, vac, wl, pred, kind = self.encode(ph, vec, target, emo, p, ty, sex)
        wave = self.m.decoder(aln, f0, en, vac, wl).squeeze().cpu().numpy().astype(np.float64)
        rms = np.sqrt(np.mean(wave ** 2)) + 1e-9
        wave = wave * (10 ** ((p['rms'] + ty['loud'] + 2) / 20)) / rms
        pk = np.max(np.abs(wave))
        if pk > 0.97: wave *= 0.97 / pk
        return (wave * 32767).astype(np.int16), 24000, dict(emo=round(emo, 2), langs=nl)


# ---------------------------------------------------------------- характер раси
SIB = set('szʃʒ')
import json as _json, os as _os


def race_z(S):
    """z-оцінки ознак раси, усереднені по мовах; лише де згодні >= 2 мови."""
    tr = _json.load(open(_os.path.join(S, 'race_traits.json'), encoding='utf-8'))
    out = {}
    keys = ['sib_ratio', 'am_20_40', 'jitter', 'shimmer', 'hnr', 'F1', 'F2', 'F3']
    races = {k.rsplit('|', 1)[0] for k in tr}
    for r in races:
        sex = r.rsplit('|', 1)[1]; z = {}
        for k in keys:
            zs = []
            for lang in ('en', 'de', 'fr'):
                pool = [v[k] for kk, v in tr.items() if kk.endswith('|%s|%s' % (sex, lang)) and k in v]
                me = tr.get('%s|%s' % (r, lang))
                if me and k in me and len(pool) > 3: zs.append((me[k] - np.mean(pool)) / (np.std(pool) + 1e-9))
            if zs:
                m = float(np.mean(zs)); agree = sum(1 for x in zs if np.sign(x) == np.sign(m) and abs(x) > 0.5)
                z[k] = m if agree >= 2 else 0.0
        out[r] = z
    return out


class Gen4(Gen3):
    def __init__(self, S, **kw):
        super().__init__(S, **kw)
        self.rz = race_z(S)
        self.rng_ = np.random.default_rng(0)

    def char(self, race, sex):
        z = self.rz.get('%s|%d' % (race, sex), {})
        rough = max(0.0, (z.get('jitter', 0) + z.get('shimmer', 0) - z.get('hnr', 0)) / 3)
        return dict(sib=max(0.0, z.get('sib_ratio', 0)), am=max(0.0, z.get('am_20_40', 0)), rough=rough,
                    formant=float(np.clip(0.025 * np.mean([z.get('F1', 0), z.get('F2', 0), z.get('F3', 0)]), -0.05, 0.05)))

    @torch.no_grad()
    def render(self, row):
        from pedalboard import Pedalboard, HighShelfFilter
        sex = row['sex'] if row['sex'] in (0, 1) else 0
        vec, p = self.voice(row['race'], sex)
        ch = self.char(row['race'], sex)
        emo, nl = self.emotion(row, p)
        ty = TYPE.get(row.get('dial'), dict(rng=1.0, loud=0.0))
        ph = self.phon(row['spoken'])
        dur_orig = (row.get('m') or {}).get('dur'); target = None
        if dur_orig and dur_orig > 0.5:
            target = dur_orig * clamp((row.get('uk_letters') or 1) / max(row.get('en_letters') or 1, 1), 0.85, 1.25)
        # шипіння: довші свистячі й шиплячі
        old = self.marks
        def marks(ph_):
            k = old(ph_)
            return ['sib' if (c in SIB and kk is None) else kk for c, kk in zip(ph_, k)]
        self.marks = marks
        try:
            aln, f0, en, vac, wl, pred, kind = self._encode_sib(ph, vec, target, emo, p, ty, sex, 1 + 0.3 * ch['sib'])
        finally:
            self.marks = old
        # хрипкість: дрібне тремтіння висоти й енергії, модель промальовує його сама
        if ch['rough'] > 0:
            n = f0.shape[-1]
            jit = torch.from_numpy(self.rng_.normal(0, 0.012 * ch['rough'], n)).float()
            f0 = torch.where(f0 > 1, f0 * torch.exp(jit), f0)
            en = en + torch.from_numpy(self.rng_.normal(0, 0.08 * ch['rough'], en.shape[-1])).float()
        wave = self.m.decoder(aln, f0, en, vac, wl).squeeze().cpu().numpy().astype(np.float32)
        fs = 24000
        # шипіння: підсилення високих частот лише на свистячих і шиплячих
        if ch['sib'] > 0:
            hs = Pedalboard([HighShelfFilter(cutoff_frequency_hz=4000, gain_db=3.0 * ch['sib'])])(wave, fs)
            mask = np.zeros(len(wave), dtype=np.float32)
            st = np.concatenate([[0], np.cumsum(pred.numpy())[:-1]]) * self.spf
            for i, k in enumerate(kind):
                if k == 'sib':
                    a, b = int(st[i]), int(st[i] + pred[i] * self.spf); mask[a:b] = 1
            mask = np.convolve(mask, np.hanning(241) / np.hanning(241).sum(), mode='same')
            wave = wave * (1 - mask) + hs * mask
        # муркотіння: модуляція гучності 25 Гц
        if ch['am'] > 0:
            t = np.arange(len(wave)) / fs
            wave = wave * (1 + 0.07 * ch['am'] * np.sin(2 * np.pi * 25 * t)).astype(np.float32)
        # форманти: невеликий зсув без зміни висоти
        if abs(ch['formant']) > 0.008:
            import parselmouth
            from parselmouth.praat import call
            snd = parselmouth.Sound(wave.astype(np.float64), sampling_frequency=fs)
            wave = call(snd, 'Change gender', 75 if sex == 0 else 100, 300 if sex == 0 else 500, 1 + ch['formant'], 0, 1, 1).values[0].astype(np.float32)
        w = wave.astype(np.float64)
        rms = np.sqrt(np.mean(w ** 2)) + 1e-9
        w = w * (10 ** ((p['rms'] + ty['loud'] + 2) / 20)) / rms
        pk = np.max(np.abs(w))
        if pk > 0.97: w *= 0.97 / pk
        return (w * 32767).astype(np.int16), fs, dict(emo=round(emo, 2), langs=nl, **{k: round(v, 2) for k, v in ch.items()})

    def _encode_sib(self, ph, vec, target, emo, p, ty, sex, sib_len):
        orig_len = self.stress_len
        # подовження свистячих робимо тим самим механізмом, що й наголошених голосних
        m = self.m
        tokens, v, lens = m._prepare_inputs(ph, vec)
        kind = [None] + self.marks(ph) + [None]
        vac, vpr = v[:, :128], v[:, 128:]
        t_en = m.prosodic_text_encoder(tokens, lens); d_en = t_en.transpose(1, 2)
        d = m.duration_predictor(d_en, vpr, lens)
        dur = torch.sigmoid(d).sum(axis=-1)[0].clone()
        for i, k in enumerate(kind):
            if k == 'space': dur[i] *= self.space
            elif k == 'stress': dur[i] *= self.stress_len
            elif k == 'sib': dur[i] *= sib_len
        if target:
            speech = torch.tensor([k not in ('space', 'punct') for k in kind])
            have = float(dur.sum()) * self.spf / 24000
            dur[speech] = dur[speech] * clamp(target / have, 0.8, 1.25)
        pred = torch.round(dur).long()
        aln_m = m.onnx_alignment(pred, d_en.size(1))
        en_ = d_en.transpose(-1, -2) @ aln_m
        wl = pred.sum(dim=0, keepdim=True) * 2
        f0, energy = m.prosodic_predictor(en_, vpr, wl)
        aln = m.text_encoder(tokens, lens) @ aln_m
        f = f0.clone(); vm = f > 1
        if vm.sum() > 5:
            lf = torch.log(f[vm]); med = torch.median(lf)
            k = clamp(ty['rng'] * p['rng'] / max(self.map['m50' if sex == 0 else 'f50']['rng'], 1e-3), 0.8, self.rng_max)
            f[vm] = torch.exp(np.log(p['f0']) + emo * np.log(2) / 12 + k * (lf - med))
        starts = torch.cat([torch.zeros(1, dtype=torch.long), torch.cumsum(pred, 0)[:-1]]) * 2
        bump = 2 ** (self.stress_st / 12)
        for i, kd in enumerate(kind):
            if kd == 'stress' and pred[i] > 0:
                a, b = int(starts[i]), int(starts[i] + pred[i] * 2)
                seg = f[..., a:b]; f[..., a:b] = torch.where(seg > 1, seg * bump, seg)
        return aln, f, energy, vac, wl, pred, kind


def race_vtl(S):
    """Зсув формант із довжини мовного тракту (Fn = (2n-1)c/4L), середнє трьох мов."""
    tr = _json.load(open(_os.path.join(S, 'race_traits.json'), encoding='utf-8'))
    c = 35000.0; L = {}
    for k, v in tr.items():
        if all(x in v for x in ('F1', 'F2', 'F3')):
            F = [v['F1'], v['F2'], v['F3']]
            L[k] = c * sum((2 * n - 1) * F[n - 1] for n in (1, 2, 3)) / (4 * sum(f * f for f in F))
    out = {}
    for k in L:
        r, s, l = k.rsplit('|', 2)
        key = '%s|%s' % (r, s)
        if key in out: continue
        rel = []
        for lang in ('en', 'de', 'fr'):
            pool = [x for kk, x in L.items() if kk.endswith('|%s|%s' % (s, lang))]
            if '%s|%s' % (key, lang) in L and pool: rel.append(np.mean(pool) / L['%s|%s' % (key, lang)] - 1)
        if not rel: continue
        m = float(np.mean(rel))
        if not all(np.sign(x) == np.sign(m) for x in rel): m *= 0.5          # мови не згодні - половина
        out[key] = float(np.clip(m, -0.07, 0.07))
    return out


_old_init = Gen4.__init__
def _init(self, S, **kw):
    _old_init(self, S, **kw); self.vtl = race_vtl(S)
_old_char = Gen4.char
def _char(self, race, sex):
    ch = _old_char(self, race, sex)
    if hasattr(self, 'vtl'): ch['formant'] = self.vtl.get('%s|%d' % (race, sex), 0.0)
    return ch
Gen4.__init__ = _init; Gen4.char = _char

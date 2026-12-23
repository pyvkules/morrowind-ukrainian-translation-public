# -*- coding: utf-8 -*-
"""Схожість згенерованої репліки з оригіналом: гра й характер раси, не голос актора.

Кожну ознаку беремо відносно норми свого голосу (оригінал - відносно голосу
актора, наша репліка - відносно нашого голосу цієї раси) і ділимо різницю на
розкид ознаки серед реплік цього голосу. Вихід: відстань у стандартних
відхиленнях по кожній ознаці і загальна оцінка схожості 0..100.
"""
import json, os, sys, collections, warnings
warnings.filterwarnings('ignore')
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtable_build import measure
from race_traits import traits

ACT = ['emo', 'rngf', 'end_slope', 'loud', 'durr']      # гра
TRAIT = ['sib_ratio', 'am_20_40', 'jitter', 'shimmer', 'hnr']  # характер раси


def act_feats(m, base):
    o = {}
    if m.get('f0') and base.get('f0'): o['emo'] = 12 * np.log2(m['f0'] / base['f0'])
    if m.get('rng') and base.get('rng'): o['rngf'] = m['rng'] / base['rng']
    if m.get('end_slope') is not None: o['end_slope'] = m['end_slope']
    if m.get('rms') is not None and base.get('rms') is not None: o['loud'] = m['rms'] - base['rms']
    return o


class Sim:
    def __init__(self, S):
        T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
        self.base = json.load(open(os.path.join(S, 'voice_baselines.json'), encoding='utf-8'))
        rt = os.path.join(S, 'race_traits.json')
        self.traits = json.load(open(rt, encoding='utf-8')) if os.path.isfile(rt) else {}
        # розкид кожної ознаки гри всередині голосу (англ. оригінали)
        spread = collections.defaultdict(list)
        for t in T:
            b = self.base.get(t.get('voice', ''))
            if not b: continue
            for k, v in act_feats(t['m'], b).items(): spread[k].append(v)
        self.sd = {k: float(np.std(v)) for k, v in spread.items()}
        self.sd['durr'] = 0.15
        self.ours = {}      # норма нашого голосу раси, набирається з уже згенерованих

    def compare(self, row, gen_path, our_base):
        mo, mg = row['m'], measure(gen_path)
        bo = self.base.get(row.get('voice', '')) or {}
        fo, fg = act_feats(mo, bo), act_feats(mg, our_base)
        if mo.get('dur') and mg.get('dur'):
            fo['durr'] = 0.0; fg['durr'] = np.log(mg['dur'] / (mo['dur'] * max(row['uk_letters'], 1) / max(row['en_letters'], 1)))
        d = {k: abs(fg[k] - fo[k]) / max(self.sd.get(k, 1), 1e-6) for k in ACT if k in fo and k in fg}
        # характер раси: наша репліка проти норми раси в оригіналах (z за розкидом рас)
        tr = traits(gen_path) or {}
        key = '%s|%d|en' % (row['race'], row['sex']) if row.get('race') else None
        if key and key in self.traits:
            ref = self.traits[key]
            pool = {k: [v[k] for kk, v in self.traits.items() if kk.endswith('|%d|en' % row['sex']) and k in v] for k in TRAIT}
            for k in TRAIT:
                if k in tr and k in ref and len(pool[k]) > 3:
                    d['т:' + k] = abs(tr[k] - ref[k]) / (np.std(pool[k]) + 1e-9)
        score = float(100 * np.exp(-np.mean(list(d.values())) / 2)) if d else None
        return dict(score=round(score, 1) if score is not None else None, **{k: round(v, 2) for k, v in d.items()})

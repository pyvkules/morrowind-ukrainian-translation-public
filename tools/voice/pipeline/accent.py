# -*- coding: utf-8 -*-
"""Наголоси для озвучки: словник поправок, тоді TinyAccentor (наявні наголоси він не чіпає)."""
import json, re, sys
from tinyaccent import Accentuator
acc = Accentuator(sys.argv[3])
fix = json.load(open(sys.argv[4], encoding='utf-8'))
STEMS = sorted(fix['stems'].items(), key=lambda kv: -len(kv[0])); WORDS = fix['words']
L = "а-яіїєґ'’"
def apply_fix(t):
    def one(m):
        w = m.group(0); lw = w.lower()
        if '\u0301' in w: return w
        new = WORDS.get(lw)
        if new is None:
            for s, st in STEMS:
                if lw.startswith(s): new = st + lw[len(s):]; break
        if new is None: return w
        return new[0].upper() + new[1:] if w[0].isupper() else new
    return re.sub(r"[%s\u0301]+" % (L + L.upper().replace("'", '').replace('’', '')), one, t, flags=re.I)
def clean(t):
    t = re.sub(r'[@#]', '', t); t = re.sub(r'%\w+', '', t)
    t = t.replace('“', '"').replace('”', '"').replace('…', '...')
    t = re.sub(r'\b([А-ЯІЇЄҐ]{2,}[А-ЯІЇЄҐ\'’]*)\b', lambda m: m.group(1).lower(), t)   # слова великими літерами збивають модель
    return re.sub(r'\s+', ' ', t).strip()
def stress(text):
    c = apply_fix(clean(text))
    parts = re.split(r'(?<=[.!?])\s+', c)
    return ' '.join(acc.accentuate(p) for p in parts).lower()
if __name__ == '__main__':
    items = json.load(open(sys.argv[1], encoding='utf-8'))
    for o in items:
        o['spoken'] = stress(o['uk'] if 'uk' in o else o['text'])
    json.dump(items, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print(len(items))

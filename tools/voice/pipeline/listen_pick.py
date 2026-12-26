# -*- coding: utf-8 -*-
"""Добірка з пакета для прослуховування: кожна раса й стать, кожен тип
реплік, Quest Voice Greetings і рядки `Say`, плюс найгірші за перевіркою.

Копіює файли в <dest> під іменами `NN_раса_стать_тип.mp3` і пише поруч
`тексти.txt`: що мало прозвучати й чим озвучено.

    python listen_pick.py <out> <dest>
"""
import collections, glob, json, os, random, shutil, sys

out, dest = sys.argv[1], sys.argv[2]
os.makedirs(dest, exist_ok=True)
rows = {}
for p in glob.glob(os.path.join(out, 'log.*.jsonl')):
    for l in open(p, encoding='utf-8'):
        r = json.loads(l); rows[r['file']] = r
qc = {}
qp = os.path.join(out, 'qc.jsonl')
if os.path.exists(qp):
    for l in open(qp, encoding='utf-8'):
        r = json.loads(l); qc[r['file']] = r
random.seed(7)
pick, seen = [], set()


def add(r, why):
    if r['file'] not in seen:
        seen.add(r['file']); pick.append((r, why))


by = collections.defaultdict(list)
for r in rows.values():
    by[(r['race'], r['sex'])].append(r)
for k in sorted(by):
    ok = [r for r in by[k] if r['dial'] == 'Hello' and 25 < len(r['uk']) < 110]
    if ok: add(random.choice(ok), 'раса')
for d in ('Attack', 'Hit', 'Flee', 'Thief', 'Intruder', 'Idle'):
    c = [r for r in rows.values() if r['dial'] == d]
    for r in random.sample(c, min(2, len(c))): add(r, 'тип')
for key, why in (('vdquest', 'QVG'), ('/misc/', 'Say')):
    c = [r for r in rows.values() if key in r['file']]
    for r in random.sample(c, min(3, len(c))): add(r, why)
worst = sorted((q for q in qc.values() if q['file'] in rows), key=lambda q: q['mos'] - 5 * q['cer'])[:5]
for q in worst:
    add(rows[q['file']], 'найгірший mos %.2f cer %.2f' % (q['mos'], q['cer']))
lines = []
for i, (r, why) in enumerate(pick):
    name = '%02d_%s_%s_%s.mp3' % (i, r['race'].replace(' ', ''), 'ч' if r['sex'] == 0 else 'ж', r['dial'])
    shutil.copy(os.path.join(out, r['file']), os.path.join(dest, name))
    lines.append('%s | %s | %s' % (name, why, r['uk']))
open(os.path.join(dest, 'тексти.txt'), 'w', encoding='utf-8').write('\n'.join(lines))
print(len(pick), 'файлів у', dest)

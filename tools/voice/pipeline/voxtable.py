# -*- coding: utf-8 -*-
"""Озвучені репліки: оригінал + переклад, ключ - (плагін, INAM)."""
import struct, sys, json, os, collections
sys.path.insert(0, r'E:\Morrowind\OpenMW\mods\morrowind-ukrainian-translation\tools')
import paths
def recs(data):
    pos = 0
    while pos + 16 <= len(data):
        rt = data[pos:pos+4]; size = struct.unpack('<I', data[pos+4:pos+8])[0]
        yield rt, data[pos+16:pos+16+size]; pos += 16 + size
def subs(body):
    sp = 0
    while sp + 8 <= len(body):
        st = body[sp:sp+4]; ss = struct.unpack('<I', body[sp+4:sp+8])[0]
        yield st, body[sp+8:sp+8+ss]; sp += 8 + ss
def z(b): return b.rstrip(b'\0').decode('cp1251', 'replace')
def read(path):
    out = {}; data = open(path, 'rb').read(); dial = None
    for rt, b in recs(data):
        if rt == b'DIAL':
            d = dict(subs(b)); dial = z(d.get(b'NAME', b''))
        elif rt == b'INFO':
            d = dict(subs(b))
            if not d.get(b'SNAM'): continue
            dd = d.get(b'DATA', b'\0' * 12)
            out[z(d[b'INAM'])] = dict(dial=dial, snd=z(d[b'SNAM']), text=d.get(b'NAME', b'').decode('cp1251', 'replace'),
                                     race=z(d.get(b'RNAM', b'')), sex=dd[9] if len(dd) > 9 else 255,
                                     npc=z(d.get(b'ONAM', b'')), cls=z(d.get(b'CNAM', b'')), fac=z(d.get(b'FNAM', b'')))
    return out
dirs, contents = paths.read_modlist(); res = paths.resolve_plugins(dirs)
REPO = paths.MOD_ROOT
rows = []
for c in contents:
    orig = res.get(c.lower()); mine = os.path.join(REPO, c)
    if not orig or not os.path.isfile(orig) or not os.path.isfile(mine): continue
    try:
        a = read(orig)
    except Exception:
        continue
    if not a: continue
    b = read(mine)
    for k, o in a.items():
        u = b.get(k)
        rows.append(dict(plugin=c, inam=k, dial=o['dial'], snd=o['snd'], race=o['race'], sex=o['sex'], npc=o['npc'],
                         cls=o['cls'], fac=o['fac'], en=o['text'], uk=u['text'] if u else None))
# остання версія запису виграє (пізніший плагін перекриває INFO з тим самим INAM)
last = collections.OrderedDict()
for r in rows: last[r['inam']] = r
rows = list(last.values())
json.dump(rows, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print(len(rows), collections.Counter(r['plugin'] for r in rows).most_common(12))
print('без перекладу:', sum(1 for r in rows if not r['uk'] or r['uk'] == r['en']))

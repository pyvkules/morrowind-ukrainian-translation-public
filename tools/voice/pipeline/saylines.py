# -*- coding: utf-8 -*-
import struct, sys, json, os, re, collections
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
SAY = re.compile(r'(?:([\w"\' ]+?)\s*->\s*)?\bSay\s*,?\s*"([^"]+\.(?:mp3|wav))"\s*,?\s*"([^"]*)"', re.I)
st = json.load(open(r'E:\Morrowind\OpenMW\mods\morrowind-ukrainian-translation\tools\script_text.json', encoding='utf-8'))
dirs, contents = paths.read_modlist(); res = paths.resolve_plugins(dirs)
out = collections.OrderedDict()
for c in contents:
    p = res.get(c.lower())
    if not p or not os.path.isfile(p): continue
    try: data = open(p, 'rb').read()
    except Exception: continue
    for rt, b in recs(data):
        if rt not in (b'SCPT', b'INFO'): continue
        for sb, sd in subs(b):
            if sb not in (b'SCTX', b'BNAM'): continue
            txt = sd.decode('cp1251', 'replace')
            for m in SAY.finditer(txt):
                f = 'sound/' + m.group(2).replace('\\', '/').lower()
                en = m.group(3)
                if f not in out:
                    out[f] = dict(file=f, plugin=c, actor=(m.group(1) or '').strip(' "\''), en=en, uk=st.get(en))
rows = list(out.values())
print(len(rows), 'з перекладом', sum(1 for r in rows if r['uk']))
print(collections.Counter('/'.join(r['file'].split('/')[2:4]) for r in rows).most_common(15))
json.dump(rows, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False, indent=0)

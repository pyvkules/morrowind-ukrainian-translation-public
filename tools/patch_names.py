# -*- coding: utf-8 -*-
"""Перекласти показувані назви записів у всіх плагінах.

Назви предметів, істот, персонажів, чарів і комірок лежать у підзаписі FNAM (а в
комірок - у NAME). Як і з GMST, будь-який пізніший плагін може перевизначити той
самий предмет і повернути англійську, тому заміна йде по всьому модлисту, а не
лише в Morrowind.esm.

Джерела перекладу, у порядку пріоритету:
    tools/items/uk_*.json    наш переклад     {англійська назва: українська}
    tools/legacy/name.json   давній переклад  (186 назв із base.esm)
    tools/legacy/cell.json   давній переклад  (5 комірок)

Комірки чіпаємо обережно: NAME у CELL - це водночас ідентифікатор, на який
посилаються скрипти й двері. Тому за замовчуванням комірки НЕ перейменовуються;
щоб увімкнути, потрібен явний --cells.

    py patch_names.py [--apply] [--cells]
"""
import glob
import io
import json
import os
import struct
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import paths

MODROOT = paths.MOD_ROOT
APPLY = '--apply' in sys.argv
CELLS = '--cells' in sys.argv

FNAM_TYPES = {b'ARMO', b'WEAP', b'CLOT', b'MISC', b'INGR', b'ALCH', b'NPC_',
              b'CREA', b'SPEL', b'CONT', b'DOOR', b'ACTI', b'LIGH', b'APPA',
              b'LOCK', b'PROB', b'REPA', b'CLAS', b'FACT', b'RACE', b'BSGN',
              b'REGN', b'BOOK'}

def titled(s):
    """Назва предмета починається з великої літери.

    Композитори складають назву з малої ('адамантієві звірині чоботи'), бо
    прикметник беруть із лексикону, а ручні переклади пишуться з великої. У грі
    це один список, тож половина рядків виглядала б набагато нижчою за іншу.
    Чіпаємо тільки перший символ: усе решта - навмисне (родові назви, RETEX-мітки).
    """
    return s[:1].upper() + s[1:] if s else s


names = {}
for p in sorted(glob.glob(os.path.join(TOOLS, 'items', 'uk_*.json'))):
    for k, v in json.load(open(p, encoding='utf-8')).items():
        if k != '_comment':
            names[k] = titled(v)
ours = len(names)
legacy = os.path.join(TOOLS, 'legacy', 'name.json')
if os.path.isfile(legacy):
    for k, v in json.load(open(legacy, encoding='utf-8')).items():
        names.setdefault(k, v)

# Виправлення вже-українських назв. Звичайний шлях (англійський ключ -> наша
# назва) до них не дістається: у base.esm вони давно кирилицею, і зачепитися
# нема за що. Тут ключ - поточне написання, а щоб «Молаг Мар» як край не
# потягнув за собою однойменного міста, мапа ще й розділена за типом запису.
fixups = {}
fixp = os.path.join(TOOLS, 'legacy', 'name_fix.json')
if os.path.isfile(fixp):
    for rt, pairs in json.load(open(fixp, encoding='utf-8')).items():
        if rt != '_comment':
            fixups[rt.encode('ascii')] = pairs

# Описи навичок, магічних ефектів, класів, рас і знаків народження (DESC).
# Окремо від назв, бо ключ тут - цілий абзац. Без цього описи лишалися
# англійськими двічі: у гравця, бо старий переклад жив лише в tools/base.esm,
# якого нема в репозиторії, і в будь-кого з модом, що перевизначає ці записи
# (Natural Character Growth переписує всі 27 навичок, Patch for Purists -
# десяток ефектів, раси й класи).
DESC_TYPES = {b'SKIL', b'MGEF', b'CLAS', b'RACE', b'BSGN'}
descs, desc_legacy = {}, {}
descp = os.path.join(TOOLS, 'desc', 'uk_desc.json')
if os.path.isfile(descp):
    for k, v in json.load(open(descp, encoding='utf-8')).items():
        if k == '_legacy':
            desc_legacy = v
        elif not k.startswith('_'):
            descs[k] = v

# Звання фракцій: підзаписи RNAM у FACT. Без цього аркуш персонажа й
# %PCRank у репліках лишалися англійськими (Tamriel_Data перевизначає й
# ванільні фракції, тож міняємо в кожному плагіні, як і назви).
ranks, ranks_by_faction = {}, {}
rankp = os.path.join(TOOLS, 'ranks.json')
if os.path.isfile(rankp):
    _r = json.load(open(rankp, encoding='utf-8'))
    ranks = _r.get('ranks', {})
    ranks_by_faction = _r.get('by_faction', {})

cells = {}
legacy_cell = os.path.join(TOOLS, 'legacy', 'cell.json')
if CELLS and os.path.isfile(legacy_cell):
    cells = json.load(open(legacy_cell, encoding='utf-8'))

print('назв: %d (%d наших + %d давніх), комірок: %d'
      % (len(names), ours, len(names) - ours, len(cells)))

dirs, contents = paths.read_modlist()
resolved = paths.resolve_plugins(dirs)


def subrecords(body):
    sp = 0
    while sp + 8 <= len(body):
        st = body[sp:sp + 4]
        ssize = struct.unpack('<I', body[sp + 4:sp + 8])[0]
        yield st, body[sp + 8:sp + 8 + ssize]
        sp += 8 + ssize


def encode(text, stats):
    try:
        return text.encode('cp1251')
    except UnicodeEncodeError as e:
        stats['warn'] += 1
        print('  WARN cp1251:', repr(text[:50]), e)
        return text.encode('cp1251', 'replace')


def desc_uk(cur):
    """Наш опис для поточного DESC або None.

    Ключ - англійський текст без \\r і крайових пробілів: моди переносять ті
    самі описи то з \\r\\n, то з \\n, то з хвостовим переносом. Хвіст і стиль
    переносів лишаємо як в оригіналі, міняємо тільки сам текст.
    """
    plain = cur.replace('\r', '')
    key = plain.strip()
    key = desc_legacy.get(key, key)
    new = descs.get(key)
    if not new or new == key:
        return None
    tail = plain[len(plain.rstrip()):]
    new = new + tail
    if '\r\n' in cur:
        new = new.replace('\n', '\r\n')
    return new if new != cur else None


def process(data, stats):
    out = bytearray()
    pos, n = 0, len(data)
    while pos + 16 <= n:
        rtype = data[pos:pos + 4]
        size = struct.unpack('<I', data[pos + 4:pos + 8])[0]
        header_rest = data[pos + 8:pos + 16]
        body = data[pos + 16:pos + 16 + size]

        table, tag = (None, None)
        if rtype in FNAM_TYPES:
            table, tag = names, b'FNAM'
        elif rtype == b'CELL' and cells:
            table, tag = cells, b'NAME'

        if table or rtype in DESC_TYPES:
            subs = list(subrecords(body))
            dirty = False
            if rtype in DESC_TYPES:
                for i, (st, sd) in enumerate(subs):
                    if st != b'DESC':
                        continue
                    z = sd.endswith(b'\0')
                    new = desc_uk((sd[:-1] if z else sd).decode('cp1251', 'replace'))
                    if new:
                        subs[i] = (st, encode(new, stats) + (b'\0' if z else b''))
                        dirty = True
                        stats['written'] += 1
                        stats['desc'] += 1
            if rtype == b'FACT' and ranks:
                fid = next((sd.rstrip(b'\0').decode('cp1251', 'replace')
                            for st, sd in subs if st == b'NAME'), '')
                local = ranks_by_faction.get(fid, {})
                for i, (st, sd) in enumerate(subs):
                    if st != b'RNAM':
                        continue
                    cur = sd.split(b'\0')[0].decode('cp1251', 'replace')
                    new = local.get(cur) or ranks.get(cur)
                    if not new:
                        continue
                    b = encode(new, stats)
                    if len(sd) == 32:          # класичний запис: рівно 32 байти
                        if len(b) > 31:
                            stats['warn'] += 1
                            print('  WARN RNAM задовге:', new)
                            continue
                        b = b + b'\0' * (32 - len(b))
                    else:                      # delta-merged: рядок змінної довжини
                        b = b + b'\0'
                    subs[i] = (st, b)
                    dirty = True
                    stats['written'] += 1
                    stats['rank'] += 1
            for i, (st, sd) in enumerate(subs):
                if not table:
                    break
                if st != tag:
                    continue
                z = sd.endswith(b'\0')
                cur = (sd[:-1] if z else sd).decode('cp1251', 'replace')
                new = fixups.get(rtype, {}).get(cur) or table.get(cur)
                if new:
                    b = encode(new, stats)
                    subs[i] = (st, b + b'\0' if z else b)
                    dirty = True
                    stats['written'] += 1
                break                      # лише перший FNAM/NAME запису
            if dirty:
                body = b''.join(s + struct.pack('<I', len(d)) + d for s, d in subs)
                size = len(body)

        out += rtype + struct.pack('<I', size) + header_rest + body
        pos += 16 + struct.unpack('<I', data[pos + 4:pos + 8])[0]
    return bytes(out)


total = {'written': 0, 'warn': 0, 'desc': 0, 'rank': 0}
touched = []
for c in contents:
    local = os.path.join(MODROOT, c)
    path = local if os.path.isfile(local) else resolved.get(c.lower())
    if not path or not os.path.isfile(path):
        continue
    raw = open(path, 'rb').read()
    before = total['written']
    new = process(raw, total)
    if total['written'] > before:
        touched.append((total['written'] - before, c))
        if APPLY:
            with open(os.path.join(MODROOT, os.path.basename(path)), 'wb') as f:
                f.write(new)

touched.sort(reverse=True)
for cnt, c in touched[:15]:
    print('%-52s %5d' % (c[:52], cnt))
if len(touched) > 15:
    print('... ще %d плагінів' % (len(touched) - 15))
print()
print('плагінів змінено : %d' % len(touched))
print('назв переписано  : %d' % (total['written'] - total['desc'] - total['rank']))
print('звань переписано : %d' % total['rank'])
print('описів переписано: %d' % total['desc'])
print('помилок кодування: %d' % total['warn'])
print('режим            : %s' % ('APPLIED' if APPLY else 'DRY RUN (--apply)'))

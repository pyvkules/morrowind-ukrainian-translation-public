# -*- coding: utf-8 -*-
"""Жіночі варіанти реплік, звернутих до героя в чоловічому роді.

Навіщо
------
Українська розрізняє «ти зробив» і «ти зробила», англійська - ні, тож
переклад скрізь звертався до героя в чоловічому роді. Гравчиня чула про
себе «ти готовий», «ти знайшов» у понад трьох тисячах реплік.

Як
---
Рушій уміє ставити умову на стать героя: функція «PC Sex» (у записі
SCVR "<n>1380", значення INTV 1 - жінка; так у 77 ванільних репліках) і
бере першу репліку теми, чиї умови збіглися. Тому перед кожною придатною
реплікою кладемо її копію з жіночим текстом (tools/dialogue/feminine.py)
і з додатковою умовою «PC Sex = 1». Гравець-чоловік до копії не
доходить і бачить оригінал, як досі.

  * копія: INAM = INAM оригіналу + "F", PNAM = PNAM оригіналу; оригінал
    тепер стоїть після копії (PNAM = INAM копії). Рушій упорядковує
    репліки саме за PNAM;
  * журнал (тема типу 4) пише сам герой, а умов у записів журналу нема,
    тому його перекладено без роду героя (CONVENTIONS, «Рід героя»), і цей
    крок його не чіпає;
  * репліку, яку промовляє лише жінка (умова статі мовця в DATA або
    жінка-NPC в ONAM), переписуємо на місці: її «я» в жіночому роді
    (feminine(текст, 'я')). Переклад іде за англійським текстом, тож без
    цього «I'm busy» жінки звучало «я зайнятий»;
  * якщо стоїть наша озвучка й у ній є жіночий варіант звертання
    (`…_f.mp3`: «бретонко» замість «бретонцю»), жіноча копія грає його;
    без озвучки - оригінальний звук. Тому після зміни озвучки встановлювач
    запускає цей крок знову;
  * у репліці вже шість умов - місця для сьомої нема, лишаємо як є;
  * повторний запуск не дублює: якщо копія з цим INAM уже є, пропускаємо.

Крок іде після rename_topics (теми вже українські) і перед mark_topics
(щоб у копіях теж з'явилися посилання на теми).

    py tools/patch_gender.py [--apply]
"""
import io
import os
import struct
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace', write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'dialogue'))
import paths  # noqa: E402
from feminine import feminine, feminine_line  # noqa: E402

MODROOT = paths.MOD_ROOT
APPLY = '--apply' in sys.argv
SUFFIX = 'F'


def subrecords(body):
    sp = 0
    while sp + 8 <= len(body):
        size = struct.unpack('<I', body[sp + 4:sp + 8])[0]
        yield body[sp:sp + 4], body[sp + 8:sp + 8 + size]
        sp += 8 + size


def rebuild(subs):
    return b''.join(st + struct.pack('<I', len(sd)) + sd for st, sd in subs)


def zs(sd):
    return sd[:-1] if sd.endswith(b'\0') else sd


def female_copy(subs, new_id, fem_text, next_id):
    """Копія репліки: новий INAM, жіночий текст, ще одна умова PC Sex = 1."""
    used = {sd[0:1] for st, sd in subs if st == b'SCVR'}
    free = next((c for c in b'012345' if bytes([c]) not in used), None)
    if free is None:
        return None
    out = []
    cond_done = False
    last_cond = max((i for i, (st, _) in enumerate(subs) if st in (b'SCVR', b'INTV', b'FLTV')), default=None)
    name_at = next(i for i, (st, _) in enumerate(subs) if st == b'NAME')
    for i, (st, sd) in enumerate(subs):
        if st == b'INAM':
            sd = new_id + b'\0'
        elif st == b'NNAM':
            sd = next_id + b'\0'                         # рушій читає INAM, PNAM, NNAM, DATA саме в цьому порядку
        elif st == b'NAME':
            sd = fem_text + (b'\0' if subs[i][1].endswith(b'\0') else b'')
        elif st == b'SNAM':
            alt = female_sound(zs(sd))                   # героїні - голос, звернений до неї
            if alt:
                sd = alt + (b'\0' if sd.endswith(b'\0') else b'')
        out.append((st, sd))
        if not cond_done and i == (last_cond if last_cond is not None else name_at):
            out.append((b'SCVR', bytes([free]) + b'1380'))
            out.append((b'INTV', struct.pack('<i', 1)))
            cond_done = True
    return out


FEMALE_NPC = set()      # id NPC_ (нижній регістр), у яких FLAG & 1 - жінка


def female_npcs(paths_):
    """Жінки серед NPC усіх плагінів (пізніший запис перекриває)."""
    sex = {}
    for path in paths_:
        data = open(path, 'rb').read(); pos = 0
        while pos + 16 <= len(data):
            rt = data[pos:pos + 4]; size = struct.unpack('<I', data[pos + 4:pos + 8])[0]
            if rt == b'NPC_':
                f = dict(subrecords(data[pos + 16:pos + 16 + size]))
                nid = zs(f.get(b'NAME', b'')).lower()
                fl = f.get(b'FLAG')
                if nid and fl and len(fl) >= 4:
                    sex[nid] = bool(struct.unpack('<I', fl[:4])[0] & 1)
            pos += 16 + size
    return {k for k, v in sex.items() if v}


VOICE_F = None         # шляхи 'vo/a/m/atk_am008_f.mp3' жіночих варіантів у встановленій озвучці
F_SUFFIX = '_f'


def voice_female_files():
    """Жіночі варіанти звертань у пакеті озвучки, якщо він стоїть (дубляж чи закадровий).

    Без пакета жіноча копія лишається з оригінальним звуком актора, інакше
    героїня чула б тишу там, де герой чує голос."""
    global VOICE_F
    if VOICE_F is not None:
        return VOICE_F
    VOICE_F = set()
    try:
        import json
        cfg = json.load(open(os.path.join(MODROOT, 'config.json'), encoding='utf-8')).get('openmw_cfg')
        vdir = os.path.join(os.path.dirname(cfg), 'mods', 'morrowind-ukrainian-voice')
        state = json.loads(open(os.path.join(vdir, '.ukrainian-voice'), encoding='utf-8').read() or '{}')
    except (OSError, ValueError, TypeError, AttributeError):
        return VOICE_F
    if state.get('mode') not in ('dub', 'voiceover'):
        return VOICE_F
    root = os.path.join(vdir, 'sound')
    for r, _, fs in os.walk(root):
        for fn in fs:
            if fn.lower().endswith(F_SUFFIX + '.mp3'):
                VOICE_F.add(os.path.relpath(os.path.join(r, fn), root).replace('\\', '/').lower())
    return VOICE_F


def female_sound(snam):
    """SNAM жіночої копії: варіант «_f», якщо він є в озвучці, інакше той самий."""
    rel = snam.decode('cp1251', 'replace').replace('\\', '/').lower()
    if not rel.endswith('.mp3'):
        return None
    alt = rel[:-4] + F_SUFFIX + '.mp3'
    if alt not in voice_female_files():
        return None
    raw = snam.decode('cp1251', 'replace')
    return (raw[:-4] + F_SUFFIX + raw[-4:]).encode('cp1251')


def speaker_female(f):
    """Репліка лише для мовця-жінки: умова статі в DATA чи жінка-NPC в ONAM."""
    d = f.get(b'DATA', b'')
    if len(d) >= 10 and d[9] == 1:
        return True
    actor = zs(f.get(b'ONAM', b'')).lower()
    return bool(actor) and actor in FEMALE_NPC


def process(data, stats):
    out = bytearray()
    pos, n, dtype = 0, len(data), None
    ids = set()
    # Копії з минулого запуску прибираємо й робимо заново: так крок
    # повторюваний, і зміна правил feminine.py доходить до гри.
    # old_prev: INAM копії -> її PNAM (його повертаємо оригіналу)
    old_prev = {}
    p = 0
    while p + 16 <= n:
        size = struct.unpack('<I', data[p + 4:p + 8])[0]
        if data[p:p + 4] == b'INFO':
            f = dict(subrecords(data[p + 16:p + 16 + size]))
            i_ = zs(f.get(b'INAM', b''))
            ids.add(i_)
            if i_.endswith(SUFFIX.encode()):
                old_prev[i_] = zs(f.get(b'PNAM', b''))
        p += 16 + size
    old_prev = {k: v for k, v in old_prev.items() if k[:-1] in ids}
    ids -= set(old_prev)
    added = 0
    while pos + 16 <= n:
        rtype = data[pos:pos + 4]
        size = struct.unpack('<I', data[pos + 4:pos + 8])[0]
        hdr = data[pos + 8:pos + 16]
        body = data[pos + 16:pos + 16 + size]
        if rtype == b'DIAL':
            dtype = next((sd[0] for st, sd in subrecords(body) if st == b'DATA' and sd), None)
        if rtype == b'INFO':
            subs = list(subrecords(body))
            f = dict(subs)
            inam = zs(f.get(b'INAM', b''))
            if inam in old_prev:                          # стара копія: викинути
                pos += 16 + size; stats['removed'] += 1
                continue
            pn = zs(f.get(b'PNAM', b''))
            if pn in old_prev:                            # оригінал стояв за копією
                subs = [(st, old_prev[pn] + b'\0') if st == b'PNAM' else (st, sd) for st, sd in subs]
                body = rebuild(subs); size = len(body); f = dict(subs)
        if rtype == b'INFO' and dtype != 4:
            subs = list(subrecords(body))
            f = dict(subs)
            inam = zs(f.get(b'INAM', b''))
            text = zs(f.get(b'NAME', b'')).decode('cp1251', 'replace')
            # Мовець - жінка: переклад іде за англійським текстом, тож «I'm
            # busy» чоловіка й жінки мав одне «я зайнятий». Ставимо її «я» в
            # жіночий рід (пряму мову в лапках feminine не чіпає).
            if text and speaker_female(f):
                t2 = text
                for _ in range(3):                        # друге «я» в репліці ловиться з другого проходу
                    nx = feminine(t2, 'я')
                    if not nx or nx == t2:
                        break
                    t2 = nx
                if t2 and t2 != text:
                    try:
                        nb = t2.encode('cp1251')
                        nm = next(sd for st, sd in subs if st == b'NAME')
                        subs = [(st, nb + (b'\0' if nm.endswith(b'\0') else b'')) if st == b'NAME' else (st, sd)
                                for st, sd in subs]
                        body = rebuild(subs); size = len(body); f = dict(subs); text = t2
                        stats['speaker'] = stats.get('speaker', 0) + 1
                    except UnicodeEncodeError:
                        stats['enc'] += 1
            if inam and not inam.endswith(SUFFIX.encode()) and text:
                fem = feminine_line(text)
                new_id = inam + SUFFIX.encode()
                if fem and new_id not in ids:
                    try:
                        fem_b = fem.encode('cp1251')
                    except UnicodeEncodeError:
                        fem_b = None
                        stats['enc'] += 1
                    copy = female_copy(subs, new_id, fem_b, inam) if fem_b else None
                    if copy is None:
                        stats['full'] += fem_b is not None
                    else:
                        cbody = rebuild(copy)
                        out += b'INFO' + struct.pack('<I', len(cbody)) + hdr + cbody
                        subs = [(st, new_id + b'\0') if st == b'PNAM' else (st, sd) for st, sd in subs]
                        if not any(st == b'PNAM' for st, _ in subs):
                            subs.insert(1, (b'PNAM', new_id + b'\0'))
                        body = rebuild(subs); size = len(body)
                        ids.add(new_id); added += 1
        out += rtype + struct.pack('<I', size) + hdr + body
        pos += 16 + struct.unpack('<I', data[pos + 4:pos + 8])[0]
    delta = added - len(old_prev)
    if delta and out[:4] == b'TES3':
        # кількість записів у HEDR: версія 4 + прапорці 4 + автор 32 + опис 256
        tsize = struct.unpack('<I', out[4:8])[0]
        tb = out[16:16 + tsize]; sp = 0
        while sp + 8 <= len(tb):
            st = tb[sp:sp + 4]; ss = struct.unpack('<I', tb[sp + 4:sp + 8])[0]
            if st == b'HEDR' and ss >= 300:
                at = 16 + sp + 8 + 296
                cnt = struct.unpack('<I', out[at:at + 4])[0]
                out[at:at + 4] = struct.pack('<I', max(0, cnt + delta))
                break
            sp += 8 + ss
    stats['added'] += added
    return bytes(out), added


def main():
    dirs, contents = paths.read_modlist()
    resolved = paths.resolve_plugins(dirs)
    stats = {'added': 0, 'full': 0, 'enc': 0, 'removed': 0, 'speaker': 0}
    FEMALE_NPC.update(female_npcs([resolved[c.lower()] for c in contents
                                   if c.lower() in resolved and c.lower().endswith(('.esm', '.esp', '.omwaddon'))]))
    touched = []
    for c in contents:
        local = os.path.join(MODROOT, c)
        path = local if os.path.isfile(local) else resolved.get(c.lower())
        if not path or not os.path.isfile(path):
            continue
        raw = open(path, 'rb').read()
        if b'INFO' not in raw:
            continue
        new, added = process(raw, stats)
        if added or new != raw:
            touched.append((added, c))
            if APPLY:
                with open(os.path.join(MODROOT, os.path.basename(path)), 'wb') as f:
                    f.write(new)
    touched.sort(reverse=True)
    for a, c in touched[:20]:
        print('  %-46s %5d' % (c[:46], a))
    print()
    print('плагінів змінено          : %d' % len(touched))
    print('жіночих реплік додано     : %d' % stats['added'])
    print('пропущено (6 умов)        : %d' % stats['full'])
    print('пропущено (кодування)     : %d' % stats['enc'])
    print('старих копій прибрано     : %d' % stats['removed'])
    print('мовець-жінка, «я» в жін. р.: %d (жінок серед NPC: %d)' % (stats['speaker'], len(FEMALE_NPC)))
    print('режим                     : %s' % ('ЗАПИСАНО' if APPLY else 'ПРОБНИЙ (--apply щоб записати)'))


if __name__ == '__main__':
    main()

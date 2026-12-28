# -*- coding: utf-8 -*-
"""Перекласти журнал і відомі теми у збереженні, зробленому до перекладу.

Навіщо
------
OpenMW пише в збереження не посилання на репліку, а її готовий текст
(`JOUR/TEXT`), і теми - за їхньою назвою (`JOUR/YETO`, `DIAS/TOPI`). Хто
поставив переклад посеред гри, бачить старі записи журналу англійською.
Гірше з темами: переклад перейменовує теми, а рушій під час завантаження
мовчки відкидає запис, тема якого не існує (`Journal::readRecord`,
`isThere`). Тож історія розмов на перейменовані теми зникає, а відомі теми
випадають зі списку.

Як
---
Для кожного запису журналу береться репліка, з якої він зроблений (тема +
номер INFO). Англійський текст репліки в збереженні вже з підстановками
(`%PCName` - ім'я героя тощо). Тому англійський шаблон зіставляємо з текстом
збереження, дістаємо підставлені значення й уписуємо їх в український
шаблон з перекладених плагінів. Імена, раси, класи, фракції перекладаємо
словниками перекладу. Якщо текст не збігся з шаблоном (репліку змінив мод
чи збереження з іншої збірки), запис лишається як був.

Теми перейменовуються тією самою картою, що й у збірці (`rename_topics.py`).

Оригінал не чіпаємо: пишемо поруч новий файл.

    py tools/saves/translate_save.py <збереження.omwsave> [--out <куди>]
"""
import argparse
import glob
import io
import json
import os
import re
import struct
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import paths  # noqa: E402

CYR = re.compile('[а-яіїєґА-ЯІЇЄҐ]')
# підстановки fixDefinesDialog (components/interpreter/defines.cpp), довші першими
DEFINES = ['pccrimelevel', 'nextpcrank', 'pcnextrank', 'faction', 'pcclass', 'pcname', 'pcrace',
           'pcrank', 'class', 'cell', 'race', 'rank', 'name']
TOKEN = re.compile(r'%(' + '|'.join(DEFINES) + r')|\^[A-Za-z_][A-Za-z0-9_]*', re.IGNORECASE)


# --- читання й запис записів ESM ------------------------------------------------

def records(data):
    pos = 0
    while pos + 16 <= len(data):
        size = struct.unpack('<I', data[pos + 4:pos + 8])[0]
        yield data[pos:pos + 4], data[pos + 8:pos + 16], data[pos + 16:pos + 16 + size]
        pos += 16 + size


def subrecords(body):
    pos = 0
    while pos + 8 <= len(body):
        size = struct.unpack('<I', body[pos + 4:pos + 8])[0]
        yield body[pos:pos + 4], body[pos + 8:pos + 8 + size]
        pos += 8 + size


def pack_sub(name, data):
    return name + struct.pack('<I', len(data)) + data


def read_refid(d):
    """(рядок, тип) для RefId збереження; None для нерядкових."""
    t = d[0]
    if t == 1:
        n = struct.unpack('<I', d[1:5])[0]
        return d[5:5 + n].decode('utf-8', 'replace'), 1
    if t == 2:
        return d[1:].decode('utf-8', 'replace'), 2
    return None, t


def write_refid(s, kind):
    b = s.encode('utf-8')
    return (b'\x01' + struct.pack('<I', len(b)) + b) if kind == 1 else (b'\x02' + b)


# --- що знає переклад ------------------------------------------------------------

def plugin_infos(path, names=None):
    """INAM -> (тема, текст); заодно ідентифікатор NPC/істоти -> ім'я в names."""
    out, dial = {}, None
    data = open(path, 'rb').read()
    for rt, _, body in records(data):
        if names is not None and rt in (b'NPC_', b'CREA'):
            rid = fn = None
            for st, d in subrecords(body):
                if st == b'NAME':
                    rid = d.rstrip(b'\0').decode('cp1251', 'replace').lower()
                elif st == b'FNAM':
                    fn = d.rstrip(b'\0').decode('cp1251', 'replace')
            if rid and fn:
                names[rid] = fn
        if rt == b'DIAL':
            for st, d in subrecords(body):
                if st == b'NAME':
                    dial = d.rstrip(b'\0').decode('cp1251', 'replace')
                    break
        elif rt == b'INFO' and dial is not None:
            inam = text = None
            for st, d in subrecords(body):
                if st == b'INAM':
                    inam = d.rstrip(b'\0').decode('cp1251', 'replace')
                elif st == b'NAME':
                    text = d.rstrip(b'\0').decode('cp1251', 'replace')
            if inam and text is not None:
                out[inam] = (dial, text)
    return out


def load_texts():
    """Англійські тексти реплік з оригінальних плагінів і українські з наших.

    Ключ - номер INFO: він однаковий в оригіналі й у перекладі, а тема в
    перекладі вже перейменована.
    """
    dirs, contents = paths.read_modlist()
    orig = paths.resolve_plugins(dirs)              # наша тека пропущена
    en, uk, en_names, uk_names = {}, {}, {}, {}
    for name in contents:
        p = orig.get(name.lower())
        if not p or not os.path.isfile(p):
            continue
        try:
            for inam, v in plugin_infos(p, en_names).items():
                # усі англійські версії: збереження могло бути зроблене зі
                # старішою, а мод потім підправив речення
                en.setdefault(inam, [])
                if v[1] not in en[inam]:
                    en[inam].append(v[1])
        except (OSError, struct.error):
            continue
        ours = os.path.join(paths.MOD_ROOT, os.path.basename(p))
        try:
            uk.update(plugin_infos(ours if os.path.isfile(ours) else p, uk_names))
        except (OSError, struct.error):
            pass
    names = {en_names[k]: uk_names[k] for k in en_names
             if k in uk_names and uk_names[k] != en_names[k]}
    return en, uk, names


def load_topic_renames():
    """Та сама карта, що в rename_topics.py: англійська тема -> українська."""
    t = os.path.join(TOOLS, 'topics')
    src = json.load(open(os.path.join(t, 'dial_topics.json'), encoding='utf-8'))
    uk = {}
    for p in sorted(glob.glob(os.path.join(t, 'uk_dial_topics*.json'))):
        for k, v in json.load(open(p, encoding='utf-8')).items():
            uk[int(k)] = v
    ren = {name.lower(): uk[i] for i, name in enumerate(src) if uk.get(i) and uk[i] != name}
    for phrase, topic in json.load(open(os.path.join(t, 'legacy_en_ids.json'), encoding='utf-8')).items():
        ren.setdefault(phrase.lower(), topic)
    return ren


# --- текст ----------------------------------------------------------------------

def template_regex(en):
    """Регулярний вираз з англійського шаблону: кожна підстановка - група."""
    parts, keys, pos = [], [], 0
    for m in TOKEN.finditer(en):
        parts.append(re.escape(en[pos:m.start()]))
        parts.append('(.+?)')
        keys.append(m.group(0).lower())
        pos = m.end()
    parts.append(re.escape(en[pos:]))
    return re.compile('^' + ''.join(parts) + '$', re.DOTALL), keys


def norm(s):
    return re.sub(r'\s+', ' ', s.replace('@', '').replace('#', '')).strip()


# Підставляємо лише ім'я героя, ім'я співрозмовника й глобальні змінні.
# Звання, фракцію, клас, расу чи комірку український текст ставить у
# відмінок, а підставлене значення в збереженні - у називному, тож такий
# запис лишаємо як був.
SAFE = ('%pcname', '%name')


def translate_text(saved, versions, uk, names):
    """Український текст запису або None, якщо збереження не з цих шаблонів."""
    for en in versions:
        r = translate_one(saved, en, uk, names)
        if r is not None:
            return r
    return None


def translate_one(saved, en, uk, names):
    if any(m.group(0).lower() not in SAFE and not m.group(0).startswith('^') for m in TOKEN.finditer(uk)):
        return None
    if norm(saved) == norm(en) and not TOKEN.search(en):
        return uk if not TOKEN.search(uk) else None
    rx, keys = template_regex(norm(en))
    m = rx.match(norm(saved))
    if not m:
        return None
    values = {}
    for k, v in zip(keys, m.groups()):
        if k in values and values[k] != v:
            return None
        values[k] = v

    def fill(mt):
        k = mt.group(0).lower()
        if k not in values:
            raise KeyError(k)
        v = values[k]
        if k == '%name':
            return names.get(v)  # без перекладу імені запис лишаємо
        return v
    try:
        out = TOKEN.sub(fill, uk)
    except (KeyError, TypeError):
        return None
    return out


# --- головне -------------------------------------------------------------------

def translate(data, en, uk, ren, names, log):
    out = bytearray()
    stat = dict(entries=0, texts=0, topics=0, known=0, kept=0)
    for rt, hdr, body in records(data):
        if rt == b'JOUR':
            subs = list(subrecords(body))
            f = dict(subs)
            ty = struct.unpack('<i', f[b'JETY'])[0] if b'JETY' in f else 0
            topic, tkind = read_refid(f[b'YETO'])
            info, _ = read_refid(f[b'YEIN'])
            saved = f[b'TEXT'].rstrip(b'\0').decode('utf-8', 'replace')
            stat['entries'] += 1
            new_text = None
            if not CYR.search(saved) and info in en and info in uk:
                new_text = translate_text(saved, en[info], uk[info][1], names)
            new = []
            for st, d in subs:
                if st == b'TEXT' and new_text is not None:
                    d = new_text.encode('utf-8') + (b'\0' if d.endswith(b'\0') else b'')
                    stat['texts'] += 1
                elif st == b'YETO' and ty == 1 and topic and topic.lower() in ren:
                    d = write_refid(ren[topic.lower()], tkind); stat['topics'] += 1
                elif st == b'ACT_':
                    a = d.rstrip(b'\0').decode('utf-8', 'replace')
                    if a in names:
                        d = names[a].encode('utf-8') + (b'\0' if d.endswith(b'\0') else b'')
                new.append(pack_sub(st, d))
            if new_text is None and not CYR.search(saved):
                stat['kept'] += 1
                log.append('лишено: %s | %s' % (topic, saved[:80]))
            body = b''.join(new)
        elif rt == b'DIAS':
            new = []
            for st, d in subrecords(body):
                if st == b'TOPI':
                    s, kind = read_refid(d)
                    if s and s.lower() in ren:
                        d = write_refid(ren[s.lower()], kind); stat['known'] += 1
                new.append(pack_sub(st, d))
            body = b''.join(new)
        out += rt + struct.pack('<I', len(body)) + hdr + body
    return bytes(out), stat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('save')
    ap.add_argument('--out')
    a = ap.parse_args()
    data = open(a.save, 'rb').read()
    print('Читаю переклад і порядок завантаження...')
    en, uk, names = load_texts()
    ren = load_topic_renames()
    log = []
    new, st = translate(data, en, uk, ren, names, log)
    out = a.out or os.path.splitext(a.save)[0] + ' (укр).omwsave'
    if os.path.abspath(out) == os.path.abspath(a.save):
        sys.exit('Не перезаписую оригінал.')
    open(out, 'wb').write(new)
    print('записів журналу %(entries)d: перекладено %(texts)d, тем перейменовано %(topics)d, '
          'лишилось англійськими %(kept)d; відомих тем перейменовано %(known)d' % st)
    for l in log[:20]:
        print('  ' + l)
    print('Записано: %s' % out)


if __name__ == '__main__':
    main()

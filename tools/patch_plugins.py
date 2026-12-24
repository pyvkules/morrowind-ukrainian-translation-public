# -*- coding: utf-8 -*-
"""Apply the existing Ukrainian translation memory to the OTHER modlist plugins.

Many plugins (Tribunal.esm, Bloodmoon.esm, Patch for Purists.esm, voice mods...)
load AFTER Morrowind.esm and re-supply the SAME English INFO text, which overrides
our translated Morrowind.esm. This script rewrites those INFO NAME subrecords using
the translation memory built from tools/src + tools/uk, and writes patched copies
into the mod root so the VFS (our data dir is last) shadows the originals.

No new translation is produced - only text we already translated is transferred.

Usage: py patch_plugins.py [--apply]
       without --apply it only reports what would change (dry run).
"""
import json
import os
import struct
import sys
import io
import glob
import shutil

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

TOOLS = paths.TOOLS
MODROOT = paths.MOD_ROOT
APPLY = '--apply' in sys.argv

# never touch these: Morrowind.esm has its own pipeline (rebuild_esm.py)
SKIP = {'morrowind.esm'}

# --- translation memory: exact EN text -> UK text (same logic as rebuild_esm.py) ---
memory = {}
for src_path in glob.glob(os.path.join(TOOLS, 'src', '*.json')):
    name = os.path.splitext(os.path.basename(src_path))[0]
    uk_paths = sorted(glob.glob(os.path.join(TOOLS, 'uk', name + '.json'))
                      + glob.glob(os.path.join(TOOLS, 'uk', name + '_p*.json')))
    if not uk_paths:
        continue
    src = json.load(open(src_path, encoding='utf-8'))
    for uk_path in uk_paths:
        uk = json.load(open(uk_path, encoding='utf-8'))
        for idx_str, translation in uk.items():
            idx = int(idx_str)
            if 0 <= idx < len(src) and translation and translation != src[idx]:
                memory[src[idx]] = translation
import books as book_texts
BOOKS = book_texts.load()

print('translation memory entries:', len(memory))
print('перекладених текстів книг:', len(BOOKS))


def remembered(text):
    """Переклад цієї репліки, з поблажкою до країв.

    Декотрі плагіни тримають репліку з пробілом на початку: та сама фраза,
    просто зайвий знак, лишений у Construction Set. Дослівне зіставлення їх
    не впізнавало, і дев'ять озвучених реплік лишалися англійськими попри
    готовий переклад - причому помітні, бо озвучені видно субтитром.

    Пробіли з країв повертаємо на місце, щоб запис виглядав так само, як
    його зробив автор мода.
    """
    uk = memory.get(text)
    if uk is not None:
        return uk
    core = text.strip()
    if core == text:
        return None
    uk = memory.get(core)
    if uk is None:
        return None
    return text[:len(text) - len(text.lstrip())] + uk + text[len(text.rstrip()):]

# --- запасний пошук за ідентифікатором запису (tools/info_ids.json) ---
# Інші збірки приносять ті самі записи INFO з модів, де англійське речення
# трохи підправлено (I Heart Vanilla: Unofficial Morrowind Official Plugins
# Patched, звернення #5). Точний збіг тоді не спрацьовує. Але ідентифікатор
# тема|INAM той самий, тож беремо англійський текст нашої версії і, якщо
# він досить схожий, - його переклад. Довідник складає make_info_ids.py.
import difflib
INFO_IDS = {}
_ids_path = os.path.join(TOOLS, 'info_ids.json')
if os.path.isfile(_ids_path):
    INFO_IDS = json.load(open(_ids_path, encoding='utf-8'))
_src_cache = {}
by_id = 0


def by_ref(dial, inam, text):
    """Переклад за тема|INAM, якщо наша англійська версія схожа на цю."""
    ref = INFO_IDS.get('%s|%s' % (dial, inam))
    if not ref:
        return None
    name, idx = ref.rsplit(':', 1)
    if name not in _src_cache:
        _src_cache[name] = json.load(open(os.path.join(TOOLS, 'src', name + '.json'), encoding='utf-8'))
    ours = _src_cache[name][int(idx)]
    uk = memory.get(ours) or memory.get(ours.strip())
    if not uk:
        return None
    if difflib.SequenceMatcher(None, ours.strip().lower(), text.strip().lower()).ratio() < 0.6:
        return None
    return uk


# --- resolve modlist: data dirs (later wins) + content order ---
dirs, contents = paths.read_modlist()
resolved = paths.resolve_plugins(dirs)   # our own output is skipped, so re-runs are idempotent


def patch(data):
    """Return (new_bytes, replaced, warnings) rewriting INFO NAME text."""
    global by_id
    out = bytearray()
    pos, n = 0, len(data)
    replaced = warn = 0
    dial = None
    while pos + 16 <= n:
        rtype = data[pos:pos + 4]
        size = struct.unpack('<I', data[pos + 4:pos + 8])[0]
        header_rest = data[pos + 8:pos + 16]
        body = data[pos + 16:pos + 16 + size]
        if rtype == b'DIAL':
            sp = 0
            while sp + 8 <= len(body):
                if body[sp:sp + 4] == b'NAME':
                    ss = struct.unpack('<I', body[sp + 4:sp + 8])[0]
                    dial = body[sp + 8:sp + 8 + ss].rstrip(b'\0').decode('cp1251', 'replace').lower()
                    break
                sp += 8 + struct.unpack('<I', body[sp + 4:sp + 8])[0]
        # INFO/NAME - репліка діалогу, BOOK/TEXT - сторінки книги
        if rtype in (b'INFO', b'BOOK'):
            want = b'NAME' if rtype == b'INFO' else b'TEXT'
            new_body = bytearray()
            inam = None
            sp = 0
            while sp + 8 <= len(body):
                st = body[sp:sp + 4]
                ssize = struct.unpack('<I', body[sp + 4:sp + 8])[0]
                sdata = body[sp + 8:sp + 8 + ssize]
                if st == b'INAM':
                    inam = sdata.rstrip(b'\0').decode('cp1251', 'replace')
                if st == want:
                    had_null = sdata.endswith(b'\0')
                    text = (sdata[:-1] if had_null else sdata).decode('cp1251', 'replace')
                    uk = remembered(text) if rtype == b'INFO' \
                        else BOOKS.get(book_texts.key(text))
                    if not uk and rtype == b'INFO' and dial and inam:
                        uk = by_ref(dial, inam, text)
                        if uk:
                            by_id += 1
                    if uk:
                        try:
                            enc = uk.encode('cp1251')
                        except UnicodeEncodeError as e:
                            warn += 1
                            print('  WARN cp1251:', repr(uk[:60]), e)
                            enc = uk.encode('cp1251', 'replace')
                        sdata = enc + b'\0' if had_null else enc
                        replaced += 1
                new_body += st + struct.pack('<I', len(sdata)) + sdata
                sp += 8 + ssize
            body = bytes(new_body)
            size = len(body)
        out += rtype + struct.pack('<I', size) + header_rest + body
        pos += 16 + struct.unpack('<I', data[pos + 4:pos + 8])[0]
    return bytes(out), replaced, warn


total_rep = total_warn = 0
touched = []
for c in contents:
    if c.lower() in SKIP:
        continue
    src = resolved.get(c.lower())
    if not src or not os.path.isfile(src):
        continue
    try:
        raw = open(src, 'rb').read()
    except OSError:
        continue
    if b'INFO' not in raw:
        continue
    new, rep, warn = patch(raw)
    if rep:
        total_rep += rep
        total_warn += warn
        touched.append((rep, c))
        if APPLY:
            dst = os.path.join(MODROOT, os.path.basename(src))
            with open(dst, 'wb') as f:
                f.write(new)

touched.sort(reverse=True)
print()
print('%-50s %s' % ('PLUGIN', 'lines restored'))
for rep, c in touched:
    print('%-50s %6d' % (c[:50], rep))
print()
print('plugins patched : %d' % len(touched))
print('lines restored  : %d' % total_rep)
print('encode warnings : %d' % total_warn)
print('за ідентифікатором: %d' % by_id)
print('mode            : %s' % ('APPLIED (written to mod root)' if APPLY else 'DRY RUN (use --apply)'))

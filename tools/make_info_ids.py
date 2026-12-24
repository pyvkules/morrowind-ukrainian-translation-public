# -*- coding: utf-8 -*-
"""Довідник «тема|INAM -> файл:рядок у tools/src» для перекладених реплік нашої збірки.

Навіщо: у чужих збірках ті самі записи INFO приходять з іншого мода, де
англійське речення трохи підправлено (I Heart Vanilla ставить Unofficial
Morrowind Official Plugins Patched замість Official Plugins Naturalized).
Точний збіг тексту тоді не спрацьовує, і запис лишається англійським
(звернення #5 на GitHub: «Облога Файрмота»). А ідентифікатор запису в
таких виправленнях зазвичай той самий. `patch_plugins.py` за ним знаходить
англійський текст нашої версії, звіряє схожість і бере готовий переклад.

    py tools\\make_info_ids.py     # пише tools/info_ids.json
"""
import io
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')


def recs(data):
    pos = 0
    while pos + 16 <= len(data):
        rt = data[pos:pos + 4]; size = struct.unpack('<I', data[pos + 4:pos + 8])[0]
        yield rt, data[pos + 16:pos + 16 + size]; pos += 16 + size


def subs(body):
    sp = 0
    while sp + 8 <= len(body):
        st = body[sp:sp + 4]; ss = struct.unpack('<I', body[sp + 4:sp + 8])[0]
        yield st, body[sp + 8:sp + 8 + ss]; sp += 8 + ss


def z(b):
    return b.rstrip(b'\0').decode('cp1251', 'replace')


def load_memory():
    """Перекладені англійські тексти з tools/src -> посилання «файл:рядок» на них."""
    import glob
    memory = {}
    for src_path in glob.glob(os.path.join(paths.TOOLS, 'src', '*.json')):
        name = os.path.splitext(os.path.basename(src_path))[0]
        uk_paths = sorted(glob.glob(os.path.join(paths.TOOLS, 'uk', name + '.json'))
                          + glob.glob(os.path.join(paths.TOOLS, 'uk', name + '_p*.json')))
        if not uk_paths:
            continue
        src = json.load(open(src_path, encoding='utf-8'))
        for uk_path in uk_paths:
            for idx_str, tr in json.load(open(uk_path, encoding='utf-8')).items():
                idx = int(idx_str)
                if 0 <= idx < len(src) and tr and tr != src[idx]:
                    memory.setdefault(src[idx].strip(), '%s:%d' % (name, idx))
    return memory


def main():
    memory = load_memory()
    dirs, contents = paths.read_modlist()
    res = paths.resolve_plugins(dirs)
    out = {}
    for c in contents:
        p = res.get(c.lower())
        if not p or not os.path.isfile(p):
            continue
        try:
            data = open(p, 'rb').read()
        except OSError:
            continue
        if b'INFO' not in data:
            continue
        dial = None
        for rt, b in recs(data):
            if rt == b'DIAL':
                dial = z(dict(subs(b)).get(b'NAME', b'')).lower()
            elif rt == b'INFO' and dial is not None:
                d = dict(subs(b))
                text = d.get(b'NAME', b'').rstrip(b'\0').decode('cp1251', 'replace')
                ref = memory.get(text.strip())
                if ref:
                    out['%s|%s' % (dial, z(d.get(b'INAM', b'')))] = ref
    path = os.path.join(paths.TOOLS, 'info_ids.json')
    with io.open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(out, f, ensure_ascii=False, indent=0, sort_keys=True)
        f.write('\n')
    print('записів:', len(out))


if __name__ == '__main__':
    main()

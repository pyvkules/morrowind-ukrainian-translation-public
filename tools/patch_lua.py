# -*- coding: utf-8 -*-
"""Перекладає написи, зашиті прямо в Lua-скрипти модів.

Більшість Lua-модів бере текст із l10n/<Контекст>/en.yaml, і для них досить
нашого uk.yaml. Але частина рядків стоїть у коді літералом:
`ui.showMessage('DASH!')`, `"This book does not have an audiobook"`. Їх l10n
не бачить.

Скрипт бере оригінальний файл мода (на машині гравця, з його data-тек),
підставляє пари з tools/lua_text.json і пише копію за тим самим шляхом у теку
перекладу. Вона в openmw.cfg стоїть останньою, тож рушій вантажить нашу
копію. Чужого коду в репозиторії нема: копії генеруються на місці, як і
перекладені плагіни, і git їх не бачить (.gitignore: scripts/).

Особливий випадок - SignpostFastTravel. Він бере підписи кнопок «Далі» й
«Назад» з l10n, а потім порівнює їх з англійськими "Next" і "Prev". Щойно
uk.yaml перекладає підписи, порівняння перестає спрацьовувати і гортати
список пунктів не виходить. Тож тут заміна не косметична: літерали в коді
мусять дорівнювати перекладу в l10n/SignpostFastTravel/uk.yaml.

    py tools\\patch_lua.py            звіт
    py tools\\patch_lua.py --apply    записати копії
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402

TABLE = os.path.join(paths.TOOLS, 'lua_text.json')


def find_case(root, rel):
    """Шлях до rel усередині root без огляду на регістр, або None."""
    cur = root
    parts = []
    for part in rel.split('/'):
        try:
            entries = os.listdir(cur)
        except OSError:
            return None
        hit = next((e for e in entries if e.lower() == part.lower()), None)
        if hit is None:
            return None
        cur = os.path.join(cur, hit)
        parts.append(hit)
    return cur if os.path.isfile(cur) else None, '/'.join(parts)


def original(dirs, rel):
    """Останній за порядком data-тек оригінал (наша тека не рахується)."""
    mine = os.path.normcase(paths.MOD_ROOT)
    found = None
    for d in dirs:
        if os.path.normcase(os.path.abspath(d)) == mine:
            continue
        r = find_case(d, rel)
        if r and r[0]:
            found = r
    return found


def main():
    apply = '--apply' in sys.argv
    table = json.load(io.open(TABLE, encoding='utf-8'))
    table.pop('_comment', None)
    dirs, _ = paths.read_modlist()
    files = written = missing = 0
    bad = []
    for rel, pairs in sorted(table.items()):
        src = original(dirs, rel)
        if not src:
            missing += 1
            print('  нема в збірці: %s' % rel)
            continue
        path, cased = src
        files += 1
        text = io.open(path, encoding='utf-8', errors='surrogateescape', newline='').read()
        for old, new in pairs:
            # Обидва боки - цілий літерал у тих самих лапках, і всередині
            # перекладу цих лапок нема: інакше скрипт перестане розбиратися.
            q = old[0]
            if q not in '\'"' or old[-1] != q or new[0] != q or new[-1] != q or q in new[1:-1]:
                bad.append('%s: пара не є цілим літералом у лапках %s' % (rel, old))
                continue
            n = text.count(old)
            if n == 0:
                bad.append('%s: не знайдено %s' % (rel, old))
                continue
            text = text.replace(old, new)
        out = os.path.join(paths.MOD_ROOT, *cased.split('/'))
        if apply:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            old_out = None
            if os.path.isfile(out):
                old_out = io.open(out, encoding='utf-8', errors='surrogateescape', newline='').read()
            if old_out != text:
                io.open(out, 'w', encoding='utf-8', errors='surrogateescape', newline='').write(text)
                written += 1
    for b in bad:
        print('  УВАГА ' + b)
    print('скриптів у збірці: %d, нема: %d, переписано: %d, фрагментів не знайдено: %d'
          % (files, missing, written, len(bad)))
    if not files:
        return 4
    return 0


if __name__ == '__main__':
    sys.exit(main())

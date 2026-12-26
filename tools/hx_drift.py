# -*- coding: utf-8 -*-
"""Одне ім'я, написане і через «Г», і через «Х» на початку.

§4 CONVENTIONS дає `h -> г` (Hircine -> Гірсін), `kh -> х` (Khuul -> Хуул),
`Hl- -> Хл-` (Hlaalu), і кілька імен корпус свідомо лишив на «Х» (Хрунді,
Хротгар, Хай Рок). Через ці винятки обидві літери законні, і лишається та
сама біда, що й з г/ґ: одне ім'я в різних місцях пишуть по-різному. NPC у
грі зветься «Гайнаб Ласамсі», а журнал пише «Хайнаба», і `name_drift` цього
не бачить, бо ходить лише по словнику імен. Так 26.12.2026 знайшлося 30 з
гаком імен (Грісскар/Хрісскар, Гаральд/Харальд, Гаммерфел/Хаммерфелл).

Тут беремо кожне слово з великої літери, зводимо початкове Х до Г і
дивимося, чи не лежать під одним ключем обидва написання. Правильне
написання - те, що показує гра (`items/uk_npc.json`, з `npc_overrides`),
а для назв поза словником - правило §4.

    py tools\\hx_drift.py

Вихід 1, якщо знайшлося хоч одне ім'я.
"""
import glob
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# Різні слова з різною першою літерою. Перевірено в контексті 26.12.2026.
FALSE_PAIRS = {
    u'голод': 'голод і холод', u'голодний': 'голодний і холодний',
    u'голодного': '', u'голодні': '', u'голодне': '', u'голодна': '',
    u'голодній': '', u'голодним': '', u'голодну': '', u'голодом': '',
    u'гана': 'Маар Гана (Maar Gan) і хана (хан)', u'ганові': 'Маар Ганові і Береговому Ханові',
    u'горт': 'Горт (ім\'я) і хорт (пес)', u'гммм': 'вигук',
    u'герд': 'Герд (Herd, бандит) і Герда (імператриця Herda) - обидва на Г; Херд виправлено',
    u'гата': '', u'гати': '', u'гату': '',
    u'галаан': 'Галаан-Тонг і Халаан - різні назви з «Тридцяти шести уроків»',
    u'ган': 'Маар Ган і хан', u'гай': 'Гай (Gaius), гай (ліс) і Хай Рок',
    u'гар': 'ґро-Гар і ґро-Хар (Gar, Khar)', u'гаш': 'Західний Гаш і Хаш-Ті (Khash)',
    u'гор': 'Гор (Hor) і хор', u'ген': 'ген (там) і Фа-Нуїт-Хен',
    u'гух': 'вигук', u'гмх': 'вигук', u'гах': 'вигук',
}

WORD = re.compile(u'(?<![\\w\'])[ГХ][а-яіїєґ\']{2,}')


def sources():
    yield from sorted(glob.glob(os.path.join(HERE, 'items', '*_overrides.json')))
    yield os.path.join(HERE, 'items', 'uk_npc.json')
    yield from sorted(glob.glob(os.path.join(HERE, 'topics', 'uk_dial_topics*.json')))
    yield from sorted(glob.glob(os.path.join(HERE, 'uk', '*.json')))
    for p in ('books/uk_books.json', 'script_text.json', 'desc/uk_desc.json'):
        p = os.path.join(HERE, p)
        if os.path.isfile(p):
            yield p


def main():
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', newline='\n')
    words = {}
    for p in sources():
        d = json.loads(io.open(p, encoding='utf-8-sig').read())
        vals = d.values() if isinstance(d, dict) else d
        for v in vals:
            if not isinstance(v, str):
                continue
            for w in WORD.findall(v):
                key = (u'г' + w[1:]).lower()
                words.setdefault(key, {})
                words[key][w] = words[key].get(w, 0) + 1
    rows = []
    for key, forms in words.items():
        if key in FALSE_PAIRS:
            continue
        g = sum(n for f, n in forms.items() if f[0] == u'Г')
        h = sum(n for f, n in forms.items() if f[0] == u'Х')
        if g and h:
            rows.append((min(g, h), key, g, h, forms))
    rows.sort(reverse=True)
    for _m, key, g, h, forms in rows:
        print(u'%-22s Г %-4d Х %-4d  %s' % (key, g, h, ', '.join(
            '%s %d' % kv for kv in sorted(forms.items(), key=lambda x: -x[1]))))
    print(u'імен, написаних і через Г, і через Х: %d' % len(rows))
    return 1 if rows else 0


if __name__ == '__main__':
    sys.exit(main())

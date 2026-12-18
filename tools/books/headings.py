# -*- coding: utf-8 -*-
"""Заголовок усередині книги = назва на обкладинці.

Назва книги (те, що гравець бачить у торбі) живе в `items/uk_book_title.json`,
а текст - у `books/uk_books.json`. Коли перший рядок англійського тексту
дослівно повторює назву, перший рядок перекладу теж має містити переклад
назви, інакше гравець читає в торбі одне, а в розгорнутій книжці інше.

    py tools\\books\\headings.py            - перелік розбіжностей
    py tools\\books\\headings.py HASH ...   - лише ці книги

Вихід 1, якщо серед названих книг є розбіжність. Без аргументів вихід
завжди 0: старих розбіжностей ще багато, і їх правлять окремо.
"""
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)


def load(path):
    return json.load(open(path, encoding='utf-8'))


def lines(s):
    return [x.strip() for x in re.split(r'<[^>]+>|\n', s) if x.strip()]


def norm(s):
    return re.sub(r'[^\w]', '', s.lower())


def main():
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  newline='\n')
    meta = load(os.path.join(HERE, 'books_meta.json'))
    uk = load(os.path.join(HERE, 'uk_books.json'))
    src = load(os.path.join(HERE, '_source.json'))
    titles = load(os.path.join(TOOLS, 'items', 'uk_book_title.json'))
    only = set(sys.argv[1:])
    bad = total = 0
    for h, m in sorted(meta.items()):
        if only and h not in only:
            continue
        t = m['title']
        u, e = uk.get(h), src.get(h)
        if not u or not e or t not in titles:
            continue
        el, ul = lines(e), lines(u)
        if not el or not ul or norm(el[0]) != norm(t):
            continue
        total += 1
        if norm(titles[t]) not in norm(' '.join(ul[:2])):
            bad += 1
            print(u'%s  %s\n    обкладинка: %s\n    у книзі:    %s'
                  % (h, t, titles[t], ul[0][:80]))
    print(u'заголовків не як на обкладинці: %d з %d' % (bad, total))
    return 1 if (only and bad) else 0


if __name__ == '__main__':
    sys.exit(main())

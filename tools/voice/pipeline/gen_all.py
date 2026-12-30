# -*- coding: utf-8 -*-
"""Повна генерація озвучки в теку пакета.

Кожен файл лягає за тим самим шляхом, що й оригінал (`Sound/Vo/...mp3`):
рушій бере окремий файл з теки даних замість запису в архіві, тож пакет
просто перекриває англійські репліки. Чого в пакеті нема, те звучить
оригіналом: вигуки без слів (`nonverbal.py`) і репліки, для яких не
вдалося визначити голос.

Пише після кожного файла: MP3 і рядок у <out>/log.jsonl. Перезапуск
продовжує з місця зупинки. Кілька процесів ділять роботу: `--part 0/3`.

    python gen_all.py <S> <out> [--part i/n] [--limit N] [--redo]

--redo: переробити й готові файли, яких стосуються правки генератора:
питальні репліки, голоси з voicegen6.TWEAK і слова зі словника наголосів.
--voice "Nord|1": лише репліки цього голосу (разом із --redo - переробити їх).
--redo-before "2026-12-28 18:20": переробляти лише файли, старші за цей час
(щоб продовжити перерваний --redo, не повторюючи вже переробленого).
"""
import argparse, json, os, sys, time, warnings
warnings.filterwarnings('ignore')
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))


def plan(S):
    """Список (рядок таблиці, раса, стать) до генерації і лічильник пропусків."""
    from nonverbal import Nonverbal
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    spk = json.load(open(os.path.join(S, 'speakers.json'), encoding='utf-8'))
    corpus = [x['text'] for x in json.load(open(os.path.join(ROOT, 'tools', 'corpus.json'), encoding='utf-8'))
              if x['type'] != 'voice']
    nv = Nonverbal(corpus)
    todo, skip, seen = [], {'вигук': 0, 'без голосу': 0, 'повтор': 0}, set()
    for t in T:
        key = t['file']                  # sound/vo/..., нижній регістр
        if key in seen:
            skip['повтор'] += 1; continue
        seen.add(key)
        if nv(t['en']):
            skip['вигук'] += 1; continue
        race, sex = t['race'], t['sex']
        if not race or sex not in (0, 1):
            g = spk.get(t['file']) or {}
            race, sex = g.get('race'), g.get('sex')
        if not race or sex not in (0, 1):
            skip['без голосу'] += 1; continue
        todo.append((t, race, sex))
    return todo, skip


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('S'); ap.add_argument('out')
    ap.add_argument('--part', default='0/1'); ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--threads', type=int, default=0)
    ap.add_argument('--redo', action='store_true')
    ap.add_argument('--voice', default='')
    ap.add_argument('--redo-before', default='')
    ap.add_argument('--only', default='', help='файл з переліком sound/vo/... - лише їх, переробляючи')
    a = ap.parse_args()
    import torch, soundfile as sf
    torch.set_grad_enabled(False)
    if a.threads:
        torch.set_num_threads(a.threads)
    from voicegen6 import Gen6, TWEAK
    todo, skip = plan(a.S)
    i, n = map(int, a.part.split('/'))
    mine = todo[i::n]
    print('усього до генерації %d, пропуски %s; мені %d' % (len(todo), skip, len(mine)), flush=True)
    g = Gen6(a.S, alpha=2.5, beta=2.0)
    log = open(os.path.join(a.out, 'log.%d.jsonl' % i), 'a', encoding='utf-8')
    t0 = time.time(); done = 0
    only = {l.strip() for l in open(a.only, encoding='utf-8') if l.strip()} if a.only else None   # у назвах бувають пробіли
    for t, race, sex in mine:
        if a.voice and '%s|%d' % (race, sex) != a.voice:
            continue
        if only is not None:
            if t['file'] not in only:
                continue
            path = os.path.join(a.out, *t['file'].split('/'))
            if os.path.exists(path):
                os.replace(path, path + '.prev')          # переробити: старий лишається поруч
        rel = os.path.join(*t['file'].split('/'))   # рушій не розрізняє регістр
        path = os.path.join(a.out, rel)
        if os.path.exists(path):
            if not a.redo:
                continue
            if a.redo_before:
                import datetime
                cut = datetime.datetime.strptime(a.redo_before, '%Y-%m-%d %H:%M').timestamp()
                if os.path.getmtime(path) >= cut:
                    continue
            fixed = g.fix_spoken(t.get('spoken', ''))
            if not (a.voice or '?' in t['uk'] or '%s|%d' % (race, sex) in TWEAK or fixed != t.get('spoken', '')):
                continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        row = dict(t, race=race, sex=sex)
        y, fs, info = g.render(row)
        tmp = path + '.part'
        sf.write(tmp, y.astype(np.float32) / 32768, fs, format='MP3', subtype='MPEG_LAYER_III')
        os.replace(tmp, path)
        log.write(json.dumps(dict(file=rel.replace('\\', '/'), uk=t['uk'], race=race, sex=sex,
                                  dial=t['dial'], dur=round(len(y) / fs, 2), **info), ensure_ascii=False) + '\n')
        log.flush(); done += 1
        if done % 20 == 0:
            el = time.time() - t0
            print('%d/%d  %.1f с/файл' % (done, len(mine), el / done), flush=True)
        if a.limit and done >= a.limit:
            break
    print('готово', done, flush=True)


if __name__ == '__main__':
    main()

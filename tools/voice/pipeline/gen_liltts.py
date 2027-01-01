# -*- coding: utf-8 -*-
"""Повна генерація озвучки голосом liltts (Siren - жіночий, Boyd - чоловічий).

Рішення користувача 01.01.2027 після проби `research/voice/pilots/liltts_ab`:
liltts передає настрій (злість, сум, радість, подив), якого наші попередні
голоси не мали. Походження і ліцензії - див. tools/voice/README.md.

    python gen_liltts.py <S> <R> <liltts> <out> [--part i/n] [--only файл] [--all]

<S>      - скретчпад з voice_table.json, speakers.json (той самий, що для gen_all)
<R>      - research/voice/data (мітки емоцій оригіналів emotion*.jsonl)
<liltts> - тека з кодом liltts (src/) і моделлю (../liltts_model/liltts.pt)
<out>    - тека пакета; файли за шляхами оригіналу (sound/vo/...mp3)

Для кожної репліки:
  * стиль - суміш стилів liltts за ймовірностями emotion2vec+ на оригіналі;
    жіноча копія `_f` бере мітку свого оригіналу;
  * висота - один зсув на голос раси (медіана висоти оригіналів цього голосу
    проти висоти Siren/Boyd), не далі ніж на 6 півтонів; персонаж, що має від
    NPC_MIN власних реплік (Дагот Ур), - свій зсув;
  * наголоси - наші (`spoken`, знак ´).
Без мітки емоції репліку пропускаємо (мітки ще доганяються), хіба що --all:
тоді без мітки - нейтральний голос. Перезапуск продовжує з місця зупинки.
"""
import argparse, json, math, os, sys, time, zlib
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
STRENGTH = 1.0
MAX_SHIFT = 0.35                      # натуральний логарифм, ~6 півтонів
NPC_MIN = 8                           # від стількох реплік персонаж має свій зсув висоти
NOT_SPEAKERS = {'player', 'dialog placeholder'}   # умови в записі, а не мовець
LABELS = ('гнів', 'огида', 'страх', 'радість', 'спокій', 'інше', 'смуток', 'подив')


def style_of(p):
    """Ймовірності emotion2vec+ -> суміш стилів liltts (спокій - без стилю)."""
    if p is None:
        return None
    ang, dis, fea, hap, neu, oth, sad, sur = p
    mix = {'angry': ang, 'annoyed': dis, 'happy': hap, 'sad': sad + 0.5 * fea,
           'surprised': sur + 0.5 * fea}
    mix = {k: round(v, 2) for k, v in mix.items() if v >= 0.15}
    return mix or None


def load_emotions(R):
    emo = {}
    for name in ('emotion.v1.jsonl', 'emotion.orig.jsonl'):
        p = os.path.join(R, name)
        if os.path.isfile(p):
            for l in open(p, encoding='utf-8'):
                d = json.loads(l)
                if d.get('orig'):
                    emo[d['file']] = d['orig']
    return emo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('S'); ap.add_argument('R'); ap.add_argument('liltts'); ap.add_argument('out')
    ap.add_argument('--part', default='0/1'); ap.add_argument('--only', default='')
    ap.add_argument('--all', action='store_true'); ap.add_argument('--threads', type=int, default=0)
    a = ap.parse_args()
    sys.path.insert(0, os.path.join(a.liltts, 'src'))
    import torch, soundfile as sf, parselmouth
    torch.set_grad_enabled(False)
    if a.threads:
        torch.set_num_threads(a.threads)
    from liltts.checkpoint import load_checkpoint
    from liltts.speak import speak
    from gen_all import plan
    lil = load_checkpoint(os.path.join(os.path.dirname(a.liltts.rstrip('/\\')), 'liltts_model', 'liltts.pt'))
    SR = lil.config.sampling_rate_hz
    emo = load_emotions(a.R)
    todo, skip = plan(a.S)

    def f0_median(x, sr):
        p = parselmouth.Sound(np.asarray(x, dtype=np.float64), sr).to_pitch(pitch_floor=60, pitch_ceiling=500)
        f = p.selected_array['frequency']; f = f[f > 0]
        return float(np.median(f)) if len(f) else None

    base = {}
    for v in ('Siren', 'Boyd'):
        y, _ = speak(lil, 'До́брий ве́чір. Як ти сього́дні почува́єшся?', v, auto_stress=False)
        base[v] = f0_median(y, SR)
    # персонаж із власними записами (Дагот Ур, Вівек...) - свій зсув, решта - голос раси
    npc_lines = {}
    for t, race, sex in todo:
        k = (t.get('npc') or '').lower()
        npc_lines[k] = npc_lines.get(k, 0) + 1
    def voice_key(t, race, sex):
        npc = (t.get('npc') or '').lower()
        if npc in NOT_SPEAKERS:
            npc = ''
        if npc and npc_lines.get(npc, 0) >= NPC_MIN:
            return 'npc:%s|%d' % (npc, sex)
        return '%s|%d' % (race, sex)
    per_voice = {}
    for t, race, sex in todo:
        f0 = (t.get('m') or {}).get('f0')
        if f0:
            per_voice.setdefault(voice_key(t, race, sex), []).append(f0)
    shift = {}
    for k, v in per_voice.items():
        voice = 'Siren' if k.endswith('|1') else 'Boyd'
        shift[k] = max(-MAX_SHIFT, min(MAX_SHIFT, math.log(float(np.median(v)) / base[voice])))

    i, n = map(int, a.part.split('/'))
    mine = todo[i::n]
    only = {l.strip() for l in open(a.only, encoding='utf-8') if l.strip()} if a.only else None
    os.makedirs(a.out, exist_ok=True)
    log = open(os.path.join(a.out, 'log.%d.jsonl' % i), 'a', encoding='utf-8')
    print('усього %d, пропуски %s; мені %d; мітки емоцій %d' % (len(todo), skip, len(mine), len(emo)), flush=True)
    t0 = time.time(); done = waiting = 0
    for t, race, sex in mine:
        f = t['file']
        if only is not None and f not in only:
            continue
        path = os.path.join(a.out, *f.split('/'))
        if os.path.exists(path) and only is None:
            continue
        p = emo.get(t.get('base') or f) or emo.get(f)
        if p is None and not a.all:
            waiting += 1
            continue
        voice = 'Siren' if sex == 1 else 'Boyd'
        key = voice_key(t, race, sex)
        kw = dict(auto_stress=False, pitch_shift=shift.get(key, 0.0), seed=zlib.crc32(f.encode()) & 0xffff)
        style = style_of(p)
        if style:
            kw.update(style=style, style_strength=STRENGTH)
        text = t['spoken'].replace('@', '').replace('#', '')
        try:
            y, _ = speak(lil, text, voice, **kw)
        except Exception as ex:                          # нечитний рядок - лишаємо оригінал
            print('не озвучено', f, str(ex)[:80], flush=True)
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + '.part'
        sf.write(tmp, np.asarray(y, dtype=np.float32), SR, format='MP3', subtype='MPEG_LAYER_III')
        os.replace(tmp, path)
        log.write(json.dumps(dict(file=f, uk=t['uk'], race=race, sex=sex, voice=voice, style=style,
                                  shift_st=round(kw['pitch_shift'] / 0.0578, 1),
                                  emo=LABELS[int(np.argmax(p))] if p else None,
                                  dur=round(len(y) / SR, 2)), ensure_ascii=False) + '\n')
        log.flush(); done += 1
        if done % 50 == 0:
            print('%d  %.2f с/файл' % (done, (time.time() - t0) / done), flush=True)
    print('готово %d, чекають на мітку емоції %d' % (done, waiting), flush=True)


if __name__ == '__main__':
    main()

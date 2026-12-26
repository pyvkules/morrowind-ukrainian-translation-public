# -*- coding: utf-8 -*-
"""Раса й стать для реплік, у яких їх нема в умовах INFO.

Таких близько 1 300: привітання Quest Voice Greetings, рядки `Say` зі
скриптів, вампіри. Майже всі вони нарізані з тих самих ванільних акторів,
тому голос оригіналу сам каже, чий він. Порядок:
  1. шлях файла: `vo/n/m/...` - норд-чоловік; `vo/vd/im/...` - імперець;
  2. код вампіра в імені: `cratk_vdf001` - данмерка;
  3. голос оригіналу: вектор HolosTTS VoiceEncoder, найближчий центр
     групи раса|стать, порахований з ванільних реплік, де раса відома.
     Стать за висотою голосу примушуємо лише в крайніх випадках (нижче
     F_MALE - чоловік, вище F_FEMALE - жінка). Межі 150/175 Гц зробили
     гірше: жінки-орки, данмерки й каджитки в оригіналі говорять нижче
     150 Гц, і точність упала з 77.5% до 66%.
Точність кроку 3 міряється на відкладених ванільних репліках.

    python speakers.py <S>
Пише <S>/speakers.json: {file: {race, sex, how, score, margin}}.
"""
import collections, json, os, random, re, sys, time, warnings
warnings.filterwarnings('ignore')
import numpy as np

S = sys.argv[1]
RACE = {'a': 'Argonian', 'b': 'Breton', 'd': 'Dark Elf', 'h': 'High Elf', 'i': 'Imperial',
        'k': 'Khajiit', 'n': 'Nord', 'o': 'Orc', 'r': 'Redguard', 'w': 'Wood Elf'}
SEX = {'m': 0, 'f': 1}
VANILLA = {'Morrowind.esm', 'Tribunal.esm', 'Bloodmoon.esm'}
F_MALE, F_FEMALE = 105.0, 230.0


def median_f0(path):
    import miniaudio, parselmouth
    d = miniaudio.decode_file(path, output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=22050)
    x = np.frombuffer(d.samples, dtype=np.float32).astype(np.float64)
    f = parselmouth.Sound(x, 22050).to_pitch(pitch_floor=60, pitch_ceiling=500).selected_array['frequency']
    f = f[f > 0]
    return float(np.median(f)) if len(f) > 10 else None


def by_path(f):
    p = f.split('/')                     # sound/vo/<раса>/<стать>/файл
    if len(p) == 5 and p[2] in RACE and p[3] in SEX:
        return RACE[p[2]], SEX[p[3]]
    if len(p) == 5 and re.fullmatch(r'[a-z][mf]', p[3]) and p[3][0] in RACE:
        return RACE[p[3][0]], SEX[p[3][1]]
    v = re.search(r'_v([a-z])([mf])\d+\.mp3$', p[-1])
    if v and v.group(1) in RACE:
        return RACE[v.group(1)], SEX[v.group(2)]
    return None


def main():
    from holos.models import VoiceEncoder
    enc = VoiceEncoder(device='cpu')
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    cache_p = os.path.join(S, 'spk_emb.npz')
    cache = dict(np.load(cache_p)) if os.path.exists(cache_p) else {}

    def emb(t):
        k = t['file']
        if k not in cache:
            cache[k] = enc(t['orig'], max_sec=30).squeeze(0).numpy()
        return cache[k]

    random.seed(5)
    groups = collections.defaultdict(list)
    for t in T:
        if t['plugin'] in VANILLA and t['race'] and t['sex'] in (0, 1) and t['dial'] in ('Hello', 'Idle') \
                and os.path.isfile(t['orig']) and len(t['en']) > 25:
            groups['%s|%d' % (t['race'], t['sex'])].append(t)
    train, test = {}, {}
    for g, rows in groups.items():
        rows = random.sample(rows, min(len(rows), 40))
        train[g], test[g] = rows[:30], rows[30:]
    t0 = time.time()
    cent = {}
    for g, rows in train.items():
        e = np.stack([emb(t) for t in rows]); e /= np.linalg.norm(e, axis=1, keepdims=True)
        c = e.mean(0); cent[g] = c / np.linalg.norm(c)
        print(g, len(rows), round(time.time() - t0), flush=True)
    np.savez(cache_p, **cache)
    keys = sorted(cent); C = np.stack([cent[k] for k in keys])

    f0c = {}

    def f0_of(t):
        if t['file'] not in f0c:
            f0c[t['file']] = median_f0(t['orig'])
        return f0c[t['file']]

    def feat(t):
        e = emb(t); e = e / np.linalg.norm(e)
        f0 = f0_of(t) or 150.0
        return np.concatenate([e, [np.log(f0 / 150.0), 1.0]])

    # стать окремо: лінійна модель (гребенева регресія) на векторі голосу й
    # висоті. Найближчий центр плутав стать у 4.5% відкладених реплік.
    X = np.stack([feat(t) for g, rows in train.items() for t in rows])
    y = np.array([1.0 if g.endswith('|1') else -1.0 for g, rows in train.items() for t in rows])
    W = np.linalg.solve(X.T @ X + 1.0 * np.eye(X.shape[1]), X.T @ y)

    def guess(t):
        e = emb(t); e = e / np.linalg.norm(e)
        s = C @ e
        f0 = f0_of(t)
        want = 0 if f0 and f0 < F_MALE else 1 if f0 and f0 > F_FEMALE else int(feat(t) @ W > 0)
        s = np.where([k.endswith('|%d' % want) for k in keys], s, -9)
        o = np.argsort(-s)
        return keys[o[0]], float(s[o[0]]), float(s[o[0]] - s[o[1]])

    ok = n = sx = 0; conf = collections.Counter()
    for g, rows in test.items():
        for t in rows:
            k, _, _ = guess(t); n += 1; ok += k == g
            if k != g: conf[(g, k)] += 1
            sx += k[-1] == g[-1]
    print('точність на відкладених: %d/%d = %.1f%%, стать %.1f%%' % (ok, n, 100 * ok / max(n, 1), 100 * sx / max(n, 1)),
          conf.most_common(8), flush=True)

    out = {}
    todo = [t for t in T if not t['race'] or t['sex'] not in (0, 1)]
    for i, t in enumerate(todo):
        bp = by_path(t['file'])
        if bp:
            out[t['file']] = dict(race=bp[0], sex=bp[1], how='шлях')
            continue
        if not os.path.isfile(t['orig']):
            out[t['file']] = dict(race=None, sex=None, how='нема файла')
            continue
        k, s, m = guess(t)
        r, sx = k.rsplit('|', 1)
        out[t['file']] = dict(race=r, sex=int(sx), how='голос', score=round(s, 3), margin=round(m, 3))
        if i % 50 == 0:
            print(i, len(todo), round(time.time() - t0), flush=True)
            np.savez(cache_p, **cache)
            json.dump(out, open(os.path.join(S, 'speakers.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    np.savez(cache_p, **cache)
    json.dump(out, open(os.path.join(S, 'speakers.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('готово', collections.Counter(v['how'] for v in out.values()), flush=True)


if __name__ == '__main__':
    main()

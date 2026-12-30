# -*- coding: utf-8 -*-
"""Та сама емоція, що в оригіналі? Розпізнавач emotion2vec+ (base) як мірило.

Для кожної репліки - розподіл емоцій (гнів, огида, страх, радість, спокій,
інше, смуток, подив) і вектор емоції (768) у:
  * англійському оригіналі;
  * нашому записі (тека пакета);
  * німецькому дубляжі - еталон: так іншою мовою емоцію передає живий актор.
Мірила: збіг головної емоції з оригіналом, косинусна схожість векторів, і те
саме для дубляжу. Наш запис гірший, ніж міг би бути, там, де дубляж з
оригіналом збігається, а ми - ні.

Модель: emotion2vec/emotion2vec_plus_base (FunASR, ліцензія FunASR - лише для
перевірки, у пакет не йде). Потрібне середовище з funasr (emoenv).

    python emotion.py <S> <пакет> [--sample N] [--tag v4]   # пише <S>/emotion[.tag].jsonl, продовжує
    python emotion.py <S> <пакет> --report [--tag v4]
    python emotion.py <S> - --orig-only --tag orig     # емоція кожного оригіналу
"""
import json, os, random, sys, time
import numpy as np

DE = r'C:\Program Files (x86)\Steam\steamapps\content\app_22320\depot_22322\Data Files'
LABELS = ['гнів', 'огида', 'страх', 'радість', 'спокій', 'інше', 'смуток', 'подив']
TAG = sys.argv[sys.argv.index('--tag') + 1] if '--tag' in sys.argv else ''
ORIG_ONLY = '--orig-only' in sys.argv     # лише оригінали: які репліки мають звучати гнівно, сумно...



def out_path(S):
    return os.path.join(S, 'emotion%s.jsonl' % ('.' + TAG if TAG else ''))


def decode(p):
    import miniaudio
    d = miniaudio.decode(open(p, 'rb').read(), output_format=miniaudio.SampleFormat.FLOAT32,
                         nchannels=1, sample_rate=16000)
    return np.asarray(d.samples, dtype=np.float32)


def de_index():
    idx = {}
    root = os.path.join(DE, 'Sound')
    for r, _, fs in os.walk(root):
        for fn in fs:
            idx[os.path.relpath(os.path.join(r, fn), DE).replace('\\', '/').lower()] = os.path.join(r, fn)
    return idx


def run(S, pack, n):
    from funasr import AutoModel
    m = AutoModel(model='emotion2vec/emotion2vec_plus_base', hub='hf', disable_update=True, log_level='ERROR')
    T = [t for t in json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
         if t.get('orig') and (ORIG_ONLY or os.path.isfile(os.path.join(pack, t['file'])))]
    if ORIG_ONLY:
        seen = set(); T = [t for t in T if not (t['orig'] in seen or seen.add(t['orig']))]
    random.seed(7)
    if n:
        T = random.sample(T, min(n, len(T)))
    op = out_path(S)
    done = set()
    if os.path.exists(op):
        done = {json.loads(l)['file'] for l in open(op, encoding='utf-8')}
    de = de_index()
    f = open(op, 'a', encoding='utf-8'); t0 = time.time(); k = 0

    def emo(p):
        x = decode(p)
        if len(x) < 1600:
            return None
        r = m.generate(x, granularity='utterance', extract_embedding=True, disable_pbar=True)[0]
        return [round(float(s), 4) for s in r['scores'][:8]], np.asarray(r['feats'], dtype=np.float32)

    for t in T:
        if t['file'] in done:
            continue
        rec = {'file': t['file'], 'voice': t.get('voice', ''), 'dial': t.get('dial', ''), 'en': t['en']}
        vecs = {}
        base = t['file'][:-6] + '.mp3' if t['file'].endswith('_f.mp3') else t['file']
        srcs = (('orig', t['orig']),) if ORIG_ONLY else (('orig', t['orig']), ('ours', os.path.join(pack, t['file'])), ('de', de.get(base)))
        for key, p in srcs:
            if not p or not os.path.isfile(p):
                continue
            try:
                e = emo(p)
            except Exception:                                # noqa: BLE001
                e = None
            if e:
                rec[key] = e[0]; vecs[key] = e[1]
        for key in ('ours', 'de'):
            if key in vecs and 'orig' in vecs:
                a, b = vecs['orig'], vecs[key]
                rec['cos_' + key] = round(float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9)), 4)
        f.write(json.dumps(rec, ensure_ascii=False) + '\n'); f.flush(); k += 1
        if k % 50 == 0:
            print('%d/%d %.2f с/репліку' % (k, len(T) - len(done), (time.time() - t0) / k), flush=True)
    print('готово', k, flush=True)


def report(S):
    R = [json.loads(l) for l in open(out_path(S), encoding='utf-8')]
    R = [r for r in R if 'orig' in r and 'ours' in r]
    top = lambda s: int(np.argmax(s))
    def agree(key):
        rr = [r for r in R if key in r]
        return np.mean([top(r[key]) == top(r['orig']) for r in rr]) if rr else float('nan'), len(rr)
    a_u, n_u = agree('ours'); a_d, n_d = agree('de')
    print('реплік: %d' % len(R))
    print('головна емоція як в оригіналі: наш запис %.0f%%, німецький дубляж %.0f%% (%d)' % (100 * a_u, 100 * a_d, n_d))
    cu = [r['cos_ours'] for r in R if 'cos_ours' in r]; cd = [r['cos_de'] for r in R if 'cos_de' in r]
    print('схожість вектора емоції з оригіналом: наш %.3f, дубляж %.3f (медіана)' % (np.median(cu), np.median(cd)))
    # розподіл головних емоцій
    for key in ('orig', 'ours', 'de'):
        c = np.bincount([top(r[key]) for r in R if key in r], minlength=8)
        print('  %-5s ' % key + '  '.join('%s %d' % (LABELS[i], c[i]) for i in range(8) if c[i]))
    # де дубляж збігся з оригіналом, а ми ні
    miss = [r for r in R if 'de' in r and top(r['de']) == top(r['orig']) and top(r['ours']) != top(r['orig'])]
    print('ми розходимося там, де дубляж збігся: %d' % len(miss))
    pairs = {}
    for r in miss:
        k = (LABELS[top(r['orig'])], LABELS[top(r['ours'])]); pairs[k] = pairs.get(k, 0) + 1
    for k, v in sorted(pairs.items(), key=lambda x: -x[1])[:10]:
        print('  оригінал %-8s -> наш %-8s %d' % (k[0], k[1], v))
    miss.sort(key=lambda r: r.get('cos_ours', 1))
    with open(out_path(S)[:-6] + '_miss.txt', 'w', encoding='utf-8') as f:
        for r in miss:
            f.write('%s\t%s -> %s\t%s\n' % (r['file'], LABELS[top(r['orig'])], LABELS[top(r['ours'])], r['en']))


if __name__ == '__main__':
    S, pack = sys.argv[1], sys.argv[2]
    if '--report' in sys.argv:
        report(S)
    else:
        n = int(sys.argv[sys.argv.index('--sample') + 1]) if '--sample' in sys.argv else 0
        run(S, pack, n)

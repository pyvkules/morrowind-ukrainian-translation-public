# -*- coding: utf-8 -*-
"""Чи наш запис відповідає оригіналу в усьому, крім голосу актора.

Переслуховувати 9 тисяч файлів не треба: кожен наш запис міряємо тією самою
функцією, що й англійський оригінал (vtable_build.measure), і дивимося,
наскільки він від оригіналу відходить. Межу допуску не вигадуємо: у таблиці
вже є ті самі заміри німецького й французького дубляжів, тобто того, як
відходять від оригіналу живі професійні актори. Ознака нашого запису
підозріла, коли відхилення виходить за межі, у які вкладаються 97% реплік
обох дубляжів.

Ознаки (усе, що від тембру не залежить):
  * темп      - довжина мовлення без пауз проти оригіналу (лог-відношення);
  * паузи     - скільки пауз усередині фрази і їхня сумарна довжина;
  * краї      - тиша на початку й у кінці;
  * гучність  - середня гучність, різниця в дБ;
  * висота    - зсув медіани в півтонах (ловить чужу стать чи вік);
  * жвавість  - діапазон висоти в півтонах (монотонне чи перегране);
  * кінець    - нахил висоти наприкінці фрази (питання вгору, твердження вниз);
  * озвученість, яскравість, придих - частка голосу, центроїд, аперіодичність.
І дві абсолютні перевірки, бо дубляжі тут не мірило:
  * зміст     - український Whisper проти нашого тексту (CER): пропущене,
                зайве, перекручене слово;
  * чистота   - SQUIM MOS нижче 3 і гірше за оригінал на 0.5 (металевий
                призвук, шипіння, хрип).

Проходи (кожен пише по рядку на файл і продовжує після перезапуску):
    python conform.py measure <S> <pack>     # швидко, усі ядра
    python conform.py asr <S> <pack>         # повільно: Whisper + SQUIM
    python conform.py report <S> <pack>      # звіт і список на прослуховування
    ... --tag v2                             # інша версія пакета: свої файли
                                             # conform_m.v2.jsonl, звіт .v2

<S> - тека з voice_table.json (research/voice/data), <pack> - тека пакета
з sound/vo/... Звіт: <S>/conform_report.csv (найгірші зверху) і
<S>/conform_listen.txt - що справді варто послухати, плюс 40 випадкових
«чистих» файлів, щоб перевірити саме мірило.
"""
import csv, json, math, os, random, sys, time, warnings
from multiprocessing import Pool
warnings.filterwarnings('ignore')
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TAG = sys.argv[sys.argv.index('--tag') + 1] if '--tag' in sys.argv else ''


def tagged(name):
    """conform_m.jsonl -> conform_m.v2.jsonl для --tag v2."""
    if not TAG:
        return name
    base, ext = os.path.splitext(name)
    return '%s.%s%s' % (base, TAG, ext)


CER_MAX = 0.25        # частка помилок розпізнавання, вище - зміст не той
MOS_MIN, MOS_GAP = 3.0, 0.5
QUANT = 0.985         # межі дубляжів: від 1.5-го до 98.5-го процентиля


def feats(m, en):
    """Відхилення запису m від оригіналу en - по ознаці на ключ."""
    o = {}
    def has(*k): return all(m.get(x) is not None and en.get(x) is not None for x in k)
    if has('speech') and m['speech'] > 0.05 and en['speech'] > 0.05:
        o['темп'] = math.log(m['speech'] / en['speech'])
    if has('pauses'): o['паузи'] = m['pauses'] - en['pauses']
    if has('pause_total'): o['паузи_с'] = m['pause_total'] - en['pause_total']
    if has('lead'): o['початок_с'] = m['lead'] - en['lead']
    if has('tail'): o['кінець_с'] = m['tail'] - en['tail']
    if has('rms'): o['гучність_дБ'] = m['rms'] - en['rms']
    if has('f0') and m['f0'] > 0 and en['f0'] > 0: o['висота_пт'] = 12 * math.log2(m['f0'] / en['f0'])
    if has('rng'): o['жвавість_пт'] = m['rng'] - en['rng']
    if has('end_slope'): o['кінець_пт/с'] = m['end_slope'] - en['end_slope']
    if has('voiced'): o['озвученість'] = m['voiced'] - en['voiced']
    if has('cent') and m['cent'] > 0 and en['cent'] > 0: o['яскравість'] = math.log(m['cent'] / en['cent'])
    if has('aper'): o['придих'] = m['aper'] - en['aper']
    return o


def bounds(T):
    """Межі кожної ознаки з німецького й французького дубляжів."""
    vals = {}
    for t in T:
        for k in ('m_de', 'm_fr'):
            if t.get(k) and t.get('m'):
                for f, v in feats(t[k], t['m']).items():
                    vals.setdefault(f, []).append(v)
    return {f: (float(np.percentile(v, 100 * (1 - QUANT))), float(np.percentile(v, 100 * QUANT)), len(v))
            for f, v in vals.items()}


def _measure(item):
    key, path = item
    from vtable_build import measure
    try:
        return key, measure(path)
    except Exception as ex:
        return key, {'error': str(ex)}


def load_jsonl(p):
    out = {}
    if os.path.exists(p):
        for l in open(p, encoding='utf-8'):
            r = json.loads(l); out[r['file']] = r
    return out


def table(S):
    return [t for t in json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8')) if t.get('m')]


def cmd_measure(S, pack):
    op = os.path.join(S, tagged('conform_m.jsonl'))
    done = load_jsonl(op)
    todo = [(t['file'], os.path.join(pack, t['file'])) for t in table(S)
            if t['file'] not in done and os.path.isfile(os.path.join(pack, t['file']))]
    print('заміряти: %d (уже %d)' % (len(todo), len(done)), flush=True)
    f = open(op, 'a', encoding='utf-8'); t0 = time.time()
    with Pool(max(1, (os.cpu_count() or 4) - 2)) as p:
        for k, (key, m) in enumerate(p.imap_unordered(_measure, todo, chunksize=8), 1):
            f.write(json.dumps(dict(file=key, m=m)) + '\n'); f.flush()
            if k % 200 == 0:
                print('%d/%d %.3f с/файл' % (k, len(todo), (time.time() - t0) / k), flush=True)
    print('заміри готові', flush=True)


def cmd_asr(S, pack):
    import miniaudio, torch, torchaudio
    from faster_whisper import WhisperModel
    from vqc import cer
    torch.set_grad_enabled(False)
    asr = WhisperModel('large-v3-turbo', device='cpu', compute_type='int8', cpu_threads=8)
    sq = torchaudio.pipelines.SQUIM_OBJECTIVE.get_model()
    op = os.path.join(S, 'conform_asr.jsonl')
    done = load_jsonl(op)
    T = [t for t in table(S) if t['file'] not in done and os.path.isfile(os.path.join(pack, t['file']))]
    # спершу ті, що звучать найчастіше: їх гравець почує першими
    T.sort(key=lambda t: -t.get('uses', 1))
    f = open(op, 'a', encoding='utf-8'); t0 = time.time()
    for k, t in enumerate(T, 1):
        p = os.path.join(pack, t['file'])
        d = miniaudio.decode(open(p, 'rb').read(), output_format=miniaudio.SampleFormat.FLOAT32,
                             nchannels=1, sample_rate=16000)
        x = np.asarray(d.samples, dtype=np.float32)
        segs, _ = asr.transcribe(x, language='uk', beam_size=1, vad_filter=False)
        hyp = ' '.join(s.text for s in segs).strip()
        mos = float(sq(torch.from_numpy(x).unsqueeze(0))[1]) if len(x) > 1600 else None
        f.write(json.dumps(dict(file=t['file'], hyp=hyp, cer=round(cer(t['uk'], hyp), 3),
                                mos=round(mos, 2) if mos is not None else None), ensure_ascii=False) + '\n')
        f.flush()
        if k % 50 == 0:
            print('%d/%d %.2f с/файл' % (k, len(T), (time.time() - t0) / k), flush=True)
    print('розпізнавання готове', flush=True)


def cmd_report(S, pack):
    T = table(S)
    B = bounds(T)
    M = load_jsonl(os.path.join(S, tagged('conform_m.jsonl')))
    A = load_jsonl(os.path.join(S, 'conform_asr.jsonl'))
    O = load_jsonl(os.path.join(S, 'orig_measure.jsonl'))
    E = load_jsonl(os.path.join(S, 'orig_asr.jsonl'))
    # вигуки без слів у пакеті - оригінальний запис, їх не міряємо
    from nonverbal import Nonverbal
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    corpus = [x['text'] for x in json.load(open(os.path.join(root, 'tools', 'corpus.json'), encoding='utf-8'))
              if x['type'] != 'voice']
    nv = Nonverbal(corpus)
    nonverbal = {t['file'] for t in T if nv(t['en'])}
    rows, reasons_n = [], {}
    for t in T:
        m = M.get(t['file'], {}).get('m')
        if not m or 'error' in m:
            continue
        bad = []
        if t['file'] not in nonverbal:
            for f, v in feats(m, t['m']).items():
                lo, hi, _ = B.get(f, (-1e9, 1e9, 0))
                if v < lo or v > hi:
                    span = (hi - lo) or 1
                    bad.append((f, round(v, 2), round(max(lo - v, v - hi) / span, 2)))
        a = A.get(t['file'])
        if a and t['file'] not in nonverbal:
            cer_en = E.get(t['file'], {}).get('cer_en')
            if a['cer'] > CER_MAX and (cer_en is None or cer_en <= CER_MAX):
                bad.append(('зміст', a['cer'], round(a['cer'], 2)))
            mos_o = O.get(t['file'], {}).get('mos')
            if a.get('mos') is not None and a['mos'] < MOS_MIN and (mos_o is None or a['mos'] < mos_o - MOS_GAP):
                bad.append(('чистота', a['mos'], round((MOS_MIN - a['mos']), 2)))
        score = sum(b[2] for b in bad) + 2 * sum(1 for b in bad if b[0] in ('зміст', 'чистота'))
        for b in bad:
            reasons_n[b[0]] = reasons_n.get(b[0], 0) + 1
        rows.append(dict(file=t['file'], voice=t.get('voice', ''), uses=t.get('uses', 1), score=round(score, 2),
                         reasons='; '.join('%s %s' % (b[0], b[1]) for b in bad), en=t['en'], uk=t['uk'],
                         heard=(a or {}).get('hyp', '')))
    rows.sort(key=lambda r: (-r['score'], -r['uses']))
    with open(os.path.join(S, tagged('conform_report.csv')), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=';')
        w.writeheader(); w.writerows(rows)
    flagged = [r for r in rows if r['score'] > 0]
    serious = [r for r in flagged if r['score'] >= 1 or 'зміст' in r['reasons'] or 'чистота' in r['reasons']]
    clean = [r for r in rows if r['score'] == 0]
    random.seed(1)
    with open(os.path.join(S, tagged('conform_listen.txt')), 'w', encoding='utf-8') as f:
        f.write('# найгірші: виходять за межі дубляжів найдалі або не той зміст/чистота\n')
        for r in serious[:300]:
            f.write('%s\t%s\t%s\n' % (os.path.join(pack, r['file']), r['reasons'], r['uk']))
        f.write('\n# контроль мірила: випадкові «чисті» файли - мають звучати добре\n')
        for r in random.sample(clean, min(40, len(clean))):
            f.write('%s\t-\t%s\n' % (os.path.join(pack, r['file']), r['uk']))
    print('межі з дубляжів (%d реплік):' % max(b[2] for b in B.values()))
    for f_, (lo, hi, n) in sorted(B.items()):
        print('  %-14s %+.2f .. %+.2f' % (f_, lo, hi))
    print('перевірено %d, без зауважень %d (%.1f%%), з зауваженнями %d, серйозних %d'
          % (len(rows), len(clean), 100.0 * len(clean) / max(len(rows), 1), len(flagged), len(serious)))
    print('розпізнано Whisper-ом: %d з %d' % (len(A), len(rows)))
    for k, v in sorted(reasons_n.items(), key=lambda x: -x[1]):
        print('  %-14s %d' % (k, v))


if __name__ == '__main__':
    cmd, S, pack = sys.argv[1], sys.argv[2], sys.argv[3]
    {'measure': cmd_measure, 'asr': cmd_asr, 'report': cmd_report}[cmd](S, pack)

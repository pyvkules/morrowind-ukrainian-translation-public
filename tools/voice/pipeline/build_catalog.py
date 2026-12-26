# -*- coding: utf-8 -*-
"""Перелік усіх озвучених реплік з усім, що про них відомо, для відгуків.

Зводить в один рядок на файл:
  * що каже гра: плагін, тип репліки, NPC, клас, фракція, раса й стать з
    умов INFO, англійський і український текст, текст з наголосами;
  * заміри оригіналу (orig_measure.py): тривалість, гучність, висота,
    хрипкість, яскравість, чистота SQUIM, що чує англійський Whisper;
  * расу й стать за голосом оригіналу: три найближчі групи раса|стать за
    вектором голосу, стать окремо лінійною моделлю; і чи збігається це з
    умовами гри. Для реплік з умовами центр групи рахується без самої
    репліки, тож збіг - чесна оцінка;
  * що пішло в генерацію: раса й стать, звідки вони, вигук чи ні,
    емоційний зсув;
  * що вийшло (gen_all, qc_all, fix_flagged): тривалість, чистота,
    розбірливість, що почув Whisper, чи підозрілий, чи перегенеровано;
  * порожні стовпці «оцінка» й «коментар» для того, хто слухає.

Пише <dest>/репліки.csv (UTF-8 з BOM, роздільник «;», відкривається в
Excel) і <dest>/репліки.jsonl.

    python build_catalog.py <S> <тека пакета> <dest>
"""
import collections, csv, glob, json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
VANILLA = {'Morrowind.esm', 'Tribunal.esm', 'Bloodmoon.esm'}
RACE_UK = {'Argonian': 'аргоніанин', 'Breton': 'бретонець', 'Dark Elf': 'данмер', 'High Elf': 'альтмер',
           'Imperial': 'імперець', 'Khajiit': 'каджит', 'Nord': 'норд', 'Orc': 'орк', 'Redguard': 'редгард',
           'Wood Elf': 'босмер'}


def jl(p):
    return {r['file']: r for r in (json.loads(l) for l in open(p, encoding='utf-8'))} if os.path.exists(p) else {}


def jl_glob(pat):
    out = {}
    for p in glob.glob(pat):
        out.update(jl(p))
    return out


def rs(race, sex):
    if not race or sex not in (0, 1):
        return ''
    return '%s %s' % (RACE_UK.get(race, race), 'ч' if sex == 0 else 'ж')


def main():
    S, pack, dest = sys.argv[1:4]
    os.makedirs(dest, exist_ok=True)
    from nonverbal import Nonverbal
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    meas, asr = jl(os.path.join(S, 'orig_measure.jsonl')), jl(os.path.join(S, 'orig_asr.jsonl'))
    spk = json.load(open(os.path.join(S, 'speakers.json'), encoding='utf-8'))
    gen = {k.lower(): v for k, v in jl_glob(os.path.join(pack, 'log.*.jsonl')).items()}
    qc = {k.lower(): v for k, v in jl(os.path.join(pack, 'qc.jsonl')).items()}
    fix = {k.lower(): v for k, v in jl(os.path.join(pack, 'fix.jsonl')).items()}
    corpus = [x['text'] for x in json.load(open(os.path.join(ROOT, 'tools', 'corpus.json'), encoding='utf-8'))
              if x['type'] != 'voice']
    nv = Nonverbal(corpus)

    # --- раса й стать за голосом: центри груп з ванільних реплік з умовами
    E = dict(np.load(os.path.join(S, 'spk_emb.npz')))
    unit = {k: v / np.linalg.norm(v) for k, v in E.items()}
    sums, cnt, members = collections.defaultdict(lambda: 0), collections.Counter(), {}
    for t in T:
        if t['plugin'] in VANILLA and t['race'] and t['sex'] in (0, 1) and t['file'] in unit:
            g = '%s|%d' % (t['race'], t['sex'])
            sums[g] = sums[g] + unit[t['file']]; cnt[g] += 1; members[t['file']] = g
    keys = sorted(sums)
    # стать: гребенева регресія на векторі й log висоти
    def feat(f):
        f0 = (meas.get(f) or {}).get('f0') or 150.0
        return np.concatenate([unit[f], [np.log(f0 / 150.0), 1.0]])
    tr = [f for f in members if (meas.get(f) or {}).get('f0')]
    X = np.stack([feat(f) for f in tr]); y = np.array([1.0 if members[f].endswith('|1') else -1.0 for f in tr])
    W = np.linalg.solve(X.T @ X + np.eye(X.shape[1]), X.T @ y)

    def classify(f):
        e = unit[f]; own = members.get(f)
        sc = []
        for g in keys:
            c = sums[g] - (e if g == own else 0)       # без самої репліки
            sc.append(float(c @ e / (np.linalg.norm(c) + 1e-9)))
        sc = np.array(sc); z = float(feat(f) @ W)
        sex = int(z > 0)
        o = [i for i in np.argsort(-sc)]
        same = [i for i in o if keys[i].endswith('|%d' % sex)]
        return keys[same[0]], [(keys[i], round(sc[i], 3)) for i in o[:3]], round(1 / (1 + np.exp(-2 * z)), 3)

    rows, agree = [], collections.Counter()
    for i, t in enumerate(T, 1):
        f = t['file']; m = meas.get(f, {}); a = asr.get(f, {})
        r = collections.OrderedDict()
        r['№'] = i; r['файл'] = f; r['плагін'] = t['plugin']; r['тип'] = t['dial']
        r['NPC'] = t.get('npc') or ''; r['клас'] = t.get('cls') or ''; r['фракція'] = t.get('fac') or ''
        r['англійською'] = t['en']; r['українською'] = t['uk']; r['з наголосами'] = t.get('spoken') or ''
        r['раса/стать з умов гри'] = rs(t['race'], t['sex'])
        if f in unit:
            g, top, psex = classify(f)
            r['раса/стать за голосом'] = rs(*g.rsplit('|', 1)[:1], int(g[-1]))
            r['ймовірність жінки'] = psex
            r['три найближчі'] = ', '.join('%s %.2f' % (rs(k.rsplit('|', 1)[0], int(k[-1])), s) for k, s in top)
            if t['race'] and t['sex'] in (0, 1):
                ok_r = g.rsplit('|', 1)[0] == t['race']; ok_s = int(g[-1]) == t['sex']
                r['збіг з умовами'] = 'так' if ok_r and ok_s else ('стать так, раса ні' if ok_s else 'ні')
                agree[r['збіг з умовами']] += 1
            else:
                r['збіг з умовами'] = 'умов нема'
        else:
            r['раса/стать за голосом'] = r['ймовірність жінки'] = r['три найближчі'] = ''; r['збіг з умовами'] = ''
        vnv = nv(t['en'])
        if t['race'] and t['sex'] in (0, 1):
            src, race, sex = 'умови гри', t['race'], t['sex']
        else:
            s = spk.get(f) or {}
            src, race, sex = s.get('how', ''), s.get('race'), s.get('sex')
        r['вигук (лишається оригінал)'] = 'так' if vnv else ''
        r['голос генерації'] = '' if vnv else rs(race, sex)
        r['звідки голос'] = '' if vnv else src
        r['емоція, півтони'] = round(t['emo'], 1) if t.get('emo') is not None else ''
        for k, name in (('dur', 'ориг: тривалість'), ('speech', 'ориг: мовлення, с'), ('rms_db', 'ориг: гучність, дБ'),
                        ('f0', 'ориг: висота, Гц'), ('f0_rng', 'ориг: діапазон, півтони'), ('hnr', 'ориг: HNR, дБ'),
                        ('cent', 'ориг: яскравість, Гц'), ('mos', 'ориг: чистота'), ('stoi', 'ориг: розбірливість STOI')):
            r[name] = m.get(k, '')
        r['ориг: чує Whisper'] = a.get('hyp_en', ''); r['ориг: помилки'] = a.get('cer_en', '')
        gk = f.lower(); gg, q, fx = gen.get(gk, {}), qc.get(gk, {}), fix.get(gk, {})
        q = dict(q, **{k: v for k, v in fx.items() if k in ('mos', 'cer', 'hyp')}) if fx else q
        r['наш: тривалість'] = gg.get('dur', ''); r['наш: чистота'] = q.get('mos', '')
        r['наш: помилки'] = q.get('cer', ''); r['наш: чує Whisper'] = q.get('hyp', '')
        if q:
            from qc_all import suspicious
            r['наш: підозрілий'] = 'так' if suspicious(dict(q, mos_orig=m.get('mos', 9), cer_orig=q.get('cer_orig', 0))) else ''
        else:
            r['наш: підозрілий'] = ''
        r['перегенеровано (α β)'] = '%s %s' % (fx['a'], fx['b']) if fx else ''
        r['оцінка 1-5'] = ''; r['коментар'] = ''
        rows.append(r)
    with open(os.path.join(dest, 'репліки.csv'), 'w', encoding='utf-8-sig', newline='') as fo:
        w = csv.DictWriter(fo, fieldnames=list(rows[0]), delimiter=';'); w.writeheader(); w.writerows(rows)
    with open(os.path.join(dest, 'репліки.jsonl'), 'w', encoding='utf-8') as fo:
        for r in rows: fo.write(json.dumps(r, ensure_ascii=False) + '\n')
    print('рядків', len(rows), '; заміряно оригіналів', len(meas), '; збіг з умовами гри', dict(agree))


if __name__ == '__main__':
    main()

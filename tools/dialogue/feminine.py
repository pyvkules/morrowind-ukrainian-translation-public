# -*- coding: utf-8 -*-
"""Жіночий варіант репліки, звернутої до героя в чоловічому роді.

Англійська не розрізняє «you did» для героя й героїні, українська -
«ти зробив» / «ти зробила». Переклад писався в чоловічому роді, і
гравчиня чула про себе «ти готовий», «ти знайшов» тисячі разів.

Тут лише мова: за правилами перетворюємо форми, що узгоджуються з «ти».
Сам крок збірки (patch_gender.py) додає жіночу копію репліки з умовою
«PC Sex = жінка» перед чоловічою.

Що змінюємо (лише в межах речення після «ти», через прислівники й
частки на кшталт «вже», «не», «справді»):
  * минулий час: зробив -> зробила, повернувся -> повернулася, пішов ->
    пішла, міг -> могла, приніс -> принесла, втік -> втекла;
  * однорідні дієслова минулого часу далі в тому самому реченні: «ти
    прийшов і побачив» -> «прийшла і побачила»;
  * прикметник-присудок: готовий -> готова, певен -> певна, сам -> сама.
Орудний одразу після «був» / «став» теж: «був сильним» -> «була сильною»,
«не був тим» -> «не була тією». Чого не чіпаємо: «ти мій друг» (іменник не
змінити правилом), орудний після інфінітива («бути обережнішим»), речення
без «ти». Пропущене краще за
перекручене: чоловіча форма лишається, як і досі.

    py feminine.py <текст>       - показати перетворення
"""
import os
import re
import sys

W = "[а-яіїєґА-ЯІЇЄҐ'’\u0301]"
# що може стояти між «ти» й дієсловом/прикметником
FILLER = set('''вже ще не й і таки щойно справді же ж теж також колись нарешті навіть
напевно мабуть точно справді досі ніколи завжди дійсно цього то так тоді тут там
сьогодні вчора вже-таки ледве майже знову ж-таки вочевидь певно звісно звичайно щоправда
власне здається видно бачу кажуть напевне либонь певне'''.split())
NOT_ADJ = set('мій твій свій наш ваш цей той який котрий чий їхній його її один сам-один злодій геній лиходій чародій водій самий'.split())
IRREG = {
    'міг': 'могла', 'зміг': 'змогла', 'допоміг': 'допомогла', 'переміг': 'перемогла', 'зберіг': 'зберегла',
    'приніс': 'принесла', 'ніс': 'несла', 'відніс': 'віднесла', 'заніс': 'занесла', 'виніс': 'винесла', 'доніс': 'донесла',
    'привіз': 'привезла', 'віз': 'везла', 'вивіз': 'вивезла',
    'біг': 'бігла', 'втік': 'втекла', 'утік': 'утекла', 'ліг': 'лягла', 'ріс': 'росла', 'виріс': 'виросла',
    'вмер': 'вмерла', 'помер': 'померла', 'умер': 'умерла', 'запер': 'заперла', 'відпер': 'відперла', 'стер': 'стерла',
    'пік': 'пекла', 'спік': 'спекла', 'ліз': 'лізла', 'вліз': 'влізла', 'зліз': 'злізла', 'мерз': 'мерзла', 'замерз': 'замерзла',
    'змерз': 'змерзла', 'затяг': 'затягла', 'досяг': 'досягла', 'сік': 'сікла', 'посік': 'посікла',
}
# Дієслова з трьох літер: загальне правило їх оминає, щоб не зачепити іменники.
SHORT_PAST = {'був': 'була', 'мав': 'мала', 'дав': 'дала', 'чув': 'чула', 'жив': 'жила', 'пив': 'пила',
              'бив': 'била', 'шив': 'шила', 'мив': 'мила', 'лив': 'лила', 'рив': 'рила', 'вив': 'вила'}
# Орудний після «був» / «став»: «був сильним» -> «була сильною», «не був тим» -> «тією».
BE = {'був', 'бував', 'став', 'ставав', 'зробився', 'виявився', 'здався'}
INSTR_PRON = {'тим': 'тією', 'одним': 'однією', 'самим': 'самою', 'таким': 'такою', 'іншим': 'іншою'}
NOT_INSTR = set('ним цим всім усім своїм моїм твоїм нашим вашим їхнім ним-от'.split())


def instr_fem(w):
    """Орудний прикметника чоловічого роду -> жіночого або None."""
    lw = w.lower().replace('\u0301', '')
    if lw in INSTR_PRON:
        return keep_case(w, INSTR_PRON[lw])
    if lw in NOT_INSTR or len(lw) < 5:
        return None
    if re.search(r'[^аеиіоуяюєї]ним$|[^н]им$', lw) and not lw.endswith('ім'):
        return keep_case(w, lw[:-2] + 'ою')            # сильним -> сильною, першим -> першою
    if re.search(r'[нж]ім$|[шщч]им$', lw):
        return keep_case(w, lw[:-2] + 'ьою' if lw.endswith('нім') else lw[:-2] + 'ою')   # останнім -> останньою
    return None


CONS_PAST = set('''зник виник проник звик призвик замовк змовк промок змок засох висох згас погас
згас застиг зачах'''.split())
SHORT = {'певен': 'певна', 'повинен': 'повинна', 'винен': 'винна', 'згоден': 'згодна', 'потрібен': 'потрібна',
         'здатен': 'здатна', 'годен': 'годна', 'вартий': 'варта', 'радий': 'рада', 'сам': 'сама', 'живий': 'жива',
         'ладен': 'ладна', 'повен': 'повна', 'вільний': 'вільна', 'дурний': 'дурна'}


def keep_case(src, new):
    return new[0].upper() + new[1:] if src[:1].isupper() else new


def past_fem(w):
    """Жіноча форма дієслова минулого часу або None, якщо це не воно."""
    lw = w.lower().replace('\u0301', '')
    refl = lw.endswith('ся') and len(lw) > 4
    core = lw[:-2] if refl else lw
    out = None
    if core in IRREG:
        out = IRREG[core]
    elif core in SHORT_PAST:
        out = SHORT_PAST[core]
    elif re.search(r'(?:[зп]?і|й)шов$', core) or core.endswith('ішов'):
        out = core[:-2] + 'ла'                              # пішов -> пішла, знайшов -> знайшла
    elif core in CONS_PAST:
        out = core + 'ла'                                   # зник -> зникла, замовк -> замовкла
    elif re.search(r'(?:ців|ків|ніїв|ріїв)$', core):
        out = None                                          # чужоземців, дрейків - іменники
    elif re.search(r'.повів$', core):
        out = core[:-1] + 'ла'                              # розповів, відповів -> розповіла (від -повісти)
    elif re.search(r'(?:вів|брів|плів|гріб)$', core):
        out = core[:-2] + ('ела' if not core.endswith('гріб') else 'ебла')  # довів -> довела
    elif re.search(r"[аяиіуєї]в$", core) and len(core) >= 4:
        out = core[:-1] + 'ла'                              # зробив -> зробила, знав -> знала
    if out is None:
        return None
    if refl:
        out += 'ся'
    return keep_case(w, out)


def adj_fem(w):
    lw = w.lower().replace('\u0301', '')
    if lw in NOT_ADJ:
        return None
    if lw in SHORT:
        return keep_case(w, SHORT[lw])
    if re.search(r'[^і]ий$', lw) and len(lw) >= 5:
        return keep_case(w, lw[:-2] + 'а')
    if lw.endswith('ій') and len(lw) >= 5 and lw not in ('свій', 'твій', 'мій'):
        return keep_case(w, lw[:-2] + 'я')
    return None


TOK = re.compile(W + "+|[^а-яіїєґА-ЯІЇЄҐ'’\u0301]+")
END = re.compile(r'[.!?;:…«»“”"()\n]')


CONJ = set('і й та а але чи або'.split())
SKIP_MAX = 3
# слова, після яких дієслово вже може мати інший підмет
OTHER_SUBJ = set('''він вона воно вони ми ви хто що який яка яке які котрий котра чий чия де коли
якщо бо щоб як ніж поки доки'''.split())
PREP = set('в у на з із зі до від біля під над за при по про через коло'.split())
OBJ_PRON = set('мені тобі мене тебе йому їй їм його її їх нам вам нас вас собі себе'.split())
O_NOUNS = set('вино вікно сукно зерно срібло золото місто село небо слово тіло око дерево озеро болото залізо м\'ясо'.split())
TIME = set('минулого цього того тижня року місяця разу днями зранку ввечері вчора позавчора давно'.split())


_VERBS = None
VERBS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'past_verbs.txt')


def verbs():
    """Дієслова минулого часу, чия жіноча форма теж є в корпусі (past_verbs.txt)."""
    global _VERBS
    if _VERBS is None:
        try:
            _VERBS = {l.strip() for l in open(VERBS_PATH, encoding='utf-8') if l.strip() and not l.startswith('#')}
        except OSError:
            _VERBS = set()
    return _VERBS


def build_verbs(root):
    """Перебудувати past_verbs.txt з перекладу (tools/uk, книги)."""
    import collections, glob, json
    words = collections.Counter()
    for p in glob.glob(os.path.join(root, 'tools', 'uk', '*.json')) + [os.path.join(root, 'tools', 'books', 'uk_books.json')]:
        raw = open(p, 'rb').read()
        d = json.loads(raw.decode('utf-16') if raw[:2] in (b'\xff\xfe', b'\xfe\xff') else raw.decode('utf-8-sig'))
        for v in (d.values() if isinstance(d, dict) else []):
            if isinstance(v, str):
                words.update(re.findall(r"[а-яіїєґ'’]+", v.lower()))
    out = sorted(w for w in words if (lambda f: f and f.lower() in words)(past_fem(w)))
    head = [l for l in open(VERBS_PATH, encoding='utf-8').read().split('\n') if l.startswith('#')] if os.path.exists(VERBS_PATH) else []
    open(VERBS_PATH, 'w', encoding='utf-8').write('\n'.join(head) + '\n' + '\n'.join(out) + '\n')
    return len(out)


def skippable(lw, s, prev_w, after_prep):
    """Чи слово між підметом і дієсловом - обставина чи додаток, а не інше дієслово
    чи іменник-підмет. Пропущене слово далі не перевіряємо, тож тут суворо."""
    if lw in OTHER_SUBJ:
        return False
    if lw in OBJ_PRON or lw in PREP or lw in TIME:
        return True
    if after_prep:                                   # «на власні очі», «в Балморі»
        return True
    return lw.endswith('о') and len(lw) > 4 and s[:1].islower() and lw not in O_NOUNS   # спритно, особисто
NEXT_OK = set('''до на у в з із зі для що щоб як ніж від за про бо без при над під перед по й і та чи але
бути стати'''.split())


def _next_word(toks, k):
    """Наступне слово після позиції k і чи між ними є кінець речення."""
    for m in range(k + 1, len(toks)):
        if re.match(W, toks[m]):
            return toks[m], False
        if END.search(toks[m]) or (',' in toks[m] and m > k):
            if re.match(W, toks[k]) is None:
                continue                                # сам k - роздільник із комою
            return None, True
    return None, True


QUOTE = re.compile(r'("[^"]*"|“[^”]*”|«[^»]*»)')


def feminine(text, subject='ти'):
    """Як _feminine, але для «я» оминає пряму мову в лапках: у журналі
    «я» в цитаті - це співрозмовник, а не героїня."""
    if subject != 'я':
        return _feminine(text, subject)
    parts = QUOTE.split(text)
    out = [p if QUOTE.fullmatch(p) else (_feminine(p, subject) or p) for p in parts]
    res = ''.join(out)
    return res if res != text else None


def _feminine(text, subject='ти'):
    """Жіночий варіант тексту або None, якщо змінювати нічого.

    subject - займенник, з яким узгоджуємо форми: «ти» для реплік, звернутих
    до героя, «я» для журналу, який герой пише сам.
    """
    toks = TOK.findall(text)
    out = list(toks); changed = False
    i = 0
    while i < len(toks):
        if toks[i].lower() != subject:
            i += 1; continue
        j = i + 1; state = 'start'               # start -> verb -> conj -> verb ...
        skipped = 0; after_prep = 0
        while j < len(toks):
            s = toks[j]
            if not re.match(W, s):
                if END.search(s):
                    break
                if ',' in s and state == 'start':
                    nxt, _ = _next_word(toks, j)
                    prev = next((toks[m] for m in range(j - 1, i, -1) if re.match(W, toks[m])), '')
                    if not ((nxt and nxt.lower() in FILLER) or prev.lower() in FILLER):
                        break                           # «ти, Ведамі, ...» - звертання, далі не певні
                j += 1; continue
            lw = s.lower()
            prev_w = next((toks[m].lower() for m in range(j - 1, i, -1) if re.match(W, toks[m])), '')
            f = past_fem(s)
            if f and skipped and lw.replace('\u0301', '') not in verbs():
                f = None                            # після обставини - лише відоме дієслово
            if state in ('start', 'conj') and f:
                out[j] = f; changed = True; state = 'verb'
                if lw.replace('\u0301', '') in BE:
                    nxt_j = next((m for m in range(j + 1, len(toks)) if re.match(W, toks[m])), None)
                    between = ''.join(toks[j + 1:nxt_j]) if nxt_j else ''
                    if nxt_j and not END.search(between) and ',' not in between:
                        g = instr_fem(toks[nxt_j])
                        after, ended = _next_word(toks, nxt_j)
                        # лише сам прикметник-присудок: «став справжнім героєм» не чіпаємо
                        if g and (ended or (after and after.lower() in NEXT_OK)):
                            out[nxt_j] = g; j = nxt_j
            elif state in ('verb', 'obj') and lw in CONJ:
                state = 'conj'
            elif state == 'verb' or (state == 'obj' and not f):
                state = 'obj'                       # додатки: «знайшов меч у печері й віддав»
            elif state == 'start' and lw in FILLER:
                pass
            elif state == 'start' and skipped < SKIP_MAX and skippable(lw, s, prev_w, after_prep):
                # «я на власні очі бачив», «ти мені допоміг»: обставина між підметом і дієсловом
                skipped += 1
                after_prep = 2 if lw in PREP else max(0, after_prep - 1)
            elif state == 'start':
                a = adj_fem(s)
                if a:
                    nxt, ended = _next_word(toks, j)
                    if lw == 'такий' and nxt and adj_fem(nxt):
                        out[j] = a; changed = True; j += 1; continue
                    if ended or (nxt and (nxt.lower() in NEXT_OK or re.search(r'(ти|тися|тись)$', nxt.lower()))):
                        out[j] = a; changed = True
                break
            else:
                break
            j += 1
        i = j
    if not changed:
        return None
    res = ''.join(out)
    return res if res != text else None


# Кличний відмінок у звертанні до героя: у репліці NPC він звернений до
# співрозмовника, тобто до героя. Жіночі форми - ті, що вже усталені в
# перекладі (данмерка 45, каджитка 20, редгардка 21...). «Друже» лишаємо:
# так звертаються й до жінки. «Пане» у ванілі має окремі репліки з «madame».
VOC = {'чужинцю': 'чужинко', 'чужинче': 'чужинко', 'бретонцю': 'бретонко', 'імперцю': 'імперко',
       'данмере': 'данмерко', 'норде': 'нордко', 'редгардо': 'редгардко', 'редгарде': 'редгардко',
       'альтмере': 'альтмерко', 'босмере': 'босмерко', 'орку': 'оркине', 'аргоніанине': 'аргоніанко',
       'каджите': 'каджитко', 'громадянине': 'громадянко'}
# Звертання відокремлене: перед ним кома, тире чи початок речення, після -
# розділовий знак. «Віддай меч орку» (давальний) так не зачепиться.
VOC_RE = re.compile(r'(?:(?<=^)|(?<=[,!?.…—–\-:]\s)|(?<=[,!?.…—–\-:]))(@?)('
                    + '|'.join(sorted(VOC, key=len, reverse=True)) + r')(#?)(?=[,.!?…;:])', re.I)


def vocatives(text):
    """Жіночий кличний відмінок у звертаннях. Посилання на тему знімаємо:
    рушій шукав би тему за формою, якої не знає."""
    def one(m):
        w = m.group(2); new = keep_case(w, VOC[w.lower()])
        return new if (m.group(1) and m.group(3)) else m.group(1) + new + m.group(3)
    res = VOC_RE.sub(one, text)
    return res if res != text else None


def feminine_line(text):
    """Жіночий варіант репліки NPC: форми після «ти» й кличний відмінок."""
    t = text
    for _ in range(3):                                   # друге «ти» ловиться з другого проходу
        nx = feminine(t)
        if not nx or nx == t:
            break
        t = nx
    return vocatives(t) or (t if t != text else None)


if __name__ == '__main__':
    if '--verbs' in sys.argv:
        print('дієслів:', build_verbs(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
        sys.exit(0)
    print(feminine(' '.join(sys.argv[1:])))

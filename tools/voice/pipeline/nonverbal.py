# -*- coding: utf-8 -*-
"""Які репліки лишити оригінальними: вигуки без слів і ремарки.

Гарчання, стогін, кашель, «Arrgh!» звучать однаково будь-якою мовою, а синтез
їх лише псує: модель читає «Гарчить» як слово. Тому такий файл не генеруємо,
у грі лишається запис актора.

Рішення за англійським текстом, бо саме він описує звук:
  * ремарка в дужках чи зірочках: [Clears throat], *Pfbbbbbbbt*;
  * слово-ремарка: Growls, Grunt, Sniff, Sigh...;
  * вигук: звукові сполуки (gh, rr, mph, hh, потрійна голосна) у слові, якого
    майже нема в інших репліках, або загальновживаний вигук (Ha, Ugh, Oh).
Слова, яких нема у звичайній мові, але які щось значать (fetcher, n'wah,
muthsera), не мають звукових сполук і лишаються для синтезу.
"""
import collections, re

STAGE = set('''growl growls growling grunt grunts groan groans cough coughs sniff sniffs sigh sighs gasp gasps
moan moans hiss hisses whine whines scream screams snort snorts snorting whistle whistles whistling hum hums
humming purr purrs grumble grumbles grumbling yawn yawns wide clears clear clearing throat roar roars cackling
cackle deranged frightened yelp laugh laughs laughing chuckle chuckles giggle sob sobs'''.split())
INTERJ = set('''ha hah haha ah aah ahh oh ohh ugh ow oof ooph oomph umph hmm hmmm hm humm hmph humph hmmph huh uh eek
eeek ack agh argh arrgh aagh egh oops grr grrr grrrr ungh unngh hungh oomph aiee aieee pah gah nyah meow hur umm
unh ohm oumh aheum ahum ahhh hmmmm'''.split())
SOUND = re.compile(r"gh|rr|mph|mpf|hh|ww|sss|([a-z])\1\1|^h?[aeiou]+[hrnmk]*$|^[hm]+$|^r+a+r+|ngh|kh$")
WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")


class Nonverbal:
    def __init__(self, corpus):
        """corpus: звичайні тексти гри без озвучених реплік (теми, привітання,
        журнал), щоб частота слова не рахувала самі вигуки."""
        self.freq = collections.Counter(w.lower() for t in corpus for w in WORD.findall(t))

    def part(self, p):
        if p in INTERJ:
            return True
        if self.freq[p] >= 3:
            return False
        # або звукова сполука, або слово, якого нема в текстах гри, з самих
        # голосних і «гарчальних» приголосних: Unulph, Guhuhouh
        return bool(SOUND.search(p)) or (self.freq[p] == 0 and set(p) <= set('aeiouyhgrnmlpkw'))

    def token(self, w):
        lw = w.lower().strip("'-")
        if lw in STAGE or lw in INTERJ:
            return True
        parts = [p for p in lw.split('-') if p]
        return bool(parts) and all(self.part(p) for p in parts)

    def __call__(self, en):
        s = en.strip()
        if re.fullmatch(r"[\[*(].*[\])*][.!?]*", s):
            return True
        toks = WORD.findall(s)
        return bool(toks) and all(self.token(w) for w in toks)

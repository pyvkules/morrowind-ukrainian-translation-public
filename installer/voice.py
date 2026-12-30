# -*- coding: utf-8 -*-
"""Українська озвучка: окремий пакет, на вибір гравця.

Три варіанти (вікно встановлювача, консоль --voice):
  * none      - без озвучки, як досі;
  * dub       - дубляж: наш голос замість актора;
  * voiceover - закадровий: актора чути притишено, поверх - переклад.

Пакет із нашими файлами лежить окремим файлом релізу (VOICE_URL) і стає
окремою текою даних перед текою перекладу, тож його можна вимкнути в
лаунчері. Закадровий варіант змішується тут, на машині гравця: записи
акторів належать Bethesda й авторам модів, роздавати змішані файли не
можна. Беремо запис із даних самого гравця (окремий файл або архів BSA),
притишуємо й накладаємо наш.
"""
import io
import os
import shutil
import sys
import zipfile

VOICE_URL = ('https://github.com/pyvkules/morrowind-ukrainian-translation-public/'
             'releases/download/voice/ukrainian-voice.zip')
DIR_NAME = 'morrowind-ukrainian-voice'
MARKER = '.ukrainian-voice'
MODES = ('none', 'dub', 'voiceover')
FS = 24000
DUCK_DB, LEAD, FADE = -14.0, 0.45, 0.12      # як у пробі voiceover3: актор 0.45 с, далі на 14 дБ тихіше


def voice_dir(cfg):
    return os.path.join(os.path.dirname(cfg), 'mods', DIR_NAME)


def cache_zip(cfg):
    """Завантажений пакет тримаємо: перемкнутися між дубляжем і закадровим
    можна без нових 200 МБ. «Без озвучки» прибирає й його."""
    return os.path.join(os.path.dirname(cfg), 'mods', DIR_NAME + '-cache', 'ukrainian-voice.zip')


def remote_tag(timeout=20):
    """Мітка версії пакета на сервері (ETag чи дата й розмір) або None без мережі."""
    import urllib.request
    try:
        req = urllib.request.Request(VOICE_URL, method='HEAD')
        with urllib.request.urlopen(req, timeout=timeout) as r:
            h = r.headers
            return h.get('ETag') or '%s|%s' % (h.get('Last-Modified'), h.get('Content-Length'))
    except Exception:                                    # noqa: BLE001 - офлайн не помилка
        return None


def read_state(path):
    """Що стоїть: {'mode':..., 'tag':...}. Старий маркер (просто 'voice') - дубляж невідомої версії."""
    import json
    try:
        raw = io.open(path, encoding='utf-8').read().strip()
    except OSError:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return {'mode': 'dub', 'tag': None}


def write_state(path, state):
    import json
    io.open(path, 'w', encoding='utf-8').write(json.dumps(state, ensure_ascii=False))


def fetch(dest_zip, on_line, download):
    on_line('Завантажую озвучку (близько 210 МБ)...')
    os.makedirs(os.path.dirname(dest_zip), exist_ok=True)
    part = dest_zip + '.part'
    download(VOICE_URL, part, 0, lambda p: on_line('  %d%%' % p))
    with zipfile.ZipFile(part) as z:                    # битий архів не підміняє добрий
        if z.testzip() is not None:
            raise ValueError('архів пошкоджено')
    os.replace(part, dest_zip)


def unpack(zip_path, vdir, on_line):
    if os.path.isdir(vdir):
        shutil.rmtree(vdir, ignore_errors=True)
    os.makedirs(vdir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith('.mp3')]
        for n in names:
            dest = os.path.normpath(os.path.join(vdir, n))
            if not dest.startswith(os.path.normpath(vdir) + os.sep):
                continue                                 # шлях за межі теки - не наш файл
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(n) as src, io.open(dest, 'wb') as dst:
                shutil.copyfileobj(src, dst)
    io.open(os.path.join(vdir, MARKER), 'w', encoding='utf-8').write('voice\n')
    on_line('  файлів озвучки: %d' % len(names))
    return len(names)


# --- закадровий варіант ------------------------------------------------------

def _resample(x, fs):
    import numpy as np
    if fs == FS or len(x) < 2:
        return x
    n = int(len(x) * FS / fs)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def _read(data_or_path):
    import numpy as np
    import soundfile as sf
    src = io.BytesIO(data_or_path) if isinstance(data_or_path, bytes) else data_or_path
    x, fs = sf.read(src, dtype='float32', always_2d=True)
    return _resample(x.mean(1).astype(np.float32), fs)


def mix(orig, ours):
    import numpy as np
    start = int(LEAD * FS)
    n = max(len(orig), start + len(ours))
    o = np.zeros(n, np.float32); o[:len(orig)] = orig
    u = np.zeros(n, np.float32); u[start:start + len(ours)] = ours
    g = np.ones(n, np.float32); low, f = 10 ** (DUCK_DB / 20), int(FADE * FS)
    a, b = max(start - f, 0), min(start + len(ours), n)
    g[a:b] = low
    g[a:a + f] = np.linspace(1, low, min(f, b - a))
    e = min(b + f, n); g[b:e] = np.linspace(low, 1, e - b)
    y = o * g + u
    pk = float(np.max(np.abs(y))) if len(y) else 0
    if pk > 0.97:
        y *= 0.97 / pk
    return y


def original_finder(data_dirs, archives):
    """rel -> байти або шлях оригіналу: пізніша тека виграє, тоді архіви."""
    loose = {}
    for d in data_dirs:
        snd = None
        for name in ('Sound', 'sound'):
            if os.path.isdir(os.path.join(d, name)):
                snd = os.path.join(d, name); break
        if not snd:
            continue
        for root, _, files in os.walk(snd):
            for fn in files:
                if fn.lower().endswith('.mp3'):
                    p = os.path.join(root, fn)
                    loose[os.path.relpath(p, d).replace('\\', '/').lower()] = p

    def find(rel):
        rel = rel.replace('\\', '/').lower()
        if rel in loose:
            return loose[rel]
        hit = None
        for a in archives:
            if rel in a.files:
                hit = a
        return hit.read(rel) if hit else None
    return find


def make_voiceover(vdir, data_dirs, archives, on_line):
    import numpy as np
    import soundfile as sf
    find = original_finder(data_dirs, archives)
    files = []
    for root, _, fs in os.walk(vdir):
        for fn in fs:
            if fn.lower().endswith('.mp3'):
                files.append(os.path.join(root, fn))
    on_line('Змішую закадровий переклад з голосами акторів: %d файлів...' % len(files))
    done = skipped = 0
    for i, p in enumerate(files, 1):
        rel = os.path.relpath(p, vdir).replace('\\', '/')
        if rel.lower().endswith('_f.mp3'):               # звертання до героїні: актор той самий
            rel = rel[:-6] + '.mp3'
        src = find(rel)
        if src is None:
            skipped += 1                                 # оригіналу нема: лишаємо дубляж
            continue
        try:
            y = mix(_read(src), _read(p))
        except Exception:                                # noqa: BLE001 - один файл не валить решти
            skipped += 1
            continue
        tmp = p + '.part'
        sf.write(tmp, np.clip(y, -1, 1), FS, format='MP3', subtype='MPEG_LAYER_III')
        os.replace(tmp, p); done += 1
        if i % 500 == 0:
            on_line('  %d з %d' % (i, len(files)))
    on_line('  змішано %d, без оригіналу лишилося дубляжем %d' % (done, skipped))
    return done


# --- рядок у openmw.cfg -------------------------------------------------------

def set_data_line(lines, vdir, mod_dir, remove=False):
    """Тека озвучки - одразу перед текою перекладу (та має бути останньою)."""
    def same(s, d):
        v = s.strip()[5:].strip().strip('"')
        return os.path.normcase(os.path.abspath(v)) == os.path.normcase(os.path.abspath(d))
    kept = [l for l in lines if not (l.strip().startswith('data=') and same(l, vdir))]
    if remove:
        return kept
    at = next((i for i, l in enumerate(kept) if l.strip().startswith('data=') and same(l, mod_dir)), len(kept))
    kept.insert(at, 'data="%s"' % vdir)
    return kept


def remove(vdir):
    if os.path.isfile(os.path.join(vdir, MARKER)):
        shutil.rmtree(vdir, ignore_errors=True)
        return True
    return False


def swap_in(new_dir, vdir):
    """Нова тека стає на місце старої, лише коли вже готова повністю:
    обірване завантаження чи змішування лишає попередню озвучку цілою."""
    old = vdir + '.old'
    if os.path.isdir(old):
        shutil.rmtree(old, ignore_errors=True)
    if os.path.isdir(vdir):
        if not os.path.isfile(os.path.join(vdir, MARKER)):
            raise OSError('у %s щось чуже, не чіпаю' % vdir)
        os.replace(vdir, old)
    os.replace(new_dir, vdir)
    shutil.rmtree(old, ignore_errors=True)

# -*- coding: utf-8 -*-
"""Озвучка: поставити, передумати, повернути оригінал.

Ганяємо install_voice на тимчасовому openmw.cfg з підробленим сервером
(завантаження - копія маленького архіву, мітка версії - змінна), тож без
мережі й без справжніх 200 МБ. Сценарії - ті, що бувають у гравця:

  * поставив дубляж -> рядок data= перед перекладом, архів у кеші;
  * перемкнув на закадровий -> без нового завантаження;
  * переставив переклад з тим самим вибором -> нічого не робимо;
  * на сервері новий пакет -> завантажуємо знову;
  * обірвалося завантаження -> попередня озвучка ціла;
  * «без озвучки» -> теки, рядка й кешу нема, голоси акторів.

    py installer/test_voice.py

Вихід 1, якщо хоч одна перевірка впала.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              errors='replace', write_through=True)
import install  # noqa: E402
import voice  # noqa: E402
import engine  # noqa: E402

FAIL = []


def check(name, ok, note=''):
    print('%-4s %s%s' % ('ОК' if ok else 'ПАДЕ', name, '' if ok else '  <- ' + note))
    if not ok:
        FAIL.append(name)


def main():
    root = tempfile.mkdtemp(prefix='voice-test-')
    try:
        cfg = os.path.join(root, 'openmw.cfg')
        mod_dir = os.path.join(root, 'mods', 'morrowind-ukrainian-translation')
        os.makedirs(mod_dir)
        io.open(os.path.join(mod_dir, install.MARKER), 'w').write('x')
        io.open(cfg, 'w', encoding='utf-8').write('data="%s"\ncontent=Morrowind.esm\n' % mod_dir)
        src = os.path.join(root, 'server.zip')
        with zipfile.ZipFile(src, 'w') as z:
            z.writestr('sound/vo/a/m/hlo_am001.mp3', b'ID3fake')
            z.writestr('sound/vo/a/m/hlo_am002.mp3', b'ID3fake2')

        server = {'tag': 'v1', 'downloads': 0, 'break': False}
        voice.remote_tag = lambda timeout=20: server['tag']

        def fake_download(url, dest, size=0, on_progress=None):
            server['downloads'] += 1
            if server['break']:
                io.open(dest, 'wb').write(b'PK\x03\x04half')
                raise OSError('з\'єднання обірвалося')
            shutil.copy(src, dest)
        engine.download = fake_download
        import types
        sys.modules['bsa'] = types.SimpleNamespace(archives=lambda cfg, dirs: [])   # архіви гри тут не потрібні
        mixed = []
        voice.make_voiceover = lambda vdir, dirs, arcs, on_line: mixed.append(vdir) or 0
        install.out = lambda msg='': None
        vdir = voice.voice_dir(cfg)

        def data_lines():
            return [l for l in io.open(cfg, encoding='utf-8').read().splitlines() if l.startswith('data=')]

        # 1. дубляж
        code = install.install_voice(cfg, mod_dir, 'dub')
        lines = data_lines()
        check('дубляж поставлено', code == 0 and os.path.isfile(os.path.join(vdir, 'sound/vo/a/m/hlo_am001.mp3')))
        check('тека озвучки перед перекладом', len(lines) == 2 and vdir in lines[0] and mod_dir in lines[1], str(lines))
        check('архів у кеші', os.path.isfile(voice.cache_zip(cfg)))
        check('стан записано', install.installed_voice(cfg) == 'dub')

        # 2. дубляж -> закадровий: без завантаження
        n = server['downloads']
        code = install.install_voice(cfg, mod_dir, 'voiceover')
        check('закадровий без нового завантаження', code == 0 and server['downloads'] == n and mixed)
        check('стан: закадровий', install.installed_voice(cfg) == 'voiceover')

        # 3. повторне встановлення з тим самим вибором: нічого
        n, m = server['downloads'], len(mixed)
        code = install.install_voice(cfg, mod_dir, 'voiceover')
        check('той самий вибір - пропуск', code == 0 and server['downloads'] == n and len(mixed) == m)
        check('рядок data= не подвоївся', len(data_lines()) == 2, str(data_lines()))

        # 4. без мережі й той самий вибір: теж пропуск
        server['tag'] = None
        code = install.install_voice(cfg, mod_dir, 'voiceover')
        check('без мережі - лишаємо як є', code == 0 and server['downloads'] == n)

        # 5. новий пакет на сервері: завантажуємо знову
        server['tag'] = 'v2'
        code = install.install_voice(cfg, mod_dir, 'dub')
        check('новий пакет - нове завантаження', code == 0 and server['downloads'] == n + 1)

        # 6. обрив завантаження нового пакета: старий цілий
        server['tag'], server['break'] = 'v3', True
        code = install.install_voice(cfg, mod_dir, 'voiceover')
        check('обрив - помилка, але гра ціла', code == 1)
        check('обрив - попередня озвучка на місці', install.installed_voice(cfg) == 'dub'
              and os.path.isfile(os.path.join(vdir, 'sound/vo/a/m/hlo_am002.mp3')))
        check('обрив - рядок data= лишився', len(data_lines()) == 2)
        check('обрив - кеш не зіпсовано', zipfile.is_zipfile(voice.cache_zip(cfg)))
        check('обрив - тимчасових тек нема', not os.path.exists(vdir + '.new') and not os.path.exists(vdir + '.old'))

        # 7. «без озвучки»: голоси акторів
        server['break'] = False
        code = install.install_voice(cfg, mod_dir, 'none')
        check('без озвучки - теки нема', code == 0 and not os.path.exists(vdir))
        check('без озвучки - рядка нема', data_lines() == ['data="%s"' % mod_dir], str(data_lines()))
        check('без озвучки - кешу нема', not os.path.exists(os.path.dirname(voice.cache_zip(cfg))))
        check('стан: без', install.installed_voice(cfg) == 'none')

        # 8. чужа тека з такою назвою не чіпається
        os.makedirs(vdir)
        io.open(os.path.join(vdir, 'mine.txt'), 'w').write('чуже')
        code = install.install_voice(cfg, mod_dir, 'dub')
        check('чужу теку не перезаписано', code == 1 and os.path.isfile(os.path.join(vdir, 'mine.txt')))
        # 9. жіноча копія репліки бере звук «_f» лише з установленої озвучки
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'tools'))
        keep = sys.stdout
        import patch_gender as pg                       # він підміняє stdout на свій
        theirs, sys.stdout = sys.stdout, keep
        if theirs is not keep:
            theirs.detach()                             # інакше, прибираючи його, Python закриє спільний буфер
        mr = os.path.join(root, 'tr'); os.makedirs(mr)
        io.open(os.path.join(mr, 'config.json'), 'w', encoding='utf-8').write(json.dumps({'openmw_cfg': cfg}))
        pg.MODROOT = mr
        def fs(mode, files):
            if os.path.exists(vdir):
                shutil.rmtree(vdir)
            os.makedirs(os.path.join(vdir, 'sound', 'vo', 'a', 'm'))
            voice.write_state(os.path.join(vdir, voice.MARKER), {'mode': mode})
            for f in files:
                io.open(os.path.join(vdir, 'sound', 'vo', 'a', 'm', f), 'wb').write(b'x')
            pg.VOICE_F = None
            return pg.female_sound(b'vo\\a\\m\\Atk_AM008.mp3')
        check('жіноча копія: є «_f» у дубляжі', fs('dub', ['atk_am008_f.mp3']) == b'vo\\a\\m\\Atk_AM008_f.mp3')
        check('жіноча копія: «_f» у закадровому', fs('voiceover', ['atk_am008_f.mp3']) is not None)
        check('жіноча копія: нема «_f» - оригінальний звук', fs('dub', ['atk_am009_f.mp3']) is None)
        check('жіноча копія: без озвучки - оригінальний звук', fs('none', ['atk_am008_f.mp3']) is None)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print()
    print('перевірок упало: %d' % len(FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())

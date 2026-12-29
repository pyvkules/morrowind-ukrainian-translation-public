# -*- coding: utf-8 -*-
"""Build the whole Ukrainian translation from source.

Everything the game loads is generated: the patched font, Morrowind.esm, the shadow
copies of the plugins that would otherwise re-supply English text, and the topic
keyword table. None of it is kept in version control - only the translation itself
and the code that applies it.

Order matters. patch_plugins reads the PRISTINE plugins from the modlist data dirs,
while rename_topics and patch_gmst read the copies already produced here, so running
patch_plugins after rename_topics would silently undo the topic rename.

    py build.py                 # find the modlist automatically
    py build.py --cfg <path>    # or point at a specific openmw.cfg
    py build.py --check         # build, then run the validators
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'tools'))
import paths

# Консоль Windows віддає cp1251, а кроки друкують українською. Без цього
# `print` чужого виводу валить збірку на UnicodeEncodeError і ховає справжню
# причину збою - саме так і сталося з кроком font.
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except AttributeError:                     # Python < 3.7
    pass

# Ті самі коди, що в installer/install.py: крок може чесно нічого не зробити.
# 3 - уже все гаразд, 4 - нема з чого зібрати, 5 - нема файлу. Це не збій:
# patch_font повертає 3 на вже пропатченому шрифті, тож без цього списку
# повторна збірка завжди падала на першому ж кроці.
SKIPS = {3: 'уже є', 4: 'нема з чого', 5: 'нема файлу'}

STEPS = [
    ('font', ['tools/patch_font.py'], 'Ukrainian glyphs into the UI font'),
    ('esm', ['tools/rebuild_esm.py'], 'Morrowind.esm with translated dialogue'),
    ('plugins', ['tools/patch_plugins.py', '--apply'], 'carry the translation into every other plugin'),
    ('names', ['tools/patch_names.py', '--apply'], 'translate item, NPC and creature names'),
    ('topics', ['tools/topics/rename_topics.py', '--apply'], 'rename dialogue topics and fix AddTopic'),
    # Жіночі копії реплік, звернутих до героя в чоловічому роді, з умовою PC Sex = 1.
    # Після тем (назви вже українські) і до посилань (щоб копії теж їх мали).
    ('gender', ['tools/patch_gender.py', '--apply'], 'feminine variants of lines addressed to the hero'),
    ('gmst', ['tools/gmst/patch_gmst.py', '--apply'], 'translated interface strings'),
    # Субтитри Say і віконця MessageBox живуть у джерелі скриптів, а не в INFO, тож їх не
    # бачить ні rebuild_esm, ні patch_plugins. Має йти після них: читає вже
    # наші копії.
    ('say', ['tools/patch_scripts.py', '--apply'], 'subtitles and popups from scripts'),
    # Написи, зашиті в код Lua-модів, а не в l10n. Пише копії скриптів у scripts/.
    ('lua', ['tools/patch_lua.py', '--apply'], 'hardcoded messages in Lua mods'),
    # ОСТАННІЙ із кроків, що переписують текст реплік: обгортає відмінкові згадки тем
    # у @…# і пише Morrowind.top, щоб рушій робив їх клікабельними (як vanilla).
    # Замінює давній обхід link_topics (той примусово додавав теми в список).
    ('mark', ['tools/topics/mark_topics.py', '--apply'], 'inline topic links for inflected forms'),
    # Мапи в книжках OAAB: стерти англійські підписи на текстурі гравця і написати
    # українські. Після font, бо пише шрифтом Fonts/MysticCards.ttf.
    ('maps', ['tools/maps/draw_maps.py'], 'book maps redrawn with Ukrainian labels'),
]
CHECKS = [
    ('validate', ['tools/topics/validate_topics.py'], 'topic integrity'),
]


def run(script_args, cfg):
    cmd = [sys.executable, os.path.join(HERE, script_args[0].replace('/', os.sep))]
    cmd += script_args[1:]
    if cfg:
        cmd += ['--cfg', cfg]
    # Вивід читаємо як utf-8, тож і писати його крок мусить у utf-8. Без цього
    # дочірній python бере кодування консолі (cp1251), і повідомлення про збій
    # доходить сюди кракозябрами - саме так і загубилася причина збою mark.
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    return subprocess.run(cmd, cwd=HERE, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', env=env)


def main():
    cfg = paths.openmw_cfg()
    print('modlist config : %s' % cfg)
    print('output goes to : %s' % paths.MOD_ROOT)
    print()

    # rebuild_esm prefers tools/base.esm but falls back to the Morrowind.esm the
    # modlist already points at, so a plain Steam copy is enough. The old check
    # demanded base.esm outright, which blocked every fresh install.
    base = os.path.join(HERE, 'tools', 'base.esm')
    if not os.path.isfile(base):
        dirs, _ = paths.read_modlist()
        found = any(os.path.isfile(os.path.join(d, 'Morrowind.esm'))
                    for d in dirs if os.path.abspath(d) != paths.MOD_ROOT)
        if not found:
            print('MISSING Morrowind.esm - neither tools/base.esm nor the modlist has one.')
            return 1

    steps = STEPS + (CHECKS if '--check' in sys.argv else [])
    failed = []
    for name, script_args, what in steps:
        t0 = time.time()
        sys.stdout.write('%-9s %-52s' % (name, what))
        sys.stdout.flush()
        r = run(script_args, cfg)
        ok = r.returncode == 0 or r.returncode in SKIPS
        tag = 'ok  ' if r.returncode == 0 else SKIPS.get(r.returncode, 'FAIL')
        print('%-12s  %4.1fs' % (tag, time.time() - t0))
        if not ok:
            failed.append(name)
            print((r.stdout or '') + (r.stderr or ''))
        else:
            for line in (r.stdout or '').splitlines():
                low = line.lower()
                if ('warn' in low and ': 0' not in low) or 'still in latin' in low:
                    print('    ! ' + line.strip())

    print()
    if failed:
        print('FAILED: %s' % ', '.join(failed))
        return 1
    print('build complete - launch Morrowind as usual, nothing else to change.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

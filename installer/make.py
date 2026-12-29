# -*- coding: utf-8 -*-
"""Зібрати ukrainizer-setup.exe — один файл, який можна просто віддати людині.

Усередину кладемо **тільки джерела перекладу й патчер** (див. `install.py`:
готовий Morrowind.esm — це дані Bethesda, а .ttf — чужий шрифт під OFL).
Список файлів той самий, що бачить git: 564 файли, ~29 МБ до стиснення.

    py installer/make.py            # зібрати
    py installer/make.py --clean    # зібрати з нуля
"""
import io
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..'))
BUILD = os.path.join(HERE, 'build')
PAYLOAD = os.path.join(BUILD, 'payload')
DIST = os.path.join(HERE, 'dist')
NAME = 'ukrainizer-setup'
ICON = os.path.join(HERE, 'icon.ico')

sys.path.insert(0, HERE)
import install                                   # noqa: E402 - той самий фільтр


def tracked_files():
    """Що git вважає нашим. Це і є межа між «наше» і «чуже»."""
    try:
        r = subprocess.run(['git', 'ls-files'], cwd=REPO, capture_output=True,
                           text=True, encoding='utf-8')
    except OSError:
        return None                              # без git беремо білий список
    if r.returncode != 0:
        return None
    return {os.path.normcase(os.path.normpath(l.strip()))
            for l in r.stdout.splitlines() if l.strip()}


def git_short():
    try:
        r = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=REPO,
                           capture_output=True, text=True, encoding='utf-8')
    except OSError:
        return '?'
    return r.stdout.strip() if r.returncode == 0 else '?'


def build_date():
    """Дата коміту, а не «сьогодні».

    Версію ми друкуємо і в build.json, і в ресурсах exe, і від неї
    залежать байти готового файлу. Поки тут стояло `time.strftime`, та
    сама гілка, зібрана назавтра, давала інший sha256 - а ми саме цим
    відбитком і просимо людей перевіряти, що вони завантажили наше.
    Дата коміту прив'язує версію до того, що справді змінилося.
    """
    try:
        r = subprocess.run(['git', 'show', '-s', '--format=%cd',
                            '--date=format:%y.%m.%d', 'HEAD'], cwd=REPO,
                           capture_output=True, text=True, encoding='utf-8')
    except OSError:
        return time.strftime('%y.%m.%d')
    out_ = r.stdout.strip()
    return out_ if r.returncode == 0 and out_ else time.strftime('%y.%m.%d')


def write_build_info(payload):
    """Покласти у вміст версію й стан перекладу.

    Робимо це тут, а не константою в коді: числа міняються з кожним пушем, і
    вписане руками застаріє наступного ж дня. `stats.py` рахує по зрізах у
    репозиторії, тож ігрові дані для цього не потрібні — CI теж упорається.
    """
    sys.path.insert(0, os.path.join(REPO, 'tools'))
    import stats                              # noqa: E402 - шлях щойно додано

    vd, vt, md, mt = stats.count()
    td, tt = stats.topics()
    info = {'version': build_date(), 'commit': git_short(),
            'vanilla': [vd, vt], 'topics': [td, tt],
            'names': stats.names(), 'mods': [md, mt]}
    with io.open(os.path.join(payload, 'build.json'), 'w',
                 encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(info, ensure_ascii=False, indent=1))
    print('збірка %s (%s): базова гра %d/%d, теми %d/%d, назви %d, моди %d/%d'
          % (info['version'], info['commit'], vd, vt, td, tt,
             info['names'], md, mt))


def write_version_file(path):
    """Ресурс VS_VERSION_INFO: хто ми, що це за файл і яка це збірка.

    Навіщо. Без підпису антивірус судить по вигляду, а exe зовсім без
    версії та опису - типова прикмета того, що зліпили на коліні. Ресурс
    безкоштовний, а до того ж людина бачить у властивостях файлу, що це
    саме наш встановлювач, і SmartScreen накопичує репутацію на ім'я
    продукту, а не на безіменний двійковий файл.
    """
    nums = '(%s, 0)' % ', '.join(str(int(x)) for x in build_date().split('.'))
    name = ('Український '
            'переклад Morrowind')
    desc = ('Встановлюв'
            'ач українсь'
            'кого перекл'
            'аду Morrowind для OpenMW')
    rights = ('Українськи'
              'й текст - цей '
              'проєкт. Morrowind і м'
              'оди тут не по'
              'ширюються.')
    body = u'''VSVersionInfo(
  ffi=FixedFileInfo(filevers=%(n)s, prodvers=%(n)s, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable(u'042204b0', [
      StringStruct(u'CompanyName', u'%(name)s'),
      StringStruct(u'FileDescription', u'%(desc)s'),
      StringStruct(u'FileVersion', u'%(ver)s (%(commit)s)'),
      StringStruct(u'InternalName', u'%(exe)s'),
      StringStruct(u'LegalCopyright', u'%(rights)s'),
      StringStruct(u'OriginalFilename', u'%(exe)s.exe'),
      StringStruct(u'ProductName', u'%(name)s'),
      StringStruct(u'ProductVersion', u'%(ver)s'),
      StringStruct(u'Comments', u'%(url)s')])]),
    VarFileInfo([VarStruct(u'Translation', [1058, 1200])])
  ]
)
''' % {'n': nums, 'name': name, 'desc': desc, 'rights': rights,
       'ver': build_date(), 'commit': git_short(), 'exe': NAME,
       'url': 'github.com/pyvkules/morrowind-ukrainian-translation-public'}
    with io.open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(body)
    return path


def zip_dir(src, dest):
    """Спакувати теку в zip без зайвого верхнього рівня."""
    import zipfile
    with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, names in os.walk(src):
            for nm in sorted(names):
                p = os.path.join(root, nm)
                z.write(p, os.path.relpath(p, os.path.dirname(src)))
    return dest


def main():
    # Кроки збірки йдуть через runpy, тож PyInstaller не бачить їхніх
    # імпортів і мовчки збирає exe без бібліотеки, якої нема в цьому Python.
    # 26.12.2026 так вийшов exe без Pillow, і в гравців падало встановлення.
    missing = []
    for mod in ('fontTools', 'PIL', 'numpy', 'soundfile'):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        print('Нема бібліотек для кроків збірки: %s. Постав їх і збирай знову.'
              % ', '.join(missing))
        sys.exit(1)

    if '--clean' in sys.argv:
        for d in (BUILD, DIST, os.path.join(HERE, '__pycache__')):
            shutil.rmtree(d, ignore_errors=True)

    if os.path.isdir(PAYLOAD):
        shutil.rmtree(PAYLOAD, ignore_errors=True)
    os.makedirs(PAYLOAD, exist_ok=True)
    allow = tracked_files()
    if allow is None:
        print('git недоступний — беру вбудований білий список')
    n = install.copy_payload(REPO, PAYLOAD, allow)
    size = sum(os.path.getsize(os.path.join(r, f))
               for r, _, fs in os.walk(PAYLOAD) for f in fs)
    print('вміст: %d файлів, %.1f МБ' % (n, size / 1048576.0))
    write_build_info(PAYLOAD)

    # Другий варіант збірки - тека замість одного файлу. Він потрібен не для
    # краси: саме onefile і дратує антивіруси, бо такий exe розпаковує себе в
    # тимчасову теку й запускається звідти, тобто поводиться як дроппер.
    # Розпакована тека в zip такої прикмети не має, і кому exe з'їв антивірус,
    # той бере zip. Код там той самий, із того самого коміту.
    onedir = '--zip' in sys.argv
    vfile = write_version_file(os.path.join(BUILD, 'version_info.txt'))

    cmd = [
        sys.executable, '-m', 'PyInstaller',
        '--onedir' if onedir else '--onefile',
        '--version-file', vfile,
        '--name', NAME,
        '--distpath', DIST,
        '--workpath', os.path.join(BUILD, 'work'),
        '--specpath', BUILD,
        '--add-data', PAYLOAD + os.pathsep + 'payload',
        # піктограма потрібна двічі: на самому файлі та всередині —
        # exe бере її з ресурсів, а вікно відкриває як файл
        '--icon', ICON,
        '--add-data', ICON + os.pathsep + '.',
        # patch_font вантажиться через runpy, тож статичний аналіз його імпортів
        # не бачить - fontTools треба забрати цілком
        '--collect-all', 'fontTools',
        # draw_maps теж іде через runpy; Pillow вантажить плагіни форматів
        # (DDS) на льоту, тож забираємо всі його модулі
        '--collect-submodules', 'PIL',
        # закадрова озвучка змішується в гравця: soundfile (з бібліотекою
        # libsndfile, що читає й пише MP3) і numpy
        '--collect-all', 'soundfile',
        '--hidden-import', 'numpy',
        '--noconfirm',
        os.path.join(HERE, 'install.py'),
    ]
    print('$ ' + ' '.join(cmd[-6:]))
    r = subprocess.run(cmd, cwd=HERE)
    if r.returncode != 0:
        return r.returncode

    if onedir:
        src = os.path.join(DIST, NAME)
        if not os.path.isdir(src):
            print('PyInstaller не зробив теки %s' % src)
            return 1
        dest = os.path.join(DIST, NAME + '.zip')
        zip_dir(src, dest)
        print()
        print('готово: %s  (%.1f МБ)' % (dest, os.path.getsize(dest) / 1048576.0))
        return 0

    exe = os.path.join(DIST, NAME + '.exe')
    if os.path.isfile(exe):
        print()
        print('готово: %s  (%.1f МБ)' % (exe, os.path.getsize(exe) / 1048576.0))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

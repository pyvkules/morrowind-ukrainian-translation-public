# -*- coding: utf-8 -*-
"""Інсталятор українізатора: знайти гру, розпакувати переклад, зібрати, прописати.

Чому саме так, а не «розпакувати готові файли»
----------------------------------------------
Зібраний `Morrowind.esm` — це 80 МБ даних Bethesda з підміненим текстом. Носити
його в інсталяторі означало б роздавати гру. Тому в пакунку лежить **лише наш
переклад і патчер**, а латаємо ми файли, які вже є на машині гравця. Заразом це
знімає питання «а яка в нього версія»: беремо ту, що знайшли.

Що робимо
---------
1. шукаємо `openmw.cfg` — це і є опис того, яка гра і які моди стоять. Поруч
   лежить `openmw.log`, і він знає більше за саму конфігурацію: весь ланцюжок
   файлів, теку ресурсів та які шрифти рушій справді вантажить. Де журнал є,
   віримо йому;
2. розпаковуємо переклад у теку модів поруч із ним;
3. запускаємо звичайну збірку (`build.py`) — вона читає **чисті** плагіни
   гравця й пише поруч наші копії з українським текстом;
4. дописуємо в `openmw.cfg` рядок `data=` **останнім** (виграє останній) і
   `encoding=win1251`, без якого рушій прочитає кирилицю як мотлох. Це саме
   кодування ставимо в усіх файлах ланцюжка: `data=` з них складаються, а
   `encoding=` одне на гру, і інший файл може перекрити наш;
5. дописуємо в `settings.cfg` рядок `preferred locales = uk, en` - це мова
   підписів самого рушія, яку він бере з `l10n/`, а не з гри.

Оригінальний Morrowind.exe
--------------------------
Не підтримуємо, і мовчки вдавати, що працює, не будемо. Рушій 2002 року вантажить
растрові `.fnt`, а наш шрифт — TrueType із дорисованими Є І Ї Ґ. Гравець побачив
би порожні квадратики замість кожної української літери. Якщо знайдено лише його,
інсталятор так і каже.

    ukrainizer-setup.exe                  # знайти все саме
    ukrainizer-setup.exe --cfg <шлях>     # вказати openmw.cfg вручну
    ukrainizer-setup.exe --uninstall      # прибрати за собою
    ukrainizer-setup.exe --dry-run        # лише показати, що зробить
    ukrainizer-setup.exe --hero female    # героїня: щоденник у жіночому роді
    ukrainizer-setup.exe --voice dub      # озвучка: dub (дубляж), voiceover (закадровий), none
    ukrainizer-setup.exe --voice-only --voice none
                                          # змінити лише озвучку (none - голоси акторів)
    ukrainizer-setup.exe --translate-save "<файл .omwsave>"
                                          # журнал і теми старого збереження українською
"""
import glob
import io
import json
import os
import re
import runpy
import shutil
import sys
import time

def setup_console():
    """Консоль Windows за замовчуванням не в UTF-8, і українська стає мотлохом.

    Перемикаємо кодову сторінку виводу і перезагортаємо потоки. Якщо щось із
    цього недоступне (перенаправлений вивід, інша ОС) — просто працюємо далі.
    """
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:                      # noqa: BLE001 - не Windows або нема консолі
        pass
    for stream in ('stdout', 'stderr'):
        f = getattr(sys, stream, None)
        try:
            f.reconfigure(encoding='utf-8', errors='replace')
        except Exception:                  # noqa: BLE001 - старий Python або не файл
            if f is not None and hasattr(f, 'buffer'):
                setattr(sys, stream, io.TextIOWrapper(
                    f.buffer, encoding='utf-8', errors='replace',
                    line_buffering=True))


setup_console()

APP = 'Українізатор Morrowind'
MOD_DIR_NAME = 'morrowind-ukrainian-translation'
# Мітка «цю теку зробили ми». Без неї не можна безпечно чистити перед
# перевстановленням: користувач міг вказати теку, де лежить щось своє.
MARKER = '.ukrainizer'
ENCODING_LINE = 'encoding=win1251'

# Кроки збірки. Той самий список і порядок, що в build.py: patch_plugins читає
# чисті плагіни, а решта — вже наші копії, тож переставляти не можна.
#
# Шрифти йдуть двома кроками, бо різні збірки малюють інтерфейс різними: чиста
# OpenMW — своїм MysticCards, модпаки — Pelagiad. Патчимо той, що знайдено;
# код 3 означає «такого тут немає», і це не помилка.
SKIP_HAVE, SKIP_CANT, SKIP_NONE = 3, 4, 5   # уже є / нема з чого / нема файлу
SKIPS = (SKIP_HAVE, SKIP_CANT, SKIP_NONE)
# Даедричний шрифт лишається латиницею навмисно: у грі це руни, і кирилиці
# в них нема чого робити.
FONT_SKIP = ('demonicletters', 'daedric')
STEPS = [
    ('ядро',    'tools/rebuild_esm.py',           []),
    ('плагіни', 'tools/patch_plugins.py',         ['--apply']),
    ('назви',   'tools/patch_names.py',           ['--apply']),
    ('теми',    'tools/topics/rename_topics.py',  ['--apply']),
    ('рід',     'tools/patch_gender.py',          ['--apply']),
    ('інтерфейс', 'tools/gmst/patch_gmst.py',     ['--apply']),
    ('написи',  'tools/patch_scripts.py',         ['--apply']),
    ('lua',     'tools/patch_lua.py',             ['--apply']),
    ('посилання', 'tools/topics/mark_topics.py',  ['--apply']),
    ('мапи',    'tools/maps/draw_maps.py',        []),
]
# Цей список мусить збігатися з тим, що в build.py, бо збирає те саме.
# Одного разу вони розійшлися: крок `say` додали туди і забули тут, і
# гравці місяць діставали гру без субтитрів зі скриптів, хоч переклад
# лежав поруч. Тепер за збігом стежить tools/check_steps.py у CI.


# Куди йде вивід. У консолі - у stdout; у віконному режимі gui.py підмінює
# цей приймач на запис у поле журналу, і логіка встановлення про це не знає.
_sink = None


def out(msg=''):
    if _sink is not None:
        _sink(msg)
        return
    sys.stdout.write(msg + '\n')
    sys.stdout.flush()


def set_sink(fn):
    global _sink
    _sink = fn


# Сигнал про поступ: (ключ кроку, стан). Стан - 'run', 'ok', 'skip', 'fail'.
# Вікно малює з цього людські назви; консоль на це не зважає.
_progress = None


def set_progress(fn):
    global _progress
    _progress = fn


def step(key, state, note=None):
    """`note` — коротке число праворуч у рядку кроку; може бути None."""
    if _progress is not None:
        _progress(key, state, note)


def payload_root():
    """Тека з розпакованим вмістом: поруч із exe або сам каталог репозиторію."""
    if getattr(sys, 'frozen', False):
        return os.path.join(sys._MEIPASS, 'payload')
    return os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def measure(root):
    """Порахувати переклад просто зараз — тим самим кодом, що й у релізі."""
    sys.path.insert(0, os.path.join(root, 'tools'))
    try:
        import stats
    except ImportError:
        return {}
    vd, vt, md, mt = stats.count()
    td, tt = stats.topics()
    return {'vanilla': [vd, vt], 'topics': [td, tt],
            'names': stats.names(), 'mods': [md, mt]}


_BUILD = None


def build_info():
    """Версія збірки й стан перекладу.

    `make.py` кладе це у `payload/build.json` під час збірки, бо перерахунок
    усіх зрізів — секунди, і платити їх щоразу при відкритті вікна нема за що.
    Коли запускаємося з репозиторію, файлу немає: рахуємо на місці, там пауза
    не заважає. Так число в шапці не може розійтися з тим, що всередині.
    """
    global _BUILD
    if _BUILD is None:
        try:
            with io.open(os.path.join(payload_root(), 'build.json'),
                         encoding='utf-8') as f:
                _BUILD = json.load(f)
        except (OSError, ValueError):
            _BUILD = measure(payload_root())
    return _BUILD


def version_line():
    """Рядок для шапки вікна й для звіту про помилку.

    Два числа, а не одне: базова гра перекладена повністю, моди — ні, і
    самотнє «100%» читалося б як «усе готово».
    """
    b = build_info()
    ver = b.get('version') or 'з репозиторію'
    parts = [ver]
    for label, key in (('гра', 'vanilla'), ('моди', 'mods')):
        done, total = (b.get(key) or [0, 0])[:2]
        if total:
            parts.append('%s %d%%' % (label, 100 * done // total))
    return ' \u00b7 '.join(parts)


def arg(flag, default=None):
    for i, a in enumerate(sys.argv):
        if a == flag and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


# --- пошук гри ---------------------------------------------------------------

def visible(path):
    """Чи видно цей шлях встановлювачеві.

    Пісочниця ставить UKR_ONLY_UNDER, бо на машині випробувача справжній
    OpenMW однаково стоїть, і випробування натикалося на нього замість
    порожньої системи. У людини цієї змінної немає, тож видно все.
    """
    only = os.environ.get('UKR_ONLY_UNDER')
    if not only:
        return True
    root = os.path.normcase(os.path.abspath(only)).rstrip(os.sep)
    return os.path.normcase(os.path.abspath(path)).startswith(root + os.sep)


def uniq_paths(paths, want_dir=False):
    """Без повторів, зі збереженням порядку. Порівнюємо як Windows."""
    seen, out_ = set(), []
    for p in paths:
        if not p:
            continue
        p = os.path.normpath(os.path.expandvars(p))
        key = os.path.normcase(os.path.abspath(p))
        if key in seen or (want_dir and not os.path.isdir(p)):
            continue
        seen.add(key)
        out_.append(p)
    return out_


def documents_dirs():
    """Куди Windows насправді показує «Документи».

    Із увімкненим OneDrive тека переїжджає в нього, і `~/Documents` на
    машині просто немає. Такий гравець для нас зникав цілком: ні
    конфігурації, ні журналу, ні гри, самі здогади повз. Правильну відповідь
    тримає реєстр, решта - запасні ходи.
    """
    home = os.path.expanduser('~')
    found = []
    try:
        import winreg
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r'Software\Microsoft\Windows\CurrentVersion\Explorer'
                r'\Shell Folders') as k:
            found.append(winreg.QueryValueEx(k, 'Personal')[0])
    except (ImportError, OSError):
        pass
    found.append(os.path.join(home, 'Documents'))
    for var in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial'):
        v = os.environ.get(var)
        if v:
            found.append(os.path.join(v, 'Documents'))
    for name in safe_listdir(home):
        if name.lower().startswith('onedrive'):
            found.append(os.path.join(home, name, 'Documents'))
    return uniq_paths(found, want_dir=True)


def user_cfg_dirs():
    """Теки, де OpenMW тримає конфігурацію самого гравця."""
    dirs = [os.path.join(d, 'My Games', 'OpenMW') for d in documents_dirs()]
    for var in ('LOCALAPPDATA', 'APPDATA'):
        v = os.environ.get(var)
        if v:
            dirs.append(os.path.join(v, 'openmw'))
    return uniq_paths(dirs)


def new_cfg_path(dirs=None):
    """Куди класти свіжу конфігурацію, коли в гравця її ще немає.

    Тут стояло `~/Documents/My Games/OpenMW`, і з увімкненим OneDrive (а він
    увімкнений на більшості нових машин) справжні «Документи» лежать у ньому:
    `C:\\Users\\Ім'я\\OneDrive\\Documents`. Ми ж створювали теку поруч,
    `C:\\Users\\Ім'я\\Documents`, і писали профіль у файл, якого рушій ніколи
    не читає. Гравець діставав свіжопоставлений OpenMW без жодного
    налаштування, моди на диску й порожній лаунчер - і то щоразу, бо
    наступний запуск знаходив наш же файл не на місці (тека ж тепер є!) і
    писав туди знову.

    Тому беремо ту саму теку, що й решта інструментів: першою в
    `user_cfg_dirs()` стоїть відповідь реєстру, тобто те саме значення
    `Personal`, яке Windows віддає й самому рушієві. `My Games` шукаємо
    явно, бо в кінці того списку лежать ще теки AppData - вони для Linux і
    macOS, і свіжий файл там Windows-рушієві не поможе.
    """
    for d in (dirs if dirs is not None else user_cfg_dirs()):
        if os.path.basename(os.path.dirname(d)).lower() == 'my games':
            return os.path.join(d, 'openmw.cfg')
    return os.path.join(os.path.expanduser('~'), 'Documents', 'My Games',
                        'OpenMW', 'openmw.cfg')


def engine_cfg_or(cfg):
    """Той самий `cfg`, якщо рушій справді його читає, інакше шлях із реєстру.

    Потрібне для тих, хто вже ставив нас до виправлення вище: ми створили
    `~/Documents/My Games/OpenMW/openmw.cfg`, рушій його не читає, а
    наступний запуск знаходив той самий файл (тека ж є!) і писав туди знову.
    Міняємо лише цей випадок: коли вибраний файл лежить у «My Games» не тих
    Документів. Профілі momw біля exe та інші свої шляхи не чіпаємо.
    """
    want = new_cfg_path()
    if not cfg:
        return want
    if os.path.normcase(cfg) == os.path.normcase(want):
        return cfg
    if os.path.basename(os.path.dirname(os.path.dirname(cfg))).lower() \
            != 'my games':
        return cfg
    out('Вибрана конфігурація лежить не в тих «Документах», які читає рушій.')
    out('  було: %s' % cfg)
    out('  беру: %s' % want)
    return want


def cfg_candidates():
    """Де зазвичай лежить openmw.cfg, від найімовірнішого."""
    seen, found = set(), []
    roots = user_cfg_dirs()
    for root in roots:
        p = os.path.join(root, 'openmw.cfg')
        if os.path.isfile(p) and visible(p) and p.lower() not in seen:
            seen.add(p.lower())
            found.append(p)
    # momw-configurator тримає по теці на модліст поруч із рушієм; там і профілі
    for exe in openmw_exes():
        base = os.path.dirname(exe)
        for sub in [base] + [os.path.join(base, d) for d in safe_listdir(base)]:
            p = os.path.join(sub, 'openmw.cfg')
            if os.path.isfile(p) and visible(p) and p.lower() not in seen:
                seen.add(p.lower())
                found.append(p)
    return found


def safe_listdir(path):
    try:
        return [d for d in os.listdir(path)
                if os.path.isdir(os.path.join(path, d))]
    except OSError:
        return []


def openmw_exes():
    """Де може стояти сам рушій.

    Теку звуть то `OpenMW`, то `OpenMW 0.51.0`, тож перебираємо все, що
    починається на openmw, замість двох точних імен. Це однаково здогади:
    коли є журнал, слухаємо його.
    """
    parents = []
    for var in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
        v = os.environ.get(var)
        if v:
            parents += [v, os.path.join(v, 'Programs')]
    for drive in 'CDEFGH':
        parents += ['%s:\\' % drive, r'%s:\Morrowind' % drive,
                    r'%s:\Games' % drive]

    out_ = []
    for parent in uniq_paths(parents, want_dir=True):
        for name in safe_listdir(parent):
            if not name.lower().startswith('openmw'):
                continue
            p = os.path.join(parent, name, 'openmw.exe')
            if os.path.isfile(p) and visible(p):
                out_.append(p)
    return out_


def engine_exes(cfg_path=None):
    """Де рушій стоїть насправді: від найнадійнішого джерела до здогадів.

    `openmw_exes` лише вгадує теки, і гравець, який тримає OpenMW у
    Steam-бібліотеці, на робочому столі чи просто в себе, повз ті здогади
    проходив: кнопці «Запустити» не було чого запускати, і вікно просто
    зникало. Та ми ж тільки що правили його конфігурацію, тож знаємо більше.
    Журнал останнього запуску пише теку ресурсів, у ланцюжку cfg лежить
    рядок `resources=`, а від обох до exe один крок угору.

    Порядок той самий, що в `engine_font_dirs`, лише навпаки: тут першим має
    стояти той, якому віримо найбільше, бо беремо з цього списку перший.
    """
    out_ = []
    if cfg_path and os.path.isfile(cfg_path):
        log = engine_log(cfg_path)
        if log:
            for d in log_values(log, 'Adding data directory'):
                if os.path.basename(d).lower() == 'vfs':
                    out_.append(os.path.join(
                        os.path.dirname(os.path.dirname(d)), 'openmw.exe'))
        for p in chain_cfgs(cfg_path):
            for ln in read_cfg(p):
                t = ln.strip()
                if not t.startswith('resources='):
                    continue
                d = t[len('resources='):].strip().strip('"')
                if not os.path.isabs(d):
                    d = os.path.join(os.path.dirname(p), d)
                out_.append(os.path.join(os.path.dirname(d), 'openmw.exe'))
    out_ += openmw_exes()

    seen, uniq = set(), []
    for p in out_:
        p = os.path.normpath(p)
        key = os.path.normcase(os.path.abspath(p))
        if key in seen or not os.path.isfile(p):
            continue
        seen.add(key)
        uniq.append(p)
    return uniq


def start_engine(exe):
    """Запустити рушій так, як його запускає сам гравець: з його ж теки.

    `openmw.cfg` біля exe часто має відносний `resources=./resources`, а він
    рахується від робочої теки. Запусти рушій із «Завантажень» - він не
    знайде своїх ресурсів і згасне, не сказавши нічого. Саме так виглядає
    скарга «натиснув запустити, і нічого не відбувається».
    """
    import subprocess                           # лише тут, щоб не тягти завжди
    subprocess.Popen([exe], cwd=os.path.dirname(exe) or None, close_fds=True)


def steam_libraries():
    """Теки бібліотек Steam.

    Гравець ставить гру на будь-який диск і називає теку як заманеться:
    трапився `D:\\GameS\\Steam`, і жоден наш здогад туди не влучив. Тому
    питаємо сам Steam: шлях до нього лежить у реєстрі, а список бібліотек -
    у `steamapps/libraryfolders.vdf`.
    """
    roots = []
    try:
        import winreg
        for hive, path in (
                (winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam'),
                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Valve\Steam'),
                (winreg.HKEY_LOCAL_MACHINE,
                 r'SOFTWARE\WOW6432Node\Valve\Steam')):
            try:
                with winreg.OpenKey(hive, path) as k:
                    for name in ('SteamPath', 'InstallPath'):
                        try:
                            roots.append(winreg.QueryValueEx(k, name)[0])
                        except OSError:
                            pass
            except OSError:
                pass
    except ImportError:
        pass

    libs = []
    for r in uniq_paths([p.replace('/', os.sep) for p in roots], want_dir=True):
        libs.append(r)
        vdf = os.path.join(r, 'steamapps', 'libraryfolders.vdf')
        try:
            with io.open(vdf, encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError:
            continue
        # у vdf шляхи записані з подвоєними зворотними скісними
        libs += [m.group(1).replace('\\\\', '\\')
                 for m in re.finditer(r'"path"\s+"([^"]+)"', text)]
    return uniq_paths(libs, want_dir=True)


def registry_game_dirs():
    """Теки гри, які записали в реєстр її власні встановлювачі.

    Steam, GOG і давній диск Bethesda кладуть шлях кожен у свій ключ. Саме
    їх читає і майстер OpenMW, тож коли гру бачить він, побачимо й ми, хай
    вона стоїть на будь-якому диску й у теці з будь-якою назвою.
    """
    found = []
    try:
        import winreg
    except ImportError:
        return found
    keys = [
        (r'SOFTWARE\Bethesda Softworks\Morrowind', 'Installed Path'),
        (r'SOFTWARE\WOW6432Node\Bethesda Softworks\Morrowind', 'Installed Path'),
        (r'SOFTWARE\GOG.com\Games\1435828767', 'path'),
        (r'SOFTWARE\WOW6432Node\GOG.com\Games\1435828767', 'path'),
        (r'SOFTWARE\GOG.com\Games\1440163901', 'path'),
        (r'SOFTWARE\WOW6432Node\GOG.com\Games\1440163901', 'path'),
        (r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'
         r'\Steam App 22320', 'InstallLocation'),
        (r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'
         r'\Steam App 22320', 'InstallLocation'),
    ]
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for path, name in keys:
            try:
                with winreg.OpenKey(hive, path) as k:
                    found.append(winreg.QueryValueEx(k, name)[0])
            except OSError:
                pass
    return uniq_paths(found, want_dir=True)


def morrowind_exes():
    """Оригінальний рушій — шукаємо, щоб пояснити, чому не підтримуємо.

    Заразом це й головний спосіб знайти саму гру, коли OpenMW її ще не
    налаштував. Тому шукаємо широко: реєстр, бібліотеки Steam, типові теки
    GOG Galaxy і Xbox. Без цього гравцеві з грою в «D:\\Ігри» картка з
    модами автора лишалася сірою, і пояснити, чому, ми не могли.
    """
    cand = []
    for d in registry_game_dirs():
        cand.append(os.path.join(d, 'Morrowind.exe'))
    for lib in steam_libraries():
        cand.append(os.path.join(lib, 'steamapps', 'common', 'Morrowind',
                                 'Morrowind.exe'))
    for drive in 'CDEFGH':
        cand += [
            r'%s:\SteamLibrary\steamapps\common\Morrowind\Morrowind.exe' % drive,
            r'%s:\Program Files (x86)\Steam\steamapps\common\Morrowind'
            r'\Morrowind.exe' % drive,
            r'%s:\Program Files (x86)\GOG Galaxy\Games\Morrowind'
            r'\Morrowind.exe' % drive,
            r'%s:\Program Files\GOG Galaxy\Games\Morrowind'
            r'\Morrowind.exe' % drive,
            r'%s:\GOG Games\Morrowind\Morrowind.exe' % drive,
            r'%s:\Games\Morrowind\Morrowind.exe' % drive,
            r'%s:\Morrowind\Morrowind.exe' % drive,
        ]
        # Xbox / Game Pass: тека зветься по-різному залежно від видання
        cand += glob.glob(r'%s:\XboxGames\*Morrowind*\Content\Morrowind.exe'
                          % drive)
    return [p for p in uniq_paths(cand) if os.path.isfile(p)]


# Тека Data Files, яку гравець указав руками. Має перевагу над усіма здогадами.
GAME_HINT = None


def set_game(path):
    """Запам'ятати гру, яку вказав гравець: Morrowind.exe, Morrowind.esm чи теку.

    Повертає теку Data Files або None, якщо Morrowind.esm там немає.
    """
    global GAME_HINT
    if not path:
        return None
    d = path if os.path.isdir(path) else os.path.dirname(path)
    for cand in (d, os.path.join(d, 'Data Files')):
        if os.path.isfile(os.path.join(cand, 'Morrowind.esm')):
            GAME_HINT = cand
            return cand
    return None


def engine_font_dirs(cfg_path):
    """Де лежать шрифти самого рушія.

    Іти вгору від конфігурації не можна: типово вона в «Documents\\My Games»,
    а рушій деінде. Питаємо три джерела, від найнадійнішого.

    Найслабше джерело - теки, де знайшовся openmw.exe: там ми лише вгадуємо
    літеру диска, і гравець, що тримає рушій десь у себе, повз те вгадування
    проходив, а шрифти лишалися без кирилиці. Далі `resources=` з будь-якого
    файла ланцюжка: цей рядок лежить біля exe, і з теки гравця його не
    видно. Найнадійніший - журнал, де рушій сам написав, звідки брав
    ресурси.

    Порядок саме такий, бо далі `font_steps` для однойменних шрифтів лишає
    той, що з останньої теки. Хай це буде та, якій ми віримо найбільше: на
    машині з двома рушіями інакше пропатчиться не той.
    """
    dirs = []
    for exe in openmw_exes():
        dirs.append(os.path.join(os.path.dirname(exe), 'resources', 'vfs', 'fonts'))
    for p in chain_cfgs(cfg_path):
        for ln in read_cfg(p):
            t = ln.strip()
            if not t.startswith('resources='):
                continue
            d = t[len('resources='):].strip().strip('"')
            if not os.path.isabs(d):
                d = os.path.join(os.path.dirname(p), d)
            dirs.append(os.path.join(d, 'vfs', 'fonts'))
    log = engine_log(cfg_path)
    if log:
        for d in log_values(log, 'Adding data directory'):
            if os.path.basename(d).lower() == 'vfs':
                dirs.append(os.path.join(d, 'fonts'))

    seen, uniq = set(), []
    for d in dirs:
        d = os.path.normpath(d)
        key = os.path.normcase(os.path.abspath(d))
        if key not in seen and os.path.isdir(d):
            seen.add(key)
            uniq.append(d)
    return uniq


def font_steps(cfg_path):
    """По кроку на кожен шрифт, який гра може малювати.

    Двох імен не досить: модпаки вживають і Pelagiad, і OMWAyembedt, а чиста
    OpenMW — свій MysticCards. Якщо пропустити той, що гра насправді вантажить,
    гравець побачить порожні квадратики замість кожної української літери. Тому
    беремо **всі** .ttf з тек модліста й ресурсів рушія; ті, що вже мають
    кирилицю, patch_font пропустить сам.

    Порядок той самий, що у VFS: пізніша тека перекриває ранішу, тож для
    однойменних шрифтів лишаємо останній.
    """
    dirs = engine_font_dirs(cfg_path)
    for d in all_data_dirs(cfg_path):
        cand = os.path.join(d, 'fonts')
        if os.path.isdir(cand):
            dirs.append(cand)

    found = {}
    for d in dirs:
        try:
            entries = os.listdir(d)
        except OSError:
            continue
        for e in entries:
            if not e.lower().endswith('.ttf'):
                continue
            name = e[:-4]
            if name.lower() in FONT_SKIP:
                continue
            found[name.lower()] = (name, os.path.join(d, e))

    return [('шрифт', 'tools/patch_font.py', ['--font', name, '--src', path])
            for name, path in sorted(found.values())]


def read_cfg(path):
    """Прочитати конфіг, не зіпсувавши чужих байтів.

    Тут стояло `errors='replace'`, і кожен байт, який не складався в UTF-8,
    ставав U+FFFD - а далі ми писали той самий файл назад. Для гравця з
    кириличним іменем користувача (`C:\\Users\\Іван\\Documents\\My Games\\...`)
    або з мод-текою, названою не латиницею, це означало, що шляхи в його
    `openmw.cfg` гинули назовсім: рушій переставав бачити власні моди, профіль
    і теку сейвів. `surrogateescape` переносить такі байти незмінними, а
    `write_cfg` вертає їх на місце байт у байт.
    """
    with io.open(path, encoding='utf-8', errors='surrogateescape') as f:
        return f.read().splitlines()


def write_cfg(path, lines):
    """Записати конфіг тим самим кодуванням, яким його прочитали."""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with io.open(path, 'w', encoding='utf-8', errors='surrogateescape',
                 newline='\n') as f:
        f.write('\n'.join(lines) + '\n')


def heal_cfg(path, changed):
    """Відкотити конфіг, який зіпсувала давніша версія встановлювача.

    Слід поломки видно за U+FFFD: саме стільком байтам `errors='replace'`
    стер значення. Самі байти вже не відновити, зате поруч лежить копія, яку
    ми зняли перед першою своєю правкою. Якщо файл несе цей слід і копія є -
    вертаємо копію, бо правити зіпсовані шляхи немає сенсу.
    """
    backup = path + '.ukr-backup'
    if not (os.path.isfile(path) and os.path.isfile(backup)):
        return False
    with io.open(path, encoding='utf-8', errors='surrogateescape') as f:
        if u'\ufffd' not in f.read():
            return False
    shutil.copy2(backup, path)
    changed.append('відкочено %s з копії: давніша версія зіпсувала в ньому шляхи'
                   % os.path.basename(path))
    return True


def cfg_value(raw):
    """Значення з openmw.cfg так, як його розуміє рушій.

    Шлях у лапках OpenMW екранує амперсандом: `&&` - це `&`, `&"` - лапка.
    Тека «Morrowind & mods» записується як `"...Morrowind && mods..."`, і без
    розекранування ми шукали гру в неіснуючій теці.
    """
    v = raw.strip()
    if len(v) >= 2 and v[0] == '"':
        out_, i = [], 1
        while i < len(v):
            c = v[i]
            if c == '&' and i + 1 < len(v):
                out_.append(v[i + 1])
                i += 2
                continue
            if c == '"':
                break
            out_.append(c)
            i += 1
        return ''.join(out_)
    return v.strip('"')


def data_dirs(lines, cfg_path):
    dirs = []
    for ln in lines:
        s = ln.strip()
        if s.startswith('data='):
            d = cfg_value(s[5:])
            if not os.path.isabs(d):
                d = os.path.join(os.path.dirname(cfg_path), d)
            dirs.append(d)
    return dirs


def all_data_dirs(cfg_path):
    """Усі теки даних, які бачить рушій: з кожного файла ланцюжка і з журналу.

    Читати `data=` з одного файла мало. Гру зазвичай прописано в теці
    гравця, а біля exe лежить сама лише `./resources/vfs-mw`. Хто відкривав
    не той файл, діставав «Тут немає Morrowind.esm» при цілій грі.
    """
    dirs = []
    for p in chain_cfgs(cfg_path):
        dirs += data_dirs(read_cfg(p), p)
    log = engine_log(cfg_path)
    if log:
        dirs += log_values(log, 'Adding data directory')
    return uniq_paths(dirs, want_dir=True)


def find_master(dirs):
    for d in dirs:
        p = os.path.join(d, 'Morrowind.esm')
        if os.path.isfile(p):
            return p
    return None


# --- правка openmw.cfg -------------------------------------------------------

def backup_once(path, changed):
    """Копія файлу перед першою нашою правкою. Повторний запуск її не чіпає."""
    backup = path + '.ukr-backup'
    if os.path.exists(path) and not os.path.exists(backup):
        shutil.copy2(path, backup)
        changed.append('збережено копію ' + os.path.basename(backup))


def rewrite_cfg(cfg_path, mod_dir, remove=False):
    """Прописати (або прибрати) нашу теку і кодування. Повертає, що змінилось."""
    healed = []
    heal_cfg(cfg_path, healed)
    lines = read_cfg(cfg_path)
    target = os.path.normcase(os.path.abspath(mod_dir))
    kept, changed = [], list(healed)
    for ln in lines:
        s = ln.strip()
        if s.startswith('data='):
            d = s[5:].strip().strip('"')
            if not os.path.isabs(d):
                d = os.path.join(os.path.dirname(cfg_path), d)
            if os.path.normcase(os.path.abspath(d)) == target:
                changed.append('прибрано старий запис data=')
                continue          # приберемо, щоб потім дописати останнім
        kept.append(ln)

    if not remove:
        if not any(l.strip().startswith('encoding=') for l in kept):
            # без цього рушій читає cp1251 як win1252 і кирилиця стає мотлохом
            kept.insert(0, ENCODING_LINE)
            changed.append('додано ' + ENCODING_LINE)
        else:
            for i, l in enumerate(kept):
                if l.strip().startswith('encoding=') and l.strip() != ENCODING_LINE:
                    kept[i] = ENCODING_LINE
                    changed.append('виправлено encoding на win1251')
        # У лапках завжди: типовий шлях містить «My Games», а без лапок
        # OpenMW обріже його по пробілу.
        kept.append('data="%s"' % mod_dir)     # останній виграє
        changed.append('дописано data= останнім рядком')

    backup_once(cfg_path, changed)
    write_cfg(cfg_path, kept)
    return changed


def engine_log(cfg_path):
    """Журнал останнього запуску гри.

    Найцінніше джерело, яке в нас є: рушій пише туди те, чого з конфігурації
    гравця не видно. Весь ланцюжок файлів, теку ресурсів, які шрифти він
    насправді вантажив і яким кодуванням читав текст.

    Коли гравець скаржиться, за цими трьома рядками видно все:

        Using Cyrillic font encoding.      кодування взялося
        Using default (English) font ...   текст читається як win1252
        Preferred locales: gmst uk en      мова меню взялася
        Loading font file <ім'я>           оцей шрифт і треба патчити
    """
    for d in [os.path.dirname(cfg_path)] + user_cfg_dirs():
        p = os.path.join(d, 'openmw.log')
        if os.path.isfile(p):
            return p
    return None


def log_values(log_path, mark):
    """Хвости рядків журналу після напису `mark`.

    Рядок має вигляд `[10:42:40.752 *] Loading config file: E:\\...`, тож
    спершу відрізаємо час. Шляхи рушій пише з перемішаними скісними.
    """
    found = []
    for ln in read_cfg(log_path):
        i = ln.find('] ')
        if i < 0:
            continue
        s = ln[i + 2:].strip()
        if s.startswith(mark):
            found.append(os.path.normpath(
                s[len(mark):].strip().replace('/', os.sep)))
    return found


def chain_cfgs(cfg_path):
    """Усі openmw.cfg, які рушій складає в одну конфігурацію.

    Біля exe зазвичай лежить коротенький файл із `config="?userconfig?"`, а
    решта - у теках гравця; momw-configurator додає ще по файлу на профіль.
    Ідемо за рядками `config=` і повертаємо шляхи без повторів, починаючи з
    нашого.

    Самих `config=` не досить. Посилання в них однобічне: від файла біля exe
    до теки гравця. Якщо ми почали з теки гравця, нагору дороги немає, і
    файла біля exe ми просто не побачимо. Тому питаємо ще й журнал: там
    виписано всі файли, які рушій справді прочитав.
    """
    seen, queue, found = set(), [cfg_path], []
    log = engine_log(cfg_path)
    if log:
        queue += log_values(log, 'Loading config file:')
    while queue:
        p = queue.pop(0)
        key = os.path.normcase(os.path.abspath(p))
        if key in seen or not os.path.isfile(p):
            continue
        seen.add(key)
        found.append(p)
        for ln in read_cfg(p):
            s = ln.strip()
            if not s.startswith('config='):
                continue
            val = s[len('config='):].strip().strip('"')
            roots = user_cfg_dirs() if '?userconfig?' in val else [val]
            for root in roots:
                if not os.path.isabs(root):
                    root = os.path.join(os.path.dirname(p), root)
                queue.append(os.path.join(root, 'openmw.cfg'))
    return found


def sync_chain_encoding(cfg_path):
    """Звести `encoding=` в усьому ланцюжку до win1251.

    `data=` з різних файлів складаються, а `encoding=` одне на всю гру, і хто
    кого перекриє, залежить від порядку читання. Через це бувало так: теку з
    перекладом рушій бачив, а текст усе одно читав як win1252 і замість
    кирилиці малював «Íàëàøò.» - бо win1252 стояло в іншому файлі ланцюжка.
    Тому ставимо скрізь однакове значення, і порядок більше не важить.

    Нові рядки нікуди не дописуємо: чіпаємо лише ті файли, де `encoding=` уже
    є і де воно інше.
    """
    changed = []
    for p in chain_cfgs(cfg_path)[1:]:
        heal_cfg(p, changed)
        lines = read_cfg(p)
        hit = [i for i, l in enumerate(lines)
               if l.strip().startswith('encoding=')
               and l.strip() != ENCODING_LINE]
        if not hit:
            continue
        for i in hit:
            lines[i] = ENCODING_LINE
        backup_once(p, changed)
        write_cfg(p, lines)
        changed.append('виправлено encoding у %s' % p)
    return changed


def patched_fonts(mod_dir):
    """Шрифти, у які ми дописали українські літери, за іменами файлів."""
    fdir = os.path.join(mod_dir, 'Fonts')
    return [f[:-4] for f in sorted(safe_listdir_files(fdir))
            if f.lower().endswith('.ttf')]


def safe_listdir_files(path):
    try:
        return [f for f in os.listdir(path)
                if os.path.isfile(os.path.join(path, f))]
    except OSError:
        return []


def font_fallbacks(cfg_path, mod_dir):
    """Показати грі наш шрифт замість растрового.

    Яким шрифтом малювати, гра бере з рядків `fallback=Fonts_Font_0` та
    `Fonts_Font_1`. Майстер налаштування OpenMW переносить їх із
    `Morrowind.ini` як є, а там стоять растрові `magic_cards_regular` і
    `century_gothic_font_regular`. Растровий шрифт - це готова картинка на
    256 знаків західної абетки; дописати в неї кирилицю неможливо.

    Через це гравець діставав порожні місця замість літер, хоч встановлювач
    чесно звітував «Шрифти з українськими літерами: MysticCards»: шрифт ми
    пропатчили, а гра його навіть не відкривала.

    Рядок, що вже вказує на пропатчений нами шрифт, лишаємо як є - саме так
    влаштовані профілі momw-configurator з Pelagiad. Даедричний (`Font_2`)
    не чіпаємо ніколи: у грі це руни, і кирилиці там не місце.
    """
    ours = patched_fonts(mod_dir)
    if not ours:
        return []
    low = {f.lower() for f in ours}
    pick = next((f for f in ours if f.lower() == 'mysticcards'),
                next((f for f in ours if f.lower() == 'pelagiad'), ours[0]))

    changed = []
    for p in chain_cfgs(cfg_path):
        lines = read_cfg(p)
        hit = False
        for i, ln in enumerate(lines):
            s = ln.strip()
            for key in ('fallback=Fonts_Font_0,', 'fallback=Fonts_Font_1,'):
                if not s.lower().startswith(key.lower()):
                    continue
                if s[len(key):].strip().lower() in low:
                    continue                      # уже наш, не чіпаємо
                lines[i] = key + pick
                hit = True
        if hit:
            backup_once(p, changed)
            write_cfg(p, lines)
            changed.append('шрифт меню переведено на %s у %s' % (pick, p))
    return changed


TES3MP_XML = u"""<?xml version="1.0" encoding="UTF-8"?>
<!-- Для TES3MP, зробленого на OpenMW 0.47: той рушій не знає формату
     .omwfont і шукає шрифти саме тут, поруч із openmw.cfg. Сучасний
     OpenMW цього файлу не читає взагалі, тож він нікому не заважає.
     Набір знаків узято з нашого ж %s.omwfont, щоб не просити літер,
     яких у шрифті немає. -->
<MyGUI type="Resource" version="1.1">
%s</MyGUI>
"""
TES3MP_RES = u"""    <Resource type="ResourceTrueTypeFont" name="%s">
        <Property key="Source" value="%s.ttf"/>
        <Property key="Antialias" value="false"/>
        <Property key="TabWidth" value="8"/>
        <Property key="OffsetHeight" value="0"/>
%s    </Resource>
"""


def tes3mp_font(cfg_path, mod_dir, remove=False):
    """Покласти шрифт там, де його шукає TES3MP.

    TES3MP 0.8 зроблено на OpenMW 0.47. Той рушій не знає `.omwfont`, і
    гравець бачив порожні місця замість літер, хоча шрифт ми пропатчили.
    У 0.47 TrueType береться з теки `Fonts` поруч із `openmw.cfg`, де
    лежать `openmw_font.xml` і самі `.ttf`.

    Кладемо завжди, бо перевірити наявність TES3MP надійно важко. Але «шкоди
    немає» тут було неправдою: `Documents\\My Games\\OpenMW\\Fonts` - звичайне
    місце, де гравці тримають власні шрифти й власний `openmw_font.xml`.
    Pelagiad там лежить у багатьох, бо це один із найпопулярніших шрифтів для
    OpenMW. Ми писали поверх без копії, а прибирання потім зносило файл як
    свій, і гравець лишався без нічого.

    Тепер перед кожним записом знімаємо копію (`backup_once`), а чужого
    `openmw_font.xml` не чіпаємо взагалі: підпирати рушій, якого в гравця,
    може, й немає, ціною його налаштувань не варто.
    """
    ours = patched_fonts(mod_dir)
    pick = next((f for f in ours if f.lower() == 'mysticcards'),
                next((f for f in ours if f.lower() == 'pelagiad'),
                     ours[0] if ours else None))
    changed = []
    for cfg in chain_cfgs(cfg_path):
        fdir = os.path.join(os.path.dirname(cfg), 'Fonts')
        xml = os.path.join(fdir, 'openmw_font.xml')
        if remove:
            for p in ours_here(fdir, mod_dir, xml):
                os.remove(p)
                changed.append('прибрано ' + os.path.basename(p))
                restore_once(p, changed)
            if os.path.isdir(fdir) and not os.listdir(fdir):
                os.rmdir(fdir)
            continue
        if not pick:
            continue
        codes = font_codes(mod_dir, pick)
        if codes is None:
            continue
        os.makedirs(fdir, exist_ok=True)
        ttf = os.path.join(fdir, pick + '.ttf')
        backup_once(ttf, changed)
        shutil.copy2(os.path.join(mod_dir, 'Fonts', pick + '.ttf'), ttf)
        if foreign_xml(xml):
            changed.append('чужий openmw_font.xml у %s лишено як є' % fdir)
            continue
        body = ''.join(TES3MP_RES % (name, pick, codes)
                       for name in ('Magic Cards', 'Century Gothic'))
        backup_once(xml, changed)
        with io.open(xml, 'w', encoding='utf-8', newline='\n') as f:
            f.write(TES3MP_XML % (pick, body))
        changed.append('шрифт для TES3MP покладено у %s' % fdir)
    return changed


def glob_ttf(fdir):
    return [os.path.join(fdir, f) for f in safe_listdir_files(fdir)
            if f.lower().endswith('.ttf')]


XML_MARK = u'Для TES3MP'


def foreign_xml(xml):
    """Чи лежить там `openmw_font.xml`, якого писали не ми."""
    if not os.path.isfile(xml):
        return False
    try:
        return XML_MARK not in io.open(xml, encoding='utf-8',
                                       errors='replace').read()
    except OSError:
        return True              # не прочитали - вважаємо чужим, не чіпаємо


def restore_once(path, changed):
    """Вернути файл гравця, якого ми переписали своїм.

    Пару до `backup_once`: та знімає копію перед першим записом, ця кладе її
    назад, коли свій файл ми вже прибрали. Без цього гравець, у якого в теці
    шрифтів лежав власний Pelagiad.ttf, по видаленні лишався без нього.
    """
    backup = path + '.ukr-backup'
    if not os.path.isfile(backup):
        return
    shutil.move(backup, path)
    changed.append('вернено ваш ' + os.path.basename(path))


def ours_here(fdir, mod_dir, xml):
    """Лише ті файли в теці Fonts, які поклали туди ми.

    Тут було `[xml] + glob_ttf(fdir)`, тобто видалення зносило **кожен** .ttf
    із теки шрифтів поруч із openmw.cfg. А саме там гравці тримають власні
    шрифти: `Documents\\My Games\\OpenMW\\Fonts` - звичайне місце для них.
    Людина прибирала переклад і разом із ним губила свої шрифти, яких ми ніколи
    не чіпали.

    Тепер беремо `.ttf` тільки з тими іменами, які є серед наших пропатчених, а
    `openmw_font.xml` - лише коли в ньому стоїть наша помітка.
    """
    names = {n.lower() + '.ttf' for n in patched_fonts(mod_dir)}
    out = [os.path.join(fdir, f) for f in safe_listdir_files(fdir)
           if f.lower() in names]
    if os.path.isfile(xml):
        try:
            text = io.open(xml, encoding='utf-8', errors='replace').read()
        except OSError:
            text = ''
        if XML_MARK in text:
            out.insert(0, xml)
    return out


def font_codes(mod_dir, name):
    """Блок <Codes> з нашого .omwfont, щоб набір знаків був той самий."""
    p = os.path.join(mod_dir, 'Fonts', name + '.omwfont')
    if not os.path.isfile(p):
        return None
    text = io.open(p, encoding='utf-8', errors='replace').read()
    i, j = text.find('<Codes>'), text.find('</Codes>')
    if i < 0 or j < 0:
        return None
    return '        ' + text[i:j + len('</Codes>')].strip() + '\n'


# --- мова меню рушія ---------------------------------------------------------

LOCALE_KEY = 'preferred locales'
LOCALE_LINE = '%s = uk, en' % LOCALE_KEY


def settings_files(cfg_path):
    """Де лежать settings.cfg цієї установки.

    Спершу ті, що виписав журнал: це рівно ті файли, які рушій прочитав.
    Решту добираємо поруч із кожним openmw.cfg ланцюжка. Якщо немає жодного
    (гру ще жодного разу не запускали), створимо у теці гравця.
    """
    found = []
    log = engine_log(cfg_path)
    if log:
        found += [p for p in log_values(log, 'Loading settings file:')
                  if os.path.basename(p).lower() == 'settings.cfg']
    found += [os.path.join(os.path.dirname(p), 'settings.cfg')
              for p in chain_cfgs(cfg_path)]

    seen, have = set(), []
    for p in found:
        key = os.path.normcase(os.path.abspath(p))
        if key not in seen and os.path.isfile(p):
            seen.add(key)
            have.append(p)
    if have:
        return have
    for d in user_cfg_dirs():
        if os.path.isdir(d):
            return [os.path.join(d, 'settings.cfg')]
    return []


def set_locale(path, remove=False):
    """Вписати мову меню в один settings.cfg. Повертає, що змінилось.

    Підписи самого рушія (вкладки налаштувань, написи на кнопках) беруться не
    з гри, а з `l10n/`, і мову для них задає саме цей рядок. Без нього гравець
    із англійською Windows бачить гру українською, а меню рушія - англійською.
    """
    changed = []
    heal_cfg(path, changed)
    lines = read_cfg(path) if os.path.isfile(path) else []
    at = [i for i, l in enumerate(lines)
          if l.strip().lower().startswith(LOCALE_KEY)]

    if remove:
        keep = [l for i, l in enumerate(lines)
                if i not in at or l.strip() != LOCALE_LINE]
        if len(keep) == len(lines):
            return changed
        lines = keep
        note = 'прибрано мову меню з %s' % path
    elif at:
        if lines[at[0]].strip() == LOCALE_LINE:
            return changed
        for i in at:
            lines[i] = LOCALE_LINE
        note = 'виправлено мову меню у %s' % path
    else:
        head = [i for i, l in enumerate(lines) if l.strip() == '[General]']
        if head:
            lines.insert(head[0] + 1, LOCALE_LINE)
        else:
            lines += ['', '[General]', LOCALE_LINE]
        note = 'додано мову меню у %s' % path

    backup_once(path, changed)
    changed.append(note)
    write_cfg(path, lines)
    return changed


def text_fallbacks(cfg_path, mod_dir, remove=False):
    """Перекласти тексти, що живуть у самому openmw.cfg, а не в плагінах.

    Питання для створення класу (`fallback=Question_1_Question,...`) і
    повідомлення про новий рівень (`fallback=Level_Up_Level2,...`) рушій бере
    з рядків `fallback=`, які майстер переносить з Morrowind.ini. Жоден
    плагін їх не містить, тож переклад гри їх не торкався, і анкета на старті
    лишалася англійською.

    Міняємо значення на місці й лише тоді, коли воно дослівно збігається з
    англійським оригіналом: чужих правок не чіпаємо. Вилучення робить
    навпаки, повертає оригінал там, де стоїть наш переклад.
    """
    src = None
    for root in (mod_dir, payload_root()):
        p = os.path.join(root, 'tools', 'fallback', 'uk_fallback.json')
        if os.path.isfile(p):
            src = p
            break
    if not src:
        return []
    with io.open(src, encoding='utf-8') as f:
        table = dict((k, v) for k, v in json.load(f).items()
                     if not k.startswith('_'))

    changed = []
    for p in chain_cfgs(cfg_path):
        lines = read_cfg(p)
        n = 0
        for i, ln in enumerate(lines):
            s = ln.strip()
            if not s.startswith('fallback=') or ',' not in s:
                continue
            key, value = s[len('fallback='):].split(',', 1)
            row = table.get(key.strip())
            if not row:
                continue
            have, want = (row['uk'], row['en']) if remove else (row['en'], row['uk'])
            if value.strip() == have:
                lines[i] = 'fallback=%s,%s' % (key.strip(), want)
                n += 1
        if n:
            backup_once(p, changed)
            write_cfg(p, lines)
            changed.append('%s текстів анкети й нового рівня у %s'
                           % ('повернуто англійських' if remove
                              else 'перекладено %d' % n, p))
    return changed


def set_locale_everywhere(cfg_path, remove=False):
    changed = []
    for p in settings_files(cfg_path):
        changed += set_locale(p, remove=remove)
    return changed


# --- збірка ------------------------------------------------------------------

class _KeepOpen(io.BytesIO):
    """Буфер, який не дає себе закрити.

    Кожен крок загортає наш потік у власний `TextIOWrapper`, а той, коли його
    збирає смітник, закриває буфер під собою. Нам той буфер ще потрібен —
    інакше читання виводу падає з «I/O operation on closed file».
    """

    def close(self):
        pass


class Capture(io.TextIOWrapper):
    """Перехопити вивід кроку, не ламаючи його власне загортання.

    Кожен наш скрипт першою дією робить `io.TextIOWrapper(sys.stdout.buffer)`,
    щоб писати українською. Тому підмінити stdout на StringIO не можна - у неї
    немає `.buffer`. Загортаємо BytesIO: `.buffer` у нього є.
    """

    def __init__(self):
        self._raw = _KeepOpen()
        super().__init__(self._raw, encoding='utf-8', errors='replace',
                         write_through=True)

    def text(self):
        try:
            self.flush()
        except ValueError:                 # крок міг закрити обгортку
            pass
        return self._raw.getvalue().decode('utf-8', 'replace')


def run_steps(mod_dir, steps):
    """Запустити кроки збірки в цьому ж процесі.

    Заморожений exe не є інтерпретатором Python, тож `subprocess` із
    `sys.executable`, як у build.py, тут не працює. Виконуємо скрипти
    через runpy, підмінивши argv.
    """
    ok = True
    results = {}
    saved_argv, saved_cwd, saved_stdout = sys.argv[:], os.getcwd(), sys.stdout
    os.chdir(mod_dir)
    if mod_dir not in sys.path:
        sys.path.insert(0, mod_dir)
    tools = os.path.join(mod_dir, 'tools')
    if tools not in sys.path:
        sys.path.insert(0, tools)
    for label, rel, extra in steps:
        script = os.path.join(mod_dir, rel.replace('/', os.sep))
        name = os.path.basename(rel)
        t0 = time.time()
        step(label, 'run')
        sys.argv = [script] + extra
        buf = Capture()
        try:
            sys.stdout = buf
            runpy.run_path(script, run_name='__main__')
            code = 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if not e.code else 1)
        except Exception as e:                       # noqa: BLE001 - показуємо гравцю
            code = 1
            buf.write('%s: %s\n' % (type(e).__name__, e))
        finally:
            sys.stdout = saved_stdout
        mark = {0: 'ок  ', SKIP_HAVE: 'вже ', SKIP_CANT: 'нема',
                SKIP_NONE: 'нема'}.get(code, 'ЗБІЙ')
        out('  %-11s %-26s %s  %4.1f с'
            % (label, name, mark, time.time() - t0))
        step(label, {0: 'ok'}.get(code, 'skip')
             if code in (0,) + SKIPS else 'fail')
        results[rel + ' '.join(extra)] = code
        if code not in (0,) + SKIPS:
            ok = False
            for ln in buf.text().splitlines()[-12:]:
                out('      ' + ln)
            break
    sys.argv = saved_argv
    os.chdir(saved_cwd)
    return ok, results


# --- головне -----------------------------------------------------------------

def pick_cfg():
    explicit = arg('--cfg')
    if explicit:
        if not os.path.isfile(explicit):
            out('Не бачу файлу: %s' % explicit)
            return None
        return explicit
    found = cfg_candidates()
    if not found:
        return None
    if len(found) == 1:
        return found[0]
    out('Знайдено кілька конфігурацій OpenMW:')
    for i, p in enumerate(found, 1):
        out('  %d) %s' % (i, p))
    while True:
        try:
            choice = input('Котру брати? [1] ').strip() or '1'
        except EOFError:
            return found[0]
        if choice.isdigit() and 1 <= int(choice) <= len(found):
            return found[int(choice) - 1]


# Що саме їде в пакунку. Явний список, а не «усе, крім»: у теці репозиторію
# поруч із джерелами лежать 76 зібраних плагінів модпака - це і 340 зайвих МБ,
# і роздача чужого вмісту разом із даними Bethesda.
PAYLOAD_DIRS = ('tools', 'l10n', 'Fonts', 'Textures', 'recipe')
PAYLOAD_FILES = ('build.py', 'README.md')
SKIP_NAMES = {'base.esm', '__pycache__', '.git', 'installer'}
# .ttf не возимо: Pelagiad має ліцензію SIL OFL із зарезервованою назвою, тож
# змінений файл роздавати не можна. Патчимо шрифт гравця на його ж машині.
SKIP_EXT = ('.pyc', '.bak', '.ttf')
# Ці два — англійські тексти самої гри (сира вигрузка реплік і проза книг).
# .gitignore тримає їх поза репозиторієм саме тому, що це чуже; жоден крок
# збірки їх не читає, тож і в пакунку їм робити нічого.
SKIP_REL = {os.path.join('tools', 'corpus.json'),
            os.path.join('tools', 'books', '_source.json')}


def copy_payload(src, dst, allow=None):
    """Скопіювати джерела перекладу. `allow` — набір дозволених шляхів.

    Під час пакування туди йде список git: саме він проводить межу між нашим
    і чужим. На машині гравця фільтрувати вже нічого — у пакунку лежить готове.
    """
    def ok(rel):
        return allow is None or os.path.normcase(os.path.normpath(rel)) in allow

    n = 0
    for name in PAYLOAD_FILES:
        p = os.path.join(src, name)
        if os.path.isfile(p) and ok(name):
            os.makedirs(dst, exist_ok=True)
            shutil.copy2(p, os.path.join(dst, name))
            n += 1
    for top in PAYLOAD_DIRS:
        root_src = os.path.join(src, top)
        if not os.path.isdir(root_src):
            continue
        for root, dirs, files in os.walk(root_src):
            dirs[:] = [d for d in dirs if d not in SKIP_NAMES]
            rel = os.path.relpath(root, src)
            target = os.path.join(dst, rel)
            os.makedirs(target, exist_ok=True)
            for f in files:
                if f in SKIP_NAMES or f.endswith(SKIP_EXT):
                    continue
                if os.path.join(rel, f) in SKIP_REL or not ok(os.path.join(rel, f)):
                    continue
                shutil.copy2(os.path.join(root, f), os.path.join(target, f))
                n += 1
    return n


def describe(cfg):
    """Що ми знайшли за цією конфігурацією: гру, теки, куди ставитимемо."""
    lines = read_cfg(cfg)
    dirs = all_data_dirs(cfg)
    master = find_master(dirs)
    mod_dir = os.path.join(os.path.dirname(cfg), 'mods', MOD_DIR_NAME)
    return lines, dirs, master, mod_dir


def why_no_openmw():
    """Текст пояснення, коли OpenMW немає. Однаковий у консолі й у вікні."""
    mw = morrowind_exes()
    if mw:
        found = ['OpenMW не знайдено, зате знайдено оригінальний Morrowind:']
        found += ['    ' + p for p in mw]
        found += [
            '',
            'На ньому переклад не запрацює: замість українських літер',
            'будуть порожні квадратики.',
            '',
            'Постав OpenMW, він читає ту саму гру.',
        ]
        return chr(10).join(found)
    return chr(10).join([
        'OpenMW не знайдено, і гри теж не видно.',
        '',
        'Якщо OpenMW стоїть у незвичному місці, вкажи його openmw.cfg',
        'вручну.',
    ])

def game_data_dir(cfg=None):
    """Тека Data Files знайденої гри — те, що потрібно новому OpenMW.

    Коли конфігурація вже є, гру краще питати в неї: там записано ту саму
    теку, яку відкриває рушій, хай вона лежить де завгодно. Здогади по
    дисках лишаються на випадок, коли OpenMW у людини ще немає. Над усім
    стоїть тека, яку гравець указав сам.
    """
    if GAME_HINT:
        return GAME_HINT
    if cfg and os.path.isfile(cfg):
        master = find_master(all_data_dirs(cfg))
        if master:
            return os.path.dirname(master)
    for exe in morrowind_exes():
        d = os.path.join(os.path.dirname(exe), 'Data Files')
        if os.path.isfile(os.path.join(d, 'Morrowind.esm')):
            return d
    return None


def engine_here(cfg=None):
    """Чи видно сам рушій, а не лише покинуту після нього конфігурацію.

    Гравець прибрав теку OpenMW, а ми далі казали «уже є»: конфігурація в
    «My Games» нікуди не зникає, і ми вважали її за доказ.
    """
    return bool((cfg and engine_font_dirs(cfg)) or openmw_exes())


def install_engine():
    """Завантажити й поставити OpenMW, тоді налаштувати його під знайдену гру.

    Повертає шлях до створеного openmw.cfg або None. Потрібне лише тоді, коли
    OpenMW у людини ще немає: наявний ми не чіпаємо.
    """
    import engine

    data = game_data_dir()
    if not data:
        out('Не знайшов гру.')
        out('Купи й постав Morrowind (Steam або GOG), тоді запусти ще раз.')
        return None

    out('Гра: %s' % data)
    step('рушій', 'run')
    try:
        name, url, size, tag = engine.latest_windows_build()
    except Exception as e:                     # noqa: BLE001 - мережа
        out('Не вдалося спитати GitHub про OpenMW: %s' % e)
        step('рушій', 'fail')
        return None

    out('Завантажую OpenMW %s (%.0f МБ)...' % (tag.replace('openmw-', ''),
                                               size / 1048576.0))
    tmp = os.path.join(os.environ.get('TEMP', '.'), name)
    try:
        engine.download(url, tmp, size,
                        lambda p: out('  %d%%' % p) if p % 20 == 0 else None)
    except Exception as e:                     # noqa: BLE001 - мережа
        out('Завантаження не вдалося: %s' % e)
        step('рушій', 'fail')
        return None

    # UKR_PROGRAMFILES потрібен пісочниці: сам PROGRAMFILES підмінити не
    # можна, бо Windows виставляє його кожному процесові наново.
    base = (os.environ.get('UKR_PROGRAMFILES')
            or os.environ.get('PROGRAMFILES') or r'C:\Program Files')
    target = os.path.join(base, 'OpenMW')
    out('Ставлю у %s' % target)
    try:
        code = engine.silent_install(tmp, target)
    except PermissionError as e:
        out('OpenMW не встановлено: %s' % e)
        out('Спробуй ще раз і дай дозвіл.')
        step('рушій', 'fail')
        return None
    except OSError as e:
        out('OpenMW не встановлено: %s' % e)
        step('рушій', 'fail')
        return None
    if code != 0:
        out('Встановлення повернуло код %s' % code)

    exe = engine.find_engine(target)
    if not exe:
        out('Не бачу openmw.exe після встановлення.')
        step('рушій', 'fail')
        return None
    out('Рушій: %s' % exe)

    cfg = new_cfg_path()
    engine.bootstrap_config(exe, data, cfg, on_line=lambda m: out('  ' + m))
    out('Налаштування: %s' % cfg)
    # Коли «Документів» на машині кілька (OneDrive і тека поруч), показуємо
    # решту: якщо рушій усе одно читає не наш файл, це видно одразу зі звіту.
    others = [d for d in user_cfg_dirs()
              if os.path.normcase(os.path.join(d, 'openmw.cfg'))
              != os.path.normcase(cfg)
              and os.path.basename(os.path.dirname(d)).lower() == 'my games']
    for d in others:
        out('  є й інша тека налаштувань: %s' % d)
    step('рушій', 'ok')
    return cfg


def install_modlist(cfg):
    """Поставити моди з профілю автора й відтворити сам профіль.

    Найдовший крок: моди важать десятки гігабайтів, і тягне їх `umo`, рідний
    завантажувач Modding-OpenMW. Ми називаємо йому саме ті моди, що стоять у
    профілі, а тоді складаємо профіль із рецепта.
    """
    import mods as modlist

    step('моди', 'run')
    tools = modlist.fetch_tools(out)
    if not tools:
        step('моди', 'fail')
        return 1
    out('Інструменти: %s' % tools)

    need = modlist.profile_mods(payload_root())
    if not need:
        out('У пакунку немає рецепта модліста.')
        step('моди', 'fail')
        return 1

    mods_dir = modlist.umo_dirs()
    if not mods_dir:
        out('umo ще не налаштований. Зараз він відкриє власне вікно.')
        out('Спершу увійди в Nexus у браузері, тоді вкажи теку для модів.')
        where, free = modlist.suggest_mods_dir()
        if where:
            out('Раджу %s, там вільно %.0f ГБ. Моди займуть близько 80 ГБ.'
                % (where, free / 1073741824.0))
        out('З рештою питань погоджуйся.')
        modlist.setup_umo(tools)
        mods_dir = modlist.umo_dirs()
    if not mods_dir:
        out('umo так і не налаштувався.')
        # Саме reconfig, а не setup: setup реєструє umo обробником посилань
        # nxm, а питання задає лише принагідно, коли налаштувань ще немає.
        out('Запусти umo.exe reconfig у теці з інструментами '
            'і пройди питання.')
        step('моди', 'fail')
        return 1
    out('Моди підуть у %s' % mods_dir)

    out('Треба %d модів.' % len(modlist.mod_items(need, payload_root())))
    out('З преміумом на Nexus вони завантажаться самі.')
    out('Без преміуму umo відкриватиме сторінки по черзі, і кожен файл '
        'забираєш сам.')

    def count(have, total):
        step('моди', 'run', '%d з %d' % (have, total))

    skips = modlist.skip_mods(payload_root())
    if not modlist.install_lists(tools, need, skips, out, payload_root(),
                                 mods_dir, count):
        step('моди', 'fail')
        return 1

    _, _, master, _ = describe(cfg)
    game = os.path.dirname(master) if master else game_data_dir()
    if not game:
        out('Не знайшов теки гри.')
        step('моди', 'fail')
        return 1

    if not modlist.write_profile(payload_root(), cfg, mods_dir, game, out,
                                 tools):
        step('моди', 'fail')
        return 1
    step('моди', 'ok')
    return 0


def uninstall_from(cfg):
    lines, dirs, master, mod_dir = describe(cfg)
    install_voice(cfg, mod_dir, 'none')
    for note in rewrite_cfg(cfg, mod_dir, remove=True):
        out('  ' + note)
    for note in set_locale_everywhere(cfg, remove=True):
        out('  ' + note)
    for note in text_fallbacks(cfg, mod_dir, remove=True):
        out('  ' + note)
    for note in tes3mp_font(cfg, mod_dir, remove=True):
        out('  ' + note)
    if os.path.isfile(os.path.join(mod_dir, MARKER)):
        shutil.rmtree(mod_dir, ignore_errors=True)
        out('  вилучено теку перекладу')
    elif os.path.isdir(mod_dir):
        out('  теку лишено: там щось не наше')
    out()
    out('Готово. Гра знову англійською.')
    return 0


def modlist_drift(lines):
    """Скільки модів рецепта немає у встановленому профілі.

    Людина, яка оновлює тільки переклад, інакше не дізналася б, що в новій
    версії набір модів інший. Повертає (бракує, усього). Нуль і нуль, якщо
    цей профіль узагалі не наш.
    """
    import mods as modlist

    need = modlist.profile_mods(payload_root())
    want = {os.path.join(name, cat, mod).lower()
            for name in need for cat, mod in need[name]}
    if not want:
        return 0, 0

    have = set()
    for line in lines:
        s = line.strip()
        if not s.startswith('data='):
            continue
        d = s[5:].strip().strip('"').lower()
        # Межа обов'язкова: інакше WeaponSheathing зарахував би себе
        # замість WeaponSheathingAdditions, бо є його початком.
        tail = d + os.sep
        for w in want:
            if (os.sep + w + os.sep) in tail:
                have.add(w)
    if not have:
        return 0, 0                      # профіль не наш, мовчимо
    return len(want - have), len(want)


def install_to(cfg):
    lines, dirs, master, mod_dir = describe(cfg)
    if not master:
        out('Тут немає Morrowind.esm. Нема чого перекладати.')
        out('Спершу пройди майстер налаштування OpenMW і вкажи йому гру.')
        return 2

    # Прибираємо попередню версію: інакше файл-тінь, якого вже немає в новій
    # збірці, лишиться в теці й далі перекриватиме справжній плагін мода.
    hero = hero_choice(mod_dir)          # до прибирання: у старому config.json
    vmode = voice_choice(mod_dir)
    if os.path.isfile(os.path.join(mod_dir, MARKER)):
        shutil.rmtree(mod_dir, ignore_errors=True)
        out('Прибрано попередню версію.')
    elif os.path.isdir(mod_dir) and os.listdir(mod_dir):
        out('У теці вже щось є, і воно не наше. Не чіпаю.')
        out('  %s' % mod_dir)
        return 1

    out('Розпаковую переклад...')
    os.makedirs(mod_dir, exist_ok=True)
    io.open(os.path.join(mod_dir, MARKER), 'w', encoding='utf-8').write(APP)
    n = copy_payload(payload_root(), mod_dir)
    out('  файлів: %d' % n)

    # звідси наші скрипти знають, який модліст читати
    with io.open(os.path.join(mod_dir, 'config.json'), 'w', encoding='utf-8') as f:
        json.dump({'openmw_cfg': cfg, 'hero': hero, 'voice': vmode}, f, ensure_ascii=False, indent=1)
    out('Герой: %s (щоденник у цьому роді)' % ('жінка' if hero == 'female' else 'чоловік'))

    out()
    out('Збираю. Це кілька хвилин.')
    fonts = font_steps(cfg)
    built, results = run_steps(mod_dir, fonts + STEPS)
    if not built:
        out()
        out('Збірка не вдалася. Гру не змінено.')
        return 1

    # Який шрифт гра малює насправді, знає тільки вона. Тому кажемо прямо, що
    # вдалося, а що ні: якщо непропатченим лишився саме той, гравець побачить
    # порожні квадратики, і краще, щоб він знав, про що писати.
    fdir = os.path.join(mod_dir, 'Fonts')
    done = {f[:-4].lower() for f in (os.listdir(fdir) if os.path.isdir(fdir) else [])
            if f.lower().endswith('.ttf')}
    asked = [step[2][1] for step in fonts]
    codes = {step[2][1]: results.get(step[1] + ' '.join(step[2]))
             for step in fonts}
    left = [x for x in asked
            if x.lower() not in done and codes.get(x) != SKIP_HAVE]
    if done:
        out()
        out('Шрифти з українськими літерами: %s'
            % ', '.join(sorted(x for x in asked if x.lower() in done)))
    if left:
        out('Без кирилиці: %s' % ', '.join(left))
    if not done:
        out()
        out('! УВАГА: не вдалося пропатчити жодного шрифту.')
        out('! Замість українських літер будуть порожні місця.')
        if not fonts:
            # Найчастіше так буває, коли рушій стоїть у незвичному місці, а
            # гру ще жодного разу не запускали. Один запуск лишає openmw.log,
            # і з нього ми вже дізнаємось, де рушій, без усяких здогадів.
            out('! Теки зі шрифтами рушія не видно. Запусти гру один раз,')
            out('! а тоді постав переклад ще раз: буде з чого її знайти.')
        out('! Напиши про це автору перекладу разом із цим виводом.')

    out()
    out('Прописую в openmw.cfg:')
    for note in rewrite_cfg(cfg, mod_dir):
        out('  ' + note)
    for note in sync_chain_encoding(cfg):
        out('  ' + note)
    for note in font_fallbacks(cfg, mod_dir):
        out('  ' + note)
    for note in tes3mp_font(cfg, mod_dir):
        out('  ' + note)
    for note in set_locale_everywhere(cfg):
        out('  ' + note)
    for note in text_fallbacks(cfg, mod_dir):
        out('  ' + note)

    for note in verify_cfg(cfg, mod_dir):
        out(note)

    install_voice(cfg, mod_dir, vmode)

    short, total = modlist_drift(lines)
    if short:
        out()
        out('У цій версії набір модів інший: бракує %d із %d.' % (short, total))
        out('Щоб дібрати їх, запусти ще раз і вибери варіант із модами.')
    return 0


def verify_cfg(cfg_path, mod_dir):
    """Перечитати написане й сказати, якщо воно не в силі.

    Найчастіша скарга - «шрифт крякозябли». Це не шрифт: це `encoding=` не
    win1251, і рушій читає нашу cp1251 як win1252. Таке буває не з нашої
    вини: майстер налаштування OpenMW перезаписує `openmw.cfg` і може
    посунути або згубити наші рядки. Тому після всіх правок читаємо файли
    наново й кажемо прямо, що саме не так і що з цим робити.
    """
    notes = []
    enc = [l.strip() for p in chain_cfgs(cfg_path) for l in read_cfg(p)
           if l.strip().startswith('encoding=')]
    if not enc:
        notes.append('! УВАГА: рядка encoding= немає ні в одному файлі.')
    elif any(e != ENCODING_LINE for e in enc):
        notes.append('! УВАГА: десь у ланцюжку лишилося %s.'
                     % ', '.join(sorted(set(e for e in enc
                                            if e != ENCODING_LINE))))
    if notes:
        notes.append('! Без encoding=win1251 замість кирилиці буде мотлох')
        notes.append('! на кшталт «Íàëàøò». Впиши рядок у openmw.cfg рукою.')

    target = os.path.normcase(os.path.abspath(mod_dir))
    ours = [i for i, d in enumerate(all_data_dirs(cfg_path))
            if os.path.normcase(os.path.abspath(d)) == target]
    if not ours:
        notes.append('! УВАГА: нашої теки немає серед data=. Переклад не')
        notes.append('! завантажиться. Напиши про це автору з цим виводом.')

    if notes:
        notes.insert(0, '')
    else:
        notes.append('')
        notes.append('Перевірено: encoding=win1251 у силі, теку видно.')
    return notes


# Стать героя: від неї залежить рід у щоденнику («я знайшов» / «я знайшла»).
# Репліки NPC зважають на стать самі (patch_gender.py). Вікно ставить це
# значення, консоль - прапорець --hero female.
HERO = None


def hero_choice(mod_dir=None):
    if '--hero' in sys.argv:
        return 'female' if arg('--hero', '').lower().startswith(('f', 'ж')) else 'male'
    if HERO:
        return HERO
    return previous_hero(mod_dir) or 'male'


def previous_hero(mod_dir):
    """Вибір із минулого встановлення, щоб оновлення його не скидало."""
    try:
        return json.load(io.open(os.path.join(mod_dir, 'config.json'), encoding='utf-8')).get('hero')
    except (OSError, ValueError, TypeError):
        return None


# Озвучка: none / dub / voiceover (installer/voice.py). Вікно ставить це
# значення, консоль - прапорець --voice.
VOICE = None


def voice_choice(mod_dir=None):
    if '--voice' in sys.argv:
        v = arg('--voice', 'none').lower()
        return {'dub': 'dub', 'дубляж': 'dub', 'voiceover': 'voiceover', 'закадровий': 'voiceover'}.get(v, 'none')
    if VOICE:
        return VOICE
    try:
        return json.load(io.open(os.path.join(mod_dir, 'config.json'), encoding='utf-8')).get('voice') or 'none'
    except (OSError, ValueError, TypeError):
        return 'none'


def install_voice(cfg, mod_dir, mode):
    """Поставити, переставити чи прибрати озвучку. Повертає 0 або 1.

    Сценарії, заради яких воно так влаштоване:
      * не сподобалось - «без озвучки» повертає голоси акторів: прибирає теку,
        рядок у openmw.cfg і завантажений архів (місце на диску);
      * дубляж <-> закадровий - з архіву, що вже лежить у кеші, без нового
        завантаження;
      * оновлення перекладу з тим самим вибором - нічого не робимо, якщо
        пакет на сервері не змінився (і без мережі теж);
      * обрив завантаження чи збій змішування - попередня озвучка лишається
        як була: нова тека збирається поруч і підміняє стару лише готовою.
    """
    import voice
    import engine
    vdir = voice.voice_dir(cfg)
    zpath = voice.cache_zip(cfg)
    if mode == 'none':
        removed = voice.remove(vdir)
        if os.path.isfile(zpath):
            shutil.rmtree(os.path.dirname(zpath), ignore_errors=True)
        write_cfg(cfg, voice.set_data_line(read_cfg(cfg), vdir, mod_dir, remove=True))
        if removed:
            out('Озвучку вилучено, в грі знову голоси акторів.')
        return 0
    word = 'дубляж' if mode == 'dub' else 'закадровий переклад'
    state = voice.read_state(os.path.join(vdir, voice.MARKER)) or {}
    tag = voice.remote_tag()
    have_zip = os.path.isfile(zpath)
    zip_state = voice.read_state(zpath + '.json') or {}
    fresh_zip = have_zip and (tag is None or zip_state.get('tag') == tag)
    if state.get('mode') == mode and (tag is None or state.get('tag') == tag):
        write_cfg(cfg, voice.set_data_line(read_cfg(cfg), vdir, mod_dir))
        out('Озвучка вже стоїть (%s), пропускаю.' % word)
        return 0
    out()
    new_dir = vdir + '.new'
    try:
        if not fresh_zip:
            if tag is None and not have_zip:
                raise OSError('нема зв\'язку з сервером')
            voice.fetch(zpath, out, engine.download)
            voice.write_state(zpath + '.json', {'tag': tag})
        else:
            out('Беру озвучку з кешу, без завантаження.')
        voice.unpack(zpath, new_dir, out)
        if mode == 'voiceover':
            sys.path.insert(0, os.path.join(mod_dir, 'tools'))
            import bsa
            skip = {os.path.normcase(os.path.abspath(d)) for d in (vdir, new_dir, mod_dir)}
            dirs = [d for d in all_data_dirs(cfg) if os.path.normcase(os.path.abspath(d)) not in skip]
            voice.make_voiceover(new_dir, dirs, bsa.archives(cfg, dirs), out)
        voice.write_state(os.path.join(new_dir, voice.MARKER),
                          {'mode': mode, 'tag': tag or zip_state.get('tag')})
        voice.swap_in(new_dir, vdir)
    except Exception as e:                       # noqa: BLE001 - без озвучки гра однаково працює
        shutil.rmtree(new_dir, ignore_errors=True)
        out('Озвучку поставити не вдалося: %s' % e)
        if state:
            out('Лишаю попередню (%s).' % ('дубляж' if state.get('mode') == 'dub' else 'закадровий'))
        else:
            out('Переклад поставлено, грати можна й без неї.')
        return 1
    write_cfg(cfg, voice.set_data_line(read_cfg(cfg), vdir, mod_dir))
    out('Озвучка: %s. Повернути голоси акторів: вибери «без» і натисни «Змінити озвучку»,'
        ' або вимкни теку %s у лаунчері.' % (word, voice.DIR_NAME))
    return 0


def change_voice(cfg):
    """Лише озвучка, без перезбирання перекладу (вікно: «Змінити озвучку»,
    консоль: --voice-only --voice dub|voiceover|none)."""
    _, _, _, mod_dir = describe(cfg)
    if not os.path.isfile(os.path.join(mod_dir, MARKER)):
        out('Спершу постав переклад: озвучка ставиться поверх нього.')
        return 1
    mode = voice_choice()
    code = install_voice(cfg, mod_dir, mode)
    if code == 0:
        cp = os.path.join(mod_dir, 'config.json')
        try:
            conf = json.load(io.open(cp, encoding='utf-8'))
        except (OSError, ValueError):
            conf = {'openmw_cfg': cfg}
        conf['voice'] = mode
        with io.open(cp, 'w', encoding='utf-8') as f:
            json.dump(conf, f, ensure_ascii=False, indent=1)
    return code


def installed_voice(cfg):
    """Що з озвучки стоїть зараз: none / dub / voiceover."""
    import voice
    st = voice.read_state(os.path.join(voice.voice_dir(cfg), voice.MARKER))
    return (st or {}).get('mode') or 'none'


def translate_save(mod_dir, save):
    """Перекласти журнал і теми у збереженні, зробленому до перекладу.

    Утиліта лежить у встановленому перекладі (tools/saves/translate_save.py)
    і читає вже перекладені плагіни, тож переклад має бути встановлений.
    Пише поруч новий файл, оригінал не чіпає.
    """
    script = os.path.join(mod_dir, 'tools', 'saves', 'translate_save.py')
    if not os.path.isfile(script):
        out('Спершу встанови переклад: утиліти збережень ще нема в %s' % mod_dir)
        return 1
    if not save or not os.path.isfile(save):
        out('Не знайдено збереження: %s' % save)
        return 1
    saved_argv, saved_cwd = sys.argv[:], os.getcwd()
    os.chdir(mod_dir)
    for p in (mod_dir, os.path.join(mod_dir, 'tools')):
        if p not in sys.path:
            sys.path.insert(0, p)
    sys.argv = [script, os.path.abspath(os.path.join(saved_cwd, save))]
    try:
        runpy.run_path(script, run_name='__main__')
        code = 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if not e.code else 1)
    finally:
        sys.argv = saved_argv
        os.chdir(saved_cwd)
    return code


def check_libs():
    """Чи є в exe бібліотеки, які потрібні крокам збірки.

    Кроки йдуть через runpy, тож PyInstaller їхніх імпортів не бачить. CI
    запускає exe з `--check-libs`: 26.12.2026 вийшов exe без Pillow, і
    встановлення падало на кроці мап уже в гравців.
    """
    bad = []
    try:
        from fontTools.ttLib import TTFont  # noqa: F401
    except ImportError as e:
        bad.append('fontTools: %s' % e)
    try:
        from PIL import Image, DdsImagePlugin, ImageFont  # noqa: F401
    except Exception as e:                       # noqa: BLE001
        bad.append('Pillow: %s' % e)
    try:
        import numpy  # noqa: F401
        import soundfile as sf
        if 'MP3' not in sf.available_formats():
            bad.append('soundfile: без MP3')
    except Exception as e:                       # noqa: BLE001
        bad.append('numpy/soundfile (закадрова озвучка): %s' % e)
    for b in bad:
        out('НЕМА  ' + b)
    if not bad:
        out('бібліотеки на місці: fontTools, Pillow (DDS), numpy, soundfile (MP3)')
    return 1 if bad else 0


def main():
    if '--check-libs' in sys.argv:
        return check_libs()
    out('=' * 62)
    out(' %s' % APP)
    out(' %s' % version_line())
    out('=' * 62)
    out()

    dry = '--dry-run' in sys.argv
    cfg = pick_cfg()
    if not cfg:
        out(why_no_openmw())
        return 2

    lines, dirs, master, mod_dir = describe(cfg)
    out('Конфігурація OpenMW : %s' % cfg)
    out('Гра                 : %s' % (master or 'не знайдено'))
    out('Тек із даними       : %d' % len(dirs))
    out('Ставимо у           : %s' % mod_dir)
    out()

    if '--translate-save' in sys.argv:
        return translate_save(mod_dir, arg('--translate-save'))

    if '--voice-only' in sys.argv:
        if dry:
            out('(пробний запуск) змінив би лише озвучку на %s' % voice_choice())
            return 0
        return change_voice(cfg)

    if '--uninstall' in sys.argv:
        if dry:
            out('(пробний запуск) прибрав би теку і рядок data=')
            return 0
        return uninstall_from(cfg)

    if dry:
        out('(пробний запуск) розпакував би переклад, зібрав і прописав data=')
        return 0

    code = install_to(cfg)
    if code:
        return code

    out()
    out('=' * 62)
    out(' Готово. Запускай OpenMW як звичайно.')
    out('=' * 62)
    out()
    out('Якщо переставити теки на вкладці Data Files у лаунчері OpenMW,')
    out('гра знову стане англійською. Тоді запусти цей файл ще раз.')
    out()
    out('Щоб відкотити: ukrainizer-setup.exe --uninstall')
    return 0


# Аргументи, що означають «працюємо в консолі». Без жодного з них людина,
# найпевніше, просто двічі клацнула файл — тоді відкриваємо вікно.
CLI_FLAGS = ('--cfg', '--uninstall', '--dry-run', '--no-pause', '--console', '--check-libs',
             '--translate-save', '--hero', '--voice', '--voice-only')


if __name__ == '__main__':
    if not any(a in CLI_FLAGS or a.startswith('--cfg=') for a in sys.argv[1:]):
        import gui
        sys.exit(gui.run())
    try:
        code = main()
    except KeyboardInterrupt:
        out('\nПерервано.')
        code = 130
    if sys.stdout.isatty() and '--no-pause' not in sys.argv:
        try:
            input('\nНатисни Enter, щоб закрити...')
        except EOFError:
            pass
    sys.exit(code)

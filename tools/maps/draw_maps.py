# -*- coding: utf-8 -*-
"""Перемалювати підписи на мапах у книжках українською.

Навіщо
------
Мапи в книжках OAAB («Мапа Балмори», «Західний Гаш» тощо) - це картинки, і
підписи на них англійські, хоч книжка довкола вже українська. Чужих картинок
ми не роздаємо, тож малюємо на машині гравця, як і плагіни: беремо його ж
текстуру, стираємо англійський підпис і пишемо український.

Як намальовано мапи
-------------------
Чорнило живе лише в альфа-каналі: чорні лінії поверх прозорого тла, крізь яке
видно сторінку книжки. Тож стерти підпис - це обнулити альфу, а написати -
покласти чорні літери з альфою. Підбирати колір паперу не треба.

Стираємо лише літери (див. erase): пляма, що вся лежить у рамці підпису, -
це літери; у плямі, злиплій із будинком чи берегом, лишаємо лінії, що
виходять за рамку або задовгі для літери. Український підпис пишемо
Palatino Linotype - класичною антиквою з Windows, найближчою до шрифту мап
(сам файл шрифту не роздаємо, беремо з системи гравця), з легкою розрядкою.
Довкола літер мапа на піксель розступається, як на друкованих мапах.

Дані
----
`tools/maps/*.json`: шлях текстури -> список підписів. Підпис має рамку
`box` [x0, y0, x1, y1] у пікселях текстури, англійський текст `en` (рядки
через \\n), український `uk` і кут `angle` у градусах (проти годинникової).
Необов'язкові: `parts` - стирати не всю рамку, а лише ці (коли поруч
будинок); `erase` - додаткові рамки, де теж стерти чорнило; `wipe` - рамки,
де стерти все без розбору (літера, злипла з будинком; п'ятий елемент
`"flat"` - заповнити рамку від країв, коли довкола літер м'яка тінь); `align: left` -
рівняти за лівим краєм (легенда), `align: right` - за правим; `stretch` - розтягти
напис на всю рамку (шапка газети з високими вузькими літерами); `curved` - підпис іде дугою (`arc_pts` -
три точки середньої лінії, якщо дугу не знайдено самотужки).

Кегль `cap`, переноси `lines`, місце `at` і дугу `arc` пише
`tools/maps/layout.py` (запускаємо в розробці, потрібен numpy): він міряє
кегль оригіналу і шукає місце, де український підпис найменше накриває
малюнок. Без цих полів крок малює в рамці оригіналу.

    py tools/maps/draw_maps.py            # намалювати все
    py tools/maps/draw_maps.py --check    # лише знайти текстури, нічого не писати
    py tools/maps/draw_maps.py --only Balmora_citymap --out <тека>
"""
import collections
import glob
import io
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import bsa  # noqa: E402
import paths  # noqa: E402

# Лише Pillow, без numpy: крок біжить і в exe встановлювача, а тягнути туди
# двадцять мегабайтів numpy заради шістнадцяти картинок не варто.
# Без Pillow мапи лишаються англійськими, але решта перекладу ставиться:
# 26.12.2026 його забули покласти в exe, і через один цей крок у гравців
# не встановлювалося нічого.
try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont  # noqa: E402
except ImportError:
    print('Нема бібліотеки Pillow: мапи в книжках лишаються англійськими.')
    sys.exit(4)                     # SKIP_CANT: нема з чого

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              errors='replace', write_through=True)
# Шрифт заголовків самої гри (MysticCards), якому крок font дорисував Є І Ї Ґ.
# Модпаки інколи малюють інтерфейс Pelagiad, і тоді MysticCards не патчиться -
# беремо Pelagiad, у нього кирилиця теж є.
_WIN = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
_GAME = [os.path.join(paths.MOD_ROOT, 'Fonts', n) for n in ('MysticCards.ttf', 'Pelagiad.ttf')]
# Два стилі мап. OAAB підписано антиквою - найближча Palatino з Windows.
# Мапи TR, PC і SHotN підписано шрифтом книжок самої гри (Magic Cards), тож
# там беремо наш MysticCards, якому крок font дорисував Є І Ї Ґ.
STYLES = {
    'antiqua': [os.path.join(_WIN, n) for n in ('pala.ttf', 'georgia.ttf', 'times.ttf')] + _GAME,
    'book': _GAME + [os.path.join(_WIN, 'pala.ttf')],
}
FONTS = STYLES['antiqua']
FONT = next((f for f in FONTS if os.path.isfile(f)), FONTS[0])
MAP_STYLE = {}      # текстура -> стиль, з поля "_style" у tools/maps/*.json


# розрядка й обведення: Palatino вузька й світла, MysticCards - ні
STYLE_LOOK = {'antiqua': (0.12, 1), 'book': (0.02, 0)}


def set_style(rel):
    """Шрифт для мапи rel: за її стилем, перший файл, що є на диску."""
    global FONT, TRACK, BOLD
    style = MAP_STYLE.get(rel, 'antiqua')
    cands = STYLES[style]
    FONT = next((f for f in cands if os.path.isfile(f)), cands[0])
    TRACK, BOLD = STYLE_LOOK[style]
    return FONT


SKIP_CANT, SKIP_NONE = 4, 5     # коди build.py / install.py: нема з чого / нема файлу
INK = 24            # альфа, від якої піксель вважаємо чорнилом
PAD = 1             # рамку для стирання трохи розширюємо
ENDS = 0            # подовжити вздовж рядка; 0, бо так стирались береги, - вистає літера, правимо рамку
CRUMB = 40          # шматок літери за рамкою: пляма, не більша за стільки пікселів


def load_labels():
    out = {}
    for p in sorted(glob.glob(os.path.join(HERE, '*.json'))):
        data = json.load(io.open(p, encoding='utf-8'))
        MAP_STYLE.update(data.get('_style', {}))
        for tex, labels in data.items():
            if not tex.startswith('_'):
                out[tex] = labels
    return out


def find_texture(rel, dirs):
    """Остання тека даних, де є rel (регістр не важить), - як у рушія."""
    mine = os.path.normcase(paths.MOD_ROOT)
    found = None
    parts = rel.replace('\\', '/').split('/')
    for d in dirs:
        if os.path.normcase(os.path.abspath(d)) == mine:
            continue
        cur = d
        for part in parts:
            try:
                names = {n.lower(): n for n in os.listdir(cur)}
            except OSError:
                cur = None
                break
            n = names.get(part.lower())
            if n is None:
                cur = None
                break
            cur = os.path.join(cur, n)
        if cur and os.path.isfile(cur):
            found = cur
    return found


_ARCHIVES = None


def open_source(rel, dirs):
    """Оригінал мапи: окремий файл тек даних, а як нема - з BSA (ванільні
    карти провінцій лежать у Morrowind.bsa). Окремий файл має перевагу, як і
    в рушії. Повертає картинку або None."""
    global _ARCHIVES
    # книжка може посилатися на .tga, а рушій бере .dds, якщо такий є:
    # пишемо завжди .dds, а оригінал шукаємо під будь-яким із розширень
    base = os.path.splitext(rel)[0]
    for cand in (rel, base + '.tga', base + '.dds', base + '.bmp'):
        src = find_texture(cand, dirs)
        if src:
            img = Image.open(src)
            img.load()
            return img
    if _ARCHIVES is None:
        try:
            _ARCHIVES = bsa.archives(paths.openmw_cfg(), dirs)
        except OSError:
            _ARCHIVES = []
    return bsa.open_image(_ARCHIVES, rel)


def label_poly(lb, ends=0):
    """Многокутник, який займає підпис: рамка або похилий прямокутник.

    ends - на скільки пікселів подовжити його вздовж рядка: перша й остання
    літери часто трохи вистають за рамку, а поперек рядка рамка має лишатися
    тісною, бо там уздовж підпису йдуть стіни й береги.
    """
    x0, y0, x1, y1 = lb['box']
    ang = float(lb.get('angle', 0))
    if not ang:
        return [(x0 - ends, y0), (x1 + ends, y0), (x1 + ends, y1), (x0 - ends, y1)]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    r = math.radians(ang)
    L = along(lb) / 2 + ends
    H = lb.get('height', 14) / 2
    ux, uy = math.cos(r), -math.sin(r)      # уздовж напису (вісь y донизу)
    vx, vy = math.sin(r), math.cos(r)       # поперек
    return [(cx + sx * L * ux + sy * H * vx, cy + sx * L * uy + sy * H * vy)
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def along(lb):
    """Довжина похилого підпису за його рамкою і висотою рядка."""
    x0, y0, x1, y1 = lb['box']
    r = math.radians(abs(float(lb.get('angle', 0))))
    h = lb.get('height', 14)
    # рамка похилого напису: w = L cos + h sin, висота = L sin + h cos;
    # для крутого нахилу довжину дає висота рамки, для пологого - ширина
    c, s = math.cos(r), math.sin(r)
    if c >= s:
        L = ((x1 - x0) - h * s) / c
    else:
        L = ((y1 - y0) - h * c) / s
    return max(10.0, L)


def _mask(img):
    return bytearray(img.tobytes())


def erase(alpha, polys, longs=None):
    """Стерти літери в многокутниках, а лінії мапи, що крізь них ідуть, лишити.

    Пляма чорнила, що вся лежить у підписі (з невеликими хвостами), - це
    літери, її стираємо цілком. Пляма, злипла з будинком чи берегом, далеко
    виходить за підпис; у ній стираємо лише пікселі, чия лінія (по
    горизонталі, вертикалі чи діагоналі) не тягнеться за межу підпису: стінка
    будинку, що перетинає підпис, виходить за нього, а штрих літери - ні.
    Ще лишаємо довгі прямі (довші за висоту літери): це стінка будинку, що
    торкається літер, а не сама літера. `longs` - така довжина для кожного
    многокутника.
    """
    w, h = alpha.size
    reg = Image.new('L', alpha.size, 0)
    d = ImageDraw.Draw(reg)
    lng = Image.new('L', alpha.size, 0)
    dl = ImageDraw.Draw(lng)
    for k, poly in enumerate(polys):
        d.polygon(poly, fill=255, outline=255)
        dl.polygon(poly, fill=int(longs[k]) if longs else 255, outline=0)
    for _ in range(PAD):
        reg = reg.filter(ImageFilter.MaxFilter(3))
        lng = lng.filter(ImageFilter.MaxFilter(3))
    near = reg.filter(ImageFilter.MaxFilter(7))
    R, N, L = _mask(reg), _mask(near), _mask(lng)
    ink = bytearray(1 if v >= INK else 0 for v in alpha.tobytes())
    comp = bytearray(w * h)     # 0 - не бачили, 1 - літера, 2 - злипла пляма
    gone = bytearray(w * h)
    for start in range(w * h):
        if not (R[start] and ink[start]) or comp[start]:
            continue
        seen, q, out = [start], collections.deque([start]), 0
        comp[start] = 9
        while q:
            i = q.popleft()
            if not N[i]:
                out += 1
            y, x = divmod(i, w)
            for dy in (-1, 0, 1):
                yy = y + dy
                if not 0 <= yy < h:
                    continue
                for dx in (-1, 0, 1):
                    xx = x + dx
                    if 0 <= xx < w:
                        j = yy * w + xx
                        if ink[j] and not comp[j]:
                            comp[j] = 9
                            seen.append(j)
                            q.append(j)
        kind = 1 if out <= CRUMB else 2
        for i in seen:
            comp[i] = kind
            if kind == 1:
                gone[i] = 1
    for i in range(w * h):
        if comp[i] == 2 and R[i] and not crosses(i, ink, R, w, h, L[i] or 255):
            gone[i] = 1
    # від злиплої плями після стирання лишаються уламки - кінчики літер чи
    # обрізки ліній; дрібні прибираємо
    seen = bytearray(w * h)
    for start in range(w * h):
        if comp[start] != 2 or gone[start] or seen[start] or not N[start]:
            continue
        blob, q = [start], collections.deque([start])
        seen[start] = 1
        while q and len(blob) <= CUT_CRUMB:
            i = q.popleft()
            y, x = divmod(i, w)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < h and 0 <= xx < w:
                        j = yy * w + xx
                        if ink[j] and not gone[j] and not seen[j]:
                            seen[j] = 1
                            blob.append(j)
                            q.append(j)
        if len(blob) <= CUT_CRUMB and not q:
            for i in blob:
                gone[i] = 1
    g = Image.frombytes('L', alpha.size, bytes(255 if v else 0 for v in gone))
    # півтони по краю стертих літер теж прибрати, але не край ліній, що лишились
    left = Image.frombytes('L', alpha.size, bytes(255 if (k and not v) else 0
                                                  for k, v in zip(ink, gone)))
    soft = alpha.point(lambda v: 255 if v < INK else 0)
    fringe = ImageChops.multiply(ImageChops.multiply(g.filter(ImageFilter.MaxFilter(3)), soft),
                                 ImageChops.invert(left.filter(ImageFilter.MaxFilter(3))))
    g = ImageChops.lighter(g, fringe)
    return Image.composite(Image.new('L', alpha.size, 0), alpha, g)


CUT_CRUMB = 30  # уламок злиплої з літерами плями, що лишився після стирання
RUN_OUT = 4     # скільки пікселів лінія має пройти за межею підпису, щоб її лишити


def crosses(i, ink, R, w, h, long_run):
    """Чи належить піксель лінії мапи: виходить за підпис або задовга для літери."""
    y0, x0 = divmod(i, w)
    for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
        run = 1
        for sx, sy in ((dx, dy), (-dx, -dy)):
            x, y, out = x0, y0, 0
            while True:
                x += sx
                y += sy
                if not (0 <= x < w and 0 <= y < h) or not ink[y * w + x]:
                    break
                run += 1
                if not R[y * w + x]:
                    out += 1
                    if out >= RUN_OUT:
                        return True
        if (dy == 0 or dx == 0) and run >= long_run:
            # лише біля краю підпису: стінка, що торкається літер, лежить за
            # ними, а злиплі засічки всередині підпису - теж довгі, але свої
            px, py = dy * EDGE, dx * EDGE
            for k in (1, -1):
                x, y = x0 + k * px, y0 + k * py
                if not (0 <= x < w and 0 <= y < h) or not R[y * w + x]:
                    return True
    return False


EDGE = 3        # «біля краю» - за стільки пікселів поперек лінії вже не підпис


SS = 4          # малюємо вчетверо більше і зменшуємо: так рівніші краї
LEAD = 1.38     # відстань між рядками в кеглях великої літери
TRACK = 0.12    # розрядка між літерами, у кеглях: без неї вузька І зливається з Ш
HALO = 1        # на стільки пікселів довкола літер мапа розступається


_RATIO = {}


def font_for(cap):
    """Шрифт, у якого велика літера заввишки cap пікселів (у SS разів більше)."""
    if FONT not in _RATIO:
        b = ImageFont.truetype(FONT, 100).getbbox('H')
        _RATIO[FONT] = (b[3] - b[1]) / 100.0
    return ImageFont.truetype(FONT, max(6, int(round(cap * SS / _RATIO[FONT]))))


def render(lines, cap, align='center', angle=0.0):
    """Підпис як маска 'L' у пікселях текстури; центр маски - центр підпису."""
    f = font_for(cap)
    pitch = cap * LEAD * SS
    track = cap * TRACK * SS
    widths = [sum(f.getlength(ch) for ch in ln) + track * (len(ln) - 1) for ln in lines]
    W = int(max(widths) + 8 * SS)
    H = int(cap * SS + pitch * (len(lines) - 1) + 8 * SS + cap * SS)
    im = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(im)
    for k, (ln, wd) in enumerate(zip(lines, widths)):
        x = 4 * SS if align == 'left' else W - 4 * SS - wd if align == 'right' else (W - wd) / 2
        for ch in ln:       # по літері: розрядка, як у великих літер оригіналу
            d.text((x, 4 * SS + cap * SS + k * pitch), ch, font=f, fill=255,
                   anchor='ls', stroke_width=BOLD, stroke_fill=255)
            x += f.getlength(ch) + track
    bb = im.getbbox() or (0, 0, W, H)
    # по ширині обрізаємо за чорнилом, а по висоті - за кеглем: інакше рядок
    # із «у» чи «р» сідав би вище за сусідній без хвостів (до кратного SS)
    top = 4 * SS - int(cap * 0.5 * SS)
    bot = int(4 * SS + cap * SS + (len(lines) - 1) * pitch + cap * 0.5 * SS)
    x0, y0 = bb[0] // SS * SS, max(0, top) // SS * SS
    x1, y1 = -(-bb[2] // SS) * SS, -(-min(H, bot) // SS) * SS
    im = im.crop((x0, y0, x1, y1)).resize(((x1 - x0) // SS, (y1 - y0) // SS), Image.LANCZOS)
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC, expand=True)
    return im


BOLD = 1        # товщина обведення на збільшеному полотні: +1/4 пікселя до штриха


def render_arc(text, cap, arc, size):
    """Підпис по дузі, як моря й гори на мапах: маска на всю текстуру.

    arc = [cx, cy, r, mid, dir, up]: центр і радіус середньої лінії літер,
    кут середини підпису (градуси, вісь y донизу), напрям читання (+1 - кут
    росте) і куди дивиться верх літер (+1 - від центру, -1 - до центру).
    """
    cx, cy, r, mid, sgn, up = arc
    f = font_for(cap)
    track = cap * TRACK * SS
    adv = [f.getlength(ch) for ch in text]
    total = (sum(adv) + track * (len(text) - 1)) / SS
    layer = Image.new('L', size, 0)
    s = -total / 2
    for ch, a in zip(text, adv):
        w = a / SS
        s_mid = s + w / 2
        th = math.radians(mid) + sgn * s_mid / r
        px, py = cx + r * math.cos(th), cy + r * math.sin(th)
        if ch != ' ':
            g = Image.new('L', (int(a + 8 * SS), int(cap * SS * 2 + 8 * SS)), 0)
            ImageDraw.Draw(g).text((4 * SS, 4 * SS + cap * SS * 1.5), ch, font=f, fill=255,
                                   anchor='ls', stroke_width=BOLD, stroke_fill=255)
            g = g.resize((g.width // SS, g.height // SS), Image.LANCZOS)
            # центр гліфа: посередині ширини, на половині великої літери
            gx, gy = 4 + w / 2, 4 + cap * 1.5 - cap / 2
            # дотична в напрямку читання й поворот так, щоб верх дивився куди треба
            tx, ty = -math.sin(th) * sgn, math.cos(th) * sgn
            ang = -math.degrees(math.atan2(ty, tx))
            big = Image.new('L', (g.width * 3, g.height * 3), 0)
            big.paste(g, (g.width, g.height))
            rot = big.rotate(ang, resample=Image.BICUBIC,
                             center=(g.width + gx, g.height + gy))
            layer = ImageChops.lighter(layer, _shift(rot, px - (g.width + gx), py - (g.height + gy), size))
        s += w + track / SS
    return layer


def _shift(im, dx, dy, size):
    out = Image.new('L', size, 0)
    out.paste(im, (int(round(dx)), int(round(dy))))
    return out


def caps_of(lb):
    if lb.get('cap'):
        return float(lb['cap'])
    if lb.get('angle'):
        return lb.get('height', 14) * 0.62
    x0, y0, x1, y1 = lb['box']
    return (y1 - y0) / len(lb['en'].split('\n')) * 0.66


def place(lb, t, size):
    """Лівий верхній кут маски t для підпису lb."""
    if lb.get('stretch'):
        return lb['box'][0], lb['box'][1]
    if lb.get('at'):
        cx, cy = lb['at']
    else:
        x0, y0, x1, y1 = lb['box']
        cx, cy = (x0 + x1) / 2 + lb.get('dx', 0), (y0 + y1) / 2 + lb.get('dy', 0)
        if lb.get('align') == 'left':
            cx = x0 + lb.get('dx', 0) + t.width / 2
        elif lb.get('align') == 'right':
            cx = x1 + lb.get('dx', 0) - t.width / 2
    px, py = int(round(cx - t.width / 2)), int(round(cy - t.height / 2))
    px = min(max(px, 1), size[0] - t.width - 1)
    py = min(max(py, 1), size[1] - t.height - 1)
    return px, py


def lines_of(lb):
    ln = lb.get('lines')
    if ln and ln.split() == lb['uk'].split():
        return ln.split('\n')
    return lb['uk'].split('\n')


def long_run(lb):
    """Пряма, довша за це, - вже не штрих літери (з запасом на засічки)."""
    n = len(lb['en'].split('\n'))
    per = lb.get('height', 14) if lb.get('angle') else (lb['box'][3] - lb['box'][1]) / float(n)
    return max(10, int(per * 0.9))


def erase_labels(alpha, labels):
    polys, longs = [], []
    for lb in labels:
        extra = lb.get('parts', []) + lb.get('erase', [])
        if 'parts' not in lb:
            polys.append(label_poly(lb, ENDS))
        polys.extend([(x0, y0), (x1, y0), (x1, y1), (x0, y1)] for x0, y0, x1, y1 in extra)
        longs.extend([long_run(lb)] * (len(extra) + ('parts' not in lb)))
    alpha = erase(alpha, polys, longs)
    for r in [r for lb in labels for r in lb.get('wipe', [])]:
        alpha = wipe(alpha, r)
    return alpha


def _diffuse_rgba(img, x0, y0, x1, y1, iters=400):
    """`flat`: рамку заповнюємо дифузією від її країв - м'яка тінь довкола
    берегів плавно тягнеться всередину, без латки й без смуг. Темні лінії на
    краю (будинок, берег) у край не беремо: замість них - медіана решти краю.
    Рахуємо в передмноженому кольорі, щоб прозорі пікселі не темнили колір."""
    import numpy as np
    w, h = img.size
    x0, y0 = max(x0, 1), max(y0, 1)
    x1, y1 = min(x1, w - 2), min(y1, h - 2)
    a = np.asarray(img.convert('RGBA'), dtype=float)
    sub = a[y0 - 1:y1 + 2, x0 - 1:x1 + 2].copy()
    pm = sub.copy()
    pm[..., :3] *= pm[..., 3:4] / 255.0
    edge = np.ones(pm.shape[:2], bool)
    edge[1:-1, 1:-1] = False
    # темне - непрозоре й темне за кольором (на кольоровій мапі непрозоре все)
    dark = edge & (sub[..., 3] >= 128) & (sub[..., :3].sum(-1) < 400)
    ok = edge & ~dark
    if ok.any():
        pm[dark] = np.median(pm[ok], axis=0)
    pm[1:-1, 1:-1] = pm[ok].mean(axis=0) if ok.any() else 0
    for _ in range(iters):
        pm[1:-1, 1:-1] = (pm[:-2, 1:-1] + pm[2:, 1:-1] + pm[1:-1, :-2] + pm[1:-1, 2:]) / 4.0
    al = pm[1:-1, 1:-1, 3:4]
    col = np.where(al > 0, pm[1:-1, 1:-1, :3] * 255.0 / np.maximum(al, 1e-6), 0)
    a[y0:y1 + 1, x0:x1 + 1, :3] = col
    a[y0:y1 + 1, x0:x1 + 1, 3:4] = al
    return Image.fromarray(np.clip(a + 0.5, 0, 255).astype('uint8'), 'RGBA')




def wipe(alpha, rect):
    """Стерти рамку цілком, а тло (м'яку тінь довкола будинків) відновити.

    Для літер, злиплих із будинком: `erase` їх береже як лінію. Кожен стовпчик
    рамки заливаємо від значення над рамкою до значення під нею, щоб тінь
    лишилась; якщо краї дуже різні (там край будинку), - світлішим із них,
    щоб будинок не тягнувся смугою.
    """
    x0, y0, x1, y1 = rect[:4]
    w, h = alpha.size
    px = alpha.load()
    ya, yb = max(y0 - 1, 0), min(y1 + 1, h - 1)
    if rect[4:] == ['flat']:
        rgba = Image.merge('RGBA', (alpha, alpha, alpha, alpha))
        return _diffuse_rgba(rgba, x0, y0, x1, y1).split()[3]
    dark = 128
    edge = [px[x, y] for x in range(x0, x1 + 1) for y in (ya, yb) if px[x, y] < dark]
    fall = int(sum(edge) / len(edge)) if edge else 0
    for x in range(max(x0, 0), min(x1 + 1, w)):
        top, bot = px[x, ya], px[x, yb]
        top = top if top < dark else fall
        bot = bot if bot < dark else fall
        if abs(top - bot) > 48:
            top = bot = min(top, bot)
        for y in range(max(y0, 0), min(y1 + 1, h)):
            t = (y - ya) / float(yb - ya)
            px[x, y] = int(round(top + (bot - top) * t))
    return alpha


ORPHAN = 12     # уламок лінії, що лишився між ореолами, - не більший за стільки пікселів


def drop_orphans(alpha, before, zone):
    """Прибрати дрібні уламки, які ореол відрізав від ліній мапи."""
    w, h = alpha.size
    ink = bytearray(1 if v >= INK else 0 for v in alpha.tobytes())
    was = before.tobytes()
    Z = zone.tobytes()
    seen = bytearray(w * h)
    kill = bytearray(w * h)
    for start in range(w * h):
        if not ink[start] or seen[start] or not Z[start]:
            continue
        blob, q = [start], collections.deque([start])
        seen[start] = 1
        while q and len(blob) <= ORPHAN:
            i = q.popleft()
            y, x = divmod(i, w)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < h and 0 <= xx < w:
                        j = yy * w + xx
                        if ink[j] and not seen[j]:
                            seen[j] = 1
                            blob.append(j)
                            q.append(j)
        # лише те, що раніше було частиною більшої лінії
        if len(blob) <= ORPHAN and not q and all(was[i] >= INK for i in blob):
            for i in blob:
                kill[i] = 1
    k = Image.frombytes('L', alpha.size, bytes(255 if v else 0 for v in kill))
    k = k.filter(ImageFilter.MaxFilter(3))
    return Image.composite(Image.new('L', alpha.size, 0), alpha, k)


def halo(layer):
    m = layer.point(lambda v: 255 if v > 40 else 0)
    for _ in range(HALO):
        m = m.filter(ImageFilter.MaxFilter(3))
    # край твердий: м'який лишав сірі тіні перерізаних ліній
    return m


def wipe_rgba(img, rect):
    """`wipe` для кольору: на деяких мапах довкола літер біла тінь (колір
    білий, а не чорний), і самої альфи мало - лишалися б сірі латки. Колір і
    альфу кожного стовпчика тягнемо від краю над рамкою до краю під нею;
    темну лінію на краю (будинок) не беремо, а беремо другий край."""
    x0, y0, x1, y1 = rect[:4]
    w, h = img.size
    px = img.load()
    ya, yb = max(y0 - 1, 0), min(y1 + 1, h - 1)
    if rect[4:] == ['flat']:
        return _diffuse_rgba(img, x0, y0, x1, y1)

    def dark(p):
        return p[3] >= 128 and (p[0] + p[1] + p[2]) < 300

    for x in range(max(x0, 0), min(x1 + 1, w)):
        top, bot = px[x, ya], px[x, yb]
        if dark(top) and not dark(bot):
            top = bot
        elif dark(bot) and not dark(top):
            bot = top
        elif dark(top) and dark(bot):
            top = bot = (255, 255, 255, 0)
        if abs(top[3] - bot[3]) > 48:
            top = bot = min(top, bot, key=lambda p: p[3])
        for y in range(max(y0, 0), min(y1 + 1, h)):
            t = (y - ya) / float(yb - ya)
            px[x, y] = tuple(int(round(a + (c - a) * t)) for a, c in zip(top, bot))
    return img


def draw(img, labels):
    img = img.convert('RGBA')
    for r in [r for lb in labels for r in lb.get('wipe', [])]:
        img = wipe_rgba(img, r)
    r, g, b, alpha = img.split()
    alpha = erase_labels(alpha, labels)
    layer = Image.new('L', img.size, 0)
    hlayer = Image.new('L', img.size, 0)
    for lb in labels:
        if not lb.get('uk'):
            continue
        if lb.get('arc'):
            t = render_arc(lb['uk'].replace('\n', ' '), caps_of(lb), lb['arc'], img.size)
            layer = ImageChops.lighter(layer, t)
            if lb.get('halo', True):
                hlayer = ImageChops.lighter(hlayer, t)
            continue
        t = render(lines_of(lb), caps_of(lb), lb.get('align', 'center'),
                   float(lb.get('angle', 0)))
        if lb.get('stretch'):
            # шапка газети: високі вузькі літери на всю рамку
            x0, y0, x1, y1 = lb['box']
            t = t.crop(t.getbbox() or (0, 0) + t.size).resize((x1 - x0, y1 - y0), Image.LANCZOS)
            for _ in range(int(lb.get('stretch_bold', 1))):
                t = t.filter(ImageFilter.MaxFilter(3))     # штрих оригіналу товщий
        tmp = Image.new('L', img.size, 0)
        tmp.paste(t, place(lb, t, img.size))
        layer = ImageChops.lighter(layer, tmp)
        if lb.get('halo', True):
            hlayer = ImageChops.lighter(hlayer, tmp)
    # мапа розступається довкола літер, як на справжніх мапах (кольорова
    # мапа - ні: там ореол показав би папір крізь фарбу)
    hl = halo(hlayer)
    before = alpha
    alpha = ImageChops.multiply(alpha, ImageChops.invert(hl))
    alpha = drop_orphans(alpha, before, hl.filter(ImageFilter.MaxFilter(5)))
    # чорна літера з густиною c поверх мапи (колір rgb, альфа a) - звичайне
    # накладання. На прозорому тлі це просто альфа літери; на кольоровій мапі
    # край літери м'яко переходить у фарбу, а не стає чорною плямою.
    import numpy as np
    c = np.asarray(layer, dtype=float) / 255.0
    a = np.asarray(alpha, dtype=float) / 255.0
    out_a = c + a * (1 - c)
    k = np.where(out_a > 0, a * (1 - c) / np.maximum(out_a, 1e-6), 0)
    r, g, b = (Image.fromarray(np.clip(np.asarray(ch, dtype=float) * k + 0.5, 0, 255).astype('uint8'), 'L')
               for ch in (r, g, b))
    alpha = Image.fromarray(np.clip(out_a * 255 + 0.5, 0, 255).astype('uint8'), 'L')
    return Image.merge('RGBA', (r, g, b, alpha))


def save_dds(img, path):
    # без стиснення: DXT розмиває дрібні літери, а мегабайт на мапу - дрібниця
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, format='DDS')


def main():
    only = None
    out_root = paths.MOD_ROOT
    for i, a in enumerate(sys.argv):
        if a == '--only':
            only = sys.argv[i + 1]
        if a == '--out':
            out_root = sys.argv[i + 1]
    check = '--check' in sys.argv
    if not any(os.path.isfile(f) for f in FONTS) and not check:
        print('немає шрифту з кирилицею (%s) - спершу крок font' % ', '.join(FONTS))
        return SKIP_CANT
    dirs, _ = paths.read_modlist()
    done = missing = 0
    for rel, labels in load_labels().items():
        set_style(rel)
        name = os.path.splitext(os.path.basename(rel))[0]
        if only and name != only:
            continue
        img = open_source(rel, dirs)
        if img is None:
            missing += 1      # мода з цією мапою в збірці немає - це не помилка
            continue
        if check:
            print('%-40s %s' % (rel, img.size))
            done += 1
            continue
        res = draw(img, labels)
        save_dds(res, os.path.join(out_root, *rel.split('/')))
        done += 1
    print('мап перемальовано: %d, без оригіналу в збірці: %d' % (done, missing))
    return 0 if done else SKIP_NONE


if __name__ == '__main__':
    sys.exit(main())

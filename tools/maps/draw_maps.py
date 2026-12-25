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

Стираємо все чорнило в рамці підпису (для похилого підпису рамка теж похила) і
ще дрібні шматки літер, що з неї вистають. Перша спроба стирала лише окремі
плями, що цілком лежать у рамці, але літери на цих мапах злипаються з лініями
будинків, і такі підписи лишалися. Тому рамки мусять бути тісними.

Дані
----
`tools/maps/*.json`: шлях текстури -> список підписів. Підпис має рамку
`box` [x0, y0, x1, y1] у пікселях текстури, англійський текст `en` (рядки
через \\n), український `uk` і кут `angle` у градусах (проти годинникової).
Необов'язкові: `size` - кегль, якщо автоматичний не годиться; `parts` -
стирати не всю рамку, а лише ці (рамка кожного рядка, коли поруч будинок);
`erase` - додаткові рамки, де теж стерти чорнило; `align: left` - рівняти
за лівим краєм рамки (легенда); `stretch` - у скільки разів
український підпис може бути ширший за англійський; `dx`, `dy` - зсув.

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
import paths  # noqa: E402

# Лише Pillow, без numpy: крок біжить і в exe встановлювача, а тягнути туди
# двадцять мегабайтів numpy заради шістнадцяти картинок не варто.
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              errors='replace', write_through=True)
# Шрифт заголовків самої гри (MysticCards), якому крок font дорисував Є І Ї Ґ.
# Модпаки інколи малюють інтерфейс Pelagiad, і тоді MysticCards не патчиться -
# беремо Pelagiad, у нього кирилиця теж є.
FONTS = [os.path.join(paths.MOD_ROOT, 'Fonts', n) for n in ('MysticCards.ttf', 'Pelagiad.ttf')]
FONT = next((f for f in FONTS if os.path.isfile(f)), FONTS[0])
SKIP_CANT, SKIP_NONE = 4, 5     # коди build.py / install.py: нема з чого / нема файлу
INK = 24            # альфа, від якої піксель вважаємо чорнилом
PAD = 1             # рамку для стирання трохи розширюємо
CRUMB = 40          # шматок літери за рамкою: пляма, не більша за стільки пікселів


def load_labels():
    out = {}
    for p in sorted(glob.glob(os.path.join(HERE, '*.json'))):
        for tex, labels in json.load(io.open(p, encoding='utf-8')).items():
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


def label_poly(lb):
    """Многокутник, який займає підпис: рамка або похилий прямокутник."""
    x0, y0, x1, y1 = lb['box']
    ang = float(lb.get('angle', 0))
    if not ang:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    r = math.radians(ang)
    L = along(lb) / 2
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


def crumbs(ink, region):
    """Малі плями чорнила за межею області, що її торкаються: хвости літер."""
    w, h = ink.size
    pi, pr = ink.load(), region.load()
    seen = set()
    out = []
    for y in range(h):
        for x in range(w):
            if not pr[x, y]:
                continue
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    sx, sy = x + dx, y + dy
                    if not (0 <= sx < w and 0 <= sy < h) or (sx, sy) in seen:
                        continue
                    if pr[sx, sy] or not pi[sx, sy]:
                        continue
                    # обійти пляму, але не далі за CRUMB пікселів
                    blob, q, big = [], collections.deque([(sx, sy)]), False
                    seen.add((sx, sy))
                    while q:
                        px, py = q.popleft()
                        blob.append((px, py))
                        if len(blob) > CRUMB:
                            big = True
                        for ey in (-1, 0, 1):
                            for ex in (-1, 0, 1):
                                nx, ny = px + ex, py + ey
                                if (0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen
                                        and pi[nx, ny] and not pr[nx, ny]):
                                    seen.add((nx, ny))
                                    q.append((nx, ny))
                    if not big:
                        out.extend(blob)
    return out


def erase(alpha, polys):
    """Стерти все чорнило в многокутниках і літери, що з них трохи вистають."""
    region = Image.new('L', alpha.size, 0)
    d = ImageDraw.Draw(region)
    for poly in polys:
        d.polygon(poly, fill=255, outline=255)
    for _ in range(PAD):
        region = region.filter(ImageFilter.MaxFilter(3))
    ink = alpha.point(lambda v: 255 if v >= INK else 0)
    pr = region.load()
    for xy in crumbs(ink, region):
        pr[xy] = 255
    return Image.composite(Image.new('L', alpha.size, 0), alpha, region)


def text_layer(lines, font, spacing):
    widths, boxes = [], []
    for ln in lines:
        b = font.getbbox(ln)
        boxes.append(b)
        widths.append(b[2] - b[0])
    asc, desc = font.getmetrics()
    line_h = asc + desc
    W = max(widths) + 8
    H = line_h * len(lines) + int(spacing * line_h) * (len(lines) - 1) + 8
    im = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(im)
    y = 4
    for ln, wdt, b in zip(lines, widths, boxes):
        d.text(((W - wdt) / 2 - b[0], y), ln, font=font, fill=255)
        y += line_h + int(spacing * line_h)
    return im.crop(im.getbbox() or (0, 0, W, H))


def fit(label, box_w, box_h):
    """Кегль, з яким український підпис влізе приблизно туди ж, де англійський."""
    lines = label['uk'].split('\n')
    n_en = len(label['en'].split('\n'))
    spacing = 0.05
    if label.get('size'):
        return lines, ImageFont.truetype(FONT, label['size']), spacing
    # висота великих літер оригіналу -> кегль
    cap = box_h / n_en * 0.92
    size = max(8, int(cap / 0.72))
    max_w = box_w * float(label.get('stretch', 1.15))
    max_h = box_h * 1.15 * len(lines) / n_en
    while size > 8:
        f = ImageFont.truetype(FONT, size)
        im = text_layer(lines, f, spacing)
        if im.width <= max_w and im.height <= max_h:
            break
        size -= 1
    return lines, ImageFont.truetype(FONT, size), spacing


def draw(img, labels):
    img = img.convert('RGBA')
    r, g, b, alpha = img.split()
    polys = []
    for lb in labels:
        if 'parts' not in lb:
            polys.append(label_poly(lb))
        for x0, y0, x1, y1 in lb.get('parts', []) + lb.get('erase', []):
            polys.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    alpha = erase(alpha, polys)
    layer = Image.new('L', img.size, 0)
    for lb in labels:
        if not lb.get('uk'):
            continue
        x0, y0, x1, y1 = lb['box']
        ang = float(lb.get('angle', 0))
        if ang:
            bw, bh = along(lb), lb.get('height', 14)
        else:
            bw, bh = x1 - x0, y1 - y0
        lines, font, spacing = fit(lb, bw, bh)
        t = text_layer(lines, font, spacing)
        if ang:
            t = t.rotate(ang, resample=Image.BICUBIC, expand=True)
        cx = (x0 + x1) / 2 + lb.get('dx', 0)
        cy = (y0 + y1) / 2 + lb.get('dy', 0)
        px, py = int(round(cx - t.width / 2)), int(round(cy - t.height / 2))
        if lb.get('align') == 'left':       # легенда: стрілка ліворуч від слова
            px = x0 + lb.get('dx', 0)
        # український підпис буває ширший; біля краю мапи не даємо йому вилізти
        px = min(max(px, 2), img.width - t.width - 2)
        py = min(max(py, 1), img.height - t.height - 1)
        tmp = Image.new('L', img.size, 0)
        tmp.paste(t, (px, py))
        layer = ImageChops.lighter(layer, tmp)
    alpha = ImageChops.lighter(alpha, layer)
    black = Image.new('L', img.size, 0)
    has_ink = layer.point(lambda v: 255 if v else 0)
    r, g, b = (Image.composite(black, ch, has_ink) for ch in (r, g, b))
    return Image.merge('RGBA', (r, g, b, alpha))


def save_dds(img, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        img.save(path, format='DDS', pixel_format='DXT5')
    except Exception:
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
    if not os.path.isfile(FONT) and not check:
        print('немає шрифту з кирилицею (%s) - спершу крок font' % ', '.join(FONTS))
        return SKIP_CANT
    dirs, _ = paths.read_modlist()
    done = missing = 0
    for rel, labels in load_labels().items():
        name = os.path.splitext(os.path.basename(rel))[0]
        if only and name != only:
            continue
        src = find_texture(rel, dirs)
        if not src:
            missing += 1      # мода з цією мапою в збірці немає - це не помилка
            continue
        if check:
            print('%-40s %s' % (rel, src))
            done += 1
            continue
        img = Image.open(src)
        img.load()
        res = draw(img, labels)
        save_dds(res, os.path.join(out_root, *rel.split('/')))
        done += 1
    print('мап перемальовано: %d, без оригіналу в збірці: %d' % (done, missing))
    return 0 if done else SKIP_NONE


if __name__ == '__main__':
    sys.exit(main())

# -*- coding: utf-8 -*-
"""Розкласти українські підписи на мапах: кегль, переноси, місце.

Запускаємо в розробці, не у встановлювачі: результат пишемо в
`tools/maps/*.json` (поля `cap`, `lines`, `at`), а `draw_maps.py` у гравця
лише малює за ними. Потрібен numpy.

Кегль `cap` - висота великої літери оригінального підпису, яку міряємо по
стертому чорнилу; близькі значення на одній мапі зводимо до одного, щоб
однорідні підписи були однакові. Далі для кожного підпису перебираємо
переноси рядків, трохи менші кеглі і зсуви довкола оригінального місця, і
беремо варіант, де текст з ореолом найменше накриває малюнок і сусідні
підписи, а сам підпис найменше відходить від оригіналу.

    py tools/maps/layout.py                    # усі мапи, записати в json
    py tools/maps/layout.py --only Balmora_citymap --dry
"""
import io
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import draw_maps as dm  # noqa: E402  (заодно ставить stdout у utf-8)
import paths  # noqa: E402


W_ART = 3.0         # піксель малюнку під ореолом
W_GLYPH = 8.0       # піксель малюнку просто під літерою
W_LABEL = 25.0      # піксель чужого підпису під ореолом
W_DIST = 0.4        # за кожен піксель відходу від оригіналу
W_SHRINK = 10.0     # за кожні півпікселя меншого кегля
W_LINES = 15.0      # за кожен рядок понад англійський
W_UNCOVER = 0.6     # піксель старого підпису, який новий не накрив: там обірвані лінії
W_EDGE = 1e6        # за межу текстури


def measure_cap(lb):
    """Висота великої літери оригіналу - з ширини англійського підпису.

    Текст відомий, рамка тісна, а пропорції Palatino близькі до шрифту мап,
    тож кегль, з яким англійський текст займає ширину рамки, і є кеглем
    оригіналу. Міряти висоту плям чорнила ненадійно: дрібні підписи злипаються
    зі значками й стрілками, і міра роздувається.
    """
    lines = lb['en'].split('\n')
    t = dm.render(lines, 10, angle=0)
    width = dm.along(lb) if lb.get('angle') else lb['box'][2] - lb['box'][0]
    cap = width / (t.width / 10.0)
    # одна-дві літери (N на компасі): ширина мало що каже, межує висота рамки
    if not lb.get('angle') and len(lb['en'].replace(' ', '')) <= 2:
        cap = min(cap, (lb['box'][3] - lb['box'][1]) * 0.75)
    return cap


def centroids(mask, min_px=8):
    """Центри зв'язних плям: тут це окремі літери чи пари літер."""
    h, w = mask.shape
    seen = np.zeros_like(mask)
    out = []
    for y, x in zip(*np.nonzero(mask)):
        if seen[y, x]:
            continue
        stack, pts = [(y, x)], []
        seen[y, x] = True
        while stack:
            cy, cx = stack.pop()
            pts.append((cx, cy))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        if len(pts) >= min_px:
            p = np.array(pts, float)
            out.append(p.mean(axis=0))
    return np.array(out)


def circle3(p1, p2, p3):
    ax, ay = p1
    bx, by = p2
    cx, cy = p3
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-6:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay)
          + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx)
          + (cx * cx + cy * cy) * (bx - ax)) / d
    return ux, uy, math.hypot(ax - ux, ay - uy)


def arc_from_points(pts):
    (x0, y0), (x1, y1), (x2, y2) = pts
    cx, cy, r = circle3((x0, y0), (x1, y1), (x2, y2))
    a0 = math.atan2(y0 - cy, x0 - cx)
    a2 = math.atan2(y2 - cy, x2 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    sgn = 1 if ((a2 - a0 + math.pi) % (2 * math.pi) - math.pi) > 0 else -1
    # середина між початком і кінцем (через середню точку)
    half = ((a2 - a0) * sgn) % (2 * math.pi) / 2
    mid = a0 + sgn * half
    if abs((mid - a1 + math.pi) % (2 * math.pi) - math.pi) > math.pi / 2:
        mid += math.pi
    return [round(cx, 1), round(cy, 1), round(r, 1), round(math.degrees(mid), 2), sgn, sgn]


def fit_arc(own, lb, cap):
    """Дуга, по якій іде оригінальний підпис, або None, якщо він прямий.

    Беремо центри літер (плям стертого чорнила) і шукаємо коло через три з
    них, біля якого лежить найбільше інших (RANSAC): уламки стертих ліній
    так не збивають міру, як у колі найменших квадратів по всіх пікселях.
    """
    # які підписи вигнуті, позначено в даних (curved): на прямих підписах
    # центри літер теж трохи гуляють, і пошук дуги дає хибні кола
    if not lb.get('curved'):
        return None
    if lb.get('arc_pts'):       # три точки середньої лінії, коли пошук не впорався
        return arc_from_points(lb['arc_pts'])
    ys, xs = np.nonzero(own)
    if len(xs) < 50:
        return None
    y0, x0 = ys.min(), xs.min()
    c = centroids(own[y0:ys.max() + 1, x0:xs.max() + 1]) + [x0, y0]
    if len(c) < 4:
        return None
    best = None
    n = len(c)
    for i in range(n):
        for j in range(i + 1, n):
            for k in range(j + 1, n):
                circ = circle3(c[i], c[j], c[k])
                if not circ or not 30 <= circ[2] <= 3000:
                    continue
                d = np.abs(np.hypot(c[:, 0] - circ[0], c[:, 1] - circ[1]) - circ[2])
                inl = d < cap * 0.5
                score = (inl.sum(), -d[inl].sum())
                if best is None or score > best[0]:
                    best = (score, circ, inl)
    if best is None or best[0][0] < max(4, 0.6 * n):
        return None
    cx, cy, r = best[1]
    pts = c[best[2]]
    th = np.arctan2(pts[:, 1] - cy, pts[:, 0] - cx)
    m = math.atan2(np.sin(th).mean(), np.cos(th).mean())
    d = (th - m + math.pi) % (2 * math.pi) - math.pi
    ext = float(d.max() - d.min())
    a = math.radians(float(lb.get('angle', 0)))
    u = (math.cos(a), -math.sin(a))                 # напрям читання
    mid = m + float(d.min() + d.max()) / 2
    t = (-math.sin(mid), math.cos(mid))             # дотична, куди кут росте
    sgn = 1 if u[0] * t[0] + u[1] * t[1] > 0 else -1
    return [round(float(cx), 1), round(float(cy), 1), round(float(r), 1),
            round(math.degrees(mid), 2), sgn, sgn]


def snap(caps):
    """Близькі кеглі зводимо до спільного (медіана групи), з кроком 0.5."""
    vals = sorted(set(round(c * 2) / 2 for c in caps.values()))
    groups, cur = [], [vals[0]]
    for v in vals[1:]:
        if v - cur[0] <= 1.5:
            cur.append(v)
        else:
            groups.append(cur)
            cur = [v]
    groups.append(cur)
    out = {}
    for k, c in caps.items():
        c2 = round(c * 2) / 2
        for gr in groups:
            if gr[0] <= c2 <= gr[-1]:
                # не більше ніж на півпікселя більший за свій: інакше не влізе
                out[k] = min(float(np.median(gr)), c2 + 0.5)
    return out


def breaks(words, max_lines=3):
    """Усі способи розбити слова на 1..max_lines рядків, не міняючи порядку."""
    n = len(words)
    out = []
    for k in range(1, min(max_lines, n) + 1):
        def rec(i, left, acc):
            if left == 1:
                out.append(acc + [' '.join(words[i:])])
                return
            for j in range(i + 1, n - left + 2):
                rec(j, left - 1, acc + [' '.join(words[i:j])])
        rec(0, k, [])
    return out


def halo_of(t):
    m = Image.fromarray(((np.asarray(t) > 40) * 255).astype(np.uint8))
    for _ in range(dm.HALO):
        m = m.filter(ImageFilter.MaxFilter(3))
    return np.asarray(m) / 255.0


def best_spot(cost_glyph, cost_halo, own, t_arr, h_arr, cx0, cy0, radius, size, fixed_x=False):
    """Найдешевший центр підпису в квадраті radius довкола (cx0, cy0)."""
    th, tw = t_arr.shape
    W, H = size
    best = None
    own_total = own.sum()
    xs = [0] if fixed_x else range(-radius, radius + 1)
    for dy in range(-radius, radius + 1):
        for dx in xs:
            # біля краю мапи підпис притискаємо до краю, а не викидаємо
            px = min(max(int(round(cx0 + dx - tw / 2)), 1), W - 1 - tw)
            py = min(max(int(round(cy0 + dy - th / 2)), 1), H - 1 - th)
            if px < 0 or py < 0:
                continue
            c = (cost_halo[py:py + th, px:px + tw] * h_arr).sum() \
                + (cost_glyph[py:py + th, px:px + tw] * t_arr).sum() \
                + W_DIST * math.hypot(dx, dy) \
                + W_UNCOVER * (own_total - (own[py:py + th, px:px + tw] * h_arr).sum())
            if best is None or c < best[0]:
                best = (c, px + tw / 2.0, py + th / 2.0)
    return best


def lay_map(rel, labels, dirs):
    img = dm.open_source(rel, dirs)
    if img is None:
        return None
    dm.set_style(rel)
    img = img.convert('RGBA')
    orig = img.split()[3]
    art = dm.erase_labels(orig, labels)
    art_ink = np.asarray(art) / 255.0
    size = orig.size

    caps = {}
    for i, lb in enumerate(labels):
        if lb.get('uk'):
            caps[i] = measure_cap(lb)
            if dm.MAP_STYLE.get(rel) == 'book' and not lb.get('angle'):
                # шрифт цих мап вужчий і вищий за наш MysticCards: з ширини
                # кегль виходить замалий. Беремо висоту рядка оригіналу, але
                # не більше ніж на третину понад ширину, щоб не розлізлося
                x0, y0, x1, y1 = lb['box']
                rows = np.nonzero((np.asarray(orig)[y0:y1 + 1, x0:x1 + 1] >= 128).sum(1) >= 2)[0]
                if len(rows):
                    n = len(lb['en'].split('\n'))
                    span = (rows[-1] - rows[0] + 1) / (n + (n - 1) * (dm.LEAD - 1))
                    caps[i] = max(caps[i], min(span / 1.2, caps[i] * 1.35))
    caps = snap(caps)
    # рядки легенди (group): один кегль на стовпчик - найбільший, з яким
    # влазить кожен рядок
    groups = {}
    for i in caps:
        lb = labels[i]
        if lb.get('max_w'):
            w = dm.render(lb['uk'].split('\n'), caps[i]).width
            if w > lb['max_w']:
                caps[i] = caps[i] * lb['max_w'] / float(w)
        if lb.get('group'):
            groups.setdefault(lb['group'], []).append(i)
    for members in groups.values():
        c = min(caps[i] for i in members)
        for i in members:
            caps[i] = c
    orig_ink = np.asarray(orig) >= dm.INK
    gone_all = orig_ink & (art_ink < dm.INK / 255.0)
    owns = {}
    for i in caps:
        m = Image.new('L', size, 0)
        ImageDraw.Draw(m).polygon(dm.label_poly(labels[i]), fill=255)
        m = np.asarray(m.filter(ImageFilter.MaxFilter(5))) > 0
        owns[i] = (gone_all & m).astype(float)
    arcs = {}
    base_occ = np.zeros((size[1], size[0]))
    for i in caps:
        m = Image.new('L', size, 0)
        dr = ImageDraw.Draw(m)
        dr.polygon(dm.label_poly(labels[i]), fill=255)
        for e in labels[i].get('erase', []):
            dr.rectangle(e, fill=255)
        m = np.asarray(m.filter(ImageFilter.MaxFilter(9))) > 0
        arc = fit_arc(gone_all & m, labels[i], caps[i])
        if arc:
            # дуга - не рамка, сусідів не обійти: довшу назву пишемо дрібніше
            ratio = (dm.render([labels[i]['uk'].replace('\n', ' ')], 10).width
                     / float(dm.render([labels[i]['en']], 10).width))
            if ratio > 1.1:
                caps[i] = round(caps[i] * max(0.78, 1.1 / ratio) * 2) / 2
            arcs[i] = arc
            t = dm.render_arc(labels[i]['uk'].replace('\n', ' '), caps[i], arc, size)
            base_occ = np.maximum(base_occ, halo_of(t))

    def center(lb):
        x0, y0, x1, y1 = lb['box']
        return (x0 + x1) / 2 + lb.get('dx', 0), (y0 + y1) / 2 + lb.get('dy', 0)

    order = sorted(caps, key=lambda i: -caps[i] * len(labels[i]['uk']))
    placed = {}         # i -> (lines, cap, cx, cy, t_arr, h_arr)

    def occupancy(skip):
        occ = base_occ.copy()
        for j, (_, _, cx, cy, t_arr, h_arr) in placed.items():
            if j == skip:
                continue
            th, tw = h_arr.shape
            px, py = int(round(cx - tw / 2)), int(round(cy - th / 2))
            occ[py:py + th, px:px + tw] = np.maximum(occ[py:py + th, px:px + tw], h_arr)
        return occ

    order = [i for i in order if i not in arcs]
    for rnd in range(2):
        for i in order:
            lb = labels[i]
            occ = occupancy(i)
            cost_halo = W_ART * art_ink + W_LABEL * occ
            cost_glyph = W_GLYPH * art_ink
            cx0, cy0 = center(lb)
            ang = float(lb.get('angle', 0))
            n_en = len(lb['en'].split('\n'))
            if ang or lb.get('align') in ('left', 'right') or lb.get('keep_lines'):
                options = [lb['uk'].split('\n')]
            else:
                options = breaks(lb['uk'].split())
            radius = 0 if lb.get('fixed') else int(lb.get('radius', max(8, caps[i] * 2.2)))
            best = None
            for lines in options:
                for shrink in (0, 0.5, 1.0, 1.5):
                    cap = caps[i] - shrink
                    t = dm.render(lines, cap, lb.get('align', 'center'), ang)
                    if lb.get('max_w') and t.width > lb['max_w']:
                        # рядок легенди: має влізти у свій стовпчик, хай і дрібніше
                        if shrink < 1.5:
                            continue
                        cap = cap * lb['max_w'] / float(t.width)
                        t = dm.render(lines, cap, lb.get('align', 'center'), ang)
                    t_arr = np.asarray(t) / 255.0
                    h_arr = halo_of(t)
                    cx = cx0
                    if lb.get('align') == 'left':
                        cx = lb['box'][0] + lb.get('dx', 0) + t.width / 2
                    elif lb.get('align') == 'right':
                        cx = lb['box'][2] + lb.get('dx', 0) - t.width / 2
                    spot = best_spot(cost_glyph, cost_halo, owns[i], t_arr, h_arr, cx, cy0, radius,
                                     size, fixed_x=lb.get('align') in ('left', 'right'))
                    if spot is None:
                        continue
                    c = spot[0] + W_SHRINK * shrink * 2 + W_LINES * max(0, len(lines) - n_en)
                    # дуже нерівні рядки виглядають випадково
                    if len(lines) > 1:
                        ws = [len(x) for x in lines]
                        c += 0.5 * (max(ws) - min(ws))
                    if best is None or c < best[0]:
                        best = (c, lines, cap, spot[1], spot[2], t_arr, h_arr)
            if best is None:
                continue
            placed[i] = best[1:]
    out = {}
    for i, (lines, cap, cx, cy, _, _) in placed.items():
        out[i] = {'lines': '\n'.join(lines), 'cap': cap, 'at': [round(cx, 1), round(cy, 1)],
                  'arc': None}
    for i, arc in arcs.items():
        out[i] = {'arc': arc, 'cap': caps[i], 'lines': None, 'at': None}
    return out


def main():
    only = sys.argv[sys.argv.index('--only') + 1] if '--only' in sys.argv else None
    dry = '--dry' in sys.argv
    dirs, _ = paths.read_modlist()
    for p in sorted(f for f in os.listdir(HERE) if f.endswith('.json')):
        path = os.path.join(HERE, p)
        data = json.load(io.open(path, encoding='utf-8'))
        dm.MAP_STYLE.update(data.get('_style', {}))
        changed = False
        for rel, labels in data.items():
            if rel.startswith('_'):
                continue
            name = os.path.splitext(os.path.basename(rel))[0]
            if only and name != only:
                continue
            res = lay_map(rel, labels, dirs)
            if res is None:
                print('%s: текстури немає' % name)
                continue
            for i, v in res.items():
                labels[i].update(v)
                for k in [k for k, x in labels[i].items() if x is None]:
                    del labels[i][k]
            changed = True
            print('%s: %d підписів' % (name, len(res)))
        if changed and not dry:
            io.open(path, 'w', encoding='utf-8', newline='\n').write(
                json.dumps(data, ensure_ascii=False, indent=1) + '\n')


if __name__ == '__main__':
    main()

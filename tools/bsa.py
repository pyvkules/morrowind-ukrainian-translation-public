# -*- coding: utf-8 -*-
"""Читання архівів BSA Morrowind (формат TES3), лише Python.

Рушій шукає файл спершу серед окремих файлів тек даних, потім в архівах із
рядків `fallback-archive=` в openmw.cfg; пізніший архів перекриває раніший.
Тут лише те, що потрібно крокам збірки: знайти файл за шляхом і прочитати
його байти.

Формат: заголовок (версія 0x100, зсув таблиці хешів, кількість файлів),
далі для кожного файла розмір і зсув, зсуви імен, самі імена (через нуль),
хеші по 8 байтів і нарешті дані. Зсув файла рахується від початку даних.
"""
import io
import os
import struct


class Bsa:
    def __init__(self, path):
        self.path = path
        self.files = {}         # шлях у нижньому регістрі з '/' -> (зсув, розмір)
        with open(path, 'rb') as f:
            version, hash_off, count = struct.unpack('<III', f.read(12))
            if version != 0x100:
                raise ValueError('%s: не TES3 BSA (версія %#x)' % (path, version))
            recs = [struct.unpack('<II', f.read(8)) for _ in range(count)]
            name_offs = struct.unpack('<%dI' % count, f.read(4 * count))
            names_start = 12 + 12 * count
            names = f.read(12 + hash_off - names_start)
            data_start = 12 + hash_off + 8 * count
        for (size, off), noff in zip(recs, name_offs):
            end = names.index(b'\0', noff)
            name = names[noff:end].decode('cp1252', 'replace').replace('\\', '/').lower()
            self.files[name] = (data_start + off, size)

    def read(self, name):
        off, size = self.files[name.replace('\\', '/').lower()]
        with open(self.path, 'rb') as f:
            f.seek(off)
            return f.read(size)


def archives(cfg_path, dirs):
    """Архіви з openmw.cfg у порядку завантаження, знайдені в теках даних."""
    names = []
    for line in open(cfg_path, encoding='utf-8', errors='replace'):
        line = line.strip()
        if line.startswith('fallback-archive='):
            names.append(line.split('=', 1)[1].strip().strip('"'))
    found = []
    for n in names:
        path = None
        for d in dirs:              # пізніша тека перекриває ранішу
            p = os.path.join(d, n)
            if os.path.isfile(p):
                path = p
        if path:
            try:
                found.append(Bsa(path))
            except (OSError, ValueError, struct.error):
                pass
    return found


def find(archs, rel):
    """(архів, ім'я) останнього архіву, де є rel, або None."""
    key = rel.replace('\\', '/').lower()
    hit = None
    for a in archs:
        if key in a.files:
            hit = a
    return hit


def open_image(archs, rel):
    """Картинка з архіву як PIL.Image, або None."""
    a = find(archs, rel)
    if not a:
        return None
    from PIL import Image
    im = Image.open(io.BytesIO(a.read(rel)))
    im.load()
    return im

# -*- coding: utf-8 -*-
"""Архів пакета озвучки для релізу (installer/voice.py його завантажує).

Беремо лише готові .mp3 із теки пакета: недописані `.part` і попередні
версії `.prev` у реліз не йдуть. MP3 уже стиснуті, тож архів без стиснення
(ZIP_STORED): швидше й не більше.

    python make_zip.py <тека пакета> <ukrainian-voice.zip>
"""
import os, sys, zipfile


def main():
    src, dst = sys.argv[1], sys.argv[2]
    tmp = dst + '.part'
    n = size = 0
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_STORED) as z:
        root = os.path.join(src, 'sound')
        for r, _, fs in os.walk(root):
            for fn in sorted(fs):
                if not fn.lower().endswith('.mp3'):
                    continue
                p = os.path.join(r, fn)
                arc = os.path.relpath(p, src).replace('\\', '/')
                z.write(p, arc); n += 1; size += os.path.getsize(p)
    os.replace(tmp, dst)
    print('файлів %d, %.0f МБ -> %s' % (n, size / 1048576, dst))


if __name__ == '__main__':
    main()

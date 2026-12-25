# -*- coding: utf-8 -*-
"""Чернетка рамок підписів для нової мапи: OCR і картинка з номерами рамок.

Лише для перекладача, у збірку не йде: потребує easyocr (і torch), а моделі
easyocr при першому запуску завантажує з мережі.

    py tools/maps/find_labels.py <текстура.dds> <тека для чернетки>

Пише туди `<назва>_ocr.png` (мапа вдвічі більша, рамки червоні з номерами) і
друкує номер, текст і рамку в пікселях текстури. Далі рамки правимо руками й
записуємо в tools/maps/*.json, див. draw_maps.py.

Дві пастки, на які вже наступали:
- мапи намальовано лише альфою (чорне по прозорому), і RGB під прозорим там
  чорний; без сплощення на білому OCR не бачить нічого;
- вбудований OCR Windows ці декоративні шрифти не читає зовсім.
"""
import os
import sys

from PIL import Image, ImageDraw


def main():
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    name = os.path.splitext(os.path.basename(src))[0]
    im = Image.open(src).convert('RGBA')
    flat = Image.new('RGBA', im.size, (255, 255, 255, 255))
    flat.alpha_composite(im)
    big = flat.convert('RGB').resize((im.width * 2, im.height * 2), Image.LANCZOS)
    path = os.path.join(out, name + '_flat.png')
    big.save(path)

    import easyocr
    reader = easyocr.Reader(['en'], gpu=False, verbose=False)
    res = reader.readtext(path, text_threshold=0.5, low_text=0.3, width_ths=0.7)
    d = ImageDraw.Draw(big)
    for i, (box, text, conf) in enumerate(res):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        d.rectangle([min(xs), min(ys), max(xs), max(ys)], outline=(255, 0, 0), width=2)
        d.text((min(xs), min(ys) - 12), str(i), fill=(0, 0, 255))
        print('%2d %-28s [%d, %d, %d, %d]' % (i, text, min(xs) // 2, min(ys) // 2,
                                             (max(xs) + 1) // 2, (max(ys) + 1) // 2))
    big.save(os.path.join(out, name + '_ocr.png'))


if __name__ == '__main__':
    main()

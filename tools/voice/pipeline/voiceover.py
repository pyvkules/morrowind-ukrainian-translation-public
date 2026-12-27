# -*- coding: utf-8 -*-
"""Закадровий переклад: українська доріжка поверх притишеного оригіналу.

Так роблять у багатьох перекладах фільмів: перші пів секунди актора чути
на повну, тоді він притихає, і поверх звучить переклад; коли переклад
скінчився, а актор ще говорить, його знову чути. Гра акторів лишається, а
зміст - українською.

Оригінальні записи належать Bethesda, тож роздавати змішані файли не можна.
Змішувати доведеться на машині гравця, як мапи: встановлювач бере запис із
Morrowind.bsa і наш файл з пакета. Цей скрипт поки лише для проби на слух.

    python voiceover.py <тексти.txt проби> <тека наших wav> <куди> [--duck -14] [--lead 0.45]
"""
import argparse, os, wave
import numpy as np

FS = 24000


def decode(path):
    import miniaudio
    # decode_file не відкриває шляхи з кирилицею на Windows, тож читаємо байти самі
    d = miniaudio.decode(open(path, "rb").read(), output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=FS)
    return np.asarray(d.samples, dtype=np.float32)


def mix(orig, ours, duck_db=-14.0, lead=0.45, fade=0.12):
    """Оригінал повністю до lead, далі притишений на duck_db під нашою
    доріжкою, і знову повністю після неї. Переходи плавні (fade с)."""
    start = int(lead * FS)
    n = max(len(orig), start + len(ours))
    o = np.zeros(n, np.float32); o[:len(orig)] = orig
    u = np.zeros(n, np.float32); u[start:start + len(ours)] = ours
    g = np.ones(n, np.float32)
    low, f = 10 ** (duck_db / 20), int(fade * FS)
    a, b = max(start - f, 0), min(start + len(ours), n)
    g[a:b] = low
    g[a:a + f] = np.linspace(1, low, min(f, b - a))           # притихає перед перекладом
    e = min(b + f, n); g[b:e] = np.linspace(low, 1, e - b)     # повертається після
    y = o * g + u
    pk = np.max(np.abs(y))
    if pk > 0.97:
        y *= 0.97 / pk
    return y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('texts'); ap.add_argument('ours'); ap.add_argument('dest')
    ap.add_argument('--duck', type=float, default=-14.0); ap.add_argument('--lead', type=float, default=0.45)
    a = ap.parse_args()
    os.makedirs(a.dest, exist_ok=True)
    for l in open(a.texts, encoding='utf-8').read().split('\n'):
        name, src, _ = l.split(' | ', 2)
        orig = decode(src.replace('оригінал: ', ''))
        ours = decode(os.path.join(a.ours, name))
        y = mix(orig, ours, a.duck, a.lead)
        with wave.open(os.path.join(a.dest, name), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(FS)
            w.writeframes((y * 32767).astype(np.int16).tobytes())
        print(name, flush=True)


if __name__ == '__main__':
    main()

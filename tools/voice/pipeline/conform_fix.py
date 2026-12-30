# -*- coding: utf-8 -*-
"""Виправлення того, що conform.py знайшов систематично, - по кожній репліці.

Звірка показала три вади, однакові для всього пакета (29.12.2026):
  * інтонація пласкіша за оригінал (діапазон висоти в середньому на 1.9
    півтона вужчий, у данмерів і каджитів на 3-4);
  * тембр темніший (спектральний центроїд на ~18% нижчий);
  * довгі паузи частіші, ніж у дубляжах.
Для кожної репліки є заміри і її оригіналу (voice_table.json, поле m), і
нашого готового запису (conform_m.jsonl), тож поправку рахуємо для кожної
окремо, а не середню по голосу:
  * паузи: якщо сумарна пауза довша за оригінальну більш як на PAUSE_SLACK,
    кожну паузу стискаємо пропорційно, не коротше MIN_PAUSE;
  * інтонація: діапазон висоти розтягуємо до оригінального (множник у
    межах RNG_MIN..RNG_MAX), PSOLA Praat («Change gender» з незмінними
    формантами: висота міняється, тембр і голос диктора - ні);
  * тембр: спектральний нахил між TILT_LO і TILT_HI, підібраний так, щоб
    центроїд наблизився до оригінального на TILT_SHARE різниці.
Обробляємо сирий пакет тим самим voice_post.apply і зверху ці поправки, тож
MP3 не перекодовується двічі.

Запобіжник: PSOLA й сильний нахил можуть додати призвук. Тому SQUIM міряє
файл до поправок і після; якщо чистота впала більш як на MOS_DROP, знімаємо
розтяг інтонації, тоді нахил (проба на 60 файлах: без запобіжника 6 файлів
втрачали понад 0.3).

    python conform_fix.py <S> <сирий пакет> <старий готовий> <новий готовий> [--limit N]
"""
import glob, json, math, os, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_post as vp

FS = vp.FS
PAUSE_SLACK, MIN_PAUSE = 0.15, 0.12
RNG_MIN, RNG_MAX, RNG_DEAD = 0.85, 1.35, 2.0    # півтонів різниці, менше - не чіпаємо
TILT_LO, TILT_HI, TILT_SHARE, TILT_MAX = 500.0, 6000.0, 0.8, 2.5   # Гц, частка, дБ/октаву
PAUSE_UP, PAUSE_UP_MAX = 0.3, 3.0     # драматичні паузи оригіналу довші за наші: подовжуємо
ROOM = '--room' in sys.argv           # луна кімнати до згасання оригіналу (contour.room)
SHAPE = '--shape' in sys.argv   # переносити малюнок інтонації оригіналу (contour.py)
MOS_DROP = 0.2      # поправка, що псує чистоту SQUIM більше за це, відкочується


def factors(orig, ours):
    f = {}
    if ours.get('pause_total') and orig.get('pause_total') is not None:
        if ours['pause_total'] > orig['pause_total'] + PAUSE_SLACK:
            f['pause'] = max(0.2, (orig['pause_total'] + PAUSE_SLACK) / ours['pause_total'])
    if ours.get('rng') and orig.get('rng') and abs(orig['rng'] - ours['rng']) > RNG_DEAD:
        f['rng'] = float(np.clip(orig['rng'] / max(ours['rng'], 1.0), RNG_MIN, RNG_MAX))
    if ours.get('speech') and orig.get('speech') and ours['speech'] > 0.05 and orig['speech'] > 0.05:
        r = math.log(ours['speech'] / orig['speech'])
        if r > 0.15:
            f['tempo'] = r
    if ours.get('pause_total') is not None and orig.get('pause_total') is not None and ours.get('pauses'):
        if orig['pause_total'] > ours['pause_total'] + PAUSE_UP and ours['pause_total'] > 0.05:
            f['pause_up'] = min(PAUSE_UP_MAX, orig['pause_total'] / ours['pause_total'])
    if ours.get('cent') and orig.get('cent'):
        r = math.log(orig['cent'] / ours['cent']) * TILT_SHARE
        if abs(r) > 0.05:
            f['bright'] = float(np.clip(r, -0.3, 0.45))
    return f


def squeeze_pauses(x, ratio):
    out, last = [], 0
    for s, e in vp.pauses(x):
        L = e - s; keep = max(int(MIN_PAUSE * FS), int(L * ratio))
        if keep >= L:
            continue
        cut = (L - keep) // 2
        out.append(x[last:s + cut]); last = e - (L - keep - cut)
    out.append(x[last:])
    return np.concatenate(out)


def widen_pitch(x, k, f0):
    import parselmouth
    from parselmouth.praat import call
    lo, hi = (60, 300) if f0 < 170 else (100, 500)
    snd = parselmouth.Sound(x, FS)
    y = call(snd, 'Change gender', lo, hi, 1.0, 0.0, k, 1.0)
    y = np.asarray(y.values[0], dtype=np.float64)
    n = len(x)
    return y[:n] if len(y) >= n else np.pad(y, (0, n - len(y)))


def centroid(x):
    X = np.abs(np.fft.rfft(x)); f = np.fft.rfftfreq(len(x), 1 / FS)
    m = (f > 80) & (f < 8000)
    return float((X[m] * f[m]).sum() / (X[m].sum() + 1e-12))


def tilt(x, db_oct):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / FS)
    oc = np.log2(np.clip(f, TILT_LO, TILT_HI) / TILT_LO)
    oc -= np.log2(1000.0 / TILT_LO)                 # 1 кГц лишається на місці
    return np.fft.irfft(X * 10 ** (db_oct * oc / 20), n=len(x))


def brighten(x, r):
    """Нахил, з яким центроїд зсувається на exp(r): пошук поділом навпіл."""
    c0 = centroid(x); want = c0 * math.exp(r)
    lo, hi = (0.0, TILT_MAX) if r > 0 else (-TILT_MAX, 0.0)
    for _ in range(12):
        mid = (lo + hi) / 2; c = centroid(tilt(x, mid))
        # центроїд росте з нахилом в обидва боки: темніше за ціль - нахил більший.
        # Було `(c < want) == (r > 0)`: для r < 0 межі йшли не туди (на пробі 1538 Гц
        # замість 2036; помітив рецензент 31.12.2026)
        if c < want:
            lo = mid
        else:
            hi = mid
    return tilt(x, (lo + hi) / 2), (lo + hi) / 2


_SQ = None


def mos(x):
    """Чистота SQUIM (1..4.5) для сигналу на FS."""
    global _SQ
    import torch, torchaudio
    if len(x) < FS * 0.2:
        return None
    if _SQ is None:
        torch.set_grad_enabled(False)
        torch.set_num_threads(int(os.environ.get('CF_THREADS', '0')) or torch.get_num_threads())
        _SQ = torchaudio.pipelines.SQUIM_OBJECTIVE.get_model()
    y = torchaudio.functional.resample(torch.from_numpy(x.astype(np.float32)).unsqueeze(0), FS, 16000)
    return round(float(_SQ(y)[1]), 2)


def measure_signal(x):
    """vtable_build.measure для сигналу (та сама функція, що міряла оригінали)."""
    import tempfile, wave
    from vtable_build import measure
    fd, tmp = tempfile.mkstemp(suffix='.wav'); os.close(fd)
    try:
        with wave.open(tmp, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(FS)
            w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
        return measure(tmp)
    except Exception as ex:                              # noqa: BLE001
        return {'error': str(ex)}
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def choose(base, fx, ours, orig, ladder, m0, mos_fn):
    """Перший рівень драбини, що не псує чистоту SQUIM більш як на MOS_DROP.
    Якщо не пройшов жоден - лишаємо запис без поправок (base), а не останню
    невдалу спробу."""
    for k, keep in enumerate(ladder):
        if 'shape' in keep and 'shape' not in fx:
            continue
        x, done = correct(base, {kk: v for kk, v in fx.items() if kk in keep}, ours, orig)
        m1 = mos_fn(x)
        if m0 is None or m1 is None or m1 >= m0 - MOS_DROP:
            done['mos'] = [m0, m1]; done['step'] = k
            return x, done, m1
    return base, {'mos': [m0, m0], 'step': None, 'kept': 'base'}, m0


def correct(x, fx, ours, orig=None):
    done = {}
    if 'pause' in fx:
        x = squeeze_pauses(x, fx['pause']); done['pause'] = round(fx['pause'], 2)
    if 'shape' in fx and orig is not None and ours.get('f0'):
        try:
            import contour
            y = contour.transfer(x, orig, FS, ours['f0'])
            if y is not None:
                x = y; done['shape'] = contour.ALPHA
                fx = {k: v for k, v in fx.items() if k != 'rng'}
        except Exception as ex:                          # noqa: BLE001
            done['shape_err'] = str(ex)[:60]
    if 'pitch' in fx and ours.get('f0'):
        import contour
        try:
            x = contour.shift_pitch(x, FS, ours['f0'], fx['pitch']); done['pitch'] = round(fx['pitch'], 1)
        except Exception as ex:                          # noqa: BLE001
            done['pitch_err'] = str(ex)[:60]
    if 'pause_up' in fx:
        import contour
        x = contour.stretch_pauses(x, FS, fx['pause_up'], vp.pauses); done['pause_up'] = round(fx['pause_up'], 2)
    if 'tempo' in fx and ours.get('f0'):
        try:
            import contour
            y, k = contour.tempo(x, FS, ours['f0'], fx['tempo'])
            if y is not None:
                x = y; done['tempo'] = round(k, 2)
        except Exception as ex:                          # noqa: BLE001
            done['tempo_err'] = str(ex)[:60]
    if 'energy' in fx and orig is not None:
        import contour
        y = contour.energy(x, orig, FS)
        if y is not None:
            x = y; done['energy'] = contour.EALPHA
    if 'rng' in fx and ours.get('f0'):
        try:
            x = widen_pitch(x, fx['rng'], ours['f0']); done['rng'] = round(fx['rng'], 2)
        except Exception as ex:                          # noqa: BLE001 - лишаємо без розтягу
            done['rng_err'] = str(ex)[:60]
    if 'tremor' in fx and ours.get('f0'):
        import contour
        try:
            y = contour.add_tremor(x, FS, ours['f0'], fx['tremor'])
            if y is not None:
                x = y; done['tremor'] = round(fx['tremor'], 2)
        except Exception as ex:                          # noqa: BLE001
            done['tremor_err'] = str(ex)[:60]
    if 'bright' in fx:
        x, db = brighten(x, fx['bright']); done['tilt_db_oct'] = round(db, 2)
    return x, done


def main():
    S, raw, old, dst = sys.argv[1:5]
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else None
    import soundfile as sf
    prof = json.load(open(os.path.join(S, 'post_profiles.json'), encoding='utf-8'))
    T = {t['file']: t for t in json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))}
    O = {}
    op = os.path.join(S, 'orig_measure.jsonl')
    if os.path.exists(op):
        for l in open(op, encoding='utf-8'):
            r = json.loads(l); O[r['file']] = r
    M = {}
    for l in open(os.path.join(S, 'conform_m.jsonl'), encoding='utf-8'):
        r = json.loads(l); M[r['file']] = r['m']
    rows = {}
    for p in glob.glob(os.path.join(raw, 'log.*.jsonl')):
        for l in open(p, encoding='utf-8'):
            r = json.loads(l); rows[r['file']] = r
    logp = os.path.join(dst, 'fix.jsonl')
    os.makedirs(dst, exist_ok=True)
    log = open(logp, 'a', encoding='utf-8')
    t0 = time.time(); done = 0
    files = sorted(set(rows) | {os.path.relpath(p, old).replace('\\', '/')
                                for p in glob.glob(os.path.join(old, 'sound', '**', '*.mp3'), recursive=True)})
    if '--part' in sys.argv:                            # --part 0/4: кожен процес бере свою чверть
        i, n = map(int, sys.argv[sys.argv.index('--part') + 1].split('/'))
        files = files[i::n]
        logp = os.path.join(dst, 'fix.%d.jsonl' % i)
        log = open(logp, 'a', encoding='utf-8')
    if '--only' in sys.argv:                            # перелік файлів (проба на вибірці)
        want = {l.strip() for l in open(sys.argv[sys.argv.index('--only') + 1], encoding='utf-8') if l.strip()}   # у назвах бувають пробіли
        files = [f for f in files if f in want]
    for f in files:
        out = os.path.join(dst, f)
        inp = os.path.join(raw, f)
        if os.path.exists(out) and not (os.path.isfile(inp) and os.path.getmtime(inp) > os.path.getmtime(out)):
            continue                                     # готово, і сирий файл відтоді не переробляли
        r, t = rows.get(f), T.get(f)
        if not (r and t and os.path.isfile(inp) and t.get('m')):
            # не з генерації (вигук з оригіналу) чи без замірів - як було
            src = os.path.join(old, f)
            if os.path.isfile(src):
                os.makedirs(os.path.dirname(out), exist_ok=True)
                import shutil
                shutil.copyfile(src, out)
            continue
        base = vp.apply(prof, '%s|%d' % (r['race'], r['sex']), vp.load(inp))
        ours = measure_signal(base)                      # заміри саме цього запису, а не старого пакета
        if not ours or 'error' in ours:
            ours = M.get(f) or {}
        fx = factors(t['m'], ours)
        if t.get('dial') in __import__('contour').SHOUT_DIALS:
            sh = __import__('contour').shout_shift(t['m'].get('f0'), ours.get('f0'))
            if sh:
                fx['pitch'] = sh                         # крик: актор кричить високо, синтез - спокійно
        m0 = mos(base)
        orig = None
        if (SHAPE or ROOM) and t.get('orig') and os.path.isfile(t['orig']):
            try:
                orig = vp.load(t['orig']); fx['shape'] = True
            except Exception:                            # noqa: BLE001
                orig = None
        if orig is not None:
            # ниття, плач, старечий голос тремтять; рівний синтез - ні
            import contour
            to, tu = contour.tremor(orig, FS)[0], contour.tremor(base, FS)[0]
            if to and tu and to - tu > contour.TREMOR_MIN:
                fx['tremor'] = float(min(contour.TREMOR_MAX, (to ** 2 - tu ** 2) ** 0.5))
        if SHAPE and orig is not None:
            fx['energy'] = True
        ladder = (('pitch', 'pause', 'pause_up', 'tempo', 'shape', 'energy', 'tremor', 'bright'),
                  ('pitch', 'pause', 'pause_up', 'shape', 'energy', 'tremor', 'bright'),
                  ('pitch', 'pause', 'pause_up', 'shape', 'energy', 'bright'),
                  ('pitch', 'pause', 'pause_up', 'shape', 'bright'), ('pitch', 'pause', 'pause_up', 'rng', 'bright'),
                  ('pause', 'pause_up', 'bright'), ('pause', 'pause_up'))
        x, done_fx, m1 = choose(base, fx, ours, orig, ladder, m0, mos)
        if ROOM and orig is not None:
            # оригінал записано в кімнаті, наш синтез сухий: луна до згасання оригіналу.
            # SQUIM луну карає, тож чистоті дозволено впасти, але не нижче за оригінал.
            import contour
            y, wet = contour.room(x, FS, contour.decay_rt60(orig, FS))
            if y is not None:
                m2 = mos(y); mo = O.get(f, {}).get('mos')
                floor = min(m1 - MOS_DROP, mo) if (m1 is not None and mo is not None) else None
                if m2 is None or floor is None or m2 >= floor:
                    x = y; done_fx['room'] = round(wet, 2); done_fx['mos'].append(m2)
        pk = np.max(np.abs(x))
        if pk > 0.97:
            x *= 0.97 / pk
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = out + '.part'
        sf.write(tmp, np.clip(x, -1, 1).astype(np.float32), FS, format='MP3', subtype='MPEG_LAYER_III')
        os.replace(tmp, out); done += 1
        log.write(json.dumps(dict(file=f, **done_fx)) + '\n'); log.flush()
        if done % 100 == 0:
            print('%d  %.2f с/файл' % (done, (time.time() - t0) / done), flush=True)
        if limit and done >= limit:
            break
    print('готово', done, flush=True)


if __name__ == '__main__':
    main()

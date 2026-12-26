# -*- coding: utf-8 -*-
"""Заміри кожного оригінального запису - мірило для зворотного зв'язку.

Для кожного файла з voice_table.json:
  * акустика (одним способом для всіх): тривалість, мовлення без тиші на
    краях, гучність, висота (медіана, 10-й і 90-й процентилі, діапазон у
    півтонах), частка озвученого, гармонічність HNR (менше - хрипкіше),
    яскравість (спектральний центроїд);
  * SQUIM: оцінка чистоти (mos), розбірливості (stoi), шуму (sisdr);
  * вектор голосу HolosTTS VoiceEncoder (у <S>/spk_emb.npz);
  * з --asr: що чує англійський Whisper і частка помилок проти тексту гри.

Пише <S>/orig_measure.jsonl по рядку на файл одразу після заміру;
перезапуск продовжує. Прохід --asr дописує <S>/orig_asr.jsonl окремо, бо
він у десятки разів повільніший.

    python orig_measure.py <S> [--asr] [--threads N]
"""
import argparse, json, os, sys, time, warnings
warnings.filterwarnings('ignore')
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def acoustics(x, fs):
    import parselmouth
    fr = int(fs * 0.02); n = len(x) // fr
    e = 20 * np.log10(np.sqrt(np.mean(x[:n * fr].reshape(n, fr) ** 2, axis=1)) + 1e-9)
    sp = np.where(e > e.max() - 35)[0]
    a, b = (sp[0], sp[-1]) if len(sp) else (0, n - 1)
    snd = parselmouth.Sound(x.astype(np.float64), fs)
    f = snd.to_pitch(pitch_floor=60, pitch_ceiling=500).selected_array['frequency']
    v = f[f > 0]
    hnr = snd.to_harmonicity_cc().values; hnr = hnr[hnr > -100]
    spec = np.abs(np.fft.rfft(x[a * fr:(b + 1) * fr] * np.hanning(len(x[a * fr:(b + 1) * fr])))) if b > a else None
    cent = float(np.sum(np.fft.rfftfreq(len(x[a * fr:(b + 1) * fr]), 1 / fs) * spec) / (np.sum(spec) + 1e-9)) if spec is not None else None
    r = dict(dur=round(len(x) / fs, 3), speech=round((b - a + 1) * 0.02, 3), lead=round(a * 0.02, 2),
             tail=round((n - 1 - b) * 0.02, 2), rms_db=round(float(np.mean(e[a:b + 1])), 1),
             peak_db=round(float(20 * np.log10(np.max(np.abs(x)) + 1e-9)), 1),
             voiced=round(len(v) / max(len(f), 1), 3), hnr=round(float(np.median(hnr)), 1) if len(hnr) else None,
             cent=round(cent) if cent else None)
    if len(v) > 10:
        p10, p50, p90 = np.percentile(v, [10, 50, 90])
        r.update(f0=round(float(p50), 1), f0_p10=round(float(p10), 1), f0_p90=round(float(p90), 1),
                 f0_rng=round(float(12 * np.log2(p90 / p10)), 1))
    return r


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('S')
    ap.add_argument('--asr', action='store_true'); ap.add_argument('--threads', type=int, default=4)
    a = ap.parse_args(); S = a.S
    import torch, miniaudio
    torch.set_num_threads(a.threads); torch.set_grad_enabled(False)
    T = json.load(open(os.path.join(S, 'voice_table.json'), encoding='utf-8'))
    T = [t for t in T if t.get('orig') and os.path.isfile(t['orig'])]

    def decode(p):
        d = miniaudio.decode_file(p, output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=16000)
        return np.asarray(d.samples, dtype=np.float32)

    if a.asr:
        from faster_whisper import WhisperModel
        from vqc import cer
        asr = WhisperModel('large-v3-turbo', device='cpu', compute_type='int8', cpu_threads=a.threads)
        op = os.path.join(S, 'orig_asr.jsonl')
        done = {json.loads(l)['file'] for l in open(op, encoding='utf-8')} if os.path.exists(op) else set()
        f = open(op, 'a', encoding='utf-8'); t0 = time.time(); k = 0
        for t in T:
            if t['file'] in done: continue
            segs, _ = asr.transcribe(t['orig'], language='en', beam_size=1, vad_filter=False)
            hyp = ' '.join(s.text for s in segs).strip()
            f.write(json.dumps(dict(file=t['file'], hyp_en=hyp, cer_en=round(cer(t['en'], hyp), 3)),
                               ensure_ascii=False) + '\n'); f.flush(); k += 1; done.add(t['file'])
            if k % 50 == 0: print('asr %d/%d %.1f с/файл' % (len(done), len(T), (time.time() - t0) / k), flush=True)
        print('asr готово', flush=True); return

    import torchaudio
    from holos.models import VoiceEncoder
    sq = torchaudio.pipelines.SQUIM_OBJECTIVE.get_model(); enc = VoiceEncoder(device='cpu')
    cp = os.path.join(S, 'spk_emb.npz')
    cache = dict(np.load(cp)) if os.path.exists(cp) else {}
    op = os.path.join(S, 'orig_measure.jsonl')
    done = {json.loads(l)['file'] for l in open(op, encoding='utf-8')} if os.path.exists(op) else set()
    f = open(op, 'a', encoding='utf-8'); t0 = time.time(); k = 0
    for t in T:
        if t['file'] in done: continue
        x = decode(t['orig'])
        r = dict(file=t['file'], **acoustics(x, 16000))
        stoi, pesq, sisdr = sq(torch.from_numpy(x).unsqueeze(0))
        r.update(mos=round(float(pesq), 2), stoi=round(float(stoi), 3), sisdr=round(float(sisdr), 1))
        if t['file'] not in cache:
            cache[t['file']] = enc(t['orig'], max_sec=30).squeeze(0).numpy()
        f.write(json.dumps(r) + '\n'); f.flush(); k += 1; done.add(t['file'])
        if k % 100 == 0:
            np.savez(cp, **cache)
            print('%d/%d %.2f с/файл' % (len(done), len(T), (time.time() - t0) / k), flush=True)
    np.savez(cp, **cache)
    print('готово', len(done), flush=True)


if __name__ == '__main__':
    main()

"""Original music bed for the fitout reel. Synthesised from scratch with numpy: no samples, no downloads.

    python3 media/reel/music.py [out.wav] [schedule.json]

96 BPM, Cmaj7 - Am7 - Fmaj7 - G6, one chord a bar. The length and the section changes (kick in, hats in,
the 3D lift, the will-it-fit break, the close) come from the schedule.json that render.cjs writes, so the music
follows reel.html whenever the beats move. Render the pictures first.
"""
import json
import os
import sys
import wave

import numpy as np

SR = 44100
BPM = 96
BEAT = 60 / BPM
BAR = 4 * BEAT
OUT = sys.argv[1] if len(sys.argv) > 1 else "media/reel/out/music.wav"
SCHED = sys.argv[2] if len(sys.argv) > 2 else "media/reel/out/schedule.json"
if not os.path.exists(SCHED):
    sys.exit(f"{SCHED} not found: run node media/reel/render.cjs first (it writes the schedule)")
sched = json.load(open(SCHED))
DUR = sched["duration"]
c = sched["cues"]
KICK_IN, HATS_IN, LIFT_IN, BREAK_IN, DAY2_IN, CLOSE_IN = (c[k] for k in ("KICK_IN", "HATS_IN", "LIFT_IN", "BREAK_IN", "DAY2_IN", "CLOSE_IN"))

N = int(DUR * SR)
t_all = np.arange(N) / SR
rng = np.random.default_rng(7)


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


CHORDS = [  # (bass root, chord tones) as MIDI notes
    (36, [60, 64, 67, 71]),  # Cmaj7
    (33, [57, 60, 64, 67]),  # Am7
    (29, [53, 57, 60, 64]),  # Fmaj7
    (31, [55, 59, 62, 64]),  # G6
]


def chord_at(t):
    return CHORDS[int(t // BAR) % len(CHORDS)]


def env_adsr(n, a, r, sus=1.0):
    e = np.full(n, sus)
    na, nr = int(a * SR), int(r * SR)
    if na:
        e[:na] = np.linspace(0, sus, na)
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def section_gain(t, start, fade=1.0):
    return np.clip((t - start) / fade, 0, 1)


L = np.zeros(N)
R = np.zeros(N)


def add(sig, start, gl=1.0, gr=1.0):
    i0 = int(start * SR)
    if i0 >= N:
        return
    seg = sig[: N - i0]
    L[i0 : i0 + len(seg)] += seg * gl
    R[i0 : i0 + len(seg)] += seg * gr


# ---- pad: additive, slightly detuned per side, long attack, one chord a bar ----
nbars = int(np.ceil(DUR / BAR)) + 1
pad_len = BAR + 1.2
tt = np.arange(int(pad_len * SR)) / SR
for b in range(nbars):
    t0 = b * BAR
    if t0 >= DUR:
        break
    _, notes = CHORDS[b % 4]
    e = env_adsr(len(tt), 0.9, 1.4, 1.0)
    for side, det in ((0, -0.0025), (1, 0.0025)):
        s = np.zeros_like(tt)
        for m in notes:
            f = midi(m) * (1 + det)
            for k, amp in ((1, 1.0), (2, 0.32), (3, 0.14), (4, 0.06)):
                s += amp * np.sin(2 * np.pi * f * k * tt + rng.uniform(0, 6.28))
        s *= e * 0.055
        add(s, t0, 1.0 if side == 0 else 0.0, 0.0 if side == 0 else 1.0)

# ---- drums and bass on a 16th grid ----
kick_env_track = np.zeros(N)
klen = int(0.42 * SR)
kt = np.arange(klen) / SR
kick = np.sin(2 * np.pi * (45 * kt + (120 - 45) * 0.045 * (1 - np.exp(-kt / 0.045)))) * np.exp(-kt / 0.16)
kick += 0.4 * np.sin(2 * np.pi * 52 * kt) * np.exp(-kt / 0.25)
click = rng.standard_normal(int(0.004 * SR)) * 0.25
kick[: len(click)] += click

hlen = int(0.06 * SR)
hn = rng.standard_normal(hlen)
hat = np.diff(np.concatenate([[0], np.diff(np.concatenate([[0], hn]))])) * np.exp(-np.arange(hlen) / SR / 0.012) * 0.08

clen = int(0.22 * SR)
ct = np.arange(clen) / SR
cn = rng.standard_normal(clen)
cn = np.diff(np.concatenate([[0], cn]))
clap = cn * (np.exp(-ct / 0.05) + 0.6 * np.exp(-np.maximum(ct - 0.012, 0) / 0.03) * (ct > 0.012)) * 0.13

blen = int(BEAT / 2 * SR)
bt = np.arange(blen) / SR

step = BEAT / 4
i = 0
while i * step < DUR:
    t = i * step
    s16 = i % 16
    in_break = BREAK_IN <= t < DAY2_IN
    in_close = t >= CLOSE_IN
    drums = not in_break and not in_close
    if drums and t >= KICK_IN and s16 % 4 == 0:
        add(kick * 0.9, t)
        n = min(klen, N - int(t * SR))
        kick_env_track[int(t * SR) : int(t * SR) + n] = np.maximum(kick_env_track[int(t * SR) : int(t * SR) + n], np.exp(-kt[:n] / 0.12))
    if drums and t >= HATS_IN and s16 % 4 == 2:
        add(hat, t, 0.8, 1.0)
    if drums and t >= HATS_IN and s16 % 2 == 1 and LIFT_IN <= t < BREAK_IN:
        add(hat * 0.45, t, 1.0, 0.7)
    if drums and t >= LIFT_IN and s16 in (4, 12) and t < BREAK_IN:
        add(clap, t, 0.9, 1.0)
    if drums and t >= DAY2_IN and s16 in (4, 12):
        add(clap * 0.6, t, 1.0, 0.9)
    # bass: 8th-note pulse on the root, from the kick entry
    if drums and t >= KICK_IN and s16 % 2 == 0:
        root, _ = chord_at(t)
        f = midi(root + 12)
        b = (np.sin(2 * np.pi * f * bt) + 0.35 * np.sin(2 * np.pi * 2 * f * bt)) * np.exp(-bt / 0.18) * env_adsr(blen, 0.004, 0.03)
        add(b * 0.16, t)
    # arp pluck: 16ths through the chord in the 3D section and the close
    if (LIFT_IN <= t < BREAK_IN or t >= CLOSE_IN) and t < DUR - 1.5:
        _, notes = chord_at(t)
        pattern = [0, 1, 2, 3, 2, 1, 2, 3]
        m = notes[pattern[i % 8]] + 12
        plen = int(0.35 * SR)
        pt = np.arange(plen) / SR
        f = midi(m)
        p = (np.sin(2 * np.pi * f * pt) + 0.3 * np.sin(2 * np.pi * 2 * f * pt) + 0.1 * np.sin(2 * np.pi * 3 * f * pt)) * np.exp(-pt / 0.09)
        pan = 0.5 + 0.35 * np.sin(i * 0.7)
        add(p * 0.045, t, 1 - pan + 0.3, pan + 0.3)
    i += 1

# ---- sidechain the whole mix (pad and bass breathe with the kick) ----
duck = 1 - 0.45 * kick_env_track
L *= duck
R *= duck

# ---- room: convolve with a short exponentially decaying noise tail ----
ir_len = int(1.6 * SR)
it = np.arange(ir_len) / SR
for ch in (0, 1):
    ir = rng.standard_normal(ir_len) * np.exp(-it / 0.45)
    ir[0] = 0
    ir /= np.sqrt(np.sum(ir**2))
    x = L if ch == 0 else R
    nfft = 1 << int(np.ceil(np.log2(len(x) + ir_len)))
    wet = np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(ir, nfft), nfft)[: len(x)]
    if ch == 0:
        L = x + 0.22 * wet
    else:
        R = x + 0.22 * wet

# ---- master: fade in, fade out, normalise to -3 dBFS ----
fade = np.clip(t_all / 1.5, 0, 1) * np.clip((DUR - t_all) / 4.0, 0, 1)
L *= fade
R *= fade
peak = max(np.abs(L).max(), np.abs(R).max())
g = 10 ** (-3 / 20) / peak
mix = np.stack([L * g, R * g], axis=1)
pcm = (np.clip(mix, -1, 1) * 32767).astype("<i2")
with wave.open(OUT, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print(f"wrote {OUT}  {DUR:.1f}s")

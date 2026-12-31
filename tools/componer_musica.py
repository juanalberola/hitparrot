"""Genera assets/musica.wav: chiptune original de estilo keygen, sintetizado sin librerías.

Para cambiar la canción edita las notas y ejecuta:  python tools/componer_musica.py
"""
import array
import math
import random
import wave
from pathlib import Path

RATE, OVER, BPM = 22050, 2, 145
STEP = 60 / BPM / 4                       # semicorchea
BARS = 32
N = round(BARS * 16 * STEP * RATE)
mix = [0.0] * N
echo = [0.0] * N


def setup(step_seconds, steps):
    """Prepara otra canción: duración de un paso y número total de pasos."""
    global STEP, N, mix, echo
    STEP, N = step_seconds, round(steps * step_seconds * RATE)
    mix, echo = [0.0] * N, [0.0] * N


NOTES = {n: i for i, n in enumerate("C C# D D# E F F# G G# A A# B".split())}


def midi(name):
    return 12 * (int(name[-1]) + 1) + NOTES[name[:-1]]


def tone(step, length, note, vol, wavefn, attack=.003, decay=0.0, release=.02, vibrato=0.0, wet=0.0, arp=(0,)):
    start, dur = step * STEP, length * STEP
    total, phase = int((dur + release) * RATE), 0.0
    first = int(start * RATE)
    for i in range(total):
        t = i / RATE
        semis = arp[int(t * 50) % len(arp)]   # arpegio a 50 Hz, como en un Amiga
        if vibrato and t > .12:
            semis += vibrato * math.sin(2 * math.pi * 6 * t)
        inc = 440 * 2 ** ((note + semis - 69) / 12) / RATE / OVER
        s = 0.0
        for _ in range(OVER):
            phase = (phase + inc) % 1
            s += wavefn(phase, start + t)
        env = min(1, t / attack) * (math.exp(-decay * t) if decay else 1)
        if t > dur:
            env *= max(0, 1 - (t - dur) / release)
        s *= env * vol / OVER
        k = (first + i) % N                   # la cola se enlaza con el principio del bucle
        mix[k] += s
        if wet:
            echo[k] += s * wet


def pulse(width, sweep=0.0):
    return lambda p, t: 1.0 if p < width + sweep * math.sin(2 * math.pi * .4 * t) else -1.0


def tri(p, t):
    return 4 * abs(p - .5) - 1


def drum(step, kind):
    first = int(step * STEP * RATE)
    length, vol = {"kick": (.16, .50), "snare": (.14, .26), "hat": (.035, .09)}[kind]
    rnd, phase, held = random.Random(7), 0.0, 0.0
    for i in range(int(length * RATE)):
        t = i / RATE
        if kind == "kick":
            phase += (45 + 170 * math.exp(-t * 38)) / RATE
            s = math.sin(2 * math.pi * phase) * math.exp(-t * 16)
        else:
            if kind == "hat" or i % 2 == 0:
                held = rnd.uniform(-1, 1)
            s = held * math.exp(-t * (28 if kind == "snare" else 90))
            if kind == "snare":
                s += .5 * math.sin(2 * math.pi * 185 * t) * math.exp(-t * 30)
        mix[(first + i) % N] += s * vol


MIN, MAJ = (0, 3, 7, 12), (0, 4, 7, 12)
CHORDS_A = [("A", MIN), ("F", MAJ), ("C", MAJ), ("G", MAJ), ("A", MIN), ("F", MAJ), ("D", MIN), ("E", MAJ)]
CHORDS_B = [("F", MAJ), ("G", MAJ), ("E", MIN), ("A", MIN), ("F", MAJ), ("G", MAJ), ("A", MIN), ("E", MAJ)]

# (nota, duración en semicorcheas); "-" es silencio. Cada línea son 2 compases.
TUNE_A = """
E5 3 A5 3 C6 2 B5 2 A5 2 E5 4  F5 3 A5 3 D6 2 C6 4 A5 4
G5 3 C6 3 E6 2 D6 2 C6 2 G5 4  B5 3 D6 3 B5 2 G5 6 - 2
E5 3 A5 3 C6 2 E6 2 D6 2 C6 4  A5 3 C6 3 F6 2 E6 4 C6 4
D6 3 F6 3 D6 2 A5 2 C6 2 D6 4  E6 6 D6 2 B5 4 G#5 4
"""
TUNE_B = """
C6 2 A5 2 F5 2 A5 2 C6 4 F6 4  D6 2 B5 2 G5 2 B5 2 D6 4 G6 4
E6 6 D6 2 B5 4 G5 4  A5 2 B5 2 C6 2 E6 2 A6 6 - 2
F6 3 E6 3 C6 2 A5 4 C6 4  G6 3 F6 3 D6 2 B5 4 D6 4
E6 2 C6 2 A5 2 C6 2 E6 2 A6 2 E6 4  G#6 4 E6 4 B5 4 G#5 4
"""


def play_tune(text, bar, vol):
    parts, step = text.split(), bar * 16
    for name, length in zip(parts[::2], map(int, parts[1::2])):
        if name != "-":
            tone(step, length * .9, midi(name), vol, pulse(.32, .12), decay=1.6, vibrato=.18, wet=.45)
        step += length
    assert step == (bar + 8) * 16, step


def main():
    # intro (8 compases) | tema A | tema B | tema A con todo
    for section, chords in enumerate((CHORDS_A, CHORDS_A, CHORDS_B, CHORDS_A)):
        for i, (root, shape) in enumerate(chords):
            bar = section * 8 + i
            base = midi(root + "4") - (12 if NOTES[root] >= 7 else 0)
            for s in range(0, 16, 2):         # acorde arpegiado
                tone(bar * 16 + s, 1.5, base + 12, .085, pulse(.25), decay=7, arp=shape, wet=.3)
            low = base - 24
            for s, o in ((0, 0), (2, 0), (3, 12), (6, 0), (8, 0), (10, 12), (11, 0), (14, 12)):
                if section or i >= 4:
                    tone(bar * 16 + s, 1.4, low + o, .30, tri, decay=3)
                    tone(bar * 16 + s, 1.2, low + o, .06, pulse(.5), decay=9)
            if section or i >= 6:
                for s in (0, 6, 8) if i % 2 else (0, 8, 10):
                    drum(bar * 16 + s, "kick")
                for s in (4, 12):
                    drum(bar * 16 + s, "snare")
                for s in range(0, 16, 2):
                    drum(bar * 16 + s, "hat")
            if i == 7:                        # redoble al final de cada sección
                for s in (13, 14, 15):
                    drum(bar * 16 + s, "snare")
    play_tune(TUNE_A, 8, .15)
    play_tune(TUNE_B, 16, .15)
    play_tune(TUNE_A, 24, .15)
    save("musica.wav", 3)


def save(name, echo_steps):
    delay = round(echo_steps * STEP * RATE)
    for tap, gain in ((1, .55), (2, .30), (3, .15)):
        for i in range(N):
            mix[i] += echo[i - tap * delay] * gain
    peak = max(map(abs, mix))
    level = .32                               # volumen discreto: suena de fondo mientras trabajas
    data = array.array("h", (round(32767 * level * math.tanh(1.3 * x / peak) / math.tanh(1.3)) for x in mix))
    out = Path(__file__).resolve().parent.parent / "assets" / name
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())
    print(f"{out}: {N / RATE:.1f} s")


if __name__ == "__main__":
    main()

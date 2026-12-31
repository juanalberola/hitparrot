"""Genera assets/pirata.wav: tema pirata original en 6/8, con tambor metálico y concertina.

Ejecuta:  python tools/componer_pirata.py
"""
import math
import random

import componer_musica as s

EIGHTH = 60 / 92 / 3                      # negra con puntillo a 92
BARS = 40
MIN, MAJ = (0, 3, 7), (0, 4, 7)
CHORDS_A = [("D", MIN), ("D", MIN), ("C", MAJ), ("C", MAJ), ("D", MIN), ("A#", MAJ), ("A", MAJ), ("D", MIN)]
CHORDS_B = [("F", MAJ), ("C", MAJ), ("A#", MAJ), ("F", MAJ), ("G", MIN), ("D", MIN), ("A", MAJ), ("A", MAJ)]

# (nota, duración en corcheas); cada línea son 2 compases de 6
TUNE_A = """
A4 1 D5 2 F5 1 E5 2   D5 1 A4 2 F4 1 A4 2
C5 1 E5 2 G5 1 F5 2   E5 3 C5 3
A4 1 D5 2 F5 1 A5 2   G5 1 F5 1 D5 1 A#4 3
A4 2 C#5 1 E5 2 G5 1  F5 1 E5 1 C#5 1 D5 3
"""
TUNE_B = """
A5 3 C6 2 A5 1        G5 3 E5 2 C5 1
D5 1 F5 1 A#5 1 A5 2 G5 1   F5 3 C5 3
D5 1 G5 2 A#5 1 A5 1 G5 1   F5 1 A5 2 D5 3
E5 2 G5 1 C#6 2 A5 1  A5 3 E5 1 C#5 1 A4 1
"""


def steel(p, t):                          # tambor metálico
    a = 2 * math.pi * p
    return .62 * math.sin(a) + .30 * math.sin(2 * a) + .16 * math.sin(3 * a) + .08 * math.sin(5 * a)


def reed(p, t):                           # lengüeta de concertina, con temblor
    return (.6 if p < .38 else -.6) * (1 + .18 * math.sin(2 * math.pi * 5.5 * t))


def tune(text, bar, wave, vol, shift=0, decay=3.2, wet=.4):
    parts, step = text.split(), bar * 6
    for name, length in zip(parts[::2], map(int, parts[1::2])):
        s.tone(step, length * .92, s.midi(name) + shift, vol, wave, decay=decay, release=.05, wet=wet)
        step += length
    assert step == (bar + 8) * 6, step


def sea(start_bar, bars, vol):
    """Oleaje: ruido suave que sube y baja."""
    rnd, low = random.Random(3), 0.0
    first, total = int(start_bar * 6 * s.STEP * s.RATE), int(bars * 6 * s.STEP * s.RATE)
    for i in range(total):
        x = i / total
        low += .09 * (rnd.uniform(-1, 1) - low)
        s.mix[(first + i) % s.N] += low * vol * math.sin(math.pi * x) * (.55 + .45 * math.sin(2 * math.pi * bars / 4 * x))


def main():
    s.setup(EIGHTH, BARS * 6)
    # intro | A | A con concertina | B | A final
    for section, chords in enumerate((CHORDS_A, CHORDS_A, CHORDS_A, CHORDS_B, CHORDS_A)):
        for i, (root, shape) in enumerate(chords):
            at = (section * 8 + i) * 6
            low = s.midi(root + "2")
            for step, note in ((0, low), (3, low + 7 if low < 45 else low - 5)):
                s.tone(at + step, 2.2, note, .30, s.tri, decay=2.4)
            for step in (1, 2, 4, 5):     # pum-chas-chas
                for n in shape:
                    note = s.midi(root + "4") + n
                    s.tone(at + step, .55, note - 12 if note > 71 else note, .035, reed, decay=5)
            if section or i >= 4:
                for step in range(6):
                    s.drum(at + step, "hat")
                s.drum(at, "kick")
                if section:
                    s.drum(at + 3, "snare")
                if i == 7:
                    s.drum(at + 4, "snare")
                    s.drum(at + 5, "snare")
    tune(TUNE_A, 8, steel, .24)
    tune(TUNE_A, 16, steel, .24)
    tune(TUNE_A, 16, reed, .06, shift=-12, decay=.6, wet=.1)
    tune(TUNE_B, 24, steel, .24)
    tune(TUNE_B, 24, reed, .05, shift=-12, decay=.6, wet=.1)
    tune(TUNE_A, 32, steel, .22)
    tune(TUNE_A, 32, reed, .08, decay=.6, wet=.2)
    sea(38, 8, .55)                       # enlaza el final con la intro
    s.save("pirata.wav", 2)


if __name__ == "__main__":
    main()

"""Música de fondo en bucle con lo que ya trae cada sistema, sin instalar nada más."""
from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
SONGS = {"keygen": ("Keygen", ASSETS / "musica.wav"), "pirata": ("Taberna pirata", ASSETS / "pirata.wav")}


def _player() -> list[str] | None:
    options = [["afplay"]] if sys.platform == "darwin" else [["paplay"], ["pw-play"], ["aplay", "-q"]]
    return next((o for o in options if shutil.which(o[0])), None)


class Music:
    def __init__(self, song="keygen"):
        self.song = song if song in SONGS else "keygen"
        self.playing = False
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._run = 0
        self.available = self.path.is_file() and (sys.platform == "win32" or _player() is not None)

    @property
    def path(self) -> Path:
        return SONGS[self.song][1]

    def choose(self, song):
        """Cambia de canción y la hace sonar."""
        self.stop()
        self.song = song
        self.play()

    def play(self):
        if self.playing or not self.available:
            return
        self.playing = True
        if sys.platform == "win32":
            import winsound
            try:
                winsound.PlaySound(str(self.path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP
                                   | winsound.SND_NODEFAULT)
            except RuntimeError:                 # equipo sin salida de audio
                self.playing = False
            return
        self._run += 1
        threading.Thread(target=self._loop, args=(self._run, _player()), daemon=True).start()

    def _loop(self, run, player):
        while True:
            with self._lock:
                if run != self._run or not self.playing:
                    return
                try:
                    proc = self._proc = subprocess.Popen(
                        player + [str(self.path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                except OSError:
                    return
            began = time.monotonic()
            if proc.wait() != 0 and time.monotonic() - began < 2:
                return                           # no hay audio: no se insiste

    def stop(self):
        if not self.playing:
            return
        self.playing = False
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(None, 0)
            return
        with self._lock:
            self._run += 1
            if self._proc and self._proc.poll() is None:
                self._proc.terminate()

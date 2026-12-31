"""Todo lo que habla con el móvil Android a través de adb."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

_NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
_PKG = re.compile(r"[A-Za-z][\w]*(\.[\w]+)+")
PROPS = ("log.tag.FA", "log.tag.FA-SVC", "debug.firebase.analytics.app")


class AdbError(Exception):
    pass


@dataclass
class Device:
    serial: str
    state: str
    model: str = ""

    @property
    def ready(self):
        return self.state == "device"


# adb viene dentro del paquete adbutils de PyPI. Se fija la versión y se comprueba su huella.
# El adb de Mac sirve para Intel y para chip Apple, aunque el paquete solo indique Intel.
_ADB_PACKAGE = "adbutils==2.12.0"
_ADB_WHEELS = {
    "win32": ("win_amd64", "e7629bb5783f4aa40942889da1455c879b21f9d1cc057596003b42f3371543be"),
    "darwin": ("macosx_10_9_x86_64", "adf131c746519f8a9576765d8f1315396d2573c9f178d6104e2a42dc9a714a3f"),
    "linux": ("manylinux1_x86_64", "fe2699b15150c828a7f81c4753e2f22da9c506b72ac785658ddd90c1362701ee"),
}
_ROOT = Path(__file__).resolve().parent.parent
_BUNDLED = _ROOT / ".adb"


def _bundled_adb() -> Path:
    return _BUNDLED / "adbutils" / "binaries" / ("adb.exe" if sys.platform == "win32" else "adb")


def install_adb(platform: str = sys.platform) -> str:
    """Descarga adb en la carpeta .adb de la app. Devuelve la ruta."""
    wheel, digest = _ADB_WHEELS[platform]
    with tempfile.TemporaryDirectory() as tmp:
        req = Path(tmp) / "adb.txt"
        req.write_text(f"{_ADB_PACKAGE} --hash=sha256:{digest}\n", encoding="utf-8")
        try:
            r = subprocess.run(
                [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-deps",
                 "--only-binary=:all:", "--require-hashes", "--platform", wheel, "--upgrade",
                 "--target", str(_BUNDLED), "-r", str(req)],
                capture_output=True, timeout=300, encoding="utf-8", errors="replace",
                stdin=subprocess.DEVNULL, **_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise AdbError("La descarga de adb ha tardado demasiado.")
    if r.returncode != 0:
        lines = [x for x in r.stderr.splitlines() if x.startswith("ERROR")]
        raise AdbError(lines[-1] if lines else "pip no ha podido descargar adb.")
    path = _bundled_adb()
    if platform != "win32" and path.is_file():
        path.chmod(0o755)
    return str(path)


def find_adb(saved: str = "") -> str | None:
    exe = "adb.exe" if sys.platform == "win32" else "adb"
    home = Path.home()
    candidates = [Path(saved)] if saved else []
    candidates.append(_ROOT / "platform-tools" / exe)
    if on_path := shutil.which("adb"):
        candidates.append(Path(on_path))
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(var):
            candidates.append(Path(os.environ[var]) / "platform-tools" / exe)
    candidates += [
        home / "Library/Android/sdk/platform-tools" / exe,
        home / "AppData/Local/Android/Sdk/platform-tools" / exe,
        home / "Android/Sdk/platform-tools" / exe,
        Path("/opt/homebrew/bin/adb"), Path("/usr/local/bin/adb"),
        Path("C:/platform-tools") / exe,
        _bundled_adb(),
    ]
    return next((str(c) for c in candidates if c.is_file()), None)


class Adb:
    def __init__(self, path: str):
        self.path = path

    def run(self, *args, serial=None, timeout=20) -> str:
        cmd = [self.path] + (["-s", serial] if serial else []) + list(args)
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=timeout, encoding="utf-8",
                               errors="replace", stdin=subprocess.DEVNULL, **_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise AdbError("El móvil no responde. Desconecta y vuelve a conectar el cable.")
        except OSError as e:
            raise AdbError(f"No se puede ejecutar adb: {e}")
        if r.returncode != 0:
            raise AdbError((r.stderr or r.stdout).strip() or f"adb ha fallado ({r.returncode})")
        return r.stdout

    def shell(self, serial, command, timeout=20) -> str:
        return self.run("shell", command, serial=serial, timeout=timeout)

    def devices(self) -> list[Device]:
        out = []
        for line in self.run("devices", "-l").splitlines():
            m = re.match(r"^(\S+)\s+(device|unauthorized|offline|authorizing|recovery|no permissions)\b(.*)$", line)
            if m:
                model = re.search(r"model:(\S+)", m[3])
                out.append(Device(m[1], m[2], model[1].replace("_", " ") if model else ""))
        return out

    def packages(self, serial, system=False) -> list[str]:
        out = self.shell(serial, "pm list packages" + ("" if system else " -3"))
        return sorted(l[8:].strip() for l in out.splitlines() if l.startswith("package:"))

    def foreground(self, serial) -> str | None:
        out = self.shell(serial, "dumpsys activity activities")
        m = re.search(r"(?:topResumedActivity|mResumedActivity|ResumedActivity)\b[^\n]*?\s([\w.]+)/", out)
        return m[1] if m else None

    # -- sesión de debug
    def prepare(self, serial, package, debugview: bool) -> dict:
        """Activa los logs de Firebase. Devuelve los valores previos para restaurarlos."""
        if not _PKG.fullmatch(package):
            raise AdbError(f"Nombre de package no válido: {package}")
        previous = {p: self.shell(serial, f"getprop {p}").strip() for p in PROPS}
        self.shell(serial, "setprop log.tag.FA VERBOSE; setprop log.tag.FA-SVC VERBOSE")
        if debugview:
            self.shell(serial, f"setprop debug.firebase.analytics.app {package}")
        return previous

    def restore(self, serial, previous: dict, debugview: bool, timeout=6):
        cmds = []
        for prop, value in previous.items():
            if prop.startswith("debug."):
                if not debugview:
                    continue
                value = value or ".none."
            if re.fullmatch(r"[\w.]*", value):
                cmds.append(f'setprop {prop} "{value}"')
        self.shell(serial, "; ".join(cmds), timeout=timeout)

    def clock(self, serial) -> tuple[float, str, str]:
        """(epoch, zona horaria, hora en formato logcat) del móvil."""
        epoch, tz, stamp = self.shell(serial, "date '+%s|%z|%m-%d %H:%M:%S.000'").strip().split("|")
        return float(epoch), tz, stamp

    def restart(self, serial, package):
        self.shell(serial, f"am force-stop {package}")
        self.launch(serial, package)

    def launch(self, serial, package):
        out = self.shell(serial, "cmd package resolve-activity --brief -c android.intent.category.LAUNCHER "
                                 f"{package} 2>/dev/null; true")
        last = (out.strip().splitlines() or [""])[-1].strip()
        if re.fullmatch(r"[\w.]+/[\w.$]+", last):
            result = self.shell(serial, f"am start -n '{last}' 2>&1; true")
            if "Error" not in result:
                return
        out = self.shell(serial, f"monkey -p {package} -c android.intent.category.LAUNCHER 1 2>&1; true")
        if "No activities found" in out:
            raise AdbError("Esta app no se puede abrir desde aquí. Ábrela a mano en el móvil.")


class LogReader(threading.Thread):
    """Lee logcat en segundo plano y entrega (línea, proceso) a on_line."""

    def __init__(self, adb: Adb, serial: str, since: str, on_line, on_end):
        super().__init__(daemon=True)
        self.adb, self.serial, self.since = adb, serial, since
        self.on_line, self.on_end = on_line, on_end
        self.proc: subprocess.Popen | None = None
        self.stopped = False
        self._names: dict[int, tuple[float, str | None]] = {}

    def run(self):
        error = ""
        try:
            self.proc = subprocess.Popen(
                [self.adb.path, "-s", self.serial, "logcat", "-v", "threadtime", "-T", self.since,
                 "-s", "FA:V", "FA-SVC:V"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                encoding="utf-8", errors="replace", bufsize=1, **_NO_WINDOW)
            if self.stopped:
                self.proc.terminate()
            for line in self.proc.stdout:
                line = line.rstrip("\r\n")
                m = re.match(r"^[\d\-]+ [\d:.]+\s+(\d+)\s", line)
                if not m:
                    error = line if not line.startswith("-----") else error
                    continue
                self.on_line(line, self._process(int(m[1])))
        except OSError as e:
            error = str(e)
        if not self.stopped:
            self.on_end(error)

    def _process(self, pid) -> str | None:
        seen, name = self._names.get(pid, (0, None))
        now = time.monotonic()
        if name and now - seen < 60 or not name and seen and now - seen < 1:
            return name
        try:
            # Se consulta en el momento porque la app cambia de PID cada vez que se reinicia.
            for row in self.adb.shell(self.serial, "ps -A 2>/dev/null || ps", timeout=8).splitlines():
                cols = row.split()
                if len(cols) > 3 and cols[1].isdigit():
                    self._names[int(cols[1])] = (now, cols[-1])
        except AdbError:
            pass
        if self._names.get(pid, (0, None))[0] != now:
            # Si el proceso ya ha muerto se conserva el último nombre conocido.
            self._names[pid] = (now, name)
        return self._names[pid][1]

    def stop(self):
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

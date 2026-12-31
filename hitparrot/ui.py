"""Interfaz gráfica (PySide6)."""
from __future__ import annotations

import json
import ipaddress
import queue
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSettings, Qt, QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import (
    QActionGroup, QBrush, QColor, QDesktopServices, QFont, QFontDatabase, QIcon, QImage, QKeySequence, QPainter, QPixmap, QShortcut)
from PySide6.QtNetwork import QAbstractSocket, QNetworkInterface
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
    QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import export, skins
from .adb import Adb, AdbError, LogReader, find_adb, install_adb
from .ios import IosProxy, clean_host
from .music import SONGS, Music
from .parser import ECOMMERCE_PARAMS, Event, Session, parse_line, parse_offset

ICON = skins.ASSETS / "icono.png"
T = skins.SKINS["default"]                       # skin activa; la cambia MainWindow.set_skin


def label(text="", name="", wrap=True):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(wrap)
    if name:
        w.setObjectName(name)
    return w


def button(text, slot, name=""):
    b = QPushButton(text)
    b.clicked.connect(lambda *_: slot())
    if name:
        b.setObjectName(name)
    return b


def show_value(v) -> str:
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v)


# ------------------------------------------------------------ tareas en segundo plano
class Bridge(QObject):
    """Devuelve los resultados de los hilos de trabajo al hilo de la interfaz."""
    result = Signal(object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.result.connect(self._call, Qt.QueuedConnection)

    @Slot(object, object)
    def _call(self, fn, value):
        fn(value)


class Task(QRunnable):
    def __init__(self, bridge, fn, done, failed):
        super().__init__()
        self.bridge, self.fn, self.done, self.failed = bridge, fn, done, failed

    def run(self):
        try:
            callback, value = self.done, self.fn()
        except Exception as e:  # noqa: BLE001 - cualquier fallo se muestra al usuario
            callback, value = self.failed, str(e) or type(e).__name__
        try:
            self.bridge.result.emit(callback, value)
        except RuntimeError:                     # la ventana ya se ha cerrado
            pass


# ------------------------------------------------------------ pasos previos
class Step(QWidget):
    """Página centrada con título y ayuda."""

    def __init__(self, title, help_text):
        super().__init__()
        self.setObjectName("page")
        outer = QHBoxLayout(self)
        box = QWidget(objectName="panel")
        box.setAttribute(Qt.WA_StyledBackground)
        box.setMaximumWidth(700)
        outer.addStretch(1)
        outer.addWidget(box, 8)
        outer.addStretch(1)
        self.body = QVBoxLayout(box)
        self.reskin()
        self.body.setSpacing(12)
        self.body.addWidget(label(title, "h1"))
        self.help = label(help_text, "muted")
        self.body.addWidget(self.help)


    def reskin(self):
        # Con paisaje de fondo el contenido va dentro de un panel, para que se lea bien.
        self.body.setContentsMargins(*((30, 26, 30, 24) if T.art else (30, 36, 30, 28)))
        self.layout().setContentsMargins(*((11, 22, 11, 10) if T.art else (11, 11, 11, 11)))


class Backdrop(QWidget):
    """Fondo de la ventana con el paisaje de la skin."""

    def __init__(self):
        super().__init__()
        self.cache = None

    def paintEvent(self, e):
        key = (T.label, self.width(), self.height(), self.devicePixelRatioF())
        if self.cache is None or self.cache[0] != key:
            pix = QPixmap(self.size() * key[3])
            pix.setDevicePixelRatio(key[3])
            pix.fill(QColor(T.bg))
            if T.art:
                p = QPainter(pix)
                p.setRenderHint(QPainter.Antialiasing)
                T.art(p, self.width(), self.height())
                p.end()
            self.cache = (key, pix)
        QPainter(self).drawPixmap(0, 0, self.cache[1])


class OsPage(Step):
    def __init__(self, win):
        super().__init__("¿Qué quieres depurar?", "Elige el sistema operativo del móvil.")
        brand = QHBoxLayout()
        brand.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(QIcon(str(ICON)).pixmap(52, 52))
        logo.setAccessibleName("Loro de HitParrot")
        brand.addWidget(logo)
        brand.addWidget(label("HitParrot", "h1", wrap=False))
        brand.addStretch(1)
        self.body.insertLayout(0, brand)
        self.body.insertSpacing(1, 10)
        row = QHBoxLayout()
        row.setSpacing(16)
        android = button("Android", win.go_devices, "os")
        ios = button("iOS", win.go_ios, "os")
        for b in (android, ios):
            b.setFixedHeight(116)
        row.addWidget(android)
        row.addWidget(ios)
        self.body.addSpacing(12)
        self.body.addLayout(row)
        self.body.addSpacing(8)
        self.body.addWidget(button("Abrir un log guardado", win.open_log, "link"), alignment=Qt.AlignLeft)
        self.body.addStretch(1)


class DevicePage(Step):
    def __init__(self, win):
        super().__init__("Selecciona el dispositivo",
                         "Conecta el móvil por USB con la depuración USB activada. La lista se actualiza sola.")
        self.win = win
        self.list = QListWidget()
        self.list.itemSelectionChanged.connect(self._sync)
        self.list.itemActivated.connect(lambda *_: self._next())
        self.body.addWidget(self.list, 1)
        self.msg = label("", "error")
        self.body.addWidget(self.msg)
        self.adb_row = QWidget()
        r = QHBoxLayout(self.adb_row)
        r.setContentsMargins(0, 0, 0, 0)
        r.addWidget(button("Reintentar", self.install))
        r.addWidget(button("Descargar adb de Google", lambda: QDesktopServices.openUrl(
            QUrl("https://developer.android.com/tools/releases/platform-tools"))))
        r.addWidget(button("Buscar adb en este equipo", win.locate_adb))
        r.addStretch(1)
        self.body.addWidget(self.adb_row)
        self.adb_row.hide()
        self.installing = False
        nav = QHBoxLayout()
        nav.addWidget(button("Atrás", win.go_os))
        nav.addStretch(1)
        self.next = button("Continuar", self._next, "primary")
        nav.addWidget(self.next)
        self.body.addLayout(nav)
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.refresh)
        self.busy = False
        self.devices = []

    def showEvent(self, e):
        self.refresh()
        self.timer.start()

    def hideEvent(self, e):
        self.timer.stop()

    def refresh(self):
        if self.win.adb is None:
            if not self.installing and not self.adb_row.isVisible():
                self.install()
            self._sync()
            return
        self.adb_row.hide()
        if not self.busy:
            self.busy = True
            self.win.task(self.win.adb.devices, self._loaded, self._failed)

    def install(self):
        self.installing = True
        self.adb_row.hide()
        self.msg.setText("Instalando adb, la herramienta de Google para hablar con móviles Android. "
                         "Solo ocurre la primera vez…")

        def done(path):
            self.installing = False
            if self.win.adb is None:
                self.win.adb = Adb(path)
            self.msg.setText("")
            self.refresh()

        def failed(text):
            self.installing = False
            self.msg.setText(f"No se ha podido instalar adb. {text}\nReintenta con conexión a internet, "
                             "o descárgalo de Google e indícame dónde está.")
            self.adb_row.show()
        self.win.task(install_adb, done, failed)

    def _failed(self, text):
        self.busy = False
        self.msg.setText(text)

    def _loaded(self, devices):
        self.busy = False
        if devices != self.devices or not self.list.count():
            current = self._current()
            self.devices = devices
            self.list.clear()
            for d in devices:
                note = {"device": "", "unauthorized": "  ·  acepta el aviso en la pantalla del móvil",
                        "authorizing": "  ·  autorizando…"}.get(d.state, f"  ·  {d.state}")
                it = QListWidgetItem(f"{d.model or 'Android'}  ({d.serial}){note}")
                it.setData(Qt.UserRole, d)
                if not d.ready:
                    it.setFlags(Qt.NoItemFlags)
                self.list.addItem(it)
                if d.ready and (current is None or current.serial == d.serial):
                    if self.list.currentItem() is None or current:
                        self.list.setCurrentItem(it)
        self.msg.setText("" if devices else "Todavía no veo ningún móvil. En el móvil: Ajustes > Opciones de "
                                            "desarrollador > Depuración USB.")
        self._sync()

    def _current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it and it.isSelected() else None

    def _sync(self):
        d = self._current()
        self.next.setEnabled(bool(d and d.ready))

    def _next(self):
        d = self._current()
        if d and d.ready:
            self.win.go_packages(d)


class PackagePage(Step):
    def __init__(self, win):
        super().__init__("Selecciona el package", "")
        self.win = win
        top = QHBoxLayout()
        self.search = QLineEdit(placeholderText="Buscar, por ejemplo com.miempresa")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._next)
        top.addWidget(self.search, 1)
        top.addWidget(button("Usar la app abierta en el móvil", self._foreground))
        self.body.addLayout(top)
        self.list = QListWidget()
        self.list.itemSelectionChanged.connect(self._sync)
        self.list.itemActivated.connect(lambda *_: self._next())
        self.body.addWidget(self.list, 1)
        self.system = QCheckBox("Mostrar también apps del sistema")
        self.system.toggled.connect(self.load)
        self.body.addWidget(self.system)
        self.restart = QCheckBox("Reiniciar la app al empezar")
        self.restart.setToolTip("Recomendado: Firebase solo lee el nivel de log al arrancar. No borra datos de la app.")
        self.restart.setChecked(True)
        self.body.addWidget(self.restart)
        self.debugview = QCheckBox("Activar el modo debug de Firebase")
        self.debugview.setToolTip("Los eventos se envían casi al momento, se ven en DebugView y Google los excluye "
                                  "de los informes. Se desactiva al terminar.")
        self.debugview.setChecked(True)
        self.body.addWidget(self.debugview)
        self.msg = label("", "error")
        self.body.addWidget(self.msg)
        nav = QHBoxLayout()
        nav.addWidget(button("Atrás", win.go_devices))
        nav.addStretch(1)
        self.next = button("Empezar debug", self._next, "primary")
        nav.addWidget(self.next)
        self.body.addLayout(nav)

    def load(self, *_):
        d = self.win.device
        self.help.setText(f"Apps instaladas en {d.model or d.serial}.")
        self.list.clear()
        self.msg.setText("Leyendo apps…")
        self._sync()
        system = self.system.isChecked()
        self.win.task(lambda: (d, self.win.adb.packages(d.serial, system)), self._loaded, self.msg.setText)

    def _loaded(self, result):
        device, packages = result
        if device is not self.win.device:
            return
        self.list.clear()
        self.list.addItems(packages)
        self.msg.setText("" if packages else "No hay apps instaladas por el usuario.")
        last = self.win.settings.value("package", "")
        self._select(last)
        self._filter()

    def _select(self, package):
        found = self.list.findItems(package, Qt.MatchExactly) if package else []
        if found:
            self.list.setCurrentItem(found[0])
            self.list.scrollToItem(found[0])
        return bool(found)

    def _foreground(self):
        d = self.win.device

        def done(pkg):
            if not pkg:
                return self.msg.setText("No veo ninguna app abierta en primer plano.")
            self.search.clear()
            if not self._select(pkg):
                self.list.addItem(pkg)
                self._select(pkg)
            self.msg.setText("")
        self.win.task(lambda: self.win.adb.foreground(d.serial), done, self.msg.setText)

    def _filter(self, *_):
        text = self.search.text().strip().lower()
        visible = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(text not in it.text().lower())
            if not it.isHidden():
                visible.append(it)
        cur = self.list.currentItem()
        if visible and text and (cur is None or cur.isHidden()):
            self.list.setCurrentItem(visible[0])
        self._sync()

    def _current(self):
        it = self.list.currentItem()
        return it.text() if it and it.isSelected() and not it.isHidden() else None

    def _sync(self):
        self.next.setEnabled(self._current() is not None)

    def _next(self):
        if pkg := self._current():
            self.win.start_debug(pkg, self.restart.isChecked(), self.debugview.isChecked())


# ------------------------------------------------------------ pasos de iPhone
def local_ips() -> list[str]:
    """Direcciones de este ordenador en la red local, la más probable primero."""
    virtual = ("vethernet", "virtualbox", "vmware", "docker", "wsl", "utun", "tun", "tap", "vpn", "br-")
    found = []
    for iface in QNetworkInterface.allInterfaces():
        flags = iface.flags()
        if not flags & QNetworkInterface.IsUp or flags & QNetworkInterface.IsLoopBack:
            continue
        name = f"{iface.humanReadableName()} {iface.name()}".lower()
        for entry in iface.addressEntries():
            if entry.ip().protocol() != QAbstractSocket.IPv4Protocol:
                continue
            ip = entry.ip().toString()
            if ipaddress.ip_address(ip).is_private and not ip.startswith("169.254."):
                rank = (any(v in name for v in virtual), iface.type() != QNetworkInterface.Wifi,
                        not ip.startswith("192.168."))
                found.append((rank, ip))
    return list(dict.fromkeys(ip for _, ip in sorted(found)))


def qr_pixmap(text: str, size=180) -> QPixmap:
    import segno
    rows = [bytes(row) for row in segno.make(text, error="m", micro=False).matrix_iter(border=3)]
    n = len(rows)
    img = QImage(n, n, QImage.Format_RGB32)
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            img.setPixelColor(x, y, QColor("black" if dark else "white"))
    return QPixmap.fromImage(img).scaled(n * (size // n), n * (size // n))


class IosConnectPage(Step):
    STEPS = (("page", "Página abierta en el iPhone"), ("connected", "Proxy configurado"),
             ("trusted", "Certificado de confianza"))

    def __init__(self, win):
        super().__init__("Conecta el iPhone", "El iPhone y este ordenador tienen que estar en la misma wifi. "
                                             "No hace falta cable.")
        self.win = win
        row = QHBoxLayout()
        row.setSpacing(20)
        self.qr = QLabel()
        self.qr.setFixedSize(190, 190)
        self.qr.setAlignment(Qt.AlignCenter)
        self.qr.setObjectName("qr")
        self.qr.setAccessibleName("Código QR con la página de configuración del iPhone")
        row.addWidget(self.qr, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(label("Escanea el código con la cámara del iPhone y sigue los pasos en Safari."))
        self.address = label("")
        self.address.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.address)
        self.ips = QComboBox()
        self.ips.setAccessibleName("Dirección de este ordenador")
        self.ips.currentTextChanged.connect(self._address)
        self.ips_label = label("Si la página no se abre, prueba con otra dirección:", "muted")
        col.addWidget(self.ips_label)
        col.addWidget(self.ips, 0, Qt.AlignLeft)
        col.addWidget(label("Si Windows o Mac preguntan si Python puede recibir conexiones, acepta (en redes privadas).",
                            "muted"))
        col.addStretch(1)
        row.addLayout(col, 1)
        self.body.addSpacing(8)
        self.body.addLayout(row)
        self.body.addSpacing(8)
        self.checks = {key: label("") for key, _ in self.STEPS}
        for w in self.checks.values():
            self.body.addWidget(w)
        self.msg = label("", "error")
        self.body.addWidget(self.msg)
        self.body.addStretch(1)
        nav = QHBoxLayout()
        nav.addWidget(button("Atrás", win.leave_ios))
        nav.addStretch(1)
        self.retry = button("Reintentar", win.go_ios)
        nav.addWidget(self.retry)
        self.next = button("Continuar", win.go_ios_apps, "primary")
        nav.addWidget(self.next)
        self.body.addLayout(nav)

    def starting(self):
        self.msg.setText("Arrancando el proxy…")
        self.qr.clear()
        self.address.clear()
        self.retry.hide()
        self.refresh()

    def failed(self, text):
        self.msg.setText(text)
        self.retry.show()

    def started(self):
        ips = local_ips()
        current = self.ips.currentText()
        self.ips.blockSignals(True)
        self.ips.clear()
        self.ips.addItems(ips)
        if current in ips:
            self.ips.setCurrentText(current)
        self.ips.blockSignals(False)
        for w in (self.ips, self.ips_label):
            w.setVisible(len(ips) > 1)
        self.msg.setText("" if ips else "Este ordenador no está conectado a ninguna red local.")
        self.retry.setVisible(not ips)
        self._address()
        self.refresh()

    def _address(self, *_):
        ip, proxy = self.ips.currentText(), self.win.proxy
        if ip and proxy:
            url = f"http://{ip}:{proxy.page_port}"
            self.qr.setPixmap(qr_pixmap(url))
            self.address.setText(f"Página: {url}\nProxy: servidor {ip}, puerto {proxy.port}")

    def refresh(self):
        state = self.win.ios_state
        for key, text in self.STEPS:
            ok = key in state or key == "page" and "connected" in state
            self.checks[key].setText(("✓  " if ok else "○  ") + text)
            self.checks[key].setStyleSheet(f"color: {T.ok if ok else T.muted};")
        if "trusted" in state:
            self.msg.clear()
        elif "untrusted" in state:
            self.msg.setText("El iPhone rechaza el certificado. Revisa los pasos 2 y 3 de la página: hay que instalarlo "
                             "y también activarlo en Ajustes de confianza de los certificados.")
        self.next.setEnabled("trusted" in state or "connected" in state and "untrusted" not in state)


class IosAppPage(Step):
    def __init__(self, win):
        super().__init__("Selecciona la app", "Abre en el iPhone la app que quieres depurar, úsala un poco y mándala a "
                                             "segundo plano. Aparecerá aquí con su primer envío.")
        self.win = win
        self.list = QListWidget()
        self.list.itemSelectionChanged.connect(self._sync)
        self.list.itemActivated.connect(lambda *_: self._next())
        self.body.addWidget(self.list, 1)
        self.msg = label("", "muted")
        self.body.addWidget(self.msg)
        self.body.addWidget(label("¿La app envía los datos a un dominio propio (server-side)? Añádelo:", "muted"))
        row = QHBoxLayout()
        self.host = QLineEdit(placeholderText="sgtm.miempresa.com")
        self.host.setAccessibleName("Dominio server-side")
        self.host.setText(win.settings.value("ios_host", ""))
        self.host.returnPressed.connect(self.apply_host)
        row.addWidget(self.host, 1)
        row.addWidget(button("Aplicar", self.apply_host))
        self.body.addLayout(row)
        nav = QHBoxLayout()
        nav.addWidget(button("Atrás", win.go_ios))
        nav.addStretch(1)
        self.next = button("Empezar debug", self._next, "primary")
        nav.addWidget(self.next)
        self.body.addLayout(nav)
        self._sync()

    def hosts(self):
        return [h for h in map(clean_host, self.host.text().split(",")) if h]

    def apply_host(self):
        text, hosts = self.host.text().strip(), self.hosts()
        if text and not hosts:
            self.msg.setText("Ese dominio no es válido. Escríbelo así: sgtm.miempresa.com")
            return
        self.win.settings.setValue("ios_host", ", ".join(hosts))
        if self.win.proxy:
            self.win.proxy.set_extra(hosts)
        self.msg.setText(f"Leyendo también {', '.join(hosts)}." if hosts else "Solo los dominios de Google.")

    def refresh(self):
        current = self._current()
        for app, count in self.win.ios_apps().items():
            text = f"{app}  ·  {count} evento{'s' if count != 1 else ''}"
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.UserRole) == app:
                    self.list.item(i).setText(text)
                    break
            else:
                it = QListWidgetItem(text)
                it.setData(Qt.UserRole, app)
                self.list.addItem(it)
                if current is None and self.list.count() == 1:
                    self.list.setCurrentItem(it)
        state = self.win.ios_state
        if "trusted" not in state and "untrusted" in state:
            self.msg.setText("El iPhone rechaza el certificado. Vuelve atrás y revisa los pasos 2 y 3.")
        elif "unreadable" in state and not self.list.count():
            self.msg.setText("Ha llegado un envío de Firebase con un formato que no sé leer.")
        elif not self.list.count() and (not self.msg.text() or self.msg.text().startswith("El iPhone rechaza")):
            self.msg.setText("Esperando el primer envío…")
        elif self.list.count() and self.msg.text().startswith(("Esperando", "El iPhone rechaza", "Ha llegado")):
            self.msg.clear()
        self._sync()

    def _current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it and it.isSelected() else None

    def _sync(self):
        self.next.setEnabled(self._current() is not None)

    def _next(self):
        if app := self._current():
            self.win.start_ios_debug(app)


# ------------------------------------------------------------ detalle de un evento
class ParamTree(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setHeaderLabels(["Parámetro", "Valor", "Tipo"])
        self.setWordWrap(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.setColumnWidth(0, 210)
        self.setColumnWidth(2, 64)
        self.mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)

    def _menu(self, pos):
        if it := self.itemAt(pos):
            m = QMenu(self)
            m.addAction("Copiar valor", lambda: QApplication.clipboard().setText(it.text(1)))
            m.addAction("Copiar nombre", lambda: QApplication.clipboard().setText(it.text(0)))
            m.exec(self.viewport().mapToGlobal(pos))

    def group(self, title):
        g = QTreeWidgetItem(self, [title])
        g.setFirstColumnSpanned(True)
        g.setForeground(0, QBrush(QColor(T.muted)))
        g.setExpanded(True)
        return g

    def row(self, parent, name, value, typ=""):
        complex_ = isinstance(value, (list, dict)) and value
        text = (f"{len(value)} producto{'s' if len(value) != 1 else ''}" if isinstance(value, list) and name == "items"
                else show_value(value))
        it = QTreeWidgetItem(parent, [name, text, typ])
        it.setFont(1, self.mono)
        it.setToolTip(1, text)
        it.setForeground(2, QBrush(QColor(T.muted)))
        if complex_:
            pairs = value.items() if isinstance(value, dict) else ((f"[{n}]", v) for n, v in enumerate(value))
            for k, v in pairs:
                self.row(it, k, v)
        return it


class Detail(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 0, 0, 0)
        self.title = label("Selecciona un evento", "h2")
        self.title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.sub = label("", "muted")
        self.warn = label("", "warn")
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        lay.addWidget(self.warn)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.params = ParamTree()
        self.tabs.addTab(self.params, "Parámetros")
        shop = QWidget()
        s = QVBoxLayout(shop)
        s.setContentsMargins(0, 0, 0, 0)
        self.shop = ParamTree()
        self.items = QTableWidget()
        self.items.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.items.verticalHeader().setVisible(False)
        self.items.setShowGrid(False)
        self.items.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.items.horizontalHeader().setHighlightSections(False)
        self.items_label = label("", "muted")
        s.addWidget(self.shop, 3)
        s.addWidget(self.items_label)
        s.addWidget(self.items, 2)
        self.tabs.addTab(shop, "Ecommerce")
        self.props = ParamTree()
        self.props.setHeaderLabels(["Propiedad", "Valor", "Desde"])
        self.props.setColumnWidth(2, 110)
        self.tabs.addTab(self.props, "Usuario")
        self.bundle = ParamTree()
        self.bundle.setHeaderLabels(["Campo", "Valor", ""])
        self.tabs.addTab(self.bundle, "Envío")
        self.raw = QPlainTextEdit(readOnly=True)
        self.raw.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.tabs.addTab(self.raw, "Log")
        self.event = None
        self.show_event(None)

    def show_event(self, ev: Event | None):
        same = ev is not None and ev is self.event
        scroll = self.params.verticalScrollBar().value() if same else 0
        self.event = ev
        for t in (self.params, self.shop, self.props, self.bundle):
            t.clear()
        self.items.setRowCount(0)
        self.items.setColumnCount(0)
        self.raw.clear()
        self.warn.hide()
        self.tabs.setEnabled(ev is not None)
        if ev is None:
            self.title.setText("Selecciona un evento")
            self.sub.setText("Aquí verás sus parámetros, ecommerce y propiedades de usuario.")
            return
        self.title.setText(ev.name)
        origin = {"auto": "automático", "app": "enviado por la app", "gtm": "GTM", "app+gtm": "app y GTM"}
        self.sub.setText("  ·  ".join(x for x in (
            ev.when[6:], origin.get(ev.origin, ev.origin),
            "enviado a Google" if ev.uploaded else "registrado en el móvil, pendiente de envío") if x))
        if w := ev.warnings():
            self.warn.setText("\n".join(w))
            self.warn.show()

        own = {k: p for k, p in ev.params.items() if not p.auto}
        auto = {k: p for k, p in ev.params.items() if p.auto}
        for title, params in (("Del evento", own), ("Automáticos de Firebase", auto)):
            if params:
                g = self.params.group(title)
                for k, p in params.items():
                    self.params.row(g, k, p.value, p.type)
        self.params.verticalScrollBar().setValue(scroll)

        self.tabs.setTabEnabled(1, ev.is_ecommerce)
        for k in ECOMMERCE_PARAMS:
            if k in ev.params:
                self.shop.row(self.shop, k, ev.params[k].value, ev.params[k].type)
        items = [i for i in ev.items or [] if isinstance(i, dict)]
        self.items_label.setText(f"Productos: {len(items)}")
        cols = list(dict.fromkeys(k for i in items for k in i))
        self.items.setColumnCount(len(cols))
        self.items.setHorizontalHeaderLabels(cols)
        self.items.setRowCount(len(items))
        for r, it in enumerate(items):
            for c, k in enumerate(cols):
                self.items.setItem(r, c, QTableWidgetItem(show_value(it.get(k, ""))))
        self.items.resizeColumnsToContents()

        for title, flag in (("Definidas por la app", False), ("Automáticas de Firebase", True)):
            sel = {k: p for k, p in ev.user_props.items() if p.auto == flag}
            if sel:
                g = self.props.group(title)
                for k, p in sorted(sel.items()):
                    self.props.row(g, k, p.value, p.when[6:14])
        self.tabs.setTabText(2, f"Usuario ({len(ev.user_props)})")

        if ev.bundle:
            for k, v in ev.bundle.items():
                self.bundle.row(self.bundle, k, v)
        else:
            self.bundle.group("Se rellena cuando el SDK envía el evento a Google.")
        self.raw.setPlainText("\n\n".join(ev.raw))


# ------------------------------------------------------------ pantalla de debug
class DebugPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.setObjectName("debug")
        self.setAttribute(Qt.WA_StyledBackground)
        self.win = win
        self.session: Session | None = None
        self.raw_lines: list[str] = []
        self.rows: dict[int, int] = {}
        self.hidden_before = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 14)
        top = QHBoxLayout()
        self.name = label("", "h2", wrap=False)
        self.status = label("", "muted", wrap=False)
        top.addWidget(self.name)
        top.addSpacing(10)
        top.addWidget(self.status, 1)
        self.restart_btn = button("Reiniciar app", win.restart_app)
        self.reconnect_btn = button("Reconectar", win.reconnect, "primary")
        top.addWidget(self.reconnect_btn)
        top.addWidget(self.restart_btn)
        top.addWidget(button("Limpiar", self.clear))
        exp = QPushButton("Exportar")
        menu = QMenu(exp)
        menu.addAction("Eventos en JSON", lambda: self.save("json"))
        menu.addAction("Eventos en CSV", lambda: self.save("csv"))
        menu.addAction("Log original", lambda: self.save("log"))
        exp.setMenu(menu)
        top.addWidget(exp)
        top.addWidget(button("Terminar", win.finish))
        lay.addLayout(top)
        bar = QHBoxLayout()
        self.search = QLineEdit(placeholderText="Filtrar por evento, parámetro o valor")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refilter)
        self.no_auto = QPushButton("Ocultar automáticos", checkable=True)
        self.only_shop = QPushButton("Solo ecommerce", checkable=True)
        self.only_warn = QPushButton("Solo con avisos", checkable=True)
        bar.addWidget(self.search, 1)
        for b in (self.no_auto, self.only_shop, self.only_warn):
            b.toggled.connect(self.refilter)
            bar.addWidget(b)
        lay.addLayout(bar)
        split = QSplitter()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Hora", "Evento", "Resumen", "Estado"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setWordWrap(False)
        h = self.table.horizontalHeader()
        h.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        h.setHighlightSections(False)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        for c, w in ((0, 106), (1, 170), (3, 88)):
            self.table.setColumnWidth(c, w)
        self.table.itemSelectionChanged.connect(self._selected)
        self.empty = label("", "muted")
        self.empty.setAlignment(Qt.AlignCenter)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 8, 0)
        ll.addWidget(self.empty, 1)
        ll.addWidget(self.table, 1)
        self.detail = Detail()
        split.addWidget(left)
        split.addWidget(self.detail)
        split.setSizes([590, 520])
        split.setChildrenCollapsible(False)
        lay.addWidget(split, 1)
        QShortcut(QKeySequence.Find, self, self.search.setFocus)

    def begin(self, session, title, live, ios=False):
        self.session = session
        self.name.setText(title)
        self.restart_btn.setVisible(live and not ios)
        self.reconnect_btn.hide()
        self.raw_lines = []
        self._reset("Esperando eventos. Usa la app en el iPhone y mándala a segundo plano para que los envíe."
                    if ios else "Esperando eventos. Usa la app en el móvil y aparecerán aquí."
                    if live else "Este log no contiene eventos de Firebase.")

    def _reset(self, empty):
        self.hidden_before = len(self.session.events)
        self.rows = {}
        self.table.setRowCount(0)
        self.detail.show_event(None)
        self.empty.setText(empty)
        self._counts()

    def clear(self):
        self._reset("Lista vacía. Los próximos eventos aparecerán aquí.")

    @property
    def events(self):
        return self.session.events[self.hidden_before:] if self.session else []

    # -- alta y actualización
    def update_events(self, changed: list[Event]):
        if not changed:
            return
        bar = self.table.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 2
        last = self.table.rowCount() - 1
        follow = last < 0 or self.table.currentRow() in (-1, last)
        added = False
        for ev in dict((e.id, e) for e in changed).values():
            if ev.id <= self.hidden_before:
                continue
            if ev.id not in self.rows:
                r = self.table.rowCount()
                self.table.insertRow(r)
                self.rows[ev.id] = r
                for c in range(4):
                    self.table.setItem(r, c, QTableWidgetItem())
                added = True
            self._paint(ev)
            if self.detail.event is ev:
                self.detail.show_event(ev)
        self._counts()
        if added:
            visible = [r for r in self.rows.values() if not self.table.isRowHidden(r)]
            if follow and visible:
                self.table.selectRow(visible[-1])
            if at_end:
                self.table.scrollToBottom()

    def _paint(self, ev: Event):
        r = self.rows[ev.id]
        own = [f"{k}={show_value(p.value) if k != 'items' else f'{len(ev.items or [])} prod.'}"
               for k, p in ev.params.items() if not p.auto]
        warn = ev.warnings()
        state, color = ("Aviso", T.warn) if warn else ("Enviado", T.ok) if ev.uploaded else ("Registrado", T.muted)
        for c, text in enumerate((ev.when[6:], ev.name, ", ".join(own), state)):
            it = self.table.item(r, c)
            it.setText(text[:400])
            it.setToolTip("\n".join(warn) if c == 3 and warn else text[:1500])
        self.table.item(r, 0).setData(Qt.UserRole, ev)
        self.table.item(r, 0).setForeground(QColor(T.muted))
        self.table.item(r, 2).setForeground(QColor(T.muted))
        self.table.item(r, 3).setForeground(QColor(color))
        f = QFont()
        f.setBold(not ev.auto)
        self.table.item(r, 1).setFont(f)
        self.table.item(r, 1).setForeground(QColor(T.shop if ev.is_ecommerce else T.ink))
        self.table.setRowHidden(r, not self._matches(ev))

    def reskin(self):
        for ev in self.events:
            if ev.id in self.rows:
                self._paint(ev)
        self.detail.show_event(self.detail.event)

    def _matches(self, ev) -> bool:
        if self.no_auto.isChecked() and (ev.auto or ev.origin == "auto"):
            return False
        if self.only_shop.isChecked() and not ev.is_ecommerce:
            return False
        if self.only_warn.isChecked() and not ev.warnings():
            return False
        text = self.search.text().strip().lower()
        return not text or text in ev.name.lower() or any(
            text in f"{k}={show_value(p.value)}".lower() for k, p in ev.params.items())

    def refilter(self, *_):
        for ev in self.events:
            if ev.id in self.rows:
                self.table.setRowHidden(self.rows[ev.id], not self._matches(ev))
        self._counts()

    def _counts(self):
        shown = sum(not self.table.isRowHidden(r) for r in self.rows.values())
        self.table.setVisible(bool(self.rows))
        self.empty.setVisible(not self.rows)
        total = len(self.rows)
        self.table.horizontalHeaderItem(1).setText(f"Evento ({shown} de {total})" if shown != total else f"Evento ({total})")

    def _selected(self):
        rows = self.table.selectionModel().selectedRows()
        self.detail.show_event(self.table.item(rows[0].row(), 0).data(Qt.UserRole) if rows else None)

    def save(self, kind):
        name = f"{self.session.package or 'log'}.{kind}"
        path, _ = QFileDialog.getSaveFileName(self, "Exportar", str(Path.home() / name), f"*.{kind}")
        if not path:
            return
        try:
            if kind == "json":
                export.to_json(path, self.events, self.session.package)
            elif kind == "csv":
                export.to_csv(path, self.events)
            else:
                Path(path).write_text("\n".join(self.raw_lines) + "\n", encoding="utf-8")
        except OSError as e:
            QMessageBox.warning(self, "Exportar", f"No se ha podido guardar: {e}")


# ------------------------------------------------------------ ventana
def load_settings() -> QSettings:
    settings = QSettings("HitParrot", "HitParrot")
    if not settings.contains("migrated"):        # preferencias guardadas con el nombre anterior
        old = QSettings("GA4AppDebug", "GA4AppDebug")
        for key in ("adb", "package", "skin", "song", "music", "ios_host"):
            if old.contains(key) and not settings.contains(key):
                settings.setValue(key, old.value(key))
        settings.setValue("migrated", "1")
    return settings


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("HitParrot")
        self.resize(1180, 740)
        self.setMinimumSize(900, 560)
        self.settings = load_settings()
        path = find_adb(self.settings.value("adb", ""))
        self.adb = Adb(path) if path else None
        self.device = self.package = self.previous = None
        self.debugview = False
        self.reader: LogReader | None = None
        self.run_id = 0
        self.inbox: queue.Queue = queue.Queue()
        self.bridge = Bridge(self)
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        footer = QWidget(objectName="footer")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 0, 16, 8)
        fl.addStretch(1)
        self.music = Music(self.settings.value("song", "keygen"))
        self.music_btn = button("", self.toggle_music, "music")
        self.music_btn.setToolTip("Encender o apagar la música")
        fl.addWidget(self.music_btn)
        self.backdrop = central = Backdrop()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.stack, 1)
        cl.addWidget(footer)
        self.setCentralWidget(central)
        self.os_page, self.dev_page = OsPage(self), DevicePage(self)
        self.pkg_page, self.debug_page = PackagePage(self), DebugPage(self)
        self.proxy: IosProxy | None = None
        self.proxy_starting = False
        self.ios_state: set[str] = set()
        self.ios_uploads: list[tuple[str, int, list[str]]] = []
        self.ios_app: str | None = None
        self.ios_inbox: queue.Queue = queue.Queue()
        self.ios_page, self.ios_app_page = IosConnectPage(self), IosAppPage(self)
        self.ios_pump = QTimer(self, interval=150)
        self.ios_pump.timeout.connect(self._drain_ios)
        for p in (self.os_page, self.dev_page, self.pkg_page, self.debug_page, self.ios_page, self.ios_app_page):
            self.stack.addWidget(p)
        self._skin_menu()
        self.pump = QTimer(self, interval=80)
        self.pump.timeout.connect(self._drain)
        self.idle = 0
        if self.settings.value("music", "on") == "on":
            self.music.play()
        self._music_label()

    # -- skins
    def _skin_menu(self):
        bar = self.menuBar()
        bar.setNativeMenuBar(False)              # dentro de la ventana también en Mac
        menu = bar.addMenu("Skins")
        group = QActionGroup(self)
        saved = self.settings.value("skin", "default")
        saved = saved if saved in skins.SKINS else "default"
        for key, skin in skins.SKINS.items():
            action = menu.addAction(skin.label, lambda k=key: self.set_skin(k))
            action.setCheckable(True)
            action.setChecked(key == saved)
            group.addAction(action)
        self.set_skin(saved)

        if self.music.available:
            menu = bar.addMenu("Música")
            group = QActionGroup(self)
            for key, (name, _) in SONGS.items():
                action = menu.addAction(name, lambda k=key: self.set_song(k))
                action.setCheckable(True)
                action.setChecked(key == self.music.song)
                group.addAction(action)

    def set_song(self, key):
        self.music.choose(key)
        self.settings.setValue("song", key)
        self.settings.setValue("music", "on")
        self._music_label()

    def set_skin(self, key):
        global T
        T = skins.SKINS[key]
        self.settings.setValue("skin", key)
        skins.apply(QApplication.instance(), T)
        for page in (self.os_page, self.dev_page, self.pkg_page, self.ios_page, self.ios_app_page):
            page.reskin()
        self.ios_page.refresh()
        self.debug_page.reskin()
        self.backdrop.update()

    # -- música
    def toggle_music(self):
        if self.music.playing:
            self.music.stop()
        else:
            self.music.play()
        self.settings.setValue("music", "on" if self.music.playing else "off")
        self._music_label()

    def _music_label(self):
        self.music_btn.setVisible(self.music.available)
        self.music_btn.setText("♫ Apagar música" if self.music.playing else "♫ Encender música")

    def task(self, fn, done, failed):
        QThreadPool.globalInstance().start(Task(self.bridge, fn, done, failed))

    # -- navegación
    def go_os(self):
        self.stack.setCurrentWidget(self.os_page)

    def go_devices(self):
        self.stack.setCurrentWidget(self.dev_page)

    def go_packages(self, device):
        self.device = device
        self.stack.setCurrentWidget(self.pkg_page)
        self.pkg_page.load()

    def locate_adb(self):
        path, _ = QFileDialog.getOpenFileName(self, "Selecciona adb (dentro de platform-tools)")
        if path:
            self.adb = Adb(path)
            self.settings.setValue("adb", path)
            self.dev_page.refresh()

    # -- iPhone
    def go_ios(self):
        self.stack.setCurrentWidget(self.ios_page)
        if self.proxy:
            self.ios_page.started()
            return
        self.ios_page.starting()
        if self.proxy_starting:
            return
        self.proxy_starting = True
        self.ios_state.clear()
        proxy = IosProxy(lambda *event: self.ios_inbox.put((proxy, *event)))
        proxy.extra = self.ios_app_page.hosts()

        def ready(_):
            self.proxy_starting = False
            if self.stack.currentWidget() is not self.ios_page:
                self.task(proxy.stop, lambda _: None, lambda _: None)
                return
            self.proxy = proxy
            self.ios_pump.start()
            self.ios_page.started()

        def failed(text):
            self.proxy_starting = False
            self.ios_page.failed(text)
        self.task(proxy.start, ready, failed)

    def go_ios_apps(self):
        self.stack.setCurrentWidget(self.ios_app_page)
        self.ios_app_page.refresh()

    def ios_apps(self) -> dict[str, int]:
        apps: dict[str, int] = {}
        for app, count, _ in self.ios_uploads:
            apps[app] = apps.get(app, 0) + count
        return apps

    def start_ios_debug(self, app):
        self.ios_app, self.package = app, None
        page = self.debug_page
        page.begin(Session(app), app, live=True, ios=True)
        page.status.setText("Escuchando en el iPhone")
        self.stack.setCurrentWidget(page)
        page.table.setFocus()
        for a, _, lines in self.ios_uploads:
            if a == app:
                self._feed_ios(lines)

    def _feed_ios(self, lines):
        page, changed = self.debug_page, []
        page.raw_lines += lines
        for raw in lines:
            if line := parse_line(raw):
                changed += page.session.feed(line)
        page.update_events(changed)

    def _drain_ios(self):
        got = False
        while True:
            try:
                proxy, kind, *data = self.ios_inbox.get_nowait()
            except queue.Empty:
                break
            if proxy is not self.proxy:
                continue
            got = True
            self.ios_state.add(kind)
            if kind == "upload":
                self.ios_uploads.append(tuple(data))
                if data[0] == self.ios_app:
                    self._feed_ios(data[2])
        if got:
            self.ios_page.refresh()
            self.ios_app_page.refresh()

    def leave_ios(self):
        if self.proxy and "connected" in self.ios_state:
            self.remind_proxy()
        self._stop_proxy()
        self.go_os()

    def remind_proxy(self):
        QMessageBox.information(
            self, "Quita el proxy del iPhone",
            "Ajustes > Wi-Fi > ⓘ > Configurar proxy > Desactivado.\n\n"
            "Si no, el iPhone se quedará sin internet en esta wifi.")

    def _stop_proxy(self):
        self.ios_pump.stop()
        if self.proxy:
            self.proxy.stop()
        self.proxy, self.ios_app = None, None
        self.ios_state.clear()
        self.ios_uploads.clear()
        self.ios_app_page.list.clear()

    # -- debug en vivo
    def start_debug(self, package, restart, debugview):
        self.package, self.debugview = package, debugview
        self.settings.setValue("package", package)
        self.debug_page.begin(Session(package), package, live=True)
        self.stack.setCurrentWidget(self.debug_page)
        self.debug_page.table.setFocus()
        self.previous = None
        self._connect(restart)

    def _connect(self, restart, keep=False):
        self.run_id += 1
        run, adb, serial, package, debugview = self.run_id, self.adb, self.device.serial, self.package, self.debugview
        page = self.debug_page
        page.status.setText("Preparando el móvil…")
        page.reconnect_btn.hide()
        page.restart_btn.setEnabled(False)

        def prepare():
            previous = adb.prepare(serial, package, debugview)
            return previous, adb.clock(serial)

        def ready(result):
            previous, (epoch, tz, since) = result
            self.previous = self.previous or previous
            if run != self.run_id:               # se ha cancelado mientras tanto
                if self.stack.currentWidget() is not page:
                    self._restore(serial)
                return
            s = page.session
            s.tz = parse_offset(tz)
            s.start = s.start if keep and s.start else epoch
            self.reader = LogReader(adb, serial, since, lambda l, p: self.inbox.put((run, l, p)),
                                    lambda err: self.inbox.put((run, None, err)))
            self.reader.start()
            self.pump.start()
            page.status.setText(f"Escuchando en {self.device.model or serial}")
            page.restart_btn.setEnabled(True)
            if restart:
                self.restart_app()

        def failed(text):
            if run == self.run_id:
                page.status.setText(text)
                page.reconnect_btn.show()
        self.task(prepare, ready, failed)

    def restart_app(self):
        adb, serial, package, page, run = self.adb, self.device.serial, self.package, self.debug_page, self.run_id
        page.status.setText("Abriendo la app…")
        ok = f"Escuchando en {self.device.model or serial}"
        show = lambda text: run == self.run_id and self.reader and page.status.setText(text)
        self.task(lambda: adb.restart(serial, package), lambda _: show(ok), show)

    def reconnect(self):
        self._stop_reader()
        self._connect(restart=False, keep=True)

    def _drain(self):
        changed, page, got = [], self.debug_page, False
        for _ in range(4000):
            try:
                run, raw, extra = self.inbox.get_nowait()
            except queue.Empty:
                break
            if run != self.run_id:
                continue
            if raw is None:
                self.reader = None
                page.status.setText("Conexión perdida con el móvil. " + (extra or "Revisa el cable USB."))
                page.reconnect_btn.show()
                page.restart_btn.setEnabled(False)
                continue
            got = True
            page.raw_lines.append(raw)
            if line := parse_line(raw):
                changed += page.session.feed(line, extra)
        self.idle = 0 if got else self.idle + 1
        if self.idle == 5:                       # 0,4 s sin líneas: lo pendiente ya no continúa
            changed += page.session.flush()
        page.update_events(changed)

    def _stop_reader(self):
        self.run_id += 1
        if self.reader:
            self.reader.stop()
            self.reader = None

    def _restore(self, serial, wait=False):
        if not self.previous:
            return
        adb, previous, dv = self.adb, self.previous, self.debugview
        self.previous = None
        job = lambda: adb.restore(serial, previous, dv, timeout=3 if wait else 6)
        if wait:
            try:
                job()
            except AdbError:
                pass
        else:
            self.task(job, lambda _: None, lambda _: None)

    def finish(self):
        if self.ios_app:
            self.ios_app = None
            self.go_ios_apps()
            return
        self._stop_reader()
        self.pump.stop()
        if self.device and self.package:
            self._restore(self.device.serial)
            self.stack.setCurrentWidget(self.pkg_page)
        else:
            self.go_os()

    def closeEvent(self, e):
        self.music.stop()
        if self.proxy and "connected" in self.ios_state:
            self.remind_proxy()
        self._stop_proxy()
        self._stop_reader()
        self.pump.stop()
        if self.device:
            self._restore(self.device.serial, wait=True)
        QThreadPool.globalInstance().waitForDone(3000)
        e.accept()

    # -- log guardado
    def open_log(self, path=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Abrir log", str(Path(__file__).resolve().parent.parent / "samples"), "Logs (*.log *.txt);;Todos (*)")
        if not path:
            return
        try:
            lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as e:
            QMessageBox.warning(self, "Abrir log", str(e))
            return
        self.package = None
        page, session = self.debug_page, Session()
        page.begin(session, Path(path).name, live=False)
        page.raw_lines = lines
        page.status.setText("Log guardado")
        for raw in lines:
            if line := parse_line(raw):
                session.feed(line)
        session.flush()
        page.update_events(list(session.events))
        self.stack.setCurrentWidget(page)


def main():
    if sys.platform == "win32":                  # icono propio en la barra de tareas, no el de Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HitParrot")
    app = QApplication([])
    app.setStyle("Fusion")
    app.setApplicationName("HitParrot")
    app.setApplicationDisplayName("HitParrot")
    app.setWindowIcon(QIcon(str(ICON)))
    win = MainWindow()
    win.show()
    return app.exec()

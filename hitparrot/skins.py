"""Skins de la app: colores, forma y un paisaje de fondo dibujado por código.

Para crear otra, copia una entrada de SKINS y, si quieres paisaje, escribe su función.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPolygonF

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONTS = ASSETS / "fonts"
CHECK = (ASSETS / "check.png").as_posix()


# ------------------------------------------------------------ paisajes
def _ridge(w, h, base, waves):
    """Silueta ondulada rellena hasta abajo. waves: (amplitud, ondas a lo ancho, fase)."""
    path = QPainterPath(QPointF(0, h))
    for i in range(121):
        x = i / 120
        y = base - sum(a * math.sin(2 * math.pi * n * x + f) for a, n, f in waves)
        path.lineTo(x * w, y)
    path.lineTo(w, h)
    path.closeSubpath()
    return path


def _sky(p, w, h, *stops):
    g = QLinearGradient(0, 0, 0, h)
    for pos, color in stops:
        g.setColorAt(pos, QColor(color))
    p.fillRect(QRectF(0, 0, w, h), g)


def desert(p: QPainter, w, h):
    _sky(p, w, h, (0, "#F3E3C7"), (.5, "#F6D6A4"), (1, "#EDAF6B"))
    p.setPen(Qt.NoPen)
    for r, a in ((150, 45), (112, 70), (78, 255)):
        c = QColor("#FFF3D2")
        c.setAlpha(a)
        p.setBrush(c)
        p.drawEllipse(QPointF(w * .87, h * .36), r, r)
    for base, color, waves in ((.70, "#E5AC6C", ((20, 1.2, .4), (8, 3.1, 1))), (.79, "#CF8646", ((26, .9, 2.4), (7, 2.7, 0))),
                               (.89, "#A95F2C", ((22, 1.4, 4.1), (6, 4, 2)))):
        p.setBrush(QColor(color))
        p.drawPath(_ridge(w, h, h * base, waves))
    p.setBrush(Qt.NoBrush)                       # marcas del viento en la arena
    p.setPen(QPen(QColor(255, 226, 180, 70), 1.5))
    for k in range(5):
        path = QPainterPath()
        for i in range(61):
            x = i / 60
            pt = QPointF(w * x, h * (.925 + k * .016) - 22 * math.sin(2 * math.pi * 1.4 * x + 4.1) * (1 - k * .16))
            path.lineTo(pt) if i else path.moveTo(pt)
        p.drawPath(path)


def tournament(p: QPainter, w, h):
    _sky(p, w, h, (0, "#DCEEFF"), (1, "#A9D4FF"))
    p.setPen(Qt.NoPen)
    center = QPointF(w * .5, h * .86)
    reach = math.hypot(w, h)
    for i in range(28):                          # rayos desde el centro de la arena
        if i % 2:
            continue
        a, b = math.pi * (1 + i / 28), math.pi * (1 + (i + 1) / 28)
        p.setBrush(QColor(255, 226, 120, 105))
        p.drawPolygon(QPolygonF([center, center + QPointF(math.cos(a), math.sin(a)) * reach,
                                 center + QPointF(math.cos(b), math.sin(b)) * reach]))
    p.setBrush(QColor(255, 255, 255, 220))
    for x, y, s in ((.07, .20, 1.1), (.93, .30, 1.3), (.05, .55, .8)):
        for dx, dy, r in ((-34, 6, 20), (-8, -6, 28), (22, 2, 23), (44, 9, 14)):
            p.drawEllipse(QPointF(w * x + dx * s, h * y + dy * s), r * s, r * .72 * s)
    for base, color, waves in ((.80, "#7FB5A6", ((30, 1.6, .3), (12, 4, 1))), (.87, "#4F927F", ((22, 1.1, 2.6), (9, 5, 0)))):
        p.setBrush(QColor(color))
        p.drawPath(_ridge(w, h, h * base, waves))
    top, side = h * .905, min(w * .47, 620)      # plataforma de losas
    p.setBrush(QColor("#F4EAD7"))
    p.drawPolygon(QPolygonF([QPointF(w / 2 - side * .82, top), QPointF(w / 2 + side * .82, top),
                             QPointF(w / 2 + side, h), QPointF(w / 2 - side, h)]))
    p.setPen(QPen(QColor("#D2C0A0"), 1.5))
    for i in range(-5, 6):
        p.drawLine(QPointF(w / 2 + side * .82 * i / 5, top), QPointF(w / 2 + side * i / 5, h))
    p.setPen(QPen(QColor("#C8321A"), 5))
    p.drawLine(QPointF(w / 2 - side * .82, top), QPointF(w / 2 + side * .82, top))


def ninja(p: QPainter, w, h):
    _sky(p, w, h, (0, "#101427"), (.7, "#232A52"), (1, "#3A3F72"))
    rnd = random.Random(4)
    p.setPen(Qt.NoPen)
    for _ in range(90):
        p.setBrush(QColor(230, 235, 255, rnd.randint(50, 190)))
        r = rnd.uniform(.6, 1.6)
        p.drawEllipse(QPointF(rnd.random() * w, rnd.random() * h * .7), r, r)
    moon = QPainterPath()
    moon.addEllipse(QPointF(w * .11, h * .21), 52, 52)
    bite = QPainterPath()
    bite.addEllipse(QPointF(w * .11 + 24, h * .21 - 12), 46, 46)
    p.setBrush(QColor("#F1EBCF"))
    p.drawPath(moon.subtracted(bite))
    p.setBrush(QColor("#1B2142"))
    p.drawPath(_ridge(w, h, h * .80, ((34, 1.3, 1), (12, 3.4, 0))))
    roof, cx, cy = QColor("#0D1122"), w * .13, h * .90   # torre con tejados curvos
    for k, half in enumerate((78, 62, 46)):
        y = cy - k * 42
        p.setBrush(roof)
        p.drawRect(QRectF(cx - half * .62, y - 30, half * 1.24, 32))
        path = QPainterPath(QPointF(cx - half - 12, y - 32))
        path.quadTo(cx - half * .5, y - 32, cx - half * .35, y - 48)
        path.lineTo(cx + half * .35, y - 48)
        path.quadTo(cx + half * .5, y - 32, cx + half + 12, y - 32)
        path.quadTo(cx, y - 24, cx - half - 12, y - 32)
        p.drawPath(path)
        p.setBrush(QColor("#FFCF7D"))
        for dx in (-.3, .12):
            p.drawRect(QRectF(cx + half * dx, y - 21, half * .18, 12))
    p.setBrush(roof)
    p.drawPath(_ridge(w, h, h * .925, ((14, 1.1, 3), (5, 5, 0))))
    for x, lean, shade in ((.885, -10, "#2F6E5B"), (.92, 6, "#3D8A70"), (.955, -4, "#285E4E"), (.985, 9, "#3D8A70")):
        x0, seg = w * x, h / 7                   # bambú
        for s in range(7):
            a, b = h - s * seg, h - (s + 1) * seg + 4
            p.setPen(QPen(QColor(shade), 11, Qt.SolidLine, Qt.FlatCap))
            p.drawLine(QPointF(x0 + lean * s / 3, a), QPointF(x0 + lean * (s + 1) / 3, b))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(shade))
            if s in (2, 4, 5):
                d = 1 if s % 2 else -1
                leaf = QPainterPath(QPointF(x0 + lean * s / 3, a))
                leaf.quadTo(x0 + d * 34, a - 26, x0 + d * 58, a + 4)
                leaf.quadTo(x0 + d * 28, a - 4, x0 + lean * s / 3, a)
                p.drawPath(leaf)


_SHIP = ("....A....", "...AAA...", "...ABA...", "..AABAA..", ".AAAAAAA.", "AA.CCC.AA", "A...C...A")
_ROCK = (".DDDD..", "DDEDDDD", "DDDDDED", "DEDDDDD", ".DDDDD.")


def retro(p: QPainter, w, h):
    p.setRenderHint(QPainter.Antialiasing, False)
    u, rnd = 6, random.Random(11)
    p.fillRect(QRectF(0, 0, w, h), QColor("#0B0B12"))
    for _ in range(int(w * h / 9000)):
        p.fillRect(rnd.randrange(0, max(1, w // u)) * u, rnd.randrange(0, max(1, int(h * .8) // u)) * u, u // 2, u // 2,
                   QColor(rnd.choice(("#FFFFFF", "#5B6BFF", "#FF5BC8", "#6B7280"))))
    colors = {"A": "#E6F1FF", "B": "#37C8FF", "C": "#FF7A2F", "D": "#7C5CFF", "E": "#4B34B8"}

    def sprite(rows, x, y, s):
        for j, row in enumerate(rows):
            for i, c in enumerate(row):
                if c != ".":
                    p.fillRect(int(x) // u * u + i * s, int(y) // u * u + j * s, s, s, QColor(colors[c]))
    sprite(_SHIP, w * .05, h * .60, u)
    sprite(_ROCK, w * .06, h * .16, u)
    sprite(_ROCK, w * .91, h * .34, u)
    for k in range(3):
        p.fillRect(int(w * .05) // u * u + 4 * u, int(h * .60) // u * u - (4 + k * 6) * u, u, 3 * u, QColor("#FFD84A"))
    x = 0                                        # ciudad de bloques
    while x < w:
        bw, bh = rnd.randrange(5, 11) * u, rnd.randrange(6, 20) * u
        p.fillRect(x, h - bh, bw, bh, QColor("#1B1B3A"))
        p.fillRect(x, h - bh, bw, u, QColor("#FF3EA5"))
        for wy in range(h - bh + 3 * u, h - 2 * u, 3 * u):
            for wx in range(x + u, x + bw - u, 2 * u):
                if rnd.random() < .45:
                    p.fillRect(wx, wy, u, u, QColor("#39FF88" if rnd.random() < .5 else "#FFD84A"))
        x += bw + u


# ------------------------------------------------------------ definición
@dataclass(frozen=True)
class Skin:
    label: str
    ink: str
    muted: str
    line: str
    bg: str                # fondo de la ventana y de los paneles
    surface: str           # listas, tablas y campos
    accent: str
    accent_hover: str
    on_accent: str
    select: str            # fila seleccionada
    disabled: str
    disabled_ink: str
    shop: str
    warn: str
    warn_bg: str
    ok: str
    dark: bool = False
    radius: int = 6
    border: int = 1
    title_font: str = ""   # fuente de títulos y botones
    font_file: str = ""
    art: Callable | None = None


SKINS: dict[str, Skin] = {
    "default": Skin(
        "Default", ink="#17212B", muted="#5C6B7A", line="#D9E0E6", bg="#F3F6F8", surface="#FFFFFF", accent="#0B6E99",
        accent_hover="#095B7F", on_accent="#FFFFFF", select="#DCECF4", disabled="#EEF1F4", disabled_ink="#9AA6B2",
        shop="#8A4B08", warn="#B3261E", warn_bg="#FDF1EF", ok="#1B7F4B"),
    "desierto": Skin(
        "Desierto", ink="#3A2412", muted="#735435", line="#DCC094", bg="#F6E8CF", surface="#FFFAF0", accent="#A2440D",
        accent_hover="#83360A", on_accent="#FFFFFF", select="#F7DAAC", disabled="#EFE0C4", disabled_ink="#A89072",
        shop="#8F3A0E", warn="#A61B1B", warn_bg="#FBE3D8", ok="#3F6B2A", radius=10, art=desert),
    "torneo": Skin(
        "Torneo", ink="#14233D", muted="#4A5D7B", line="#A9C8E8", bg="#E6F2FF", surface="#FFFFFF", accent="#C8321A",
        accent_hover="#A32611", on_accent="#FFFFFF", select="#FFE596", disabled="#DCE6F1", disabled_ink="#8C9BB0",
        shop="#94480A", warn="#B00020", warn_bg="#FFE9E6", ok="#0F7440", radius=14, border=2, art=tournament),
    "ninja": Skin(
        "Ninja", ink="#E9EBF7", muted="#A9B1D4", line="#3A4270", bg="#161A2F", surface="#1E2442", accent="#5FD0A5",
        accent_hover="#7FE0BB", on_accent="#0E1A17", select="#34406F", disabled="#22284A", disabled_ink="#6E77A3",
        shop="#FFC27A", warn="#FF9AA3", warn_bg="#3A2138", ok="#7ADFA0", dark=True, radius=4, art=ninja),
    "retro": Skin(
        "Retro Game", ink="#E8F5EC", muted="#A5B8AC", line="#2F7D4F", bg="#0B0B12", surface="#14141F", accent="#39FF88",
        accent_hover="#8CFFBB", on_accent="#06140B", select="#26348C", disabled="#1C1C2A", disabled_ink="#66706A",
        shop="#FFD84A", warn="#FF8C9B", warn_bg="#33141F", ok="#39FF88", dark=True, radius=0, border=2,
        title_font="Press Start 2P", font_file="PressStart2P.ttf", art=retro),
}


def stylesheet(t: Skin) -> str:
    r, b = t.radius, t.border
    pixel = f"font-family: '{t.title_font}';" if t.title_font else ""
    h1, h2, small = (15, 12, 9) if t.title_font else (22, 18, 13)
    return f"""
* {{ color: {t.ink}; font-size: 13px; }}
QMainWindow, QStackedWidget {{ background: {t.bg}; }}
#page, #footer {{ background: {"transparent" if t.art else t.bg}; }}
#panel {{ background: {t.bg if t.art else "transparent"}; border-radius: {r}px; }}
#debug {{ background: {t.bg}; }}
QMenuBar {{ background: {t.surface}; border-bottom: 1px solid {t.line}; }}
QMenuBar::item {{ padding: 6px 12px; background: transparent; }}
QMenuBar::item:selected {{ background: {t.select}; }}
QMenu {{ background: {t.surface}; border: 1px solid {t.line}; }}
QMenu::item {{ padding: 7px 26px; }}
QMenu::item:selected {{ background: {t.select}; }}
QToolTip {{ background: {t.surface}; color: {t.ink}; border: 1px solid {t.line}; padding: 4px; }}
QLabel#h1 {{ font-size: {h1}px; font-weight: 600; {pixel} }}
QLabel#h2 {{ font-size: {h2}px; font-weight: 600; {pixel} }}
QLabel#muted {{ color: {t.muted}; }}
QLabel#error {{ color: {t.warn}; }}
QLabel#warn {{ background: {t.warn_bg}; color: {t.warn}; border-left: 3px solid {t.warn}; padding: 8px 10px; }}
QLabel#qr {{ background: white; border: 1px solid {t.line}; border-radius: {min(r, 8)}px; }}
QPushButton {{ background: {t.surface}; border: {b}px solid {t.line}; border-radius: {r}px; padding: 7px 14px;
    font-size: {small}px; {pixel} }}
QPushButton:hover, QPushButton:focus {{ border-color: {t.accent}; }}
QPushButton:disabled {{ color: {t.disabled_ink}; background: {t.disabled}; }}
QPushButton:checked {{ background: {t.select}; border-color: {t.accent}; }}
QPushButton#primary {{ background: {t.accent}; border-color: {t.accent}; color: {t.on_accent}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {t.accent_hover}; }}
QPushButton#primary:focus {{ border-color: {t.ink}; }}
QPushButton#primary:disabled {{ background: {t.disabled}; border-color: {t.line}; color: {t.disabled_ink}; }}
QPushButton#link {{ border: none; background: transparent; color: {t.accent}; padding: 7px 4px; }}
QPushButton#link:hover, QPushButton#link:focus {{ text-decoration: underline; }}
QPushButton#music {{ border: none; background: {t.bg}; color: {t.accent}; padding: 5px 10px; }}
QPushButton#music:hover, QPushButton#music:focus {{ text-decoration: underline; }}
QPushButton#os {{ font-size: {14 if t.title_font else 18}px; font-weight: 600; border-radius: {max(r, 10) if r else 0}px; }}
QLineEdit, QComboBox {{ background: {t.surface}; border: {b}px solid {t.line}; border-radius: {r}px; padding: 7px 10px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {t.accent}; }}
QListWidget, QTableWidget, QTreeWidget, QPlainTextEdit {{ background: {t.surface}; border: {b}px solid {t.line};
    border-radius: {min(r, 8)}px; outline: none; }}
QListWidget::item {{ padding: 9px 10px; }}
QListWidget::item:disabled {{ color: {t.muted}; }}
QTreeWidget::item {{ padding: 4px 0; }}
QTableWidget::item {{ padding-left: 5px; }}
QListWidget::item:selected, QTableWidget::item:selected, QTreeWidget::item:selected
    {{ background: {t.select}; color: {t.ink}; }}
QHeaderView {{ background: {t.surface}; }}
QHeaderView::section {{ background: {t.surface}; color: {t.muted}; border: none; border-bottom: 1px solid {t.line};
    padding: 6px 8px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ padding: 8px 12px; color: {t.muted}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {t.ink}; border-bottom-color: {t.accent}; }}
QTabBar::tab:disabled {{ color: {t.disabled_ink}; }}
QSplitter::handle {{ background: transparent; }}
""" + (f"""
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {t.muted}; background: {t.surface}; }}
QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; image: url("{CHECK}"); }}
QCheckBox::indicator:focus {{ border-color: {t.ink}; }}
""" if t.dark else "")


def palette(t: Skin) -> QPalette:
    """Colores de lo que no cubre la hoja de estilos: barras, casillas y diálogos."""
    p = QPalette()
    P = QPalette.ColorRole
    for role, color in ((P.Window, t.bg), (P.Base, t.surface), (P.AlternateBase, t.bg), (P.Button, t.surface),
                        (P.WindowText, t.ink), (P.Text, t.ink), (P.ButtonText, t.ink), (P.PlaceholderText, t.muted),
                        (P.Highlight, t.accent), (P.HighlightedText, t.on_accent), (P.ToolTipBase, t.surface),
                        (P.ToolTipText, t.ink), (P.Link, t.accent), (P.Mid, t.line), (P.Dark, t.line)):
        p.setColor(role, QColor(color))
    for role in (P.Text, P.WindowText, P.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor(t.disabled_ink))
    return p


_loaded: set[str] = set()


def apply(app, t: Skin):
    if t.font_file and t.font_file not in _loaded:
        QFontDatabase.addApplicationFont(str(FONTS / t.font_file))
        _loaded.add(t.font_file)
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if t.dark else Qt.ColorScheme.Light)
    app.setPalette(palette(t))
    app.setStyleSheet(stylesheet(t))

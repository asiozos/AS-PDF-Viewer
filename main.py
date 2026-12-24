#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AS PDF Viewer
-------------
Δυνατότητες:
  α) Annotation (highlight / underline / ελεύθερο σχέδιο) σε διάφορα χρώματα
  β) Σχολιασμός με ορατά "sticky note" κουτάκια πάνω στη σελίδα
  γ) Πληκτρολόγηση κειμένου απευθείας πάνω στο PDF (π.χ. συμπλήρωση φόρμας),
     καθώς και συμπλήρωση πραγματικών πεδίων φόρμας (AcroForm) αν υπάρχουν
  δ) Thumbnails σελίδων σε αριστερή μπάρα που κρύβεται/εμφανίζεται
  ε) Ένδειξη "σελίδα x/y" με δυνατότητα απευθείας μετάβασης
  στ) Export όλων των σελίδων ενός πολυσέλιδου PDF σε ξεχωριστά μονοσέλιδα αρχεία

Τεχνολογίες: PySide6 (GUI) + PyMuPDF/fitz (rendering & PDF annotations)
"""

import bisect
import getpass
import html
import math
import os
import re
import sys

import fitz  # PyMuPDF
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QIntValidator,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFontComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QStyle,
    QTextEdit,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtPrintSupport import QPrintDialog, QPrinter

APP_NAME = "AS PDF Viewer"

# Ονόματα -> χρώματα RGB (0..1) για τα annotations του PyMuPDF
COLORS = {
    "Κίτρινο": (1.0, 0.92, 0.15),
    "Πράσινο": (0.20, 0.85, 0.35),
    "Ροζ": (1.0, 0.45, 0.75),
    "Γαλάζιο": (0.30, 0.65, 1.0),
    "Κόκκινο": (1.0, 0.25, 0.25),
    "Πορτοκαλί": (1.0, 0.60, 0.10),
    "Μωβ": (0.65, 0.35, 0.95),
    "Μαύρο": (0.10, 0.10, 0.10),
}

TOOL_SELECT = "select"
TOOL_HIGHLIGHT = "highlight"
TOOL_UNDERLINE = "underline"
TOOL_PEN = "pen"
TOOL_NOTE = "note"
TOOL_FREETEXT = "freetext"

ZOOM_STEP = 0.15
ZOOM_MIN = 0.4
ZOOM_MAX = 4.0

THUMB_WIDTH = 110
PAGE_MARGIN_X = 24  # περιθώριο γύρω από τις σελίδες στη συνεχόμενη προβολή (px)
PAGE_MARGIN_Y = 14
PAGE_GAP = 14  # κενό ανάμεσα στις σελίδες (px)
HANDLE_SIZE = 9  # μέγεθος (σε scene/pixel μονάδες) των λαβών αλλαγής μεγέθους


def resource_path(filename):
    """Επιστρέφει το σωστό path για ένα resource (icon κ.λπ.),
    είτε τρέχουμε από πηγαίο κώδικα είτε από πακεταρισμένο .exe (PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, filename)


def qcolor_from_rgb01(rgb):
    r, g, b = rgb
    return QColor(int(r * 255), int(g * 255), int(b * 255))


# ----------------------------------------------------------------------
# Θέμα (ανοιχτό/σκούρο) και εικονίδια toolbar/menu
# ----------------------------------------------------------------------
_ICON_DARK = False  # αν τα εικονίδια πρέπει να είναι για σκούρο φόντο


def set_icon_theme(dark):
    global _ICON_DARK
    _ICON_DARK = bool(dark)


def icon_theme_is_dark():
    return _ICON_DARK


def _palette_is_dark(palette):
    return palette.color(QPalette.Window).lightness() < 128


def system_is_dark():
    """True αν τα Windows (ή το σύστημα) είναι σε σκούρο θέμα."""
    try:
        scheme = QGuiApplication.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    except Exception:
        pass
    return _palette_is_dark(QGuiApplication.palette())


def _dark_palette():
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(45, 45, 48))
    pal.setColor(QPalette.WindowText, QColor(230, 230, 230))
    pal.setColor(QPalette.Base, QColor(30, 30, 30))
    pal.setColor(QPalette.AlternateBase, QColor(45, 45, 48))
    pal.setColor(QPalette.ToolTipBase, QColor(60, 60, 63))
    pal.setColor(QPalette.ToolTipText, QColor(230, 230, 230))
    pal.setColor(QPalette.Text, QColor(230, 230, 230))
    pal.setColor(QPalette.PlaceholderText, QColor(140, 140, 140))
    pal.setColor(QPalette.Button, QColor(58, 58, 62))
    pal.setColor(QPalette.ButtonText, QColor(230, 230, 230))
    pal.setColor(QPalette.BrightText, QColor(255, 90, 90))
    pal.setColor(QPalette.Link, QColor(80, 160, 240))
    pal.setColor(QPalette.Highlight, QColor(42, 130, 218))
    pal.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(125, 125, 125))
    return pal


_theme_forced = False


def sync_app_theme(app):
    """Αν το σύστημα είναι σε σκούρο θέμα αλλά το στυλ της εφαρμογής δεν το
    ακολουθεί (π.χ. Windows 10), εφαρμόζουμε σκούρο Fusion στυλ ώστε όλο το UI
    (και τα εικονίδια) να είναι συνεπή. Αν το έχουμε ήδη αναλάβει εμείς, το
    ακολουθούμε και όταν το σύστημα αλλάξει θέμα."""
    global _theme_forced
    sys_dark = system_is_dark()
    pal_dark = _palette_is_dark(app.palette())
    if sys_dark and not pal_dark:
        app.setStyle("Fusion")
        app.setPalette(_dark_palette())
        _theme_forced = True
    elif _theme_forced:
        app.setStyle("Fusion")
        app.setPalette(_dark_palette() if sys_dark else app.style().standardPalette())


def _make_icon(draw_fn, size=64):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    draw_fn(painter, size)
    painter.end()
    return QIcon(pixmap)


def _poly(points):
    return QPolygonF([QPointF(x, y) for x, y in points])


# Χρώματα ανά θέμα: _c(ανοιχτό_θέμα, σκούρο_θέμα)
def _c(light, dark):
    return QColor(dark if _ICON_DARK else light)


def _ink():
    return _c("#37474F", "#E3E8EB")


def _paper():
    return _c("#ECEFF1", "#566B76")


def _panel():
    return _c("#CFD8DC", "#3B4A52")


def _mid():
    return _c("#78909C", "#B0BEC5")


def _blue():
    return _c("#1565C0", "#64B5F6")


def _green():
    return _c("#2E7D32", "#81C784")


def _pen(color, s, k=0.05):
    pen = QPen(color, max(1.0, s * k))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _icon_select(p, s):
    poly = _poly(
        [
            (s * 0.22, s * 0.10),
            (s * 0.22, s * 0.82),
            (s * 0.40, s * 0.64),
            (s * 0.52, s * 0.90),
            (s * 0.62, s * 0.86),
            (s * 0.50, s * 0.60),
            (s * 0.74, s * 0.58),
        ]
    )
    p.setBrush(_ink())
    p.setPen(_pen(_c("#FFFFFF", "#1B1B1B"), s, 0.03))
    p.drawPolygon(poly)


def _icon_highlight(p, s):
    p.save()
    p.translate(s * 0.5, s * 0.5)
    p.rotate(-40)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FFD54F"))
    p.drawRect(QRectF(-s * 0.30, -s * 0.14, s * 0.60, s * 0.28))
    p.setBrush(_c("#616161", "#BDBDBD"))
    p.drawRect(QRectF(s * 0.28, -s * 0.14, s * 0.14, s * 0.28))
    p.restore()
    p.setPen(_pen(_c("#8D6E63", "#BCAAA4"), s, 0.07))
    p.drawLine(int(s * 0.15), int(s * 0.85), int(s * 0.55), int(s * 0.85))


def _icon_underline(p, s):
    font = p.font()
    font.setBold(True)
    font.setPixelSize(max(6, int(s * 0.56)))
    p.setFont(font)
    p.setPen(_ink())
    p.drawText(QRectF(0, 0, s, s * 0.78), Qt.AlignCenter, "U")
    p.setPen(_pen(_c("#E53935", "#EF5350"), s, 0.09))
    p.drawLine(int(s * 0.18), int(s * 0.84), int(s * 0.82), int(s * 0.84))


def _icon_pen(p, s):
    p.save()
    p.translate(s * 0.5, s * 0.5)
    p.rotate(45)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FFC107"))
    p.drawRect(QRectF(-s * 0.10, -s * 0.42, s * 0.20, s * 0.62))
    tip = _poly([(-s * 0.10, s * 0.20), (s * 0.10, s * 0.20), (0, s * 0.42)])
    p.setBrush(_c("#6D4C41", "#A1887F"))
    p.drawPolygon(tip)
    p.setBrush(_c("#455A64", "#B0BEC5"))
    p.drawRect(QRectF(-s * 0.10, -s * 0.42, s * 0.20, s * 0.10))
    p.restore()


def _icon_note(p, s):
    p.setPen(_pen(QColor("#F9A825"), s, 0.04))
    p.setBrush(QColor("#FFF176"))
    rect = QRectF(s * 0.12, s * 0.14, s * 0.76, s * 0.56)
    path = QPainterPath()
    path.addRoundedRect(rect, s * 0.08, s * 0.08)
    path.addPolygon(_poly([(s * 0.30, s * 0.68), (s * 0.44, s * 0.68), (s * 0.30, s * 0.88)]))
    p.drawPath(path)
    p.setPen(_pen(QColor("#6D4C41"), s, 0.045))
    for i in range(3):
        y = rect.top() + rect.height() * (0.28 + i * 0.24)
        p.drawLine(int(rect.left() + s * 0.08), int(y), int(rect.right() - s * 0.08), int(y))


def _icon_freetext(p, s):
    p.setPen(_pen(_c("#546E7A", "#B0BEC5"), s, 0.04))
    p.setBrush(_paper())
    rect = QRectF(s * 0.10, s * 0.16, s * 0.80, s * 0.58)
    p.drawRoundedRect(rect, s * 0.06, s * 0.06)
    font = p.font()
    font.setBold(True)
    font.setPixelSize(max(6, int(s * 0.36)))
    p.setFont(font)
    p.setPen(_c("#263238", "#ECEFF1"))
    p.drawText(rect, Qt.AlignCenter, "Αα")
    p.setPen(_pen(_ink(), s, 0.06))
    p.drawLine(int(s * 0.5), int(s * 0.80), int(s * 0.5), int(s * 0.92))


def _icon_print(p, s):
    p.setPen(_pen(_ink(), s, 0.04))
    p.setBrush(_paper())
    p.drawRect(QRectF(s * 0.24, s * 0.08, s * 0.52, s * 0.30))
    p.setBrush(_c("#78909C", "#90A4AE"))
    p.drawRect(QRectF(s * 0.12, s * 0.34, s * 0.76, s * 0.34))
    p.setBrush(_c("#FFFFFF", "#ECEFF1"))
    p.drawRect(QRectF(s * 0.24, s * 0.58, s * 0.52, s * 0.32))
    p.setPen(_pen(_blue(), s, 0.05))
    p.drawLine(int(s * 0.30), int(s * 0.72), int(s * 0.70), int(s * 0.72))
    p.drawLine(int(s * 0.30), int(s * 0.82), int(s * 0.62), int(s * 0.82))


def _icon_export(p, s):
    p.setPen(_pen(_ink(), s, 0.04))
    p.setBrush(_c("#90A4AE", "#78909C"))
    p.drawRect(QRectF(s * 0.12, s * 0.50, s * 0.30, s * 0.36))
    p.drawRect(QRectF(s * 0.36, s * 0.40, s * 0.30, s * 0.46))
    p.setBrush(_c("#4CAF50", "#66BB6A"))
    p.drawRect(QRectF(s * 0.60, s * 0.30, s * 0.30, s * 0.56))
    p.setPen(_pen(_green(), s, 0.07))
    p.drawLine(int(s * 0.72), int(s * 0.10), int(s * 0.72), int(s * 0.26))
    p.setBrush(_green())
    p.setPen(Qt.NoPen)
    p.drawPolygon(_poly([(s * 0.62, s * 0.16), (s * 0.72, s * 0.02), (s * 0.82, s * 0.16)]))


def _icon_undo(p, s):
    p.setPen(_pen(_ink(), s, 0.09))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 20 * 16, 300 * 16)
    p.setBrush(_ink())
    p.setPen(Qt.NoPen)
    p.drawPolygon(_poly([(s * 0.20, s * 0.16), (s * 0.10, s * 0.34), (s * 0.32, s * 0.36)]))


def _icon_zoom(p, s, plus=True):
    p.setPen(_pen(_ink(), s, 0.08))
    p.setBrush(Qt.NoBrush)
    circle = QRectF(s * 0.12, s * 0.12, s * 0.56, s * 0.56)
    p.drawEllipse(circle)
    p.drawLine(int(s * 0.60), int(s * 0.60), int(s * 0.86), int(s * 0.86))
    cx, cy = circle.center().x(), circle.center().y()
    p.drawLine(int(cx - s * 0.14), int(cy), int(cx + s * 0.14), int(cy))
    if plus:
        p.drawLine(int(cx), int(cy - s * 0.14), int(cx), int(cy + s * 0.14))


def _icon_page_arrow(p, s, forward):
    p.setPen(_pen(_ink(), s, 0.04))
    p.setBrush(_paper())
    p.drawRoundedRect(QRectF(s * 0.14, s * 0.10, s * 0.72, s * 0.80), s * 0.06, s * 0.06)
    if forward:
        tri = _poly([(s * 0.42, s * 0.28), (s * 0.42, s * 0.72), (s * 0.70, s * 0.50)])
    else:
        tri = _poly([(s * 0.58, s * 0.28), (s * 0.58, s * 0.72), (s * 0.30, s * 0.50)])
    p.setBrush(_blue())
    p.setPen(Qt.NoPen)
    p.drawPolygon(tri)


def _icon_prev_page(p, s):
    _icon_page_arrow(p, s, False)


def _icon_next_page(p, s):
    _icon_page_arrow(p, s, True)


def _icon_sidebar(p, s):
    p.setPen(_pen(_ink(), s, 0.04))
    p.setBrush(_panel())
    p.drawRect(QRectF(s * 0.10, s * 0.14, s * 0.28, s * 0.72))
    p.setBrush(_paper())
    p.drawRect(QRectF(s * 0.42, s * 0.14, s * 0.48, s * 0.72))
    p.setPen(_pen(_mid(), s, 0.035))
    for frac in (0.30, 0.42, 0.54):
        p.drawLine(int(s * 0.48), int(s * frac), int(s * 0.84), int(s * frac))


def _icon_open(p, s):
    p.setPen(_pen(_c("#8D6E63", "#FFE082"), s, 0.04))
    p.setBrush(QColor("#FFB300"))
    p.drawRoundedRect(QRectF(s * 0.10, s * 0.18, s * 0.34, s * 0.20), s * 0.04, s * 0.04)
    p.setBrush(QColor("#FFCA28"))
    p.drawRoundedRect(QRectF(s * 0.10, s * 0.30, s * 0.80, s * 0.54), s * 0.05, s * 0.05)


def _draw_floppy(p, s):
    p.setPen(_pen(_ink(), s, 0.04))
    p.setBrush(_c("#1976D2", "#42A5F5"))
    p.drawRoundedRect(QRectF(s * 0.14, s * 0.12, s * 0.72, s * 0.76), s * 0.06, s * 0.06)
    p.setBrush(_c("#ECEFF1", "#CFD8DC"))
    p.drawRect(QRectF(s * 0.30, s * 0.12, s * 0.34, s * 0.22))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRect(QRectF(s * 0.26, s * 0.50, s * 0.48, s * 0.38))
    p.setPen(_pen(QColor("#90A4AE"), s, 0.03))
    p.drawLine(int(s * 0.32), int(s * 0.62), int(s * 0.68), int(s * 0.62))
    p.drawLine(int(s * 0.32), int(s * 0.74), int(s * 0.60), int(s * 0.74))


def _icon_save(p, s):
    _draw_floppy(p, s)


def _icon_save_as(p, s):
    p.save()
    p.translate(0, s * 0.02)
    p.scale(0.86, 0.86)
    _draw_floppy(p, s)
    p.restore()
    p.setPen(_pen(_ink(), s, 0.03))
    p.setBrush(_c("#43A047", "#66BB6A"))
    p.drawEllipse(QRectF(s * 0.54, s * 0.54, s * 0.38, s * 0.38))
    p.setPen(_pen(QColor("#FFFFFF"), s, 0.07))
    p.drawLine(int(s * 0.63), int(s * 0.73), int(s * 0.83), int(s * 0.73))
    p.drawLine(int(s * 0.73), int(s * 0.63), int(s * 0.73), int(s * 0.83))


def _icon_exit(p, s):
    p.setPen(_pen(_ink(), s, 0.05))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(s * 0.12, s * 0.12, s * 0.76, s * 0.76))
    p.setPen(_pen(_c("#E53935", "#EF5350"), s, 0.08))
    p.drawLine(int(s * 0.34), int(s * 0.34), int(s * 0.66), int(s * 0.66))
    p.drawLine(int(s * 0.66), int(s * 0.34), int(s * 0.34), int(s * 0.66))


def _draw_page_shape(p, s, x=0.18, y=0.08, w=0.54, h=0.72, fill=None):
    p.setPen(_pen(_ink(), s, 0.04))
    p.setBrush(fill if fill is not None else _paper())
    p.drawRect(QRectF(s * x, s * y, s * w, s * h))
    p.setPen(_pen(_mid(), s, 0.03))
    for frac in (0.28, 0.40, 0.52):
        p.drawLine(int(s * (x + 0.08)), int(s * (y + h * frac * 1.1)), int(s * (x + w - 0.08)), int(s * (y + h * frac * 1.1)))


def _draw_badge(p, s, kind):
    cx, cy, r = s * 0.70, s * 0.70, s * 0.22
    colors = {"add": ("#43A047", "#66BB6A"), "delete": ("#E53935", "#EF5350")}
    p.setPen(_pen(_ink(), s, 0.03))
    p.setBrush(_c(*colors[kind]))
    p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
    p.setPen(_pen(QColor("#FFFFFF"), s, 0.07))
    d = r * 0.5
    if kind == "add":
        p.drawLine(int(cx - d), int(cy), int(cx + d), int(cy))
        p.drawLine(int(cx), int(cy - d), int(cx), int(cy + d))
    else:
        p.drawLine(int(cx - d), int(cy - d), int(cx + d), int(cy + d))
        p.drawLine(int(cx + d), int(cy - d), int(cx - d), int(cy + d))


def _icon_page_add(p, s):
    _draw_page_shape(p, s, 0.14, 0.08, 0.54, 0.72)
    _draw_badge(p, s, "add")


def _icon_page_delete(p, s):
    _draw_page_shape(p, s, 0.14, 0.08, 0.54, 0.72)
    _draw_badge(p, s, "delete")


def _icon_page_copy(p, s):
    _draw_page_shape(p, s, 0.12, 0.06, 0.50, 0.66, fill=_panel())
    _draw_page_shape(p, s, 0.36, 0.30, 0.50, 0.64)


def _icon_rotate(p, s, right):
    p.save()
    if right:
        p.translate(s, 0)
        p.scale(-1, 1)
    p.setPen(_pen(_ink(), s, 0.08))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 60 * 16, 270 * 16)
    p.setBrush(_ink())
    p.setPen(Qt.NoPen)
    p.drawPolygon(_poly([(s * 0.86, s * 0.54), (s * 0.69, s * 0.61), (s * 0.864, s * 0.71)]))
    p.restore()


def _icon_page_move(p, s, mode):
    _draw_page_shape(p, s, 0.12, 0.08, 0.50, 0.72)
    p.setPen(Qt.NoPen)
    p.setBrush(_blue())
    cx = s * 0.80
    if mode in ("up", "both"):
        p.drawPolygon(_poly([(cx, s * 0.14), (cx - s * 0.12, s * 0.38), (cx + s * 0.12, s * 0.38)]))
    if mode in ("down", "both"):
        p.drawPolygon(_poly([(cx, s * 0.86), (cx - s * 0.12, s * 0.62), (cx + s * 0.12, s * 0.62)]))
    if mode == "up":
        p.drawRect(QRectF(cx - s * 0.04, s * 0.38, s * 0.08, s * 0.30))
    if mode == "down":
        p.drawRect(QRectF(cx - s * 0.04, s * 0.32, s * 0.08, s * 0.30))


def _icon_comments(p, s):
    p.setPen(_pen(_c("#F9A825", "#FFD54F"), s, 0.04))
    p.setBrush(QColor("#FFF176"))
    p.drawRoundedRect(QRectF(s * 0.08, s * 0.10, s * 0.60, s * 0.46), s * 0.06, s * 0.06)
    p.setPen(_pen(QColor("#6D4C41"), s, 0.04))
    for frac in (0.24, 0.36, 0.48):
        p.drawLine(int(s * 0.16), int(s * frac), int(s * 0.60), int(s * frac))
    p.setPen(_pen(_ink(), s, 0.04))
    p.setBrush(_paper())
    p.drawRoundedRect(QRectF(s * 0.34, s * 0.42, s * 0.58, s * 0.46), s * 0.06, s * 0.06)
    p.setPen(_pen(_mid(), s, 0.035))
    for frac in (0.56, 0.68, 0.78):
        p.drawLine(int(s * 0.42), int(s * frac), int(s * 0.84), int(s * frac))


def _icon_author(p, s):
    p.setPen(_pen(_ink(), s, 0.05))
    p.setBrush(_c("#90A4AE", "#78909C"))
    p.drawEllipse(QRectF(s * 0.34, s * 0.12, s * 0.32, s * 0.32))
    path = QPainterPath()
    path.moveTo(s * 0.16, s * 0.88)
    path.cubicTo(s * 0.16, s * 0.55, s * 0.84, s * 0.55, s * 0.84, s * 0.88)
    path.closeSubpath()
    p.drawPath(path)


def _icon_page_import(p, s):
    _draw_page_shape(p, s, 0.40, 0.08, 0.50, 0.72)
    p.setPen(_pen(_blue(), s, 0.09))
    p.drawLine(int(s * 0.06), int(s * 0.50), int(s * 0.34), int(s * 0.50))
    p.setBrush(_blue())
    p.setPen(Qt.NoPen)
    p.drawPolygon(_poly([(s * 0.42, s * 0.50), (s * 0.28, s * 0.36), (s * 0.28, s * 0.64)]))


# όνομα αρχείου -> συνάρτηση ζωγραφικής
ICON_DRAWERS = {
    "open": _icon_open,
    "save": _icon_save,
    "save_as": _icon_save_as,
    "exit": _icon_exit,
    "select": _icon_select,
    "highlight": _icon_highlight,
    "underline": _icon_underline,
    "pen": _icon_pen,
    "note": _icon_note,
    "freetext": _icon_freetext,
    "export": _icon_export,
    "print": _icon_print,
    "undo": _icon_undo,
    "zoom_in": lambda p, s: _icon_zoom(p, s, True),
    "zoom_out": lambda p, s: _icon_zoom(p, s, False),
    "prev_page": _icon_prev_page,
    "next_page": _icon_next_page,
    "sidebar": _icon_sidebar,
    "page_add": _icon_page_add,
    "page_delete": _icon_page_delete,
    "page_copy": _icon_page_copy,
    "rotate_left": lambda p, s: _icon_rotate(p, s, False),
    "rotate_right": lambda p, s: _icon_rotate(p, s, True),
    "page_move": lambda p, s: _icon_page_move(p, s, "both"),
    "move_up": lambda p, s: _icon_page_move(p, s, "up"),
    "move_down": lambda p, s: _icon_page_move(p, s, "down"),
    "comments": _icon_comments,
    "page_import": _icon_page_import,
    "author": _icon_author,
}


def build_tool_icons(style=None):
    """Φτιάχνει τα εικονίδια του toolbar/menu για το τρέχον θέμα.
    Ανοιχτό θέμα: icons/<όνομα>.png · Σκούρο θέμα: icons/dark/<όνομα>.png.
    Αν το αρχείο PNG υπάρχει χρησιμοποιείται αυτό (ώστε ο χρήστης να μπορεί να
    επεξεργαστεί τα εικονίδια), αλλιώς ζωγραφίζεται αυτόματα το προεπιλεγμένο."""
    sub = os.path.join("icons", "dark") if _ICON_DARK else "icons"
    icons = {}
    for name, draw_fn in ICON_DRAWERS.items():
        file_path = resource_path(os.path.join(sub, f"{name}.png"))
        icons[name] = QIcon(file_path) if os.path.exists(file_path) else _make_icon(draw_fn)
    return icons


# ----------------------------------------------------------------------
# Ενσωματωμένη επεξεργασία κειμένου (όπως στο Foxit): γράφεις απευθείας πάνω στη
# σελίδα και εμφανίζεται ένα μικρό πλωτό παράθυρο με τις ρυθμίσεις κειμένου.
# ----------------------------------------------------------------------
DEFAULT_FONT_FAMILY = "Calibri"
DEFAULT_FONT_SIZE = 12
NOTE_PAD = 4  # εσωτερικό περιθώριο (pt) στα έγχρωμα σχόλια

# Το πρότυπο που φτιάχνει από μόνο του το PyMuPDF για το rich text περιέχει κενά και
# αλλαγές γραμμής, που η μηχανή αποδίδει ως κενή πρώτη γραμμή. Γράφουμε το RC μόνοι
# μας, χωρίς αυτά, ώστε το κείμενο να ξεκινά ακριβώς στην κορυφή του πλαισίου.
RC_TEMPLATE = (
    '<?xml version="1.0"?><body xmlns="http://www.w3.org/1999/xtml" '
    'xmlns:xfa="http://www.xfa.org/schema/xfa-data/1.0/" xfa:contentType="text/html" '
    'xfa:APIVersion="Acrobat:8.0.0" xfa:spec="2.4">%s</body>'
)


def color_combo_index(combo, rgb):
    for i in range(combo.count()):
        data = combo.itemData(i)
        if data is not None and tuple(round(c, 3) for c in data) == tuple(round(c, 3) for c in rgb):
            return i
    return -1


class InlineTextEdit(QTextEdit):
    """Επεξεργαστής κειμένου που εμφανίζεται πάνω στη σελίδα."""

    finished = Signal()

    def keyPressEvent(self, event):
        ctrl_enter = event.key() in (Qt.Key_Return, Qt.Key_Enter) and (event.modifiers() & Qt.ControlModifier)
        if event.key() == Qt.Key_Escape or ctrl_enter:
            self.finished.emit()
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source):
        # επικόλληση μόνο απλού κειμένου
        if source.hasText():
            self.insertPlainText(source.text())


class FontSizeCombo(QComboBox):
    """Επεξεργάσιμη λίστα μεγεθών γραμματοσειράς (όπως στο Word/Foxit). Το πλάτος του
    υπολογίζεται από το στυλ του συστήματος, οπότε δεν κόβεται σε κανένα θέμα."""

    valueChanged = Signal(int)
    SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 60, 72, 96]
    MIN_SIZE, MAX_SIZE = 6, 96

    def __init__(self, value=12, parent=None):
        super().__init__(parent)
        self._value = int(value)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        for size in self.SIZES:
            self.addItem(str(size))
        self.lineEdit().setValidator(QIntValidator(1, 999, self))
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(3)
        self.setToolTip("Μέγεθος γραμματοσειράς")
        self.setValue(self._value)
        self.currentTextChanged.connect(self._on_text)
        self.lineEdit().editingFinished.connect(lambda: self.setValue(self._value))

    def _on_text(self, text):
        try:
            v = int(text)
        except ValueError:
            return
        if self.MIN_SIZE <= v <= self.MAX_SIZE and v != self._value:
            self._value = v
            self.valueChanged.emit(v)

    def value(self):
        return self._value

    def setValue(self, v):
        v = max(self.MIN_SIZE, min(self.MAX_SIZE, int(v)))
        self._value = v
        self.blockSignals(True)
        self.setEditText(str(v))
        self.blockSignals(False)


class TextFormatPopup(QFrame):
    """Μικρό πλωτό παράθυρο ρυθμίσεων κειμένου: γραμματοσειρά, μέγεθος, B/I/U, χρώμα."""

    changed = Signal()
    refocus = Signal()

    def __init__(self, parent, fmt, color, filled):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self.setAutoFillBackground(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 3, 4, 3)
        layout.setSpacing(4)

        self.font_combo = QFontComboBox()
        self.font_combo.setCurrentFont(QFont(fmt["family"]))
        self.font_combo.setMinimumWidth(140)
        self.font_combo.setMaximumWidth(170)
        layout.addWidget(self.font_combo)

        self.size_spin = FontSizeCombo(int(fmt["size"]))
        layout.addWidget(self.size_spin)

        def make_toggle(text, checked, tip, setup):
            btn = QToolButton()
            btn.setText(text)
            btn.setCheckable(True)
            btn.setChecked(bool(checked))
            btn.setToolTip(tip)
            f = btn.font()
            setup(f)
            btn.setFont(f)
            layout.addWidget(btn)
            return btn

        self.bold_btn = make_toggle("B", fmt.get("bold"), "Έντονα", lambda f: f.setBold(True))
        self.italic_btn = make_toggle("I", fmt.get("italic"), "Πλάγια", lambda f: f.setItalic(True))
        self.underline_btn = make_toggle("U", fmt.get("underline"), "Υπογράμμιση", lambda f: f.setUnderline(True))

        self.color_combo = QComboBox()
        for name, rgb in COLORS.items():
            pixmap = QPixmap(16, 16)
            pixmap.fill(qcolor_from_rgb01(rgb))
            self.color_combo.addItem(QIcon(pixmap), name, rgb)
        idx = color_combo_index(self.color_combo, color)
        if idx >= 0:
            self.color_combo.setCurrentIndex(idx)
        self.color_combo.setToolTip("Χρώμα φόντου" if filled else "Χρώμα κειμένου")
        layout.addWidget(self.color_combo)

        self.font_combo.currentFontChanged.connect(lambda *_: self.changed.emit())
        self.font_combo.activated.connect(lambda *_: self.refocus.emit())
        self.size_spin.valueChanged.connect(lambda *_: self.changed.emit())
        self.size_spin.activated.connect(lambda *_: self.refocus.emit())
        self.color_combo.currentIndexChanged.connect(lambda *_: self.changed.emit())
        self.color_combo.activated.connect(lambda *_: self.refocus.emit())
        for btn in (self.bold_btn, self.italic_btn, self.underline_btn):
            btn.toggled.connect(lambda *_: self.changed.emit())
            btn.clicked.connect(lambda *_: self.refocus.emit())
        self.adjustSize()

    def mousePressEvent(self, event):
        event.accept()  # να μην "περνά" το κλικ στη σελίδα και να μην κλείνει τον επεξεργαστή

    def format(self):
        return {
            "family": self.font_combo.currentFont().family(),
            "size": self.size_spin.value(),
            "bold": self.bold_btn.isChecked(),
            "italic": self.italic_btn.isChecked(),
            "underline": self.underline_btn.isChecked(),
        }

    def color(self):
        idx = self.color_combo.currentIndex()
        return self.color_combo.itemData(idx) if idx >= 0 else (0.0, 0.0, 0.0)


class PageListWidget(QListWidget):
    """Λίστα thumbnails σελίδων· το πλήκτρο Delete ζητά διαγραφή των επιλεγμένων σελίδων."""

    deleteRequested = Signal()
    dropped = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            self.deleteRequested.emit()
            return
        super().keyPressEvent(event)

    def dropEvent(self, event):
        super().dropEvent(event)
        self.dropped.emit()  # ασφάλεια: ειδοποιούμε ότι ολοκληρώθηκε ένα drop


class NotePopup(QFrame):
    """Αναδυόμενο "post-it" με το κείμενο ενός σχολίου (σαν Foxit/Acrobat)."""

    closeRequested = Signal()
    deleteRequested = Signal()
    sizeChanged = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("NotePopup")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "#NotePopup { background: #FFF59D; border: 1px solid #D9BE00; border-radius: 3px; }"
            "#NotePopup QLabel { color: #5D4B00; background: transparent; }"
            "#NotePopup QTextEdit { background: #FFFDE7; color: #1B1B1B; border: 1px solid #E6D96B;"
            " selection-background-color: #FBC02D; selection-color: #000000; }"
            "#NotePopup QToolButton { background: transparent; border: none; color: #5D4B00; padding: 2px 6px; }"
            "#NotePopup QToolButton:hover { background: #FFE866; border-radius: 3px; }"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(16)
        shadow.setOffset(2, 3)
        shadow.setColor(QColor(0, 0, 0, 110))
        self.setGraphicsEffect(shadow)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 8)
        layout.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(2)
        self.header = QLabel("")
        font = self.header.font()
        font.setBold(True)
        self.header.setFont(font)
        top.addWidget(self.header, 1)
        self.delete_btn = QToolButton()
        self.delete_btn.setText("Διαγραφή")
        self.delete_btn.setToolTip("Διαγραφή του σχολίου")
        self.delete_btn.clicked.connect(lambda: self.deleteRequested.emit())
        top.addWidget(self.delete_btn)
        self.close_btn = QToolButton()
        self.close_btn.setText("✕")
        self.close_btn.setToolTip("Κλείσιμο (Esc)")
        self.close_btn.clicked.connect(lambda: self.closeRequested.emit())
        top.addWidget(self.close_btn)
        layout.addLayout(top)

        self.editor = QTextEdit()
        self.editor.setAcceptRichText(False)
        self.editor.setPlaceholderText("Γράψε το σχόλιό σου…")
        self.editor.setFixedWidth(250)
        self.editor.textChanged.connect(self._fit)
        layout.addWidget(self.editor)
        self._fit()

    def _fit(self):
        doc = self.editor.document()
        doc.setTextWidth(max(50, self.editor.viewport().width()))
        height = int(doc.size().height()) + 12
        self.editor.setFixedHeight(max(66, min(240, height)))
        self.adjustSize()
        self.sizeChanged.emit()

    def set_header(self, text):
        self.header.setText(text)

    def set_text(self, text):
        self.editor.setPlainText(text)

    def text(self):
        return self.editor.toPlainText().strip()

    def focus_editor(self):
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.editor.setTextCursor(cursor)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.closeRequested.emit()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        event.accept()  # το κλικ πάνω στο post-it δεν περνά στη σελίδα


class ImportPagesDialog(QDialog):
    """Επιλογή σελίδων από άλλο PDF (με μικρογραφίες) και θέσης εισαγωγής."""

    def __init__(self, parent, src, src_name, dst_page_count, current_index):
        super().__init__(parent)
        self.setWindowTitle("Εισαγωγή σελίδων από PDF")
        self.resize(680, 600)
        self._src = src
        self._dst_count = dst_page_count
        self._current = current_index
        self._next_thumb = 0
        self._closed = False

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            f"Αρχείο: <b>{html.escape(src_name)}</b> — {src.page_count} σελίδες<br>"
            "Επίλεξε τις σελίδες που θέλεις να προσθέσεις (Ctrl/Shift+κλικ για πολλές)."
        ))

        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setIconSize(QSize(THUMB_WIDTH, int(THUMB_WIDTH * 1.35)))
        self.list.setSpacing(8)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        for i in range(src.page_count):
            item = QListWidgetItem(str(i + 1))
            item.setData(Qt.UserRole, i)
            item.setTextAlignment(Qt.AlignHCenter)
            self.list.addItem(item)
        self.list.itemSelectionChanged.connect(self._update_state)
        layout.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.select_all_btn = QPushButton("Επιλογή όλων")
        self.select_all_btn.clicked.connect(self.list.selectAll)
        self.clear_btn = QPushButton("Καθαρισμός επιλογής")
        self.clear_btn.clicked.connect(self.list.clearSelection)
        self.count_label = QLabel("")
        row.addWidget(self.select_all_btn)
        row.addWidget(self.clear_btn)
        row.addStretch(1)
        row.addWidget(self.count_label)
        layout.addLayout(row)

        pos_row = QHBoxLayout()
        pos_row.addWidget(QLabel("Θέση εισαγωγής:"))
        self.position_combo = QComboBox()
        self.position_combo.addItem(f"Μετά την τρέχουσα σελίδα ({current_index + 1})")
        self.position_combo.addItem("Στην αρχή του εγγράφου")
        self.position_combo.addItem("Στο τέλος του εγγράφου")
        self.position_combo.addItem("Πριν από τη σελίδα…")
        pos_row.addWidget(self.position_combo)
        self.position_spin = QSpinBox()
        self.position_spin.setRange(1, dst_page_count + 1)
        self.position_spin.setValue(min(current_index + 2, dst_page_count + 1))
        self.position_spin.setEnabled(False)
        pos_row.addWidget(self.position_spin)
        pos_row.addStretch(1)
        layout.addLayout(pos_row)
        self.position_combo.currentIndexChanged.connect(lambda i: self.position_spin.setEnabled(i == 3))

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.ok_btn = QPushButton("Εισαγωγή")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Άκυρο")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(self.ok_btn)
        buttons.addWidget(cancel_btn)
        layout.addLayout(buttons)

        self._update_state()
        QTimer.singleShot(0, self._fill_thumbnails)  # οι μικρογραφίες φορτώνουν σταδιακά

    def _fill_thumbnails(self):
        if self._closed or self._src.is_closed:
            return
        end = min(self._next_thumb + 6, self._src.page_count)
        for i in range(self._next_thumb, end):
            try:
                page = self._src[i]
                zoom = THUMB_WIDTH / max(1.0, page.rect.width)
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                self.list.item(i).setIcon(QIcon(QPixmap.fromImage(img)))
            except Exception:
                pass
        self._next_thumb = end
        if self._next_thumb < self._src.page_count:
            QTimer.singleShot(0, self._fill_thumbnails)

    def _update_state(self):
        n = len(self.list.selectedItems())
        self.count_label.setText(f"Επιλεγμένες σελίδες: {n}")
        self.ok_btn.setEnabled(n > 0)

    def selected_pages(self):
        return sorted(item.data(Qt.UserRole) for item in self.list.selectedItems())

    def insert_at(self):
        """Δείκτης (από 0) πριν από τον οποίο θα μπουν οι σελίδες."""
        choice = self.position_combo.currentIndex()
        if choice == 0:
            return min(self._current + 1, self._dst_count)
        if choice == 1:
            return 0
        if choice == 2:
            return self._dst_count
        return max(0, min(self.position_spin.value() - 1, self._dst_count))

    def done(self, result):
        self._closed = True
        super().done(result)


# ----------------------------------------------------------------------
# Κεντρικό view της σελίδας
# ----------------------------------------------------------------------
class PDFGraphicsView(QGraphicsView):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFocusPolicy(Qt.StrongFocus)

        self.pixmap_item = None
        self._drag_start = None
        self._rubber_item = None
        self._ink_points = []
        self._ink_item = None

        # state για μετακίνηση (drag) υπαρχόντων text-box/σχόλιο annotations
        self._move_overlay = None
        self._move_orig_pos = None
        self._move_start_scene = None
        self._move_xref = None
        self._move_page_index = None

        # μόνιμο (persistent) οπτικό πλαίσιο επιλογής - παραμένει μέχρι να γίνει
        # κλικ αλλού
        self.selection_overlay = None
        self.selection_handles = []
        self.note_connector_items = []  # γραμμή που ενώνει το post-it με το εικονίδιο

        # state για αλλαγή μεγέθους (resize) μέσω λαβών στις γωνίες
        self._resize_handle = None  # 'tl' / 'tr' / 'bl' / 'br'
        self._resize_orig_rect = None
        self._resize_start_scene = None
        self._resize_xref = None
        self._resize_page_index = None
        self._resize_overlay = None

    def _handle_at(self, scene_pos):
        """Επιστρέφει (corner, page, annot) αν το scene_pos είναι πάνω σε λαβή
        αλλαγής μεγέθους του τρέχοντος επιλεγμένου annotation, αλλιώς None."""
        ref = self.main_window.selected_annot_ref
        if ref is None or self.main_window.doc is None:
            return None
        page_index, xref = ref
        if page_index != self.main_window.current_page_index:
            return None
        page = self.main_window.doc[page_index]
        annot = None
        try:
            for a in page.annots():
                if a.xref == xref:
                    annot = a
                    break
        except Exception:
            return None
        if annot is None or annot.type[0] == fitz.PDF_ANNOT_TEXT:
            return None  # τα εικονίδια σχολίων έχουν σταθερό μέγεθος

        rect = annot.rect
        zoom = self.main_window.zoom
        origin = self.main_window.page_origin(page_index)
        ox, oy = origin.x(), origin.y()
        corners = {
            "tl": QPointF(ox + rect.x0 * zoom, oy + rect.y0 * zoom),
            "tr": QPointF(ox + rect.x1 * zoom, oy + rect.y0 * zoom),
            "bl": QPointF(ox + rect.x0 * zoom, oy + rect.y1 * zoom),
            "br": QPointF(ox + rect.x1 * zoom, oy + rect.y1 * zoom),
        }
        # Η ζώνη αναγνώρισης της λαβής είναι όσο το ορατό τετράγωνο της λαβής, και
        # μικραίνει στα μικρά πλαίσια, ώστε να μένει χώρος για μετακίνηση πιάνοντας το
        # εσωτερικό του πλαισίου.
        tol = min(HANDLE_SIZE / 2 + 1, 0.25 * min(rect.width * zoom, rect.height * zoom))
        for name, pt in corners.items():
            if abs(scene_pos.x() - pt.x()) <= tol and abs(scene_pos.y() - pt.y()) <= tol:
                return name, page, annot
        return None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        mw = self.main_window
        if getattr(mw, "doc", None) is not None and getattr(mw, "_page_top", None):
            mw._update_visible_pages(update_indicator=False)
        if getattr(mw, "_note_popup", None) is not None or getattr(mw, "_inline", None) is not None:
            mw._reposition_inline()

    def wheelEvent(self, event):
        # Ctrl + ροδέλα = zoom· αλλιώς η ροδέλα κυλά ελεύθερα μέσα από όλες τις σελίδες
        if event.modifiers() & Qt.ControlModifier:
            dy = event.angleDelta().y()
            if dy and self.main_window.doc is not None:
                self.main_window.change_zoom(ZOOM_STEP if dy > 0 else -ZOOM_STEP)
            event.accept()
            return
        super().wheelEvent(event)

    def scene_to_pdf_point(self, scene_pos):
        """Θέση στη σκηνή -> συντεταγμένες (pt) πάνω στην ενεργή σελίδα."""
        mw = self.main_window
        origin = mw.page_origin(mw.current_page_index)
        zoom = mw.zoom
        return fitz.Point((scene_pos.x() - origin.x()) / zoom, (scene_pos.y() - origin.y()) / zoom)

    def current_tool(self):
        return self.main_window.current_tool

    def current_color(self):
        return self.main_window.current_color_rgb()

    # ---- mouse events ----
    def mousePressEvent(self, event):
        if self.main_window.doc is None:
            return super().mousePressEvent(event)

        # κλικ οπουδήποτε στη σελίδα ολοκληρώνει το κείμενο που πληκτρολογείται
        self.main_window.finish_inline_edit()

        pos = self.mapToScene(event.pos())
        self.main_window.activate_page_at(pos)  # η σελίδα που πατήθηκε γίνεται ενεργή

        if event.button() == Qt.RightButton:
            self.main_window.show_context_menu(pos, self.mapToGlobal(event.pos()))
            return

        tool = self.current_tool()

        if tool == TOOL_NOTE and event.button() == Qt.LeftButton:
            pdf_point = self.scene_to_pdf_point(pos)
            existing = self.main_window.find_note_at(pdf_point)
            if existing is not None:
                # κλικ πάνω σε υπάρχον σχόλιο -> επιλογή (ανοίγει το post-it)
                self.main_window.select_annotation(self.main_window.current_page_index, existing[1].xref)
            else:
                self.main_window.add_note_annotation(pos)
            return

        if tool == TOOL_FREETEXT and event.button() == Qt.LeftButton:
            pdf_point = self.scene_to_pdf_point(pos)
            existing = self.main_window.find_freetext_at(pdf_point)
            if existing is not None:
                existing_page, existing_annot = existing
                self.main_window._edit_freetext(existing_page, existing_annot)
            else:
                self.main_window.add_freetext_annotation(pos)
            return

        if tool in (TOOL_HIGHLIGHT, TOOL_UNDERLINE) and event.button() == Qt.LeftButton:
            self._drag_start = pos
            self._drag_page = self.main_window.current_page_index
            color = qcolor_from_rgb01(self.current_color())
            pen = QPen(color, 1)
            fill = QColor(color)
            fill.setAlpha(90 if tool == TOOL_HIGHLIGHT else 0)
            self._rubber_item = self.scene().addRect(QRectF(pos, pos), pen, fill)
            return

        if tool == TOOL_PEN and event.button() == Qt.LeftButton:
            self._ink_points = [pos]
            self._ink_page = self.main_window.current_page_index
            color = qcolor_from_rgb01(self.current_color())
            path = self.scene().addPath(self._build_path(self._ink_points), QPen(color, 2))
            self._ink_item = path
            return

        if tool == TOOL_SELECT and event.button() == Qt.LeftButton:
            handle_result = self._handle_at(pos)
            if handle_result is not None:
                corner, page, annot = handle_result
                if self.selection_overlay is not None:
                    self.scene().removeItem(self.selection_overlay)
                    self.selection_overlay = None
                for h in self.selection_handles:
                    try:
                        self.scene().removeItem(h)
                    except Exception:
                        pass
                self.selection_handles = []

                zoom = self.main_window.zoom
                rect = annot.rect
                origin = self.main_window.page_origin(self.main_window.current_page_index)
                overlay = self.scene().addRect(
                    QRectF(0, 0, rect.width * zoom, rect.height * zoom),
                    QPen(QColor("#1565C0"), 1.5, Qt.DashLine),
                    QColor(21, 101, 192, 40),
                )
                overlay.setZValue(1000)
                overlay.setPos(origin.x() + rect.x0 * zoom, origin.y() + rect.y0 * zoom)
                self._resize_overlay = overlay
                self._resize_handle = corner
                self._resize_orig_rect = fitz.Rect(rect)
                self._resize_start_scene = pos
                self._resize_xref = annot.xref
                self._resize_page_index = self.main_window.current_page_index
                cursor_map = {
                    "tl": Qt.SizeFDiagCursor,
                    "br": Qt.SizeFDiagCursor,
                    "tr": Qt.SizeBDiagCursor,
                    "bl": Qt.SizeBDiagCursor,
                }
                self.setCursor(cursor_map.get(corner, Qt.SizeAllCursor))
                return

            pdf_point = self.scene_to_pdf_point(pos)
            result = self.main_window.find_selectable_at(pdf_point)
            if result is not None:
                _page, annot = result
                # Αφαιρούμε προσωρινά το μόνιμο πλαίσιο επιλογής (θα ξαναμπεί μετά
                # το release, στη νέα θέση αν μετακινηθεί) για να μη διπλοεμφανίζεται
                # μαζί με το overlay του drag.
                if self.selection_overlay is not None:
                    self.scene().removeItem(self.selection_overlay)
                    self.selection_overlay = None
                for h in self.selection_handles:
                    try:
                        self.scene().removeItem(h)
                    except Exception:
                        pass
                self.selection_handles = []
                self.main_window.select_annotation(self.main_window.current_page_index, annot.xref)

                zoom = self.main_window.zoom
                rect = annot.rect
                origin = self.main_window.page_origin(self.main_window.current_page_index)
                w, h = rect.width * zoom, rect.height * zoom
                overlay = self.scene().addRect(
                    QRectF(0, 0, w, h),
                    QPen(QColor("#1565C0"), 1.5, Qt.DashLine),
                    QColor(21, 101, 192, 60),
                )
                overlay.setZValue(1000)
                overlay.setPos(origin.x() + rect.x0 * zoom, origin.y() + rect.y0 * zoom)
                self._move_overlay = overlay
                self._move_orig_pos = QPointF(origin.x() + rect.x0 * zoom, origin.y() + rect.y0 * zoom)
                self._move_start_scene = pos
                self._move_xref = annot.xref
                self._move_page_index = self.main_window.current_page_index
                self.setCursor(Qt.ClosedHandCursor)
                return
            else:
                # Κλικ εκτός οποιουδήποτε πλαισίου κειμένου -> αποεπιλογή
                self.main_window.clear_selection()

        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.main_window.doc is None:
            return super().mouseDoubleClickEvent(event)
        self.main_window.finish_inline_edit()
        pos = self.mapToScene(event.pos())
        self.main_window.activate_page_at(pos)
        handled = self.main_window.try_edit_at(pos)
        if not handled:
            super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        # Βέλος δεξιά -> επόμενη σελίδα, βέλος αριστερά -> προηγούμενη σελίδα.
        # (PgUp/PgDown γίνονται handle σαν καθολικά shortcuts στο MainWindow.)
        if event.key() == Qt.Key_Right:
            self.main_window.go_to_next_page()
            return
        if event.key() == Qt.Key_Left:
            self.main_window.go_to_previous_page()
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            if self.main_window.delete_selected_annotation():
                return
        super().keyPressEvent(event)

    def mouseMoveEvent(self, event):
        tool = self.current_tool()
        pos = self.mapToScene(event.pos())

        if self._resize_handle is not None and self._resize_overlay is not None:
            zoom = self.main_window.zoom
            orig = self._resize_orig_rect
            origin = self.main_window.page_origin(self._resize_page_index)
            x0, y0 = origin.x() + orig.x0 * zoom, origin.y() + orig.y0 * zoom
            x1, y1 = origin.x() + orig.x1 * zoom, origin.y() + orig.y1 * zoom
            delta = pos - self._resize_start_scene
            min_size = 20  # ελάχιστο μέγεθος σε scene μονάδες, ώστε να μη "χάνεται"

            if self._resize_handle == "br":
                new_x0, new_y0 = x0, y0
                new_x1 = max(x0 + min_size, x1 + delta.x())
                new_y1 = max(y0 + min_size, y1 + delta.y())
            elif self._resize_handle == "tl":
                new_x1, new_y1 = x1, y1
                new_x0 = min(x1 - min_size, x0 + delta.x())
                new_y0 = min(y1 - min_size, y0 + delta.y())
            elif self._resize_handle == "tr":
                new_x0, new_y1 = x0, y1
                new_x1 = max(x0 + min_size, x1 + delta.x())
                new_y0 = min(y1 - min_size, y0 + delta.y())
            else:  # "bl"
                new_x1, new_y0 = x1, y0
                new_x0 = min(x1 - min_size, x0 + delta.x())
                new_y1 = max(y0 + min_size, y1 + delta.y())

            self._resize_overlay.setPos(new_x0, new_y0)
            self._resize_overlay.setRect(QRectF(0, 0, new_x1 - new_x0, new_y1 - new_y0))
            return

        if self._move_overlay is not None:
            delta = pos - self._move_start_scene
            self._move_overlay.setPos(self._move_orig_pos + delta)
            return

        if tool in (TOOL_HIGHLIGHT, TOOL_UNDERLINE) and self._rubber_item is not None:
            rect = QRectF(self._drag_start, pos).normalized()
            self._rubber_item.setRect(rect)
            return

        if tool == TOOL_PEN and self._ink_item is not None:
            self._ink_points.append(pos)
            self._ink_item.setPath(self._build_path(self._ink_points))
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        tool = self.current_tool()

        if self._resize_handle is not None:
            zoom = self.main_window.zoom
            origin = self.main_window.page_origin(self._resize_page_index)
            final_rect = self._resize_overlay.rect()
            final_pos = self._resize_overlay.pos()
            x0 = (final_pos.x() - origin.x()) / zoom
            y0 = (final_pos.y() - origin.y()) / zoom
            x1 = (final_pos.x() - origin.x() + final_rect.width()) / zoom
            y1 = (final_pos.y() - origin.y() + final_rect.height()) / zoom
            self.scene().removeItem(self._resize_overlay)
            self._resize_overlay = None
            self.unsetCursor()
            new_rect = fitz.Rect(x0, y0, x1, y1)
            self.main_window.resize_annotation_by_xref(self._resize_page_index, self._resize_xref, new_rect)
            self._resize_handle = None
            self._resize_orig_rect = None
            self._resize_xref = None
            self._resize_page_index = None
            return

        if self._move_overlay is not None:
            pos = self.mapToScene(event.pos())
            delta_scene = pos - self._move_start_scene
            zoom = self.main_window.zoom
            dx, dy = delta_scene.x() / zoom, delta_scene.y() / zoom
            self.scene().removeItem(self._move_overlay)
            self._move_overlay = None
            self.unsetCursor()
            if abs(dx) > 0.5 or abs(dy) > 0.5:
                self.main_window.move_annotation_by_xref(self._move_page_index, self._move_xref, dx, dy)
            else:
                # Απλό κλικ χωρίς μετακίνηση -> ξαναδείξε το μόνιμο πλαίσιο επιλογής
                self.main_window._update_selection_overlay()
            self._move_xref = None
            self._move_page_index = None
            return

        if tool in (TOOL_HIGHLIGHT, TOOL_UNDERLINE) and self._rubber_item is not None:
            rect = self._rubber_item.rect()
            self.scene().removeItem(self._rubber_item)
            self._rubber_item = None
            if rect.width() > 3 and rect.height() > 3:
                mw = self.main_window
                page_i = getattr(self, "_drag_page", mw.current_page_index)
                origin = mw.page_origin(page_i)
                zoom = mw.zoom
                pdf_rect = fitz.Rect(
                    (rect.left() - origin.x()) / zoom,
                    (rect.top() - origin.y()) / zoom,
                    (rect.right() - origin.x()) / zoom,
                    (rect.bottom() - origin.y()) / zoom,
                )
                pdf_rect.intersect(mw.doc[page_i].rect)  # μέσα στα όρια της σελίδας
                if not pdf_rect.is_empty:
                    mw.current_page_index = page_i
                    mw.add_rect_annotation(pdf_rect, tool)
            return

        if tool == TOOL_PEN and self._ink_item is not None:
            self.scene().removeItem(self._ink_item)
            self._ink_item = None
            if len(self._ink_points) > 1:
                mw = self.main_window
                page_i = getattr(self, "_ink_page", mw.current_page_index)
                origin = mw.page_origin(page_i)
                zoom = mw.zoom
                bounds = mw.doc[page_i].rect
                pdf_points = [
                    (
                        min(max((p.x() - origin.x()) / zoom, bounds.x0), bounds.x1),
                        min(max((p.y() - origin.y()) / zoom, bounds.y0), bounds.y1),
                    )
                    for p in self._ink_points
                ]
                mw.current_page_index = page_i
                mw.add_ink_annotation(pdf_points)
            self._ink_points = []
            return

        super().mouseReleaseEvent(event)

    def _build_path(self, points):
        path = QPainterPath()
        if points:
            path.moveTo(points[0])
            for p in points[1:]:
                path.lineTo(p)
        return path


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1300, 850)

        icon_path = resource_path("icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.doc = None
        self.file_path = None
        self.current_page_index = 0
        self.zoom = 1.4
        self.current_tool = TOOL_SELECT
        self._undo_stack = []  # λίστα από (page_index, xref) annotations που προστέθηκαν
        self._annot_meta = {}  # xref -> {text, fmt, color, filled} για επεξεργασία σχολίων/κειμένων
        self._modified = False  # αν υπάρχουν μη αποθηκευμένες αλλαγές στο τρέχον αρχείο
        self._inline = None  # ενεργή ενσωματωμένη επεξεργασία κειμένου (ή None)
        self._note_popup = None  # ανοιχτό post-it σχολίου (ή None)
        # συνεχόμενη προβολή: όλες οι σελίδες τη μία κάτω από την άλλη
        self.visible_page_index = 0  # η σελίδα που φαίνεται (για τον δείκτη σελίδας)
        self._layout_dirty = True
        self._page_x, self._page_top, self._page_w, self._page_h = [], [], [], []
        self._page_bg = {}
        self._page_items = {}
        self._programmatic_scroll = False
        self._note_focus_pending = False
        self._comments_user_hidden = False
        self._last_fmt = {
            "family": DEFAULT_FONT_FAMILY,
            "size": DEFAULT_FONT_SIZE,
            "bold": False,
            "italic": False,
            "underline": False,
        }
        self._last_text_color = COLORS["Μαύρο"]
        self._last_note_color = COLORS["Κίτρινο"]
        self.selected_annot_ref = None  # (page_index, xref) του επιλεγμένου σχολίου/κειμένου, ή None

        set_icon_theme(_palette_is_dark(self.palette()))
        self.icons = build_tool_icons()

        self._build_ui()
        self.view.horizontalScrollBar().valueChanged.connect(lambda *_: self._reposition_inline())
        self.view.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self._build_actions()
        self._build_toolbar()
        self._build_menu()
        self.setStatusBar(QStatusBar())
        self._restore_panel_state()
        self._update_actions_enabled()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self):
        self.splitter = QSplitter(Qt.Horizontal)

        self.page_list = PageListWidget()
        self.page_list.setIconSize(QSize(THUMB_WIDTH, int(THUMB_WIDTH * 1.35)))
        self.page_list.setSpacing(6)
        self.page_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.page_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.page_list.setDefaultDropAction(Qt.MoveAction)
        self.page_list.setDropIndicatorShown(True)
        self.page_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.page_list.customContextMenuRequested.connect(self._show_page_menu)
        self.page_list.currentRowChanged.connect(self.go_to_page)
        self.page_list.model().rowsMoved.connect(self._on_thumbs_moved)
        self.page_list.deleteRequested.connect(self.delete_pages)
        self.page_list.dropped.connect(self._on_thumbs_moved)

        # μικρό toolbar διαχείρισης σελίδων πάνω από τα thumbnails
        self.sidebar_toolbar = QToolBar("Σελίδες")
        self.sidebar_toolbar.setMovable(False)
        self.sidebar_toolbar.setIconSize(QSize(20, 20))
        self.sidebar = QWidget()
        self.sidebar.setFixedWidth(204)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)
        sidebar_layout.addWidget(self._make_panel_header("Σελίδες", lambda: self._set_sidebar_visible(False)))
        sidebar_layout.addWidget(self.sidebar_toolbar)
        sidebar_layout.addWidget(self.page_list)
        self.splitter.addWidget(self.sidebar)

        self.view = PDFGraphicsView(self)
        self.splitter.addWidget(self.view)

        # πλευρική μπάρα με τον κατάλογο σχολίων (εμφανίζεται/κρύβεται κατά βούληση)
        self.comments_panel = QWidget()
        self.comments_panel.setFixedWidth(290)
        comments_layout = QVBoxLayout(self.comments_panel)
        comments_layout.setContentsMargins(4, 4, 4, 4)
        comments_layout.setSpacing(4)
        comments_layout.addWidget(
            self._make_panel_header("Σχόλια", lambda: self._set_comments_panel_visible(False, remember=True), attr="comments_header")
        )
        self.comments_list = QListWidget()
        self.comments_list.setWordWrap(True)
        self.comments_list.setSpacing(2)
        self.comments_list.itemClicked.connect(self._on_comment_clicked)
        comments_layout.addWidget(self.comments_list)
        self.comments_panel.hide()
        self.splitter.addWidget(self.comments_panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)

        self.setCentralWidget(self.splitter)

    def _make_panel_header(self, title, on_close, attr=None):
        """Γραμμή τίτλου πλευρικής μπάρας με κουμπί ✕ για κλείσιμο."""
        header = QWidget()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(6, 2, 2, 2)
        label = QLabel(title)
        font = label.font()
        font.setBold(True)
        label.setFont(font)
        layout.addWidget(label, 1)
        close_btn = QToolButton()
        close_btn.setText("✕")
        close_btn.setAutoRaise(True)
        close_btn.setToolTip("Κλείσιμο (ξανανοίγει από το toolbar ή το μενού Προβολή)")
        close_btn.clicked.connect(on_close)
        layout.addWidget(close_btn)
        if attr:
            setattr(self, attr, label)
        return header

    def _build_actions(self):
        self.act_open = QAction(self.icons["open"], "Άνοιγμα", self)
        self.act_open.setShortcut("Ctrl+O")
        self.act_open.triggered.connect(self.open_file)

        self.act_save = QAction(self.icons["save"], "Αποθήκευση", self)
        self.act_save.setShortcut("Ctrl+S")
        self.act_save.triggered.connect(self.save_file)

        self.act_save_as = QAction(self.icons["save_as"], "Αποθήκευση ως...", self)
        self.act_save_as.triggered.connect(self.save_file_as)

        self.act_export = QAction(self.icons["export"], "Export / Διαχωρισμός σελίδων σε PDF...", self)
        self.act_export.triggered.connect(self.export_pages)

        self.act_print = QAction(self.icons["print"], "Εκτύπωση...", self)
        self.act_print.setShortcut("Ctrl+P")
        self.act_print.triggered.connect(self.print_document)

        self.act_exit = QAction(self.icons["exit"], "Έξοδος", self)
        self.act_exit.triggered.connect(self.close)

        self.tool_group = QActionGroup(self)
        self.tool_group.setExclusive(True)

        self.act_select = QAction(self.icons["select"], "Επιλογή/Πλοήγηση", self, checkable=True)
        self.act_select.setChecked(True)
        self.act_select.triggered.connect(lambda: self.set_tool(TOOL_SELECT))
        self.tool_group.addAction(self.act_select)

        self.act_highlight = QAction(self.icons["highlight"], "Highlight", self, checkable=True)
        self.act_highlight.triggered.connect(lambda: self.set_tool(TOOL_HIGHLIGHT))
        self.tool_group.addAction(self.act_highlight)

        self.act_underline = QAction(self.icons["underline"], "Υπογράμμιση", self, checkable=True)
        self.act_underline.triggered.connect(lambda: self.set_tool(TOOL_UNDERLINE))
        self.tool_group.addAction(self.act_underline)

        self.act_pen = QAction(self.icons["pen"], "Ελεύθερο σχέδιο", self, checkable=True)
        self.act_pen.triggered.connect(lambda: self.set_tool(TOOL_PEN))
        self.tool_group.addAction(self.act_pen)

        self.act_note = QAction(self.icons["note"], "Σχόλιο", self, checkable=True)
        self.act_note.triggered.connect(lambda: self.set_tool(TOOL_NOTE))
        self.tool_group.addAction(self.act_note)

        self.act_freetext = QAction(
            self.icons["freetext"], "Πληκτρολόγηση / Συμπλήρωση φόρμας", self, checkable=True
        )
        self.act_freetext.triggered.connect(lambda: self.set_tool(TOOL_FREETEXT))
        self.tool_group.addAction(self.act_freetext)

        self.act_undo = QAction(self.icons["undo"], "Undo annotation", self)
        self.act_undo.setShortcut("Ctrl+Z")
        self.act_undo.triggered.connect(self.undo_last_annotation)

        self.act_zoom_out = QAction(self.icons["zoom_out"], "Zoom -", self)
        self.act_zoom_out.triggered.connect(lambda: self.change_zoom(-ZOOM_STEP))

        self.act_zoom_in = QAction(self.icons["zoom_in"], "Zoom +", self)
        self.act_zoom_in.triggered.connect(lambda: self.change_zoom(ZOOM_STEP))

        self.act_sidebar = QAction(self.icons["sidebar"], "Εμφάνιση/Απόκρυψη πλοήγησης", self, checkable=True)
        self.act_sidebar.setChecked(True)
        self.act_sidebar.triggered.connect(self.toggle_sidebar)

        self.act_prev_page = QAction(self.icons["prev_page"], "Προηγούμενη σελίδα", self)
        self.act_prev_page.setShortcuts(["PgUp"])
        self.act_prev_page.triggered.connect(self.go_to_previous_page)

        self.act_next_page = QAction(self.icons["next_page"], "Επόμενη σελίδα", self)
        self.act_next_page.setShortcuts(["PgDown"])
        self.act_next_page.triggered.connect(self.go_to_next_page)
        # --- διαχείριση σελίδων ---
        def page_action(key, text, slot, tip=None):
            act = QAction(self.icons[key], text, self)
            act.triggered.connect(slot)
            act.setToolTip(tip or text)
            return act

        self.act_rotate_right = page_action("rotate_right", "Περιστροφή δεξιά 90°", lambda: self.rotate_pages(90))
        self.act_rotate_left = page_action("rotate_left", "Περιστροφή αριστερά 90°", lambda: self.rotate_pages(-90))
        self.act_page_add_before = page_action("page_add", "Κενή σελίδα πριν", lambda: self.insert_blank_page(False))
        self.act_page_add_after = page_action("page_add", "Κενή σελίδα μετά", lambda: self.insert_blank_page(True))
        self.act_page_copy = page_action("page_copy", "Αντιγραφή σελίδας σε άλλη θέση...", self.duplicate_pages)
        self.act_page_move = page_action("page_move", "Μετακίνηση σε θέση...", self.move_pages_to)
        self.act_move_up = page_action("move_up", "Μετακίνηση προς τα πάνω", lambda: self.move_pages_by(-1))
        self.act_move_down = page_action("move_down", "Μετακίνηση προς τα κάτω", lambda: self.move_pages_by(1))
        self.act_page_delete = page_action("page_delete", "Διαγραφή σελίδας", self.delete_pages)
        self.act_page_import = QAction(self.icons["page_import"], "Εισαγωγή σελίδων από PDF...", self)
        self.act_page_import.triggered.connect(self.import_pages_from_pdf)
        self.act_comments = QAction(self.icons["comments"], "Εμφάνιση/Απόκρυψη καταλόγου σχολίων", self, checkable=True)
        self.act_comments.triggered.connect(self.toggle_comments_panel)
        self.act_author = QAction(self.icons["author"], "Όνομα συντάκτη σχολίων...", self)
        self.act_author.triggered.connect(lambda: self._ask_author())
        self._page_actions = [
            self.act_page_import, self.act_rotate_right, self.act_rotate_left, self.act_page_add_before, self.act_page_add_after,
            self.act_page_copy, self.act_page_move, self.act_move_up, self.act_move_down, self.act_page_delete,
        ]
        self._icon_bound = True

    _ICON_ACTIONS = {
        "act_open": "open",
        "act_save": "save",
        "act_save_as": "save_as",
        "act_export": "export",
        "act_print": "print",
        "act_exit": "exit",
        "act_select": "select",
        "act_highlight": "highlight",
        "act_underline": "underline",
        "act_pen": "pen",
        "act_note": "note",
        "act_freetext": "freetext",
        "act_undo": "undo",
        "act_zoom_out": "zoom_out",
        "act_zoom_in": "zoom_in",
        "act_sidebar": "sidebar",
        "act_prev_page": "prev_page",
        "act_next_page": "next_page",
        "act_rotate_right": "rotate_right",
        "act_rotate_left": "rotate_left",
        "act_page_add_before": "page_add",
        "act_page_add_after": "page_add",
        "act_page_copy": "page_copy",
        "act_page_move": "page_move",
        "act_move_up": "move_up",
        "act_move_down": "move_down",
        "act_page_delete": "page_delete",
        "act_comments": "comments",
        "act_page_import": "page_import",
        "act_author": "author",
    }

    def _refresh_icons_for_theme(self):
        """Αλλάζει τα εικονίδια όταν αλλάζει το θέμα (ανοιχτό <-> σκούρο)."""
        if not hasattr(self, "_icon_bound"):
            return
        dark = _palette_is_dark(self.palette())
        self.view.setBackgroundBrush(self._view_background())
        if dark == icon_theme_is_dark():
            return
        set_icon_theme(dark)
        self.icons = build_tool_icons()
        for attr, key in self._ICON_ACTIONS.items():
            action = getattr(self, attr, None)
            if action is not None:
                action.setIcon(self.icons[key])

    def changeEvent(self, event):
        if event.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange):
            self._refresh_icons_for_theme()
        super().changeEvent(event)

    def _build_toolbar(self):
        toolbar = QToolBar("Εργαλεία")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(24, 24))
        self.addToolBar(toolbar)

        toolbar.addAction(self.act_sidebar)
        toolbar.addAction(self.act_comments)
        toolbar.addSeparator()
        toolbar.addAction(self.act_open)
        toolbar.addAction(self.act_save)
        toolbar.addAction(self.act_save_as)
        toolbar.addAction(self.act_export)
        toolbar.addAction(self.act_print)
        toolbar.addSeparator()
        toolbar.addAction(self.act_select)
        toolbar.addAction(self.act_highlight)
        toolbar.addAction(self.act_underline)
        toolbar.addAction(self.act_pen)
        toolbar.addAction(self.act_note)
        toolbar.addAction(self.act_freetext)
        toolbar.addSeparator()

        toolbar.addWidget(QLabel("  Χρώμα (highlight/υπογράμμιση/σχέδιο): "))
        self.color_combo = QComboBox()
        for name, rgb in COLORS.items():
            pixmap = QPixmap(16, 16)
            pixmap.fill(qcolor_from_rgb01(rgb))
            self.color_combo.addItem(QIcon(pixmap), name, rgb)
        toolbar.addWidget(self.color_combo)

        toolbar.addSeparator()
        toolbar.addAction(self.act_undo)
        toolbar.addSeparator()
        toolbar.addAction(self.act_zoom_out)
        toolbar.addAction(self.act_zoom_in)
        toolbar.addSeparator()

        toolbar.addWidget(QLabel("  Σελίδα: "))
        toolbar.addAction(self.act_prev_page)
        self.page_edit = QLineEdit()
        self.page_edit.setFixedWidth(45)
        self.page_edit.setAlignment(Qt.AlignCenter)
        self.page_edit.setValidator(QIntValidator(1, 99999))
        self.page_edit.returnPressed.connect(self.jump_to_page_edit)
        toolbar.addWidget(self.page_edit)

        self.page_total_label = QLabel(" / 0  ")
        toolbar.addWidget(self.page_total_label)
        toolbar.addAction(self.act_next_page)

        for act in (self.act_rotate_left, self.act_rotate_right, self.act_page_add_after,
                    self.act_page_import, self.act_page_copy, self.act_page_delete):
            self.sidebar_toolbar.addAction(act)

    def _build_menu(self):
        menubar = self.menuBar()

        file_menu = menubar.addMenu("&Αρχείο")
        file_menu.addAction(self.act_open)
        file_menu.addAction(self.act_save)
        file_menu.addAction(self.act_save_as)
        file_menu.addAction(self.act_page_import)
        file_menu.addAction(self.act_export)
        file_menu.addAction(self.act_print)
        file_menu.addSeparator()
        file_menu.addAction(self.act_exit)

        edit_menu = menubar.addMenu("&Επεξεργασία")
        edit_menu.addAction(self.act_author)
        edit_menu.addAction(self.act_undo)

        pages_menu = menubar.addMenu("&Σελίδες")
        pages_menu.addAction(self.act_rotate_right)
        pages_menu.addAction(self.act_rotate_left)
        pages_menu.addSeparator()
        pages_menu.addAction(self.act_page_add_before)
        pages_menu.addAction(self.act_page_add_after)
        pages_menu.addAction(self.act_page_copy)
        pages_menu.addAction(self.act_page_import)
        pages_menu.addSeparator()
        pages_menu.addAction(self.act_move_up)
        pages_menu.addAction(self.act_move_down)
        pages_menu.addAction(self.act_page_move)
        pages_menu.addSeparator()
        pages_menu.addAction(self.act_page_delete)

        tools_menu = menubar.addMenu("Ερ&γαλεία")
        tools_menu.addAction(self.act_select)
        tools_menu.addAction(self.act_highlight)
        tools_menu.addAction(self.act_underline)
        tools_menu.addAction(self.act_pen)
        tools_menu.addAction(self.act_note)
        tools_menu.addAction(self.act_freetext)

        view_menu = menubar.addMenu("&Προβολή")
        view_menu.addAction(self.act_sidebar)
        view_menu.addAction(self.act_comments)
        view_menu.addAction(self.act_zoom_in)
        view_menu.addAction(self.act_zoom_out)
        view_menu.addSeparator()
        view_menu.addAction(self.act_prev_page)
        view_menu.addAction(self.act_next_page)

    def current_color_rgb(self):
        idx = self.color_combo.currentIndex()
        if idx < 0:
            return (1.0, 0.92, 0.15)
        return self.color_combo.itemData(idx)

    def set_tool(self, tool):
        self.finish_inline_edit()
        self.current_tool = tool
        if tool == TOOL_SELECT:
            self.view.setDragMode(QGraphicsView.ScrollHandDrag)
        else:
            self.view.setDragMode(QGraphicsView.NoDrag)
            self.clear_selection()

    @staticmethod
    def _to_bool(value, default):
        if value is None or value == "":
            return default
        return str(value).lower() in ("true", "1", "yes")

    def _after_panel_toggle(self):
        # το πλάτος της προβολής άλλαξε: ξανατοποθέτηση και φόρτωση σελίδων που φαίνονται
        def update():
            if self.doc is not None:
                self._update_visible_pages(update_indicator=False)
            self._reposition_inline()
        QTimer.singleShot(0, update)

    def _set_sidebar_visible(self, visible):
        self.sidebar.setVisible(visible)
        self.act_sidebar.setChecked(visible)
        self._settings().setValue("show_pages_panel", bool(visible))
        self._after_panel_toggle()

    def toggle_sidebar(self, checked):
        self._set_sidebar_visible(checked)

    def _restore_panel_state(self):
        """Ανακτά ποιες πλευρικές μπάρες ήταν ανοιχτές την τελευταία φορά."""
        settings = self._settings()
        pages = self._to_bool(settings.value("show_pages_panel"), True)
        self.sidebar.setVisible(pages)
        self.act_sidebar.setChecked(pages)
        stored = settings.value("show_comments_panel")
        if stored is not None and stored != "":
            comments = self._to_bool(stored, False)
            self._comments_user_hidden = not comments
            self.comments_panel.setVisible(comments)
            self.act_comments.setChecked(comments)

    # ------------------------------------------------------------------
    # Άνοιγμα / αποθήκευση αρχείου
    # ------------------------------------------------------------------
    def _prompt_save_if_modified(self):
        self.finish_inline_edit()
        """Αν υπάρχουν μη αποθηκευμένες αλλαγές, ρωτάει τον χρήστη αν θέλει να τις
        αποθηκεύσει πριν προχωρήσουμε (άνοιγμα άλλου αρχείου ή κλείσιμο εφαρμογής).
        Επιστρέφει True αν μπορούμε να προχωρήσουμε, False αν ο χρήστης ακύρωσε."""
        if self.doc is None or not self._modified:
            return True

        name = os.path.basename(self.file_path) if self.file_path else "το τρέχον αρχείο"
        reply = QMessageBox.question(
            self,
            "Μη αποθηκευμένες αλλαγές",
            f'Το αρχείο "{name}" έχει μη αποθηκευμένες αλλαγές.\nΘέλεις να τις αποθηκεύσεις;',
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if reply == QMessageBox.Cancel:
            return False
        if reply == QMessageBox.Save:
            if self.file_path:
                self.save_file()
            else:
                self.save_file_as()
            if self._modified:
                # Η αποθήκευση απέτυχε ή ακυρώθηκε (π.χ. ακύρωσε το "Αποθήκευση ως")
                return False
        return True

    def open_file(self):
        if not self._prompt_save_if_modified():
            return

        path, _ = QFileDialog.getOpenFileName(self, "Άνοιγμα PDF", "", "PDF Files (*.pdf)")
        if not path:
            return
        self.load_pdf(path)

    def open_path(self, path):
        """Άνοιγμα αρχείου από γνωστή διαδρομή (π.χ. 'Άνοιγμα με...' των Windows ή
        drag & drop), με ερώτηση αποθήκευσης αν υπάρχουν μη αποθηκευμένες αλλαγές."""
        if not path or not os.path.isfile(path):
            return
        if not self._prompt_save_if_modified():
            return
        self.load_pdf(path)

    def load_pdf(self, path):
        try:
            doc = fitz.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Σφάλμα", f"Δεν ήταν δυνατό το άνοιγμα του αρχείου:\n{exc}")
            return

        self.finish_inline_edit()
        self._close_note_popup()  # αποθηκεύει σε τυχόν ανοιχτό post-it, πριν αλλάξει το έγγραφο
        if self.doc is not None:
            try:
                self.doc.close()
            except Exception:
                pass

        self.doc = doc
        self.file_path = os.path.abspath(path)
        self.current_page_index = 0
        self._undo_stack.clear()
        self._annot_meta.clear()
        self.selected_annot_ref = None
        self._modified = False
        self.visible_page_index = 0
        self._layout_dirty = True
        self._populate_thumbnails()
        self.render_page(0, navigate=True)
        self._refresh_comments_list()
        self.setWindowTitle(f"{APP_NAME} - {os.path.basename(path)}")
        self._update_actions_enabled()
        self.view.setFocus()

    def _make_thumbnail_pixmap(self, page):
        rect = page.rect
        if rect.width <= 0:
            return QPixmap(THUMB_WIDTH, int(THUMB_WIDTH * 1.35))
        dpr = self._device_pixel_ratio()
        zoom = (THUMB_WIDTH / rect.width) * dpr
        matrix = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        pixmap = QPixmap.fromImage(img)
        pixmap.setDevicePixelRatio(dpr)
        return pixmap

    def _populate_thumbnails(self, select_row=0, select_rows=None, emit_signal=True):
        self.page_list.blockSignals(True)
        self.page_list.clear()
        for i in range(self.doc.page_count):
            page = self.doc[i]
            pixmap = self._make_thumbnail_pixmap(page)
            item = QListWidgetItem(QIcon(pixmap), f"{i + 1}")
            item.setTextAlignment(Qt.AlignHCenter)
            item.setData(Qt.UserRole, i)  # τρέχων δείκτης σελίδας (για αναδιάταξη με drag & drop)
            item.setFlags(item.flags() & ~Qt.ItemIsDropEnabled)  # drop μόνο ανάμεσα στα στοιχεία
            self.page_list.addItem(item)
        self.page_list.blockSignals(not emit_signal)
        self.page_list.setCurrentRow(max(0, min(select_row, self.doc.page_count - 1)))
        self.page_list.blockSignals(True)
        for row in select_rows or []:
            if 0 <= row < self.page_list.count():
                self.page_list.item(row).setSelected(True)
        self.page_list.blockSignals(False)

    def _refresh_thumbnail(self, index):
        if self.doc is None or index >= self.page_list.count():
            return
        page = self.doc[index]
        pixmap = self._make_thumbnail_pixmap(page)
        item = self.page_list.item(index)
        if item is not None:
            item.setIcon(QIcon(pixmap))

    # ------------------------------------------------------------------
    # Διαχείριση σελίδων: περιστροφή, κενές σελίδες, αντιγραφή, μετακίνηση, διαγραφή
    # ------------------------------------------------------------------
    def _selected_pages(self):
        """Οι επιλεγμένες σελίδες (από τα thumbnails)· αν δεν υπάρχει, η τρέχουσα."""
        rows = sorted({idx.row() for idx in self.page_list.selectedIndexes()})
        if not rows and self.doc is not None:
            rows = [self.current_page_index]
        return rows

    def _page_op_begin(self):
        self.finish_inline_edit()
        self.clear_selection()

    def _remap_pages(self, mapping):
        """Ενημερώνει το undo μετά από αλλαγή της διάταξης. mapping: παλιός δείκτης -> νέος
        (οι σελίδες που διαγράφηκαν λείπουν και τα annotations τους φεύγουν από το undo)."""
        self._undo_stack[:] = [(mapping[pg], xr) for (pg, xr) in self._undo_stack if pg in mapping]

    def _finish_page_change(self, new_current, select_rows=None):
        self._mark_modified()
        self.current_page_index = max(0, min(new_current, self.doc.page_count - 1))
        self._populate_thumbnails(
            select_row=self.current_page_index, select_rows=select_rows, emit_signal=False
        )
        self._layout_dirty = True  # άλλαξε η διάταξη/μέγεθος των σελίδων
        self.render_page(self.current_page_index, navigate=True)
        self._refresh_comments_list()
        self._update_actions_enabled()

    def rotate_pages(self, delta):
        if self.doc is None:
            return
        self._page_op_begin()
        rows = self._selected_pages()
        for row in rows:
            page = self.doc[row]
            page.set_rotation((page.rotation + delta) % 360)
        self._finish_page_change(self.current_page_index, select_rows=rows)

    def insert_blank_page(self, after=True):
        """Κενή σελίδα (ίδιου μεγέθους με την επιλεγμένη) πριν ή μετά την επιλογή."""
        if self.doc is None:
            return
        self._page_op_begin()
        rows = self._selected_pages()
        ref_row = rows[-1] if after else rows[0]
        ref = self.doc[ref_row]
        width, height = ref.rect.width, ref.rect.height
        n = self.doc.page_count
        at = ref_row + 1 if after else ref_row
        self.doc.new_page(at if at < n else -1, width=width, height=height)
        self._remap_pages({i: (i if i < at else i + 1) for i in range(n)})
        self._finish_page_change(at, select_rows=[at])

    def _fullcopy_page(self, src_index, to):
        """Ανεξάρτητο αντίγραφο σελίδας (με τα annotations της, και τα μεταδεδομένα τους
        ώστε τα κείμενα να παραμένουν επεξεργάσιμα). to=-1 -> στο τέλος."""
        doc = self.doc
        src_page = doc[src_index]
        src_xrefs = [a.xref for a in src_page.annots()]
        doc.fullcopy_page(src_index, to)
        new_index = doc.page_count - 1 if to == -1 else to
        new_page = doc[new_index]
        new_xrefs = [a.xref for a in new_page.annots()]
        for old_x, new_x in zip(src_xrefs, new_xrefs):
            meta = self._annot_meta.get(old_x)
            if meta:
                self._annot_meta[new_x] = {**meta, "fmt": dict(meta["fmt"])}

    @staticmethod
    def _contiguous_runs(pages):
        """[1,2,3,7,8,10] -> [(1,3),(7,8),(10,10)]"""
        runs = []
        for p in pages:
            if runs and p == runs[-1][1] + 1:
                runs[-1][1] = p
            else:
                runs.append([p, p])
        return [(a, b) for a, b in runs]

    def import_pages_from_pdf(self):
        """Προσθέτει σελίδες από άλλο PDF στο τρέχον έγγραφο."""
        if self.doc is None:
            return
        self.finish_inline_edit()
        start_dir = os.path.dirname(self.file_path) if self.file_path else ""
        path, _ = QFileDialog.getOpenFileName(
            self, "Επιλογή PDF για εισαγωγή σελίδων", start_dir, "PDF Files (*.pdf)"
        )
        if not path:
            return
        try:
            if self.file_path and os.path.abspath(path) == os.path.abspath(self.file_path):
                src = fitz.open("pdf", self.doc.tobytes())  # το ίδιο αρχείο: με τις τρέχουσες αλλαγές
            else:
                src = fitz.open(path)
            if src.needs_pass:
                ok = False
                for _ in range(3):
                    pwd, accepted = QInputDialog.getText(
                        self, "Κωδικός PDF",
                        f'Το αρχείο "{os.path.basename(path)}" προστατεύεται με κωδικό.\nΠληκτρολόγησε τον κωδικό:',
                        QLineEdit.Password,
                    )
                    if not accepted:
                        src.close()
                        return
                    if src.authenticate(pwd):
                        ok = True
                        break
                if not ok:
                    src.close()
                    QMessageBox.warning(self, "Εισαγωγή σελίδων", "Λάθος κωδικός.")
                    return
        except Exception as exc:
            QMessageBox.critical(self, "Σφάλμα", f"Δεν ήταν δυνατό το άνοιγμα του αρχείου:\n{exc}")
            return
        if src.page_count == 0:
            src.close()
            QMessageBox.warning(self, "Εισαγωγή σελίδων", "Το αρχείο δεν έχει σελίδες.")
            return

        dialog = ImportPagesDialog(self, src, os.path.basename(path), self.doc.page_count, self.visible_page_index)
        if dialog.exec() != QDialog.Accepted:
            src.close()
            return
        pages = dialog.selected_pages()
        at = dialog.insert_at()
        if not pages:
            src.close()
            return

        self._page_op_begin()
        n = self.doc.page_count
        try:
            pos = at
            for start, end in self._contiguous_runs(pages):
                start_at = pos if pos < self.doc.page_count else -1
                self.doc.insert_pdf(src, from_page=start, to_page=end, start_at=start_at)
                pos += end - start + 1
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα", f"Αποτυχία εισαγωγής σελίδων:\n{exc}")
        finally:
            src.close()
        count = self.doc.page_count - n
        if count <= 0:
            return
        self._remap_pages({i: (i if i < at else i + count) for i in range(n)})
        self._finish_page_change(at, select_rows=list(range(at, at + count)))
        self.statusBar().showMessage(f"Προστέθηκαν {count} σελίδες.", 5000)

    def duplicate_pages(self):
        if self.doc is None:
            return
        self.finish_inline_edit()
        rows = self._selected_pages()
        n = self.doc.page_count
        what = "της σελίδας" if len(rows) == 1 else f"των {len(rows)} σελίδων"
        pos, ok = QInputDialog.getInt(
            self,
            "Αντιγραφή σελίδας",
            f"Σε ποια θέση να μπουν τα αντίγραφα {what};\n(1 = στην αρχή, {n + 1} = στο τέλος)",
            min(rows[-1] + 2, n + 1),
            1,
            n + 1,
        )
        if not ok:
            return
        self._page_op_begin()
        insert_at = pos - 1
        try:
            for k, src in enumerate(rows):
                current_src = src + (k if insert_at <= src else 0)
                to = insert_at + k
                self._fullcopy_page(current_src, to if to < self.doc.page_count else -1)
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα", f"Αποτυχία αντιγραφής σελίδας:\n{exc}")
        count = self.doc.page_count - n
        self._remap_pages({i: (i if i < insert_at else i + count) for i in range(n)})
        self._finish_page_change(insert_at, select_rows=list(range(insert_at, insert_at + count)))

    def delete_pages(self):
        if self.doc is None:
            return
        self.finish_inline_edit()
        rows = self._selected_pages()
        n = self.doc.page_count
        if len(rows) >= n:
            QMessageBox.warning(self, "Διαγραφή σελίδων", "Το έγγραφο πρέπει να έχει τουλάχιστον μία σελίδα.")
            return
        if len(rows) == 1:
            question = f"Να διαγραφεί η σελίδα {rows[0] + 1};"
        else:
            question = f"Να διαγραφούν οι {len(rows)} επιλεγμένες σελίδες;"
        reply = QMessageBox.question(
            self, "Διαγραφή σελίδων", question + "\n(Οι αλλαγές αποθηκεύονται μόνο όταν πατήσεις Αποθήκευση.)",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self._page_op_begin()
        keep = [i for i in range(n) if i not in rows]
        self.doc.select(keep)
        self._remap_pages({old: new for new, old in enumerate(keep)})
        self._finish_page_change(min(rows[0], len(keep) - 1))

    def _apply_order(self, order, selected_old):
        """order: νέα σειρά ως λίστα παλιών δεικτών (όπως το Document.select)."""
        self._page_op_begin()
        if order == list(range(len(order))):
            return
        old_current = self.current_page_index
        self.doc.select(order)
        mapping = {old: new for new, old in enumerate(order)}
        self._remap_pages(mapping)
        self._finish_page_change(
            mapping.get(old_current, 0), select_rows=[mapping[o] for o in selected_old if o in mapping]
        )

    def move_pages_to(self):
        if self.doc is None:
            return
        self.finish_inline_edit()
        rows = self._selected_pages()
        n = self.doc.page_count
        max_pos = n - len(rows) + 1
        if max_pos <= 1:
            return
        pos, ok = QInputDialog.getInt(
            self, "Μετακίνηση σελίδας",
            f"Νέα θέση {'της σελίδας' if len(rows) == 1 else 'της πρώτης από τις επιλεγμένες σελίδες'} (1–{max_pos}):",
            min(rows[0] + 1, max_pos), 1, max_pos,
        )
        if not ok:
            return
        remaining = [i for i in range(n) if i not in rows]
        self._apply_order(remaining[: pos - 1] + rows + remaining[pos - 1:], rows)

    def move_pages_by(self, delta):
        if self.doc is None:
            return
        self.finish_inline_edit()
        rows = self._selected_pages()
        n = self.doc.page_count
        remaining = [i for i in range(n) if i not in rows]
        before = sum(1 for i in remaining if i < rows[0])
        target = max(0, min(len(remaining), before + delta))
        self._apply_order(remaining[:target] + rows + remaining[target:], rows)

    def _on_thumbs_moved(self, *args):
        # το Qt μετακίνησε τα thumbnails (drag & drop)· εφαρμόζουμε την ίδια σειρά στο PDF
        QTimer.singleShot(0, self._commit_thumb_order)

    def _commit_thumb_order(self):
        if self.doc is None:
            return
        n = self.page_list.count()
        order = [self.page_list.item(r).data(Qt.UserRole) for r in range(n)]
        if order == list(range(n)):
            return
        if sorted(order) != list(range(self.doc.page_count)):
            self._populate_thumbnails(select_row=self.current_page_index, emit_signal=False)
            return
        selected_old = [order[r] for r in range(n) if self.page_list.item(r).isSelected()]
        self._apply_order(order, selected_old or [self.current_page_index])

    def _show_page_menu(self, pos):
        if self.doc is None:
            return
        item = self.page_list.itemAt(pos)
        if item is not None and not item.isSelected():
            self.page_list.clearSelection()
            self.page_list.setCurrentItem(item)
        menu = QMenu(self)
        for act in (
            self.act_rotate_right, self.act_rotate_left, None,
            self.act_page_add_before, self.act_page_add_after, self.act_page_copy, self.act_page_import, None,
            self.act_move_up, self.act_move_down, self.act_page_move, None,
            self.act_page_delete,
        ):
            if act is None:
                menu.addSeparator()
            else:
                menu.addAction(act)
        menu.exec(self.page_list.viewport().mapToGlobal(pos))

    def _update_actions_enabled(self):
        has_doc = self.doc is not None
        self.act_save.setEnabled(has_doc)
        self.act_save_as.setEnabled(has_doc)
        self.act_export.setEnabled(has_doc)
        self.act_print.setEnabled(has_doc)
        self.act_comments.setEnabled(has_doc)
        for act in getattr(self, "_page_actions", []):
            act.setEnabled(has_doc)

    def save_file(self):
        self.finish_inline_edit()
        if self.doc is None:
            return
        try:
            if self.file_path:
                tmp_path = self.file_path + ".tmp_save.pdf"
                self.doc.save(tmp_path, garbage=4, deflate=True)
                self.doc.close()
                os.replace(tmp_path, self.file_path)
                self.doc = fitz.open(self.file_path)
                self.render_page(self.current_page_index)
                self._modified = False
                self.statusBar().showMessage("Αποθηκεύτηκε.", 3000)
        except Exception as exc:
            QMessageBox.critical(self, "Σφάλμα", f"Αποτυχία αποθήκευσης:\n{exc}")

    def save_file_as(self):
        self.finish_inline_edit()
        if self.doc is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Αποθήκευση ως", "", "PDF Files (*.pdf)")
        if not path:
            return
        try:
            self.doc.save(path, garbage=4, deflate=True)
            self.file_path = path
            self._modified = False
            self.setWindowTitle(f"{APP_NAME} - {os.path.basename(path)}")
            self.statusBar().showMessage("Αποθηκεύτηκε.", 3000)
        except Exception as exc:
            QMessageBox.critical(self, "Σφάλμα", f"Αποτυχία αποθήκευσης:\n{exc}")

    # ------------------------------------------------------------------
    # Export σελίδων σε μονά PDF
    # ------------------------------------------------------------------
    def export_pages(self):
        self.finish_inline_edit()
        if self.doc is None:
            return

        count = self.doc.page_count
        pages_per_file, ok = QInputDialog.getInt(
            self,
            "Διαχωρισμός σε PDF",
            "Πόσες σελίδες να έχει κάθε αρχείο;\n(π.χ. 1 = μονές σελίδες, 2 = ανά δύο, κ.λπ.)",
            1,  # προεπιλογή
            1,  # ελάχιστο
            count,  # μέγιστο
            1,
        )
        if not ok:
            return

        out_dir = QFileDialog.getExistingDirectory(self, "Επιλογή φακέλου εξαγωγής")
        if not out_dir:
            return

        base_name = "document"
        if self.file_path:
            base_name = os.path.splitext(os.path.basename(self.file_path))[0]

        try:
            chunk_starts = list(range(0, count, pages_per_file))
            for start in chunk_starts:
                end = min(start + pages_per_file - 1, count - 1)
                single = fitz.open()
                single.insert_pdf(self.doc, from_page=start, to_page=end)
                if pages_per_file == 1:
                    out_name = f"{base_name}_page_{str(start + 1).zfill(len(str(count)))}.pdf"
                elif start == end:
                    out_name = f"{base_name}_page_{start + 1}.pdf"
                else:
                    out_name = f"{base_name}_pages_{start + 1}-{end + 1}.pdf"
                out_path = os.path.join(out_dir, out_name)
                single.save(out_path)
                single.close()
            QMessageBox.information(
                self,
                "Ολοκληρώθηκε",
                f"Εξήχθησαν {len(chunk_starts)} αρχεία (ανά {pages_per_file} σελίδα/ες) στον φάκελο:\n{out_dir}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Σφάλμα", f"Αποτυχία εξαγωγής:\n{exc}")

    # ------------------------------------------------------------------
    # Εκτύπωση
    # ------------------------------------------------------------------
    def print_document(self):
        self.finish_inline_edit()
        if self.doc is None:
            return

        printer = QPrinter(QPrinter.HighResolution)
        printer.setDocName(os.path.basename(self.file_path) if self.file_path else "document")

        dialog = QPrintDialog(printer, self)
        dialog.setMinMax(1, self.doc.page_count)
        dialog.setOption(QPrintDialog.PrintPageRange, True)
        if dialog.exec() != QPrintDialog.Accepted:
            return

        if printer.printRange() == QPrinter.PageRange:
            first_page = max(0, printer.fromPage() - 1)
            last_page = min(self.doc.page_count - 1, printer.toPage() - 1)
        else:
            first_page = 0
            last_page = self.doc.page_count - 1

        if first_page > last_page:
            first_page, last_page = 0, self.doc.page_count - 1

        painter = None
        try:
            painter = QPainter()
            if not painter.begin(printer):
                raise RuntimeError("Δεν ήταν δυνατή η έναρξη της εκτύπωσης.")

            dpi = printer.resolution() or 300
            zoom = dpi / 72.0
            matrix = fitz.Matrix(zoom, zoom)

            first_iteration = True
            for i in range(first_page, last_page + 1):
                page = self.doc[i]
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()

                if not first_iteration:
                    if not printer.newPage():
                        raise RuntimeError("Αποτυχία δημιουργίας νέας σελίδας εκτύπωσης.")
                first_iteration = False

                target_rect = painter.viewport()
                img_size = img.size()
                img_size.scale(target_rect.size(), Qt.KeepAspectRatio)
                painter.save()
                painter.setViewport(target_rect.x(), target_rect.y(), img_size.width(), img_size.height())
                painter.setWindow(img.rect())
                painter.drawImage(0, 0, img)
                painter.restore()

            painter.end()
            self.statusBar().showMessage("Η εκτύπωση στάλθηκε στον εκτυπωτή.", 4000)
        except Exception as exc:
            if painter is not None and painter.isActive():
                painter.end()
            QMessageBox.critical(self, "Σφάλμα εκτύπωσης", str(exc))

    # ------------------------------------------------------------------
    # Πλοήγηση / rendering
    # ------------------------------------------------------------------
    def go_to_page(self, row):
        self.finish_inline_edit()
        if row < 0 or self.doc is None:
            return
        self.scroll_to_page(row)

    def go_to_previous_page(self):
        self.finish_inline_edit()
        if self.doc is None:
            return
        self.scroll_to_page(self.visible_page_index - 1)

    def go_to_next_page(self):
        self.finish_inline_edit()
        if self.doc is None:
            return
        self.scroll_to_page(self.visible_page_index + 1)

    def jump_to_page_edit(self):
        self.finish_inline_edit()
        if self.doc is None:
            return
        text = self.page_edit.text().strip()
        if not text:
            return
        try:
            num = int(text)
        except ValueError:
            return
        self.scroll_to_page(num - 1)

    def _device_pixel_ratio(self):
        """Ο λόγος κλιμάκωσης της οθόνης (π.χ. 1.25/1.5/2.0 σε Windows με DPI scaling).
        Χωρίς αυτό, η σελίδα renders σε χαμηλότερη ανάλυση απ' όσο εμφανίζεται στην
        οθόνη και φαίνεται θολή/πιξελαρισμένη σε οθόνες με scaling."""
        try:
            ratio = self.view.devicePixelRatioF()
        except Exception:
            ratio = 1.0
        return max(1.0, ratio or 1.0)

    # ------------------------------------------------------------------
    # Συνεχόμενη προβολή: όλες οι σελίδες τη μία κάτω από την άλλη
    # ------------------------------------------------------------------
    def page_origin(self, i):
        """Η πάνω-αριστερή γωνία της σελίδας i στη σκηνή (σε pixel)."""
        if 0 <= i < len(self._page_top):
            return QPointF(self._page_x[i], self._page_top[i])
        return QPointF(0, 0)

    def page_at_scene_y(self, y):
        """Ο δείκτης της σελίδας που περιέχει (ή είναι πιο κοντά) στο y της σκηνής."""
        n = len(self._page_top)
        if n == 0:
            return 0
        return max(0, min(bisect.bisect_right(self._page_top, y) - 1, n - 1))

    def activate_page_at(self, scene_pos):
        """Κάνει 'ενεργή' τη σελίδα κάτω από το σημείο (για τα annotations)."""
        if self.doc is None or not self._page_top:
            return
        self.current_page_index = self.page_at_scene_y(scene_pos.y())

    def _view_background(self):
        return QColor(58, 58, 60) if _palette_is_dark(self.palette()) else QColor(150, 150, 150)

    def _rebuild_layout(self):
        """Χτίζει τη σκηνή: κενό πλαίσιο για κάθε σελίδα, στη σωστή θέση."""
        scene = self.view.scene()
        scene.clear()
        self.view.selection_overlay = None
        self.view.selection_handles = []
        self.view.note_connector_items = []
        self._page_bg = {}
        self._page_items = {}
        self._page_x, self._page_top, self._page_w, self._page_h = [], [], [], []
        self.view.setBackgroundBrush(self._view_background())
        if self.doc is None or self.doc.page_count == 0:
            scene.setSceneRect(QRectF(0, 0, 1, 1))
            self._layout_dirty = False
            return
        zoom = self.zoom
        sizes = []
        for i in range(self.doc.page_count):
            r = self.doc[i].rect
            sizes.append((r.width * zoom, r.height * zoom))
        max_w = max(w for w, _ in sizes)
        y = PAGE_MARGIN_Y
        border = QPen(QColor(90, 90, 90), 1)
        for i, (w, h) in enumerate(sizes):
            x = PAGE_MARGIN_X + (max_w - w) / 2
            self._page_x.append(x)
            self._page_top.append(y)
            self._page_w.append(w)
            self._page_h.append(h)
            bg = scene.addRect(QRectF(x, y, w, h), border, QColor("white"))
            bg.setZValue(0)
            self._page_bg[i] = bg
            y += h + PAGE_GAP
        scene.setSceneRect(QRectF(0, 0, max_w + 2 * PAGE_MARGIN_X, y - PAGE_GAP + PAGE_MARGIN_Y))
        self._layout_dirty = False
        self._update_visible_pages(update_indicator=False)
        self._update_selection_overlay()

    def _ensure_layout(self):
        if self._layout_dirty:
            self._rebuild_layout()

    def _render_page_item(self, i):
        """(Ξανα)ζωγραφίζει την εικόνα της σελίδας i μέσα στη σκηνή."""
        if self.doc is None or not (0 <= i < len(self._page_top)):
            return
        page = self.doc[i]
        dpr = self._device_pixel_ratio()
        matrix = fitz.Matrix(self.zoom * dpr, self.zoom * dpr)
        pix = page.get_pixmap(matrix=matrix, alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        pixmap = QPixmap.fromImage(img)
        pixmap.setDevicePixelRatio(dpr)
        scene = self.view.scene()
        old = self._page_items.pop(i, None)
        if old is not None:
            try:
                scene.removeItem(old)
            except Exception:
                pass
        item = scene.addPixmap(pixmap)
        item.setPos(self._page_x[i], self._page_top[i])
        item.setZValue(1)
        self._page_items[i] = item

    def _update_visible_pages(self, update_indicator=True):
        """Ζωγραφίζει μόνο τις σελίδες που φαίνονται (και λίγες γύρω τους) και
        ενημερώνει τον δείκτη σελίδας. Οι μακρινές σελίδες ελευθερώνουν μνήμη."""
        if self.doc is None or not self._page_top:
            return
        viewport_h = max(1, self.view.viewport().height())
        top = self.view.mapToScene(QPoint(0, 0)).y()
        bottom = self.view.mapToScene(QPoint(0, viewport_h)).y()
        first = self.page_at_scene_y(top - viewport_h)
        last = self.page_at_scene_y(bottom + viewport_h)
        for i in range(first, last + 1):
            if i not in self._page_items:
                self._render_page_item(i)
        far_lo, far_hi = top - 4 * viewport_h, bottom + 4 * viewport_h
        scene = self.view.scene()
        for i in list(self._page_items):
            if self._page_top[i] + self._page_h[i] < far_lo or self._page_top[i] > far_hi:
                try:
                    scene.removeItem(self._page_items[i])
                except Exception:
                    pass
                del self._page_items[i]
        if update_indicator and not self._programmatic_scroll:
            best, best_overlap = self.visible_page_index, -1.0
            for i in range(self.page_at_scene_y(top), self.page_at_scene_y(bottom) + 1):
                overlap = min(bottom, self._page_top[i] + self._page_h[i]) - max(top, self._page_top[i])
                if overlap > best_overlap:
                    best, best_overlap = i, overlap
            if best != self.visible_page_index:
                self.visible_page_index = best
                self._sync_page_indicator(best)

    def _sync_page_indicator(self, index):
        """Ενημερώνει τον δείκτη 'Σελίδα x / y' και τα thumbnails."""
        if self.doc is None:
            return
        self.page_edit.setText(str(index + 1))
        self.page_total_label.setText(f" / {self.doc.page_count}  ")
        if self.page_list.currentRow() != index:
            self.page_list.blockSignals(True)
            self.page_list.setCurrentRow(index)
            self.page_list.blockSignals(False)
        self.statusBar().showMessage(f"Σελίδα {index + 1} / {self.doc.page_count}   Zoom: {int(self.zoom * 100)}%")

    def _on_scrolled(self, *_):
        if self._programmatic_scroll:
            return
        self._update_visible_pages(update_indicator=True)
        self._reposition_inline()

    def scroll_to_page(self, index):
        """Μετακινεί την προβολή στην αρχή της σελίδας και την κάνει τρέχουσα."""
        if self.doc is None:
            return
        self._ensure_layout()
        index = max(0, min(index, self.doc.page_count - 1))
        self.current_page_index = index
        self.visible_page_index = index
        self._programmatic_scroll = True
        try:
            self.view.verticalScrollBar().setValue(int(self._page_top[index]) - 8)
        finally:
            self._programmatic_scroll = False
        self._update_visible_pages(update_indicator=False)
        self._sync_page_indicator(index)
        self._reposition_inline()

    def render_page(self, index, navigate=False):
        """Ανανεώνει την εικόνα της σελίδας index (αν είναι ζωγραφισμένη) και τα overlays.
        navigate=True -> μεταφέρει επιπλέον την προβολή στη σελίδα."""
        if self.doc is None:
            return
        self._ensure_layout()
        index = max(0, min(index, self.doc.page_count - 1))
        if navigate:
            self.scroll_to_page(index)
        if index in self._page_items:
            self._render_page_item(index)
        self._update_selection_overlay()

    def change_zoom(self, delta):
        self.finish_inline_edit()
        if self.doc is None:
            return
        self._ensure_layout()
        # κρατάμε τη θέση ανάγνωσης: σελίδα + απόσταση μέσα στη σελίδα (σε pt)
        page = self.visible_page_index
        scroll_top = self.view.mapToScene(QPoint(0, 0)).y()
        offset_pt = (scroll_top - self._page_top[page]) / self.zoom
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom + delta))
        self._layout_dirty = True
        self._ensure_layout()
        self._programmatic_scroll = True
        try:
            self.view.verticalScrollBar().setValue(int(self._page_top[page] + offset_pt * self.zoom))
        finally:
            self._programmatic_scroll = False
        self._update_visible_pages(update_indicator=False)
        self._sync_page_indicator(page)
        self._reposition_inline()

    def select_annotation(self, page_index, xref):
        self.current_page_index = page_index
        self.selected_annot_ref = (page_index, xref)
        self._update_selection_overlay()

    def clear_selection(self):
        if self.selected_annot_ref is not None:
            self.selected_annot_ref = None
            self._update_selection_overlay()

    def _update_selection_overlay(self):
        target = self._draw_selection_overlay()
        self._sync_note_popup(target)

    def _draw_selection_overlay(self):
        """(Ξανα)ζωγραφίζει το μόνιμο διακεκομμένο πλαίσιο και τις λαβές αλλαγής
        μεγέθους γύρω από το επιλεγμένο annotation, αν υπάρχει και βρίσκεται στην
        τρέχουσα σελίδα. Επιστρέφει (page, annot) αν το επιλεγμένο είναι σχόλιο
        (εικονίδιο σημείωσης), ώστε να εμφανιστεί το post-it του."""
        if self.view.selection_overlay is not None:
            try:
                self.view.scene().removeItem(self.view.selection_overlay)
            except Exception:
                pass
            self.view.selection_overlay = None

        for handle_item in self.view.selection_handles:
            try:
                self.view.scene().removeItem(handle_item)
            except Exception:
                pass
        self.view.selection_handles = []

        if self.selected_annot_ref is None or self.doc is None:
            return None

        page_index, xref = self.selected_annot_ref
        if not (0 <= page_index < len(self._page_top)):
            return None

        page = self.doc[page_index]
        annot = None
        try:
            for a in page.annots():
                if a.xref == xref:
                    annot = a
                    break
        except Exception:
            annot = None

        if annot is None:
            self.selected_annot_ref = None
            return None

        rect = annot.rect
        zoom = self.zoom
        origin = self.page_origin(page_index)
        ox, oy = origin.x(), origin.y()
        scene_rect = QRectF(ox + rect.x0 * zoom, oy + rect.y0 * zoom, rect.width * zoom, rect.height * zoom)
        item = self.view.scene().addRect(scene_rect, QPen(QColor("#1565C0"), 1.5, Qt.DashLine), Qt.NoBrush)
        item.setZValue(999)
        self.view.selection_overlay = item

        if annot.type[0] == fitz.PDF_ANNOT_TEXT:
            return page, annot, page_index  # σχόλιο: χωρίς λαβές αλλαγής μεγέθους

        hs = HANDLE_SIZE
        corners = [
            (ox + rect.x0 * zoom, oy + rect.y0 * zoom),
            (ox + rect.x1 * zoom, oy + rect.y0 * zoom),
            (ox + rect.x0 * zoom, oy + rect.y1 * zoom),
            (ox + rect.x1 * zoom, oy + rect.y1 * zoom),
        ]
        for cx, cy in corners:
            handle = self.view.scene().addRect(
                QRectF(cx - hs / 2, cy - hs / 2, hs, hs),
                QPen(QColor("#0D47A1"), 1),
                QColor("#42A5F5"),
            )
            handle.setZValue(1001)
            self.view.selection_handles.append(handle)
        return None

    def delete_selected_annotation(self):
        """Διαγράφει το επιλεγμένο annotation (π.χ. με το πλήκτρο Delete). Επιστρέφει
        True αν διαγράφηκε κάτι."""
        if self.selected_annot_ref is None or self.doc is None:
            return False
        page_index, xref = self.selected_annot_ref
        try:
            page = self.doc[page_index]
            annot = None
            for a in page.annots():
                if a.xref == xref:
                    annot = a
                    break
            if annot is None:
                self.selected_annot_ref = None
                return False
            page.delete_annot(annot)
            self._annot_meta.pop(xref, None)
            self.selected_annot_ref = None
            self._mark_modified()
            self._after_annotation_change(page_index)
            return True
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα", str(exc))
            return False

    # ------------------------------------------------------------------
    # Annotations
    # ------------------------------------------------------------------
    def _push_undo(self, xref):
        self._undo_stack.append((self.current_page_index, xref))

    def _mark_modified(self):
        self._modified = True

    def _after_annotation_change(self, page_index=None):
        idx = self.current_page_index if page_index is None else page_index
        self.render_page(idx)
        self._refresh_thumbnail(idx)
        self._refresh_comments_list()

    def add_rect_annotation(self, pdf_rect, tool):
        page = self.doc[self.current_page_index]
        color = self.current_color_rgb()
        try:
            if tool == TOOL_HIGHLIGHT:
                annot = page.add_highlight_annot(pdf_rect)
            else:
                annot = page.add_underline_annot(pdf_rect)
            annot.set_colors(stroke=color)
            annot.update()
            self._push_undo(annot.xref)
            self._mark_modified()
            self._after_annotation_change()
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα annotation", str(exc))

    def add_ink_annotation(self, pdf_points):
        page = self.doc[self.current_page_index]
        color = self.current_color_rgb()
        try:
            annot = page.add_ink_annot([pdf_points])
            annot.set_colors(stroke=color)
            annot.set_border(width=2.2)
            annot.update()
            self._push_undo(annot.xref)
            self._mark_modified()
            self._after_annotation_change()
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα annotation", str(exc))

    @staticmethod
    def _rgb_to_hex(rgb):
        return "#%02x%02x%02x" % tuple(max(0, min(255, int(c * 255))) for c in rgb)

    def _build_richtext_html(self, text, fmt, text_color_rgb, pad=0):
        """Φτιάχνει το HTML (με μορφοποίηση bold/italic/underline/γραμματοσειρά/μέγεθος)
        που καταλαβαίνει το richtext=True του PyMuPDF FreeText annotation."""
        escaped = html.escape(text).replace("\n", "<br/>")
        open_tags, close_tags = "", ""
        if fmt.get("bold"):
            open_tags += "<b>"
            close_tags = "</b>" + close_tags
        if fmt.get("italic"):
            open_tags += "<i>"
            close_tags = "</i>" + close_tags
        if fmt.get("underline"):
            open_tags += "<u>"
            close_tags = "</u>" + close_tags
        family = fmt.get("family") or DEFAULT_FONT_FAMILY
        size = fmt.get("size") or DEFAULT_FONT_SIZE
        color_hex = self._rgb_to_hex(text_color_rgb)
        # white-space: nowrap -> κάθε γραμμή (χωρισμένη με <br/>) εμφανίζεται ακριβώς
        # όπως γράφτηκε, χωρίς απρόβλεπτο "σπάσιμο" σε νέες γραμμές.
        style = (
            f"margin: {pad}pt; padding: 0; line-height: 1.25; white-space: nowrap; "
            f"font-family: {family}; font-size: {size}pt; color: {color_hex};"
        )
        return f'<p style="{style}">{open_tags}{escaped}{close_tags}</p>'

    @staticmethod
    def _set_compact_rc(doc, annot, html_text):
        doc.xref_set_key(annot.xref, "RC", fitz.get_pdf_str(RC_TEMPLATE % html_text))

    def _measure_richtext_size(self, html_text, pad=0, min_width=20, min_height=14):
        """Μετράει το ΠΡΑΓΜΑΤΙΚΟ μέγεθος που θα καταλάβει το κείμενο, δημιουργώντας το ίδιο
        annotation προσωρινά σε ένα απομονωμένο άδειο έγγραφο. Δουλεύει σωστά για
        οποιαδήποτε γλώσσα/γραμματοσειρά/μέγεθος."""
        tmp_doc = fitz.open()
        try:
            tmp_page = tmp_doc.new_page(width=2000, height=2000)
            annot = tmp_page.add_freetext_annot(fitz.Rect(0, 0, 1900, 1900), html_text, richtext=True, align=0)
            self._set_compact_rc(tmp_doc, annot, html_text)
            annot.update()
            max_x = 0.0
            max_y = 0.0
            found = False
            for block in tmp_page.get_text("dict").get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        bbox = span.get("bbox")
                        if bbox:
                            max_x = max(max_x, bbox[2])
                            max_y = max(max_y, bbox[3])
                            found = True
            if not found:
                return min_width, min_height
            return max(min_width, max_x + 2 + pad), max(min_height, max_y + 1 + pad)
        except Exception:
            return min_width, min_height
        finally:
            tmp_doc.close()

    def _create_freetext_annot(self, page, rect, text, fmt, text_color_rgb, fill_color_rgb, pad=0):
        """fill_color_rgb=None -> απλό πληκτρολογημένο κείμενο χωρίς φόντο.
        fill_color_rgb=(r,g,b) -> έγχρωμο κουτάκι σχολίου."""
        html_text = self._build_richtext_html(text, fmt, text_color_rgb, pad)
        if fill_color_rgb is not None:
            annot = page.add_freetext_annot(
                rect,
                html_text,
                fill_color=fill_color_rgb,
                border_color=(0.25, 0.25, 0.25),
                border_width=0.8,
                align=0,
                richtext=True,
            )
        else:
            annot = page.add_freetext_annot(rect, html_text, align=0, richtext=True)
            annot.set_border(width=0)
        self._set_compact_rc(page.parent, annot, html_text)
        annot.update()
        return annot

    def _store_meta(self, annot, text, fmt, color, filled):
        self._annot_meta[annot.xref] = {
            "text": text,
            "fmt": dict(fmt),
            "color": color,
            "filled": filled,
        }

    def _make_text_annotation(self, page, x, y, text, fmt, color, filled):
        """Δημιουργεί το annotation (σχόλιο ή απλό κείμενο) με οριακό μέγεθος."""
        text_color = (0, 0, 0) if filled else color
        fill_color = color if filled else None
        pad = NOTE_PAD if filled else 0
        html_text = self._build_richtext_html(text, fmt, text_color, pad)
        width, height = self._measure_richtext_size(html_text, pad)
        rect = fitz.Rect(x, y, x + width, y + height)
        annot = self._create_freetext_annot(page, rect, text, fmt, text_color, fill_color, pad)
        self._store_meta(annot, text, fmt, color, filled)
        return annot

    # ------------------------------------------------------------------
    # Σχόλια τύπου σημείωσης: εικονίδιο στη σελίδα + αναδυόμενο post-it + κατάλογος
    # ------------------------------------------------------------------
    def _settings(self):
        return QSettings("AS", "AS PDF Viewer")

    def _ask_author(self):
        """Ρωτά το όνομα με το οποίο θα υπογράφονται τα σχόλια και το αποθηκεύει."""
        settings = self._settings()
        try:
            default = getpass.getuser()
        except Exception:
            default = "Χρήστης"
        current = settings.value("comment_author", "") or default
        text, ok = QInputDialog.getText(
            self, "Όνομα συντάκτη", "Με ποιο όνομα να υπογράφονται τα σχόλιά σου;", text=current
        )
        name = text.strip() if ok and text.strip() else current
        settings.setValue("comment_author", name)
        return name

    def _comment_author(self):
        name = self._settings().value("comment_author", "")
        return name if name else self._ask_author()

    @staticmethod
    def _pdf_date_str(value):
        m = re.match(r"D:(\d{4})(\d{2})(\d{2})(?:(\d{2})(\d{2}))?", value or "")
        if not m:
            return ""
        year, month, day, hour, minute = m.groups()
        text = f"{day}/{month}/{year}"
        if hour is not None:
            text += f" {hour}:{minute}"
        return text

    def _note_header(self, annot):
        info = annot.info or {}
        author = info.get("title") or "—"
        date = self._pdf_date_str(info.get("modDate") or info.get("creationDate"))
        return f"{author} · {date}" if date else author

    def find_note_at(self, pdf_point):
        """Βρίσκει σχόλιο (εικονίδιο σημείωσης) στο σημείο. Επιστρέφει (page, annot) ή None."""
        if self.doc is None:
            return None
        page = self.doc[self.current_page_index]
        try:
            for annot in page.annots(types=[fitz.PDF_ANNOT_TEXT]):
                r = annot.rect
                if fitz.Rect(r.x0 - 3, r.y0 - 3, r.x1 + 3, r.y1 + 3).contains(pdf_point):
                    return page, annot
        except Exception:
            pass
        return None

    def find_selectable_at(self, pdf_point):
        """Σχόλιο ή πλαίσιο κειμένου κάτω από το σημείο (τα σχόλια έχουν προτεραιότητα)."""
        return self.find_note_at(pdf_point) or self.find_freetext_at(pdf_point)

    @staticmethod
    def _place_note_rect(annot, desired):
        """Τοποθετεί το εικονίδιο σχολίου ακριβώς στο desired (ορατές συντεταγμένες).
        Τα εικονίδια σχολίων δεν στρέφονται με τη σελίδα, οπότε σε περιστραμμένες σελίδες
        το set_rect δίνει μετατόπιση· διορθώνουμε επαναληπτικά μέχρι να συμπέσει."""
        target = fitz.Rect(desired)
        for _ in range(4):
            annot.set_rect(target)
            annot.update()
            actual = annot.rect
            ex, ey = desired.x0 - actual.x0, desired.y0 - actual.y0
            if abs(ex) < 0.05 and abs(ey) < 0.05:
                break
            target = fitz.Rect(target.x0 + ex, target.y0 + ey, target.x1 + ex, target.y1 + ey)

    def add_note_annotation(self, scene_pos):
        """Σχόλιο: τοποθετείται εικονίδιο στο σημείο του κλικ και ανοίγει ένα post-it για το κείμενο."""
        if self.doc is None:
            return
        self.finish_inline_edit()
        author = self._comment_author()
        click = self.view.scene_to_pdf_point(scene_pos)
        page_index = self.current_page_index
        page = self.doc[page_index]
        try:
            annot = page.add_text_annot(fitz.Point(click.x, click.y), "", icon="Note")
            # κεντράρουμε το εικονίδιο ακριβώς στο σημείο του κλικ (και σε περιστραμμένες σελίδες)
            r = annot.rect
            dx = click.x - (r.x0 + r.x1) / 2
            dy = click.y - (r.y0 + r.y1) / 2
            self._place_note_rect(annot, fitz.Rect(r.x0 + dx, r.y0 + dy, r.x1 + dx, r.y1 + dy))
            now = fitz.get_pdf_now()
            annot.set_info(title=author, creationDate=now, modDate=now)
            annot.update()
            self._undo_stack.append((page_index, annot.xref))
            self._mark_modified()
            self.selected_annot_ref = (page_index, annot.xref)
            self._note_focus_pending = True
            if not self.comments_panel.isVisible() and not self._comments_user_hidden:
                self._set_comments_panel_visible(True)
            self._after_annotation_change()
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα σχολίου", str(exc))

    def _set_note_text(self, page_index, xref, text):
        if self.doc is None or page_index >= self.doc.page_count:
            return False
        page = self.doc[page_index]
        try:
            for a in page.annots(types=[fitz.PDF_ANNOT_TEXT]):
                if a.xref == xref:
                    a.set_info(content=text, modDate=fitz.get_pdf_now())
                    return True
        except Exception:
            pass
        return False

    def _commit_note_popup_text(self):
        """Αποθηκεύει στο PDF το κείμενο που έχει γραφτεί στο ανοιχτό post-it."""
        np = self._note_popup
        if np is None:
            return
        text = np["popup"].text()
        if text == np["original"]:
            return
        page_index, xref = np["key"]
        if self._set_note_text(page_index, xref, text):
            np["original"] = text
            self._mark_modified()
            self._refresh_comments_list()

    def _close_note_popup(self):
        np = self._note_popup
        if np is None:
            return
        self._commit_note_popup_text()
        self._note_popup = None
        popup = np["popup"]
        popup.hide()
        popup.deleteLater()
        for item in self.view.note_connector_items:
            try:
                self.view.scene().removeItem(item)
            except Exception:
                pass
        self.view.note_connector_items = []

    def _sync_note_popup(self, target):
        """Εμφανίζει/ενημερώνει το post-it για το επιλεγμένο σχόλιο, ή το κλείνει."""
        if target is None:
            self._close_note_popup()
            return
        page, annot, page_index = target
        key = (page_index, annot.xref)
        r = annot.rect
        rect_t = (r.x0, r.y0, r.x1, r.y1)
        np = self._note_popup
        if np is not None and np["key"] == key:
            np["rect"] = rect_t
            self._position_note_popup()
            self._select_comment_in_list(key)
            return
        self._close_note_popup()
        popup = NotePopup(self.view.viewport())
        text = (annot.info.get("content") or "") if annot.info else ""
        popup.set_header(self._note_header(annot))
        popup.set_text(text)
        popup.closeRequested.connect(self.clear_selection)
        popup.deleteRequested.connect(self.delete_selected_annotation)
        popup.sizeChanged.connect(self._position_note_popup)
        self._note_popup = {"popup": popup, "key": key, "original": text.strip(), "rect": rect_t}
        popup.show()
        self._position_note_popup()
        if self._note_focus_pending:
            popup.focus_editor()
            self._note_focus_pending = False
        self._select_comment_in_list(key)

    def _position_note_popup(self):
        """Τοποθετεί το post-it δίπλα στο εικονίδιο και σχεδιάζει τη γραμμή που τα ενώνει."""
        np = self._note_popup
        if np is None:
            return
        popup = np["popup"]
        x0, y0, x1, y1 = np["rect"]
        zoom = self.zoom
        origin = self.page_origin(np["key"][0])
        cx = origin.x() + (x0 + x1) / 2 * zoom
        cy = origin.y() + (y0 + y1) / 2 * zoom
        half = (x1 - x0) / 2 * zoom
        viewport = self.view.viewport()
        marker = self.view.mapFromScene(QPointF(cx, cy))
        popup.adjustSize()
        w, h = popup.width(), popup.height()
        gap = 34
        on_right = True
        x = marker.x() + half + gap
        if x + w > viewport.width() - 6:
            x = marker.x() - half - gap - w
            on_right = False
        x = max(6, min(x, viewport.width() - w - 6))
        y = max(6, min(marker.y() - 24, viewport.height() - h - 6))
        popup.move(int(x), int(y))
        popup.raise_()

        for item in self.view.note_connector_items:
            try:
                self.view.scene().removeItem(item)
            except Exception:
                pass
        self.view.note_connector_items = []
        anchor_x = x if on_right else x + w
        anchor_y = min(max(marker.y(), y + 14), y + h - 14)
        end = self.view.mapToScene(QPoint(int(anchor_x), int(anchor_y)))
        start_x = cx + half if on_right else cx - half
        scene = self.view.scene()
        line = scene.addLine(start_x, cy, end.x(), end.y(), QPen(QColor("#C9A300"), 1.6))
        dot = scene.addEllipse(start_x - 3, cy - 3, 6, 6, QPen(QColor("#C9A300")), QColor("#FFD54F"))
        line.setZValue(998)
        dot.setZValue(998)
        self.view.note_connector_items = [line, dot]

    # ---- κατάλογος σχολίων (πλευρική μπάρα) ----
    def _set_comments_panel_visible(self, visible, remember=False):
        self.comments_panel.setVisible(visible)
        self.act_comments.setChecked(visible)
        if remember:
            self._comments_user_hidden = not visible
            self._settings().setValue("show_comments_panel", bool(visible))
        self._after_panel_toggle()

    def toggle_comments_panel(self, checked):
        self._set_comments_panel_visible(checked, remember=True)

    def _refresh_comments_list(self):
        if not hasattr(self, "comments_list"):
            return
        lst = self.comments_list
        lst.blockSignals(True)
        lst.clear()
        entries = []
        if self.doc is not None:
            for pno in range(self.doc.page_count):
                page = self.doc[pno]
                try:
                    for a in page.annots(types=[fitz.PDF_ANNOT_TEXT]):
                        info = a.info or {}
                        r = a.rect
                        entries.append((pno, r.y0, r.x0, a.xref, info.get("title") or "—",
                                        self._pdf_date_str(info.get("modDate") or info.get("creationDate")),
                                        (info.get("content") or "").strip()))
                except Exception:
                    continue
        entries.sort(key=lambda e: (e[0], e[1], e[2]))
        for pno, _y, _x, xref, author, date, content in entries:
            preview = content.replace("\n", " ")
            if len(preview) > 110:
                preview = preview[:107] + "…"
            head = f"Σελ. {pno + 1} · {author}" + (f" · {date}" if date else "")
            item = QListWidgetItem(f"{head}\n{preview if preview else '(χωρίς κείμενο)'}")
            item.setData(Qt.UserRole, (pno, xref))
            item.setToolTip(content or "(χωρίς κείμενο)")
            lst.addItem(item)
        self.comments_header.setText(f"Σχόλια ({len(entries)})")
        lst.blockSignals(False)
        if self.selected_annot_ref is not None:
            self._select_comment_in_list(self.selected_annot_ref)

    def _select_comment_in_list(self, key):
        lst = self.comments_list
        lst.blockSignals(True)
        lst.clearSelection()
        for i in range(lst.count()):
            if tuple(lst.item(i).data(Qt.UserRole)) == tuple(key):
                lst.setCurrentRow(i)
                lst.scrollToItem(lst.item(i))
                break
        lst.blockSignals(False)

    def _on_comment_clicked(self, item):
        pno, xref = item.data(Qt.UserRole)
        self._goto_comment(pno, xref)

    def _goto_comment(self, page_index, xref):
        """Μεταφέρει στο σχόλιο (σε όποια σελίδα κι αν είναι) και το επιλέγει (ανοίγει το post-it του)."""
        if self.doc is None or page_index >= self.doc.page_count:
            return
        self.finish_inline_edit()
        self._ensure_layout()
        self.current_page_index = page_index
        page = self.doc[page_index]
        try:
            for a in page.annots(types=[fitz.PDF_ANNOT_TEXT]):
                if a.xref == xref:
                    r, z = a.rect, self.zoom
                    origin = self.page_origin(page_index)
                    self.view.ensureVisible(
                        QRectF(origin.x() + r.x0 * z, origin.y() + r.y0 * z, r.width * z, r.height * z), 150, 150
                    )
                    break
        except Exception:
            pass
        self._update_visible_pages(update_indicator=True)
        self.select_annotation(page_index, xref)

    def add_freetext_annotation(self, scene_pos):
        """Πληκτρολόγηση απευθείας πάνω στη σελίδα (π.χ. συμπλήρωση φόρμας) - χωρίς φόντο."""
        self.begin_inline_edit(filled=False, scene_pos=scene_pos)

    # ------------------------------------------------------------------
    # Ενσωματωμένη επεξεργασία κειμένου (όπως στο Foxit)
    # ------------------------------------------------------------------
    def has_inline_edit(self):
        return self._inline is not None

    @staticmethod
    def _annot_plain_text(doc, annot):
        """Βγάζει το απλό κείμενο ενός annotation που δεν φτιάχτηκε από αυτή τη συνεδρία."""
        try:
            rc = doc.xref_get_key(annot.xref, "RC")[1]
            if re.fullmatch(r"<[0-9A-Fa-f\s]+>", rc.strip()):
                rc = bytes.fromhex(re.sub(r"[<>\s]", "", rc)).decode("utf-16", errors="ignore")
            rc = re.sub(r"<br\s*/?>", "\n", rc)
            rc = re.sub(r"<\?xml[^>]*\?>", "", rc)
            rc = re.sub(r"<[^>]+>", "", rc)
            text = html.unescape(rc).strip()
            if text:
                return text
        except Exception:
            pass
        try:
            return (annot.info.get("content") or "").strip()
        except Exception:
            return ""

    def begin_inline_edit(self, filled, scene_pos=None, existing=None):
        """Ξεκινά ενσωματωμένη επεξεργασία: διάφανο πλαίσιο πάνω στη σελίδα όπου γράφεις
        απευθείας, και πλωτό παράθυρο ρυθμίσεων (γραμματοσειρά, μέγεθος, B/I/U, χρώμα).
        existing=(page, annot) -> επεξεργασία υπάρχοντος κειμένου."""
        if self.doc is None:
            return
        self.finish_inline_edit()
        self.clear_selection()
        page_index = self.current_page_index

        old_xref = None
        meta = None
        if existing is not None:
            page, annot = existing
            old_xref = annot.xref
            meta = self._annot_meta.get(old_xref)
            rect = annot.rect
            x, y = rect.x0, rect.y0
            if meta:
                text, fmt, color, filled = meta["text"], dict(meta["fmt"]), meta["color"], meta["filled"]
            else:
                try:
                    filled = bool(annot.colors.get("fill"))
                except Exception:
                    pass
                text = self._annot_plain_text(self.doc, annot)
                fmt = dict(self._last_fmt)
                color = COLORS["Κίτρινο"] if filled else COLORS["Μαύρο"]
            # κρύβουμε το υπάρχον όσο το επεξεργαζόμαστε, για να μη φαίνεται διπλό
            annot.set_flags(annot.flags | fitz.PDF_ANNOT_IS_HIDDEN)
            self.render_page(page_index)
        else:
            pt = self.view.scene_to_pdf_point(scene_pos)
            fmt = dict(self._last_fmt)
            color = self._last_note_color if filled else self._last_text_color
            text = ""
            x = pt.x
            y = max(0.0, pt.y - fmt["size"] * 0.7)  # το κλικ πέφτει περίπου στο μέσο της γραμμής

        viewport = self.view.viewport()
        editor = InlineTextEdit(viewport)
        editor.setAcceptRichText(False)
        editor.setFrameShape(QFrame.NoFrame)
        editor.setLineWrapMode(QTextEdit.NoWrap)
        editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        editor.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        editor.document().setDocumentMargin(0)
        editor.setPlainText(text)
        popup = TextFormatPopup(viewport, fmt, color, filled)

        self._inline = {
            "editor": editor,
            "popup": popup,
            "filled": filled,
            "page_index": page_index,
            "x": x,
            "y": y,
            "old_xref": old_xref,
            "meta": meta,
            "pad_px": 0,
        }
        editor.textChanged.connect(self._resize_inline)
        editor.finished.connect(self.finish_inline_edit)
        popup.changed.connect(self._style_inline)
        popup.refocus.connect(editor.setFocus)

        self._style_inline()
        editor.show()
        popup.show()
        popup.raise_()
        editor.setFocus()
        cursor = editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        editor.setTextCursor(cursor)

    def _style_inline(self):
        inl = self._inline
        if inl is None:
            return
        popup, editor = inl["popup"], inl["editor"]
        fmt = popup.format()
        color = popup.color()
        zoom = self.zoom
        font = QFont(fmt["family"])
        font.setPixelSize(max(4, int(round(fmt["size"] * zoom))))
        font.setBold(fmt["bold"])
        font.setItalic(fmt["italic"])
        font.setUnderline(fmt["underline"])
        editor.setFont(font)
        editor.document().setDefaultFont(font)
        if inl["filled"]:
            bg, fg, border = self._rgb_to_hex(color), "#000000", "1px solid #404040"
            pad = int(round(NOTE_PAD * zoom))
        else:
            bg, fg, border = "transparent", self._rgb_to_hex(color), "1px dashed #1565C0"
            pad = 0
        inl["pad_px"] = pad
        editor.setStyleSheet(
            f"QTextEdit {{ background: {bg}; color: {fg}; border: {border}; padding: {pad}px; }}"
        )
        self._resize_inline()
        self._reposition_inline()

    def _resize_inline(self):
        inl = self._inline
        if inl is None:
            return
        editor, popup = inl["editor"], inl["popup"]
        doc = editor.document()
        doc.setTextWidth(-1)
        text_w = max(doc.idealWidth(), 0.0)
        text_h = doc.size().height()
        min_w = popup.size_spin.value() * self.zoom * 3
        extra = 2 * (inl["pad_px"] + 1)
        editor.resize(int(math.ceil(max(text_w + 6, min_w))) + extra, int(math.ceil(text_h)) + extra)
        self._reposition_popup()

    def _reposition_inline(self):
        self._position_note_popup()
        inl = self._inline
        if inl is None:
            return
        zoom = self.zoom
        origin = self.page_origin(inl["page_index"])
        pt = self.view.mapFromScene(QPointF(origin.x() + inl["x"] * zoom, origin.y() + inl["y"] * zoom))
        inl["editor"].move(pt.x() - 1, pt.y() - 1)
        self._reposition_popup()

    def _reposition_popup(self):
        inl = self._inline
        if inl is None:
            return
        editor, popup = inl["editor"], inl["popup"]
        viewport = self.view.viewport()
        popup.adjustSize()
        py = editor.y() - popup.height() - 4
        if py < 2:
            py = editor.y() + editor.height() + 4
        px = max(2, min(editor.x(), viewport.width() - popup.width() - 2))
        popup.move(px, py)
        popup.raise_()

    def finish_inline_edit(self):
        """Ολοκληρώνει την ενσωματωμένη επεξεργασία: φτιάχνει/ενημερώνει το annotation.
        Αποθηκεύει επίσης το κείμενο ενός ανοιχτού post-it σχολίου."""
        self._commit_note_popup_text()
        inl = self._inline
        if inl is None:
            return
        self._inline = None
        text = inl["editor"].toPlainText().strip()
        fmt = inl["popup"].format()
        color = inl["popup"].color()
        for widget in (inl["editor"], inl["popup"]):
            widget.hide()
            widget.deleteLater()

        filled = inl["filled"]
        self._last_fmt = dict(fmt)
        if filled:
            self._last_note_color = color
        else:
            self._last_text_color = color

        page_index = inl["page_index"]
        if self.doc is None or page_index >= self.doc.page_count:
            return
        page = self.doc[page_index]
        x, y = inl["x"], inl["y"]
        old_xref = inl["old_xref"]
        meta = inl["meta"]
        try:
            if old_xref is None:
                if not text:
                    return
                annot = self._make_text_annotation(page, x, y, text, fmt, color, filled)
                self._undo_stack.append((page_index, annot.xref))
                self._mark_modified()
            else:
                old = None
                for a in page.annots():
                    if a.xref == old_xref:
                        old = a
                        break
                unchanged = (
                    old is not None
                    and bool(meta)
                    and text == meta["text"]
                    and fmt == meta["fmt"]
                    and tuple(color) == tuple(meta["color"])
                )
                if unchanged:
                    old.set_flags(old.flags & ~fitz.PDF_ANNOT_IS_HIDDEN)
                else:
                    if old is not None:
                        page.delete_annot(old)
                    self._annot_meta.pop(old_xref, None)
                    self._undo_stack[:] = [(pg, xr) for (pg, xr) in self._undo_stack if xr != old_xref]
                    if text:
                        new_annot = self._make_text_annotation(page, x, y, text, fmt, color, filled)
                        self._undo_stack.append((page_index, new_annot.xref))
                        self.selected_annot_ref = (page_index, new_annot.xref)
                    self._mark_modified()
            self._after_annotation_change(page_index)
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα", str(exc))

    # ---- εύρεση annotation κάτω από ένα σημείο (για μετακίνηση) ----
    def find_freetext_at(self, pdf_point):
        """Επιστρέφει (page, annot) ή None. Επιστρέφουμε ΚΑΙ το page object μαζί με
        το annot, γιατί το PyMuPDF annot κρατάει weak-reference στο page: αν το page
        object 'χαθεί' (garbage collected), το annot γίνεται άκυρο."""
        if self.doc is None:
            return None
        page = self.doc[self.current_page_index]
        try:
            for annot in page.annots():
                if annot.type[0] == fitz.PDF_ANNOT_FREE_TEXT and annot.rect.contains(pdf_point):
                    return page, annot
        except Exception:
            pass
        return None

    def move_annotation_by_xref(self, page_index, xref, dx, dy):
        """Μετακινεί (drag) ένα FreeText annotation (σχόλιο ή πληκτρολογημένο κείμενο)."""
        if self.doc is None:
            return
        try:
            page = self.doc[page_index]
            annot = None
            for a in page.annots():
                if a.xref == xref:
                    annot = a
                    break
            if annot is not None:
                r = annot.rect
                new_rect = fitz.Rect(r.x0 + dx, r.y0 + dy, r.x1 + dx, r.y1 + dy)
                if annot.type[0] == fitz.PDF_ANNOT_TEXT:
                    self._place_note_rect(annot, new_rect)
                else:
                    annot.set_rect(new_rect)
                    annot.update()
                self._mark_modified()
            self._after_annotation_change(page_index)
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα", str(exc))

    def resize_annotation_by_xref(self, page_index, xref, new_rect):
        """Αλλάζει το μέγεθος ενός FreeText annotation (μέσω των λαβών στις γωνίες)."""
        if self.doc is None:
            return
        try:
            page = self.doc[page_index]
            annot = None
            for a in page.annots():
                if a.xref == xref:
                    annot = a
                    break
            if annot is not None:
                annot.set_rect(new_rect)
                annot.update()
                self._mark_modified()
            self._after_annotation_change(page_index)
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα", str(exc))

    # ---- επεξεργασία υπάρχοντος annotation ή πεδίου φόρμας (διπλό-κλικ) ----
    def try_edit_at(self, scene_pos):
        pdf_point = self.view.scene_to_pdf_point(scene_pos)
        page = self.doc[self.current_page_index]

        # 0) Σχόλιο (εικονίδιο σημείωσης): επιλογή και εστίαση στο post-it για επεξεργασία
        note = self.find_note_at(pdf_point)
        if note is not None:
            self.select_annotation(self.current_page_index, note[1].xref)
            if self._note_popup is not None:
                self._note_popup["popup"].focus_editor()
            return True

        # 1) Πεδία φόρμας (AcroForm), αν υπάρχουν στο PDF
        try:
            for widget in page.widgets():
                if widget.rect.contains(pdf_point):
                    self._edit_widget(widget)
                    return True
        except Exception:
            pass

        # 2) FreeText annotations (σχόλια ή πληκτρολογημένο κείμενο)
        result = self.find_freetext_at(pdf_point)
        if result is not None:
            found_page, annot = result
            self._edit_freetext(found_page, annot)
            return True

        return False

    def _edit_widget(self, widget):
        ftype = widget.field_type
        try:
            if ftype in (fitz.PDF_WIDGET_TYPE_CHECKBOX, fitz.PDF_WIDGET_TYPE_RADIOBUTTON):
                on_state = widget.on_state() if hasattr(widget, "on_state") else "Yes"
                current = widget.field_value
                widget.field_value = "Off" if current == on_state else on_state
                widget.update()
            elif ftype in (fitz.PDF_WIDGET_TYPE_COMBOBOX, fitz.PDF_WIDGET_TYPE_LISTBOX):
                choices = widget.choice_values or []
                if choices:
                    current = widget.field_value or ""
                    start_idx = choices.index(current) if current in choices else 0
                    item, ok = QInputDialog.getItem(
                        self, "Συμπλήρωση πεδίου", "Επίλεξε τιμή:", choices, start_idx, False
                    )
                    if ok:
                        widget.field_value = item
                        widget.update()
            else:
                text, ok = QInputDialog.getMultiLineText(
                    self, "Συμπλήρωση πεδίου φόρμας", "Τιμή:", widget.field_value or ""
                )
                if ok:
                    widget.field_value = text
                    widget.update()
            self._mark_modified()
            self._after_annotation_change()
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα πεδίου φόρμας", str(exc))

    def _edit_freetext(self, page, annot):
        """Επεξεργασία υπάρχοντος σχολίου/κειμένου: ανοίγει ο ενσωματωμένος επεξεργαστής
        πάνω στη σελίδα (διπλό κλικ, δεξί κλικ -> Επεξεργασία, ή κλικ με το ίδιο εργαλείο).
        Το 'page' πρέπει να είναι το ΙΔΙΟ page object από το οποίο βρέθηκε το annot."""
        self.begin_inline_edit(filled=False, existing=(page, annot))

    # ---- δεξί κλικ: μενού επεξεργασίας/διαγραφής annotation ----
    def show_context_menu(self, scene_pos, global_pos):
        if self.doc is None:
            return
        pdf_point = self.view.scene_to_pdf_point(scene_pos)
        page = self.doc[self.current_page_index]
        target = None
        try:
            for annot in page.annots():
                if annot.rect.contains(pdf_point):
                    target = annot
                    break
        except Exception:
            target = None

        if target is None:
            return

        is_freetext = target.type[0] == fitz.PDF_ANNOT_FREE_TEXT
        is_note = target.type[0] == fitz.PDF_ANNOT_TEXT

        menu = QMenu(self)
        edit_action = None
        if is_freetext:
            edit_action = menu.addAction("Επεξεργασία κειμένου")
        elif is_note:
            edit_action = menu.addAction("Επεξεργασία σχολίου")
        delete_action = menu.addAction("Διαγραφή σχολίου" if is_note else "Διαγραφή annotation")
        chosen = menu.exec(global_pos)

        if chosen is None:
            return
        if chosen == delete_action:
            try:
                self._annot_meta.pop(target.xref, None)
                if self.selected_annot_ref == (self.current_page_index, target.xref):
                    self.selected_annot_ref = None
                page.delete_annot(target)
                self._mark_modified()
                self._after_annotation_change()
            except Exception as exc:
                QMessageBox.warning(self, "Σφάλμα", str(exc))
        elif is_freetext and chosen == edit_action:
            self._edit_freetext(page, target)
        elif is_note and chosen == edit_action:
            self.select_annotation(self.current_page_index, target.xref)
            if self._note_popup is not None:
                self._note_popup["popup"].focus_editor()

    def undo_last_annotation(self):
        self.finish_inline_edit()
        if not self._undo_stack or self.doc is None:
            return
        page_index, xref = self._undo_stack.pop()
        try:
            page = self.doc[page_index]
            annot = None
            for a in page.annots():
                if a.xref == xref:
                    annot = a
                    break
            if annot is not None:
                page.delete_annot(annot)
                self._annot_meta.pop(xref, None)
                self._mark_modified()
            self._after_annotation_change(page_index)
        except Exception as exc:
            QMessageBox.warning(self, "Σφάλμα", str(exc))

    def closeEvent(self, event):
        if not self._prompt_save_if_modified():
            event.ignore()
            return
        if self.doc is not None:
            try:
                self.doc.close()
            except Exception:
                pass
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    icon_path = resource_path("icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    sync_app_theme(app)
    try:
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: sync_app_theme(app))
    except Exception:
        pass
    window = MainWindow()
    window.show()

    # Όταν ο χρήστης κάνει "Άνοιγμα με..." (ή διπλό κλικ αν είναι η προεπιλεγμένη
    # εφαρμογή), τα Windows δίνουν τη διαδρομή του αρχείου ως όρισμα γραμμής εντολών.
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args:
        window.open_path(args[0])

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

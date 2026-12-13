#!/usr/bin/env python3
# Copyright (C) 2026 MekaElectronics
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software under the GNU General Public License v3 or later; see LICENSE.
r"""
LithoGen desktop front end. Needs: pip install PyQt5 vtk
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile

try:
    from PyQt5.QtCore import QPointF, QRectF, Qt, QThread, QTimer, pyqtSignal
    from PyQt5.QtGui import QColor, QCursor, QIcon, QPainter, QPalette, QPen
    from PyQt5.QtWidgets import (
        QApplication,
        QCheckBox,
        QColorDialog,
        QComboBox,
        QDoubleSpinBox,
        QFileDialog,
        QFormLayout,
        QFrame,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMainWindow,
        QMessageBox,
        QPushButton,
        QScrollArea,
        QSlider,
        QSpinBox,
        QTabWidget,
        QToolTip,
        QVBoxLayout,
        QWidget
    )
    import vtk
    from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor
except ImportError as exc:
    sys.exit(f"GUI.py needs the viewer extras ({exc.name} is missing).\nInstall them with:  pip install PyQt5 vtk\nThe command line generator works without them:  python LithoGen.py --help")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lithogen import LithophaneSettings, curve_radius_limit, generate, load_grayscale  # noqa: E402
from lithogen.stamp import (  # noqa: E402
    face_frame,
    load_model,
    logo_tool,
    probe_under,
    respan,
    stamp_logo,
    tool_span,
    transform,
)
from lithogen.imaging import RESAMPLE_FILTERS  # noqa: E402,F401
from lithogen.tone import CURVES  # noqa: E402

DEFAULT_OPACITY_PCT = 85
FIELD_WIDTH = 112

RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lithogen", "resources", "gui")
PALETTE_PATH = os.path.join(RESOURCES, "palette.json")
THEME_PATH = os.path.join(RESOURCES, "theme.qss")
ICON_PATH = os.path.join(RESOURCES, "Icon.ico")
HELP_PATH = os.path.join(RESOURCES, "help.json")

def load_palette(path: str = PALETTE_PATH) -> dict:
    r"""
    Read palette.json
    :param path: path to the palette file
    :return: dict of colour names to hex strings
    """
    with open(path, encoding="utf-8") as fh:
        return {k: v for k, v in json.load(fh).items() if not k.startswith("_")}

def load_stylesheet(palette: dict, path: str = THEME_PATH) -> str:
    r"""
    theme.qss with every @name swapped for its colour.

    :param palette: dict of colour names to hex strings
    :param path: path to the theme file
    :return: str of the modified stylesheet
    """
    with open(path, encoding="utf-8") as fh:
        sheet = fh.read()
    for name in sorted(palette, key=len, reverse=True):
        sheet = sheet.replace("@" + name, palette[name])
    leftover = sorted(set(re.findall(r"@[a-z][a-z-]*", sheet)))
    if leftover:
        raise KeyError(f"{os.path.basename(path)} uses unknown colours: {leftover}")
    return sheet

def as_rgb(colour: str) -> tuple[float, float, float]:
    r"""
    Hex colour as a 0..1 triple
    :param colour: "#rrggbb" string
    :return: tuple of floats for VTK
    """
    value = colour.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

PALETTE = load_palette()

AMBER = PALETTE["amber"]
AMBER_HOVER = PALETTE["amber-hover"]
AMBER_PRESSED = PALETTE["amber-pressed"]
AMBER_TRACK = PALETTE["amber-track"]
CHARCOAL = PALETTE["charcoal"]
WINDOW = PALETTE["window"]
SUNKEN = PALETTE["sunken"]
FIELD = PALETTE["field"]
LINE = PALETTE["line"]
TEXT = PALETTE["text"]
TEXT_DIM = PALETTE["text-dim"]
TEXT_OFF = PALETTE["text-off"]

MODEL_RGB = as_rgb(PALETTE["model"])
BACKLIGHT_RGB = as_rgb(PALETTE["backlight"])
VIEWPORT_RGB = as_rgb(PALETTE["viewport"])

STYLESHEET = load_stylesheet(PALETTE)

def apply_theme(app: QApplication) -> None:
    r"""
    Apply the Fusion style, dark palette, stylesheet and icon
    :param app: the application
    """
    app.setStyle("Fusion")

    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(WINDOW))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.Base, QColor(FIELD))
    pal.setColor(QPalette.AlternateBase, QColor(CHARCOAL))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.PlaceholderText, QColor(TEXT_OFF))
    pal.setColor(QPalette.Button, QColor(FIELD))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.BrightText, QColor(AMBER))
    pal.setColor(QPalette.Highlight, QColor(AMBER))
    pal.setColor(QPalette.HighlightedText, QColor(CHARCOAL))
    pal.setColor(QPalette.ToolTipBase, QColor(CHARCOAL))
    pal.setColor(QPalette.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.Link, QColor(AMBER))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(TEXT_OFF))
    app.setPalette(pal)

    app.setStyleSheet(STYLESHEET)
    if os.path.exists(ICON_PATH):
        app.setWindowIcon(QIcon(ICON_PATH))

class GenerateWorker(QThread):
    r"""
    Runs generation off the UI thread.
    """

    finished_ok = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, image_path: str, output_path: str, settings: LithophaneSettings):
        super().__init__()
        self._image_path = image_path
        self._output_path = output_path
        self._settings = settings

    def run(self) -> None:
        try:
            result = generate(
                self._image_path, self._output_path, self._settings, verbose=False
            )
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.finished_ok.emit(result)


class StampWorker(QThread):
    r"""
    Puts the logo on the model off the UI thread.
    """

    finished_ok = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, **kwargs):
        super().__init__()
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            result = stamp_logo(**self._kwargs)
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.finished_ok.emit(result)


def mesh_to_polydata(mesh) -> "vtk.vtkPolyData":
    r"""
    A lithogen Mesh as VTK polydata, keeping the face order so picked cell ids
    match the mesh's faces.

    :param mesh: lithogen Mesh
    :return: the polydata
    """
    from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
    import numpy as np

    points = vtk.vtkPoints()
    points.SetData(numpy_to_vtk(np.ascontiguousarray(mesh.vertices, dtype=np.float32), deep=True))
    faces = np.asarray(mesh.faces, dtype=np.int64)
    offsets = np.arange(0, 3 * faces.shape[0] + 1, 3, dtype=np.int64)
    polys = vtk.vtkCellArray()
    polys.SetData(
        numpy_to_vtkIdTypeArray(offsets, deep=True),
        numpy_to_vtkIdTypeArray(np.ascontiguousarray(faces.ravel()), deep=True),
    )
    data = vtk.vtkPolyData()
    data.SetPoints(points)
    data.SetPolys(polys)
    return data


class BusyBadge(QWidget):
    r"""
    App icon whose ring doubles as a progress spinner.
    """

    RING_RADIUS = 0.88
    RING_WIDTH = 0.20
    SWEEP_DEGREES = 95

    def __init__(self, size: int = 38, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._icon = QIcon(ICON_PATH) if os.path.exists(ICON_PATH) else None
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._advance)

    def start(self) -> None:
        if not self._timer.isActive():
            self._angle = 0
            self._timer.start()
            self.update()

    def stop(self) -> None:
        self._timer.stop()
        self.update()

    def is_busy(self) -> bool:
        return self._timer.isActive()

    def _advance(self) -> None:
        self._angle = (self._angle + 9) % 360
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self._icon is not None:
            painter.drawPixmap(self.rect(), self._icon.pixmap(self.size()))
        if not self._timer.isActive():
            return

        half = self.width() / 2.0
        radius = self.RING_RADIUS * half
        thickness = self.RING_WIDTH * half
        ring = QRectF(half - radius, half - radius, 2 * radius, 2 * radius)

        painter.setPen(QPen(QColor(AMBER_TRACK), thickness, Qt.SolidLine, Qt.FlatCap))
        painter.drawArc(ring, 0, 360 * 16)
        painter.setPen(QPen(QColor(AMBER), thickness, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(ring, int(-self._angle * 16), int(-self.SWEEP_DEGREES * 16))

class LightPad(QWidget):
    r"""
    Radar dial for the light's x/y position around the model.
    """

    moved = pyqtSignal(float, float)

    def __init__(self, diameter: int = 104, parent=None):
        super().__init__(parent)
        self.setFixedSize(diameter, diameter)
        self.setCursor(Qt.CrossCursor)
        self._x = 0.0
        self._y = 0.0
        self.setToolTip("Where the light sits relative to the print.\nDrag the blip; double-click to put it back dead centre.")

    def position(self) -> tuple[float, float]:
        return self._x, self._y

    def set_position(self, x: float, y: float) -> None:
        r"""
        Clamp to the dial, repaint and emit moved
        :param x: -1..1, right is positive
        :param y: -1..1, up is positive
        """
        length = (x * x + y * y) ** 0.5
        if length > 1.0:
            x, y = x / length, y / length
        if (x, y) != (self._x, self._y):
            self._x, self._y = x, y
            self.update()
            self.moved.emit(x, y)

    def _from_event(self, pos) -> None:
        radius = self.width() / 2.0 - 8
        self.set_position((pos.x() - self.width() / 2.0) / radius,-(pos.y() - self.height() / 2.0) / radius)

    def mousePressEvent(self, event):  # noqa: N802
        self._from_event(event.pos())

    def mouseMoveEvent(self, event):  # noqa: N802
        self._from_event(event.pos())

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        self.set_position(0.0, 0.0)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        centre = QPointF(self.width() / 2.0, self.height() / 2.0)
        radius = self.width() / 2.0 - 8

        painter.setPen(QPen(QColor(LINE), 1))
        painter.setBrush(QColor(SUNKEN))
        painter.drawEllipse(centre, radius + 6, radius + 6)

        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(LINE), 1, Qt.DotLine))
        for fraction in (0.34, 0.67):
            painter.drawEllipse(centre, radius * fraction, radius * fraction)
        painter.drawLine(QPointF(centre.x() - radius, centre.y()), QPointF(centre.x() + radius, centre.y()))
        painter.drawLine(QPointF(centre.x(), centre.y() - radius), QPointF(centre.x(), centre.y() + radius),)

        blip = QPointF(centre.x() + self._x * radius, centre.y() - self._y * radius)
        painter.setPen(QPen(QColor(AMBER_PRESSED), 1))
        painter.drawLine(centre, blip)
        painter.setPen(QPen(QColor(CHARCOAL), 2))
        painter.setBrush(QColor(AMBER))
        painter.drawEllipse(blip, 6.5, 6.5)


def _spin(lo, hi, step, value, suffix="", decimals=2):
    r"""
    Double spin box with a capped width
    :param lo: minimum
    :param hi: maximum
    :param step: single step
    :param value: initial value
    :param suffix: unit suffix
    :param decimals: decimals shown
    :return: the spin box
    """
    box = QDoubleSpinBox()
    box.setRange(lo, hi)
    box.setSingleStep(step)
    box.setDecimals(decimals)
    box.setValue(value)
    box.setMaximumWidth(FIELD_WIDTH)
    if suffix:
        box.setSuffix(suffix)
    return box


def load_help(path: str = HELP_PATH) -> dict:
    r"""
    Read help.json: the text behind each setting's info icon.

    :param path: path to the help file
    :return: dict of setting keys to help text
    """
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


HELP = load_help()


class InfoIcon(QLabel):
    r"""
    A small "i" that explains the setting next to it, on hover or on click.
    """

    def __init__(self, text: str):
        super().__init__("i")
        self.setObjectName("info")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(16, 16)
        self.setToolTip(text)
        self.setCursor(Qt.WhatsThisCursor)

    def mousePressEvent(self, event) -> None:
        QToolTip.showText(QCursor.pos(), self.toolTip(), self)
        event.accept()


def _with_info(control, key: str, extra: QWidget | None = None) -> QHBoxLayout:
    r"""
    A form field followed by its info icon.

    :param control: the widget, or a layout, the help is about
    :param key: entry in HELP
    :param extra: optional widget after the icon, such as a hint
    :return: the row layout, ready for QFormLayout.addRow
    """
    row = QHBoxLayout()
    row.setSpacing(6)
    if isinstance(control, QWidget):
        if isinstance(control, (QDoubleSpinBox, QSpinBox, QComboBox)):
            control.setFixedWidth(FIELD_WIDTH)
        control.setToolTip(HELP[key])
        row.addWidget(control)
    else:
        row.addLayout(control)
    row.addWidget(InfoIcon(HELP[key]))
    if extra is not None:
        row.addWidget(extra)
    row.addStretch(1)
    return row


def _radius_spin() -> QDoubleSpinBox:
    r"""
    Bend radius box: 0 reads as flat, and the value only lands on Enter,
    focus loss or an arrow click, so the minimum is not enforced mid-typing.
    """
    box = _spin(0.0, 500.0, 5.0, 0.0, " mm", 1)
    box.setSpecialValueText("flat")
    box.setKeyboardTracking(False)
    return box


def _hint_label() -> QLabel:
    r"""
    Dim note shown after a field's info icon.
    """
    label = QLabel()
    label.setObjectName("hint")
    return label


class LithoGenWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LithoGen")
        self.setGeometry(100, 100, 1300, 800)

        self._model = None  # Mesh of the loaded STL, for "Apply to a model"
        self._model_path: str | None = None
        self._placement = None  # (point, normal) picked on the model
        self._picking = False
        self._tool_cache = (None, None)  # (key, flat logo tool in face coordinates)
        self._wall_range = None  # (thinnest, thickest) wall under the logo, for cut through
        self.overlay_actor = None
        self._image_shape: tuple[int, int] | None = None
        self._radius_limits: dict = {}
        self._radius_floor: dict = {}
        self._enforcing = False
        self._image_path: str | None = None
        self._result = None
        self._worker: GenerateWorker | None = None
        self._preview_stl = os.path.join(tempfile.mkdtemp(prefix="lithogen-"), "preview.stl")
        self.actor = None
        self._model_centre = (0.0, 0.0, 0.0)
        self._light_reach = 200.0

        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        body = QHBoxLayout()
        body.setContentsMargins(12, 12, 12, 12)
        body.setSpacing(12)
        root.addLayout(body)

        self.vtk_widget = QVTKRenderWindowInteractor(central)
        view_panel = QFrame()
        view_panel.setObjectName("viewpanel")
        stack = QVBoxLayout(view_panel)
        stack.setContentsMargins(10, 10, 10, 10)
        stack.setSpacing(10)

        controls = QWidget()
        controls.setObjectName("panelrow")
        controls_row = QHBoxLayout(controls)
        controls_row.setContentsMargins(4, 2, 4, 2)
        controls_row.setSpacing(14)
        controls_row.addWidget(self._build_light_section())

        divider = QFrame()
        divider.setObjectName("vseparator")
        divider.setFixedWidth(1)
        controls_row.addWidget(divider)

        controls_row.addWidget(self._build_preview_section())
        controls_row.addStretch(1)
        stack.addWidget(controls)

        separator = QFrame()
        separator.setObjectName("separator")
        separator.setFixedHeight(1)
        stack.addWidget(separator)

        stack.addWidget(self.vtk_widget, stretch=1)
        body.addWidget(view_panel, stretch=3)

        panel = QWidget()
        panel.setLayout(self._build_controls())
        scroll = QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMinimumWidth(450)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(scroll, stretch=1)

        self.renderer = vtk.vtkRenderer()
        self.renderer.SetBackground(*VIEWPORT_RGB)
        self.renderer.SetUseDepthPeeling(1)
        self.renderer.SetMaximumNumberOfPeels(4)
        self.renderer.SetOcclusionRatio(0.1)
        render_window = self.vtk_widget.GetRenderWindow()
        render_window.AddRenderer(self.renderer)
        self._enable_depth_peeling(render_window)
        self.interactor = self.vtk_widget.GetRenderWindow().GetInteractor()
        self._apply_interactor_style()
        self._add_lights()
        self.picker = vtk.vtkCellPicker()
        self.picker.SetTolerance(0.0005)
        self.interactor.AddObserver("LeftButtonPressEvent", self._on_left_press, 10.0)

        self.statusBar().showMessage("Open an image to start.")

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("header")
        row = QHBoxLayout(header)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)

        self.badge = BusyBadge(38)
        row.addWidget(self.badge)

        wordmark = QLabel("LithoGen")
        wordmark.setObjectName("wordmark")
        row.addWidget(wordmark)

        tagline = QLabel("images into printable lithophanes")
        tagline.setObjectName("tagline")
        row.addWidget(tagline)

        row.addStretch(1)
        self.image_label = QLabel("No image loaded")
        self.image_label.setObjectName("filename")
        row.addWidget(self.image_label)
        return header

    def _build_light_section(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("panelrow")
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        title = QLabel("LIGHT")
        title.setObjectName("lightTitle")
        title.setAlignment(Qt.AlignTop)
        row.addWidget(title)

        self.light_pad = LightPad()
        self.light_pad.moved.connect(self._on_light_moved)
        row.addWidget(self.light_pad)

        self.light_z = QSlider(Qt.Vertical)
        self.light_z.setRange(-100, 100)
        self.light_z.setValue(-100)
        self.light_z.setFixedHeight(104)
        self.light_z.setToolTip("Where the light sits through the plate.\nBottom is behind it, the way a lithophane is read; top moves it\nround to the front to look at the surface instead.")
        self.light_z.valueChanged.connect(lambda _v: self._update_light())

        z_column = QVBoxLayout()
        z_column.setSpacing(2)
        z_column.addWidget(QLabel("front"), alignment=Qt.AlignHCenter)
        z_column.addWidget(self.light_z, alignment=Qt.AlignHCenter)
        z_column.addWidget(QLabel("behind"), alignment=Qt.AlignHCenter)
        row.addLayout(z_column)

        self.light_readout = QLabel()
        self.light_readout.setObjectName("readout")
        self.light_readout.setAlignment(Qt.AlignTop)

        reset = QPushButton("Reset light")
        reset.clicked.connect(self._reset_light)
        reset.setMaximumWidth(110)

        info = QVBoxLayout()
        info.setSpacing(8)
        info.addWidget(self.light_readout)
        info.addWidget(reset)
        info.addStretch(1)
        row.addLayout(info)
        return bar

    def _build_preview_section(self) -> QWidget:
        box = QWidget()
        box.setObjectName("panelrow")
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)

        title = QLabel("PREVIEW")
        title.setObjectName("lightTitle")
        column.addWidget(title)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)

        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(5, 100)
        self.opacity.setValue(DEFAULT_OPACITY_PCT)
        self.opacity.setFixedWidth(96)
        self.opacity.setToolTip(HELP["opacity"])
        self.opacity_label = QLabel()
        self.opacity.valueChanged.connect(self._on_opacity_changed)
        opacity_row = QHBoxLayout()
        opacity_row.setSpacing(6)
        opacity_row.addWidget(self.opacity)
        opacity_row.addWidget(self.opacity_label)
        form.addRow("Opacity", _with_info(opacity_row, "opacity"))

        self.rotation_mode = QComboBox()
        self.rotation_mode.addItems(["Click to spin", "Drag to turn"])
        self.rotation_mode.currentIndexChanged.connect(self._apply_interactor_style)
        form.addRow("Rotation", _with_info(self.rotation_mode, "rotation"))

        self.rotation_speed = _spin(0.1, 4.0, 0.1, 1.0, "x", 1)
        self.rotation_speed.valueChanged.connect(self._apply_interactor_style)
        form.addRow("Sensitivity", _with_info(self.rotation_speed, "sensitivity"))

        reset_view = QPushButton("Reset view")
        reset_view.setMaximumWidth(110)
        reset_view.setToolTip("Point the camera back at the front of the model.")
        reset_view.clicked.connect(self._reset_view)
        form.addRow("", reset_view)

        column.addLayout(form)
        column.addStretch(1)
        self._on_opacity_changed(self.opacity.value())
        return box

    def _reset_light(self) -> None:
        self.light_pad.set_position(0.0, 0.0)
        self.light_z.setValue(-100)
        self._update_light()

    def _on_light_moved(self, _x: float, _y: float) -> None:
        self._update_light()

    def _update_light(self) -> None:
        r"""
        Aim the key light at the model from the dial and height bar
        """
        x, y = self.light_pad.position()
        z = self.light_z.value() / 100.0

        length = (x * x + y * y + z * z) ** 0.5
        if length < 0.15:
            z = -0.15
            length = (x * x + y * y + z * z) ** 0.5

        cx, cy, cz = self._model_centre
        reach = self._light_reach / length
        self.key_light.SetFocalPoint(cx, cy, cz)
        self.key_light.SetPosition(cx + x * reach, cy + y * reach, cz + z * reach)

        side = "behind" if z < -0.05 else ("front" if z > 0.05 else "edge-on")
        self.light_readout.setText(f"x {x:+.2f}\ny {y:+.2f}\nz {z:+.2f}  {side}")
        if self.actor is not None:
            self.vtk_widget.GetRenderWindow().Render()

    def _build_controls(self) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)

        self.open_button = QPushButton("Open image...")
        self.open_button.clicked.connect(self.open_image)
        column.addWidget(self.open_button)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_lithophane_tab(), "Lithophane")
        self.tabs.addTab(self._build_logo_tab(), "Logo")
        self.tabs.currentChanged.connect(self._on_mode_changed)
        # Nothing to tune until there is an image; open_image turns this on.
        self._set_settings_enabled(False)
        column.addWidget(self.tabs)

        self.generate_button = QPushButton("Generate preview")
        self.generate_button.setObjectName("primary")
        self.generate_button.clicked.connect(self.generate_preview)
        self.generate_button.setEnabled(False)
        column.addWidget(self.generate_button)

        self.save_button = QPushButton("Save as...")
        self.save_button.clicked.connect(self.save_as)
        self.save_button.setEnabled(False)
        column.addWidget(self.save_button)

        self.info_label = QLabel()
        self.info_label.setObjectName("summary")
        self.info_label.setWordWrap(True)
        self.info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info_label.setVisible(False)
        column.addWidget(self.info_label)

        column.addStretch(1)
        return column

    def _set_settings_enabled(self, enabled: bool) -> None:
        r"""
        Lock or unlock the settings inside both tabs. The tab bar itself stays
        usable, so either mode can be picked before an image is open.

        :param enabled: True once an image is loaded
        """
        hint = "" if enabled else "Open an image to change the settings."
        for index in range(self.tabs.count()):
            page = self.tabs.widget(index)
            page.setEnabled(enabled)
            page.setToolTip(hint)

    def _build_lithophane_tab(self) -> QWidget:
        tab = QWidget()
        column = QVBoxLayout(tab)

        size_box = QGroupBox("Size")
        size_form = QFormLayout(size_box)
        self.longest = _spin(10, 500, 5, 100.0, " mm", 1)
        self.pitch = _spin(0.05, 1.0, 0.05, 0.2, " mm", 3)
        size_form.addRow("Longest side", _with_info(self.longest, "longest"))
        size_form.addRow("Sample pitch", _with_info(self.pitch, "pitch"))
        column.addWidget(size_box)

        thick_box = QGroupBox("Thickness")
        thick_form = QFormLayout(thick_box)
        self.min_mm = _spin(0.1, 5.0, 0.1, 0.6, " mm")
        self.max_mm = _spin(0.5, 10.0, 0.1, 3.0, " mm")
        self.curve = QComboBox()
        self.curve.addItems(CURVES)
        thick_form.addRow("Highlights (min)", _with_info(self.min_mm, "min_mm"))
        thick_form.addRow("Shadows (max)", _with_info(self.max_mm, "max_mm"))
        thick_form.addRow("Tone curve", _with_info(self.curve, "curve"))
        column.addWidget(thick_box)

        look_box = QGroupBox("Image")
        look_form = QFormLayout(look_box)
        self.sharpen = _spin(0.0, 2.0, 0.05, 0.35)
        self.smooth = _spin(0.0, 5.0, 0.1, 0.0)
        self.contrast = _spin(0.2, 3.0, 0.05, 1.0)
        self.autolevel = QCheckBox("Stretch histogram")
        self.autolevel.setChecked(True)
        self.invert = QCheckBox("Invert")
        self.mirror = QCheckBox("Mirror")
        look_form.addRow("Sharpen", _with_info(self.sharpen, "sharpen"))
        look_form.addRow("Smooth", _with_info(self.smooth, "smooth"))
        look_form.addRow("Contrast", _with_info(self.contrast, "contrast"))
        look_form.addRow(_with_info(self.autolevel, "autolevel"))
        look_form.addRow(_with_info(self.invert, "invert"))
        look_form.addRow(_with_info(self.mirror, "mirror"))
        column.addWidget(look_box)

        geo_box = QGroupBox("Geometry")
        geo_form = QFormLayout(geo_box)
        self.border = _spin(0.0, 20.0, 0.5, 0.0, " mm", 1)
        self.curve_radius = _radius_spin()
        self.radius_hint = _hint_label()
        self.back_segments = QSpinBox()
        self.back_segments.setRange(0, 400)
        self.back_segments.setSpecialValueText("auto")
        geo_form.addRow("Border", _with_info(self.border, "border"))
        geo_form.addRow("Bend radius", _with_info(self.curve_radius, "curve_radius", self.radius_hint))
        geo_form.addRow("Back strips", _with_info(self.back_segments, "back_segments"))
        column.addWidget(geo_box)

        self.curve_radius.valueChanged.connect(
            lambda v: self.back_segments.setEnabled(v > 0)
        )
        self.back_segments.setEnabled(False)
        self.curve_radius.valueChanged.connect(lambda _v: self._enforce_radius(self.curve_radius))
        for spin in (self.longest, self.pitch, self.max_mm, self.border):
            spin.valueChanged.connect(lambda _v: self._refresh_radius_limits())

        column.addStretch(1)
        return tab

    def _build_logo_tab(self) -> QWidget:
        tab = QWidget()
        column = QVBoxLayout(tab)

        size_box = QGroupBox("Size")
        size_form = QFormLayout(size_box)
        self.logo_longest = _spin(10, 500, 5, 60.0, " mm", 1)
        self.logo_pitch = _spin(0.05, 1.0, 0.05, 0.2, " mm", 3)
        size_form.addRow("Longest side", _with_info(self.logo_longest, "logo_longest"))
        size_form.addRow("Sample pitch", _with_info(self.logo_pitch, "pitch"))
        column.addWidget(size_box)

        cut_box = QGroupBox("Cut-out")
        cut_form = QFormLayout(cut_box)
        self.bg_threshold = _spin(0.05, 1.0, 0.05, 0.9)

        self.bg_color_on = QCheckBox("Cut a colour instead")
        self.bg_color = QLineEdit("#ffffff")
        self.bg_color.setPlaceholderText("#rrggbb")
        self.bg_color.setToolTip(HELP["bg_color"])
        self.bg_color.setMaximumWidth(90)
        self.bg_pick = QPushButton("Pick...")
        self.bg_pick.setMaximumWidth(60)
        self.bg_pick.clicked.connect(self._pick_background_color)
        self.bg_swatch = QFrame()
        self.bg_swatch.setFixedSize(22, 22)
        self.bg_color.textChanged.connect(self._sync_color_swatch)
        self.bg_tolerance = _spin(0.01, 1.0, 0.01, 0.12)
        color_row = QHBoxLayout()
        color_row.setSpacing(6)
        color_row.addWidget(self.bg_swatch)
        color_row.addWidget(self.bg_color)
        color_row.addWidget(self.bg_pick)
        self._sync_color_swatch(self.bg_color.text())

        for widget in (self.bg_color, self.bg_pick, self.bg_tolerance):
            widget.setEnabled(False)
        self.bg_color_on.toggled.connect(self.bg_color.setEnabled)
        self.bg_color_on.toggled.connect(self.bg_pick.setEnabled)
        self.bg_color_on.toggled.connect(self.bg_tolerance.setEnabled)
        self.bg_color_on.toggled.connect(lambda on: self.bg_threshold.setEnabled(not on))
        self.min_island = _spin(0.0, 50.0, 0.5, 1.0, " mm2", 1)
        cut_form.addRow("Background above", _with_info(self.bg_threshold, "bg_threshold"))
        cut_form.addRow(_with_info(self.bg_color_on, "bg_color_on"))
        cut_form.addRow("Colour", _with_info(color_row, "bg_color"))
        cut_form.addRow("Colour tolerance", _with_info(self.bg_tolerance, "bg_tolerance"))
        cut_form.addRow("Drop specks under", _with_info(self.min_island, "min_island"))
        column.addWidget(cut_box)

        shape_box = QGroupBox("Shape")
        shape_form = QFormLayout(shape_box)
        self.logo_thickness = _spin(0.4, 10.0, 0.2, 3.0, " mm")
        self.logo_relief = QCheckBox("Tone relief (backlit logo)")
        self.logo_min_mm = _spin(0.1, 5.0, 0.1, 0.6, " mm")
        self.logo_min_mm.setEnabled(False)
        self.logo_relief.toggled.connect(self.logo_min_mm.setEnabled)
        shape_form.addRow("Thickness", _with_info(self.logo_thickness, "logo_thickness"))
        shape_form.addRow(_with_info(self.logo_relief, "logo_relief"))
        shape_form.addRow("Relief minimum", _with_info(self.logo_min_mm, "logo_min_mm"))
        column.addWidget(shape_box)

        geo_box = QGroupBox("Geometry")
        geo_form = QFormLayout(geo_box)
        self.logo_curve_radius = _radius_spin()
        self.logo_radius_hint = _hint_label()
        self.logo_mirror = QCheckBox("Mirror")
        geo_form.addRow(
            "Bend radius", _with_info(self.logo_curve_radius, "curve_radius", self.logo_radius_hint)
        )
        geo_form.addRow(_with_info(self.logo_mirror, "mirror"))
        column.addWidget(geo_box)

        self.logo_curve_radius.valueChanged.connect(
            lambda _v: self._enforce_radius(self.logo_curve_radius)
        )
        for spin in (self.logo_longest, self.logo_pitch, self.logo_thickness):
            spin.valueChanged.connect(lambda _v: self._refresh_radius_limits())

        column.addWidget(self._build_stamp_box())
        column.addStretch(1)
        return tab

    def _build_stamp_box(self) -> QGroupBox:
        r"""
        "Apply to a model": engrave, emboss or cut the logo into a loaded STL.
        """
        box = QGroupBox("Apply to a model")
        form = QFormLayout(box)

        self.model_button = QPushButton("Load model...")
        self.model_button.clicked.connect(self.open_model)
        self.model_label = _hint_label()
        self.model_label.setText("none")
        model_row = QHBoxLayout()
        model_row.setSpacing(6)
        model_row.addWidget(self.model_button)
        form.addRow("Model", _with_info(model_row, "stamp_model", self.model_label))

        self.stamp_operation = QComboBox()
        self.stamp_operation.addItems(["Engrave", "Emboss", "Cut through"])
        form.addRow("Operation", _with_info(self.stamp_operation, "stamp_operation"))

        self.stamp_depth = _spin(0.2, 10.0, 0.1, 0.8, " mm")
        self.stamp_depth_hint = _hint_label()
        form.addRow("Depth", _with_info(self.stamp_depth, "stamp_depth", self.stamp_depth_hint))

        self.stamp_rotation = _spin(-180.0, 180.0, 15.0, 0.0, " °", 1)
        self.stamp_rotation.setWrapping(True)
        form.addRow("Rotation", _with_info(self.stamp_rotation, "stamp_rotation"))

        self.stamp_offset_x = _spin(-200.0, 200.0, 0.5, 0.0, " mm", 1)
        self.stamp_offset_y = _spin(-200.0, 200.0, 0.5, 0.0, " mm", 1)
        form.addRow("Offset right", _with_info(self.stamp_offset_x, "stamp_offset"))
        form.addRow("Offset up", _with_info(self.stamp_offset_y, "stamp_offset"))

        self.place_button = QPushButton("Place on model")
        self.place_button.setCheckable(True)
        self.place_button.setObjectName("pick")  # amber while waiting for the click
        self.place_button.toggled.connect(self._arm_pick)
        self.apply_button = QPushButton("Apply")
        self.apply_button.clicked.connect(self.generate_preview)
        self.clear_model_button = QPushButton("Remove model")
        self.clear_model_button.clicked.connect(self.clear_model)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        buttons.addWidget(self.place_button)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.clear_model_button)
        form.addRow(_with_info(buttons, "stamp_place"))

        for widget in (self.stamp_operation, self.stamp_depth, self.stamp_rotation,
                       self.stamp_offset_x, self.stamp_offset_y):
            signal = widget.currentIndexChanged if isinstance(widget, QComboBox) else widget.valueChanged
            signal.connect(lambda *_a: self._schedule_overlay())
        for widget in (self.logo_longest, self.logo_pitch, self.bg_threshold,
                       self.bg_tolerance, self.min_island):
            widget.valueChanged.connect(lambda *_a: self._schedule_overlay())
        self.bg_color_on.toggled.connect(lambda *_a: self._schedule_overlay())
        self.stamp_operation.currentIndexChanged.connect(lambda *_a: self._sync_stamp_controls())

        self._overlay_timer = QTimer(self)
        self._overlay_timer.setSingleShot(True)
        self._overlay_timer.setInterval(200)
        self._overlay_timer.timeout.connect(self._update_overlay)

        self._sync_stamp_controls()
        return box

    def _sync_color_swatch(self, text: str) -> None:
        colour = QColor(text.strip())
        if colour.isValid():
            self.bg_swatch.setStyleSheet(
                f"background: {colour.name()}; border: 1px solid {LINE};"
                " border-radius: 4px;"
            )
        else:
            self.bg_swatch.setStyleSheet(
                f"background: {FIELD}; border: 1px dashed {AMBER_PRESSED};"
                " border-radius: 4px;"
            )

    def _pick_background_color(self) -> None:
        current = QColor(self.bg_color.text().strip() or "#ffffff")
        chosen = QColorDialog.getColor(
            current if current.isValid() else QColor("#ffffff"),
            self,
            "Background colour to cut away",
        )
        if chosen.isValid():
            self.bg_color.setText(chosen.name())

    def _radius_boxes(self):
        r"""
        Each bend radius box with its hint and the settings that size its plate.
        """
        return (
            (self.curve_radius, self.radius_hint, self._lithophane_settings),
            (self.logo_curve_radius, self.logo_radius_hint, self._logo_settings),
        )

    def _refresh_radius_limits(self) -> None:
        r"""
        Work out the tightest bend each tab allows for the loaded image, show
        it next to the field and pull up any radius that is now too tight.
        """
        for spin, hint, settings_of in self._radius_boxes():
            if self._image_shape is None:
                self._radius_limits[spin] = 0.0
                hint.setText("")
                continue
            limit = curve_radius_limit(self._image_shape, settings_of())
            self._radius_limits[spin] = limit
            hint.setText(f"min {limit:.1f} mm")
            hint.setToolTip(
                f"Tightest bend for this image at this size.\n"
                f"Below {limit:.1f} mm the two edges of the plate would overlap."
            )
            self._radius_floor[spin] = False
            self._enforce_radius(spin)

    def _enforce_radius(self, spin: QDoubleSpinBox) -> None:
        r"""
        Keep a bend radius at or above the plate's limit; 0 (flat) is always allowed.
        Stepping down from the limit goes to flat, so the arrows can still reach it.

        :param spin: the bend radius box that changed
        """
        if self._enforcing:
            return
        limit = self._radius_limits.get(spin, 0.0)
        value = spin.value()
        if 0.0 < value < limit:
            at_floor = self._radius_floor.get(spin, False)
            target = 0.0 if at_floor else limit
            self._enforcing = True
            spin.setValue(target)
            self._enforcing = False
            if target:
                self.statusBar().showMessage(
                    f"Bend radius raised to {limit:.1f} mm: any tighter and the edges "
                    f"of this plate would overlap."
                )
            value = target
        self._radius_floor[spin] = bool(limit) and abs(value - limit) < 1e-6

    # ------------------------------------------------------- apply to a model

    STAMP_OPERATIONS = ("engrave", "emboss", "cut")

    def _stamp_operation(self) -> str:
        return self.STAMP_OPERATIONS[self.stamp_operation.currentIndex()]

    def _stamp_active(self) -> bool:
        r"""
        True when the Logo tab is driving a loaded model rather than a standalone logo.
        """
        return self._model is not None and self.tabs.currentIndex() == 1

    def _sync_stamp_controls(self) -> None:
        r"""
        Enable each control only when it can do something.
        """
        loaded = self._model is not None
        for widget in (self.stamp_operation, self.stamp_depth, self.stamp_rotation,
                       self.stamp_offset_x, self.stamp_offset_y, self.place_button,
                       self.clear_model_button):
            widget.setEnabled(loaded)
        cut = self._stamp_operation() == "cut"
        self.stamp_depth.setEnabled(loaded and not cut)
        self.apply_button.setEnabled(loaded and self._placement is not None)

        self._show_wall_hint()

    def _show_wall_hint(self) -> None:
        r"""
        For cut through, show how thick the wall is under the logo; the cut goes
        to the thickest point.
        """
        if self._stamp_operation() != "cut":
            self.stamp_depth_hint.setText("")
        elif self._placement is None:
            self.stamp_depth_hint.setText("wall: place first")
        elif self._wall_range is None:
            self.stamp_depth_hint.setText("nothing behind")
        else:
            lo, hi = self._wall_range
            span = f"{hi:.2f}" if hi - lo < 0.05 else f"{lo:.2f}-{hi:.2f}"
            self.stamp_depth_hint.setText(f"wall {span} mm")

    def open_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open model", "", "STL models (*.stl)")
        if not path:
            return
        try:
            model = load_model(path)
        except Exception as exc:
            QMessageBox.critical(self, "LithoGen", f"Could not use this model:\n{exc}")
            return
        self._model, self._model_path = model, path
        self._placement = None
        self._result = None
        self.save_button.setEnabled(False)
        self.model_label.setText(os.path.basename(path))
        self._sync_stamp_controls()
        self.display_meshes(model)
        self.place_button.setChecked(True)
        self.statusBar().showMessage("Click the face of the model where the logo goes.")

    def clear_model(self) -> None:
        self.place_button.setChecked(False)
        self._model = self._model_path = self._placement = None
        self._result = None
        self.model_label.setText("none")
        self._sync_stamp_controls()
        self.generate_preview()

    def _arm_pick(self, armed: bool) -> None:
        self._picking = armed
        self._apply_interactor_style()
        if armed:
            self.vtk_widget.setCursor(Qt.CrossCursor)
            self.statusBar().showMessage("Click the face of the model where the logo goes.")
        else:
            self.vtk_widget.unsetCursor()

    def _on_left_press(self, _caller, _event) -> None:
        r"""
        The placement click: find the face under the pointer and sit the logo on it.
        """
        if not self._picking or self._model is None or self.actor is None:
            return
        x, y = self.interactor.GetEventPosition()
        if not self.picker.Pick(x, y, 0, self.renderer) or self.picker.GetActor() is not self.actor:
            self.statusBar().showMessage("That missed the model; click on one of its faces.")
            return
        cell = self.picker.GetCellId()
        normal = tuple(float(c) for c in self._model.face_normals()[cell])
        point = tuple(float(c) for c in self.picker.GetPickPosition())
        self._placement = (point, normal)
        self.stamp_offset_x.setValue(0.0)
        self.stamp_offset_y.setValue(0.0)
        self.place_button.setChecked(False)
        self._sync_stamp_controls()
        self._update_overlay()
        self.statusBar().showMessage(
            "Logo placed. Adjust rotation, offset and depth, then press Apply."
        )

    def _schedule_overlay(self) -> None:
        if self._model is not None and self._placement is not None:
            self._sync_stamp_controls()
            self._overlay_timer.start()

    def _stamp_tool_base(self):
        r"""
        The flat logo tool in face coordinates (z 0..1), cached while the logo
        settings hold; depth changes only restretch it.
        """
        settings = self._logo_settings()
        key = (repr(settings), self._image_path)
        if self._tool_cache[0] != key:
            self._tool_cache = (key, logo_tool(self._image_path, settings, 0.0, 1.0))
        return self._tool_cache[1]

    def _stamp_frame(self):
        point, normal = self._placement
        return face_frame(
            point, normal, self.stamp_rotation.value(),
            (self.stamp_offset_x.value(), self.stamp_offset_y.value()),
        )

    def _update_overlay(self) -> None:
        r"""
        Show the stand with the logo floating on it in amber; no boolean yet.
        """
        if self._model is None or self._placement is None or not self._image_path:
            return
        frame = self._stamp_frame()
        operation = self._stamp_operation()
        try:
            base = self._stamp_tool_base()
            thickness = None
            if operation == "cut":
                probe = probe_under(self._model, frame, base)
                thickness = probe["max_thickness"]
                self._wall_range = (
                    (probe["min_thickness"], thickness) if thickness is not None else None
                )
                self._show_wall_hint()
            local = respan(base, *tool_span(operation, self.stamp_depth.value(), thickness))
        except Exception as exc:
            self.statusBar().showMessage(f"Cannot build the logo: {exc}")
            return
        if self._stamp_active():
            # The applied result no longer matches the settings; Apply again to save.
            self._result = None
            self.save_button.setEnabled(False)
        self.display_meshes(self._model, transform(local, frame), reset_camera=False)

    def _stamp_kwargs(self) -> dict:
        point, normal = self._placement
        return dict(
            model=self._model,
            image_path=self._image_path,
            settings=self._logo_settings(),
            point=point,
            normal=normal,
            operation=self._stamp_operation(),
            depth=self.stamp_depth.value(),
            rotation_deg=self.stamp_rotation.value(),
            offset=(self.stamp_offset_x.value(), self.stamp_offset_y.value()),
        )

    def _on_stamped(self, result) -> None:
        QApplication.restoreOverrideCursor()
        self.badge.stop()
        self._result = result
        self.generate_button.setEnabled(True)
        self.save_button.setEnabled(True)
        self._sync_stamp_controls()
        stats = result.stats
        what = {"engrave": "engraved", "emboss": "embossed", "cut": "cut through"}[self._stamp_operation()]
        lines = [
            f"model      {os.path.basename(self._model_path)}",
            f"logo       {what}, {result.depth_mm:.2f} mm",
            f"mesh       {result.mesh.triangle_count():,} triangles",
            f"check      {'watertight' if stats.get('watertight') else 'NOT watertight'}",
            f"volume     {stats.get('volume_mm3', 0.0) / 1000.0:.2f} cm3",
        ]
        self.info_label.setText("\n".join(lines))
        self.info_label.setVisible(True)
        self.display_meshes(result.mesh, reset_camera=False)
        if result.flat:
            self.statusBar().showMessage("Logo applied. Save as... to export the model.")
        else:
            self.statusBar().showMessage(
                "Logo applied, but the face is not flat under all of it, or the logo runs "
                "off the edge: check the result before printing."
            )

    def display_meshes(self, mesh, overlay=None, reset_camera: bool = True) -> None:
        r"""
        Show a mesh, optionally with the logo tool floating on it in amber.

        :param mesh: the main mesh; picking works on it
        :param overlay: optional second mesh drawn semi-transparent
        :param reset_camera: frame the view on the mesh
        """
        normals = vtk.vtkPolyDataNormals()
        normals.SetInputData(mesh_to_polydata(mesh))
        normals.SplittingOn()
        normals.SetFeatureAngle(35.0)
        normals.ConsistencyOff()
        normals.Update()
        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(normals.GetOutputPort())

        self.actor = vtk.vtkActor()
        self.actor.SetMapper(mapper)
        prop = self.actor.GetProperty()
        prop.SetColor(*MODEL_RGB)
        prop.SetOpacity(self.opacity.value() / 100.0)
        prop.SetSpecular(0.25)
        prop.SetSpecularPower(20)

        self.renderer.RemoveAllViewProps()
        self.renderer.AddActor(self.actor)
        self.overlay_actor = None
        if overlay is not None:
            tool_mapper = vtk.vtkPolyDataMapper()
            tool_mapper.SetInputData(mesh_to_polydata(overlay))
            self.overlay_actor = vtk.vtkActor()
            self.overlay_actor.SetMapper(tool_mapper)
            self.overlay_actor.PickableOff()
            self.overlay_actor.GetProperty().SetColor(*as_rgb(AMBER))
            self.overlay_actor.GetProperty().SetOpacity(0.75)
            self.renderer.AddActor(self.overlay_actor)

        if reset_camera:
            bounds = self.actor.GetBounds()
            self._model_centre = (
                (bounds[0] + bounds[1]) / 2.0,
                (bounds[2] + bounds[3]) / 2.0,
                (bounds[4] + bounds[5]) / 2.0,
            )
            span = max(bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4])
            self._light_reach = 2.0 * (span or 100.0)
            self.renderer.ResetCamera()
        self._update_light()
        self.vtk_widget.GetRenderWindow().Render()

    def _on_mode_changed(self, _index: int) -> None:
        if self._image_path:
            self.generate_preview()

    def _apply_interactor_style(self, *_args) -> None:
        r"""
        Swap between trackball (drag to turn) and joystick (click to spin)
        """
        if self._picking:
            # While waiting for the placement click, the mouse must not move the camera.
            self.interactor.SetInteractorStyle(vtk.vtkInteractorStyleUser())
            return
        drag = self.rotation_mode.currentIndex() == 1
        speed = self.rotation_speed.value()

        if drag:
            style = vtk.vtkInteractorStyleTrackballCamera()
            style.SetMotionFactor(10.0 * speed)
            self.interactor.SetTimerDuration(10)
        else:
            style = vtk.vtkInteractorStyleJoystickCamera()
            self.interactor.SetTimerDuration(max(1, min(100, round(10 / speed))))
        self.interactor.SetInteractorStyle(style)

    def _reset_view(self) -> None:
        camera = self.renderer.GetActiveCamera()
        cx, cy, cz = self._model_centre
        camera.SetFocalPoint(cx, cy, cz)
        camera.SetPosition(cx, cy, cz + max(self._light_reach, 1.0))
        camera.SetViewUp(0.0, 1.0, 0.0)
        self.renderer.ResetCamera()
        self.renderer.ResetCameraClippingRange()
        self.vtk_widget.GetRenderWindow().Render()

    def _on_opacity_changed(self, value: int) -> None:
        self.opacity_label.setText(f"{value}%")
        self.opacity_label.setMinimumWidth(38)
        if self.actor is not None:
            self.actor.GetProperty().SetOpacity(value / 100.0)
            self.vtk_widget.GetRenderWindow().Render()

    def open_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open image", "", "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)"
        )
        if not path:
            return
        try:
            self._image_shape = load_grayscale(path).shape
        except Exception as exc:
            QMessageBox.critical(self, "LithoGen", f"Could not open the image:\n{exc}")
            return
        self._image_path = path
        self.image_label.setText(os.path.basename(path))
        self.generate_button.setEnabled(True)
        self._set_settings_enabled(True)
        self._refresh_radius_limits()
        self.generate_preview()

    def current_settings(self) -> LithophaneSettings:
        if self.tabs.currentIndex() == 1:
            return self._logo_settings()
        return self._lithophane_settings()

    def _logo_settings(self) -> LithophaneSettings:
        radius = self.logo_curve_radius.value()
        relief = self.logo_relief.isChecked()
        return LithophaneSettings(
            pitch_mm=self.logo_pitch.value(),
            longest_mm=self.logo_longest.value(),
            max_mm=self.logo_thickness.value(),
            min_mm=self.logo_min_mm.value() if relief else self.logo_thickness.value() / 2,
            cutout=True,
            bg_threshold=self.bg_threshold.value(),
            bg_color=self.bg_color.text().strip() if self.bg_color_on.isChecked() else None,
            bg_tolerance=self.bg_tolerance.value(),
            relief=relief,
            min_island_mm2=self.min_island.value(),
            mirror=self.logo_mirror.isChecked(),
            curve_radius=radius if radius > 0 else None,
        )

    def _lithophane_settings(self) -> LithophaneSettings:
        radius = self.curve_radius.value()
        return LithophaneSettings(
            pitch_mm=self.pitch.value(),
            longest_mm=self.longest.value(),
            min_mm=self.min_mm.value(),
            max_mm=self.max_mm.value(),
            curve=self.curve.currentText(),
            autolevel=self.autolevel.isChecked(),
            contrast=self.contrast.value(),
            smooth_sigma=self.smooth.value(),
            sharpen=self.sharpen.value(),
            invert=self.invert.isChecked(),
            mirror=self.mirror.isChecked(),
            border_mm=self.border.value(),
            curve_radius=radius if radius > 0 else None,
            back_segments=self.back_segments.value() or None,
        )

    def generate_preview(self) -> None:
        if not self._image_path or (self._worker and self._worker.isRunning()):
            return
        settings = self.current_settings()
        try:
            settings.validate()
        except ValueError as exc:
            QMessageBox.warning(self, "LithoGen", str(exc))
            return

        if self._stamp_active() and self._placement is None:
            self.display_meshes(self._model)
            self.statusBar().showMessage("Press Place on model, then click where the logo goes.")
            return

        self.generate_button.setEnabled(False)
        self.save_button.setEnabled(False)
        self.statusBar().showMessage("Generating...")
        self.badge.start()
        QApplication.setOverrideCursor(Qt.WaitCursor)

        if self._stamp_active():
            self.apply_button.setEnabled(False)
            self._worker = StampWorker(**self._stamp_kwargs())
            self._worker.finished_ok.connect(self._on_stamped)
            self._worker.failed.connect(self._on_failed)
            self._worker.start()
            return

        self._worker = GenerateWorker(self._image_path, self._preview_stl, settings)
        self._worker.finished_ok.connect(self._on_generated)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_generated(self, result) -> None:
        QApplication.restoreOverrideCursor()
        self.badge.stop()
        self._result = result
        self.generate_button.setEnabled(True)
        self.save_button.setEnabled(True)
        self.info_label.setText(result.summary())
        self.info_label.setVisible(True)
        self.statusBar().showMessage(
            f"{result.mesh.triangle_count():,} triangles in {result.elapsed_s:.2f} s"
        )
        self.display_stl(self._preview_stl)

    def _on_failed(self, message: str) -> None:
        QApplication.restoreOverrideCursor()
        self.badge.stop()
        self.generate_button.setEnabled(True)
        if self._model is not None:
            self._sync_stamp_controls()
        self.statusBar().showMessage("Generation failed.")
        QMessageBox.critical(self, "LithoGen", f"Generation failed:\n{message}")

    def save_as(self) -> None:
        if not self._result or not self._image_path:
            return
        if self._stamp_active() and self._model_path:
            suggested = os.path.splitext(os.path.basename(self._model_path))[0] + "_logo.3mf"
        else:
            suggested = os.path.splitext(os.path.basename(self._image_path))[0] + ".3mf"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save lithophane", suggested, "3MF (*.3mf);;STL (*.stl)"
        )
        if not path:
            return
        from lithogen import write_mesh

        try:
            write_mesh(self._result.mesh, path, name=os.path.basename(path))
        except Exception as exc:
            QMessageBox.critical(self, "LithoGen", f"Could not save:\n{exc}")
            return
        self.statusBar().showMessage(
            f"Saved {path} ({os.path.getsize(path) / 1e6:.2f} MB)"
        )

    def display_stl(self, file_path: str) -> None:
        r"""
        Load an STL into the viewer and frame it
        :param file_path: path to the STL
        """
        reader = vtk.vtkSTLReader()
        reader.SetFileName(file_path)

        normals = vtk.vtkPolyDataNormals()
        normals.SetInputConnection(reader.GetOutputPort())
        normals.ConsistencyOn()
        normals.SplittingOff()
        normals.Update()

        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(normals.GetOutputPort())

        self.actor = vtk.vtkActor()
        self.actor.SetMapper(mapper)
        prop = self.actor.GetProperty()
        prop.SetColor(*MODEL_RGB)
        prop.SetOpacity(self.opacity.value() / 100.0)
        prop.SetSpecular(0.25)
        prop.SetSpecularPower(20)

        bounds = self.actor.GetBounds()
        self._model_centre = (
            (bounds[0] + bounds[1]) / 2.0,
            (bounds[2] + bounds[3]) / 2.0,
            (bounds[4] + bounds[5]) / 2.0,
        )
        span = max(bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4])
        self._light_reach = 2.0 * (span or 100.0)

        self.renderer.RemoveAllViewProps()
        self.renderer.AddActor(self.actor)
        self.renderer.ResetCamera()
        self._update_light()
        self.vtk_widget.GetRenderWindow().Render()

    @staticmethod
    def _enable_depth_peeling(render_window) -> None:
        r"""
        Order-independent transparency; needs alpha bit planes and no multisampling
        :param render_window: the VTK render window
        """
        render_window.SetAlphaBitPlanes(1)
        render_window.SetMultiSamples(0)

    def _add_lights(self) -> None:
        self.key_light = vtk.vtkLight()
        self.key_light.SetLightTypeToSceneLight()
        self.key_light.SetIntensity(1.0)
        self.key_light.SetColor(*BACKLIGHT_RGB)
        self.renderer.AddLight(self.key_light)
        self._update_light()

        fill = vtk.vtkLight()
        fill.SetLightTypeToCameraLight()
        fill.SetPosition(0.4, 0.4, 1)
        fill.SetFocalPoint(0, 0, 0)
        fill.SetIntensity(0.35)
        self.renderer.AddLight(fill)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.interactor.Initialize()

    def closeEvent(self, event):  # noqa: N802
        if self._worker and self._worker.isRunning():
            self._worker.wait(5000)
        self.vtk_widget.GetRenderWindow().Finalize()
        self.interactor.TerminateApp()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    apply_theme(app)
    window = LithoGenWindow()
    window.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())

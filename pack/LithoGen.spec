# -*- mode: python ; coding: utf-8 -*-
# Copyright (C) 2026 MekaElectronics
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software under the GNU General Public License v3 or later; see LICENSE.
#
# PyInstaller spec: one folder, two programs sharing the same libraries.
#   LithoGen      the desktop app (no console window)
#   lithogen-cli  the command line tool
# Build it with:  python pack/build.py

import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ICON = os.path.join(ROOT, "lithogen", "resources", "gui", "Icon.ico")

# The theme, palette, help texts, icon and 3MF templates are read from files at
# run time, so they travel next to the code, at the same relative path.
# resources/md holds the README's pictures, which the app never reads.
datas = [
    (os.path.join(ROOT, "lithogen", "resources", part), os.path.join("lithogen", "resources", part))
    for part in ("gui", "3mf")
]
binaries = []
hiddenimports = []

# manifold3d (logo booleans) ships a compiled library its import alone does not reveal.
for part, into in zip(collect_all("manifold3d"), (datas, binaries, hiddenimports)):
    into += part

# Not used by the app; leaving them out keeps the folder smaller. Without
# matplotlib the CLI's --preview prints a note and carries on.
excludes = [
    "matplotlib",
    "tkinter",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "trimesh",
    "PyQt5.QtWebEngine",
    "PyQt5.QtWebEngineCore",
    "PyQt5.QtWebEngineWidgets",
    "PyQt5.QtQml",
    "PyQt5.QtQuick",
    "PyQt5.QtMultimedia",
    "PyQt5.QtBluetooth",
    "PyQt5.QtSql",
    "PyQt5.QtTest",
]

gui = Analysis(
    [os.path.join(ROOT, "gui.py")],
    pathex=[ROOT],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=excludes,
)
cli = Analysis(
    [os.path.join(ROOT, "LithoGen.py")],
    pathex=[ROOT],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=excludes + ["PyQt5", "vtk", "vtkmodules"],
)

gui_exe = EXE(
    PYZ(gui.pure),
    gui.scripts,
    [],
    exclude_binaries=True,
    name="LithoGen",
    console=False,
    icon=ICON if sys.platform != "darwin" else None,
)
cli_exe = EXE(
    PYZ(cli.pure),
    cli.scripts,
    [],
    exclude_binaries=True,
    name="lithogen-cli",
    console=True,
    icon=ICON if sys.platform != "darwin" else None,
)

COLLECT(
    gui_exe, gui.binaries, gui.datas,
    cli_exe, cli.binaries, cli.datas,
    name="LithoGen",
)

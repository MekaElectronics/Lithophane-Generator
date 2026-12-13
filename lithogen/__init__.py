# Copyright (C) 2026 MekaElectronics
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software under the GNU General Public License v3 or later; see LICENSE.
r"""
LithoGen - turn images into printable lithophanes.
"""

from __future__ import annotations

__version__ = "1.2.0"

from .core import (
    LithophaneResult,
    LithophaneSettings,
    curve_radius_limit,
    generate,
    settings_dict,
)
from .geometry import Mesh, build_mesh, check_watertight, min_curve_radius
from .imaging import load_grayscale, prepare
from .stamp import (
    OPERATIONS,
    StampResult,
    check_flat_under,
    combine,
    face_frame,
    load_model,
    logo_tool,
    probe_under,
    respan,
    stamp_logo,
    wall_thickness,
)
from .tone import add_border, tone_to_thickness
from .writers import write_3mf, write_binary_stl, write_mesh

__all__ = [
    "OPERATIONS",
    "StampResult",
    "LithophaneResult",
    "LithophaneSettings",
    "Mesh",
    "add_border",
    "build_mesh",
    "check_flat_under",
    "check_watertight",
    "combine",
    "curve_radius_limit",
    "face_frame",
    "generate",
    "load_grayscale",
    "load_model",
    "logo_tool",
    "min_curve_radius",
    "prepare",
    "probe_under",
    "respan",
    "settings_dict",
    "stamp_logo",
    "tone_to_thickness",
    "wall_thickness",
    "write_3mf",
    "write_binary_stl",
    "write_mesh",
]

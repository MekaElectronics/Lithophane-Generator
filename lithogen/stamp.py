# Copyright (C) 2026 MekaElectronics
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software under the GNU General Public License v3 or later; see LICENSE.
r"""
Put a logo onto an existing model: engrave it, emboss it or cut it through.

The logo comes from the cut-out pipeline as a closed, flat extrusion. It is
placed on a flat face of the model with a local frame, then combined with the
model by a mesh boolean (manifold3d).
"""

from __future__ import annotations

import math
import struct

import numpy as np

from .core import LithophaneSettings, generate
from .geometry import Mesh, check_watertight

OPERATIONS = ("engrave", "emboss", "cut")
EPS_MM = 0.2  # how far the tool pokes out past the surface, so no faces are coplanar
CUT_MARGIN_MM = 0.3  # extra depth past the far wall when cutting through
FLAT_TOLERANCE_MM = 0.1
MERGE_DECIMALS = 5


def _manifold3d():
    try:
        import manifold3d
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "putting a logo on a model needs manifold3d: pip install manifold3d"
        ) from exc
    return manifold3d


# ------------------------------------------------------------------ loading

def _read_stl_triangles(path: str) -> np.ndarray:
    r"""
    Read the triangles of a binary or ASCII STL.

    :param path: STL file
    :return: (F, 3, 3) float64 array
    """
    with open(path, "rb") as fh:
        data = fh.read()

    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if 84 + count * 50 == len(data):
            records = np.frombuffer(data, dtype=np.uint8, count=count * 50, offset=84)
            records = records.reshape(count, 50)[:, 12:48].copy()
            return records.view("<f4").reshape(count, 3, 3).astype(np.float64)

    text = data.decode("utf-8", errors="replace")
    if "vertex" not in text:
        raise ValueError(f"{path} is not a readable STL file")
    coords = [
        line.split()[1:4]
        for line in text.splitlines()
        if line.lstrip().startswith("vertex")
    ]
    tris = np.asarray(coords, dtype=np.float64)
    if tris.shape[0] % 3:
        raise ValueError(f"{path} is a damaged ASCII STL")
    return tris.reshape(-1, 3, 3)


def load_model(path: str) -> Mesh:
    r"""
    Load an STL model and weld its corners into a shared-vertex mesh.

    :param path: STL file
    :return: the model
    """
    if not path.lower().endswith(".stl"):
        raise ValueError("only STL models are supported")
    tris = _read_stl_triangles(path)
    if tris.size == 0:
        raise ValueError(f"{path} contains no triangles")

    flat = np.round(tris.reshape(-1, 3), MERGE_DECIMALS)
    vertices, inverse = np.unique(flat, axis=0, return_inverse=True)
    faces = inverse.reshape(-1, 3)
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    mesh = Mesh(vertices.astype(np.float32), faces[keep].astype(np.int32))

    stats = check_watertight(mesh)
    if not stats["watertight"]:
        raise ValueError(
            f"{path} is not watertight ({stats['boundary_edges']} open and "
            f"{stats['nonmanifold_edges']} non-manifold edges): repair it in your "
            "slicer or CAD tool first, then try again"
        )
    if stats["volume_mm3"] < 0:
        mesh = Mesh(mesh.vertices, mesh.faces[:, ::-1].copy())
    return mesh


# ------------------------------------------------------------------ placement

def face_frame(point,normal,rotation_deg: float = 0.0,offset: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    r"""
    Local frame sitting on a face: z out of the face, y "up", x to the right
    as seen from outside, so the logo reads the right way round.

    :param point: point on the face
    :param normal: outward face normal
    :param rotation_deg: turn of the logo about the normal, counter-clockwise
    :param offset: shift along the face, in mm, right and up before the turn
    :return: 4x4 matrix from local to model coordinates
    """
    z = np.asarray(normal, dtype=np.float64)
    z /= np.linalg.norm(z)
    up = np.array([0.0, 0.0, 1.0])
    if abs(z @ up) > 0.95:
        up = np.array([0.0, 1.0, 0.0])
    y = up - (up @ z) * z
    y /= np.linalg.norm(y)
    x = np.cross(y, z)

    origin = np.asarray(point, dtype=np.float64) + offset[0] * x + offset[1] * y
    t = math.radians(rotation_deg)
    xr = math.cos(t) * x + math.sin(t) * y
    yr = -math.sin(t) * x + math.cos(t) * y

    frame = np.eye(4)
    frame[:3, 0], frame[:3, 1], frame[:3, 2], frame[:3, 3] = xr, yr, z, origin
    return frame


def transform(mesh: Mesh, frame: np.ndarray) -> Mesh:
    r"""
    Move a mesh by a 4x4 frame.

    :param mesh: mesh in local coordinates
    :param frame: local-to-model matrix
    :return: the moved mesh
    """
    v = mesh.vertices.astype(np.float64) @ frame[:3, :3].T + frame[:3, 3]
    return Mesh(v.astype(np.float32), mesh.faces)


# ------------------------------------------------------------------ rays

def _ray_hits(mesh: Mesh, origin: np.ndarray, direction: np.ndarray, tris: np.ndarray | None = None) -> np.ndarray:
    r"""
    Distances along one ray to every triangle it crosses (Moller-Trumbore).

    :param mesh: the model
    :param origin: ray start
    :param direction: unit direction
    :param tris: optional (F, 3, 3) subset of the model's triangles to test
    :return: sorted positive distances
    """
    if tris is None:
        tris = mesh.expand().astype(np.float64)
    e1 = tris[:, 1] - tris[:, 0]
    e2 = tris[:, 2] - tris[:, 0]
    p = np.cross(direction, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.zeros_like(det)
    inv[ok] = 1.0 / det[ok]
    s = origin - tris[:, 0]
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ direction) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-6)
    t = np.sort(t[hit])
    # A ray through an edge or corner hits every triangle sharing it at the
    # same distance; count that crossing once.
    if t.size > 1:
        t = t[np.concatenate([[True], np.diff(t) > 1e-5])]
    return t


def wall_thickness(model: Mesh, point, normal) -> float | None:
    r"""
    How thick the model is straight behind a point on its surface.

    :param model: the model
    :param point: point on the surface
    :param normal: outward normal there
    :return: thickness in mm, or None if nothing is behind
    """
    n = np.asarray(normal, dtype=np.float64)
    n /= np.linalg.norm(n)
    start = np.asarray(point, dtype=np.float64) - n * 1e-3
    hits = _ray_hits(model, start, -n)
    return float(hits[0] + 1e-3) if hits.size else None


def probe_under(model: Mesh, frame: np.ndarray, tool: Mesh, samples: int = 600) -> dict:
    r"""
    Look straight into the model at points spread over the logo's footprint.

    Each ray starts just above the face and points into the model: its first
    hit should be the face itself (flat check), and the next one is the back
    of the wall there, which gives the local thickness. A wall with a curved
    or sloped back is thicker in some places than under the click.

    :param model: the model
    :param frame: where the logo sits
    :param tool: the logo tool in local coordinates (only its outline is used)
    :param samples: how many logo points to test
    :return: dict with flat, max_thickness and min_thickness (None if unknown)
    """
    xy = np.unique(np.round(tool.vertices[:, :2].astype(np.float64), 3), axis=0)
    if xy.shape[0] > samples:
        xy = xy[np.linspace(0, xy.shape[0] - 1, samples).astype(int)]

    lift = 2.0
    down = -frame[:3, 2]
    local = np.column_stack([xy, np.full(xy.shape[0], lift)])
    starts = local @ frame[:3, :3].T + frame[:3, 3]

    # Only triangles near the rays can be hit: keep those whose box meets the
    # box swept by the rays through the whole model.
    lo_m, hi_m = model.bounds()
    reach = float(np.linalg.norm(hi_m - lo_m)) + 2.0 * lift
    ends = starts + down * reach
    lo = np.minimum(starts.min(axis=0), ends.min(axis=0)) - 1e-3
    hi = np.maximum(starts.max(axis=0), ends.max(axis=0)) + 1e-3
    tris = model.expand().astype(np.float64)
    near = np.all((tris.max(axis=1) >= lo) & (tris.min(axis=1) <= hi), axis=1)
    tris = tris[near]

    flat = True
    thickness = []
    for start in starts:
        hits = _ray_hits(model, start, down, tris)
        if hits.size == 0 or abs(hits[0] - lift) > FLAT_TOLERANCE_MM:
            flat = False
            continue
        if hits.size >= 2:
            thickness.append(hits[1] - hits[0])

    return {
        "flat": flat,
        "max_thickness": float(max(thickness)) if thickness else None,
        "min_thickness": float(min(thickness)) if thickness else None,
    }


def check_flat_under(model: Mesh, frame: np.ndarray, tool: Mesh, samples: int = 600) -> bool:
    r"""
    True if the face is flat and present under the whole logo.

    :param model: the model
    :param frame: where the logo sits
    :param tool: the logo tool in local coordinates
    :param samples: how many logo points to test
    :return: whether every tested point lies on the face plane
    """
    return probe_under(model, frame, tool, samples)["flat"]


# ------------------------------------------------------------------ the tool

def logo_tool(image_path: str, settings: LithophaneSettings, z_from: float, z_to: float) -> Mesh:
    r"""
    The logo as a flat solid, centred on the origin, spanning z_from..z_to.

    :param image_path: logo image
    :param settings: cut-out settings; size, pitch and background come from here
    :param z_from: bottom of the tool, local z
    :param z_to: top of the tool, local z
    :return: tool mesh in local coordinates
    """
    height = z_to - z_from
    if height <= 0:
        raise ValueError("the logo tool needs a positive height")
    flat = settings.replace(
        cutout=True, relief=False, curve_radius=None, mirror=False,
        border_mm=0.0, max_mm=height, min_mm=height / 2.0,
    )
    result = generate(image_path, None, flat, validate=False, verbose=False)
    lo, hi = result.mesh.bounds()
    shift = np.array([-(lo[0] + hi[0]) / 2.0, -(lo[1] + hi[1]) / 2.0, z_from], dtype=np.float32)
    return Mesh(result.mesh.vertices + shift, result.mesh.faces)


def respan(tool: Mesh, z_from: float, z_to: float) -> Mesh:
    r"""
    The same flat logo tool stretched to a new z range, without rebuilding it.

    :param tool: flat logo tool, from logo_tool
    :param z_from: new bottom, local z
    :param z_to: new top, local z
    :return: the restretched tool
    """
    z = tool.vertices[:, 2].astype(np.float64)
    lo, hi = float(z.min()), float(z.max())
    v = tool.vertices.copy()
    v[:, 2] = (z_from + (z - lo) / (hi - lo) * (z_to - z_from)).astype(np.float32)
    return Mesh(v, tool.faces)


def tool_span(operation: str, depth: float, thickness: float | None = None) -> tuple[float, float]:
    r"""
    Local z range of the tool for an operation.

    :param operation: engrave, emboss or cut
    :param depth: engrave depth or emboss height, mm
    :param thickness: thickest wall under the logo, needed for cut
    :return: (z_from, z_to)
    """
    if operation == "engrave":
        return -depth, EPS_MM
    if operation == "emboss":
        return -EPS_MM, depth
    if operation == "cut":
        if not thickness:
            raise ValueError("nothing behind this point to cut through")
        return -(thickness + CUT_MARGIN_MM), EPS_MM
    raise ValueError(f"operation must be one of {OPERATIONS}")


# ------------------------------------------------------------------ boolean

def _to_manifold(mesh: Mesh):
    m3d = _manifold3d()
    solid = m3d.Manifold(m3d.Mesh(
        vert_properties=np.ascontiguousarray(mesh.vertices, dtype=np.float32),
        tri_verts=np.ascontiguousarray(mesh.faces, dtype=np.uint32),
    ))
    if solid.status() != m3d.Error.NoError:
        raise ValueError(f"the mesh is not a closed solid ({solid.status()})")
    return solid


def combine(model: Mesh, tool: Mesh, operation: str) -> Mesh:
    r"""
    Subtract the tool from the model (engrave, cut) or add it (emboss).

    :param model: the model
    :param tool: the placed tool, in model coordinates
    :param operation: engrave, emboss or cut
    :return: the combined mesh
    """
    if operation not in OPERATIONS:
        raise ValueError(f"operation must be one of {OPERATIONS}")
    a, b = _to_manifold(model), _to_manifold(tool)
    out = a + b if operation == "emboss" else a - b
    if out.is_empty():
        raise ValueError("nothing is left after the boolean")
    mesh = out.to_mesh()
    return Mesh(
        np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3].copy(),
        np.asarray(mesh.tri_verts, dtype=np.int32).copy(),
    )


class StampResult:
    r"""
    The model with its logo, and what went into it.
    """

    def __init__(self, mesh: Mesh, tool: Mesh, flat: bool, depth_mm: float, stats: dict):
        self.mesh = mesh
        self.tool = tool
        self.flat = flat
        self.depth_mm = depth_mm
        self.stats = stats

    def __repr__(self) -> str:
        return (
            f"StampResult({self.mesh.triangle_count():,} triangles, depth {self.depth_mm:.2f} mm, "
            f"flat={self.flat}, watertight={self.stats.get('watertight')})"
        )


def stamp_logo(
    model: Mesh,
    image_path: str,
    settings: LithophaneSettings,
    point,
    normal,
    operation: str = "engrave",
    depth: float = 0.8,
    rotation_deg: float = 0.0,
    offset: tuple[float, float] = (0.0, 0.0),
) -> StampResult:
    r"""
    Put a logo on a flat face of a model.

    :param model: the model, from load_model
    :param image_path: logo image
    :param settings: cut-out settings for the logo (size, pitch, background)
    :param point: point on the face
    :param normal: outward face normal
    :param operation: engrave, emboss or cut
    :param depth: engrave depth or emboss height in mm; ignored for cut
    :param rotation_deg: turn of the logo about the normal
    :param offset: shift along the face in mm
    :return: the result
    """
    frame = face_frame(point, normal, rotation_deg, offset)
    base = logo_tool(image_path, settings, 0.0, 1.0)
    probe = probe_under(model, frame, base)
    # Cut to the thickest wall under the logo, not just under the click,
    # so a curved or sloped back is cut through everywhere.
    thickness = probe["max_thickness"] if operation == "cut" else None
    z_from, z_to = tool_span(operation, depth, thickness)
    local = respan(base, z_from, z_to)
    placed = transform(local, frame)
    mesh = combine(model, placed, operation)
    return StampResult(
        mesh=mesh,
        tool=placed,
        flat=probe["flat"],
        depth_mm=thickness if operation == "cut" else depth,
        stats=check_watertight(mesh),
    )

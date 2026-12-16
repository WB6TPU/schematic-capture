"""Grid and orientation helpers shared by the model, netlister and UI.

All schematic coordinates are integers in scene units. Every pin and wire end
sits on a multiple of GRID, which makes connection tests exact.

Orientation: a component is first mirrored left-right (if ``mirror``), then
rotated clockwise on screen (y grows downwards) by ``rotation`` degrees.
"""

from __future__ import annotations

GRID = 10

Point = tuple[int, int]


def snap(value: float, grid: int = GRID) -> int:
    """Round a coordinate to the nearest grid line."""
    return int(round(value / grid)) * grid


def snap_point(x: float, y: float, grid: int = GRID) -> Point:
    return snap(x, grid), snap(y, grid)


def normalize_rotation(rotation: int) -> int:
    rotation %= 360
    if rotation % 90:
        raise ValueError(f"rotation must be a multiple of 90, got {rotation}")
    return rotation


def orient(x: float, y: float, rotation: int = 0, mirror: bool = False) -> tuple[float, float]:
    """Apply mirror then clockwise rotation to a symbol-local point."""
    if mirror:
        x = -x
    r = normalize_rotation(rotation)
    if r == 0:
        return x, y
    if r == 90:
        return -y, x
    if r == 180:
        return -x, -y
    return y, -x  # 270


def orientation_matrix(rotation: int = 0, mirror: bool = False) -> tuple[float, float, float, float]:
    """Linear map as (m11, m12, m21, m22) in Qt's QTransform convention.

    x' = m11*x + m21*y, y' = m12*x + m22*y
    """
    m11, m12 = orient(1, 0, rotation, mirror)
    m21, m22 = orient(0, 1, rotation, mirror)
    return m11, m12, m21, m22


def point_on_segment(p: Point, a: Point, b: Point, *, interior_only: bool = False) -> bool:
    """True if p lies on the straight segment a-b (any angle, integer exact)."""
    (px, py), (ax, ay), (bx, by) = p, a, b
    cross = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
    if cross != 0:
        return False
    if not (min(ax, bx) <= px <= max(ax, bx) and min(ay, by) <= py <= max(ay, by)):
        return False
    if interior_only and (p == a or p == b):
        return False
    return True

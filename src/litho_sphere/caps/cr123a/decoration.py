"""Decorations of the CR123A lid's outer wall (`lid_pattern`).

"batte": the pattern of Batte's decorated lid (his tappo_decorato.py, the
04/12 drawing), from the bed up: a scalloped rim (festoon) with a 45 deg
chamfer above it, a row of beads, a band of fleurs-de-lis with 4-point stars
between them, a second row of beads. His drawing is scaled as a whole
(relief heights too, so the flanks keep his printable slopes, <= ~45 deg) so
that it fills the lid's straight wall, from the rim to the fillet: more
thread turns = a taller lid = a larger pattern. Around the lid (wider than
his) there are as many lilies / beads / scallops as fit at about his spacing.

Coordinates: `u` along the circumference and `z` up from the rim, in mm of
his drawing ("design" units); `relief()` converts from the lid's.
"""

from __future__ import annotations

import math
from itertools import pairwise

import numpy as np

PATTERNS = ("none", "batte")

# Batte's drawing (design units, z from the bed).
DESIGN_TOP = 10.4  # his decoration ends here (the shoulder starts): = our wall top
FESTOON_H, FESTOON_R, FESTOON_A = 1.0, 0.8, 0.35  # straight part, how far it sticks out, scallop depth
FESTOON_PERIOD = 2.6  # one scallop
_CIRC = 85.7  # his lid's circumference in design units (6 lilies, 48 + 54 beads)
LILY_PERIOD = _CIRC / 6
BEADS = [(2.75, 0.62, 0.45, _CIRC / 48), (9.55, 0.55, 0.4, _CIRC / 54)]  # z, radius, height, spacing
BAND = (3.7, 8.7)  # band of the lilies


def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def _curve(pts, n: int = 30) -> np.ndarray:
    """Smooth polyline (Catmull-Rom) through the points."""
    p = np.array(pts, float)
    p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for t in np.linspace(0, 1, n, endpoint=False):
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t**3))
    out.append(p[-2])
    return np.array(out)


# Right half (u >= 0) of the lily: curled side petal and foot.
PETAL = _curve([(0.7, 5.45), (1.45, 6.2), (2.3, 7.15), (3.2, 7.6), (3.9, 7.15), (3.9, 6.35),
                (3.35, 5.95)])
FOOT = _curve([(0.4, 4.9), (1.05, 4.35), (1.8, 4.25), (2.2, 4.6)])


def _stroke(p: np.ndarray, q: np.ndarray, r0: float, r1: float) -> np.ndarray:
    """Signed distance (> 0 inside) from a stroke along polyline q whose
    radius goes from r0 (start) to r1 (end). Loops over q's segments."""
    length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
    best = np.full(p.shape[:-1], -1e9)
    for k, (a, b) in enumerate(pairwise(q)):
        ab = b - a
        t = np.clip(((p - a) @ ab) / (ab @ ab), 0, 1)
        d = np.linalg.norm(p - (a + t[..., None] * ab), axis=-1)
        r = r0 + (r1 - r0) * (length[k] + t * (length[k + 1] - length[k])) / length[-1]
        best = np.maximum(best, r - d)
    return best


def _lily_band(us: np.ndarray, z: np.ndarray, w: float) -> np.ndarray:
    """Lily + stars band, us = position in a sector of width w (lily at 0)."""
    p = np.stack(np.broadcast_arrays(np.abs(us), z), -1)  # the lily is symmetric
    h = np.zeros(p.shape[:-1])

    def ramp(sd, hh):  # flanks with slope <= ~0.95 (printable)
        return hh * _smooth(0, 1.5 * hh, sd)

    # centre petal: a drop pointing up, with a groove
    zl0, zl1 = 5.2, 8.6
    s = np.clip((z - zl0) / (zl1 - zl0), 0, 1)
    hw = 1.6 * np.sin(np.pi * s**0.6) * (1 - 0.3 * s)
    sd = np.minimum(hw - np.abs(us), np.minimum(z - zl0, zl1 - z) * 0.9)
    h = np.maximum(h, ramp(sd, 0.6))
    h -= (0.2 * _smooth(0.0, 0.22, 0.22 - np.abs(us)) * _smooth(6.0, 6.5, z)
          * _smooth(8.1, 7.5, z))
    # curled side petals and feet
    h = np.maximum(h, ramp(_stroke(p, PETAL, 0.85, 0.42), 0.5))
    h = np.maximum(h, ramp(_stroke(p, FOOT, 0.5, 0.33), 0.4))
    # band tying the petals, stem below
    sd = np.minimum(2.0 - np.abs(us), 0.62 - np.abs(z - 5.2))
    h = np.maximum(h, 0.5 * _smooth(0, 0.72, sd))
    sd = np.minimum(0.5 - np.abs(us), np.minimum(z - 3.9, 5.0 - z))
    h = np.maximum(h, ramp(sd, 0.45))
    # 4-point star between the lilies (astroid, blunt points)
    sx, sz, a = w / 2 - np.abs(us), z - 6.35, 1.7
    st = 1 - ((np.sqrt(sx * sx + 0.012) / a) ** (2 / 3) + (np.sqrt(sz * sz + 0.012) / a) ** (2 / 3))
    h = np.maximum(h, 0.5 * _smooth(0, 0.55, st))
    return h * _smooth(BAND[0] - 0.4, BAND[0], z) * _smooth(BAND[1] + 0.4, BAND[1], z)


class Layout:
    """Batte's pattern around a lid of `radius`, scaled to fill a straight
    wall `height` mm tall: scale `k`, number of lilies / beads / scallops."""

    def __init__(self, radius: float, height: float) -> None:
        self.k = height / DESIGN_TOP
        circ = 2 * math.pi * radius / self.k  # design units
        self.lilies = max(1, round(circ / LILY_PERIOD))
        self.lily_w = circ / self.lilies
        self.beads = [(z, r, hb, max(1, round(circ / sp))) for z, r, hb, sp in BEADS]
        self.scallops = max(1, round(circ / FESTOON_PERIOD))
        self.circ = circ
        self.max_out = self.k * FESTOON_R  # how far it sticks out of the wall (mm)

    def design(self, u: np.ndarray, z: np.ndarray, lilies: np.ndarray | None = None) -> np.ndarray:
        """Relief in design units at (u, z) (broadcast); `lilies` = the lily
        band already computed at those points (else computed here)."""
        u, z = np.broadcast_arrays(u, z)
        if lilies is None:
            w = self.lily_w
            lilies = _lily_band((u + w / 2) % w - w / 2, z, w)
        h = lilies
        for zb, rb, hb, n in self.beads:
            wb = self.circ / n
            ub = (u + wb / 2) % wb - wb / 2
            h = np.maximum(h, hb * _smooth(0, 0.65, rb - np.hypot(ub, z - zb)))
        h = np.maximum(h, 0)
        f = np.abs(np.cos(math.pi * self.scallops * u / self.circ))
        festoon = np.maximum(0, FESTOON_R + FESTOON_A * (f - 1) - np.maximum(z - FESTOON_H, 0))
        return np.where(z <= FESTOON_H + FESTOON_R, festoon, h)

    def relief(self, phi: np.ndarray, z: np.ndarray) -> np.ndarray:
        """Relief (mm, radial, >= 0) at azimuth phi (rad) and z mm above the rim."""
        return self.k * self.design(phi * self.circ / (2 * math.pi), z / self.k)

    def grid(self, naz_per_lily: int, zs: np.ndarray) -> np.ndarray:
        """Relief (mm) on the rings at zs (mm above the rim) x lilies *
        naz_per_lily azimuths from 0: the lily band is computed for one
        lily and repeated (the slow part)."""
        naz = naz_per_lily * self.lilies
        u = np.arange(naz) * (self.circ / naz)
        z = (np.asarray(zs, float) / self.k)[:, None]
        w = self.lily_w
        us = (u[:naz_per_lily] + w / 2) % w - w / 2
        one = _lily_band(us[None, :], z, w)
        return self.k * self.design(u[None, :], z, np.tile(one, (1, self.lilies)))

"""Command line interface: `litho-sphere photo.jpg -o ball.stl [options]`."""

from __future__ import annotations

import argparse
import sys
import time

_T_START = time.perf_counter()  # before the heavy imports, so the total is honest

from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402

from litho_sphere.config import SphereConfig, load_defaults  # noqa: E402
from litho_sphere.export import check_mesh, export_stl  # noqa: E402
from litho_sphere.image import prepare_image  # noqa: E402
from litho_sphere.mapping import ThicknessField  # noqa: E402
from litho_sphere.mesh import build_mesh  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    d = SphereConfig()
    p = argparse.ArgumentParser(
        prog="litho-sphere",
        description="Turn a photo into a lithophane Christmas ball STL. "
                    "Defaults come from src/litho_sphere/defaults.toml.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("image", type=Path, help="input photo (jpg, png, ...)")
    p.add_argument("-o", "--output", type=Path, help="output STL (default: output/<image>.stl)")

    g = p.add_argument_group("ball geometry (mm)")
    g.add_argument("--diameter", type=float, default=d.diameter)
    g.add_argument("--min-thickness", type=float, default=d.min_thickness)
    g.add_argument("--max-thickness", type=float, default=d.max_thickness)
    g.add_argument("--base-thickness", type=float, default=d.base_thickness,
                   help="plain ball wall; photo goes thinner (light) / thicker (dark)")
    g.add_argument("--relief-side", choices=["outer", "inner"], default=d.relief_side)
    g.add_argument("--top-edge-angle", type=float, default=d.top_edge_angle,
                   help="dark relief at the photo's top edge rises as a ramp at this "
                        "angle above horizontal when printed upside down (deg, 0 = "
                        "horizontal ledge), not a step")

    g = p.add_argument_group("image placement (degrees)")
    g.add_argument("--lat-min", type=float, default=d.lat_min)
    g.add_argument("--lat-max", type=float, default=d.lat_max)
    g.add_argument("--faces", type=int, default=d.faces,
                   help="copies of the photo around the ball (2 = front + back)")
    g.add_argument("--lon-span", type=float, default=d.lon_span,
                   help="photo width per face; no crop: (lat-max - lat-min) * w / h")
    g.add_argument("--lon-center", type=float, default=d.lon_center)
    g.add_argument("--fit", choices=["crop", "stretch", "contain"], default=d.fit,
                   help="crop: fill area, cut excess; stretch: fill area, distort; "
                        "contain: whole photo, undistorted, white around it")
    g.add_argument("--zoom", type=float, default=d.zoom,
                   help="zoom into the photo centre, e.g. 1.5 = 150%%: trims the "
                        "borders, same size on the ball")
    g.add_argument("--pan-x", type=float, default=d.pan_x,
                   help="move the photo inside its area when zoom/crop leave a margin: "
                        "%% of the margin, -100..100, + = right")
    g.add_argument("--pan-y", type=float, default=d.pan_y,
                   help="same, vertically (+ = up)")

    g = p.add_argument_group("tone")
    g.add_argument("--gamma", type=float, default=d.gamma)
    g.add_argument("--contrast", type=float, default=d.contrast)
    g.add_argument("--invert", action="store_true")

    g = p.add_argument_group("mesh")
    g.add_argument("--resolution", type=float, default=d.resolution,
                   help="edge length where the relief is (mm)")
    g.add_argument("--smooth-resolution", type=float,
                   default=load_defaults()["smooth_resolution"],
                   help="edge length on smooth areas (mm, 0 = 4 x resolution)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cfg = SphereConfig(
            diameter=args.diameter,
            min_thickness=args.min_thickness,
            max_thickness=args.max_thickness,
            base_thickness=args.base_thickness,
            relief_side=args.relief_side,
            top_edge_angle=args.top_edge_angle,
            lat_min=args.lat_min,
            lat_max=args.lat_max,
            faces=args.faces,
            lon_span=args.lon_span,
            lon_center=args.lon_center,
            fit=args.fit,
            zoom=args.zoom,
            pan_x=args.pan_x,
            pan_y=args.pan_y,
            gamma=args.gamma,
            contrast=args.contrast,
            invert=args.invert,
            resolution=args.resolution,
            smooth_resolution=args.smooth_resolution,
        )
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    if not args.image.is_file():
        print(f"error: photo not found: {args.image}", file=sys.stderr)
        return 2
    out = args.output or Path("output") / f"{args.image.stem}.stl"

    timer = _Timer()
    print(f"Photo   {args.image}")
    brightness, eff = prepare_image(args.image, cfg)
    print(f"        {eff.faces} face(s), lon-span {eff.lon_span:.1f} deg, "
          f"lat {eff.lat_min:.1f}..{eff.lat_max:.1f} deg{timer.lap()}")
    mesh = build_mesh(ThicknessField(brightness, eff), eff)
    print(f"Mesh    {len(mesh.faces):,} triangles{timer.lap()}")
    report = check_mesh(mesh)
    ex = " x ".join(f"{e:.1f}" for e in report.extents_mm)
    ok = "watertight, OK to print" if report.printable else "NOT watertight/consistent"
    print(f"Check   {ex} mm, {report.volume_mm3 / 1000:.1f} cm3, {ok}{timer.lap()}")
    export_stl(mesh, out)
    size_mb = out.stat().st_size / 1e6
    print(f"Saved   {out} ({size_mb:.0f} MB){timer.lap()}")

    total = time.perf_counter() - _T_START
    status = "Done" if report.printable else "Finished WITH WARNINGS"
    print(f"\n{status} at {datetime.now():%H:%M:%S} - total time {total:.1f} s")
    if not report.printable:
        print("warning: mesh is not watertight/consistent - check before printing",
              file=sys.stderr)
        return 1
    return 0


class _Timer:
    """Per-step durations for the CLI output."""

    def __init__(self) -> None:
        self.t = time.perf_counter()

    def lap(self) -> str:
        now = time.perf_counter()
        dt, self.t = now - self.t, now
        return f"  [{dt:.1f} s]"


if __name__ == "__main__":
    raise SystemExit(main())

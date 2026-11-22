"""Command line interface: `litho-sphere photo.jpg -o ball.stl [options]`."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from litho_sphere.config import SphereConfig
from litho_sphere.export import check_mesh, export_stl
from litho_sphere.pipeline import build_sphere_with_config


def build_parser() -> argparse.ArgumentParser:
    d = SphereConfig()
    p = argparse.ArgumentParser(
        prog="litho-sphere",
        description="Turn a photo into a lithophane Christmas ball STL.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("image", type=Path, help="input photo (jpg, png, ...)")
    p.add_argument("-o", "--output", type=Path, help="output STL (default: output/<image>.stl)")

    g = p.add_argument_group("ball geometry (mm)")
    g.add_argument("--diameter", type=float, default=d.diameter)
    g.add_argument("--min-thickness", type=float, default=d.min_thickness)
    g.add_argument("--max-thickness", type=float, default=d.max_thickness)
    g.add_argument("--base-thickness", type=float, default=None,
                   help="thickness outside the image (default: min-thickness)")
    g.add_argument("--relief-side", choices=["outer", "inner"], default=d.relief_side)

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

    g = p.add_argument_group("tone")
    g.add_argument("--gamma", type=float, default=d.gamma)
    g.add_argument("--contrast", type=float, default=d.contrast)
    g.add_argument("--invert", action="store_true")

    g = p.add_argument_group("openings (mm, 0 = closed)")
    g.add_argument("--top-opening", type=float, default=d.top_opening_diameter)
    g.add_argument("--bottom-opening", type=float, default=d.bottom_opening_diameter)

    g = p.add_argument_group("mesh")
    g.add_argument("--resolution", type=float, default=d.resolution,
                   help="edge length where the relief is (mm)")
    g.add_argument("--smooth-resolution", type=float, default=None,
                   help="edge length on smooth areas (mm, default: 4 x resolution)")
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
            lat_min=args.lat_min,
            lat_max=args.lat_max,
            faces=args.faces,
            lon_span=args.lon_span,
            lon_center=args.lon_center,
            fit=args.fit,
            gamma=args.gamma,
            contrast=args.contrast,
            invert=args.invert,
            top_opening_diameter=args.top_opening,
            bottom_opening_diameter=args.bottom_opening,
            resolution=args.resolution,
            smooth_resolution=args.smooth_resolution,
        )
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    out = args.output or Path("output") / f"{args.image.stem}.stl"
    t0 = time.perf_counter()
    mesh, eff = build_sphere_with_config(args.image, cfg)
    report = check_mesh(mesh)
    export_stl(mesh, out)
    print(f"{out}  ({time.perf_counter() - t0:.1f}s)\n{report}")
    print(f"photo: {eff.faces} face(s), lon-span {eff.lon_span:.1f} deg, "
          f"lat {eff.lat_min:.1f}..{eff.lat_max:.1f} deg")
    if not report.printable:
        print("warning: mesh is not watertight/consistent - check before printing",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

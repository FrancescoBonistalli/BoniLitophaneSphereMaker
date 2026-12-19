"""Command line interface: `litho-sphere photo.jpg -o ball.stl [options]`.

Several photos (`litho-sphere a.jpg b.jpg c.jpg`): the ball is split into one
equal sector per photo; `--photo-param N KEY=VALUE` gives photo N its own
value of a per-photo setting (config.PHOTO_KEYS).
`--decoration FILE`: a picture (e.g. decorations/fiocco_di_neve.png) in the
room between neighbouring photos (mapping.DecoratedField, --deco-* options).
"""

from __future__ import annotations

import argparse
import sys
import time

_T_START = time.perf_counter()  # before the heavy imports, so the total is honest

from dataclasses import fields  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402

from litho_sphere.export import check_mesh, export_stl  # noqa: E402
from litho_sphere.sphere.config import (  # noqa: E402
    PHOTO_KEYS,
    SphereConfig,
    load_defaults,
    photo_configs,
)
from litho_sphere.sphere.mapping import MIN_GAP, DecoratedField, prepare_field  # noqa: E402
from litho_sphere.sphere.mesh import build_mesh  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    d = SphereConfig()
    p = argparse.ArgumentParser(
        prog="litho-sphere",
        description="Turn a photo into a lithophane Christmas ball STL. "
                    "Defaults come from src/litho_sphere/sphere/defaults.toml.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("image", type=Path, nargs="+",
                   help="input photo (jpg, png, ...); several photos = one sector each "
                        "around the ball (--faces is then the number of photos)")
    p.add_argument("-o", "--output", type=Path,
                   help="output STL (default: output/<first image>.stl)")
    p.add_argument("--photo-param", nargs=2, action="append", default=[],
                   metavar=("N", "KEY=VALUE"),
                   help="own value for photo N (1 = first) of one of: "
                        + ", ".join(PHOTO_KEYS) + "; repeatable (e.g. --photo-param 2 "
                        "zoom=1.5); other photos keep the options above")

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
    g.add_argument("--edge-fade", type=float, default=d.edge_fade,
                   help="white vignette: the photo fades to white over this width "
                        "inside its edges (mm, 0 = off)")
    g.add_argument("--edge-fade-tone", type=float, default=d.edge_fade_tone,
                   help="grey the vignette fades to: 0 = pure white, 100 = black (%%)")

    g = p.add_argument_group("tone")
    g.add_argument("--gamma", type=float, default=d.gamma)
    g.add_argument("--contrast", type=float, default=d.contrast)
    g.add_argument("--shadows", type=float, default=d.shadows,
                   help="change only the dark areas (%%, -100..100): > 0 lighter, e.g. "
                        "eyes too black; < 0 darker; 0 = off")
    g.add_argument("--invert", action="store_true")

    g = p.add_argument_group(
        "decoration between the photos",
        "a picture centred in the room the photos leave free (lon-span < 360 / faces), "
        "its background filling that room, as tall as the photos")
    g.add_argument("--decoration", type=Path, metavar="FILE",
                   help="the picture, e.g. decorations/fiocco_di_neve.png (default: none)")
    g.add_argument("--deco-size", type=float, default=d.deco_size,
                   help="size of its drawing, %% of the largest circle that fits (10..100)")
    g.add_argument("--deco-gamma", type=float, default=d.deco_gamma)
    g.add_argument("--deco-contrast", type=float, default=d.deco_contrast)
    g.add_argument("--deco-shadows", type=float, default=d.deco_shadows)
    g.add_argument("--deco-edge-fade", type=float, default=d.deco_edge_fade,
                   help="white vignette inside the edges of its room (mm, 0 = off)")
    g.add_argument("--deco-edge-fade-tone", type=float, default=d.deco_edge_fade_tone,
                   help="grey its vignette fades to (%%, 0 = pure white, 100 = black)")
    g.add_argument("--deco-invert", action=argparse.BooleanOptionalAction,
                   default=d.deco_invert,
                   help="invert the decoration (white on black -> dark on light)")
    g.add_argument("--deco-blend", action=argparse.BooleanOptionalAction,
                   default=d.deco_blend,
                   help="blend the photos' edges smoothly into the decoration "
                        "(replaces --deco-edge-fade)")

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
            edge_fade=args.edge_fade,
            edge_fade_tone=args.edge_fade_tone,
            gamma=args.gamma,
            contrast=args.contrast,
            shadows=args.shadows,
            invert=args.invert,
            deco_size=args.deco_size,
            deco_gamma=args.deco_gamma,
            deco_contrast=args.deco_contrast,
            deco_shadows=args.deco_shadows,
            deco_invert=args.deco_invert,
            deco_blend=args.deco_blend,
            deco_edge_fade=args.deco_edge_fade,
            deco_edge_fade_tone=args.deco_edge_fade_tone,
            resolution=args.resolution,
            smooth_resolution=args.smooth_resolution,
        )
        own = parse_photo_params(args.photo_param, len(args.image))
        if len(args.image) > 1:
            cfgs: SphereConfig | list[SphereConfig] = photo_configs(cfg, own)
        else:
            cfgs = SphereConfig(**{**{f.name: getattr(cfg, f.name) for f in fields(cfg)},
                                   **own[0]})
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    for img in args.image:
        if not img.is_file():
            print(f"error: photo not found: {img}", file=sys.stderr)
            return 2
    if args.decoration is not None and not args.decoration.is_file():
        print(f"error: decoration not found: {args.decoration}", file=sys.stderr)
        return 2
    out = args.output or Path("output") / f"{args.image[0].stem}.stl"

    timer = _Timer()
    if isinstance(cfgs, SphereConfig):
        print(f"Photo   {args.image[0]}")
        field, eff = prepare_field(args.image[0], cfgs, args.decoration)
        print(f"        {eff.faces} face(s), lon-span {eff.lon_span:.1f} deg, "
              f"lat {eff.lat_min:.1f}..{eff.lat_max:.1f} deg{timer.lap()}")
    else:
        field, eff = prepare_field(args.image, cfgs, args.decoration)
        photos = field.photo if isinstance(field, DecoratedField) else field
        for i, (img, f) in enumerate(zip(args.image, photos.fields)):
            c = f.cfg
            print(f"{'Photos' if i == 0 else '':8}{i + 1}. {img}: centre {c.lon_center:.0f} "
                  f"deg, lon-span {c.lon_span:.1f} deg, lat {c.lat_min:.1f}..{c.lat_max:.1f} deg")
        print(f"        {len(args.image)} sectors of {eff.sector:.0f} deg{timer.lap()}")
    if isinstance(field, DecoratedField):
        if field.gaps:
            widths = ", ".join(f"{g[1]:.1f}" for g in field.gaps)
            print(f"Decor   {args.decoration}: between the photos ({widths} deg wide), "
                  f"size {eff.deco_size:g} %"
                  + (", blended into the photos" if eff.deco_blend else ""))
        else:
            print(f"warning: no room between the photos (at least {MIN_GAP:g} deg): "
                  "decoration not used; lower --lon-span", file=sys.stderr)
    mesh = build_mesh(field, eff)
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


def parse_photo_params(items: list[list[str]], n: int) -> list[dict]:
    """--photo-param N KEY=VALUE pairs -> one dict of own values per photo."""
    d = SphereConfig()
    own: list[dict] = [{} for _ in range(n)]
    for num, kv in items:
        try:
            i = int(num)
        except ValueError:
            raise ValueError(f"--photo-param: {num!r} is not a photo number") from None
        if not 1 <= i <= n:
            raise ValueError(f"--photo-param: photo {i} doesn't exist ({n} given)")
        key, sep, raw = kv.partition("=")
        key = key.strip().replace("-", "_")
        if not sep or key not in PHOTO_KEYS:
            raise ValueError(f"--photo-param: need KEY=VALUE with KEY one of {', '.join(PHOTO_KEYS)}")
        default = getattr(d, key)
        raw = raw.strip()
        if isinstance(default, bool):
            if raw.lower() not in ("true", "false", "1", "0", "yes", "no"):
                raise ValueError(f"--photo-param: {key} needs true or false")
            value = raw.lower() in ("true", "1", "yes")
        elif isinstance(default, float):
            try:
                value = float(raw)
            except ValueError:
                raise ValueError(f"--photo-param: {key}={raw!r} is not a number") from None
        else:
            value = raw
        own[i - 1][key] = value
    return own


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

"""Command lines for the light cap.

`litho-cap ball.stl` -> ball_cap.stl (ball cut + threaded cap + housing).
`litho-lid`          -> output/lid.stl (the screw lid; the same for every ball,
                        make it once).
"""

from __future__ import annotations

import argparse
import sys
import time

_T_START = time.perf_counter()

from dataclasses import fields  # noqa: E402
from pathlib import Path  # noqa: E402

import trimesh  # noqa: E402

from litho_sphere.cli import _Timer  # noqa: E402
from litho_sphere.export import check_mesh, export_stl  # noqa: E402
from litho_sphere.light_cap import (  # noqa: E402
    LID_ONLY,
    LID_SHARED,
    CapConfig,
    add_light_cap,
    cap_help,
    flip_for_printing,
    make_lid,
)

LID_DEFAULT = Path("output") / "lid.stl"


def _opt(name: str) -> str:
    return "--" + name.replace("_", "-")


def _add_params(p: argparse.ArgumentParser, names: list[str], title: str) -> None:
    g = p.add_argument_group(title)
    helps, d = cap_help(), CapConfig()
    for n in names:
        g.add_argument(_opt(n), type=float, default=getattr(d, n), help=helps.get(n))


def _config(args: argparse.Namespace) -> CapConfig:
    """CapConfig from the parsed options (parameters without an option keep the default)."""
    return CapConfig(**{f.name: getattr(args, f.name) for f in fields(CapConfig)
                        if hasattr(args, f.name)})


# ---------------------------------------------------------------- litho-cap
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="litho-cap",
        description="Cut the top of a litho-sphere ball and add an integral threaded "
                    "cap with a housing for a battery LED light. The screw lid is the "
                    "same for every ball: make it once with litho-lid. Defaults come "
                    "from src/litho_sphere/cap_defaults.toml.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("ball", type=Path, help="ball STL made by litho-sphere")
    p.add_argument("-o", "--output", type=Path,
                   help="ball with cap (default: <ball>_cap.stl next to the input)")
    p.add_argument("--flip", action="store_true",
                   help="write it upside down, resting on z = 0 (print orientation)")
    _add_params(p, [f.name for f in fields(CapConfig) if f.name not in LID_ONLY],
                "cap parameters (mm)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cfg = _config(args)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not args.ball.is_file():
        print(f"error: ball STL not found: {args.ball}", file=sys.stderr)
        return 2
    out = args.output or Path(f"{args.ball.with_suffix('')}_cap.stl")

    timer = _Timer()
    ball = trimesh.load(args.ball, force="mesh")
    print(f"Ball    {args.ball}: {len(ball.faces):,} triangles{timer.lap()}")
    try:
        res = add_light_cap(ball, cfg)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    g = res.geometry
    print(f"        diameter {2 * g.radius:.2f} mm, wall {g.radius - g.inner_radius:.2f} mm")
    print(f"Cap     cut at z {g.cut_z:.2f} (diameter {cfg.cut_diameter:g}), cap top "
          f"{g.top_z:.2f}, LED tip {g.led_tip_z:.2f} mm above the centre")
    print(f"        thread {2 * (g.cap_thread_root + cfg.thread_depth):.2f} mm, "
          f"pocket margin {g.pocket_margin:.2f}, neck gap {g.neck_gap:.2f} mm{timer.lap()}")
    sys.stdout.flush()
    for w in res.warnings:
        print(f"warning: {w}", file=sys.stderr, flush=True)
    bad = {k: v for k, v in res.interference_mm3.items() if v > 1e-3}
    print("        interference: " + (", ".join(f"{k} {v:.2f} mm3" for k, v in bad.items())
                                     if bad else "none"))

    mesh = flip_for_printing(res.ball) if args.flip else res.ball
    rep = check_mesh(mesh)
    export_stl(mesh, out)
    state = "watertight, OK to print" if rep.printable else "NOT watertight/consistent"
    print(f"Ball    {out} ({rep.faces:,} triangles, {rep.volume_mm3 / 1000:.1f} cm3, "
          f"{state}){timer.lap()}")

    ok = rep.printable and not bad
    status = "Finished WITH ERRORS" if not ok else (
        "Done, with warnings (see above)" if res.warnings else "Done")
    print(f"\n{status} - total time {time.perf_counter() - _T_START:.1f} s")
    if not args.flip:
        print("Print it upside down (cap on the bed), or use --flip.")
    d = CapConfig()
    changed = [f"{_opt(n)} {getattr(cfg, n):g}" for n in LID_SHARED
               if getattr(cfg, n) != getattr(d, n)]
    print("Lid: " + (f"needs `uv run litho-lid {' '.join(changed)}` (cap parameters "
                     "changed)" if changed else
                     f"the standard one ({LID_DEFAULT}, `uv run litho-lid` if missing)"))
    return 0 if ok else 1


# ---------------------------------------------------------------- litho-lid
def build_lid_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="litho-lid",
        description="Make the screw lid of the light cap, plate on the bed (print "
                    "orientation). It does not depend on the ball: one lid fits every "
                    "ball made by litho-cap with the same cap parameters (cut, thread, "
                    "cap height, lid wall, axial clearance).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("-o", "--output", type=Path, default=LID_DEFAULT, help="lid STL")
    _add_params(p, [n for n in (f.name for f in fields(CapConfig))
                    if n in LID_ONLY or n in LID_SHARED], "lid parameters (mm)")
    return p


def lid_main(argv: list[str] | None = None) -> int:
    args = build_lid_parser().parse_args(argv)
    try:
        cfg = _config(args)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    lid, neck_mm3 = make_lid(cfg)
    rep = check_mesh(lid)
    export_stl(lid, args.output)
    state = "watertight, OK to print" if rep.printable else "NOT watertight/consistent"
    print(f"Lid     {args.output} ({rep.faces:,} triangles, {rep.volume_mm3 / 1000:.2f} cm3, "
          f"{state})")
    print(f"        diameter {cfg.cut_diameter:g}, neck hole {cfg.neck_hole_diameter:g} "
          f"(neck {cfg.neck_diameter:g}: gap "
          f"{(cfg.neck_hole_diameter - cfg.neck_diameter) / 2:.2f} mm per side), "
          f"interference with the neck: " + (f"{neck_mm3:.2f} mm3" if neck_mm3 > 1e-3
                                              else "none"))
    ok = rep.printable and neck_mm3 <= 1e-3
    print(f"\n{'Done' if ok else 'Finished WITH ERRORS'} - total time "
          f"{time.perf_counter() - _T_START:.1f} s (plate on the bed, ready to print)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

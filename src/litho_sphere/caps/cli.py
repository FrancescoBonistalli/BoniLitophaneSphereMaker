"""Command lines for the light cap.

`litho-cap ball.stl` -> ball_cap.stl (ball cut + cap + light housing).
`litho-lid`          -> output/lid.stl (the lid; the same for every ball,
                        make it once).
`litho-housing`      -> output/housing.stl (the light housing alone, no
                        ball: test prints of the light and the lid).
`--model KEY` picks the cap model (models.CAP_MODELS, default the first:
the threaded cap + screw lid of light_cap.py); each model has its own options
(`litho-cap --model KEY --help`).
"""

from __future__ import annotations

import argparse
import sys
import time

_T_START = time.perf_counter()

from dataclasses import fields  # noqa: E402
from pathlib import Path  # noqa: E402

import trimesh  # noqa: E402

from litho_sphere.caps.models import (  # noqa: E402
    CAP_MODELS,
    DEFAULT_CAP_MODEL,
    LID_DIR,
    CapModel,
)
from litho_sphere.caps.screw_lid.light_cap import flip_for_printing  # noqa: E402
from litho_sphere.export import check_mesh, export_stl  # noqa: E402
from litho_sphere.sphere.cli import _Timer  # noqa: E402
from litho_sphere.sphere.config import load_defaults  # noqa: E402

OUTPUT_DIR = Path("output")


def _opt(name: str) -> str:
    return "--" + name.replace("_", "-")


def _model(prog: str, argv: list[str] | None) -> CapModel:
    """The --model of the command line (read first: the options depend on it)."""
    p = argparse.ArgumentParser(prog=prog, add_help=False)
    p.add_argument("--model", choices=list(CAP_MODELS), default=DEFAULT_CAP_MODEL)
    return CAP_MODELS[p.parse_known_args(argv)[0].model]


def _add_model(p: argparse.ArgumentParser, model: CapModel) -> None:
    p.add_argument("--model", choices=list(CAP_MODELS), default=model.key,
                   help="cap model (its options are listed below; see them with "
                        "--model KEY --help): " + "; ".join(
                            f"{m.key} = {m.about}" for m in CAP_MODELS.values()))


def _add_params(p: argparse.ArgumentParser, model: CapModel, names: list[str],
                title: str) -> None:
    g = p.add_argument_group(title)
    helps, d = model.help(), model.defaults()
    for n in names:
        if n in model.choices:
            g.add_argument(_opt(n), choices=model.choices[n], default=d[n], help=helps.get(n))
        else:
            g.add_argument(_opt(n), type=float, default=d[n], help=helps.get(n))


def _config(model: CapModel, args: argparse.Namespace):
    """The model's parameters from the parsed options (parameters without an
    option keep the default)."""
    return model.config(**{f.name: getattr(args, f.name) for f in fields(model.config)
                           if hasattr(args, f.name)})


def _shown_path(file) -> str:
    """A defaults toml as `litho_sphere/caps/<model>/defaults.toml` (or in full
    when it is not in the package, e.g. a test model)."""
    path = Path(str(file))
    try:
        return path.relative_to(Path(__file__).resolve().parents[2]).as_posix()
    except ValueError:
        return str(path)


def _model_opt(model: CapModel) -> str:
    return "" if model.key == DEFAULT_CAP_MODEL else f" --model {model.key}"


# ---------------------------------------------------------------- litho-cap
def build_parser(model: CapModel | None = None) -> argparse.ArgumentParser:
    model = model or CAP_MODELS[DEFAULT_CAP_MODEL]
    p = argparse.ArgumentParser(
        prog="litho-cap",
        description="Cut the top of a litho-sphere ball and add a cap with a housing "
                    "for a light (cap model: --model). A separate lid, if the model has "
                    "one, is the same for every ball: make it once with litho-lid. "
                    f"Defaults of {model.key} come from {_shown_path(model.defaults_file)}.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("ball", type=Path, help="ball STL made by litho-sphere")
    p.add_argument("-o", "--output", type=Path,
                   help="ball with cap (default: <ball>_cap.stl next to the input)")
    p.add_argument("--flip", action="store_true",
                   help="write it upside down, resting on z = 0 (print orientation)")
    _add_model(p, model)
    _add_params(p, model, model.cap_params(), f"{model.key} cap parameters (mm)")
    return p


def main(argv: list[str] | None = None) -> int:
    model = _model("litho-cap", argv)
    args = build_parser(model).parse_args(argv)
    try:
        cfg = _config(model, args)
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
        res = model.add_cap(ball, cfg)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"Cap     model {model.key}")
    for i, line in enumerate(res.summary):
        print(f"        {line}" + (timer.lap() if i == len(res.summary) - 1 else ""))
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
    if model.make_lid is not None:
        d = model.defaults()
        changed = [f"{_opt(n)} {getattr(cfg, n):g}" for n in model.lid_shared
                   if getattr(cfg, n) != d[n]]
        cmd = f"uv run litho-lid{_model_opt(model)}"
        std = OUTPUT_DIR / LID_DIR / model.lid_file
        print("Lid: " + (f"needs `{cmd} {' '.join(changed)}` (cap parameters changed)"
                         if changed else f"the standard one ({std}, `{cmd}` if missing)"))
    return 0 if ok else 1


# ---------------------------------------------------------------- litho-lid
def build_lid_parser(model: CapModel | None = None) -> argparse.ArgumentParser:
    model = model or CAP_MODELS[DEFAULT_CAP_MODEL]
    p = argparse.ArgumentParser(
        prog="litho-lid",
        description="Make the separate lid of a light cap model, in print orientation "
                    "(screw-lid: plate on the bed; cr123a: upright). It does not depend "
                    "on the ball: one lid fits every ball made by litho-cap with the same "
                    "model and the same "
                    "shared parameters (screw-lid: cut, thread, cap height, lid wall, "
                    "axial clearance, neck).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("-o", "--output", type=Path, default=OUTPUT_DIR / LID_DIR / model.lid_file,
                   help="lid STL")
    _add_model(p, model)
    _add_params(p, model, model.lid_params(), f"{model.key} lid parameters (mm)")
    return p


def lid_main(argv: list[str] | None = None) -> int:
    model = _model("litho-lid", argv)
    args = build_lid_parser(model).parse_args(argv)
    if model.make_lid is None:
        print(f"error: cap model {model.key} has no separate lid", file=sys.stderr)
        return 2
    try:
        cfg = _config(model, args)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    res = model.make_lid(cfg)
    rep = check_mesh(res.lid)
    export_stl(res.lid, args.output)
    state = "watertight, OK to print" if rep.printable else "NOT watertight/consistent"
    print(f"Lid     {args.output} ({rep.faces:,} triangles, {rep.volume_mm3 / 1000:.2f} cm3, "
          f"{state}), model {model.key}")
    for line in res.summary:
        print(f"        {line}")
    bad = {k: v for k, v in res.interference_mm3.items() if v > 1e-3}
    print("        interference: " + (", ".join(f"{k} {v:.2f} mm3" for k, v in bad.items())
                                     if bad else "none"))
    ok = rep.printable and not bad
    print(f"\n{'Done' if ok else 'Finished WITH ERRORS'} - total time "
          f"{time.perf_counter() - _T_START:.1f} s (in print orientation)")
    return 0 if ok else 1


# ---------------------------------------------------------------- litho-housing
def build_housing_parser(model: CapModel | None = None) -> argparse.ArgumentParser:
    model = model or CAP_MODELS[DEFAULT_CAP_MODEL]
    d = load_defaults()
    p = argparse.ArgumentParser(
        prog="litho-housing",
        description="Make the light housing of a cap model alone, without the ball: what "
                    "litho-cap adds to a ball of the given diameter and wall (threaded "
                    "disc, inner base, light housing / battery tube), upside down like "
                    "the ball. For test prints of the light and the lid.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("-o", "--output", type=Path, default=OUTPUT_DIR / model.housing_file,
                   help="housing STL")
    p.add_argument("--diameter", type=float, default=d["diameter"],
                   help="outer diameter of the ball it is for (litho-sphere --diameter)")
    p.add_argument("--wall", type=float, default=d["base_thickness"],
                   help="plain wall of that ball (litho-sphere --base-thickness)")
    _add_model(p, model)
    _add_params(p, model, model.cap_params(), f"{model.key} cap parameters (mm)")
    return p


def housing_main(argv: list[str] | None = None) -> int:
    model = _model("litho-housing", argv)
    args = build_housing_parser(model).parse_args(argv)
    if model.make_housing is None:
        print(f"error: cap model {model.key} can't make its housing alone", file=sys.stderr)
        return 2
    radius = args.diameter / 2
    try:
        if not 0 < args.wall < radius:
            raise ValueError("need 0 < wall < diameter / 2")
        res = model.make_housing(_config(model, args), radius, radius - args.wall)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    rep = check_mesh(res.housing)
    export_stl(res.housing, args.output)
    state = "watertight, OK to print" if rep.printable else "NOT watertight/consistent"
    print(f"Housing {args.output} ({rep.faces:,} triangles, {rep.volume_mm3 / 1000:.2f} cm3, "
          f"{state}), model {model.key}")
    for line in res.summary:
        print(f"        {line}")
    bad = {k: v for k, v in res.interference_mm3.items() if v > 1e-3}
    print("        interference: " + (", ".join(f"{k} {v:.2f} mm3" for k, v in bad.items())
                                     if bad else "none"))
    ok = rep.printable and not bad
    print(f"\n{'Done' if ok else 'Finished WITH ERRORS'} - total time "
          f"{time.perf_counter() - _T_START:.1f} s (in print orientation)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

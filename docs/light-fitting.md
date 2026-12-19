# Light fitting — background study

> **Done (2026-12):** a store-bought battery LED light (CR2032, pull-cord switch
> tab, flat 12 mm body) sits in a housing hanging from an integral threaded cap;
> a thin screw lid holds it, its hole lets the cord out (= hanger). Commands:
> `uv run litho-cap ball.stl` + `uv run litho-lid` (lid, once for all balls; `src/litho_sphere/caps/screw_lid/light_cap.py`, parameters in
> `defaults.toml` next to it), prototyped in FreeCAD (`cad/genera_tappo_prototipo.py`).
> Test print 1 (top part + lid, 0.08 mm layers): good; then lid fillet 1 mm and
> neck hole -2 mm radius. Still to print: a full ball with the cap.
> `--top-opening` and `--bottom-opening` were removed from litho-sphere (the
> ball is always closed; the cap replaces the top). The notes below are the earlier study, and
> [plan B](light-plan-b.md) (CR2450 + own LED) was not followed.

## Candidates to evaluate

| Option | Notes | Opening needed |
|---|---|---|
| Christmas string-light bulb (single LED from a garland) | ball hangs on the string, LED enters from the top | ? mm (measure bulb + socket) |
| Battery LED "tea light" / puck | sits inside, needs a large hole or two-part ball | ? mm |
| Coin-cell LED module (CR2032) | small; could clip into a printed cap | ? mm |
| Standard ornament cap + hook | metal cap with spring prongs, ~?mm neck | ? mm neck |

## Reference: lithophanemaker.com sphere

Its options: a **bottom cylinder** (outer diameter, height, wall thickness,
plus an inner ledge diameter) that meets the sphere's outer surface — used as
a stand / holder for a tea-light or LED — and a **top hole** (outer diameter,
0 = none). Note: there "Sphere Diameter" is the *inside* diameter; here
`--diameter` is the outside of the plain ball.

## To decide

- Opening diameter and position (top / bottom / both).
- Neck: plain hole, cylindrical collar, snap-fit or thread for a printed cap.
- Hanger: loop printed on the ball vs. separate cap.
- Heat: LED only (no incandescent) — PLA softens around 55–60 °C.
- Print orientation and supports given the chosen opening.

When decided, implement it in `sphere/mesh.py` at the `TODO(light-fitting)` marker
and add parameters to `SphereConfig`.

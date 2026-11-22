# Light fitting — open study

The ball must host a light source. The geometry of the opening (and any neck,
collar or thread) depends on the lights we can actually buy, so it is not
designed yet. The code currently supports only plain circular holes at the top
and/or bottom pole (`--top-opening`, `--bottom-opening`, diameter in mm).

## Candidates to evaluate

| Option | Notes | Opening needed |
|---|---|---|
| Christmas string-light bulb (single LED from a garland) | ball hangs on the string, LED enters from the top | ? mm (measure bulb + socket) |
| Battery LED "tea light" / puck | sits inside, needs a large hole or two-part ball | ? mm |
| Coin-cell LED module (CR2032) | small; could clip into a printed cap | ? mm |
| Standard ornament cap + hook | metal cap with spring prongs, ~?mm neck | ? mm neck |

## To decide

- Opening diameter and position (top / bottom / both).
- Neck: plain hole, cylindrical collar, snap-fit or thread for a printed cap.
- Hanger: loop printed on the ball vs. separate cap.
- Heat: LED only (no incandescent) — PLA softens around 55–60 °C.
- Print orientation and supports given the chosen opening.

When decided, implement it in `mesh.py` at the `TODO(light-fitting)` marker
and add parameters to `SphereConfig`.

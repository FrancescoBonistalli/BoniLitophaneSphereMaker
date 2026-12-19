# Light — plan B: one LED + CR2450 in a top cap

Status: **idea, parts still to buy.** Nothing implemented yet.
Context and other options: [light-fitting.md](light-fitting.md).

## Why plan B

- An LED tea light (~35–38 mm wide) needs a big opening.
- A micro-LED chain with a 2xCR2032 box lasts only ~2 days of continuous light.
- One LED plus one good coin cell is small (~30 mm) and lasts weeks of evenings.

## Parts (shopping list)

| Part | Notes | Search terms (Amazon.it / electronics / nativity-scene shops) |
|---|---|---|
| CR2450 holder **with on/off switch and wires** | ~30 mm wide; check the real size | `portabatteria CR2450 con interruttore e cavi` |
| CR2450 cell | 540–620 mAh; Varta, Energizer, Duracell, Panasonic (Unieuro, Yeppon, supermarkets) | `pila CR2450` |
| 1 warm white LED, 3 or 5 mm | or a pre-wired 3 V LED, often with the resistor already fitted | `LED 5mm bianco caldo`, `LED precablati 3V` |
| Resistor 47–100 Ω, 1/4 W | not needed if the LED is pre-wired for 3 V | `resistenza 100 ohm` |
| Heat-shrink tube, or solder | 2 joints | `guaina termorestringente` |

Optional: a small reed switch plus a magnet, to switch it on and off without opening the cap.

## Electrical

```
CR2450 (+) ── switch ── resistor ── LED (+ long leg) ── LED (−) ── CR2450 (−)
```

- **Current sets the battery life:**

  | Current | Estimated life |
  |---|---|
  | ~3 mA | ~190 h |
  | ~5 mA | ~115 h |
  | ~10 mA | ~60 h, and a coin cell gives less capacity at high current |

  At 6 h per evening, ~3–5 mA ≈ 3–4 weeks.
- **Pick the resistor by testing:** the cell is 3.0–3.2 V and a white LED needs ~2.6–2.9 V, so the current is very sensitive to the resistor.
  1. Start with **100 Ω**.
  2. Look at it through a test print.
  3. If it's too dim, go down to 47 Ω.
- No timer, for simplicity. Possible later: a small timer module or the reed switch.

## Mechanics

```
           ○        ← hanger loop (printed on the cap)
        ┌──┴──┐
        │▓▓▓▓▓│     ← cap: pocket for the CR2450 holder, switch reachable
     ╭──┴┬───┬┴──╮  ← twist-lock (bayonet) into the ball's top collar
    │    │   │    │ ← hollow stem, wires inside
    │    │LED│    │ ← LED at the ball centre: even light on the whole photo
     ╲   └───┘   ╱
       ╲───────╱
```

- **Top cap** = hanger plus battery compartment, like a classic bauble cap. To change the battery, twist the cap off.
- **LED in the centre** of the ball, so every point of the wall is the same distance from the light and the brightness is even.
  - For an 80 mm ball with a 32 mm hole, the inner surface at the rim is ~35 mm above the centre, so the **stem is ~35 mm long**.
- **Hole size:** ~30–35 mm, from the holder size plus clearance.
  - A 32 mm hole ends at latitude ~65°, well above the photo's top edge (45°).
- **Cap printed in opaque filament** (no glow, hides the battery). The ball stays in white or natural PLA.
- **Print:**
  - The ball stands on its bottom pole, or on a small flat spot added there.
  - The cap prints upside down, with the loop on top if possible.

## Code changes (when we build it)

- **Ball (`sphere/mesh.py`, at `TODO(light-fitting)`):** top opening plus a short collar, with bayonet lugs or slots, kept watertight and tested.
- **New cap generator:**
  - a separate STL, e.g. `output/<name>_cap.stl`
  - parts: pocket, wire channel, stem, hanger loop, bayonet
  - probably needs a CSG library, e.g. `manifold3d` with trimesh booleans
- **New parameters in `sphere/defaults.toml`, `SphereConfig` and the CLI:**
  - holder size (diameter and thickness)
  - hole diameter
  - collar height
  - stem length (auto = to the centre)
  - LED diameter
  - fit clearance (~0.3 mm)

## To measure once the parts arrive

1. CR2450 holder: diameter or length × width, thickness, the wires' exit point, the switch position and how it's operated.
2. LED: diameter, body length, leg length (or the pre-wired cable).
3. Printer clearance: print a test ring and pin to find the right fit (0.2–0.4 mm).

## Open questions

- Bayonet (twist-lock) or simple snap-fit / friction plug?
- Is the switch reached from outside the cap, or by opening the cap?
- Is one LED bright enough at 2.7 mm max thickness? Test before finalising (if not: lower `--max-thickness`, raise the current, or use 2 LEDs).
- Hanger: a loop printed on the cap, or a hole for a metal hook?

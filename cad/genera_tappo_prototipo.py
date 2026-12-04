r"""Prototipo parametrico: palla 80 mm con tappo integrato (stampa capovolta)
+ coperchio a vite separato + lucina di riferimento.

Esecuzione (dalla cartella del repository, che deve stare sotto la home:
il FreeCAD flatpak non vede /tmp):

    flatpak run --command=FreeCADCmd org.freecad.FreeCAD cad/genera_tappo_prototipo.py | tr '\r\t' '\n\n' | grep RES

Il filtro finale nasconde il rumore di FreeCAD e mostra solo i controlli (RES ...).
Senza filtro:  flatpak run --command=FreeCADCmd org.freecad.FreeCAD cad/genera_tappo_prototipo.py

Output:
    output/test/prova_calotta.stl     calotta con tappo filettato, base e alloggio
    output/test/prova_coperchio.stl   coperchio a vite con foro per il laccio
    cad/tappo_prototipo.FCStd         modello parametrico (ricreato da zero a ogni esecuzione:
                                      le modifiche fatte nella GUI vanno perse, cambiare `inputs` qui)
Le STL sono in posizione di montaggio: nello slicer capovolgerle entrambe.
"""
import math
import os
import FreeCAD as App, Part, Sketcher, MeshPart

V = App.Vector
# Radice del progetto = cartella padre di cad/, ovunque sia il repository.
try:
    BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.sep
except NameError:  # __file__ non definito (es. lanciato come macro): usa la cartella corrente
    BASE = os.getcwd() + os.sep
os.makedirs(BASE + "output/test", exist_ok=True)  # uscite di prova, separate da quelle vere
OUT = BASE + "cad/tappo_prototipo.FCStd"
doc = App.newDocument("Tappo_prototipo")
XZ = App.Rotation(V(1, 0, 0), 90)  # sketch x -> X, sketch y -> Z
S = "Parametri."

# ------------------------------------------------------------------ parametri
inputs = [
    ("Palla", None, None),
    ("Sfera_diametro", 80, "diametro esterno della palla"),
    ("Parete", 1.6, "spessore base della parete (base_thickness)"),
    ("Taglio_diametro", 40, "diametro esterno del taglio in alto = diametro del coperchio"),
    ("Lucina (misure reali)", None, None),
    ("LED_d", 5, "diametro LED"),
    ("LED_h", 6, "quanto sporge il LED dalla parte piatta"),
    ("Piatto_w", 14, "larghezza della parte piatta attorno al LED"),
    ("Rastr_h", 15, "altezza del tratto che si allarga"),
    ("Corpo_w", 23, "larghezza massima del corpo"),
    ("Corpo_h", 26, "altezza corpo, dal piatto alla spalla"),
    ("Collo_w", 11, "larghezza collo = diametro del cilindro del collo"),
    ("Collo_h", 9, "altezza collo"),
    ("Spessore", 12, "spessore costante della lucina"),
    ("Tappo integrato", None, None),
    ("Tappo_spessore", 4, "altezza del disco filettato sopra il taglio"),
    ("Gioco", 0.3, "gioco tra lucina e alloggio, per lato"),
    ("Alloggio_parete", 1.2, "parete dell'alloggio"),
    ("Fondo", 1.2, "spessore del fondo dell'alloggio"),
    ("LED_foro_gioco", 0.5, "gioco radiale del foro per il LED"),
    ("Base_spessore", 2, "base piatta interna sotto il piano di giunzione (alloggio-tappo-parete)"),
    ("Filettatura e coperchio", None, None),
    ("Filetto_passo", 2, "passo della filettatura"),
    ("Filetto_prof", 0.8, "profondita' del filetto (fianchi a 45 gradi)"),
    ("Filetto_base", 1.8, "larghezza del filetto alla radice"),
    ("Filetto_punta", 0.2, "larghezza del filetto in punta"),
    ("Gioco_filetto", 0.3, "gioco radiale tra filetto del tappo e del coperchio"),
    ("Coperchio_spessore", 1.6, "spessore del piano del coperchio"),
    ("Coperchio_parete", 1.2, "parete della gonna del coperchio"),
    ("Gioco_assiale", 0.3, "distanza tra gonna del coperchio e piano di taglio"),
    ("Gioco_collo", 0.5, "gioco radiale del foro per collo e laccio"),
    ("Foro_collo_stretta", 2, "riduzione del raggio del foro collo: aderenza in chiusura (prova di stampa 1)"),
    ("Coperchio_raccordo", 1, "raccordo bordo esterno del piano, lato piatto di stampa (anti elephant foot, > 0)"),
    ("Prova di stampa", None, None),
    ("Calotta_margine", 1, "la calotta di prova parte questo sotto il fondo dell'alloggio"),
]
derived = [
    ("Calcolati (non modificare)", None, None),
    ("R_int", "=Sfera_diametro / 2 - Parete", "raggio interno della palla"),
    ("Taglio_z", "=sqrt((Sfera_diametro / 2) ^ 2 - (Taglio_diametro / 2) ^ 2)",
     "quota del piano di taglio dal centro"),
    ("Allog_ext", "=Gioco + Alloggio_parete", "offset esterno dell'alloggio"),
    ("Tappo_top_z", "=Taglio_z + Tappo_spessore", "quota faccia superiore del tappo"),
    ("Piatto_z", "=Tappo_top_z - Corpo_h", "quota della parte piatta della lucina"),
    ("Rastr_z", "=Piatto_z + Rastr_h", "quota del punto piu' largo"),
    ("Fondo_z", "=Piatto_z - Fondo", "quota sotto il fondo dell'alloggio"),
    ("LED_punta_z", "=Piatto_z - LED_h", "punta del LED: distanza sopra il centro"),
    ("Coperchio_r", "=Taglio_diametro / 2", "raggio esterno del coperchio (a filo del taglio)"),
    ("Filetto_r_cop", "=Coperchio_r - Coperchio_parete", "raggio interno della gonna del coperchio"),
    ("Filetto_D", "=2 * (Filetto_r_cop - Gioco_filetto)", "diametro esterno filetto del tappo"),
    ("Filetto_r_fondo", "=Filetto_D / 2 - Filetto_prof", "raggio di fondo del filetto del tappo"),
    ("Foro_collo_r", "=sqrt((Collo_w / 2) ^ 2 + (Spessore / 2) ^ 2) + Gioco_collo - Foro_collo_stretta",
     "raggio del foro per collo e laccio nel coperchio"),
    ("Margine_tasca", "=Filetto_r_fondo - sqrt((Corpo_w / 2 + Gioco) ^ 2 + (Spessore / 2 + Gioco) ^ 2)",
     "parete minima tra tasca e fondo del filetto (>= 1.2)"),
    ("Base_z", "=Taglio_z - Base_spessore", "quota della faccia inferiore della base"),
    ("Base_r", "=sqrt(R_int ^ 2 - Base_z ^ 2)", "raggio della base dove tocca la parete"),
]
sh = doc.addObject("Spreadsheet::Sheet", "Parametri")
sh.set("A1", "Parametro"); sh.set("B1", "Valore (mm)"); sh.set("C1", "Descrizione")
row = 2
for name, val, desc in inputs + derived:
    sh.set(f"A{row}", name)
    if val is not None:
        sh.set(f"B{row}", str(val))
        sh.setAlias(f"B{row}", name)
        sh.set(f"C{row}", desc)
    row += 1
sh.setColumnWidth("A", 200); sh.setColumnWidth("C", 420)
doc.recompute()
p = {n: float(sh.get(n)) for n, v, _ in inputs + derived if v is not None}


# ------------------------------------------------------------------ helpers
def doc_eval(expr):
    e = expr
    for k in sorted(p, key=len, reverse=True):
        e = e.replace(S + k, repr(p[k]))
    return eval(e, {"sqrt": math.sqrt})


def pin_points(sk, pts, num):
    for k, (xe, ze) in enumerate(pts):
        g, pos = k, 1
        ix = sk.addConstraint(Sketcher.Constraint("DistanceX", -1, 1, g, pos, num[k][0]))
        iz = sk.addConstraint(Sketcher.Constraint("DistanceY", -1, 1, g, pos, num[k][1]))
        sk.setExpression(f"Constraints[{ix}]", xe)
        sk.setExpression(f"Constraints[{iz}]", ze)


def polygon(name, pts):
    """Closed polygon in XZ; every vertex pinned to the origin by expressions."""
    num = [(doc_eval(x), doc_eval(z)) for x, z in pts]
    n = len(pts)
    sk = doc.addObject("Sketcher::SketchObject", name)
    sk.Placement = App.Placement(V(0, 0, 0), XZ)
    for i in range(n):
        a, b = num[i], num[(i + 1) % n]
        sk.addGeometry(Part.LineSegment(V(a[0], a[1], 0), V(b[0], b[1], 0)), False)
    for i in range(n):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % n, 1))
    pin_points(sk, pts, num)
    return sk


def profile(name, right):
    """Polygon symmetric about Z: right = right-side points bottom -> top."""
    left = [("-(" + x + ")", z) for x, z in reversed(right)]
    return polygon(name, [left[-1]] + right + left[:-1])


def extrude(name, sk, width_expr):
    e = doc.addObject("Part::Extrusion", name)
    e.Base = sk; e.DirMode = "Normal"; e.Solid = True; e.Symmetric = True
    e.LengthFwd = doc_eval(width_expr)
    e.setExpression("LengthFwd", width_expr)
    sk.Visibility = False
    return e


def cylinder(name, r_expr, h_expr, z_expr):
    c = doc.addObject("Part::Cylinder", name)
    c.setExpression("Radius", r_expr); c.setExpression("Height", h_expr)
    c.setExpression("Placement.Base.z", z_expr)
    return c


def box(name, z_expr, h=100):
    b = doc.addObject("Part::Box", name)
    b.Length = b.Width = 200; b.Height = h
    b.Placement = App.Placement(V(-100, -100, 0), App.Rotation())
    b.setExpression("Placement.Base.z", z_expr)
    return b


def boolean(kind, name, *objs):
    o = doc.addObject(kind, name)
    if kind == "Part::MultiFuse":
        o.Shapes = list(objs)
    else:
        o.Base, o.Tool = objs
    for x in objs:
        x.Visibility = False
    return o


def thread(name, r_expr, z0_expr, h_expr, outward):
    """Helical trapezoid ridge on radius r (outward: external thread)."""
    hx = doc.addObject("Part::Helix", name + "_elica")
    for prop, e in (("Pitch", S + "Filetto_passo"), ("Radius", r_expr), ("Height", h_expr)):
        setattr(hx, prop, doc_eval(e))
        hx.setExpression(prop, e)
    hx.Placement = App.Placement(V(0, 0, doc_eval(z0_expr)), App.Rotation())
    hx.setExpression("Placement.Base.z", z0_expr)
    root = f"{r_expr} {'-' if outward else '+'} 0.1"
    tip = f"{r_expr} {'+' if outward else '-'} {S}Filetto_prof"
    zb, zt = f"{S}Filetto_base / 2", f"{S}Filetto_punta / 2"
    sk = polygon(name + "_profilo", [
        (root, f"{z0_expr} - {zb}"), (tip, f"{z0_expr} - {zt}"),
        (tip, f"{z0_expr} + {zt}"), (root, f"{z0_expr} + {zb}")])
    sw = doc.addObject("Part::Sweep", name)
    sw.Sections = [sk]; sw.Spine = (hx, []); sw.Solid = True; sw.Frenet = True
    sk.Visibility = False; hx.Visibility = False
    return sw


# ------------------------------------------------------------------ palla (sostituto liscio della litofania)
s_out = doc.addObject("Part::Sphere", "Sfera_esterna")
s_out.setExpression("Radius", S + "Sfera_diametro / 2")
s_in = doc.addObject("Part::Sphere", "Sfera_interna")
s_in.setExpression("Radius", S + "R_int")
guscio = boolean("Part::Cut", "Guscio", s_out, s_in)
palla = boolean("Part::Cut", "Palla_tagliata", guscio, box("Box_taglio", S + "Taglio_z"))

# ------------------------------------------------------------------ tappo integrato
disco = cylinder("Disco", S + "Filetto_r_fondo", S + "Tappo_spessore", S + "Taglio_z")
filetto_t = thread("Filetto_tappo_grezzo", S + "Filetto_r_fondo",
                   f"{S}Taglio_z - {S}Filetto_passo", f"{S}Tappo_spessore + 2 * {S}Filetto_passo",
                   outward=True)
rifilo_t = cylinder("Rifilo_tappo", S + "Filetto_D / 2 + 1", S + "Tappo_spessore", S + "Taglio_z")
filetto_tappo = boolean("Part::Common", "Filetto_tappo", filetto_t, rifilo_t)

# base piatta interna: disco sotto il piano di giunzione, dall'alloggio alla parete
sfera_base = doc.addObject("Part::Sphere", "Sfera_base")
sfera_base.setExpression("Radius", S + "R_int + 0.05")  # leggera sovrapposizione con la parete
fascia = box("Fascia_base", S + "Base_z")
fascia.setExpression("Height", S + "Base_spessore")
riempimento = boolean("Part::Common", "Base_interna", sfera_base, fascia)

prof_ext = profile("Profilo_alloggio", [
    (f"{S}Piatto_w / 2 + {S}Allog_ext", f"{S}Fondo_z"),
    (f"{S}Corpo_w / 2 + {S}Allog_ext", f"{S}Rastr_z"),
    (f"{S}Corpo_w / 2 + {S}Allog_ext", f"{S}Taglio_z"),
])
alloggio = extrude("Alloggio", prof_ext, f"{S}Spessore + 2 * {S}Allog_ext")
prof_tasca = profile("Profilo_tasca", [
    (f"{S}Piatto_w / 2 + {S}Gioco", f"{S}Piatto_z"),
    (f"{S}Corpo_w / 2 + {S}Gioco", f"{S}Rastr_z"),
    (f"{S}Corpo_w / 2 + {S}Gioco", f"{S}Tappo_top_z + 5"),
])
tasca = extrude("Tasca", prof_tasca, f"{S}Spessore + 2 * {S}Gioco")
foro_led = cylinder("Foro_LED", S + "LED_d / 2 + " + S + "LED_foro_gioco",
                    S + "Fondo + 2", S + "Fondo_z - 1")
pieno = boolean("Part::MultiFuse", "Palla_piena", palla, disco, filetto_tappo, riempimento, alloggio)
vuoti = boolean("Part::MultiFuse", "Vuoti", tasca, foro_led)
palla_tappo = boolean("Part::Cut", "Palla_con_tappo", pieno, vuoti)

# ------------------------------------------------------------------ coperchio a vite
gonna_z = f"{S}Taglio_z + {S}Gioco_assiale"
gonna_h = f"{S}Tappo_top_z - {gonna_z}"
# piano con raccordo sul bordo esterno superiore (sta sul piatto quando si stampa capovolto):
# cilindro basso pieno + cilindro rientrato del raggio + toro, il tutto rifilato al cilindro pieno
F = S + "Coperchio_raccordo"
piano_a = cylinder("Piano_a", S + "Coperchio_r", f"{S}Coperchio_spessore - {F}", S + "Tappo_top_z")
piano_b = cylinder("Piano_b", f"{S}Coperchio_r - {F}", S + "Coperchio_spessore", S + "Tappo_top_z")
toro = doc.addObject("Part::Torus", "Toro_raccordo")
toro.setExpression("Radius1", f"{S}Coperchio_r - {F}")
toro.setExpression("Radius2", F)
toro.setExpression("Placement.Base.z", f"{S}Tappo_top_z + {S}Coperchio_spessore - {F}")
piano_ing = cylinder("Piano_ingombro", S + "Coperchio_r", S + "Coperchio_spessore", S + "Tappo_top_z")
piano = boolean("Part::Common", "Piano_coperchio",
                boolean("Part::MultiFuse", "Piano_grezzo", piano_a, piano_b, toro), piano_ing)
gonna_est = cylinder("Gonna_est", S + "Coperchio_r", gonna_h, gonna_z)
gonna_int = cylinder("Gonna_int", S + "Filetto_r_cop", f"{gonna_h} + 1", f"{gonna_z} - 0.5")
gonna = boolean("Part::Cut", "Gonna", gonna_est, gonna_int)
filetto_c = thread("Filetto_coperchio_grezzo", S + "Filetto_r_cop",
                   f"{S}Taglio_z - {S}Filetto_passo / 2",  # sfasato di mezzo passo = avvitato
                   f"{S}Tappo_spessore + 2 * {S}Filetto_passo", outward=False)
rifilo_c = cylinder("Rifilo_coperchio", S + "Filetto_r_cop + 0.5", gonna_h, gonna_z)
filetto_cop = boolean("Part::Common", "Filetto_coperchio", filetto_c, rifilo_c)
foro_collo = cylinder("Foro_collo", S + "Foro_collo_r", f"{S}Coperchio_spessore + 2",
                      f"{S}Tappo_top_z - 1")
cop_pieno = boolean("Part::MultiFuse", "Coperchio_pieno", piano, gonna, filetto_cop)
coperchio = boolean("Part::Cut", "Coperchio", cop_pieno, foro_collo)

# ------------------------------------------------------------------ lucina (solo riferimento)
prof_luce = profile("Profilo_lucina", [
    (f"{S}Piatto_w / 2", f"{S}Piatto_z"),
    (f"{S}Corpo_w / 2", f"{S}Rastr_z"),
    (f"{S}Corpo_w / 2", f"{S}Tappo_top_z"),
])
corpo = extrude("Corpo_lucina", prof_luce, f"{S}Spessore")
collo = cylinder("Collo_lucina", S + "Collo_w / 2", S + "Collo_h", S + "Tappo_top_z")
led = cylinder("LED", S + "LED_d / 2", S + "LED_h", S + "LED_punta_z")
lucina = boolean("Part::MultiFuse", "Lucina", corpo, collo, led)

# ------------------------------------------------------------------ calotta di prova
calotta = boolean("Part::Common", "Calotta_prova", palla_tappo,
                  box("Box_calotta", f"{S}Fondo_z - {S}Calotta_margine"))
palla_tappo.Visibility = True

doc.recompute()

# ------------------------------------------------------------------ verifiche
for k in ("Taglio_z", "Tappo_top_z", "Filetto_D", "Filetto_r_fondo", "Margine_tasca",
          "Piatto_z", "Fondo_z", "LED_punta_z", "Base_z", "Base_r", "Foro_collo_r"):
    print(f"RES {k} = {float(sh.get(k)):.2f}")
bad_sk = [o.Name for o in doc.Objects if o.TypeId.startswith("Sketcher")
          and not (o.solve() == 0 and o.FullyConstrained)]
print("RES sketch non risolti:", bad_sk)
bad = [o.Name for o in doc.Objects if o.TypeId.startswith("Part") and not o.Shape.isValid()]
print("RES invalid shapes:", bad)
for o in (palla_tappo, coperchio, calotta):
    print("RES %s volume %.0f mm3, solids %d" % (o.Name, o.Shape.Volume, len(o.Shape.Solids)))
print("RES gioco radiale foro coperchio / collo %.2f mm" % (p["Foro_collo_r"] - p["Collo_w"] / 2))
print("RES base interna volume %.0f mm3" % riempimento.Shape.Volume)
for a, b in ((coperchio, palla_tappo), (coperchio, lucina), (lucina, palla_tappo)):
    print("RES interferenza %s/%s %.3f mm3" % (a.Name, b.Name, a.Shape.common(b.Shape).Volume))
for o, fn in ((coperchio, "prova_coperchio.stl"), (calotta, "prova_calotta.stl")):
    m = MeshPart.meshFromShape(Shape=o.Shape, LinearDeflection=0.02, AngularDeflection=0.1)
    m.write(BASE + "output/test/" + fn)
    print("RES", fn, "facets", m.CountFacets, "solid", m.isSolid(), "nonmanifold", m.hasNonManifolds())
doc.saveAs(OUT)
print("RES saved")

"""Build Readout: a variable font (wght 100–900) where values shape into gauges.

    python3 sources/build.py

Text glyphs come from Inter's variable font (SIL OFL 1.1, sources/inter/).
Gauge glyphs are drawn here at nine masters with identical point structure,
so they interpolate along the same weight axis as the text.

Shaping (GSUB)
  calt  : N% (0–100) → bar gauge. Decimals round half up, but never up to
          100 or down to 0 unless the value is exactly that (99.6% → 99,
          0.04% → 1). Up to four decimal places. Blocked when the value is
          preceded by a digit, . , / or a sign (+ - − ± –).
  ss01  : ring       ss02 : pie       ss03 : battery
  COLR  : (v1, "Readout Color" only) rings and pies draw a full backing at
          BACKING_ALPHA of the text colour. "Readout" has no colour table.
          Fractions n/d (d ≤ 12) shape the same way: 3/7 → 43.

Geometry, per master
  S = STROKE_RATIO × stem of Inter's lowercase l at that weight
  G = S × gap factor × GAP_SCALE   (outline-to-fill gap)
  H = GAUGE_HEIGHT × cap height, centred on the cap height
"""
import math, os, time
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import ttProgram
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates, flagOnCurve, flagOverlapSimple
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.pens.boundsPen import BoundsPen
from fontTools.varLib import instancer
from fontTools.varLib.hvar import add_HVAR
from fontTools.varLib.models import VariationModel, normalizeValue, piecewiseLinearMap
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.misc.timeTools import timestampSinceEpoch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "sources/inter/InterVariable-latin.woff2")

FAMILY = "Readout"
VERSION = 0.5
AUTHOR = "Tom Creighton"

STYLES = ["bar", "ring", "pie", "batt"]
FRACTION_MAX_D = 12
GAUGE_HEIGHT = 0.96     # × cap height
STROKE_RATIO = 0.8      # × stem of lowercase l
GAP_SCALE = 1.5
RING_CORNER = 0.25      # ring corner fillet radius, × S
GAUGE_DROP = 0.015      # gauges sit this much below the cap-height centre, × cap height
BACKING_ALPHA = 0.2     # COLRv1 backing behind rings and pies, × text colour
# weight → gap factor. 300/400/700 tuned by eye; the rest hold the absolute
# gap near 200–250 units so thin weights keep air and black has room to fill.
MASTERS = {100: 3.6, 200: 1.9, 300: 1.3, 400: 1.0, 500: 0.86, 600: 0.77, 700: 0.7, 800: 0.6, 900: 0.52}
DEFAULT = 400
SEG = math.pi / 4       # quadratic arc segments ≤ 45°
SIGNS = "+-−±–"         # a sign right before a value means change, not amount


# ---------------------------------------------------------------- geometry
class C:
    """TrueType contour as (x, y, on_curve) points, implicitly closed."""
    def __init__(self, x, y):
        self.p = [(x, y, True)]

    def L(self, x, y):
        self.p.append((x, y, True)); return self

    def A(self, cx, cy, r, a0, a1, close=False, n=None):
        """Quadratic arc. Segment count from the sweep, or fixed by n where the
        sweep differs between masters (keeps point structure identical)."""
        if n is None:
            n = max(1, math.ceil(abs(a1 - a0) / SEG - 1e-9))
        d = (a1 - a0) / n
        for i in range(n):
            t0, t1 = a0 + i * d, a0 + (i + 1) * d
            tm, k = (t0 + t1) / 2, r / math.cos(d / 2)
            self.p.append((cx + k * math.cos(tm), cy + k * math.sin(tm), False))
            if not (close and i == n - 1):
                self.p.append((cx + r * math.cos(t1), cy + r * math.sin(t1), True))
        return self


def circle(cx, cy, r):
    return C(cx + r, cy).A(cx, cy, r, 0, 2 * math.pi, close=True)


def rrect(x0, y0, x1, y1, rad):
    rad = max(0, min(rad, (x1 - x0) / 2, (y1 - y0) / 2))
    c = C(x0 + rad, y0).L(x1 - rad, y0)
    c.A(x1 - rad, y0 + rad, rad, -math.pi / 2, 0).L(x1, y1 - rad)
    c.A(x1 - rad, y1 - rad, rad, 0, math.pi / 2).L(x0 + rad, y1)
    c.A(x0 + rad, y1 - rad, rad, math.pi / 2, math.pi).L(x0, y0 + rad)
    c.A(x0 + rad, y0 + rad, rad, math.pi, 1.5 * math.pi, close=True)
    return c


def battery_body(x0, y0, x1, y1, rad, cy, nw, nh, nr):
    nr = min(nr, nw, nh / 2)
    c = C(x0 + rad, y0).L(x1 - rad, y0)
    c.A(x1 - rad, y0 + rad, rad, -math.pi / 2, 0).L(x1, cy - nh / 2)
    c.L(x1 + nw - nr, cy - nh / 2).A(x1 + nw - nr, cy - nh / 2 + nr, nr, -math.pi / 2, 0)
    c.L(x1 + nw, cy + nh / 2 - nr).A(x1 + nw - nr, cy + nh / 2 - nr, nr, 0, math.pi / 2)
    c.L(x1, cy + nh / 2).L(x1, y1 - rad)
    c.A(x1 - rad, y1 - rad, rad, 0, math.pi / 2).L(x0 + rad, y1)
    c.A(x0 + rad, y1 - rad, rad, math.pi / 2, math.pi).L(x0, y0 + rad)
    c.A(x0 + rad, y0 + rad, rad, math.pi, 1.5 * math.pi, close=True)
    return c


def area(pts):
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
               for i in range(len(pts))) / 2


def drawers(capH, stem, gap_factor):
    """Gauge drawers for one master: value p in [0,1] → (advance, [(contour, is_hole)])."""
    S = stem * STROKE_RATIO
    G = S * gap_factor * GAP_SCALE
    H = capH * GAUGE_HEIGHT
    R, cy, sb = H / 2, capH / 2 - GAUGE_DROP * capH, S

    def fill(ix0, ix1, iy0, iy1, frad, p, minfrac):
        # a fill never starts as a sliver: the bar's pill starts as a dot,
        # the battery's block at 0.4 × its height
        fmin = max(2 * frad, (iy1 - iy0) * minfrac)
        return rrect(ix0, iy0, ix0 + fmin + (ix1 - ix0 - fmin) * p, iy1, frad)

    def bar(p):
        w = H * 2.5
        x0, x1, y0, y1 = sb, sb + w, cy - R, cy + R
        parts = [(rrect(x0, y0, x1, y1, R), False), (rrect(x0 + S, y0 + S, x1 - S, y1 - S, R - S), True)]
        if p > 0:
            iy0, iy1 = y0 + S + G, y1 - S - G
            parts.append((fill(x0 + S + G, x1 - S - G, iy0, iy1, (iy1 - iy0) / 2, p, 0), False))
        return w + 2 * sb, parts

    def batt(p):
        w, rad = H * 1.8, H * 0.24
        x0, x1, y0, y1 = sb, sb + w, cy - R, cy + R
        parts = [(battery_body(x0, y0, x1, y1, rad, cy, S, H * 0.4, S * 0.4), False),
                 (rrect(x0 + S, y0 + S, x1 - S, y1 - S, max(0, rad - S)), True)]
        if p > 0:
            # fill corners keep a small radius at every weight (no zero-length curves)
            parts.append((fill(x0 + S + G, x1 - S - G, y0 + S + G, y1 - S - G, max(S * 0.15, rad - S - G), p, 0.4), False))
        return w + S + 2 * sb, parts

    def ring(p):
        cx, a0 = sb + R, math.pi / 2
        if p <= 0:
            return H + 2 * sb, []
        if p >= 1:
            return H + 2 * sb, [(circle(cx, cy, R), False), (circle(cx, cy, R - S), True)]
        Ri, mid = R - S, R - S / 2
        smin = S / mid                                   # minimum: about one stroke long
        sweep = smin + (2 * math.pi - smin) * p
        a1 = a0 - sweep
        n = max(1, math.ceil(2 * math.pi * p / SEG - 1e-9))   # from p only: same in every master
        s_lim = math.sin(min(sweep * 0.45, 0.6))         # shrink fillets on short arcs
        rc = min(RING_CORNER * S, Ri * s_lim / (1 - s_lim))
        do, di = math.asin(rc / (R - rc)), math.asin(rc / (Ri + rc))
        at = lambda t, r: (cx + r * math.cos(t), cy + r * math.sin(t))
        c = C(*at(a0 - do, R))
        c.A(cx, cy, R, a0 - do, a1 + do, n=n)                                  # outer edge
        c.A(*at(a1 + do, R - rc), rc, a1 + do, a1 - math.pi / 2, n=2)          # end, outer fillet
        c.L(*at(a1, (Ri + rc) * math.cos(di)))
        c.A(*at(a1 + di, Ri + rc), rc, a1 - math.pi / 2, a1 + di - math.pi, n=2)   # end, inner fillet
        c.A(cx, cy, Ri, a1 + di, a0 - di, n=n)                                 # inner edge
        c.A(*at(a0 - di, Ri + rc), rc, a0 - di + math.pi, a0 + math.pi / 2, n=2)   # start, inner fillet
        c.L(*at(a0, (R - rc) * math.cos(do)))
        c.A(*at(a0 - do, R - rc), rc, a0 + math.pi / 2, a0 - do, n=2, close=True)  # start, outer fillet
        return H + 2 * sb, [(c, False)]

    def pie(p):
        cx, a0 = sb + R, math.pi / 2
        if p <= 0:
            return H + 2 * sb, []
        if p >= 1:
            return H + 2 * sb, [(circle(cx, cy, R), False)]
        return H + 2 * sb, [(C(cx, cy).L(cx, cy + R).A(cx, cy, R, a0, a0 - 2 * math.pi * p), False)]

    return dict(bar=bar, ring=ring, pie=pie, batt=batt)


# ---------------------------------------------------------------- features
def rounded(n, d):
    """Integer part n, first decimal d → gauge value. Half up, but never to
    100 or 0 unless exact (0.0x with a nonzero later digit arrives as d=1)."""
    r = n + (1 if d >= 5 else 0)
    if n < 100 and r >= 100:
        r = 99
    if n == 0 and d > 0:
        r = max(r, 1)
    return r


def build_fea(nm):
    g = lambda s: " ".join(nm[c] for c in s)
    sign = " ".join(nm[c] for c in SIGNS)
    pc, sl, pt = nm["%"], nm["/"], nm["."]
    L = [
        f"@D = [{g('0123456789')}];",
        f"@NZ = [{g('123456789')}];",
        f"@PUNCT = [{pt} {nm[',']} {sl} {sign}];",      # blocks a value when right before it
        "@PRE = [@D @PUNCT];",
        f"@POST = [@D {sl}];",
        "@DM = [dz dn];",                               # hidden trailing decimals
        "",
        f"lookup TO_MARK {{ sub {nm['0']} by dz; sub @NZ by dn; }} TO_MARK;",
        f"lookup ZERO_TO_ONE {{ sub {nm['0']} by {nm['1']}; }} ZERO_TO_ONE;",
    ]
    # gauge ligatures, one lookup per input shape so a nested ligature can
    # never match a shorter prefix of its input
    shapes = {}
    for n in range(101):
        shapes.setdefault(f"P{len(str(n))}", []).append(f"  sub {g(str(n))} {pc} by bar_{n};")
    for n in range(100):
        for d in range(10):
            shapes.setdefault(f"Q{len(str(n))}", []).append(
                f"  sub {g(str(n))} {pt} {g(str(d))} {pc} by bar_{rounded(n, d)};")
    shapes["Q3"] = [f"  sub {g('100')} {pt} {g('0')} {pc} by bar_100;"]
    for den in range(1, FRACTION_MAX_D + 1):
        for num in range(den + 1):
            shapes.setdefault(f"F{len(str(num))}{len(str(den))}", []).append(
                f"  sub {g(str(num))} {sl} {g(str(den))} by bar_{round(num / den * 100)};")
    for k, rules in shapes.items():
        flag = "  lookupflag IgnoreMarks;\n" if k.startswith("Q") else ""
        L += [f"lookup G_{k} {{\n{flag}" + "\n".join(rules) + f"\n}} G_{k};"]

    def rule(pat, key, frac=False):
        marked = " ".join(x + "'" for x in pat)
        out = [f"  ignore sub @PRE {marked};"]
        if frac:
            out.append(f"  ignore sub {marked} @POST;")
        out.append(f"  sub {pat[0]}' lookup G_{key} " + " ".join(x + "'" for x in pat[1:]) + ";")
        return out

    D = "@D"
    L.append("\nfeature calt {")
    # 1. hide the 2nd–4th decimal digits of a valid value (1–2 digit integer part)
    L += ["  lookupflag 0;",
          f"  ignore sub @D @D @D {pt} @D @D';",
          f"  ignore sub @PUNCT @D {pt} @D @D';",
          f"  ignore sub @PUNCT @D @D {pt} @D @D';"]
    for tail in [f"{pc}", f"@D {pc}", f"@D @D {pc}"]:
        L.append(f"  sub @D {pt} @D @D' lookup TO_MARK {tail};")
    for tail in [f"{pc}", f"@D {pc}"]:
        L.append(f"  sub @DM @D' lookup TO_MARK {tail};")
    # 2. 0.0x with a nonzero later digit is not zero: bump the first decimal
    #    (looks at raw digits: it runs at a position before they are hidden)
    z = nm["0"]
    L.append(f"  ignore sub @PRE {z} {pt} {z}';")
    for tail in [f"@NZ {pc}", f"@NZ @D {pc}", f"@NZ @D @D {pc}",
                 f"{z} @NZ {pc}", f"{z} @NZ @D {pc}", f"{z} {z} @NZ {pc}"]:
        L.append(f"  sub {z} {pt} {z}' lookup ZERO_TO_ONE {tail};")
    # 3. gauges, skipping hidden decimals; longest shapes first
    L.append("  lookupflag IgnoreMarks;")
    for pat, key in [([D, D, D, pt, D, pc], "Q3"), ([D, D, pt, D, pc], "Q2"), ([D, pt, D, pc], "Q1"),
                     ([D, D, D, pc], "P3"), ([D, D, pc], "P2"), ([D, pc], "P1")]:
        L += rule(pat, key)
    for pat, key in [([D, D, sl, D, D], "F22"), ([D, sl, D, D], "F12"), ([D, sl, D], "F11")]:
        L += rule(pat, key, frac=True)
    L.append("} calt;\n")

    names = {"ring": "Ring", "pie": "Pie", "batt": "Battery"}
    for i, st in enumerate(STYLES[1:], start=1):
        L.append(f"feature ss0{i} {{\n  featureNames {{ name \"{names[st]}\"; }};")
        L += [f"  sub bar_{n} by {st}_{n};" for n in range(101)]
        L.append(f"}} ss0{i};\n")

    return "\n".join(L)


# ---------------------------------------------------------------- build
def outline(parts, orient):
    pts, ends = [], []
    for i, (c, _) in enumerate(parts):
        q = c.p
        if orient[i]:
            q = [q[0]] + q[1:][::-1]
        pts += q
        ends.append(len(pts) - 1)
    return pts, ends


def main():
    vf = TTFont(SRC)
    capH = vf["OS/2"].sCapHeight
    ax = vf["fvar"].axes[0]
    seg = vf["avar"].segments["wght"] if "avar" in vf else {}
    norm = lambda w: piecewiseLinearMap(normalizeValue(w, (ax.minValue, ax.defaultValue, ax.maxValue)), seg)
    weights = sorted(MASTERS, key=lambda w: (w != DEFAULT, w))          # default first
    model = VariationModel([{"wght": norm(w)} if w != DEFAULT else {} for w in weights], axisOrder=["wght"])

    stems = {}
    for w in MASTERS:
        inst = instancer.instantiateVariableFont(TTFont(SRC), {"wght": w})
        gs = inst.getGlyphSet(); bp = BoundsPen(gs); gs["l"].draw(bp)
        stems[w] = bp.bounds[2] - bp.bounds[0]

    nm = {chr(c): n for c, n in vf.getBestCmap().items() if c < 0x10000}
    D = {w: drawers(capH, stems[w], MASTERS[w]) for w in MASTERS}
    glyf, hmtx, gvar = vf["glyf"], vf["hmtx"], vf["gvar"]
    order = list(vf.getGlyphOrder())

    def add_glyph(name, per_master):
        adv0, parts0 = per_master[DEFAULT]
        # TrueType: fills clockwise, holes counter-clockwise; decided once, applied to all masters
        orient = [(area([(x, y) for x, y, _ in c.p]) > 0) != hole for c, hole in parts0]
        outs = {w: outline(per_master[w][1], orient) for w in MASTERS}
        n = len(outs[DEFAULT][0])
        assert all(len(outs[w][0]) == n for w in MASTERS), name
        gl = Glyph()
        if n:
            pts, ends = outs[DEFAULT]
            gl.numberOfContours = len(ends)
            gl.coordinates = GlyphCoordinates([(round(x), round(y)) for x, y, _ in pts])
            gl.flags = bytearray(flagOnCurve if on else 0 for _, _, on in pts)
            gl.flags[0] |= flagOverlapSimple
            gl.endPtsOfContours = ends
            gl.program = ttProgram.Program(); gl.program.fromBytecode(b"")
            gl.recalcBounds(glyf)
            lsb = gl.xMin
        else:
            gl.numberOfContours = 0
            lsb = 0
        glyf.glyphs[name] = gl
        hmtx.metrics[name] = (round(adv0), lsb)
        order.append(name)
        vals = [GlyphCoordinates([(round(x), round(y)) for x, y, _ in outs[w][0]] +
                                 [(0, 0), (round(per_master[w][0]), 0), (0, 0), (0, 0)])
                for w in weights]
        tvs = []
        for support, d in zip(model.supports[1:], model.getDeltas(vals)[1:]):
            dl = [(round(x), round(y)) for x, y in d]
            if any(x or y for x, y in dl):
                tvs.append(TupleVariation(support, dl))
        gvar.variations[name] = tvs

    for st in STYLES:
        for v in range(101):
            add_glyph(f"{st}_{v}", {w: D[w][st](v / 100) for w in MASTERS})
    # plain-outline copies for the colour layers: COLRv1 paints point at these,
    # never at a glyph that has its own colour record (CoreText fills the bounding
    # box instead of the outline when a layer points at a colour glyph)
    for st in ("ring", "pie"):
        add_glyph(f"{st}.back", {w: D[w][st](1.0) for w in MASTERS})
        for v in range(1, 101):
            add_glyph(f"{st}_{v}.fill", {w: D[w][st](v / 100) for w in MASTERS})
    for mark in ("dz", "dn"):                       # hidden decimals: empty, zero width
        add_glyph(mark, {w: (0, []) for w in MASTERS})

    vf.setGlyphOrder(order)
    glyf.glyphOrder = order
    vf["post"].extraNames = []; vf["post"].mapping = {}
    gdef = vf["GDEF"].table.GlyphClassDef.classDefs
    gdef["dz"] = gdef["dn"] = 3                     # marks, so gauges can skip them

    del vf["GSUB"]                                  # Inter's features are replaced, not merged
    addOpenTypeFeaturesFromString(vf, build_fea(nm), tables=["GSUB", "name"])
    del vf["HVAR"]
    add_HVAR(vf)

    # ---- authoring metadata
    name = vf["name"]
    for rec in list(name.names):
        if rec.nameID < 26 and rec.nameID != 2:
            name.removeNames(nameID=rec.nameID)
    year = time.localtime().tm_year
    for nid, text in {
        0: f"Copyright {year} {AUTHOR}. Text glyphs from Inter, Copyright 2016 The Inter Project Authors (https://github.com/rsms/inter).",
        1: FAMILY, 3: f"{VERSION:.3f};NONE;{FAMILY}-Variable", 4: FAMILY,
        5: f"Version {VERSION:.3f}", 6: f"{FAMILY}-Variable",
        8: AUTHOR, 9: f"{AUTHOR} (gauges); Rasmus Andersson (Inter)",
        10: "Values shape into inline gauges: 72% becomes a bar, ring, pie or battery. Built on Inter.",
        13: "This Font Software is licensed under the SIL Open Font License, Version 1.1. "
            "This license is available with a FAQ at: https://openfontlicense.org",
        14: "https://openfontlicense.org", 25: FAMILY,
    }.items():
        name.setName(text, nid, 3, 1, 0x409)
    vf["OS/2"].achVendID = "NONE"
    vf["head"].fontRevision = VERSION
    vf["head"].modified = timestampSinceEpoch(time.time())

    # colour (COLRv1): rings and pies get a backing at BACKING_ALPHA of the text
    # colour. Layers use the plain .back / .fill outline glyphs. Without COLRv1 support the plain
    # glyph renders and the backing simply isn't there.
    from fontTools.colorLib.builder import buildCOLR, buildCPAL
    from fontTools.ttLib.tables import otTables as ot
    FG = 0xFFFF                                     # palette index for the text colour
    layer = lambda glyph, alpha: {"Format": ot.PaintFormat.PaintGlyph, "Glyph": glyph,
                                  "Paint": {"Format": ot.PaintFormat.PaintSolid, "PaletteIndex": FG, "Alpha": alpha}}
    colour = {}
    for st in ("ring", "pie"):
        for v in range(101):
            layers = [layer(f"{st}.back", BACKING_ALPHA)]
            if v > 0:
                layers.append(layer(f"{st}_{v}.fill", 1.0))
            colour[f"{st}_{v}"] = {"Format": ot.PaintFormat.PaintColrLayers, "Layers": layers}
    vf["COLR"] = buildCOLR(colour, version=1, glyphMap=vf.getReverseGlyphMap())

    # drop Inter glyphs only its replaced features could reach
    from fontTools import subset
    opt = subset.Options()
    opt.layout_features = ["*"]; opt.name_IDs = ["*"]; opt.name_languages = ["*"]
    opt.name_legacy = True; opt.notdef_outline = True; opt.glyph_names = True
    opt.hinting = True; opt.layout_scripts = ["*"]; opt.drop_tables = []
    sub = subset.Subsetter(opt)
    sub.populate(unicodes=vf.getBestCmap().keys())
    sub.subset(vf)
    vf["OS/2"].recalcAvgCharWidth(vf)
    # a palette nothing references (the subsetter drops it), but renderers
    # such as FreeType only read COLR when a CPAL table is present
    vf["CPAL"] = buildCPAL([[(0.0, 0.0, 0.0, 1.0)]])

    # Two fonts. "Readout Color" keeps the COLRv1 backing; "Readout" has no colour
    # table, because renderers without COLRv1 (Safari, iOS) draw colour glyphs as
    # boxes instead of falling back to the outlines.
    def save(font, family, stem):
        out = os.path.join(ROOT, f"fonts/variable/{stem}[wght].ttf")
        font.flavor = None
        font.save(out)
        font.flavor = "woff2"
        font.save(os.path.join(ROOT, f"fonts/webfonts/{stem}[wght].woff2"))
        font.save(os.path.join(ROOT, f"docs/fonts/{stem}.woff2"))   # served by the docs page
        print(out, len(font.getGlyphOrder()), "glyphs")

    def rename(font, family, ps):
        nm = font["name"]
        for nid, text in {1: family, 4: family, 6: f"{ps}-Variable", 25: ps,
                          3: f"{VERSION:.3f};NONE;{ps}-Variable"}.items():
            nm.removeNames(nameID=nid)
            nm.setName(text, nid, 3, 1, 0x409)

    import io
    buf = io.BytesIO(); vf.flavor = None; vf.save(buf)
    colour = TTFont(io.BytesIO(buf.getvalue()))
    rename(colour, f"{FAMILY} Color", f"{FAMILY}Color")
    save(colour, f"{FAMILY} Color", f"{FAMILY}Color")

    del vf["COLR"], vf["CPAL"]
    sub = subset.Subsetter(opt)                      # drop the colour-only layer glyphs
    sub.populate(unicodes=vf.getBestCmap().keys())
    sub.subset(vf)
    save(vf, FAMILY, FAMILY)


if __name__ == "__main__":
    main()

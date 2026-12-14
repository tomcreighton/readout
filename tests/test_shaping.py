"""Shaping regression tests for Readout.

    python3 tests/test_shaping.py      (or: pytest tests/)

Each case shapes a string with HarfBuzz and checks the visible glyphs.
"text" means the string must come out unchanged (no gauge).
"""
import os, sys
import uharfbuzz as hb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.join(ROOT, "fonts/variable/Readout[wght].ttf")
HIDDEN = {"dz", "dn"}   # zero-width marks that stand in for dropped decimals

CASES = [
    # whole percentages
    ("72%", {}, ["bar_72"]),
    ("0%", {}, ["bar_0"]),
    ("100%", {}, ["bar_100"]),
    ("Upload 72% done", {}, "Upload ", ["bar_72"], " done"),
    ("150%", {}, "text"),
    ("1000%", {}, "text"),
    # decimals: half up, never to 100 or 0 unless exact
    ("72.5%", {}, ["bar_73"]),
    ("72.4%", {}, ["bar_72"]),
    ("72.49%", {}, ["bar_72"]),
    ("72.50%", {}, ["bar_73"]),
    ("72.1234%", {}, ["bar_72"]),
    ("9.5%", {}, ["bar_10"]),
    ("99.5%", {}, ["bar_99"]),
    ("99.99%", {}, ["bar_99"]),
    ("100.0%", {}, ["bar_100"]),
    ("0.4%", {}, ["bar_1"]),
    ("0.04%", {}, ["bar_1"]),
    ("0.004%", {}, ["bar_1"]),
    ("0.0%", {}, ["bar_0"]),
    ("0.00%", {}, ["bar_0"]),
    ("10.04%", {}, ["bar_10"]),
    ("0.04", {}, "text"),
    ("100.04%", {}, "text"),
    ("1.04%", {}, ["bar_1"]),
    ("+0.04%", {}, "text"),
    ("72.12345%", {}, "text"),      # more than four decimals
    ("123.4%", {}, "text"),
    ("100.5%", {}, "text"),
    ("3.14159", {}, "text"),        # decimals without % are never touched
    ("1.25", {}, "text"),
    # signs mean change, not amount
    ("+12%", {}, "text"),
    ("-12%", {}, "text"),
    ("−12%", {}, "text"),
    ("±3%", {}, "text"),
    ("+2.5%", {}, "text"),
    # neighbours
    ("1,72%", {}, "text"),
    ("v2.72%", {}, ["v", "bar_3"]),        # a letter before a value doesn't block it
    # fractions
    ("3/7", {}, ["bar_43"]),
    ("11/12", {}, ["bar_92"]),
    ("1/20", {}, "text"),
    ("11/12/26", {}, "text"),
    ("+3/7", {}, "text"),
    ("3/7", {"ss02": 1}, ["pie_43"]),
    # styles and value
    ("72%", {"ss01": 1}, ["ring_72"]),
    ("72%", {"ss02": 1}, ["pie_72"]),
    ("72%", {"ss03": 1}, ["batt_72"]),
    ("72.5%", {"ss01": 1}, ["ring_73"]),
    ("72%", {"calt": 0}, "text"),
]


def load():
    blob = hb.Blob.from_file_path(FONT)
    face = hb.Face(blob)
    font = hb.Font(face)
    return font


def shape(font, text, features):
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, features)
    names = [font.glyph_to_string(i.codepoint) for i in buf.glyph_infos]
    return [n for n in names if n not in HIDDEN]


def plain(font, text):
    return shape(font, text, {"calt": 0, "liga": 0})


def expected(font, spec):
    out = []
    for part in spec:
        if part == "text":
            raise ValueError
        if isinstance(part, list):
            out += part
        elif part.startswith("text:"):
            out += plain(font, part[5:])
        else:
            out += plain(font, part)
    return out


def run():
    font = load()
    failures = 0
    for case in CASES:
        text, feats, *spec = case
        got = shape(font, text, feats)
        if spec == ["text"]:
            want = plain(font, text)
        else:
            want = expected(font, spec)
        ok = got == want
        failures += not ok
        flag = "ok  " if ok else "FAIL"
        f = " ".join(f"{k}={v}" for k, v in feats.items())
        print(f"{flag} {text!r:16} {f:10} → {' '.join(got)}" + ("" if ok else f"   (want {' '.join(want)})"))
    print(f"\n{len(CASES) - failures}/{len(CASES)} passed")
    return failures


def test_shaping():
    assert run() == 0


if __name__ == "__main__":
    sys.exit(1 if run() else 0)

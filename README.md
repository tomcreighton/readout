# Readout

A variable font for inline data displays. The underlying value remains readable, searchable and selectable.

**Docs:** `docs/index.html` (served with GitHub Pages from `/docs`).

## Use

```css
@font-face {
  font-family: "Readout";
  src: url("Readout[wght].woff2") format("woff2");
  font-weight: 100 900;
}
.readout { font-family: "Readout", sans-serif; }
.readout.ring    { font-feature-settings: "ss01"; }
.readout.pie     { font-feature-settings: "ss02"; }
.readout.battery { font-feature-settings: "ss03"; }
```

```html
<p>Upload progress <span class="readout">72%</span></p>
```

## Features

| Feature | Effect |
|---|---|
| `calt` | Values and fractions become bar gauges. On by default. |
| `ss01` | Ring |
| `ss02` | Pie |
| `ss03` | Battery |
| `wght` | 100 to 900 |

## Build

```sh
pip install -r requirements.txt
python3 sources/build.py      # → fonts/variable, fonts/webfonts, docs/fonts
python3 tests/test_shaping.py # shaping regression tests (HarfBuzz)
```

Geometry and tuning constants are at the top of `sources/build.py`. Text glyphs are derived from [Inter](https://github.com/rsms/inter) (Latin subset, vendored in `sources/inter/` with its licence).

## Licence

SIL Open Font License 1.1, see `OFL.txt`. Text glyphs: Copyright 2016 The Inter Project Authors.

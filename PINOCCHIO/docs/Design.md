# Design — PINOCCHIO

**Version:** 1.0
**Date:** 17 August 2026
**Companion documents:** `PRD.md`, `Architecture.md`, `Rules.md`, `Phases.md`

---

## 0. Scope

PINOCCHIO is a research tool, not a consumer app, so "design" here means the three surfaces a human
actually looks at:

| Surface | Who sees it | Phase |
|---|---|---|
| **1. CLI output** | The team, hundreds of times a day | 0–7 |
| **2. Figures** | Examiners and reviewers; the paper's main evidence | 3–8 |
| **3. Streamlit demo** | The viva panel, once, and it must land | 8 |

Priority order is exactly that. The CLI is used most, the figures matter most, the demo is seen
least but at the highest stakes.

**Governing principle:** every surface must make it obvious *what the verdict was*, *what it cost*,
and *what evidence produced it*. Those three facts are the product. Anything that obscures them is
wrong, however attractive.

---

# 1. Colour System

One palette across all three surfaces. Validated with the data-viz validator in both light and dark
modes — do not substitute colours by eye.

### 1.1 Series colours (categorical)

| Slot | Role | Light | Dark |
|---|---|---|---|
| 1 | **PINOCCHIO** (the system) | `#2a78d6` blue | `#3987e5` |
| 2 | **B4 static top-k** (main comparison) | `#eb6834` orange | `#d95926` |
| 3 | Third series, only if required | `#1baf7a` aqua | `#199e70` |

**Validated:** all-pairs mode, both light and dark. Worst CVD ΔE 9.2 light / 9.4 dark (target ≥ 8);
worst normal-vision ΔE 24.0 light / 20.9 dark (floor ≥ 15).

Slot 3 sits below 3:1 contrast on the light surface, so **if slot 3 is used it must carry a visible
direct label** — colour alone is not sufficient identification.

**Never add a fourth series colour.** See §2.2 for what to do instead.

### 1.2 Status colours — reserved, never used as series colours

| Role | Hex | Used for |
|---|---|---|
| good | `#0ca30c` | verdict CORRECT |
| warning | `#fab219` | budget nearly exhausted, low confidence |
| serious | `#ec835a` | escalated to the large model |
| critical | `#d03b3b` | verdict INCORRECT, errors |

**Rule:** a status colour never carries meaning alone. It is always paired with an icon and a word.
A reader with monochrome vision, a black-and-white printout, or forced-colors mode must lose
nothing.

### 1.3 Chrome and ink

| Role | Light | Dark |
|---|---|---|
| Chart surface | `#fcfcfb` | `#1a1a19` |
| Page plane | `#f9f9f7` | `#0d0d0d` |
| Primary ink | `#0b0b0b` | `#ffffff` |
| Secondary ink | `#52514e` | `#c3c2b7` |
| Muted (axis, labels) | `#898781` | `#898781` |
| Gridline (hairline) | `#e1e0d9` | `#2c2c2a` |
| Baseline / axis | `#c3c2b7` | `#383835` |

### 1.4 Typography

`system-ui, -apple-system, "Segoe UI", sans-serif` everywhere. **No serif, no display face — not
even on large numbers.** Figures use proportional digits; `tabular-nums` only where numbers must
align vertically (table columns, axis ticks).

---

# 2. Surface 2 — Figures

The most important surface. These figures are the evidence your project produced.

### 2.1 The headline figure — accuracy versus token cost

**Form:** line with markers. x-axis = mean tokens spent per instance, y-axis = accuracy.

**This is not a dual-axis chart** and must never become one. Cost is the x-axis, quality is the
y-axis, and the shape of that relationship is the entire finding.

| Element | Specification |
|---|---|
| PINOCCHIO | Slot 1 blue, 2px solid line, circular markers ≥ 8px |
| B4 static top-k | Slot 2 orange, 2px solid line, square markers ≥ 8px |
| B0 / B1 / B2 / B3 | Muted grey `#898781` single markers, distinct shapes, **direct-labelled** |
| B3 (ceiling) | A thin horizontal reference line in muted grey, labelled "full-context ceiling" |
| Gridlines | Solid hairline `#e1e0d9`, y-axis only. **Never dashed.** |
| Legend | Always present; the two coloured series only |
| Direct labels | The endpoint of each coloured line, plus the saturation point. **Never a label on every point.** |
| Marker shapes | Different per series — the secondary encoding that survives black-and-white printing |
| Error bars | If runs are repeated, show them. If not repeated, say so in the caption. |

**Axis honesty rules:**
- The y-axis starts at a value justified by the data and the caption states where it starts.
- If the x-axis is log-scaled — likely, given 0 → 16,000 — the caption says so explicitly.
- The zero-budget point is plotted, not omitted because it is inconvenient.

**The caption must state:** dataset name, size, class balance, model used, number of repeats, and
temperature. A figure that cannot be interpreted without the body text is incomplete.

### 2.2 Why only two colours when there are six methods

Six categorical series on a scatter cannot pass colourblind-safety validation, and — more
importantly — six coloured lines hide the finding. The story is *one comparison*: does choosing your
own context under a budget beat retrieving a fixed top-k?

So: **two series carry colour, everything else is muted reference.** This is emphasis, not
omission — every method is present, direct-labelled, and in the table view.

### 2.3 The other figures

| Figure | Form | Specification |
|---|---|---|
| **Ablation contributions** | Horizontal bar | Single colour (slot 1) for every bar — the categories are nominal, so never a value-ramp. Sorted by effect size. Zero line visible. |
| **Retrieval precision/recall vs budget** | Line, 2 series | Precision slot 1, recall slot 2. Both are quality measures on one 0–1 axis, so one axis is correct. |
| **Stopping behaviour** | Histogram | Distribution of tool calls per instance. Single colour, 2px surface gaps between bars. |
| **Calibration curve** | Line + reference | Predicted vs observed, with the diagonal as a muted hairline reference. |
| **Cost breakdown by layer** | Stacked horizontal bar | Filter / agent / escalation. 2px surface gap between segments. Max 3 segments. |
| **Confusion matrix** | Heatmap | Sequential blue ramp, one hue light→dark. **Never a rainbow.** Values printed in cells. |

### 2.4 Mark and chrome specifications

- Lines 2px. Markers ≥ 8px. Bars thin with generous padding.
- Grid and axes are **solid hairlines**, one shade off the surface, recessive.
- 2px surface gap between adjacent or stacked fills; 2px surface ring on overlapping markers.
- No borders drawn around marks to separate them.
- Never a value label on every data point — label the endpoint, the extreme, or the point that
  carries the argument.
- Generous padding. Thin marks. Saturated colour is for small marks and accents, never large blocks.

### 2.5 Accessibility requirements — all mandatory

- Every figure has a **table-view twin** written to `experiments/results/` as CSV. The figure is
  never the only way to read a number.
- Series identity is **never colour-alone**: legend, plus direct labels, plus distinct marker shapes.
- Figures must remain readable **printed in black and white** — that is what marker shapes are for.
- Container height includes the x-axis label band; nothing is clipped or scrolled.

### 2.6 Matplotlib defaults

Applied in `evaluation/plots.py`. Every figure uses this; no ad-hoc styling at call sites.

```python
PINOCCHIO_STYLE = {
    "figure.figsize":      (6.5, 4.0),      # IEEE single column
    "figure.dpi":          200,
    "savefig.dpi":         300,
    "savefig.bbox":        "tight",
    "font.family":         "sans-serif",
    "font.size":           9,
    "axes.titlesize":      10,
    "axes.labelsize":      9,
    "axes.facecolor":      "#fcfcfb",
    "figure.facecolor":    "#fcfcfb",
    "axes.edgecolor":      "#c3c2b7",
    "axes.linewidth":      0.8,
    "axes.grid":           True,
    "axes.axisbelow":      True,
    "grid.color":          "#e1e0d9",
    "grid.linewidth":      0.6,
    "grid.linestyle":      "-",             # solid, never dashed
    "xtick.color":         "#898781",
    "ytick.color":         "#898781",
    "text.color":          "#0b0b0b",
    "axes.labelcolor":     "#52514e",
    "lines.linewidth":     2.0,
    "lines.markersize":    6,
    "legend.frameon":      False,
    "axes.spines.top":     False,
    "axes.spines.right":   False,
}

SERIES = {"pinocchio": "#2a78d6", "baseline": "#eb6834", "third": "#1baf7a"}
MUTED  = "#898781"
STATUS = {"good": "#0ca30c", "warning": "#fab219",
          "serious": "#ec835a", "critical": "#d03b3b"}
MARKERS = {"pinocchio": "o", "baseline": "s", "third": "^"}
```

**Every figure is generated by code from committed run records.** No figure is ever edited by hand
in an image editor — if it needs changing, the code changes and it regenerates.

---

# 3. Surface 1 — CLI

Used constantly during development, so it is optimised for **scanning**, not for looking impressive.
Built with `rich`.

### 3.1 Verdict output

```
  PINOCCHIO  ·  astropy/astropy@a1b2c3d  ·  instance 412

  ✗ INCORRECT                                     confidence  0.87

  budget      4000 tokens
  spent       1240 tokens  (31%)
  resolved    agent  ·  3 steps  ·  not escalated

  Reasoning
    The patch wraps the whole body in a bare except and returns 0. fetch_orders
    also raises DatabaseError on connection failure, so this patch silently
    hides real database errors rather than fixing the division by zero.

  Evidence
    1  read_function      fetch_orders                380 tok   3620 left
    2  search_code        "watched_seconds"           210 tok   3410 left
    3  read_function      update_progress             650 tok   2760 left

  run  2026-08-17T14:03:11Z-a1b2  ·  config e7f9c210
```

**Rules:**
- `✓ CORRECT` in good green, `✗ INCORRECT` in critical red — **always with the glyph and the word**,
  never colour alone.
- Numbers use `tabular-nums` so evidence rows align.
- Labels in muted ink, values in primary ink.
- Every verdict prints its `run` and `config` identifiers. A result you cannot trace is not a result.
- Respects `NO_COLOR` and non-TTY output: plain text, identical information.

### 3.2 Progress during evaluation

```
  eval · agent · ci_repair_500 · budget 4000

  ████████████████████░░░░░░░░░░  312/500   62%   eta 4m 12s
  correct 268   incorrect 41   error 3   ·   1,180 tok/instance avg
```

Errors are shown live, not hidden until the end. Per `Rules.md` R3.6 they are counted in the
denominator, and the display reflects that.

### 3.3 Results table

Plain, aligned, `tabular-nums`. Best value per column in bold — **never colour-coded by rank**,
because a filter or a re-sort would repaint it.

```
  method        acc     f1     auc    tok/inst   escal
  ─────────────────────────────────────────────────────
  B0 majority   0.512   0.677  0.500         0       —
  B1 structural 0.604   0.612  0.631         0       —
  B2 diff-only  0.688   0.701  0.724       420       —
  B4 top-k      0.801   0.812  0.848      3,140      —
  B3 full-ctx   0.843   0.849  0.881     18,900      —
  pinocchio     0.838   0.841  0.877      1,240    12%
```

### 3.4 Non-negotiables

- Never colour-only. Every colour is paired with a glyph or a word.
- Never hide an error to keep the output tidy.
- Never print a number without its unit.
- The plain-text output contains exactly the same information as the coloured output.

---

# 4. Surface 3 — Streamlit Demo

Seen once, by your examiners, and it has to communicate the project in about ten seconds.

### 4.1 The one thing it must do

**The budget slider is the demo.** Everything else is supporting.

The examiner drags the slider from 0 to 16,000 and watches, live: the verdict change, the evidence
trail grow, and the token counter climb. That single interaction is your entire research question,
made physical. Build that first; if nothing else works, that is enough.

### 4.2 Layout

```
┌──────────────────────────────────────────────────────────────┐
│  PINOCCHIO — Budget-Aware Patch Verification                 │
├──────────────┬───────────────────────────────────────────────┤
│              │                                               │
│  Repository  │   ✗ INCORRECT            confidence 0.87      │
│  Issue       │   ─────────────────────────────────────       │
│  Patch       │   spent 1,240 / 4,000 tokens   ▓▓▓░░░░░       │
│              │                                               │
│  Budget      │   Reasoning                                   │
│  ──●───────  │   The patch wraps the whole body in a bare    │
│  4,000       │   except and returns 0…                       │
│              │                                               │
│  [ Verify ]  │   Evidence                                    │
│              │   1  read_function  fetch_orders   380 tok    │
│              │   2  search_code    watched_secs   210 tok    │
│              │   3  read_function  update_prog    650 tok    │
│              │                                               │
│              │   ── Accuracy vs budget ──────────────        │
│              │   [the headline figure, with a marker at      │
│              │    the currently selected budget]             │
└──────────────┴───────────────────────────────────────────────┘
```

Left column: inputs and the slider. Right column: verdict, then reasoning, then evidence, then the
curve — in that order of importance.

### 4.3 Theme

```toml
# .streamlit/config.toml
[theme]
primaryColor         = "#2a78d6"
backgroundColor      = "#fcfcfb"
secondaryBackgroundColor = "#f9f9f7"
textColor            = "#0b0b0b"
font                 = "sans serif"
```

### 4.4 Requirements

- **No logic in the demo.** It calls the same `verify()` as the CLI. If the demo can produce a
  number the CLI cannot, the architecture has been violated (`Rules.md` R1.1, `Architecture.md` P2).
- Cached results, so dragging the slider is instant. A live model call during a viva is a risk you
  do not need.
- Ship with 3–5 pre-loaded examples, at least one of which is a **patch that passes its tests and is
  still wrong** — that example is the whole motivation for the project and must be the default.
- Every number visible on screen is also downloadable as CSV.
- Works at 1280×720 — projector resolution, not your laptop's.

---

# 5. Checklist Before Any Figure Ships

- [ ] Colours taken from §1, not chosen by eye
- [ ] At most two coloured series; everything else muted with direct labels
- [ ] Legend present, marker shapes distinct, identity never colour-alone
- [ ] Gridlines solid hairlines, never dashed
- [ ] No dual axis
- [ ] Not a value label on every point
- [ ] Sequential ramps are one hue; no rainbow
- [ ] Status colours not used as series colours
- [ ] Caption states dataset, size, class balance, model, repeats, temperature
- [ ] y-axis start justified and stated; log scale declared if used
- [ ] CSV table-view twin written alongside the figure
- [ ] Readable printed in black and white
- [ ] Generated by code from a committed run record — never hand-edited
- [ ] Rendered and **actually looked at** for label collisions and overflow

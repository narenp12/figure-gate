"""Composition checks for a rendered matplotlib figure.

`check_palette.py` answers "are these colors legal". This answers "is this
figure composed". They fail on different things: a figure can clear every
palette, type-size and ornament gate and still land as a washed-out smudge with
its axis label sliced off.

Every check here is mechanical and reads the figure's own artists, so it runs in
a test rather than in a design review.

    from check_figure import audit
    ok, rows = audit(fig)
    ok, rows = audit(fig, context_axes=[ax])   # contourf background is not ink
    ok, rows = audit(fig, venue="neurips")     # measure type against \textwidth

    python check_figure.py            # self-test on a deliberately bad figure
    python check_figure.py --venues   # the content widths it knows
    python check_figure.py --script plot.py   # every figure plot.py draws

Checks, in the order `audit` runs them
    1. Clipping          - no text extends past the canvas
    2. Text collision    - no two text bounding boxes overlap
    3. Text readability  - no data ink crosses a label; text clears WCAG on the
                           backdrop it actually got
    4. Contrast stack    - something is at full opacity; alpha levels are few
    5. Mark ratio        - largest / smallest mark area within MARK_RATIO_MAX
    6. Overplotting      - scatter marks do not merge into an unreadable mass
    7. Axis redundancy   - panels on one scale do not repeat ticks or labels
    8. Type size         - every rendered string clears the floor once scaled
    9. Line weight       - every stroke clears LINE_FLOOR_PT once scaled
   10. Banking           - the panel's aspect keeps segments near 45 degrees
   11. Ink coverage      - the data region is neither empty nor packed
   12. Series color      - the hues in each panel separate under color blindness
   13. Dual axis         - no two data-carrying axes share one frame
   14. Form              - no pie, no 3D, no truncated bar baseline
   15. Identity channel  - series are not told apart by color alone
   16. Label attribution - each label is nearest the curve it names
   17. Style sheet       - figure.mplstyle is the one actually in effect
    18. Contour dash      - dashing is not spent on a signed contour's negatives
    19. Colormap kind     - the colormaps in use are ones a reader can order
    20. Fonts             - Type 42 embedding; the named face is installed
    21. Alt text          - the figure carries a description
"""

from __future__ import annotations

import contextlib
import copy
import functools
import importlib
import itertools
import math
import re
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

# The annotations below name these; the code imports numpy and matplotlib
# inside the functions that use them, and `from __future__ import
# annotations` keeps that true by making every annotation a string.
if TYPE_CHECKING:
    import numpy as np
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure


# The public surface, in source order. `tests/test_api_reference.py` regenerates
# this list from the module's own top level and fails on any disagreement, so it
# cannot quietly fall behind a name that was added or removed.
#
# Exhaustive on purpose. `griffe` reads `__all__` when one is present, and
# `skill/scripts/audit_api.py` runs `griffe check` against the last tag on every
# pull request: a name left out of this list is a name the API gate stops
# comparing, which turns a break into a silent one. That is the opposite of what
# the list is for, so completeness here is load-bearing rather than tidy.
__all__ = [
    "DID_NOT_RUN", "GATE_RAISED", "NOTHING_TO_CHECK",
    "VERDICT_PASS", "VERDICT_FAIL", "VERDICT_ADVISORIES",
    "MEASURE_DPI", "METRIC_RC_KEYS", "DRAW_RC_ATTR", "MARK_RATIO_MAX",
    "ALPHA_RAMP_MIN_STEPS", "MARK_ORNAMENT_GAP", "ALPHA_LEVELS_MAX",
    "OPAQUE_ALPHA_MIN", "INK_DELTA_MIN", "OVERPLOT_THRESHOLD",
    "MAX_SERIES_HUES", "SERIES_CONTACT_PX", "INK_TOKENS", "NEUTRAL_SPREAD_MAX",
    "HUE_SPELLING_TOL", "FRAME_TOL", "LABEL_MARGIN",
    "MARK_RIDE_TOL_PX", "MARK_RIDE_FRAC_MIN", "SERIES_ENCLOSED_FRAC",
    "TEXT_CLUTTER_MAX", "TEXT_BLEND_TOL", "TEXT_EDGE_WINDOW", "TEXT_EDGE_TOL",
    "TEXT_BACKDROP_MIN_SHARE", "TEXT_FOOTPRINT_MIN_PX", "TEXT_CONTRAST_MIN",
    "TEXT_CONTRAST_MIN_LARGE", "MARK_CONTRAST_MIN", "MARK_CONTRAST_HUES",
    "LARGE_TEXT_PT", "LARGE_TEXT_BOLD_PT",
    "BOLD_WEIGHT_MIN", "TYPE_FLOOR_PT", "XHEIGHT_FLOOR_PT", "TYPE_CEILING_PT", "MATH_SCRIPT_FLOOR_PT",
    "PLACED_FRAC_WARN", "LINE_FLOOR_PT", "FURNITURE_FLOOR_PT",
    "BANKING_SLOPE_MAX", "BANKING_MIN_POINTS",
    "SHARE_SPAN_RATIO_MAX", "SCALE_MATCH_TOL",
    "STYLE_SHEET", "STYLE_FOREIGN_DRIFT_FRAC", "STYLE_FOREIGN_KEYS_MIN", "CONTENT_WIDTH_PT", "VENUE_WIDTH_PT", "VENUE_TYPE_CEILING_PT",
    "VENUE_PANEL_LABEL_PT",
    "content_width_pt", "type_ceiling_pt", "x_height_fraction",
    "page_scale", "CONFIG_FILENAMES", "CONFIG_TABLE", "CONFIG_ALIASES",
    "NOT_CONFIGURABLE", "RETIRED_KEYS", "config_keys", "find_config", "load_config", "check_clipping", "check_collisions",
    "check_text_readability", "check_contrast_stack", "scatter_diameter_pt",
    "marker_extent_pt", "marker_stroke_pt", "collection_stroke_pt",
    "check_mark_ratio", "GRID_PAIR_CAP", "check_overplotting",
    "check_redundancy", "check_type_size", "check_ink", "check_series_color",
    "check_dual_axis", "FORM_BAR_MIN_PATCHES", "FORM_BAR_BASELINE_TOL",
    "bars_rest_on_a_shared_edge", "check_form", "check_identity_channel",
    "check_label_attribution", "check_contour_dash", "check_line_weight",
    "check_banking", "ANONYMOUS_CMAP_NAMES", "RAMP_LUT_N", "RAMP_CHANNEL_TOL",
    "RAMP_SPACING_TOL", "RAMP_MIN_STEPS", "check_colormap", "check_fonts",
    "ALT_TEXT_ATTR", "ALT_TEXT_MIN_CHARS", "describe",
    "ALT_TEXT_KEY_BY_SUFFIX", "ALT_TEXT_KEY_DEFAULT",
    "ALT_TEXT_UNSUPPORTED_SUFFIXES", "alt_metadata", "check_alt_text", "check_mark_contrast",
    "check_style_sheet", "GATE_INPUTS", "Gate", "GATES", "ADVISORY_GATES", "ACCESSIBILITY_GATES",
    "GATE_LABELS",
    "audit", "report", "AUDIT_SCHEMA", "audit_json", "self_test_figure",
    "figures_from_script", "main",
]


def _sibling(name: str) -> Any:
    """A sibling checker module, or None when it was not copied along.

    These files are meant to be vendored one at a time, so every use of one
    from another is optional and guarded. There are two layouts to find it in:
    installed, where both are modules of the `figure_gate` package, and
    vendored, where they are loose files beside each other. `__package__` is
    empty in the second, which is what distinguishes them.

    Every cross-module import goes through here, so both layouts are handled
    in one place. A caller that gets None must say what it skipped and must not
    report a pass: a row that could not run is not a row that passed.
    """
    if __package__:
        try:
            return importlib.import_module(f".{name}", __package__)
        except ImportError:
            pass
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


# What a detail says when the gate could not run at all: no style sheet to
# compare against, or no `check_palette` to classify a colour with. The three
# rows that can say it warn, and the warn is why the mark has to be legible to a
# program as well as a reader: `suggest_fixes.suggest` offers a remedy for every
# row that is not passing, and every remedy it holds answers the question the
# gate asks when it does run. "Apply the sheet inside the same rc_context" is
# the wrong answer to "there is no sheet". So the mark is a prefix rather than
# prose anywhere in the string, and `suggest_fixes.py` carries its own copy:
# these files are vendored one at a time, and a contract between two of them
# cannot live in an import either one may not have.
DID_NOT_RUN = "did not run: "

# The opening of a row whose gate raised. `suggest_fixes` skips it the way it
# skips `DID_NOT_RUN`: the gate measured nothing about the figure.
GATE_RAISED = "gate raised "

# The opening of a passing row whose gate found nothing in the figure it reads:
# no colormapped artist, no line panel, fewer than two mark sizes. The status
# stays `True`, so a build is not failed by an absence, but the detail says the
# PASS is not evidence about the figure.
NOTHING_TO_CHECK = "nothing to check: "

# The last line both CLIs print. Written out in each file rather than imported,
# for the reason `DID_NOT_RUN` gives: these files are vendored one at a time.
# `tests/test_verdict_line.py` holds the two copies equal.
VERDICT_PASS = "ALL CHECKS PASS"
VERDICT_FAIL = "FIX THE MARKED CHECKS"
VERDICT_ADVISORIES = " (with advisories - act on the WARN rows)"

# The resolution every pixel measurement in this file is taken at, regardless of
# what the figure was authored at.
#
# Half the thresholds below are pixel counts: the edge window, the footprint
# floor, the ink cutoff. A pixel count is only a measurement if the resolution is
# fixed, and `figure.dpi` is not fixed -- it is an author's knob, it is whatever
# the sheet in effect happens to say, and a GUI backend multiplies it by the
# display's device pixel ratio behind the author's back. Measured at the authored
# dpi, "3% of the label's box is data ink" means one thing at 100 and another at
# 300, and the same figure gets two verdicts for a number nobody thought they
# were setting.
#
# Measured on the twenty gallery figures across 100/150/200/300/600 dpi, before
# this constant existed: seventy-six rows moved and one flipped -- `orbit`'s ink
# fraction ran 0.13 at 100 dpi down to 0.04 at 300 and out the bottom of the band
# at 600, because a marker's antialiased fringe is a fixed number of pixels wide
# and so a shrinking share of a mark that grows with the resolution. The figure
# did not change. Only the knob did. `tests/test_renderer_invariance.py` sweeps
# that range and holds every row identical.
#
# 150 because that is the number the thresholds were calibrated at and this is a
# recalibration of nothing: the value it pins is the value they already assumed.
MEASURE_DPI = 150.0

# The rcParams a string's measured size depends on, pinned for the same reason
# `MEASURE_DPI` is. A pixel count read against a resolution nobody pinned was
# the first half of this bug class; a pixel count read against a font nobody
# pinned is the second, and it is the harder half to see because nothing in the
# figure looks different when it happens.
#
# A Text artist bakes its family at construction -- `font.family` is captured
# into its FontProperties and does not fall back later. What is *not* baked is
# the alias list that family resolves through. A label built under the skill's
# sheet carries `family=['serif']`, and `serif` means `font.serif`, which the
# sheet leads with STIX Two Text and matplotlib's default leads with DejaVu
# Serif. Draw the same artist outside the sheet and it is set in a different
# face at the same nominal size: on `examples/demo.py`, "Baseline" measures 82.0
# px under the sheet and 100.0 px outside it, "Bayesian" 87.4 against 106.0.
#
# Nothing stops there. Wider tick labels and axis titles give
# `constrained_layout` a different problem, so it re-solves and the axes move --
# 9 px to the right on that figure. Annotations are anchored in data
# coordinates, so the curves move with the axes and the labels do not move the
# same way, and `check_label_attribution` reads 'Tuned' as nearer a curve that
# is not its own. The figure never changed. The font list in effect when it was
# measured did.
#
# `tests/test_style_context_invariance.py` holds every row identical across the
# two contexts.
METRIC_RC_KEYS = (
    # The family, and the six lists a family name resolves through.
    "font.family", "font.serif", "font.sans-serif", "font.cursive",
    "font.fantasy", "font.monospace",
    # Size and the four style axes. Most are baked into FontProperties at
    # construction, but a relative size ("medium", "small") is resolved against
    # `font.size`, and a figure that used one is measured against whatever
    # `font.size` is live.
    "font.size", "font.stretch", "font.style", "font.variant", "font.weight",
    # Math strings are set by a different engine with its own faces.
    "mathtext.fontset", "mathtext.default",
    # usetex replaces the whole text pipeline; antialiasing decides what the
    # pixel-reading gates find inside a glyph's box.
    "text.usetex", "text.antialiased",
)

# Where the values above are stashed on a figure that has been audited once.
# Private and prefixed, because it rides on an object this module does not own.
DRAW_RC_ATTR = "_figure_gate_metric_rc"

MARK_RATIO_MAX = 5.0        # area ratio of largest to smallest data mark
# Distinct non-opaque alphas on artists of one colour, at or above which the run
# reads as a graded family drawn once rather than as that many separate
# decisions. Two: a 50% and a 95% interval are one encoding, as three bands are.
# At three, a median line, a shaded span and two bands failed at four levels,
# and adding a third band made the figure pass.
ALPHA_RAMP_MIN_STEPS = 2
# The largest mark reads as an ornament rather than as the top of a graded run
# when it exceeds the *next* largest by this factor. It picks the remedy, not
# the verdict: a graded run is a size encoding, and clipping it is the wrong
# answer whatever the ratio. Measured on the four shapes this row sees, as
# largest over second largest:
#
#     ornamental star        33.3      bubble chart, continuous     1.02
#     two `plot` markers    100.0      bubble chart, 3 categories   1.00
#                                      gallery-density              1.06
#
# Three sizes with one mark each lands at 4.0 and is read as graded, which is
# the right side of the line: three deliberately chosen sizes are a scale.
MARK_ORNAMENT_GAP = 5.0
ALPHA_LEVELS_MAX = 3        # distinct transparency levels in one figure
# Alpha at or above which a mark counts as opaque. `check_contrast_stack`
# requires one such mark, so a figure drawn entirely in washes is caught; 0.99
# rather than 1.0 because a wash set to 0.995 is opaque to any reader.
OPAQUE_ALPHA_MIN = 0.99
INK_MIN, INK_MAX = 0.02, 0.55   # fraction of the axes area carrying data ink
# Summed per-channel distance from the page color at which a pixel counts as
# ink, in 0-255 RGB. Above antialiasing and JPEG-grade noise, below any mark a
# reader can see. The measurement `check_ink` reports is a count of pixels over
# this line, so it is the gate's other threshold.
INK_DELTA_MIN = 24
# Share of a scatter's points whose nearest neighbour sits close enough for the
# two marks to touch on the page before the cloud is called an unreadable mass.
# Touching, not centre-inside-mark: see `check_overplotting`.
OVERPLOT_THRESHOLD = 0.5

# The theme has six categorical slots: Okabe-Ito publishes eight, black is the
# ink, and yellow vanishes on white as a line. A chosen limit, not a measured
# one: `#90183c` clears both separation floors against all six.
MAX_SERIES_HUES = 6

# Slack, in display pixels, beyond the two strokes' half-widths at which two
# line series count as meeting on the page. It is the densifier's vertex
# spacing: two strokes that cross between vertices are at most this far apart
# at the nearest pair of vertices. See `_StrokeGaps`.
SERIES_CONTACT_PX = 2.0

# Rows `audit` can return "warn" for and never False. They are the checks whose
# verdict depends on something the script cannot see: whether the document's
# caption already carries the description, whether the saturated panel is a
# heatmap, whether the figure was built under another project's sheet. Failing
# on a guess there is how a row becomes one everyone skims past.
#
# Up here with the thresholds rather than beside `audit`, because the README
# says every constant worth knowing about is a module-level one you can read,
# and this is the one that says which rows can stop a build.
#
# A constant rather than a sentence in the documentation, because "which rows are
# advisory" was stated in prose in two places and was wrong in both: the table
# gave Overplotting and Contour dash a "Fails when" they cannot do, and the
# count said five against an actual seven. `tests/test_docs_match_code.py`
# reads this set and holds the prose to it.
# Built from `GATES` at the bottom of this module, where each row declares
# whether it is advisory beside the function that decides it. It was a second
# hand-maintained list of the same names for a while, which is two places
# to update and one of them silently optional.
def _advisory_gates() -> frozenset[str]:
    return frozenset(gate.name for gate in GATES if gate.advisory)

# Ink and furniture from `figure.mplstyle`. These land in `ax.lines` and
# `ax.patches` beside the data - reference rules, annotation boxes, spine-colored
# strokes - and none of them carries a categorical identity, so counting them as
# a data hue would fail figures for the color of their own furniture.
INK_TOKENS = {"#000000", "#52514e", "#777570",     # ink primary/secondary/muted
              "#898781",                           # muted, pre-4.5:1 spelling
              "#e1e0d9", "#c3c2b7", "#ffffff"}     # grid, axis, surface

# An unlabelled line is furniture when its red, green and blue are within this
# many 8-bit steps of each other, whichever grey it is. 12 is the widest spread
# among `INK_TOKENS`, at `#c3c2b7`, so every token qualifies.
NEUTRAL_SPREAD_MAX = 12

# Two colours this close on every 8-bit channel are one hue written two ways. A
# hex and its RGB rounded to two decimals differ by at most 0.005 * 255 = 1.3
# before rounding to whole steps, so by at most 2 after.
HUE_SPELLING_TOL = 2

# Two axes are the same frame when their bounds agree this closely. An inset or
# a colorbar never does; `twinx`/`twiny` always does.
FRAME_TOL = 1e-3

# A label is correctly attributed when its own curve is at least this many times
# closer than the next nearest curve. A ratio rather than an absolute distance
# because the judgement the reader makes is comparative: "is this label nearer
# that curve or this one?"
LABEL_MARGIN = 2.0

# When a second artist is a companion mark drawn along a series rather than a
# rival for its label: its marks are the same colour, and this fraction of them
# sit within this many display pixels of the series' own stroke. See
# `_rides_on`. The tolerance is centre-to-stroke, not edge-to-stroke, so it is
# generous next to a mark's own size; the fraction is high because a companion
# rides the whole curve, and the shapes this must NOT catch -- a point cloud
# above a line, a second series crossing the first -- touch it in one place or
# in none.
MARK_RIDE_TOL_PX = 3.0
MARK_RIDE_FRAC_MIN = 0.9

# How much of a series' ink a filled region has to hold before that region is
# read as the series' own band rather than as a rival for its label. Measured
# against the two shapes that have to end up on opposite sides of it: adjacent
# `stackplot` bands, which share a dividing edge and top out at 43.9%, and a
# `fill_between` band over its curve's whole range, which reads 100.0%. See
# `_encloses` for the sweep and for what falls in the gap.
SERIES_ENCLOSED_FRAC = 0.7

# --- text readability --------------------------------------------------------
# Data ink inside a label's box, as a fraction of that box. Calibrated against
# a lw=1.6 curve at 150 dpi: crossing a label horizontally is ~14% of the box,
# a single vertical spike ~4%, and a label on clean ground with gridlines behind
# it measures 0.
TEXT_CLUTTER_MAX = 0.03
# Distance, in 0-255 RGB, at which a pixel stops being explainable as a blend of
# the label's surface with the figure's furniture. Well above subpixel and gamma
# noise, well below any two distinguishable hues.
TEXT_BLEND_TOL = 26.0
# A mark is an edge; ground is whatever varies slowly. These set where the line
# between the two falls: how wide a neighbourhood a pixel is compared against,
# and how far it has to sit from that neighbourhood's average to be a mark. The
# window is wider than a 1.6pt hairline at 150 dpi (~3px) so a hairline stands
# clear of its own average, and narrow enough that a viridis ramp does not.
TEXT_EDGE_WINDOW = 9
TEXT_EDGE_TOL = 14.0
# The share of a label's box that is allowed to read worse than the verdict.
# The gate reports the contrast the text holds over the other 90%, so a backdrop
# covering a tenth of the box sets the number and one stray antialiased pixel on
# a field does not.
TEXT_BACKDROP_MIN_SHARE = 0.10
# Below this many pixels a text box is a glyph or two and the fractions computed
# off it are noise.
TEXT_FOOTPRINT_MIN_PX = 60
# WCAG 2.1 text thresholds. A glyph stem is thinner than a mark, so text does
# not get the 3:1 the mark gates use; large text (>=18pt, or >=14pt bold, ON
# PAGE) does.
TEXT_CONTRAST_MIN = 4.5
TEXT_CONTRAST_MIN_LARGE = 3.0
# WCAG 2.2 SC 1.4.11, read by `check_mark_contrast`, which only
# `strict_accessibility` runs. A standard's number, not a measured one: WCAG
# takes 3:1 from ISO 9241-3 and ANSI/HFS 100-1988, where it is a minimum for
# text and normal vision, and carries it to graphics by analogy with large
# text. No experiment on chart marks is cited there.
MARK_CONTRAST_MIN = 3.0
# The slots of `figure.mplstyle` that clear it on white. They also clear
# `check_palette.check` over all pairs.
MARK_CONTRAST_HUES = ("#009E73", "#0072B2", "#D55E00", "#CC79A7")
# The sizes at which WCAG calls text large, ON PAGE. They select which of the
# two floors above applies, so they are thresholds in their own right.
LARGE_TEXT_PT = 18.0
LARGE_TEXT_BOLD_PT = 14.0
# Numeric font weight at which CSS, and matplotlib after it, calls a face bold.
# It decides which of the two sizes above applies.
BOLD_WEIGHT_MIN = 600

# Type floor, in points ON THE PAGE, after the figure is scaled to fit: the
# minimum PNAS publishes, "no smaller than 6 points (2 mm) ... after
# reduction". Science publishes no text floor; its "6 point minimum" is for
# symbols. Nature's minimum is lower, 5pt. The quotes are in `EXTERNAL_CLAIMS` in
# tests/test_prose_claims.py. A body size is what venues specify, so it is the
# hard gate; the x-height floor below is advisory.
TYPE_FLOOR_PT = 6.0

# X-height floor, in points on the page: a warning, not a gate. Legge &
# Bigelow (2011) put the start of the fluent range, the sizes read at full
# speed, at an x-height of 0.2 degrees, 4.0pt at 40cm. Their consensus is for
# continuous reading, and figure labels are glanced at, so text under it is
# slower to read, not illegible. Body size is a poor proxy: Times New Roman's
# x-height is 0.45 of its body and DejaVu Sans's 0.547. Only strings with a
# lowercase letter are measured, since digits and capitals stand taller than
# the x-height.
XHEIGHT_FLOOR_PT = 4.0

# Type ceiling, in points on the page: a house maximum, infinite by default. A
# venue's published maximum (`VENUE_TYPE_CEILING_PT`) applies on top of it and
# the stricter wins; see `type_ceiling_pt`. The ceiling caps the floor, since
# no size clears a floor above its ceiling.
TYPE_CEILING_PT = math.inf

# The `venue` the last configuration file named, or `None`. `load_config` sets
# it; `type_ceiling_pt(None)` reads the venue's maxima through it. Private, so
# a file cannot set it except by writing `venue`.
_CONFIG_VENUE: str | None = None

# Type floor for a sub- or superscript, ON THE PAGE, and the reason it is not
# the body floor.
#
# Mathtext does not render at the size the author asked for. Each nesting level
# of a script is drawn at `SHRINK_FACTOR = 0.7` of the level above, so an 11pt
# label puts a first-level subscript on the page at 7.7pt and `$x_{i_{j_{k}}}$`
# puts a `k` there at 3.77pt. Reading `get_fontsize()` reports 11.0 for all of
# it, which is how a 3.77pt glyph cleared a 7.5pt floor.
#
# Judging those glyphs against the body floor is wrong, and measuring it that
# way is what proved it: three of the twenty corpus figures went to a hard fail,
# and two of the three were failed on `$\mathdefault{10^{-11}}$`, which is
# matplotlib's own log-axis tick label and which no author wrote. Setting a
# script smaller than its base is not a defect, it is how mathematics has been
# typeset for a century.
#
# 5.0 is where two independent sources agree the floor actually is. LaTeX's own
# table in `fontmath.ltx` maps each body size it lists, 5pt to 25pt, to a
# script and a scriptscript size, none below 5pt; an unlisted size takes 0.7
# and 0.5 of the base. Nature publishes the same number as its minimum for any
# text in a figure. A first-level script at a 10pt base lands at 7.0pt, which
# is Nature's stated *maximum* and entirely publishable; the deep nesting that
# produced 3.77pt is not.
#
# The divergence being caught is matplotlib's alone. LaTeX has exactly three
# math sizes and `\scriptscriptstyle` is the default for every level below the
# first, so nesting deeper than two reuses it and the type stops shrinking.
# matplotlib keeps multiplying by 0.7 for `NUM_SIZE_LEVELS = 6` sizes, down to
# 0.168 of the base. That is why `usetex` figures are exempt: real LaTeX clamps
# the nesting, though at 7.5pt its scriptscript is 3.7pt. Verified 2026-09-07;
# the quotes are in `EXTERNAL_CLAIMS` in tests/test_prose_claims.py.
MATH_SCRIPT_FLOOR_PT = 5.0
# Fraction of the content width below which `check_type_size` warns even when
# every string clears the floor: a figure authored full width and placed in a
# third of a column is measured against a page it will not be printed on.
PLACED_FRAC_WARN = 0.35

# Stroke floor for DATA ink, in points ON THE PAGE. SIAM's instructions for
# authors: "lines one point or thicker; thinner lines may break up or
# disappear."
LINE_FLOOR_PT = 1.0

# Stroke floor for FURNITURE, in points on the page. Science's instructions for
# preparing a manuscript give a "minimum of 0.5 point at the final reduced size"
# for line widths, which is both lower than SIAM's number and stated against the
# size the figure actually prints at, so it is measured through `page_scale` in
# the same way. Quoted and dated in `EXTERNAL_CLAIMS` under 'journal type
# floors'.
#
# Two floors rather than one because the two kinds of stroke cost the reader
# different things, which is what `check_line_weight`'s docstring has always
# said and what the code did not do: it skipped furniture entirely, and a floor
# of zero is not "a lower floor". A gridline that breaks up costs a reference; a
# data curve that breaks up costs the finding.
#
# 0.5 is not a loosened 1.0. It is a second source, and the corpus is what says
# the distinction is real: all 982 furniture strokes on the twenty-one figures
# are under `LINE_FLOOR_PT`, because the sheet ships the axis rule at 0.8 and
# the grid at 0.7 on purpose, and every one of them clears this floor with the
# thinnest at 0.63pt. Measuring furniture against the data floor would have
# failed the whole corpus on the sheet's own design, which is the thing the
# docstring says this gate must not do.
FURNITURE_FLOOR_PT = 0.5

# --- banking -----------------------------------------------------------------
# How far a line panel's aspect may sit from banked before it is reported.
# Banked is Talbot, Gerth & Hanrahan's (2011): the aspect that minimises the
# arc length of the plotted strokes at constant area, which puts a single
# straight line at 45 degrees, Cleveland's target. This is the factor either
# side of that aspect at which the gate says so, and it is one number rather
# than two because ten times too tall and ten times too wide are the same
# misjudgement rotated. For one straight line the factor is the reciprocal of
# its page slope, so 10 is a line at 84 degrees or at 6.
#
# Deliberately loose. Set when the gate read Cleveland's median slope instead:
# the 14 series in `examples/` it read then spanned 0.19 to 2.95, so [0.25, 4]
# would have fired on one of them and [0.1, 10] left the nearest legitimate
# case a factor of 1.9 clear. Arc length moves no corpus verdict.
BANKING_SLOPE_MAX = 10.0
# Below this many vertices a line is furniture, not a rate: a reference rule, a
# leg of a schematic, the two points of an annotation leader. The corpus has 24
# such strokes and none of them has a typical slope worth reporting.
BANKING_MIN_POINTS = 8
# Two panels naming one quantity count as one scale when sharing an axis would
# cost each at most this factor of its own span: the union of their limits,
# measured in the axis's scale, over the narrower span. The adversarial set in
# `tests/test_figure.py` puts panels that should share at 1.6 or less and
# panels that should not at 4.0 or more, so any factor in [1.6, 4.0) separates
# it; 2.0 within that range is a judgement. At 2.0, 3 of 900 seeded
# same-process small multiples join no pair, and none at 2.5.
SHARE_SPAN_RATIO_MAX = 2.0
# A panel that hides its tick labels is on its neighbour's scale when each limit
# agrees within this fraction of the span: about a pixel in a 1.5in panel at 72
# dpi. Wider than float noise, and under the 5% margin autoscaling adds.
SCALE_MATCH_TOL = 0.01

# SET THIS PER PROJECT if your sheet is not beside this file: the path to the
# `figure.mplstyle` that `check_style_sheet` compares the live rcParams
# against. A str or a Path; it wins over both locations `_style_sheet` probes.
#
# The sheet is meant to be edited per document, so a project that keeps its own
# somewhere else needs a way to say so, and monkeypatching a private function is
# not one. None means "look beside this script, then in `assets/` next to it".
STYLE_SHEET = None

# When `check_style_sheet` reads the drift as a different sheet in effect rather
# than a forgotten or overridden one: at least this share of the sheet's keys
# differ, and at least `STYLE_FOREIGN_KEYS_MIN` of those sit away from
# matplotlib's own defaults. Stock matplotlib differs on 34 of the 40 keys with
# every one at its default; the figure-gate sheet with two keys overridden
# differs on 2. Of the 28 styles matplotlib 3.10 ships, 17 move 3 to 22 keys
# off stock and pass; the other 11 move at most one, the colour cycle, which
# cannot be told from a forgotten sheet, and still warn.
STYLE_FOREIGN_DRIFT_FRAC = 0.5
STYLE_FOREIGN_KEYS_MIN = 2

# SET THIS PER PROJECT: the usable width, in points, of the page the figure
# lands in. Render one page, place a full-width figure, measure it. Within ~5%
# is fine, since it only sets the type floor.
#
# Set it once and the scale is derived per figure from that figure's own width,
# which is the part people get wrong: a wide figure shrinks much harder than a
# narrow one, so the same 8pt label is comfortable in one and illegible in the
# other.
#
# None means "assume scale 1.0" - correct when you author each figure at the
# width it is actually placed at, which makes points authored equal points
# printed and this whole calculation disappear.
CONTENT_WIDTH_PT = None

# `\the\textwidth` and `\the\columnwidth`, read out of the class and style files
# these venues ship. The measure-it-yourself instruction above is the honest
# general answer and it is also the step people skip, so the common cases are
# here already. Pass one as `venue=` rather than editing CONTENT_WIDTH_PT.
#
# The nine rows tagged TL2026 were measured rather than copied, on TeX Live 2026
# (pdfTeX 3.141592653-2.6-1.40.29), by typesetting an empty document in the
# class and reading the log:
#
#     \documentclass{amsart}
#     \begin{document}\typeout{W=\the\textwidth C=\the\columnwidth}\end{document}
#
# Each row names the class version the log reported, because the number is a
# property of that version. `siamart220329.cls` is not in TeX Live; it came from
# epubs.siam.org/pb-assets/macros/standard/.
#
# VERIFY BEFORE TRUSTING for anything that matters: put `\the\textwidth` in your
# own document and read the log. Style files get revised between years, a
# `geometry` package call in the preamble silently overrides all of this, and a
# figure certified against the wrong width is certified at the wrong type size.
VENUE_WIDTH_PT = {
    "neurips": 397.48,             # \textwidth, neurips_*.sty (5.5in)
    "iclr": 397.48,                # \textwidth, iclr*_conference.sty
    "icml": 487.82,                # \textwidth, icml*.sty (two-column page)
    "icml-column": 234.88,         # \columnwidth
    "acl": 455.24,                 # \textwidth, acl.sty (16cm)
    "acl-column": 219.08,          # \columnwidth (7.7cm)
    "ieee": 516.0,                 # \textwidth, IEEEtran
    "ieee-column": 252.0,          # \columnwidth, IEEEtran
    "nature": 518.74,              # double column, 183mm
    "nature-column": 252.28,       # single column, 89mm
    "article-letter": 345.0,       # \textwidth, article 10pt letterpaper
    "article-a4": 345.0,           # \textwidth, article 10pt a4paper, no geometry
    # TL2026, measured. amsart, siam and llncs are one-column classes, so their
    # \columnwidth is the same number and is not listed twice.
    "amsart": 360.0,               # \textwidth, amsart 2020/05/29 v2.20.6
    "siam": 370.38,                # \textwidth, siamart220329 2022/03/29 v1.4.4
    "revtex": 510.0,               # \textwidth, revtex4-2 2022/06/05 4.2f [reprint]
    "revtex-column": 246.0,        # \columnwidth, same run: APS reprint is two-column
    "beamer-43": 307.29,           # \textwidth, beamer 2026/01/22 v3.77 (128x96mm)
    "beamer-169": 398.34,          # \textwidth, same class [aspectratio=169]
    "elsarticle": 522.0,           # \textwidth, elsarticle 2026/01/09 3.5 [5p]
    "elsarticle-column": 252.0,    # \columnwidth, same run: 5p is two-column
    "llncs": 347.12,               # \textwidth, llncs 2025/02/25 v2.26
}

# Published maxima for text in a figure, by `VENUE_WIDTH_PT` key. Nature:
# "Maximum text size: 7pt"; the quote is in `EXTERNAL_CLAIMS` in
# tests/test_prose_claims.py. A venue absent here publishes no maximum.
VENUE_TYPE_CEILING_PT = {"nature": 7.0, "nature-column": 7.0}

# Published sizes for panel labels where a venue sets them apart from the
# ceiling above. Nature: "Separate panels in multi-panelled figures should be
# labelled with 8-pt bold, upright (not italic) and lowercase a, b, c, etc."
# A string `_is_panel_label` accepts is capped here instead of at
# `VENUE_TYPE_CEILING_PT`.
VENUE_PANEL_LABEL_PT = {"nature": 8.0, "nature-column": 8.0}


def content_width_pt(venue: str | None = None) -> float | None:
    """The usable page width to measure against, in points.

    Args:
        venue: A key of `VENUE_WIDTH_PT`. `None` reads `CONTENT_WIDTH_PT`.

    Returns:
        The width in points, or `None` when neither is set.

    Raises:
        KeyError: The venue is not in `VENUE_WIDTH_PT`.
    """
    if venue is None:
        return CONTENT_WIDTH_PT
    try:
        return VENUE_WIDTH_PT[venue]
    except KeyError:
        raise KeyError(
            f"unknown venue {venue!r}. Known: "
            f"{', '.join(sorted(VENUE_WIDTH_PT))}. For anything else, put "
            "\\the\\textwidth in the document, read the log, and set "
            "CONTENT_WIDTH_PT to what it says.") from None


def type_ceiling_pt(venue: str | None = None, *,
                    panel_label: bool = False) -> float:
    """The largest text size, in points on the page, in force for `venue`.

    The stricter of `TYPE_CEILING_PT` and the venue's published maximum. A
    `venue` passed here replaces the one a configuration file named, the way
    it replaces `CONTENT_WIDTH_PT`; `TYPE_CEILING_PT` holds for both.

    Args:
        venue: A key of `VENUE_WIDTH_PT`. `None` uses the `venue` the last
            `load_config` read, if any.
        panel_label: Use the venue's `VENUE_PANEL_LABEL_PT` row, where it has
            one, in place of its `VENUE_TYPE_CEILING_PT` row.

    Returns:
        The ceiling in points, `math.inf` when nothing sets one.
    """
    if venue is None:
        venue = _CONFIG_VENUE
    elif venue not in VENUE_WIDTH_PT:
        content_width_pt(venue)  # raises, naming the known venues
    published = VENUE_TYPE_CEILING_PT.get(venue or "", math.inf)
    if panel_label:
        published = VENUE_PANEL_LABEL_PT.get(venue or "", published)
    return min(TYPE_CEILING_PT, published)


@functools.cache
def x_height_fraction(path: str) -> float | None:
    """The height of a font's `x` over its em, read from the font file.

    Args:
        path: A font file, as `font_manager.findfont` returns.

    Returns:
        The fraction, or None when the font has no `x` or cannot be read.
    """
    from matplotlib import ft2font

    no_scale = (ft2font.LoadFlags.NO_SCALE if hasattr(ft2font, "LoadFlags")
                else ft2font.LOAD_NO_SCALE)
    try:
        font = ft2font.FT2Font(str(path))
        if not font.get_char_index(ord("x")):
            return None
        top = font.load_char(ord("x"), flags=no_scale).bbox[3]
    except Exception:                                            # noqa: BLE001
        return None
    return top / font.units_per_EM if top > 0 else None


def _x_height_fraction_of(t: Any) -> float | None:
    """The smallest x-height fraction among the fonts a `Text` draws its
    lowercase letters in, or None when it draws none that can be measured.

    Plain lines use the text's font. Mathtext lines are drawn in
    `mathtext.fontset`, and the parser names the font and code point of every
    glyph; only lowercase glyphs at the base size count, since scripts have
    their own floor and a symbol font's `x` is not the letter. `usetex` text
    is skipped: its font is the preamble's, which this cannot read.
    """
    from matplotlib import cbook, font_manager

    if t.get_usetex():
        return None
    lines = str(t.get_text()).splitlines() or [""]
    fractions: list[float | None] = []
    if any(not cbook.is_math_text(line) and any(c.islower() for c in line)
           for line in lines):
        fractions.append(x_height_fraction(
            font_manager.findfont(t.get_fontproperties())))
    declared = float(t.get_fontsize())
    for font, size, num, *_ in _math_glyphs(t) or []:
        if (float(size) >= declared * 0.99 and chr(num).islower()
                and getattr(font, "fname", None)):
            fractions.append(x_height_fraction(font.fname))
    measured = [f for f in fractions if f is not None]
    return min(measured) if measured else None


def _positive(name: str, value: float) -> float:
    """`value`, or ValueError where no figure can be placed at it. NaN compares
    False with every floor, so a gate given one passed whatever it measured."""
    if not (math.isfinite(value) and value > 0):
        raise ValueError(f"{name} must be a finite number above 0, not {value!r}")
    return value


def _check_placed_frac(placed_frac: float) -> None:
    """ValueError unless `placed_frac` is in (0, 1]."""
    if _positive("placed_frac", placed_frac) > 1:
        raise ValueError(
            f"placed_frac is a fraction of the content width, not {placed_frac!r}. "
            "Write 48% as 0.48. For a figure wider than the column, name the "
            "wider venue= or pass scale=.")


def page_scale(fig: Figure, placed_frac: float = 1.0,
               venue: str | None = None) -> float:
    """Scale from the authored figure to the one placed on the page.

    `placed_frac` is the fraction of the content width the figure is placed at,
    so it reads like the call site: `\\includegraphics[width=0.48\\textwidth]`
    is `placed_frac=0.48`. Without it every figure is measured as if it were
    full width, and a half-width figure is certified at twice the type size it
    actually ships at - which is the wrong direction for a legibility gate to
    be wrong in.

    `venue` names a row of `VENUE_WIDTH_PT` and overrides `CONTENT_WIDTH_PT` for
    this call, which is the usual way in: the width is a property of the
    document, not of the checkout.

    Args:
        fig: The figure, read for its authored width in inches.
        placed_frac: Fraction of the content width the figure is placed at.
        venue: A key of `VENUE_WIDTH_PT`, overriding `CONTENT_WIDTH_PT`.

    Returns:
        Placed size over authored size: a ratio, not a length. `1.0` when no
        content width is set, which measures the figure at the size it was
        authored.

    Raises:
        ValueError: `placed_frac` is not 1.0 and no content width is set, or
            is not in (0, 1], or the content width is not a positive number.
    """
    _check_placed_frac(placed_frac)
    width = content_width_pt(venue)
    if width is None:
        if placed_frac != 1.0:
            raise ValueError(
                "placed_frac requires a content width. With CONTENT_WIDTH_PT "
                "None and no venue= the checker assumes you authored the "
                "figure at the width it is placed at, which already makes the "
                "scale 1.0; a fractional placement contradicts that. Pass "
                "venue=, set CONTENT_WIDTH_PT, or author at the placed width "
                "and drop placed_frac.")
        return 1.0
    return (_positive("the content width", width) * placed_frac
            / (fig.get_size_inches()[0] * 72))


# --- configuration -----------------------------------------------------------
# Every threshold is a module-level constant, so the two ways to move one are to
# edit a vendored copy and to assign the global before calling `audit`. Both are
# one person's copy, and `docs/how-to.md` names what the second costs: one floor
# in a test file and another in the build.
#
# Nothing here runs on import. A threshold that moved because of a file the
# caller never named is not a threshold anyone can read off the source.
#
# Settable: numeric constants, plus `CONTENT_WIDTH_PT`, `STYLE_SHEET` and
# `venue`. `AUDIT_SCHEMA` is a wire format and `DRAW_RC_ATTR` is an attribute
# name, so neither is reachable from a file. `NOT_CONFIGURABLE` names the rest
# of what a numeric constant can be besides a threshold.

CONFIG_FILENAMES = ("figure-gate.toml", "pyproject.toml")

# Where `pyproject.toml` keeps the keys. A `figure-gate.toml` holds them at its
# top level: a file named after one tool needs no table to say so.
CONFIG_TABLE = ("tool", "figure-gate")

# The keys that name no constant. `venue` is a width, and `CONTENT_WIDTH_PT` is
# the constant it sets.
CONFIG_ALIASES = ("venue",)

# Uppercase numbers that are not thresholds, and the reason each one is not.
# `_config_targets` selects by shape, which is what keeps it from falling behind
# a threshold added tomorrow, and shape cannot tell a floor from the frame the
# floors are measured in. A file setting `MEASURE_DPI` would move every pixel
# threshold in this module at once while every threshold's value stayed where a
# reader could see it, which is the failure `MEASURE_DPI` was added to close.
#
# Not a silent skip: `load_config` raises and prints the reason, because a
# threshold quietly ignored leaves a project believing it raised a floor. The
# constants are still module globals, so assigning one by hand does what it
# always did. What a file cannot do is make that one person's choice everyone's.
#
# A reason rather than a bare set. An entry with no reason is indistinguishable
# from an entry somebody added to make a test pass.
NOT_CONFIGURABLE = {
    "MEASURE_DPI":
        "the resolution every pixel threshold here was calibrated at. Half of "
        "them are pixel counts, so moving it rescales their calibration "
        "without moving any value a reader can see",
    "BOLD_WEIGHT_MIN":
        "CSS's definition of a bold face, which matplotlib follows. Not this "
        "project's number to set",
    "GRID_PAIR_CAP":
        "the memory bound on the scipy-free paths of check_overplotting and "
        "the series stroke-contact test, about 100MB of working set. It moves "
        "no verdict",
    "RAMP_LUT_N":
        "the sample count a registered ramp is compared over, not a boundary "
        "any verdict falls on",
    "SERIES_CONTACT_PX":
        "the 2px vertex spacing of `_densify_px`, which is how far apart two "
        "crossing strokes can be at their nearest vertices. Smaller misses "
        "crossings; larger joins strokes that do not meet",
}


def _config_targets() -> dict[str, Any]:
    """`{key: module}` for every constant a configuration file may set.

    Computed rather than listed, so a threshold added to either module is
    settable the day it lands and a list cannot fall behind. Each module's own
    `NOT_CONFIGURABLE` is what the shape rule cannot see: which of its numbers
    are the frame the thresholds are measured in rather than thresholds.
    """
    targets: dict[str, Any] = {}
    modules = [sys.modules[__name__]]
    palette = _sibling("check_palette")
    if palette is not None:
        modules.append(palette)
    for module in modules:
        pinned = getattr(module, "NOT_CONFIGURABLE", {})
        for name, value in vars(module).items():
            if name.startswith("_") or not name.isupper():
                continue
            if isinstance(value, bool):          # a flag, not a floor
                continue
            if name in pinned:
                continue
            if isinstance(value, (int, float)):
                targets.setdefault(name, module)
    for name in ("CONTENT_WIDTH_PT", "STYLE_SHEET"):
        targets[name] = sys.modules[__name__]
    return targets


# Keys a released version accepted and this one does not. `load_config` warns
# and skips each rather than raising on a file that was valid when written.
RETIRED_KEYS = {
    "BANKING_FLAT_PX":
        "it culled banking segments that rose less than this many pixels; "
        "banking is now by arc length, which needs no segment cull, and drops "
        "only a line whose rise on the page is under its stroke width",
}


def _pinned_reason(key: str) -> Any:
    """Why `key` is not settable from a file, or `None` when it is not pinned.

    Both modules, for the same reason `_config_targets` reads both: a palette
    constant is named in the same file as a figure one.
    """
    for module in (sys.modules[__name__], _sibling("check_palette")):
        if module is None:
            continue
        reason = getattr(module, "NOT_CONFIGURABLE", {}).get(key)
        if reason is not None:
            return reason
    return None


def config_keys() -> list[str]:
    """Every key a configuration file may set, sorted.

    `venue` is in the list and is not a constant: it sets `CONTENT_WIDTH_PT`
    from `VENUE_WIDTH_PT`, and `type_ceiling_pt` reads the venue's maxima.

    A palette key is only here when `check_palette.py` is importable. Naming one
    without it raises rather than being ignored.
    """
    return sorted(set(_config_targets()) | set(CONFIG_ALIASES))


def find_config(start: Any = None) -> Any:
    """The nearest configuration file at or above `start`, or `None`.

    Walks up from `start` (the current directory when it is `None`) to the
    filesystem root, and at each level takes `figure-gate.toml` before
    `pyproject.toml`. A `pyproject.toml` with no `[tool.figure-gate]` table is
    not a configuration file and the walk continues past it: a project that
    keeps its figures in a subdirectory with its own file is the ordinary case,
    and stopping at the first `pyproject.toml` would find the wrong one.

    Args:
        start: Directory to search from. `None` means the current directory.

    Returns:
        A `pathlib.Path`, or `None` when no file above `start` carries the keys.
    """
    here = Path(start if start is not None else ".").resolve()
    for folder in (here, *here.parents):
        for name in CONFIG_FILENAMES:
            candidate = folder / name
            if candidate.is_file() and _config_table(candidate) is not None:
                return candidate
    return None


def _config_table(path: Any) -> Any:
    """The keys `path` sets, or `None` when it sets none.

    `tomllib` rather than a hand parser: it is in the standard library from 3.11,
    which is this file's floor already. `check_palette.py` stays clear of it
    because CI runs that file on 3.8, where it does not exist.
    """
    import tomllib
    with open(path, "rb") as handle:
        try:
            document = tomllib.load(handle)
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"{path} is not readable as TOML: {exc}") from None
    if Path(path).name == "pyproject.toml":
        for key in CONFIG_TABLE:
            if not isinstance(document, dict) or key not in document:
                return None
            document = document[key]
    return document if isinstance(document, dict) else None


def load_config(path: Any = None, *, start: Any = None) -> dict[str, Any]:
    """Apply a configuration file to the threshold constants.

    Assigns the module-level constants the file names, in `check_palette` as well
    as here. That is what `cf.TYPE_FLOOR_PT = 9.0` does by hand: the gates read
    the global when they run. Call it once, before `audit`.

    Every key is checked before any is assigned, so a file with one bad key
    changes nothing. A key that names no constant raises rather than being
    skipped, unless a released version accepted it: a `RETIRED_KEYS` key
    warns and is skipped. A `venue` naming no row of `VENUE_WIDTH_PT` comes back as the
    `KeyError` `content_width_pt` raises, which lists the rows it knows.

    Args:
        path: The file to read. `None` searches with `find_config`.
        start: Directory to search from when `path` is `None`.

    Returns:
        `{name: value}` for every constant assigned, `CONTENT_WIDTH_PT`
        included when the file set it through `venue`. Empty when there is no
        file to read.

    Warns:
        FutureWarning: A key is in `RETIRED_KEYS`.

    Raises:
        ValueError: A key names no settable constant, a value has the wrong
            type, a value for an integer constant is not a whole number, or
            the file sets both `venue` and `CONTENT_WIDTH_PT`.
    """
    if path is None:
        path = find_config(start)
        if path is None:
            return {}
    table = _config_table(path)
    if table is None:
        raise ValueError(
            f"{path} carries no keys for this tool. A figure-gate.toml holds "
            "them at its top level; a pyproject.toml holds them under "
            "[tool.figure-gate]")

    targets = _config_targets()
    if "venue" in table and "CONTENT_WIDTH_PT" in table:
        raise ValueError(
            f"{path} sets both venue and CONTENT_WIDTH_PT, which are the same "
            "width written twice. Keep one")

    planned: dict[str, Any] = {}
    for key, value in table.items():
        if key in RETIRED_KEYS and key not in targets:
            warnings.warn(f"{path} sets {key}, which v0.10.0 accepted and this "
                          f"version ignores: {RETIRED_KEYS[key]}",
                          FutureWarning, stacklevel=2)
            continue
        if key == "venue":
            if not isinstance(value, str):
                raise ValueError(
                    f"{path}: venue is {type(value).__name__}, expected a "
                    "string naming a row of VENUE_WIDTH_PT")
            planned["CONTENT_WIDTH_PT"] = content_width_pt(value)
            continue
        if key not in targets:
            pinned = _pinned_reason(key)
            if pinned is not None:
                raise ValueError(
                    f"{path} sets {key!r}, which is not a threshold: {pinned}. "
                    f"Assign the global before calling audit if you mean it")
            raise ValueError(
                f"{path} sets {key!r}, which names no threshold. "
                f"`python check_figure.py --config` lists every key this "
                f"version accepts. Known: {', '.join(config_keys())}")
        if key == "STYLE_SHEET":
            if not isinstance(value, str):
                raise ValueError(
                    f"{path}: STYLE_SHEET is {type(value).__name__}, expected "
                    "a string naming a .mplstyle file")
            planned[key] = value
            continue
        # Typed by name, not by the current value, which is None until set.
        current = (0.0 if key == "CONTENT_WIDTH_PT"
                   else getattr(targets[key], key))
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(
                f"{path}: {key} is {type(value).__name__}, expected a "
                f"number ({key} is {getattr(targets[key], key)!r})")
        # An int constant is a count or a window size, and TOML writes `9.0`
        # as a float, which `range` and slicing refuse.
        if isinstance(current, int):
            if not float(value).is_integer():
                raise ValueError(
                    f"{path}: {key} is {value!r}, expected a whole number "
                    f"({key} is {current!r})")
            value = int(value)
        planned[key] = value

    for key, value in planned.items():
        setattr(targets.get(key, sys.modules[__name__]), key, value)
    # A file that sets the width names the document, so the venue's maxima
    # follow it: `venue = "science"` after `venue = "nature"` drops Nature's.
    global _CONFIG_VENUE
    if "venue" in table:
        _CONFIG_VENUE = table["venue"]
    elif "CONTENT_WIDTH_PT" in table:
        _CONFIG_VENUE = None
    return planned


@contextlib.contextmanager
def _on_own_canvas(fig: Figure) -> Any:
    """Hand `fig` back on the canvas it arrived on.

    The audit draws on a new `FigureCanvasAgg`, which rebinds `fig.canvas`.
    matplotlib's own `savefig` swaps canvases the same way and puts the old one
    back in a `finally` (`FigureCanvasBase._switch_canvas_and_return_print_method`),
    so an audited figure still shows in its GUI window.

    The swap happens on entry, before `_at_measure_dpi` moves the dpi.
    `fig.dpi = MEASURE_DPI` calls `set_size_inches(forward=True)`, which on a
    GUI canvas resizes the window. Under TkAgg the window's resize event then
    arrived after the audit and resized the figure, so every audit grew the
    next `savefig`.

    `_original_dpi` is put back too. It is the authored dpi, and `savefig`
    writes at it. matplotlib 3.8's canvas `__init__` overwrites it with
    `fig.dpi`, which inside `audit` is `MEASURE_DPI`, so a second audit used
    to hand back a figure that saved at 150 dpi.
    """
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    before = fig.canvas
    original = getattr(fig, "_original_dpi", None)
    try:
        FigureCanvasAgg(fig)
        yield
    finally:
        if fig.canvas is not before:
            fig.set_canvas(before)
        if original is not None:
            fig._original_dpi = original


@contextlib.contextmanager
def _layout_kept(fig: Figure) -> Any:
    """Hand `fig` back with its axes and subfigures where they were.

    A layout engine runs on every draw and starts from where the last draw
    left things: `constrained` moves axes, subfigures and the `sup*` labels,
    and `tight` calls `subplots_adjust`. Drawing at `MEASURE_DPI` therefore
    moved them, so the next audit measured a different layout and the next
    `savefig` wrote one.
    """
    axes = _all_axes(fig)
    boxes = [(ax._position.frozen(), ax._originalPosition.frozen())
             for ax in axes]
    figures = _all_figures(fig)
    panes = [(f, f.bbox_relative.frozen()) for f in figures[1:]]
    labels = [(t, t.get_position()) for f in figures
              for t in (getattr(f, n, None)
                        for n in ("_suptitle", "_supxlabel", "_supylabel"))
              if t is not None]
    pars = dict(vars(fig.subplotpars))
    try:
        yield
    finally:
        for ax, (active, original) in zip(axes, boxes):
            ax._position.set(active)
            ax._originalPosition.set(original)
            ax.stale = True
        for f, box in panes:
            f.bbox_relative.set(box)
        for t, xy in labels:
            t.set_position(xy)
        fig.subplotpars.update(**pars)


@contextlib.contextmanager
def _at_measure_dpi(fig: Figure) -> Any:
    """Hold `fig` at `MEASURE_DPI` for the duration, then put it back.

    Every gate in this file that counts pixels has to count them at one
    resolution, for the reason `MEASURE_DPI` gives. Doing that means moving the
    figure, and a figure the caller still owns has to come back the way it
    arrived, so this is a context manager rather than an assignment.

    The dpi it held on entry is the one restored, as `savefig` restores it. Under
    a HiDPI GUI backend that is the authored dpi times the device pixel ratio,
    and `_on_own_canvas` hands the figure back to the canvas holding that ratio.
    `savefig` writes at `_original_dpi`, so the doubled value does not double
    the output.
    """
    before = fig.dpi
    try:
        if before != MEASURE_DPI:
            fig.dpi = MEASURE_DPI
        yield
    finally:
        if fig.dpi != before:
            fig.dpi = before


@contextlib.contextmanager
def _at_draw_rc(fig: Figure) -> Any:
    """Measure `fig` under the `METRIC_RC_KEYS` its first audit saw.

    The first audit of a figure records them; every later audit is run under the
    recorded values. That is what makes the verdict a property of the figure
    rather than of where the caller happened to be standing when they asked.

    The bug this closes is that auditing one figure twice returned two answers.
    `examples/demo.py` builds and reports inside
    `plt.style.context(figure.mplstyle)` and hands the figure back with the
    context closed, so its own report passed `Label attribution` and a sweep
    that audited the returned figure failed it. See `METRIC_RC_KEYS` for what
    moves in between.

    Only `METRIC_RC_KEYS` are pinned, which is what keeps the two rows that ask
    about the *environment* rather than about the figure still answering the
    question they are for. `check_fonts` splits cleanly along that line without
    being told to: `pdf.fonttype` and `ps.fonttype` are not metric keys, so its
    Type 3 clause still reports what a `savefig` from where the caller is
    standing would embed, while its face clause reads the pinned family and so
    reports the face the figure was actually set in. `check_style_sheet`
    compares all forty of the sheet's keys against the rcParams in effect; the
    metric ones now answer for the figure and the rest for the environment,
    which is a partial fix to the limitation its own docstring records.

    The record is taken at the first audit because that is the earliest moment
    this module is handed the figure; there is no hook at construction. A figure
    built under a sheet and audited for the first time outside it therefore
    records the wrong baseline, and is then wrong consistently rather than
    differently each time. The two rows that already say so are `Style sheet`,
    which reports the drift as a key count, and `Fonts`.
    """
    import matplotlib as mpl
    recorded = getattr(fig, DRAW_RC_ATTR, None)
    if recorded is None:
        # rcParams values are mutable (the family lists), so copy rather than
        # alias: a caller who mutates the live list in place would otherwise
        # rewrite the record of what the figure was drawn under.
        setattr(fig, DRAW_RC_ATTR,
                {key: copy.deepcopy(mpl.rcParams[key])
                 for key in METRIC_RC_KEYS})
        yield
        return
    with mpl.rc_context(recorded):
        yield


# Figures inside `_measuring`, so a gate `audit` calls does not enter it again.
_MEASURED: set[int] = set()


@contextlib.contextmanager
def _measuring(fig: Figure) -> Any:
    """`_on_own_canvas`, `_layout_kept`, `_at_draw_rc` and `_at_measure_dpi`,
    in that order: the canvas swaps before the dpi moves, for the reason
    `_on_own_canvas` gives. Re-entered for the same figure, it does nothing."""
    if id(fig) in _MEASURED:
        yield
        return
    with (_on_own_canvas(fig), _layout_kept(fig), _at_draw_rc(fig),
          _at_measure_dpi(fig)):
        _MEASURED.add(id(fig))
        try:
            yield
        finally:
            _MEASURED.discard(id(fig))


def _measured(gate: Callable[..., Any]) -> Callable[..., Any]:
    """Run `gate(fig, ...)` inside `_measuring(fig)`, on a figure drawn there.
    For the gates that read display geometry and take no renderer: called on
    their own, they measured pixels at whatever dpi the author set.

    Called on their own, they also draw first, as `audit` does before any gate.
    matplotlib applies autoscaled limits and the layout engine at draw, so on a
    figure never drawn the gates read the default 0-1 limits and the axes where
    `subplots` put them: `check_series_color` passed three autoscaled lines
    that `audit` failed. Inside `audit` the figure is already drawn."""
    @functools.wraps(gate)
    def run(fig: Figure, *args: Any, **kwargs: Any) -> Any:
        if id(fig) in _MEASURED:
            return gate(fig, *args, **kwargs)
        with _measuring(fig):
            _renderer(fig)
            return gate(fig, *args, **kwargs)
    return run


def _renderer(fig: Figure) -> tuple[Any, Any]:
    """Return (renderer, canvas): an Agg canvas at `MEASURE_DPI`, drawn.

    Text extents need a renderer that can measure, and the SVG canvas cannot,
    so measuring on Agg is the baseline. Measuring there *unconditionally* is
    what keeps the verdict off the machine it ran on.

    A HiDPI GUI backend — macosx on a Retina display, Qt on a scaled desktop —
    sets `fig.dpi` to the authored dpi times the display's device pixel ratio
    when the figure is created. Two things then go wrong at once. Text window
    extents come back in physical pixels while `canvas.get_width_height()`
    reports logical ones, so the clipping check measures 2x coordinates against
    a 1x bound and calls the right half of every figure clipped. And every
    threshold below that is calibrated in pixels — the edge window, the
    footprint floor — covers half the distance it was calibrated for.

    Both are the same bug and neither is really about HiDPI: they are what
    happens when a pixel threshold is read against a resolution nobody pinned.
    Drawing at `MEASURE_DPI` fixes the class rather than the one instance of it
    that had a display attached, which is why the figure is no longer merely put
    back on its authored dpi to be measured there.

    The caller is responsible for `_at_measure_dpi`. This function draws at the
    dpi it is handed to, and `audit` is what holds the figure there while the
    gates read the canvas it returns.

    It draws on the `FigureCanvasAgg` `_on_own_canvas` put there, and binds a
    new one only if `fig.canvas` is anything else.

    Reused across checks so check_ink does not render a second time.
    """
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    if fig.dpi != MEASURE_DPI:
        fig.dpi = MEASURE_DPI
    canvas = fig.canvas
    if type(canvas) is not FigureCanvasAgg:
        canvas = FigureCanvasAgg(fig)
    canvas.draw()
    return canvas.get_renderer(), canvas


def _text_only_extent(t: Any, r: Any) -> Any:
    """The extent of a Text artist's string, without its leader arrow.

    `Annotation.get_window_extent` spans the text and the arrow together, so a
    one-character callout with a leader running across the panel measured 285
    points wide. Three rows read this box - Text collision, Label attribution
    and Text readability, which samples the backdrop under the whole span - so
    an ordinary annotated figure failed all three on the arrow's geometry
    rather than on anything about the string.

    `Text.get_window_extent` is the unbound superclass method, which measures
    the glyphs and nothing else. It is called explicitly rather than by
    temporarily clearing `arrowprops`, because mutating an artist mid-audit is
    visible to anything else holding it.
    """
    from matplotlib.text import Annotation, Text
    if isinstance(t, Annotation):
        return Text.get_window_extent(t, renderer=r)
    return t.get_window_extent(renderer=r)


def _texts(fig: Figure, r: Any) -> list[tuple[Any, Any]]:
    """Visible, non-empty Text artists with their window extents.

    Matched on the concrete class, not on `hasattr(get_text)` - a ContourSet
    also has a `get_text`, with a different signature.
    """
    from matplotlib.text import Text
    out, seen = [], set()
    for t in fig.findobj(match=lambda a: isinstance(a, Text)):
        if id(t) in seen:
            continue
        seen.add(id(t))
        if not t.get_visible() or not str(t.get_text()).strip():
            continue
        try:
            bb = _text_only_extent(t, r)
        except Exception:
            continue
        if bb.width <= 0 or bb.height <= 0:
            continue
        out.append((t, bb))
    return out


def _tick_texts(fig: Figure) -> set[int]:
    ids: set[int] = set()
    for ax in _all_axes(fig):
        for t in ax.get_xticklabels() + ax.get_yticklabels():
            ids.add(id(t))
    return ids


def _all_figures(fig: Figure) -> list[Any]:
    """`fig` first, then every subfigure nested in it. `subfig.legend()`
    lands in the subfigure's `legends`, not the figure's."""
    figures, queue = [], [fig]
    while queue:
        figures.append(queue.pop(0))
        queue.extend(getattr(figures[-1], "subfigs", []))
    return figures


def _legends(owner: Any) -> list[Any]:
    """The legends drawn directly by one figure, subfigure or axes.

    Read off the children: `ax.get_legend()` returns the last one made, and a
    panel keeps an earlier one with `ax.add_artist(ax.legend(...))`."""
    from matplotlib.legend import Legend
    return [c for c in owner.get_children() if isinstance(c, Legend)]


def _all_legends(fig: Figure) -> list[Any]:
    """Every legend on the figure, whichever artist it hangs from."""
    return [lg for owner in (*_all_figures(fig), *_all_axes(fig))
            for lg in _legends(owner)]


def _all_axes(fig: Figure) -> list[Any]:
    """Every axes on the figure, including child axes.

    `ax.inset_axes` and `secondary_xaxis`/`secondary_yaxis` are added through
    `add_child_axes` and never reach `fig.axes`, so a gate that walks
    `fig.axes` does not audit them. That was measured rather than assumed: the
    same content moved from a panel into `ax.inset_axes` went unjudged by ten
    rows, among them a 0.15pt hairline (Line weight), a `jet` heatmap
    (Colormap kind) and a pie (Form). An inset is a panel the reader reads, so
    every row that walks panels walks this instead.

    The order is `fig.axes` first, then descendants generation by generation.
    Top-level panels therefore keep the index they had, which is what the
    `ax{i}` names in the detail strings are built from: teaching a row to see
    an inset must not renumber the panels the author already knows.

    `mpl_toolkits.axes_grid1.inset_locator.inset_axes` is a different route
    that goes through `add_axes` and has always been visible. Both are called
    "inset axes" in the wild, which is why the blind one has to be named
    exactly.
    """
    from collections import deque

    out, seen = [], set()
    queue = deque(fig.axes)
    while queue:
        ax = queue.popleft()
        if id(ax) in seen:
            continue
        seen.add(id(ax))
        out.append(ax)
        queue.extend(getattr(ax, "child_axes", []) or [])
    return out


def _ghost_ticks(fig: Figure) -> set[int]:
    """Tick artists that exist on an axes but never reach the page: those on a
    hidden axes (`ax.axis("off")`), and those at locations outside the current
    view. Counting either as clipped text reports a defect that is not there.
    """
    ids: set[int] = set()
    for ax in _all_axes(fig):
        if not ax.axison:
            ids.update(id(t) for t in
                       ax.get_xticklabels() + ax.get_yticklabels())
            continue
        for locs, labels, (lo, hi) in (
            (ax.get_xticks(), ax.get_xticklabels(), ax.get_xlim()),
            (ax.get_yticks(), ax.get_yticklabels(), ax.get_ylim()),
        ):
            lo, hi = min(lo, hi), max(lo, hi)
            for pos, lab in zip(locs, labels):
                if not (lo <= pos <= hi):
                    ids.add(id(lab))
    return ids


def _polar_radial_ticks(fig: Figure) -> set[int]:
    """Radial tick labels on polar axes.

    matplotlib places these inside the disc, because on a polar plot there is
    no outside to place them in — `set_rlabel_position` moves them to a
    different angle, never off the data. So a curve running under '0.8' is not
    a composition mistake anybody made, and the advice this gate gives ("move
    the label to clear ground") names a move that does not exist.

    Both clauses, not just clutter. Exempting clutter alone still left the
    contrast clause failing eight of eight ordinary polar plots built on this
    project's own style sheet, at 2.0:1 against a curve the radial axis crosses
    by construction. A gate the bundled sheet cannot satisfy is measuring the
    projection, not the figure.

    The count is reported rather than dropped, so the author is told these
    strings went unjudged instead of assuming they passed.
    """
    ids: set[int] = set()
    for ax in _all_axes(fig):
        if getattr(ax, "name", "") == "polar":
            ids.update(id(t) for t in ax.get_yticklabels())
    return ids


def _corners(t: Any, bb: Any, r: Any) -> np.ndarray:
    """The four display-space corners of a text's box, rotation included.

    `get_window_extent` returns the axis-aligned bounding box of the *rotated*
    string, which for an oblique angle is mostly empty page. Measured on one
    11pt string: 119.0 x 15.3 at 0 degrees, 15.3 x 119.0 at 90, and 94.9 x 94.9
    at 45 - an area 5x the ink, made of two right triangles nothing is drawn in.
    Two clearly separated parallel 45-degree labels are reported as colliding on
    that box, and a 45-degree label near a corner is reported as clipped.

    Reconstructed without private API or a rebuilt transform. Rotating a
    rectangle about any point sends its centre to the centre of the result, so
    the centre of the rotated AABB *is* the centre of the oriented box; the
    unrotated extent supplies the side lengths. Turning the artist to 0 degrees
    to read those is the one mutation, and it is undone in a `finally`.

    The reconstruction is checked rather than trusted: the AABB of the corners
    has to come back as the AABB matplotlib reported, and anything that does not
    round-trip - a bbox patch, a layout this does not model - falls back to the
    axis-aligned corners, which is what every caller used before.
    """
    import numpy as np
    angle = float(t.get_rotation()) % 180.0
    flat = np.array([(bb.x0, bb.y0), (bb.x1, bb.y0),
                     (bb.x1, bb.y1), (bb.x0, bb.y1)])
    if angle in (0.0, 90.0):
        return flat
    original = t.get_rotation()
    try:
        t.set_rotation(0)
        upright = _text_only_extent(t, r)
        w, h = float(upright.width), float(upright.height)
    except Exception:
        return flat
    finally:
        t.set_rotation(original)

    theta = math.radians(float(t.get_rotation()))
    cos, sin = math.cos(theta), math.sin(theta)
    centre = np.array([(bb.x0 + bb.x1) / 2.0, (bb.y0 + bb.y1) / 2.0])
    local = np.array([(-w / 2, -h / 2), (w / 2, -h / 2),
                      (w / 2, h / 2), (-w / 2, h / 2)])
    rot = np.array([[cos, -sin], [sin, cos]])
    out = centre + local @ rot.T
    span = out.max(axis=0) - out.min(axis=0)
    if (abs(span[0] - bb.width) > 1.0 or abs(span[1] - bb.height) > 1.0):
        return flat
    return out


def _overlap(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether two oriented boxes intersect, by the separating axis theorem.

    Each box is (4, 2) display-space corners. Two convex polygons are disjoint
    exactly when some axis separates their projections, and for rectangles the
    only axes that can are the four edge normals. So four projections and no
    approximation, which is the same answer the old min/max test gave whenever
    both boxes were axis-aligned.
    """
    import numpy as np
    for box in (a, b):
        for edge in (box[1] - box[0], box[3] - box[0]):
            axis = np.array([-edge[1], edge[0]])
            norm = float(np.hypot(*axis))
            if norm == 0:
                continue
            axis = axis / norm
            pa, pb = a @ axis, b @ axis
            if pa.min() >= pb.max() or pb.min() >= pa.max():
                return False
    return True


def _oriented_mask(corners: np.ndarray, x0: float, y1: float,
                   shape: tuple[int, ...]) -> np.ndarray | None:
    """Which pixels of a sampled block the oriented label box actually covers.

    `check_text_readability` slices an axis-aligned block out of the backdrop,
    and for an oblique label most of that block is page the label does not sit
    on. Measured on one 45-degree 11pt string: a 191.5 x 191.5 block, 36669
    pixels, around an oriented box of 239.5 x 31.3, 7505 - four fifths of what
    was sampled belonged to the label only through its bounding box. Six strokes
    laid in the empty upper-left triangle, none of them within 30px of a glyph,
    were reported as data ink over 14% of the label's box.

    `corners` is `_corners`' output, in figure display space. `x0` is the block's
    left edge and `y1` its top edge in that same space, which is what the slicing
    in the caller starts from; Agg's rows run downwards, so a block row counts
    down from `y1` while a block column counts up from `x0`.

    Inside a rectangle is two dot products: with `e1` and `e2` the edges leaving
    one corner, a point is in exactly when its offset from that corner projects
    into `[0, |e|**2]` on both. A degenerate box - a zero-width extent, a
    reconstruction that collapsed - returns None, and the caller reads that as
    "sample the whole block", which is what every caller did before.
    """
    import numpy as np
    h, w = shape
    c0 = corners[0]
    e1 = corners[1] - c0
    e2 = corners[3] - c0
    # Pixel centres: column j spans [x0 + j, x0 + j + 1], row i counts down.
    xs = x0 + np.arange(w) + 0.5
    ys = y1 - np.arange(h) - 0.5
    dx = xs[None, :] - c0[0]
    dy = ys[:, None] - c0[1]
    p1 = dx * e1[0] + dy * e1[1]
    p2 = dx * e2[0] + dy * e2[1]
    n1 = float(e1 @ e1)
    n2 = float(e2 @ e2)
    if n1 <= 0 or n2 <= 0:
        return None
    return (p1 >= 0) & (p1 <= n1) & (p2 >= 0) & (p2 <= n2)


def check_clipping(fig: Figure, r: Any) -> tuple[bool | str, str]:
    """Text that runs off the canvas.

    Reads the axis-aligned box and is correct to: an AABB is the bounding box
    of the oriented box's own corners, so its extremes are attained by real
    corners of the label and a min/max test against the canvas gives the same
    answer either way. Rotation costs this gate nothing. `check_collisions`
    cannot take the same shortcut, because two AABBs can overlap where the
    boxes inside them do not.
    """
    w, h = fig.canvas.get_width_height()
    ghosts = _ghost_ticks(fig)
    bad = []
    for t, bb in _texts(fig, r):
        if id(t) in ghosts:
            continue
        if bb.x0 < -1 or bb.y0 < -1 or bb.x1 > w + 1 or bb.y1 > h + 1:
            bad.append(str(t.get_text())[:32])
    return (not bad,
            "no text past the canvas" if not bad
            else f"clipped: {bad}  [FIX] add constrained_layout or widen the figure")


def check_collisions(fig: Figure, r: Any) -> tuple[bool | str, str]:
    """Text-on-text overlap. Tick labels on a shared axis are exempt: matplotlib
    lays those out itself and a 1px touch there is not a defect.

    Compared as oriented boxes, because the axis-aligned one is 5x the ink at
    45 degrees and the extra area is two empty triangles. Two parallel oblique
    labels with clear page between them collided on that box, which is the shape
    of false positive that teaches people to skim the row."""
    ticks = _tick_texts(fig)
    items = [(t, _corners(t, bb, r))
             for t, bb in _texts(fig, r) if id(t) not in ticks]
    hits = []
    for (ta, ba), (tb, bb) in itertools.combinations(items, 2):
        if _overlap(ba, bb):
            hits.append((str(ta.get_text())[:22], str(tb.get_text())[:22]))
    return (not hits,
            f"{len(items)} text objects, none overlapping" if not hits
            else f"overlapping: {hits[:4]}")


def _halo(t: Any) -> tuple[Any, float]:
    """(color, linewidth) of a stroke path effect, when the text wears casing.

    Casing — the cartographic term for a contrasting outline around a label —
    is what lets a label sit over busy ground at all. Reading it off the artist
    rather than guessing from the pixels keeps the two clauses below separable:
    whether the halo *should* have worked, and whether it *did*.

    `Stroke` keeps its kwargs in a private `_gc` dict and matplotlib exposes no
    public accessor. That is a dependency on an internal name, so it fails the
    way internals do — silently, returning no halo, at which point every cased
    label in every figure gets judged against the raw backdrop it was cased to
    survive, and correct work starts failing. Any other dict attribute carrying
    a `foreground` is tried before giving up, and `test_halo_reads_withstroke`
    exists to make a rename a red suite rather than a quiet regression.
    """
    from matplotlib import patheffects as pe
    for effect in (t.get_path_effects() or ()):
        if not isinstance(effect, pe.Stroke):     # withStroke subclasses Stroke
            continue
        # `_gc` first by name, then any other dict the effect carries. Scanning
        # `vars` covers `_gc` too, so the named lookup is only there to fix the
        # order: the attribute matplotlib actually uses wins over a same-shaped
        # one that happens to be declared earlier.
        for gc in (getattr(effect, "_gc", None), *vars(effect).values()):
            if not isinstance(gc, dict):
                continue
            fg = gc.get("foreground")
            if fg is not None:
                # A stroke that names no width draws at the graphics
                # context's own, 1pt.
                return fg, float(gc.get("linewidth", 1.0) or 0.0)
    return None, 0.0


def _halo_alpha(t: Any, color: Any) -> float:
    """The opacity Agg draws a text's casing at. `Stroke` draws with a copy of
    the text's graphics context, so a text `alpha` fades the casing as it fades
    the glyphs unless the stroke sets its own; with neither, the foreground
    colour's own alpha."""
    from matplotlib import patheffects as pe
    from matplotlib.colors import to_rgba
    for effect in (t.get_path_effects() or ()):
        if isinstance(effect, pe.Stroke):
            own = (getattr(effect, "_gc", None) or {}).get("alpha")
            if own is not None:
                return float(own)
            break
    return float(t.get_alpha()) if t.get_alpha() is not None else to_rgba(color)[3]


def _furniture(fig: Figure) -> list[tuple[float, ...]]:
    """Colors a label is allowed to sit on, read off the figure that drew them.

    Casing exists precisely so a gridline can pass behind a label; the axis rule
    and the tick marks are the same kind of thing. Data ink is not furniture,
    which is the whole distinction this list draws.

    Harvested from the artists rather than from `INK_TOKENS` for two reasons.
    The token set contains the text ink itself, and a black reference line
    crossing a black label is a defect rather than furniture. And a project that
    swapped the style sheet's grid color would otherwise have every gridline in
    every figure counted as data passing through its labels — the check would
    fire hardest on exactly the people who customised it.
    """
    from matplotlib.colors import to_rgb
    out = {tuple(to_rgb(fig.get_facecolor()))}
    for ax in _all_axes(fig):
        out.add(tuple(to_rgb(ax.get_facecolor())))
        for axis in (ax.xaxis, ax.yaxis):
            for line in axis.get_gridlines():
                out.add(tuple(to_rgb(line.get_color())))
            for tick in axis.get_ticklines():
                out.add(tuple(to_rgb(tick.get_color())))
        for spine in ax.spines.values():
            out.add(tuple(to_rgb(spine.get_edgecolor())))
    return [tuple(c * 255.0 for c in rgb) for rgb in out]


def _near_any(pixels: np.ndarray, anchors: Sequence[tuple[float, ...]],
              tol: float) -> np.ndarray:
    """Which of an (N, 3) block of pixels a blend of `anchors` explains.

    Antialiasing puts pixels on the straight line between two colors that meet,
    so the test is distance to the nearest *segment* joining a pair of anchors,
    not distance to the nearest anchor. Without that, the halfway pixel where a
    gridline meets the page reads as a third color and every gridline in the
    figure counts as foreign ink.
    """
    import numpy as np
    pix = pixels.astype(float)
    best = np.full(len(pix), np.inf)
    for a, b in itertools.combinations_with_replacement(anchors, 2):
        a, b = np.asarray(a, float), np.asarray(b, float)
        seg = b - a
        span = float(seg @ seg)
        if span < 1.0:
            d = np.linalg.norm(pix - a, axis=1)
        else:
            u = np.clip(((pix - a) @ seg) / span, 0.0, 1.0)
            d = np.linalg.norm(pix - (a + u[:, None] * seg), axis=1)
        np.minimum(best, d, out=best)
    return best <= tol


def _box_blur(field: np.ndarray, size: int) -> np.ndarray:
    """Moving average over an (H, W, 3) block, edges extended.

    `scipy.ndimage.uniform_filter` does this and is what the first version
    called. Written out in numpy instead so `check_figure.py` stays a file you
    can copy next to your figures with nothing but matplotlib installed. The
    promise in the documentation is three files and no install, and a hard
    scipy import quietly broke it. Separable and cumulative, so it costs two
    passes regardless of the window.
    """
    import numpy as np
    half = size // 2
    out = field.astype(float)
    for axis in (0, 1):
        padded = np.concatenate(
            [np.repeat(out.take([0], axis=axis), half, axis=axis),
             out,
             np.repeat(out.take([-1], axis=axis), half, axis=axis)],
            axis=axis)
        cum = np.cumsum(padded, axis=axis)
        zero = np.zeros_like(cum.take([0], axis=axis))
        cum = np.concatenate([zero, cum], axis=axis)
        n = out.shape[axis]
        hi = cum.take(range(size, size + n), axis=axis)
        lo = cum.take(range(0, n), axis=axis)
        out = (hi - lo) / size
    return out


def _foreign_ink(block: np.ndarray, furniture: Sequence[tuple[float, ...]],
                 tol: float, mask: np.ndarray | None = None) -> float:
    """Fraction of a backdrop patch that is a mark rather than ground.

    Ground is whatever varies slowly: the page, a flat fill, a viridis field.
    A mark is an *edge* — a curve, a marker, an isoline — so the test is each
    pixel against a local average of its neighbours rather than against the
    patch's dominant color. Testing against the dominant color was the obvious
    first version and it failed every annotation on a heatmap, because a smooth
    ramp differs from its own mode everywhere while being, to a reader, one
    surface.

    Furniture is exempt at the second step rather than the first: a gridline IS
    an edge, and casing exists precisely so it can pass behind a label.

    **The ground the label sits on is an anchor too, and leaving it out made a
    gridline crossing an annotated heatmap cell read as 53% data ink.** The
    exemption tests a pixel's own colour, and the pixels a gridline puts wrong
    are not the gridline's. `TEXT_EDGE_WINDOW` is 9, so the local average
    within four pixels of a white rule is pulled toward white, and the flat
    cell either side of it differs from that average by more than
    `TEXT_EDGE_TOL` while still carrying the cell's own colour. Measured on a
    5x5 viridis heatmap with white major gridlines through the cell centres:
    450 of 646 pixels flagged as edges, only 106 of them actually the rule's
    colour, and the other 344 the cell at `(31, 146, 140)` - ground, flagged
    for being near furniture, and unforgivable by a test that only knows about
    furniture.

    Adding the block's own ground closes it exactly, because `_near_any`
    measures distance to the segment between a pair of anchors: the rule is
    explained by the furniture, the cell by the ground, and the antialiased
    shoulder where they meet by the segment joining the two. The ground is the
    median of the *non-edge* pixels, which is the surface by construction.

    It does not blind the row, which is the thing to check rather than assume.
    Dilating the furniture match would have, since the page colour is furniture
    and every pixel on a white figure sits next to page. Measured against the
    same four fixtures before and after:

    ```text
    curve through a label          15% -> 15%    scatter cloud behind    20% -> 20%
    thin curve through a label      8% ->  8%    heatmap, grid, curve    76% -> 28%
    ```

    Only the last moves, and it moves to the value the curve alone accounts
    for. A label lying on a wide flat band of one colour has that band as its
    ground and is forgiven, which is the division this row already states: a
    flat fill is a background, a curve is not.

    `mask` restricts which pixels count to the ones the label actually covers,
    for an oblique box whose block is mostly empty page. It is applied after the
    blur and not before: the local average is what says whether a pixel is an
    edge, and a stroke that enters the box from outside has to be compared
    against its neighbours out there or its leading pixels read as flat ground.
    """
    import numpy as np

    field = block.astype(float)
    local = _box_blur(field, TEXT_EDGE_WINDOW)
    edge = np.linalg.norm(field - local, axis=2) > TEXT_EDGE_TOL
    anchors = list(furniture)
    ground = field[~edge].reshape(-1, 3)
    if len(ground):
        anchors.append(tuple(np.median(ground, axis=0)))
    if mask is not None:
        edge = edge & mask
        area = int(mask.sum())
    else:
        area = edge.size
    if area == 0 or not edge.any():
        return 0.0
    pix = field[edge].reshape(-1, 3)
    return float(edge.sum() - _near_any(pix, anchors, tol).sum()) / area


def _over(src: Any, src_alpha: Any, dst: Any) -> Any:
    """`src` at `src_alpha` drawn over an opaque `dst`, as Agg blends:
    `sa * src + (1 - sa) * dst`, broadcast over whatever arrays were passed."""
    import numpy as np
    src, dst = np.asarray(src, dtype=float), np.asarray(dst, dtype=float)
    return src_alpha * src + (1.0 - src_alpha) * dst


def _worst_backdrop(block: np.ndarray, fg: Sequence[float], min_share: float,
                    mask: np.ndarray | None = None,
                    alpha: float = 1.0) -> tuple[np.ndarray, float]:
    """The contrast the text holds over all but the worst `min_share` of its
    box, and the backdrop pixel that sets it.

    A single color is the wrong summary for a field: a label on viridis sits on
    a range, and both the mean and the mode can clear the threshold while a
    third of the box does not.

    The first version binned the box on `pix // 8` and took the worst bin
    covering at least `min_share`. That does the right thing on a figure made of
    flat fills and exactly the wrong thing on a smooth one: an 8-cube splits a
    ramp into dozens of bins, none of them reaches the share floor, and the
    function falls through to the mean of the whole box - the summary the
    paragraph above rules out, returned by the branch meant to avoid it, with
    nothing in the output saying so. Measured on a viridis ramp under a 30x600
    box: 76 bins, a 3.5% mode, a reported 4.25:1 exactly equal to the box mean,
    against a true worst pixel of 1.34:1 and a true tenth percentile of 1.63:1.

    Contrast is defined per pixel, so the quantile is available directly and the
    binning was only ever standing in for it. `min_share` keeps its meaning: at
    0.10 a backdrop covering a tenth of the box sets the verdict, and a handful
    of stray antialiased pixels does not. No fallback branch, because there is
    no longer a case that reaches one.

    `mask` selects the pixels the label covers. On an oblique box the corners of
    the sampled block are page the label never reaches, and a dark field in one
    of those corners would set the verdict for a string sitting on light ground.

    `alpha` is the text's own opacity. Agg blends a translucent glyph with the
    pixel under it, so that blend is the colour the reader sees.
    """
    import numpy as np
    if mask is not None:
        pix = block[mask].reshape(-1, 3).astype(float)
    else:
        pix = block.reshape(-1, 3).astype(float)
    ink = np.asarray(fg, dtype=float)
    if alpha < 1.0:
        ink = _over(ink, alpha, pix)
    ratios = _contrast_field_255(ink, pix)
    # An actual pixel and its actual ratio, not an interpolated quantile: the
    # colour is reported to the author and has to be one that is really there.
    k = int(min_share * (len(ratios) - 1))
    idx = int(np.argpartition(ratios, k)[k])
    return pix[idx], float(ratios[idx])


def check_text_readability(fig: Figure, r: Any, canvas: Any = None,
                           scale: float | None = None,
                           placed_frac: float = 1.0,
                           venue: str | None = None) -> tuple[bool | str, str]:
    """Whether each string can be read where it sits.

    `check_label_attribution` asks which curve a label belongs to. This asks the
    prior question — whether the label is legible at all — and the two come
    apart hard: a label printed *on* its own curve is attributed perfectly, and
    is read through the line crossing its letterforms.

    Both clauses are measured off rendered pixels, because both depend on what
    happened to land behind the glyphs and no artist knows that about itself.
    The figure is drawn a second time with every string hidden; that render is
    the backdrop each label was placed onto.

    *Clutter.* Inside a label's box the backdrop should be one surface. Pixels
    that no blend of {that surface, the grid, the axis rule} explains are data
    ink passing through the text — a curve, a marker, a spike between the
    strokes. Measuring the backdrop rather than the finished render is the whole
    trick: casing hides the evidence, because a white halo over an orange curve
    renders as clean white while punching a visible gap through the data. Both
    halves of that are defects and this sees them as one number.

    Uniform data ink is not clutter. A label on a heatmap cell has the cell as
    its surface, so it is the contrast clause that governs there, which is the
    correct division: a flat fill is a background, a curve is not.

    *Contrast.* The text against the backdrop it actually got, at the WCAG text
    threshold (4.5:1, or 3:1 for large text) rather than the 3:1 mark threshold,
    because a glyph stem is thinner than a mark. Casing counts: a black label
    with a white halo on a dark field is read against the halo.

    Both clauses are measured over the pixels the label covers, not over the box
    that contains it. A 45-degree string reports an axis-aligned extent five
    times its own ink, and the extra area is two triangles nothing is drawn in;
    strokes laid in one of them read as ink on the label, and a dark field in one
    of them sets the contrast verdict for a string sitting on light ground. See
    `_oriented_mask`.

    Tick labels are included. They sit outside the axes on most figures and cost
    nothing to check there, and on the figures where they do not — an inset, a
    twinned frame, a label moved inside — that is exactly where they get
    crossed.
    """
    import numpy as np
    from matplotlib.colors import to_rgb, to_rgba

    items = _texts(fig, r)
    if not items:
        return True, "no text to read"
    if canvas is None:
        # Called on its own rather than through `audit`, so nobody has put the
        # figure on `MEASURE_DPI` yet and the pixel fractions below would be
        # read against whatever resolution the author set. Do it here and
        # re-enter, so the whole body runs at the one resolution and `r` is
        # remeasured against it.
        #
        # `_measuring` also pins the font list, as `audit` does. A figure
        # whose builder reported on it has a record, and reading this gate
        # under the caller's font list instead would put the two routes on two
        # different faces: measured on `gallery-density` under
        # matplotlib 3.8.4, ax0's ink fraction came back 0.07 through `audit`
        # and 0.08 here.
        with _measuring(fig):
            r, canvas = _renderer(fig)
            return check_text_readability(fig, r, canvas, scale, placed_frac,
                                          venue)

    # Hiding text changes what constrained_layout has to fit, so the second
    # render would come back with every artist in a slightly different place and
    # the backdrop would not line up with the boxes measured against the first.
    # Pin the layout for the duration; the engine is put back before returning.
    engine = fig.get_layout_engine()
    fig.set_layout_engine("none")
    visible = [t.get_visible() for t, _ in items]
    try:
        for t, _ in items:
            t.set_visible(False)
        canvas.draw()
        backdrop = np.asarray(
            canvas.buffer_rgba())[:, :, :3].astype(np.int16).copy()
    finally:
        for (t, _), v in zip(items, visible):
            t.set_visible(v)
        canvas.draw()
        if engine is not None:
            fig.set_layout_engine(engine)

    if scale is None:
        scale = page_scale(fig, placed_frac, venue)
    H, W = backdrop.shape[:2]
    furniture = _furniture(fig)
    # Ticks that exist on the axes but never reach the page — a hidden axes, a
    # location outside the view, or a schematic that draws no axes but still
    # carries the tick Text objects matplotlib made for it. `check_clipping`
    # and `check_type_size` skip the same set.
    ghosts = _ghost_ticks(fig)
    radial = _polar_radial_ticks(fig)
    cluttered, faint, checked, unjudged = [], [], 0, 0

    for t, bb in items:
        if id(t) in ghosts:
            continue
        if id(t) in radial:
            unjudged += 1
            continue
        xa, xb = max(int(bb.x0) - 1, 0), min(int(bb.x1) + 2, W)
        ya, yb = max(int(bb.y0) - 1, 0), min(int(bb.y1) + 2, H)
        # Agg's origin is top-left, the figure's is bottom-left
        block = backdrop[slice(H - yb, H - ya), slice(xa, xb)]
        # An oblique label covers a band across that block and nothing in the
        # two triangles either side of it. At 45 degrees those triangles are
        # four fifths of what was sliced, and strokes laid in one of them were
        # reported as ink on the label. Upright labels get no mask: `_corners`
        # hands back the axis-aligned box for them, so a mask would only shave
        # off the 1px ring the slice adds, and that is a number nobody measured.
        angle = float(t.get_rotation()) % 180.0
        mask = (None if angle in (0.0, 90.0)
                else _oriented_mask(_corners(t, bb, r), xa, yb,
                                    block.shape[:2]))
        # Below this the fractions are counting antialiasing, not measuring.
        covered = block.size // 3 if mask is None else int(mask.sum())
        if covered < TEXT_FOOTPRINT_MIN_PX:
            continue
        checked += 1

        rgba = to_rgba(t.get_color(), t.get_alpha())
        fg, alpha = np.array(rgba[:3]) * 255.0, float(rgba[3])
        halo_color, halo_pt = _halo(t)
        # The foreground may be any colour spec, an array included, so the
        # test is for presence and not truthiness. A stroke under the width a
        # gridline needs to print is not on the page to read against.
        cased = (halo_color is not None
                 and not _below_floor(halo_pt * scale, FURNITURE_FLOOR_PT))
        name = str(t.get_text())[:22]

        frac = _foreign_ink(block, furniture, TEXT_BLEND_TOL, mask)
        if frac > TEXT_CLUTTER_MAX:
            cluttered.append(
                f"{name!r} sits on data ink over {frac:.0%} of its box"
                + (" — the casing hides it by erasing the data underneath"
                   if cased else " and wears no casing"))

        pt = t.get_fontsize() * scale
        bold = _is_bold(t)
        floor = (TEXT_CONTRAST_MIN_LARGE
                 if pt >= LARGE_TEXT_PT or (pt >= LARGE_TEXT_BOLD_PT and bold)
                 else TEXT_CONTRAST_MIN)
        if cased:
            # Casing replaces the backdrop under the strokes, so that is what
            # the reader reads against, laid over it at the opacity Agg draws
            # it with.
            ground = _over(np.array(to_rgb(halo_color)) * 255.0,
                           _halo_alpha(t, halo_color), block)
            _, ratio = _worst_backdrop(ground, fg, TEXT_BACKDROP_MIN_SHARE,
                                       mask, alpha)
        else:
            _, ratio = _worst_backdrop(block, fg, TEXT_BACKDROP_MIN_SHARE,
                                       mask, alpha)
        if ratio < floor:
            # Floored, so 4.48 cannot print as the 4.5 it misses.
            faint.append(f"{name!r} at {_round_down(ratio):.1f}:1 on its backdrop "
                         f"(text needs {floor}:1)")

    skipped = (f"; {unjudged} polar radial labels not judged (matplotlib "
               "places them on the data and offers nowhere else to put them)"
               if unjudged else "")
    if not checked:
        return True, "no text large enough to measure" + skipped
    bad = cluttered + faint
    if not bad:
        return True, (f"{checked} strings read clean against their backdrop"
                      + skipped)
    return False, ("; ".join(bad[:3])
                   + "  [FIX] move the label to clear ground; casing rescues a "
                     "gridline, not a curve")


def _contrast_255(rgb_a: Sequence[float], rgb_b: Sequence[float]) -> float:
    """WCAG contrast for two 0-255 RGB triples.

    Duplicated from `check_palette.contrast` rather than imported: this file
    already treats that import as optional (`check_series_color` degrades to a
    note when it is missing), and a legibility gate that silently stops running
    when a sibling file is absent is the kind of decoration this repo exists to
    argue against.
    """
    def lin(c: float) -> float:
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    lums = []
    for rgb in (rgb_a, rgb_b):
        r, g, b = (lin(float(v)) for v in rgb)
        lums.append(0.2126 * r + 0.7152 * g + 0.0722 * b)
    hi, lo = max(lums), min(lums)
    return (hi + 0.05) / (lo + 0.05)


def _contrast_field_255(fg: Sequence[float], pixels: np.ndarray) -> np.ndarray:
    """`_contrast_255(fg, p)` for every row of an (N, 3) block, as an (N,).

    The same arithmetic vectorised, not a second definition of it. It exists
    because `_worst_backdrop` needs the whole distribution of contrasts across
    a label's box rather than one number, and calling the scalar helper per
    pixel on a 30x600 box is 18,000 Python-level exponentiations.
    `test_contrast_field_agrees_with_the_scalar_helper` walks a spread of
    colours through both, so the two cannot drift.
    """
    import numpy as np

    def lum(rgb: np.ndarray) -> np.ndarray:
        c = np.asarray(rgb, dtype=float) / 255.0
        lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        return lin @ np.array([0.2126, 0.7152, 0.0722])

    # `fg` may be one colour or one per pixel: `_worst_backdrop` composites
    # translucent text over each backdrop pixel before measuring it.
    back, front = lum(pixels), lum(fg)
    hi, lo = np.maximum(back, front), np.minimum(back, front)
    return (hi + 0.05) / (lo + 0.05)


def _baked_alphas(a: Any) -> list[float]:
    """The alpha levels an artist's own colours carry.

    `get_alpha()` is `None` whenever opacity was written into an RGBA colour
    rather than passed as a keyword, and the two draw the same pixels:
    `plot(color=(0.1, 0.2, 0.7, 0.4))` and `plot(color="#1a33b3", alpha=0.4)`
    are the same line. Reading `None` as 1.0 meant six translucent lines
    reported `alpha levels [1.0]` and passed, while the identical figure
    written with `alpha=` failed.

    A fully transparent colour contributes nothing: `facecolor="none"` on an
    unfilled patch is the artist saying it does not draw that part, which is
    not a level the reader has to resolve. Every unfilled rectangle in the
    corpus would otherwise have added an alpha of 0.
    """
    from matplotlib.colors import to_rgba_array

    out: list[float] = []
    for name in ("get_facecolor", "get_edgecolor", "get_color"):
        getter = getattr(a, name, None)
        if getter is None:
            continue
        try:
            rgba = to_rgba_array(getter())
        except (ValueError, TypeError):
            # An artist whose colour cannot be read is not a verdict about the
            # figure. `_rows` would turn the raise into a hard `False`.
            continue
        out.extend(float(v) for v in rgba[:, 3] if v > 0.0)
    return out


def _artist_rgb(a: Any) -> tuple[float, float, float] | None:
    """One representative RGB for an artist, ignoring its alpha.

    Only ever used to group artists into colour families, so which of several
    colours an artist carries is not important as long as the choice is
    consistent: the four bands of a fan chart are drawn in one colour and have
    to land in one group.
    """
    from matplotlib.colors import to_rgba_array

    for name in ("get_facecolor", "get_edgecolor", "get_color"):
        getter = getattr(a, name, None)
        if getter is None:
            continue
        try:
            rgba = to_rgba_array(getter())
        except (ValueError, TypeError):
            continue
        for row in rgba:
            if row[3] > 0.0:
                return (round(float(row[0]), 3), round(float(row[1]), 3),
                        round(float(row[2]), 3))
    return None


def check_contrast_stack(fig: Figure) -> tuple[bool | str, str]:
    """A figure where nothing is at full opacity has no focal point, and a long
    tail of alpha values reads as haze rather than hierarchy.

    Neither half fires on the two forms where alpha is doing real work rather
    than decorating.

    **A graded run of one colour is one decision, not one per band.** An alpha
    array on a single artist counts once, because "a continuous encoding is a
    single decision", and a fan chart is that same encoding spelled across
    separate artists. So non-opaque alphas on artists sharing a colour collapse
    to one level once there are `ALPHA_RAMP_MIN_STEPS` of them. Counted per
    band, `ALPHA_LEVELS_MAX` of 3, less the opaque median line the row itself
    demands, would allow a fan chart two bands.
    Artists of different colours never collapse, so five series at five alphas
    still reads as five decisions, which is the case this half is for.

    **A single alpha is not a stack.** "Nothing is opaque, so the figure has no
    focal point" presupposes something to focus on among alternatives. A
    density scatter drawn wholly at `alpha=0.3` asserts no hierarchy and has no
    ranking to top out, and raising the artist that carries the point to
    alpha 1 destroys the encoding it is aimed at. The opacity test
    applies only where there is more than one level, which is where an author
    has built a hierarchy and left it headless. Two levels with nothing opaque
    still fail.

    **Whether a pale figure is visible at all is `check_ink`'s question, not
    this one, and it is measured off pixels rather than guessed from alpha.**
    Measured: a 3000-point scatter at `alpha=0.01` still lays 12% ink across
    the panel and is perfectly readable as a density field, while three lines
    at `alpha=0.02` reach 1% and `Ink coverage` warns. Alpha alone cannot tell
    those apart and the render can.

    A contrast floor is the wrong tool. Compositing each artist over its panel
    and requiring WCAG's 3:1 asks whether a mark can be seen, and this row asks
    whether one mark leads the others. A figure can pass either and fail the
    other. `check_mark_contrast` asks the first question, under
    `strict_accessibility`.
    """
    import numpy as np

    alphas: list[float] = []
    members: dict[Any, list[int]] = {}    # indices into `alphas`, per family
    ranked = False
    from matplotlib.collections import Collection, PathCollection
    from matplotlib.patches import Patch
    for ax in _all_axes(fig):
        for a in list(ax.collections) + list(ax.lines) + _drawn_patches(ax):
            if not a.get_visible():
                continue
            before = len(alphas)
            al = a.get_alpha()
            # An unset alpha does not mean opaque; it means opacity was not
            # passed as a keyword, and it may still be baked into the colour.
            # Read the colours, and fall back to 1.0 only when they say
            # nothing, which is what an artist drawn in a plain named colour
            # does.
            if al is None:
                baked = _baked_alphas(a)
                if baked:
                    alphas.extend(round(v, 2) for v in baked)
                else:
                    alphas.append(1.0)
            elif np.ndim(al) == 0:
                alphas.append(round(float(al), 2))
            else:
                # matplotlib has taken a per-point alpha array since 3.4, so
                # `al` may be an array, and `float()` raises on one.
                #
                # A ramp across one artist is ONE level, not one per value: the
                # question this row asks is how many separate alpha decisions
                # the reader has to resolve, and a continuous encoding is a
                # single decision. Counting each value would make an ordinary
                # `pcolormesh` report sixteen levels of haze.
                #
                # Opacity is the exception and is read per value, because
                # "is anything solid" is a fact about pixels rather than about
                # how many choices were made.
                values = np.atleast_1d(al).ravel()
                if values.size:
                    solid_here = float(values.max())
                    alphas.append(round(solid_here if solid_here >= OPAQUE_ALPHA_MIN
                                        else float(values.min()), 2))
                    if float(values.min()) != solid_here:
                        ranked = True       # the ramp itself is the hierarchy
            # Only filled regions are grouped, overlapping or not. A run of
            # fills in one colour is one opacity encoding, whether it is a fan
            # chart or bars graded by alpha, and matplotlib spells the same
            # bars as one `PatchCollection` with an alpha per face, which counts
            # once; grouping is what gives every spelling one verdict
            # (`test_contrast_stack_reads_every_spelling_of_graded_fills_alike`).
            # A run of LINES in one colour is several series told apart by
            # opacity, which is the haze this row exists to catch, and
            # `test_contrast_stack_counts_alpha_levels_inside_an_inset` pins
            # exactly that at six lines of one colour. A scatter is marks, so
            # it is not grouped either. `fill_between` and `stackplot` are
            # filled collections; `fill`, `axvspan` and `bar` add filled
            # patches. A patch with `facecolor="none"` is an outline (`_fills`).
            filled = (isinstance(a, (Collection, Patch))
                      and not isinstance(a, PathCollection) and _fills(a))
            if filled:
                key = _artist_rgb(a)
                if key is not None:
                    members.setdefault(key, []).extend(
                        i for i in range(before, len(alphas))
                        if alphas[i] < OPAQUE_ALPHA_MIN)
    if not alphas:
        return True, "no data artists"

    solid = any(x >= OPAQUE_ALPHA_MIN for x in alphas)
    families = {key: {alphas[i] for i in run} for key, run in members.items()}
    # A graded run of one colour is one decision. Drop every member of such a
    # run and put back a single representative, so the run costs one slot
    # rather than one per band. Opacity is read off the raw values above,
    # because whether anything is solid is a fact about pixels. The run's own
    # entries are dropped, not its values: a line at a value some graded bar
    # also has is still a level of its own.
    graded = {i for key, run in families.items()
              if len(run) >= ALPHA_RAMP_MIN_STEPS for i in members[key]}
    if graded:
        ranked = True
    kept = {v for i, v in enumerate(alphas) if i not in graded}
    for run in families.values():
        if len(run) >= ALPHA_RAMP_MIN_STEPS:
            kept.add(max(run))
    levels = sorted(kept)

    # A flat alpha is not a stack: one level and no ramp anywhere means no
    # hierarchy is being asserted, so there is nothing to leave headless.
    # `ranked` is what keeps this narrow. A per-point alpha array also lands at
    # one level, and there the ramp IS the hierarchy, so nothing opaque really
    # is a defect. Whether a pale figure is visible at all is `check_ink`'s
    # question, and it reads pixels rather than alphas.
    if len(levels) == 1 and not solid and not ranked:
        return True, f"alpha levels {levels} (one flat level, so no stack to rank)"

    note = ""
    ok = len(levels) <= ALPHA_LEVELS_MAX and solid
    if not solid:
        note = ("  [FIX] raise the artist that carries the point to alpha 1"
                "  [WHY] nothing is opaque, so the figure has no focal point")
    elif len(levels) > ALPHA_LEVELS_MAX:
        note = f"  [FIX] {len(levels)} levels reads as haze; keep to {ALPHA_LEVELS_MAX}"
    return ok, f"alpha levels {levels}{note}"


def scatter_diameter_pt(size: float | np.ndarray) -> float | np.ndarray:
    """The diameter in points that `scatter(s=size)` actually draws.

    matplotlib documents `s` as "the marker size in points**2", which reads as
    an area and is not one. The unit marker path for 'o' is a circle of radius
    0.5, and scatter scales it by `sqrt(s)`: the drawn diameter is `sqrt(s)`
    points and the drawn area is `pi * s / 4`, a factor 4/pi below the nominal
    number.

    Measured rather than inferred. At 200 dpi, `scatter(s=100)` and
    `plot(markersize=10)` each lay down 741 pixels of ink, which is what makes
    `markersize` and `sqrt(s)` the same quantity and `s` an area only up to
    that constant. `test_scatter_size_is_a_squared_diameter` pins it against
    matplotlib rather than against this docstring.

    Args:
        size: The value passed to `scatter(s=)`. A float or a numpy array.

    Returns:
        The drawn diameter in points, `sqrt(size)`, in the same shape as
        `size` was given.

    Public because both `check_mark_ratio` and `check_overplotting` decide on
    it.
    """
    return size ** 0.5


def marker_extent_pt(line: Any, dpi: float,
                     stroked: bool = True) -> tuple[float, float]:
    """The width and height in points that a `plot` marker actually draws.

    `markersize` is a diameter in points, which is the honest half of the
    story and the half that made `scatter_diameter_pt` necessary on the other
    side. The rest is that matplotlib does not draw every marker at that
    diameter:

    - `","` ignores `markersize` outright. `lines.py` special-cases it and
      skips the scale, so the mark is one device pixel however large the
      number is: measured here at ms 1, 3, 6, 12 and 24, every one laid down
      exactly 1 pixel of ink.
    - `"."` carries a `scale(0.5)` in its own transform, so it draws at half
      the diameter asked for; `ms=6` and `"o"` at `ms=3` each put down 101
      pixels.
    - `"|"` and `"_"` are one segment. Their path has zero extent across the
      stroke, so what they draw across it is `markeredgewidth` and nothing
      else - 2px wide against 10px tall at ms 5, mew 1.

    So the extent is the marker's own unit path, transformed the way the
    marker will transform it, scaled by `markersize`. Checked against the
    render for `o . s ^ D * | _ ,` across two sizes; every prediction landed
    within a pixel of the drawn bounding box.

    The edge stroke is counted, and where it lands is measured rather than
    assumed. A stroke is centred on the path, so it puts half its width
    outside the outline on each side and widens the bounding box by one full
    `markeredgewidth`; but marker strokes are butt-capped, so it does not
    reach past the *ends* of an open path. Rendered at 600 dpi, ink minus path:

    ```text
    "o"  mew 1  +1.12 across  +1.12 down     "|"  mew 1  +1.20 across  +0.04 down
    "o"  mew 2  +2.08 across  +2.08 down     "|"  mew 2  +2.04 across  +0.16 down
    ```

    `_stroke_growth` reads that off the path with the marker's own join and cap.
    A disc and a square grow by the full stroke on both axes, a bar marker
    across the stroke only. `"^"` and `"D"` have mitred corners that reach
    further, and `"*"`, `"x"` and `"+"` grow by less.

    Counting it is what makes this agree with the render rather than with
    `scatter_diameter_pt`. The two were once left to under-report together on
    the theory that a row reading the two spellings differently is a defect,
    but that symmetry is a property of two rcParams and not of the two APIs:
    under bare matplotlib defaults `lines.markeredgewidth` and
    `patch.linewidth` are both 1.0 and one 4pt mark draws 5.16pt either way,
    while under this project's own `figure.mplstyle` they are 0.0 and 0.7 and
    the same mark draws 4.20pt from `plot` against 4.92pt from `scatter`.
    Leaving the stroke out bought agreement in the case that already agreed
    and manufactured it in the case that does not. `check_overplotting` states
    what the corpus paid for the change, which was nothing.

    An edge that is not drawn adds nothing: a zero width, or an edge colour
    that is transparent or `"none"`, is the artist declining to stroke rather
    than a stroke of no consequence.

    Args:
        line: A `Line2D`.
        dpi: The resolution the figure will be measured at, needed only for
            `","`, whose size is a device pixel rather than a length.
        stroked: Count the edge stroke. `check_mark_ratio` passes False,
            because its `scatter` side reads `s` alone.

    Returns:
        `(width_pt, height_pt)` of the drawn mark's bounding box.
    """
    from matplotlib.markers import MarkerStyle

    marker = line.get_marker()
    if _str_equal(marker, ","):
        one_pixel = 72.0 / dpi
        return one_pixel, one_pixel
    style = MarkerStyle(marker)
    path = style.get_path().transformed(
        style.get_transform().scale(float(line.get_markersize())))
    box = path.get_extents()
    stroke = marker_stroke_pt(line) if stroked else 0.0
    dx, dy = _stroke_growth(path, stroke, style.get_joinstyle(),
                            style.get_capstyle())
    return float(box.width) + dx, float(box.height) + dy


def _stroke_growth(path: Any, stroke: float, join: str | None = None,
                   cap: str | None = None) -> tuple[float, float]:
    """How much wider and taller a path's box gets once `stroke` is drawn on it.

    `path` and `stroke` share one unit. `join` and `cap` are matplotlib's
    styles; None is what a `Collection` draws with, round joins and butt caps.
    A miter longer than Agg's limit of 4 half-widths is drawn as a bevel.
    """
    import numpy as np
    from matplotlib.transforms import Affine2D

    if stroke <= 0.0:
        return 0.0, 0.0
    join = getattr(join, "value", join) or "round"
    cap = getattr(cap, "value", cap) or "butt"
    half, fine = stroke / 2.0, 100.0       # `to_polygons` flattens for pixels
    bare, inked = [], []
    for poly in path.to_polygons(Affine2D().scale(fine), closed_only=False):
        p = np.asarray(poly, dtype=float) / fine
        p = p[np.r_[True, np.hypot(*np.diff(p, axis=0).T) > 1e-9]]
        if len(p) < 2:
            continue
        closed = len(p) > 2 and np.allclose(p[0], p[-1])
        step = np.diff(p, axis=0)
        along = step / np.hypot(*step.T)[:, None]
        out = np.c_[-along[:, 1], along[:, 0]] * half
        bare.append(p)
        inked += [p[:-1] + out, p[:-1] - out, p[1:] + out, p[1:] - out]
        corner = p[:-1] if closed else p[1:-1]
        before = np.roll(along, 1, axis=0) if closed else along[:-1]
        after = along if closed else along[1:]
        disc = np.array([[half, 0], [-half, 0], [0, half], [0, -half]])
        if join == "round":
            inked += [corner + d for d in disc]
        elif join == "miter":
            # The tip lies off the outside of the turn, along the bisector.
            shared = 1.0 + (before * after).sum(axis=1)
            sharp = np.sqrt(2.0 / np.maximum(shared, 1e-12)) <= 4.0
            tip = (before - after)[sharp] * half
            turn = np.abs(before[:, 0] * after[:, 1]
                          - before[:, 1] * after[:, 0])[sharp]
            bent = turn > 1e-9
            inked.append(corner[sharp][bent] + tip[bent] / turn[bent, None])
        if not closed and cap == "round":
            inked += [end + disc for end in (p[0], p[-1])]
        elif not closed and cap == "projecting":
            inked += [np.array([p[0] - along[0] * half + s * out[0],
                                p[-1] + along[-1] * half + s * out[-1]])
                      for s in (1, -1)]
    if not bare:
        return 0.0, 0.0
    grown = np.ptp(np.vstack(inked), axis=0) - np.ptp(np.vstack(bare), axis=0)
    return float(grown[0]), float(grown[1])


def _scatter_box_pt(coll: Any, path: Any, diameter: np.ndarray) -> np.ndarray:
    """The width and height in points a scatter draws `path` at, one row per
    `diameter`, edge stroke included.

    The growth is measured once per 0.1pt of diameter. It depends on the size
    only where the stroke is wide against the mark, as on a small `"+"`.
    """
    import numpy as np
    from matplotlib.transforms import Affine2D

    if not len(path.vertices):
        return np.repeat(diameter[:, None], 2, axis=1)
    stroke = collection_stroke_pt(coll)
    box = path.get_extents()
    steps, which = np.unique(np.round(diameter, 1), return_inverse=True)
    grown = np.array([
        _stroke_growth(path.transformed(Affine2D().scale(float(d))), stroke,
                       coll.get_joinstyle(), coll.get_capstyle())
        for d in steps])
    return diameter[:, None] * [box.width, box.height] + grown[which.ravel()]


def marker_stroke_pt(line: Any) -> float:
    """The stroke `line` actually lays down around each marker, in points.

    Zero when the edge is not drawn at all, which `figure.mplstyle` is the
    reason to care about: it ships `lines.markeredgewidth: 0.0`, so every
    `plot` marker in this project's own gallery is unstroked and any widening
    read off the width alone would be measuring ink that is not on the page.

    `get_markeredgecolor` resolves `"auto"` to a real colour itself, so the
    only strings that reach `to_rgba` here are ones it understands, `"none"`
    among them at alpha 0.

    Args:
        line: A `Line2D`.

    Returns:
        `markeredgewidth` in points, or 0.0 if nothing is stroked.
    """
    from matplotlib.colors import to_rgba

    width = float(line.get_markeredgewidth())
    if width <= 0.0:
        return 0.0
    try:
        if to_rgba(line.get_markeredgecolor())[3] <= 0.0:
            return 0.0
    except (ValueError, TypeError):        # an exotic colour spec; it draws
        return width
    return width


def collection_stroke_pt(coll: Any) -> float:
    """The stroke a scatter actually lays down around each mark, in points.

    The `scatter` half of `marker_stroke_pt`, and the reason it is a separate
    function is that a `Collection` says "nothing is stroked" a third way that
    a `Line2D` has no equivalent of. `edgecolors="none"` leaves
    `get_edgecolors()` an empty `(0, 4)` array while `get_linewidths()` keeps
    reporting the `patch.linewidth` default, so a width read on its own is a
    width for a stroke that never happens.

    That case is not hypothetical. `gallery-parity` is spelled exactly this
    way, and taking its reported 0.70pt as drawn moves it from 48.8% contact
    to 58.3% and past `OVERPLOT_THRESHOLD` - a hard false positive, on the one
    corpus figure the question reaches at all, off ink the render does not
    contain.

    Args:
        coll: A `Collection`, normally the `PathCollection` from `scatter`.

    Returns:
        The drawn stroke width in points, or 0.0 if nothing is stroked.
    """
    import numpy as np

    edges = np.asarray(coll.get_edgecolors(), dtype=float)
    if edges.size == 0:                          # edgecolors="none"
        return 0.0
    if edges.ndim == 2 and edges[:, 3].max() <= 0.0:
        return 0.0
    widths = np.asarray(coll.get_linewidths(), dtype=float)
    if widths.size == 0:
        return 0.0
    return max(float(widths.max()), 0.0)


def _str_equal(value: Any, text: str) -> bool:
    """`value == text` for a marker, without numpy broadcasting the compare.

    A marker may be an int, a string, a path or a tuple, and `np.equal` on an
    array-valued one returns an array rather than a bool. matplotlib has
    `cbook._str_equal` for exactly this; it is private, so this is the same
    two lines rather than an import that can move.
    """
    return isinstance(value, str) and value == text


def _no_marker(marker: Any) -> bool:
    """Whether a `Line2D` marker draws nothing. A marker may be an ndarray of
    vertices, which `in ("", "None")` compares elementwise and raises on."""
    return marker is None or (isinstance(marker, str)
                              and marker.strip().lower() in ("", "none"))


def _marker_path_extent(coll: Any) -> float:
    """The long side of a scatter's marker path, in units of `sqrt(s)`.

    `scatter` keeps the marker path already through `MarkerStyle.get_transform`,
    so `"."` carries its half scale here as it does for `plot`. `"o"` is 1.0.
    A collection with no single marker path counts as 1.0, as before.
    """
    from matplotlib.collections import PathCollection
    paths = coll.get_paths() if isinstance(coll, PathCollection) else []
    if len(paths) != 1 or not len(paths[0].vertices):
        return 1.0
    box = paths[0].get_extents()
    if not (box.width or box.height):
        return 1.0
    return float(max(box.width, box.height))


@_measured
def check_mark_ratio(fig: Figure) -> tuple[bool | str, str]:
    """One mark far larger than the rest stops reading as a mark and starts
    reading as an ornament stuck on top of the plot.

    Reads scatter sizes and line markers, both converted to the area of the
    disc actually drawn. Bars and other patches are deliberately NOT counted: a
    bar thirty times another bar is the encoding working, not a defect.

    **The bar exemption is about the channel, not about whether size carries a
    value.** A size-encoded scatter is not exempt. Cleveland and McGill ranked the elementary
    perceptual tasks and put position and length near the top and area near the
    bottom; `references/choosing-a-form.md` states it and cites them. A bar
    thirty times another bar is read as thirty because length is judged well. A
    mark thirty times another mark is not read as thirty by anybody, whether or
    not the author meant it as the encoding. A bubble chart is precisely the
    case where the reader is asked to decode a number off the weak channel, so
    it is the last figure that should be exempt.

    What the size distribution does change is the *advice*. When the largest
    mark exceeds the next largest by `MARK_ORNAMENT_GAP` it is one ornament
    stuck on top of a plot, and capping the size range is the fix. When the
    sizes are graded the figure is encoding something, and clipping the array
    silently flattens the values it encodes: measured on a 60-mark bubble
    chart, capping the size range collapsed 52 of the 60 onto one size, drew every value from 5.8 to 39.9 identically, and
    turned the row green. There the fix is the form, not the numbers.

    Both operands go through one conversion because the two APIs take different
    quantities and neither is an area. `markersize` is a diameter in points.
    `scatter(s=...)` is a *squared* diameter, not the area its own
    documentation calls it - see `scatter_diameter_pt`. Converting one side and
    not the other leaves a standing 4/pi = 1.27x error on any figure mixing
    `scatter` with `plot(marker=...)`, which is enough against a 5.0 threshold
    to fail a legal figure at a true 3.9x and pass a bad one at 6.4x.
    """
    worst = None
    for ax in _all_axes(fig):
        sizes: list[float] = []
        for c in ax.collections:
            if not c.get_visible():
                continue
            s: Any = getattr(c, "get_sizes", lambda: [])()
            unit = _marker_path_extent(c)
            sizes.extend(
                math.pi * (unit * scatter_diameter_pt(float(v)) / 2.0) ** 2
                for v in s if v > 0)
        for ln in ax.lines:
            if not ln.get_visible() or _no_marker(ln.get_marker()):
                continue
            if float(ln.get_markersize()) <= 0:
                continue
            # The drawn path, as `check_overplotting` reads it: `"."` draws
            # at half its markersize and `","` at one pixel. The long side is
            # the diameter, so a `"|"` counts as long as it is. Unstroked, to
            # match the `scatter` side above.
            d = float(max(marker_extent_pt(ln, fig.dpi, stroked=False)))
            if d > 0:
                sizes.append(math.pi * (d / 2.0) ** 2)
        if len(sizes) < 2:
            continue
        sizes.sort()
        ratio = sizes[-1] / sizes[0]
        if worst is None or ratio > worst[0]:
            worst = (ratio, sizes[0], sizes[-1], sizes[-1] / sizes[-2])
    if worst is None:
        return True, NOTHING_TO_CHECK + "fewer than two mark sizes"
    ratio, lo, hi, gap = worst
    # Relative slack: clipping at `5 * min` gives a ratio a few ulp over 5.
    ok = ratio <= MARK_RATIO_MAX * (1 + 1e-6)
    if ok:
        fix = ""
    elif gap > MARK_ORNAMENT_GAP:
        fix = f"  [FIX] cap at {MARK_RATIO_MAX}x"
    else:
        fix = ("  [FIX] the fix is the form, not the sizes - these are graded, "
               "so they are encoding something, and clipping the array flattens "
               "the values it encodes. Carry the quantity by position instead")
    # A failing ratio rounds up, so it never prints as the limit it is over.
    shown = f"{ratio if ok else _round_up(ratio):.1f}"
    return (ok,
            f"largest/smallest mark area {shown}x  "
            f"(drawn area {lo:.0f} to {hi:.0f} pt^2)" + fix)


def _radius_octaves(radius_px: np.ndarray) -> list[np.ndarray]:
    """The marks grouped so that radii inside a group vary by under 2x.

    Keyed on `floor(log2(r))`, which is the octave the radius sits in. What the
    grouping buys is a tight bound: for two groups the largest possible `r_i +
    r_j` is `r_maxA + r_maxB`, so a range query at that radius is a superset of
    the touching pairs between them and is not inflated by the largest mark in
    the whole scatter. A count of groups is `log2(r_max / r_min)`, single digits
    for any figure anybody draws.

    A zero-radius mark takes a group of its own. It draws nothing, but it can
    still be contacted -- `d < 0 + r_j` -- so it cannot be dropped, and
    `log2(0)` is not an octave.
    """
    import numpy as np
    positive = radius_px > 0
    key = np.floor(np.log2(np.where(positive, radius_px, 1.0))).astype(np.int64)
    key = np.where(positive, key, np.iinfo(np.int64).min)
    return [np.flatnonzero(key == k) for k in np.unique(key)]


def _ragged_ranges(start: np.ndarray, count: np.ndarray) -> np.ndarray:
    """`concatenate([arange(s, s + c) for s, c in zip(start, count)])`, vectorised.

    One range per (mark, neighbouring cell) pair, holding that cell's members.
    Building them a range at a time is the Python loop over marks that the grid
    exists to avoid, so they are built as one cumulative sum instead: ones
    everywhere, and at each range's first slot the jump from where the previous
    range ended to where this one starts.
    """
    import numpy as np
    keep = count > 0
    start, count = start[keep], count[keep]
    total = int(count.sum())
    if total == 0:
        return np.empty(0, dtype=np.int64)
    out = np.ones(total, dtype=np.int64)
    out[0] = start[0]
    out[np.cumsum(count)[:-1]] = start[1:] - (start[:-1] + count[:-1]) + 1
    return np.cumsum(out)


# Candidate pairs held at once. The comparison keeps a few float64 arrays this
# long, so the cap is what bounds the fallback's memory no matter how the marks
# are piled up: 4M pairs is about 100MB of working set.
GRID_PAIR_CAP = 1 << 22


def _grid_contacts(xy: np.ndarray, radius_px: np.ndarray, src: np.ndarray,
                   dst: np.ndarray, reach: float, hit: np.ndarray) -> None:
    """Set `hit[i]` for every `src` mark whose disc meets some `dst` mark's.

    A uniform grid of cell width `reach`, which bounds `r_i + r_j` across these
    two groups. Two marks closer than the width sit at most one cell apart on
    each axis, so a mark is compared against the 3x3 block around its own cell
    and against nothing else, and the pairs that block misses are pairs that
    were already too far apart to touch.

    The width is the pair of groups' bound rather than the whole scatter's for
    the reason `_radius_octaves` exists: an oversized mark widens only the
    blocks it is itself an end of, and it is one mark. Widening every block
    instead is what cost 62 million candidate pairs in the note above.

    This is the scipy-free path, and it has to stay near-linear rather than
    merely correct. The dense distance matrix it replaced was both: exact, and
    226GB on `gallery.orbit`'s 168000 marks, which is a figure the CI leg that
    installs matplotlib and nothing else audits on every run.
    """
    import numpy as np
    if len(src) == 0 or len(dst) == 0 or not np.isfinite(reach) or reach <= 0.0:
        return

    pts = np.concatenate([xy[src], xy[dst]])
    origin = pts.min(axis=0)
    # +1 so every index is positive, and a span two wider than the tallest
    # column so that a neighbour one cell above or below cannot carry the key
    # of a cell in the next column along.
    grid = np.floor((pts - origin) / reach).astype(np.int64) + 1
    span = int(grid[:, 1].max()) + 2
    src_grid, dst_grid = grid[:len(src)], grid[len(src):]

    key = dst_grid[:, 0] * span + dst_grid[:, 1]
    order = np.argsort(key, kind="stable")
    cells, first, size = np.unique(key[order], return_index=True,
                                   return_counts=True)

    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            want = (src_grid[:, 0] + dx) * span + (src_grid[:, 1] + dy)
            at = np.minimum(np.searchsorted(cells, want), len(cells) - 1)
            found = cells[at] == want
            count = np.where(found, size[at], 0)
            if not count.any():
                continue
            start = np.where(found, first[at], 0)

            # Walk the block in slices of `GRID_PAIR_CAP` candidates. A single
            # cell holding more than that is still one slice, because a slice
            # never splits a mark's range in two.
            cumulative = np.cumsum(count)
            lo = 0
            while lo < len(src):
                taken = int(cumulative[lo - 1]) if lo else 0
                hi = int(np.searchsorted(cumulative, taken + GRID_PAIR_CAP,
                                         side="right"))
                hi = min(max(hi, lo + 1), len(src))
                members = dst[order[_ragged_ranges(start[lo:hi], count[lo:hi])]]
                owners = src[np.repeat(np.arange(lo, hi), count[lo:hi])]
                gap = np.hypot(xy[owners, 0] - xy[members, 0],
                               xy[owners, 1] - xy[members, 1])
                touch = ((owners != members)
                         & (gap < radius_px[owners] + radius_px[members]))
                if touch.any():
                    hit[owners[touch]] = True
                lo = hi


def _contact_fraction(xy: np.ndarray, radius_px: np.ndarray, cKDTree: Any) -> float:
    """Fraction of the marks at `xy` whose disc intersects another mark's.

    Two discs intersect when `d < r_i + r_j`, which is symmetric, so a mark is
    in contact exactly when it is one end of an intersecting pair.

    Uniform radii take the nearest-neighbour path. `r_i + r_j` is a constant
    there, so "some mark is within it" and "the nearest mark is within it" are
    the same statement, and one k=2 query answers it.

    Mixed radii are done a group at a time, over `_radius_octaves`. Against one
    group, the nearest member is asked first and tested exactly, which settles
    almost every mark; only a mark that is still unhit AND whose nearest member
    lies inside `r_i + r_maxB` can have a contact that the nearest one missed,
    and those get a ball query at that radius. Correct because `r_maxB` bounds
    every `r_j` in the group, so nothing touching is outside the ball.

    The bound is the point. Enumerating pairs at `2 * r_max` over the whole
    scatter, which is what this did, is a superset that one oversized mark
    inflates for every other mark in the figure: on 50000 uniform points at
    r=3 with a single r=40 among them it produced 62 million candidate pairs
    and a 994MB index array, and at 60000 points on a Gaussian cloud it did not
    return. Grouped, that mark is a group of one, so it costs one query against
    a one-point tree.

    `cKDTree` is passed in rather than imported so the caller decides once
    whether scipy is present; None takes the same grouping over a uniform grid
    instead of a tree, in `_grid_contacts`, for the same answer.

    A mark at a non-finite position or radius is not drawn, so it is dropped
    before either path runs and is not counted in the fraction. `cKDTree`
    refuses non-finite data outright. `scatter` hands its offsets over as a
    masked array, so masked entries are filled with NaN first.
    """
    import numpy as np
    xy = np.ma.filled(np.ma.asarray(xy, dtype=float), np.nan)
    radius_px = np.ma.filled(np.ma.asarray(radius_px, dtype=float), np.nan)
    drawn = np.isfinite(xy).all(axis=1) & np.isfinite(radius_px)
    if not drawn.all():
        xy, radius_px = xy[drawn], radius_px[drawn]
    n = len(xy)
    if not n:
        return 0.0
    r_max = float(radius_px.max())
    uniform = bool(np.ptp(radius_px) == 0.0)

    if cKDTree is None:
        hit = np.zeros(n, dtype=bool)
        groups = _radius_octaves(radius_px)
        for target in groups:
            if len(target) == 0:
                continue
            r_target = float(radius_px[target].max())
            for group in groups:
                todo = group[~hit[group]]
                if len(todo) == 0:
                    continue
                reach = float(radius_px[todo].max()) + r_target
                _grid_contacts(xy, radius_px, todo, target, reach, hit)
        return float(hit.sum()) / n

    if uniform:
        dists, _idx = cKDTree(xy).query(xy, k=2)
        if dists.ndim < 2:
            return 0.0
        return float((dists[:, 1] < 2.0 * r_max).sum()) / n

    everyone = np.arange(n)
    hit = np.zeros(n, dtype=bool)
    for group in _radius_octaves(radius_px):
        tree = cKDTree(xy[group])
        group_r_max = float(radius_px[group].max())
        # k=2 because one of the two may be the mark itself, for the marks that
        # are in this group; the self hit is dropped and the other column is
        # then the nearest OTHER member.
        want = 2 if len(group) > 1 else 1
        dist, near = tree.query(xy, k=want)
        if dist.ndim < 2:
            dist, near = dist[:, None], near[:, None]
        # scipy reports a missing neighbour as index == tree size, distance inf.
        missing = near >= len(group)
        member = group[np.where(missing, 0, near)]
        dist = np.where(missing | (member == everyone[:, None]), np.inf, dist)
        column = dist.argmin(axis=1)
        nearest_d = dist[everyone, column]
        nearest_j = member[everyone, column]
        reachable = np.isfinite(nearest_d)
        hit |= reachable & (nearest_d < radius_px + radius_px[nearest_j])

        # Everything still unhit whose nearest member is inside the group's own
        # bound: the nearest was not in contact, but a slightly further member
        # with a larger radius can be.
        for i in np.flatnonzero(~hit & reachable
                                & (nearest_d < radius_px + group_r_max)):
            for k in tree.query_ball_point(xy[i], radius_px[i] + group_r_max):
                j = group[k]
                if j == i:
                    continue
                if (math.hypot(xy[i, 0] - xy[j, 0], xy[i, 1] - xy[j, 1])
                        < radius_px[i] + radius_px[j]):
                    hit[i] = True
                    break
    return float(hit.sum()) / n


@_measured
def check_overplotting(fig: Figure) -> tuple[bool | str, str]:
    """Warn when scatter points overlap into an unreadable mass.

    For each PathCollection with offsets (a scatter), the fraction of points
    whose nearest neighbour in display pixels sits closer than the two marks'
    radii summed - which is exactly when the two discs intersect on the page.
    Above the threshold the marks merge into a blob: thin the count or switch
    to hexbin. Fill and partial alpha are not read, so transparency and hollow
    markers leave the number where it was.

    `ax.plot(x, y, "o")` draws the same cloud through a different API, and for
    seven releases this row could not see it: a marker-only `Line2D` has no
    offsets, so a figure spelled that way was answered "no scatter
    overplotting" without a tree ever being built. Lines whose marker is drawn
    with no connecting segment are now measured too, and the two spellings
    agree exactly: `plot(x, y, "o", ms=4)` and `scatter(x, y, s=16)` are the
    same 4pt disc and report the same number on the same points. A marked line
    (`"o-"`) is left alone: its marks are stops on a path the eye is already
    following along, and the path carries the ordering that touching marks
    would otherwise lose.

    The mark's size comes from `marker_extent_pt`, not from `markersize`,
    because the two are not the same number for every marker and the
    difference is not small. Taking `markersize` as the diameter put
    `gallery-orbit` - 168000 points at `marker=","`, which matplotlib draws
    one pixel wide whatever size is asked for - at a radius 17x its own, and
    reported 100% contact off it. The narrower of the two extents is the
    radius, so a bar marker is not read as a disc of its long axis: `"|"` at
    `ms=5, mew=1` is a tick two pixels across, and nineteen censoring ticks
    spread along a survival curve are not nineteen five-point discs.

    Every one of the three corpus figures this newly reaches was checked
    against the render before it was allowed to fire, by counting the
    connected components of each artist's own ink: `gallery-forms` draws 14
    marks as 7 blobs and 12 as 8, `gallery-survival` 19 ticks as 12, and
    `gallery-orbit` is the case its own comment in `examples/gallery.py`
    predicted and accepted, where the density IS the finding. The row warns
    rather than fails for that reason.

    Both sides count the edge stroked around the mark, because that stroke is
    ink and two marks whose strokes meet have met. `marker_stroke_pt` and
    `collection_stroke_pt` are the two halves, and each answers "is an edge
    drawn at all" before it answers "how wide", which is the whole difficulty:
    a `Line2D` under `figure.mplstyle` reports `markeredgewidth` 0.0, and a
    `scatter` spelled `edgecolors="none"` keeps reporting a `patch.linewidth`
    of 0.70 for a stroke it never lays down.

    What the corpus holds, every mark-drawing
    artist on all 21 figures:

    ```text
    mark-cloud artists                10
      with a stroke actually drawn     2   both gallery-survival's "|" and "_"
      verdict changes                  0
    ```

    Both of the two are bar markers, where the stroke was already the whole
    measured width, so nothing on the corpus moves. The change is a
    correctness one and its exposure is honestly near zero; the figure that
    would have moved is the one that proves the naive version wrong.

    Two marks touch when their centres are closer than the sum of their two
    radii. One radius would test whether a mark's *centre* is swallowed. Each
    radius comes from `scatter_diameter_pt`, because `s` is not an area.

    Nearest is the wrong neighbour to ask about once radii vary. Contact is
    `d < r_i + r_j`, and the `j` that minimises `d` need not be the `j` that
    maximises `r_j`, so a mark can clear its nearest neighbour and be swallowed
    whole by a larger one further off. Measured on a fixture of 60 marks - 40
    small ones in pairs 8px apart, each pair under a 120px disc centred 20px
    away - every mark is in contact and 40 of them are not visible in the render
    at all, while the 1-NN test reported 33% and the gate returned "no scatter
    overplotting".

    Where every mark is the same size, nearest *is* the right neighbour: `r_i +
    r_j` is then a constant, so some mark is within it exactly when the nearest
    one is, and the 1-NN query answers the question outright. That is the common
    case and it keeps the cheap path. Where radii differ the marks are grouped
    into radius octaves and each group is asked separately; see
    `_contact_fraction` for why the bound has to be the group's largest radius
    rather than the scatter's, and what enumerating candidate pairs at
    `2 * r_max` cost on a figure with one oversized mark in it.
    """
    import numpy as np
    try:
        from scipy.spatial import cKDTree
    except ImportError:                      # optional, see `_box_blur`
        cKDTree = None

    dpi = fig.dpi

    bad = []
    for i, ax in enumerate(_all_axes(fig)):
        for j, coll in enumerate(ax.collections):
            if not coll.get_visible():
                continue
            try:
                offsets = coll.get_offsets()
            except Exception:
                continue
            if offsets.size < 2:
                continue
            # The offsets live in whatever space the artist was placed in;
            # `transform=ax.transAxes` puts them in axes fractions.
            try:
                xy = coll.get_offset_transform().transform(offsets)
            except Exception:
                continue
            sizes: Any = getattr(coll, "get_sizes", lambda: [])()
            if len(sizes) == 0:
                continue
            sizes = np.asarray(sizes, dtype=float)
            n = len(xy)
            if n < 2:
                continue
            # A Collection cycles a short size list over its offsets, so the
            # sizes it was handed are not the sizes it drew unless the lengths
            # already match. `np.resize` tiles, which is that same cycle.
            if sizes.size != n:
                sizes = np.resize(sizes, n)
            # The narrower side, as for `plot` markers below.
            diameter = np.sqrt(sizes)
            paths = coll.get_paths()
            if len(paths) == 1:
                drawn = _scatter_box_pt(coll, paths[0], diameter).min(axis=1)
            else:
                drawn = diameter + collection_stroke_pt(coll)
            radius_px = drawn / 2.0 * dpi / 72.0

            frac = _contact_fraction(xy, radius_px, cKDTree)
            if frac > OVERPLOT_THRESHOLD:
                bad.append((i, f"col{j}", frac))

        for j, line in enumerate(ax.lines):
            if not line.get_visible():
                continue
            if _no_marker(line.get_marker()):
                continue
            # A line drawn through its marks is a path, not a cloud. Only the
            # marker-only spelling is the one `scatter` has an equivalent of.
            if str(line.get_linestyle()) not in ("", "None", "none", " "):
                continue
            # `get_xydata` is after unit conversion, so a date axis reads as
            # floats; `get_xdata` hands back the datetimes themselves.
            try:
                xy = line.get_transform().transform(
                    np.asarray(line.get_xydata(), dtype=float))
            except Exception:
                continue
            xy = xy[np.isfinite(xy).all(axis=1)]
            n = len(xy)
            if n < 2:
                continue
            width_pt, height_pt = marker_extent_pt(line, dpi)
            radius = min(width_pt, height_pt) / 2.0 * dpi / 72.0
            if radius <= 0.0:
                continue
            frac = _contact_fraction(xy, np.full(n, radius), cKDTree)
            if frac > OVERPLOT_THRESHOLD:
                bad.append((i, f"line{j}", frac))

    if not bad:
        return True, "no scatter overplotting"
    detail = "; ".join(f"ax{i}.{a} {f:.0%}" for i, a, f in bad)
    return "warn", (f"overplotting: {detail} — marks merge into blob"
                    "  [FIX] thin counts or switch to hexbin. This measures how "
                    "close the marks are, so transparency and hollow markers "
                    "do not move it")


def _largest_sharable(axes: list[Any], axis: str) -> int:
    """The most panels in `axes` that could share one `axis` axis.

    Spans are compared in the axis's own scale, so two log panels a decade
    apart are as far apart as two linear ones a span apart. A group can share
    when the union of all its limits is within `SHARE_SPAN_RATIO_MAX` of its
    narrowest span, which is what the shared axis squashes that panel by. The
    answer is the largest such group. Joining pairs instead chains: 0-1, 0-2
    and 0-4 pass pairwise and fail as one axis."""
    import numpy as np
    spans = []
    for a in axes:
        lo, hi = sorted(getattr(a, f"{axis}axis").get_transform().transform(
            np.asarray(getattr(a, f"get_{axis}lim")(), dtype=float)))
        spans.append((float(lo), float(hi)))
    best = 1 if spans else 0
    # For each panel as the group's narrowest, every window of the allowed
    # width that starts at some panel's lower limit and covers this one.
    for lo_n, hi_n in spans:
        width = hi_n - lo_n
        if width <= 0:
            continue
        reach = SHARE_SPAN_RATIO_MAX * width
        for start in {lo for lo, _ in spans if lo <= lo_n}:
            if hi_n > start + reach:
                continue
            best = max(best, sum(1 for lo, hi in spans
                                 if hi - lo >= width and lo >= start
                                 and hi <= start + reach))
    return best


def _hidden_scales(fig: Figure) -> list[str]:
    """Panels that hide their tick labels beside a panel on another scale.

    A panel with tick marks and no numbers borrows its neighbour's, so the two
    have to agree. Neighbours are read off the page: same top and bottom edge
    for y, same left and right for x. Limits agree within `SCALE_MATCH_TOL`. A
    colorbar is not a panel, including one drawn into axes of the caller's. A panel that keeps an axis title of its own, or
    shows no tick marks, is not borrowing and is left alone.
    """
    import numpy as np

    panels = [ax for ax in fig.axes
              if ax.get_visible() and ax.axison and ax.name == "rectilinear"
              and ax.get_label() != "<colorbar>"
              and getattr(ax, "_colorbar", None) is None]
    out = []
    for axis, across, along in (("y", ("y0", "y1"), ("x0", "x1")),
                                ("x", ("x0", "x1"), ("y0", "y1"))):
        read = []
        for ax in panels:
            this = getattr(ax, f"{axis}axis")
            lo, hi = getattr(ax, f"get_{axis}lim")()
            ticks = [t for t, at in zip(this.get_major_ticks(),
                                        this.get_majorticklocs())
                     if min(lo, hi) <= at <= max(lo, hi)]
            named = this.get_visible() and any(
                label.get_visible() and label.get_text().strip()
                for t in ticks for label in (t.label1, t.label2))
            marked = this.get_visible() and any(
                line.get_visible() and line.get_markersize() > 0
                for t in ticks for line in (t.tick1line, t.tick2line))
            read.append((ax, ax.get_position(), named, marked,
                         getattr(ax, f"get_{axis}label")().strip(),
                         getattr(ax, f"get_{axis}scale")(),
                         this.get_transform().transform(
                             np.array([lo, hi], dtype=float))))
        for ax, box, named, marked, title, scale, lims in read:
            if named or not marked:
                continue
            beside = [
                (other, scale == s and abs(lims - v).max()
                 <= SCALE_MATCH_TOL * abs(np.ptp(v)))
                for other, b, n, _, name, s, v in read
                if n and other is not ax and title in ("", name)
                and all(abs(getattr(box, e) - getattr(b, e)) <= FRAME_TOL
                        for e in across)
                and (getattr(box, along[0]) >= getattr(b, along[1])
                     or getattr(b, along[0]) >= getattr(box, along[1]))]
            if beside and not any(agrees for _, agrees in beside):
                out.append(
                    f"ax{fig.axes.index(ax)} hides its {axis} tick labels but "
                    f"is not on the {axis} scale of "
                    f"ax{fig.axes.index(beside[0][0])}")
    return out


def check_redundancy(fig: Figure, r: Any) -> tuple[bool | str, str]:
    """Panels on the same scale should share their axis furniture.

    The converse fails too: a panel that hides its tick labels is read on its
    neighbour's scale, and has to be on it. See `_hidden_scales`.

    Same-row panels are compared on their y axis and same-column panels on
    their x axis. A repeated axis label, or a repeated run of tick labels on
    the same limits, scale and label, is duplicated ink.
    """
    # Only same-row panels can share a y axis, and only same-column panels can
    # share an x axis. Two panels side by side each legitimately need their own
    # x label; repeating the y label between them is the duplication.
    rows: dict[Any, list[Any]] = {}
    cols: dict[Any, list[Any]] = {}
    for ax in fig.axes:
        ss = ax.get_subplotspec()
        if ss is None:
            continue
        # A panel at `axis("off")` shows no furniture to duplicate, though its
        # tick Text objects still exist and still carry their strings.
        if not ax.axison:
            continue
        r_, c_ = ss.rowspan.start, ss.colspan.start
        rows.setdefault(r_, []).append(ax)
        cols.setdefault(c_, []).append(ax)

    # Keyed on scale and on limits that could share an axis, as well as the
    # label: the remedy is `sharey`, and two panels at 0-1 and 0-1000 that name
    # the same quantity cannot share one without flattening a panel. Exact
    # limits are too strict a key, because autoscaled panels differ by a few
    # hundredths; `SHARE_SPAN_RATIO_MAX` says how far apart is too far.
    dupes = []
    for group, getter, axis in ((rows, "get_ylabel", "y"),
                                (cols, "get_xlabel", "x")):
        for _, axes in group.items():
            keyed: dict[tuple[str, str], list[Any]] = {}
            for a in axes:
                label = getattr(a, getter)().strip()
                if label:
                    scale = getattr(a, f"get_{axis}scale")()
                    keyed.setdefault((label, scale), []).append(a)
            for (label, _scale), same in keyed.items():
                n = _largest_sharable(same, axis)
                if n > 1:
                    dupes.append(f"{axis}label {label!r} x{n}")

    # Both directions, on the same terms. A column of panels repeating its x
    # tick row is the same duplicated ink as a row of panels repeating its y
    # tick column. The grouping mirrors the label check above, `rows` for y and
    # `cols` for x.
    #
    # Grouped by the scale as well as the tick strings, because `docs/gates.md`
    # promises this row fires on "panels on a shared scale". Two panels in
    # different units whose tick strings happen to coincide do not share one,
    # and telling them to use `sharey` would put unrelated data on one axis.
    #
    # The axis label is part of the key because limits and scale type alone
    # do not settle it: two panels can carry 0 to 2 kilometres and 0 to 2
    # seconds and agree on every number while sharing no scale at all. What
    # a reader reads as one scale is one quantity, and the label is where
    # the figure says which quantity that is. Panels that name the same
    # quantity, or name none, still group together, which is the
    # small-multiples case this row exists for.
    dup_ticks: dict[str, int] = {"y": 0, "x": 0}
    for group, axis, lim_of, scale_of, label_of, ticks_of in (
            (rows, "y", "get_ylim", "get_yscale", "get_ylabel",
             "get_yticklabels"),
            (cols, "x", "get_xlim", "get_xscale", "get_xlabel",
             "get_xticklabels")):
        for _, axes in group.items():
            seen = Counter(
                (getattr(a, lim_of)(), getattr(a, scale_of)(),
                 getattr(a, label_of)().strip(),
                 tuple(t.get_text() for t in getattr(a, ticks_of)()
                       if t.get_text() and t.get_visible()))
                for a in axes)
            dup_ticks[axis] += sum(
                n - 1 for (_lim, _scale, _label, v), n in seen.items()
                if v and n > 1)

    hidden = _hidden_scales(fig)
    ok = not dupes and not any(dup_ticks.values()) and not hidden
    if ok:
        return True, "axis furniture not duplicated"
    # "column" for y and "row" for x: a repeated y axis is a column of numbers
    # standing beside a panel, and a repeated x axis is a row of them under it.
    bits = dupes + [f"repeated {axis} tick {shape} x{dup_ticks[axis]}"
                    for axis, shape in (("y", "column"), ("x", "row"))
                    if dup_ticks[axis]]
    fixes = []
    if bits:
        fixes.append("use sharex/sharey")
    if hidden:
        fixes.append("give those panels one set of limits, or show the hidden "
                     "tick labels")
    return False, ("; ".join(bits + hidden) + "  [FIX] " + "; ".join(fixes))


def _math_glyphs(t: Any) -> list | None:
    """The mathtext parser's glyphs for a `Text`, each `(font, size, ...)`.

    None when the string is empty, goes to a real LaTeX installation, or
    mathtext cannot parse it. Lines with no math are not parsed.
    """
    s = str(t.get_text())
    if not s or t.get_usetex():
        return None

    from matplotlib import cbook
    from matplotlib.mathtext import MathTextParser

    glyphs = []
    try:
        prop = t.get_fontproperties().copy()
        prop.set_size(float(t.get_fontsize()))
        parser = MathTextParser("path")
        # Per line, the way `Text` lays one out. Handing the whole string over
        # makes the parser warn that it has no glyph for U+000A and substitute
        # a dummy, which is a warning printed at every audit of a figure whose
        # only crime is a two-line axis label.
        for line in s.splitlines() or [s]:
            if line and cbook.is_math_text(line):
                glyphs.extend(parser.parse(line, dpi=72, prop=prop).glyphs)
    except Exception:                                            # noqa: BLE001
        return None
    return glyphs


def _script_min_pt(t: Any) -> float | None:
    """The smallest size a *shrunk* mathtext glyph in this string renders at.

    None when the string has no shrunk glyph to measure: it is not mathtext, it
    is going to a real LaTeX installation, mathtext cannot parse it, or it is
    all at the base size. A first-level script is included; what is excluded is
    the unshrunk part, which `check_type_size` already measures by reading the
    property.

    This measures rather than estimating. matplotlib's own parser returns one
    entry per glyph carrying the size that glyph is set at, so the 0.7 shrink
    factor is never written down here and a future change to it needs no edit.
    The parse is dpi-independent, which a test pins, so this does not have to
    agree with `MEASURE_DPI` to be right.

    `usetex` is exempt on the merits rather than for convenience. The defect is
    matplotlib's uncapped nesting; LaTeX clamps at `\\scriptscriptstyle`, so a
    string it typesets has nothing to catch.

    A string mathtext cannot parse falls back to None. A gate that raises is a
    hard fail, and failing a figure because a label has an unbalanced brace is
    a defect in the checker reported as a defect in the figure.
    """
    glyphs = _math_glyphs(t)
    if not glyphs:
        return None
    declared = float(t.get_fontsize())

    # Anything at the base size is not a script. The margin absorbs the float
    # error in a chain of multiplications by 0.7 and nothing else; one shrink
    # level is a 30% drop.
    shrunk = [float(g[1]) for g in glyphs if float(g[1]) < declared * 0.99]
    return min(shrunk) if shrunk else None


def _is_bold(t: Any) -> bool:
    """Whether a `Text` is set at `BOLD_WEIGHT_MIN` or heavier.

    Names are read through `font_manager.weight_dict`, the table matplotlib
    itself resolves them with, so "demibold" and "demi" count as 600.
    """
    from matplotlib.font_manager import weight_dict
    weight = t.get_fontweight()
    weight = weight_dict.get(weight, weight) if isinstance(weight, str) else weight
    return isinstance(weight, (int, float)) and weight >= BOLD_WEIGHT_MIN


def _is_panel_label(t: Any) -> bool:
    """Whether a `Text` is a panel label in the form `VENUE_PANEL_LABEL_PT`
    quotes: one lowercase letter, bold, upright."""
    s = str(t.get_text()).strip()
    return (len(s) == 1 and "a" <= s <= "z" and _is_bold(t)
            and t.get_fontstyle() == "normal")


# The float slack every on-page size and width is judged with. 1e-6pt is under
# a 2400dpi dot (72/2400 = 0.03pt) and over float64's error on a 10pt size
# (about 2e-15pt). `_round_down` and `_round_up` at 0.01pt absorb differences
# under 5e-9pt, so a value failing by more than 1e-6pt never prints as its limit.
_PT_TOL = 1e-6


def _round_down(x: float, places: int = 1) -> float:
    return math.floor(round(x * 10 ** places, 6)) / 10 ** places


def _round_up(x: float, places: int = 1) -> float:
    return math.ceil(round(x * 10 ** places, 6)) / 10 ** places


def _below_floor(x: float, floor: float) -> bool:
    return x < floor - _PT_TOL


def _above_ceiling(x: float, ceiling: float) -> bool:
    return x > ceiling + _PT_TOL


def _advise_at_least(floor: float, scale: float, places: int = 1) -> float:
    """The authored size that lands on or over `floor` at `scale`. Up, or the
    advised size fails the floor it names."""
    return _round_up(floor / scale, places)


def _advise_at_most(ceiling: float, scale: float, places: int = 1) -> float:
    """The authored size that lands on or under `ceiling` at `scale`."""
    return _round_down(ceiling / scale, places)


def check_type_size(fig: Figure, r: Any, scale: float | None = None,
                    placed_frac: float = 1.0,
                    venue: str | None = None) -> tuple[bool | str, str]:
    """Every rendered string clears the legibility floor once the figure is
    scaled into the document.

    Reads `get_fontsize()` off the artists that actually rendered, so a size
    set through rcParams, computed, or set by a helper is measured like one
    written as `fontsize=`.

    Mathtext is measured rather than read, against its own floor. A script is
    drawn at 0.7 of the level above it, so the property is not the size on the
    page, and the sizes a script legitimately reaches are below what body text
    may. Both halves matter: reading the property let a 3.77pt glyph pass, and
    judging a script against the body floor failed matplotlib's own log tick
    labels. See `MATH_SCRIPT_FLOOR_PT`.
    """
    scale = page_scale(fig, placed_frac, venue) if scale is None else scale
    ghosts = _ghost_ticks(fig)
    texts = [t for t, _ in _texts(fig, r) if id(t) not in ghosts]
    scale = float(scale)
    # Compared unrounded, the case docs/design.md gives.
    sizes = [(float(t.get_fontsize()) * scale, str(t.get_text())[:22])
             for t in texts]
    if not sizes:
        return True, "no text"

    ceiling = type_ceiling_pt(venue)
    label_ceiling = type_ceiling_pt(venue, panel_label=True)
    floor = min(TYPE_FLOOR_PT, ceiling)

    scripts = []
    can_raise = True
    for t in texts:
        pt = _script_min_pt(t)
        if pt is not None and _below_floor(pt * scale, MATH_SCRIPT_FLOOR_PT):
            scripts.append((_round_down(pt * scale, 2), str(t.get_text())[:22]))
            # The base on the page that lifts this script to the floor. Under
            # Nature's 7pt maximum a first-level script tops out at 4.9pt.
            base = float(t.get_fontsize()) * MATH_SCRIPT_FLOOR_PT / pt
            can_raise = can_raise and not _above_ceiling(base, ceiling)

    small = sorted({(_round_down(pt, 2), s) for pt, s in sizes
                    if _below_floor(pt, floor)})
    large = sorted({(_round_up(pt, 2), s) for t, (pt, s) in zip(texts, sizes)
                    if _above_ceiling(pt, label_ceiling if _is_panel_label(t)
                                      else ceiling)},
                   reverse=True)
    mn = min(pt for pt, _ in sizes)
    if small or large or scripts:
        bits = []
        if small:
            authored = _advise_at_least(floor, scale)
            if _above_ceiling(authored * scale, ceiling):
                authored = _advise_at_least(floor, scale, 2)
            bits.append(f"under {floor}pt on page at scale {scale:.2f}: "
                        f"{small[:4]}  [FIX] set text at {authored}pt or more "
                        "as authored; if it does not fit, cut words")
        if large:
            authored = _advise_at_most(ceiling, scale)
            fix = (f"set text at {authored}pt as authored, "
                   f"{ceiling}pt on the page")
            if label_ceiling > ceiling:
                fix += (f"; a panel label may be {label_ceiling}pt, bold and "
                        "one lowercase letter")
            bits.append(f"over the {ceiling}pt maximum on page at scale "
                        f"{scale:.2f}: {large[:4]}  [FIX] {fix}")
        if scripts:
            fix = ("cut a level of nesting, or raise the base size" if can_raise
                   else f"no base under the {ceiling}pt maximum lifts the "
                   "script to the floor: cut the script, e.g. "
                   "`set_major_formatter(LogFormatter())` for log ticks, or "
                   "set `text.usetex` at a whole-point size, whose scripts "
                   "stop at 5pt")
            bits.append(
                f"mathtext script under {MATH_SCRIPT_FLOOR_PT}pt on page at "
                f"scale {scale:.2f}: {sorted(set(scripts))[:4]}  [FIX] {fix}"
                "  [WHY] matplotlib shrinks 0.7 per script level with no "
                "floor. LaTeX stops at scriptscript, and no size in its table "
                "is under 5pt")
        return False, "; ".join(bits)

    # The advisory: lowercase x-height against the start of fluent reading.
    low = []
    for t in texts:
        frac = _x_height_fraction_of(t)
        if frac is None:
            continue
        x_pt = float(t.get_fontsize()) * scale * frac
        if _below_floor(x_pt, XHEIGHT_FLOOR_PT):
            cap = label_ceiling if _is_panel_label(t) else ceiling
            low.append((_round_down(x_pt, 2), str(t.get_text())[:22],
                        XHEIGHT_FLOOR_PT / frac, cap))

    detail = f"smallest {mn:.1f}pt on page (floor {floor})"
    if ceiling < math.inf:
        detail += f", largest {max(pt for pt, _ in sizes):.1f}pt (ceiling {ceiling})"
    warnings = []
    if low:
        low.sort()
        # One size per maximum: the largest need under it, not the need of
        # the smallest x-height, since fonts differ in their fractions. Body
        # text and panel labels are advised apart, so a label's need is not
        # pushed onto body text over the body maximum.
        parts = []
        fits = True
        for cap in sorted({c for _, _, _, c in low}):
            need = max(n for _, _, n, c in low if c == cap)
            label = cap > ceiling
            # Rounded once, from the exact need. In 0.01pt where 0.1pt
            # overshoots a maximum the exact size fits under.
            authored = _advise_at_least(need, scale)
            if _above_ceiling(authored * scale, cap):
                authored = _advise_at_least(need, scale, 2)
            if _above_ceiling(authored * scale, cap):
                fits = False
                parts.append(f"the {cap}pt {'panel-label ' * label}maximum "
                             "allows no larger: use a face with a taller "
                             "x-height")
            else:
                parts.append(f"set {'a panel label' if label else 'it'} at "
                             f"{authored}pt as authored, "
                             f"{_round_down(authored * scale, 2)}pt on the page")
        fix = "; ".join(parts)
        if fits:
            fix += ", or use a face with a taller x-height"
        shown = [(s, x) for x, s, _, _ in low][:4]
        warnings.append(
            f"x-height under {XHEIGHT_FLOOR_PT}pt on page: {shown}  [FIX] {fix}"
            "  [WHY] Legge & Bigelow (2011): fluent reading starts at an "
            "x-height of 0.2 degrees, 4pt at 40cm")
    if placed_frac < PLACED_FRAC_WARN:
        warnings.append(f"placed at {placed_frac:.0%} of content width"
                        " — labels may be too small to read  [FIX] author at"
                        " the width it ships at")
    if warnings:
        return "warn", "; ".join([detail] + warnings)
    return True, detail


def _axes_drew_anything(ax: Axes) -> bool:
    """Whether anything was drawn into this axes.

    Not `_has_data`, which is a different question defined further down this
    file: that one asks whether an axes carries *data*, which is what the
    dual-axis gate needs. This asks whether the panel was used at all, so a
    table or a lone annotation counts. The two names are close enough that one
    shadowed the other once; keep them apart.

    Every container matplotlib puts drawn content in: a blank axes has all of
    them at zero, and a panel holding only an annotation or only a bar still
    reports through one of them. `ax.patch` is the background and is
    deliberately not consulted — it exists on the blank axes too.
    """
    return any(len(getattr(ax, name, ())) for name in
               ("lines", "collections", "patches", "images", "texts",
                "tables", "artists"))


def _ground_layers(fig: Figure, upto: Axes | None = None,
                   below: Any = None) -> list[Any]:
    """What Agg draws under the marks of every axes, in the order it draws it.

    The figure's patch, each subfigure's, every figure-level artist that some
    axes is drawn after (a backdrop rectangle, a `figimage`, a panel drawn
    between two axes), and each axes' patch. `Figure.draw` and `_AxesBase.draw`
    sort children by zorder, stably, and an axes draws its patch before its
    child axes. An axes patch is drawn only when `axison` and
    `get_frame_on()` are true and the patch is visible. `axis("off")` clears
    `axison` and `twinx` hides the twin's patch, so each leaves the ground
    under it. With `upto`, the walk stops where that axes' marks are
    drawn: after its own patch, before anything over it.

    With `below`, an artist of `upto`, the walk goes on to what Agg draws
    before it (`_drawn_before`), in `upto` and in each axes holding `upto`, and
    in each axes drawn before `upto` that does not hold it and whose box meets
    `upto`'s, such as a twin's host: an image, a fill or a stroke under the
    marks is what they are seen against. An axes whose box does not meet
    `upto`'s gives its patch alone, since only what overflows that box, a tick
    label or an unclipped artist, could lie under the marks, so a grid of
    panels is not drawn whole under each panel's marks.
    """
    from matplotlib.axes import Axes
    from matplotlib.figure import SubFigure

    out: list[Any] = []
    # Figure-level artists not yet known to have an axes drawn after them.
    pending: list[Any] = []

    class _Reached(Exception):
        pass

    def axes(ax: Axes) -> None:
        if not ax.get_visible():
            return
        pending.clear()
        if ax.axison and ax.get_frame_on() and ax.patch.get_visible():
            out.append(ax.patch)
        if ax is upto:
            if below is not None:
                out.extend(_drawn_before(ax, below))
            raise _Reached
        if below is not None and not _holds(ax, upto):
            if upto is None or ax.bbox.overlaps(upto.bbox):
                out.extend(_drawn_before(ax))
            return
        for child in sorted((c for c in ax.get_children()
                             if isinstance(c, Axes) and not c.get_animated()),
                            key=lambda c: c.get_zorder()):
            if below is None:
                axes(child)
            elif _holds(child, upto):
                out.extend(_drawn_before(ax, child))
                axes(child)

    def figure(f: Any) -> None:
        if not f.get_visible():
            return
        if f.patch.get_visible():
            out.append(f.patch)
        for child in sorted((c for c in f.get_children()
                             if c is not f.patch and not c.get_animated()),
                            key=lambda c: c.get_zorder()):
            if isinstance(child, SubFigure):
                figure(child)
            elif isinstance(child, Axes):
                axes(child)
            elif child.get_visible():
                out.append(child)
                pending.append(child)

    try:
        figure(fig)
    except _Reached:
        pass  # The walk stopped at `upto`; `out` holds what drew before it.
    return [a for a in out if not any(a is p for p in pending)]


def _drawn_before(ax: Axes, artist: Any = None) -> list[Any]:
    """The visible children `ax` draws before `artist`, in the order it draws
    them: all of them when `artist` is None, none when it is not one of them.

    As `_AxesBase.draw` orders them on matplotlib 3.8.4 and 3.11.1: its
    children but the patch, sorted by zorder, stably, without the spines when
    the frame is not drawn, the axis objects when `axison` is false, or
    anything animated. A child axes in the list is drawn whole. 3.8.4 also
    draws an animated `AxesImage`, which this leaves out.
    """
    hidden = {id(a) for a in ax._axis_map.values()} if not ax.axison else set()
    if not (ax.axison and ax.get_frame_on()):
        hidden |= {id(s) for s in ax.spines.values()}
    out: list[Any] = []
    for child in sorted((c for c in ax.get_children()
                         if c is not ax.patch and id(c) not in hidden
                         and not c.get_animated()),
                        key=lambda c: c.get_zorder()):
        if child is artist:
            return out
        if child.get_visible():
            out.append(child)
    return out if artist is None else []


def _own_line(artist: Any) -> Any:
    """A `Line2D`'s line without its markers; None unless `artist` is a
    `Line2D` that draws both.

    `Line2D.draw` strokes the line and then draws the markers, so one `'o-'`
    line's markers have that line under them, as a `scatter` has a separate
    `plot` drawn before it. `_drawn_before` leaves the artist itself out.
    """
    import copy
    from matplotlib.lines import Line2D
    if not isinstance(artist, Line2D) or _no_marker(artist.get_marker()):
        return None
    stroke = str(artist.get_linestyle()).strip().lower()
    if stroke in ("none", "", " ") or artist.get_linewidth() <= 0:
        return None
    line = copy.copy(artist)
    line.stale_callback = None      # the copy must not mark the figure stale
    line.set_marker("none")
    return line


def _holds(ax: Axes, target: Axes) -> bool:
    """Whether `target` is `ax` or an axes drawn inside it."""
    return ax is target or any(_holds(c, target) for c in ax.child_axes)


def _ground_image(fig: Figure, shape: tuple[int, int] | None = None,
                  upto: Axes | None = None, below: Any = None) -> np.ndarray:
    """The ground Agg draws under the marks, as 8-bit RGB.

    `_ground_layers` drawn onto a fresh `RendererAgg` at the figure's dpi, so
    the blend, the antialiased edges and a polar face are Agg's own. A style
    that greys the axes and not the figure (`ggplot`, seaborn's `darkgrid`)
    otherwise reads its whole panel as ink, and one ground per panel misreads
    a translucent axes partly over another.

    Args:
        fig: The drawn figure.
        shape: `(height, width)` of the canvas buffer; the figure's own size
            in pixels if omitted.
        upto, below: Passed to `_ground_layers`; with `below`, its own line
            (`_own_line`) is drawn last.

    Returns:
        A `(height, width, 3)` uint8 array.
    """
    import numpy as np
    from matplotlib.backends.backend_agg import RendererAgg

    if shape is None:
        w, h = fig.bbox.size
    else:
        h, w = shape
    renderer = RendererAgg(int(w), int(h), fig.dpi)
    for artist in _ground_layers(fig, upto, below):
        artist.draw(renderer)
    own = _own_line(below)
    if own is not None:
        own.draw(renderer)
    return np.asarray(renderer.buffer_rgba())[:, :, :3]


class _ForwardGround:
    """`_ground_image(fig, upto=ax, below=artist)` for one artist after another,
    on one Agg buffer drawn forward.

    The layers under a later artist's marks are the layers under an earlier
    one's and what is drawn between them, so a panel's twelve outlined lines
    take one render, not twelve. A request that does not extend what is drawn
    starts a fresh buffer. An artist's own line (`_own_line`) is drawn over a
    saved copy of the buffer and taken off at the next request, so the buffer
    the next artist extends holds the layers alone: added as a layer, it would
    break that prefix, and each line would take a render of its own. The image
    returned is a view, valid until the next request.
    """

    def __init__(self) -> None:
        self.layers: list[Any] = []
        self.renderer: Any = None
        self.saved: Any = None

    def image(self, ax: Axes, artist: Any) -> np.ndarray:
        import numpy as np
        from matplotlib.backends.backend_agg import RendererAgg
        fig = _root_figure(ax)
        if self.saved is not None:
            self.renderer.restore_region(self.saved)
            self.saved = None
        layers = _ground_layers(fig, upto=ax, below=artist)
        if (self.renderer is None or len(self.layers) > len(layers)
                or any(a is not b for a, b in zip(self.layers, layers))):
            w, h = fig.bbox.size
            self.renderer = RendererAgg(int(w), int(h), fig.dpi)
            self.layers = []
        for layer in layers[len(self.layers):]:
            layer.draw(self.renderer)
        self.layers = layers
        own = _own_line(artist)
        if own is not None:
            self.saved = self.renderer.copy_from_bbox(fig.bbox)
            own.draw(self.renderer)
        return np.asarray(self.renderer.buffer_rgba())[:, :, :3]


def check_ink(fig: Figure, context_axes: Sequence[Axes] | None = None,
              canvas: Any = None) -> tuple[bool | str, str]:
    """Ink as a fraction of each plotting area, measured off the rendered
    pixels rather than estimated from artist properties.

    Near zero means a panel that did not need to be a panel. Very high means a
    panel with no ground left in it. Reported per-axes, and advisory only: the
    right density genuinely depends on the form, so this flags panels worth a
    second look rather than declaring them wrong.

    Pass `context_axes` — a list of Axes whose fill is a context surface (e.g. a
    contourf landscape) rather than data-ink. For those axes, the ink fraction
    measures only marks ON TOP of the surface by separating the pixel values
    into two clusters (k-means with k=2) and removing the larger cluster (the
    surface). A figure with a filled terrain plus a few sparse marks will PASS
    rather than WARN.

    Pass `canvas` — an already-drawn Agg canvas — to avoid a second render.
    """
    import numpy as np

    if canvas is None:
        # Same reason as `check_text_readability`: an ink fraction is a count
        # of pixels, and a count of pixels is only a measurement at a fixed
        # resolution and a fixed font list. See `MEASURE_DPI` and `METRIC_RC_KEYS`.
        with _measuring(fig):
            _, canvas = _renderer(fig)
            return check_ink(fig, context_axes, canvas)
    buf = np.asarray(canvas.buffer_rgba())[:, :, :3].astype(int)
    h = buf.shape[0]

    ground = _ground_image(fig, buf.shape[:2]).astype(int)

    if context_axes is None:
        context_axes = []
    context_ids = frozenset(id(ax) for ax in context_axes)

    rows = []
    for i, ax in enumerate(_all_axes(fig)):
        # A colorbar is a solid ramp by construction: 100% ink, always, on
        # every figure that has one. Measuring it means every heatmap in the
        # world stands at WARN for the one axes in it whose density is not a
        # choice anybody made. matplotlib labels the axes it creates.
        if ax.get_label() == "<colorbar>":
            continue
        bb = ax.get_window_extent(renderer=canvas.get_renderer())
        x0, x1 = int(max(bb.x0, 0)), int(min(bb.x1, buf.shape[1]))
        y0, y1 = int(max(bb.y0, 0)), int(min(bb.y1, h))
        # Agg's origin is top-left, the figure's is bottom-left
        block = buf[h - y1:h - y0, x0:x1]
        sub = (np.abs(block - ground[h - y1:h - y0, x0:x1]).sum(axis=2)
               > INK_DELTA_MIN)
        if sub.size == 0:
            continue

        if id(ax) in context_ids:
            # Separate surface pixels from mark pixels via 2-means on color.
            flat = block.astype(float).reshape(-1, 3)
            m1 = flat.mean(axis=0)
            # Seeded apart from the mean: two equal centroids never split.
            m2 = m1 + 30.0
            for _ in range(12):
                d1 = np.abs(flat - m1).sum(axis=1)
                d2 = np.abs(flat - m2).sum(axis=1)
                c1 = d1 <= d2
                c2 = ~c1
                if c1.sum() == 0 or c2.sum() == 0:
                    break
                nm1 = flat[c1].mean(axis=0)
                nm2 = flat[c2].mean(axis=0)
                if (np.abs(nm1 - m1).sum() < 0.5
                        and np.abs(nm2 - m2).sum() < 0.5):
                    break
                m1, m2 = nm1, nm2
            surf = c1 if c1.sum() > c2.sum() else c2
            surf_mask = surf.reshape(sub.shape)
            frac = float((sub & ~surf_mask).mean())
        else:
            frac = float(sub.mean())
        # An empty panel is structural, not a low number. Furniture is a
        # perimeter and the panel is an area, so what a blank axes measures on
        # its own depends on how big it is: at `MEASURE_DPI`, the blank half of
        # a 3x1.5in pair reads 0.03, over the 0.02 floor, and the blank half of
        # a 6x3in pair reads 0.01, under it. The first read as merely sparse and
        # the second is caught by the floor for a reason that has nothing to do
        # with it being empty. Ask whether anything was drawn.
        rows.append((i, frac,
                     _axes_drew_anything(ax) and INK_MIN <= frac <= INK_MAX))

    if not rows:
        return True, "no measurable axes"
    detail = ", ".join(f"ax{i} {f:.2f}" for i, f, _ in rows)
    odd = [i for i, _, g in rows if not g]
    if not odd:
        return True, f"ink fraction: {detail} (typical {INK_MIN}-{INK_MAX})"
    return "warn", (f"ink fraction: {detail} (typical {INK_MIN}-{INK_MAX})"
                    f"  [FIX] look at ax{odd}: empty panels and saturated ones both"
                    " read badly, though a heatmap legitimately runs high")


# --- color ------------------------------------------------------------------

def _hex(c: Any) -> str | None:
    """A drawn color as lowercase 6-digit hex, or None if it never reaches the
    page. Fully transparent is the case that matters: a bar's default edge color
    is `none`, and reading it as black would put the ink token on every bar."""
    from matplotlib.colors import to_hex, to_rgba
    try:
        r, g, b, a = to_rgba(c)
    except (ValueError, TypeError):
        return None
    return None if a == 0 else to_hex((r, g, b))


def _colors_of(value: Any) -> list[Any]:
    """Normalize the several shapes matplotlib returns a color in: a string from
    `Line2D`, an RGBA tuple from `Patch`, an Nx4 array from a `Collection`."""
    if isinstance(value, str):
        return [value]
    import numpy as np
    try:
        arr = np.asarray(value, dtype=float)
    except (ValueError, TypeError):
        return []
    if arr.ndim == 1:
        return [tuple(arr)] if arr.size in (3, 4) else []
    if arr.ndim == 2 and arr.shape[1] in (3, 4):
        return [tuple(row) for row in arr]
    return []


def _ink_of(artist: Any) -> frozenset[str]:
    """Every hex colour an artist is drawn in.

    The same three getters `_data_colors_by_axes` reads, for the same reason: a
    `Line2D` answers `get_color`, a `Collection` answers the other two, and a
    marker-only `Line2D` can carry its hue on the edge alone.
    """
    out: set[str] = set()
    for getter in ("get_color", "get_facecolor", "get_edgecolor"):
        fn = getattr(artist, getter, None)
        if fn is None:
            continue
        try:
            value = fn()
        except (ValueError, TypeError, AttributeError):
            continue
        out.update(h for h in (_hex(c) for c in _colors_of(value)) if h)
    return frozenset(out)


def _marks_px(artist: Any, ax: Axes) -> np.ndarray | None:
    """Where an artist's own vertices are, in display space, undensified.

    `_series_px` densifies, which is right for measuring distance TO a stroke
    and wrong for asking where an artist's marks actually are: a marker-only
    `Line2D` gets points interpolated along the chords between its marks, and
    those chords cross page the artist never touched.
    """
    import numpy as np
    from matplotlib.lines import Line2D
    try:
        if isinstance(artist, Line2D):
            xy = np.asarray(artist.get_xydata(), dtype=float)
            to_px = artist.get_transform()
        else:
            # A masked offset draws no mark; `np.asarray` keeps its value.
            xy = np.ma.filled(np.ma.asarray(artist.get_offsets(), dtype=float),
                              np.nan)
            to_px = artist.get_offset_transform()
        if xy.ndim != 2 or len(xy) == 0:
            return None
        px = np.asarray(to_px.transform(xy), dtype=float)
        return px[np.isfinite(px).all(axis=1)]
    except (AttributeError, ValueError, TypeError):
        return None


def _rides_on(rival: Any, own: Any, own_px: np.ndarray, ax: Axes) -> bool:
    """Whether `rival` is a companion mark drawn along `own`, not a rival series.

    A curve and the marks laid along it are separate artists carrying a single
    identity: censoring ticks on a survival curve, a start marker on a path,
    the observations under a fitted line. A reader resolving a direct label
    sees one thing, so the companion is not a series the label could be
    confused with. Counted as a rival it sits 0px away by construction -- it is
    drawn ON the curve -- so no placement of the label can clear it, and
    `gallery.survival` could not carry a direct label at all.

    Two clauses, and both are load-bearing:

    - **One colour.** `check_series_color` already reads a path and its marker
      in one hue as one series rather than as a wrapped colour cycle.
    - **On the stroke.** Colour alone is too blunt, because two genuinely
      different series can share a hue: an unstyled figure hands `plot` and
      `scatter` the same first colour of the cycle, and
      `test_label_attribution_sees_a_scatter_as_a_series` draws exactly that. A
      point cloud sitting above a line is a rival whatever colour it is; ticks
      lying along the line are not.

    `MARK_RIDE_TOL_PX` is generous relative to a mark's own size, because the
    mark is centred on the stroke and only its centre is being asked about.
    """
    import numpy as np
    ink = _ink_of(own)
    if not ink or _ink_of(rival) != ink:
        return False
    marks = _marks_px(rival, ax)
    if marks is None or len(marks) == 0 or len(own_px) == 0:
        return False
    # Both sampled: this is a screening question, and a subsample answers it as
    # well as the full cross product does on artists carrying tens of thousands
    # of points.
    marks = marks[:: max(len(marks) // 200, 1)]
    stroke = own_px[:: max(len(own_px) // 2000, 1)]
    near = np.hypot(marks[:, 0][:, None] - stroke[None, :, 0],
                    marks[:, 1][:, None] - stroke[None, :, 1]).min(axis=1)
    return bool((near <= MARK_RIDE_TOL_PX).mean() >= MARK_RIDE_FRAC_MIN)


def _artist_kind(artist: Any) -> str:
    """A coarse artist family: a line, a scatter's marks, or a filled area.

    The wrap check needs it. A cycler that wraps reuses one artist *type* - two
    lines, two scatters - and hands them different labels. One series shown as a
    band and its mean line and its points is three types in one hue, which is
    the opposite: one identity, several artists. Kind tells them apart."""
    from matplotlib.lines import Line2D
    from matplotlib.collections import LineCollection, PathCollection
    if isinstance(artist, Line2D):
        # `plot(..., linestyle="none", marker="o")` is a Line2D that draws no
        # line. Calling it one made a path and its own start marker, in one
        # hue, read as a wrapped cycler handing two identities to one color —
        # which is the exact case this function exists to tell apart.
        stroke = str(artist.get_linestyle()).strip().lower()
        drawn = stroke not in ("none", "", " ") and artist.get_linewidth() > 0
        return "line" if drawn else "marks"
    if isinstance(artist, PathCollection):
        return "marks"
    if isinstance(artist, LineCollection):
        return "line"      # vlines, hlines, errorbar bars
    return "area"          # bars, fill_between polys, other patches


def _data_colors_by_axes(
        fig: Figure) -> dict[Axes, list[tuple[str, str | None, str]]]:
    """`{axes: [(hex, label, kind), ...]}` - the categorical colors on the
    figure, kept apart by the panel they were drawn in and tagged with the kind
    of artist that drew them. `label` is None for an artist matplotlib named
    itself.

    Structure the old figure-wide bag threw away. The panel is the unit a reader
    compares a hue within: two hues in different panels never sit side by side,
    so pooling every axes into one set gated a flow-chart node in one panel
    against a regression curve in another. The kind lets one identity drawn as
    several artist types in one hue read as one series, not a wrapped cycler.

    Harvested narrowly on purpose. Two exclusions do the work:

    - an artist with a colormap attached (`get_array()` is not None) encodes a
      *value*, not an identity - a heatmap or a scatter colored by magnitude is
      a continuous encoding and answers to the viridis rule instead. This is
      also the escape hatch for an ordinal ramp: draw it `c=values, cmap=...`,
      never as a pre-evaluated RGBA list, and it is read as the value it is.
    - a `ConnectionPatch`, which joins two points and carries no identity. It
      is apparatus: `indicate_inset_zoom` builds its connectors out of them,
      and matplotlib gives each one a facecolor off the property cycle even
      though the shape it draws is a line. Read as a filled area, two
      connectors on one panel put the cycle's first hue up against the four
      the panel actually encodes with, which fails `Series color` for a colour
      nothing in the figure means. Whether the connector's *stroke* is thick
      enough to see is a real question and `check_line_weight` still asks it.
    - the ink tokens, per `INK_TOKENS` above
    - an unlabelled line in any other neutral, which is a rule or a context
      curve; see `_neutral_furniture`
    """
    return {ax: _flatten(artists)
            for ax, artists in _data_artists_by_axes(fig).items()}


def _flatten(artists: list[tuple[Any, str | None, str, list[str]]]
             ) -> list[tuple[str, str | None, str]]:
    """`_data_artists` output as one `(hex, label, kind)` per colour."""
    return [(h, label, kind) for _, label, kind, hexes in artists
            for h in hexes]


def _data_artists_by_axes(
        fig: Figure) -> dict[Axes, list[tuple[Any, str | None, str, list[str]]]]:
    """`_data_artists` for every panel that draws a categorical colour, each
    hue in one spelling."""
    out = {}
    for ax in _all_axes(fig):
        artists = [a for a in _data_artists(ax) if not _neutral_furniture(a)]
        if artists:
            out[ax] = artists
    return _one_spelling(out)


def _one_spelling(
        by_ax: dict[Axes, list[tuple[Any, str | None, str, list[str]]]]
) -> dict[Axes, list[tuple[Any, str | None, str, list[str]]]]:
    """`by_ax` with hues within `HUE_SPELLING_TOL` renamed to the first drawn.

    A line in a hex and its band in the same RGB rounded to two decimals read as
    two series nobody could tell apart. Two labels on one kind of artist stay
    apart, because there that reading is right.
    """
    labels: dict[str, dict[str, set[str]]] = {}
    for artists in by_ax.values():
        for _, label, kind, hexes in artists:
            for h in hexes:
                named = labels.setdefault(h, {}).setdefault(kind, set())
                if label:
                    named.add(label)
    steps = range(-HUE_SPELLING_TOL, HUE_SPELLING_TOL + 1)
    near = sorted(itertools.product(steps, repeat=3),
                  key=lambda d: sum(map(abs, d)))
    first: dict[tuple[int, ...], str] = {}
    spelled: dict[str, str] = {}
    for h, kinds in labels.items():
        rgb = tuple(bytes.fromhex(h[1:]))
        for step in near:
            root = first.get(tuple(c + d for c, d in zip(rgb, step)))
            if root and all(len(named | labels[root].get(kind, set())) < 2
                            or named == labels[root].get(kind)
                            for kind, named in kinds.items()):
                spelled[h] = root
                for kind, named in kinds.items():
                    labels[root].setdefault(kind, set()).update(named)
                break
        else:
            first[rgb] = spelled[h] = h
    return {ax: [(artist, label, kind,
                  list(dict.fromkeys(spelled[h] for h in hexes)))
                 for artist, label, kind, hexes in artists]
            for ax, artists in by_ax.items()}


def _neutral_furniture(
        harvested: tuple[Any, str | None, str, list[str]]) -> bool:
    """Whether a `_data_artists` entry is an unlabelled neutral line.

    Exact matching against `INK_TOKENS` passed a zero line in `#777570` and
    failed it in `#777571`. `check_mark_contrast` still measures these lines:
    a rule nobody can see is a finding whatever its role.
    """
    from matplotlib.collections import LineCollection
    from matplotlib.lines import Line2D

    artist, label, _, hexes = harvested
    if label or not (isinstance(artist, LineCollection)
                     or isinstance(artist, Line2D)
                     and _no_marker(artist.get_marker())):
        return False
    return all(max(rgb) - min(rgb) <= NEUTRAL_SPREAD_MAX
               for rgb in (bytes.fromhex(h[1:]) for h in hexes))


def _drawn_patches(ax: Axes) -> list[Any]:
    """`ax.patches`, plus the frame and connectors of each `InsetIndicator`.

    From matplotlib 3.10 `indicate_inset_zoom` adds one `InsetIndicator` to
    `ax.artists`, and its `draw` draws the rectangle and the connectors itself,
    so neither is in `ax.patches` as both are on 3.8 and 3.9. Reading
    `connectors` updates them, as that `draw` does first.
    """
    patches = list(ax.patches)
    try:
        from matplotlib.inset import InsetIndicator
    except ImportError:  # matplotlib < 3.10
        return patches
    for artist in ax.artists:
        if isinstance(artist, InsetIndicator) and artist.get_visible():
            patches.append(artist.rectangle)
            patches.extend(artist.connectors or ())
    return patches


def _draws_nothing(line: Any) -> bool:
    """A `Line2D` with no stroke and no marker, which puts no ink on the page:
    `plot(..., ls="none")` used to pad autoscaling or carry a label."""
    stroke = str(line.get_linestyle()).strip().lower()
    return ((stroke in ("none", "", " ") or line.get_linewidth() <= 0)
            and _no_marker(line.get_marker()))


def _data_artists(ax: Axes) -> list[tuple[Any, str | None, str, list[str]]]:
    """`[(artist, label, kind, hexes)]` for one panel, harvested on the terms
    `_data_colors_by_axes` documents. Kept per artist so the separation row can
    ask where a series is drawn and what else tells it apart."""
    from matplotlib.lines import Line2D
    from matplotlib.patches import ConnectionPatch

    caps = _errorbar_caps(ax)
    out = []
    for artist in (list(ax.lines) + _drawn_patches(ax)
                   + list(ax.collections)):
        if not artist.get_visible():
            continue
        if isinstance(artist, ConnectionPatch) or id(artist) in caps:
            continue
        if isinstance(artist, Line2D) and _draws_nothing(artist):
            continue
        if getattr(artist, "get_array", lambda: None)() is not None:
            continue
        raw = str(artist.get_label() or "")
        label = raw if raw and not raw.startswith("_") else None
        hexes: list[str] = []
        for getter in ("get_color", "get_facecolor", "get_edgecolor"):
            fn = getattr(artist, getter, None)
            if fn is None:
                continue
            try:
                value = fn()
            except (ValueError, TypeError, AttributeError):
                continue
            for c in _colors_of(value):
                h = _hex(c)
                if h and h not in INK_TOKENS and h not in hexes:
                    hexes.append(h)
        if hexes:
            out.append((artist, label, _artist_kind(artist), hexes))
    return out


def _errorbar_caps(ax: Axes) -> set[int]:
    """`id`s of the caps of every error bar in a panel.

    `errorbar` draws its caps as marker-only `Line2D`s, the second member of
    its `ErrorbarContainer`. `_artist_kind` reads those as marks, so a capped
    error bar made its panel gate every pair and an uncapped one did not. A cap
    is the end of a bar, in the bar's colour, and the bar is harvested."""
    from matplotlib.container import ErrorbarContainer
    return {id(cap) for c in ax.containers if isinstance(c, ErrorbarContainer)
            for cap in c.lines[1]}


def _errorbar_bars(ax: Axes) -> set[int]:
    """`id`s of the bars of every error bar in a panel: the `LineCollection`s
    that are the third member of its `ErrorbarContainer`."""
    from matplotlib.container import ErrorbarContainer
    return {id(bar) for c in ax.containers if isinstance(c, ErrorbarContainer)
            for bar in c.lines[2]}


def _data_colors(fig: Figure) -> list[tuple[str, str | None]]:
    """Flat `(hex, label)` across the whole figure, for the checks that only
    need the bag of identified hues and not the panel each lives in."""
    return [(h, label) for items in _data_colors_by_axes(fig).values()
            for h, label, _ in items]


def _axes_all_pairs(ax: Axes,
                    artists: list[tuple[Any, str | None, str, list[str]]]
                    ) -> bool:
    """Which separation mode a *panel* needs. `check_palette.py` has to ask for
    this on the command line because a list of hexes does not say what it will be
    drawn as; a built figure does say. Marks put every series next to every
    other, so every pair has to separate: `scatter`, and `plot` with a marker
    and no line, which `_artist_kind` calls marks too. A legend does too, by
    another route:
    it asks the reader to identify each series against a swatch, which is the
    task `NORMAL_FLOOR`'s comment sets the floors for, and any line can be
    mistaken for any swatch. Without either, `_gated_pairs` decides.

    Asked per axes, not per figure: a scatter in one panel does not make a
    line-only panel two panels over answer to the stricter rule. A figure
    legend is the exception, since it keys every panel. A hidden legend keys
    nothing."""
    if any(kind == "marks" for _, _, kind, _ in artists):
        return True
    if any(lg.get_visible() for lg in _legends(ax)):
        return True
    parent: Any = ax.figure
    while parent is not None:
        if any(lg.get_visible() for lg in _legends(parent)):
            return True
        parent = getattr(parent, "_parent", None)
    return False


def _stroke_pt(artist: Any) -> float:
    """The widest stroke an artist draws, in points. A `LineCollection`
    reports one width per segment."""
    return max(_collection_widths(artist), default=0.0)


def _gated_pairs(ax: Axes, distinct: list[str],
                 artists: list[tuple[Any, str | None, str, list[str]]]
                 ) -> set[tuple[int, int]]:
    """Index pairs into `distinct` that the separation rows compare.

    Every pair where `_axes_all_pairs` says so. Otherwise a pair is compared
    where the page puts it side by side: area hues that are neighbours in draw
    order, which is what a stacked bar puts side by side, every pair of line
    series whose strokes meet, each stroke with its nearest of another hue,
    and a line with every area whose shape its stroke enters. A hue drawn only
    as lines takes no part in draw order, which is a list the reader never
    sees: flat lines that never touched passed with blue plotted between
    orange and green and failed with the calls reordered.

    Strokes and areas are read where they are drawn, inside the box each is
    clipped to (`_on_page`): two lines that cross only beyond the axis limits
    meet nowhere a reader can see."""
    import numpy as np
    n = len(distinct)
    if _axes_all_pairs(ax, artists):
        return set(itertools.combinations(range(n), 2))
    index = {h: i for i, h in enumerate(distinct)}
    line_only = set(index.values())
    for _, _, kind, hexes in artists:
        if kind != "line":
            line_only -= {index[h] for h in hexes}
    ordered = [i for i in range(n) if i not in line_only]
    pairs = set(zip(ordered, ordered[1:]))
    strokes, areas = [], []
    for artist, _, kind, hexes in artists:
        ids = [index[h] for h in hexes]
        if kind == "line":
            px = _on_page(_polyline_px(artist, ax), artist, ax)
            if px is not None and len(px):
                strokes.append((artist, px, ids))
        else:
            polys, filled = _area_px(artist)
            if polys and np.all(np.ptp(np.vstack(polys), axis=0) > 0):
                outline = _on_page(np.vstack([_densify_px(p) for p in polys]),
                                   artist, ax)
                areas.append((polys if filled else [], outline, ids))

    def wanted(ia: list[int], ib: list[int]) -> set[tuple[int, int]]:
        return {(min(i, j), max(i, j)) for i in ia for j in ib if i != j}

    gaps = _StrokeGaps([px for _, px, _ in strokes])
    dpi = ax.figure.dpi
    for (i, (a, _, ia)), (j, (b, _, ib)) in itertools.combinations(
            enumerate(strokes), 2):
        new = wanted(ia, ib) - pairs
        if not new:
            continue
        tol = ((_stroke_pt(a) + _stroke_pt(b)) / 2.0 * dpi / 72.0
               + SERIES_CONTACT_PX)
        if gaps.gap(i, j, tol) <= tol:
            pairs |= new
    # Each stroke beside its nearest: what a reader tells it apart from where
    # nothing touches. A stroke whose every pair is already gated can add
    # none, so it is not searched: on 120 random walks in six hues every pair
    # is gated by the contact test above. Only a stroke that makes a pair is
    # a rival: a line's own dashed bounds touch it and are its own hue.
    hues = {h for _, _, ids in strokes for h in ids}
    for i, (_, _, ia) in enumerate(strokes):
        if wanted(ia, list(hues)) - pairs:
            rivals = [j for j, (_, _, ib) in enumerate(strokes)
                      if wanted(ia, ib)]
            for j in gaps.nearest(i, rivals):
                pairs |= wanted(ia, strokes[j][2])
    for a, pa, ia in strokes:
        tol = _stroke_pt(a) / 2.0 * dpi / 72.0 + SERIES_CONTACT_PX
        for polys, outline, ib in areas:
            new = wanted(ia, ib) - pairs
            if new and _enters(pa, polys, outline, tol):
                pairs |= new
    return pairs


def _on_page(px: np.ndarray | None, artist: Any, ax: Axes) -> np.ndarray | None:
    """The display vertices of `px` that `artist` draws: those inside the box
    it is clipped to, or all of them when it is not clipped. A clip path with
    no box, as on a polar axes, is read as the axes' box."""
    if px is None or not len(px) or not artist.get_clip_on():
        return px
    box = artist.get_clip_box() or ax.bbox
    return px[(px[:, 0] >= box.x0) & (px[:, 0] <= box.x1)
              & (px[:, 1] >= box.y0) & (px[:, 1] <= box.y1)]


class _StrokeGaps:
    """Distances between the vertices of densified strokes, each pair measured
    once and only as far as the question needs.

    `gap(i, j, bound)` is the smallest distance from a vertex of stroke `i` to
    one of stroke `j` when that is at most `bound`, and infinity otherwise. It
    is exact, with scipy (one `cKDTree` per stroke, built the first time the
    stroke is asked about) or without it (`_grid_gap`), so the pairs never
    depend on what is installed. The 256 sampled vertices per stroke this
    replaces sit about 1/255 of the stroke's length apart, more than
    `SERIES_CONTACT_PX`, the tie tolerance `nearest` applies, on a long stroke.
    """

    def __init__(self, pts: list[np.ndarray]) -> None:
        import numpy as np
        try:
            from scipy.spatial import cKDTree
        except ImportError:                  # optional, see `_box_blur`
            cKDTree = None
        self.kd = cKDTree
        self.pts = pts
        self.lo = [p.min(axis=0) for p in pts]
        self.hi = [p.max(axis=0) for p in pts]
        self.trees: dict[int, Any] = {}
        self.known: dict[tuple[int, int], tuple[float, float]] = {}
        self.inf = np.inf

    def gap(self, i: int, j: int, bound: float) -> float:
        key = (min(i, j), max(i, j))
        got, asked = self.known.get(key, (self.inf, -1.0))
        if got > bound and asked < bound:
            got = self._measure(i, j, bound)
            self.known[key] = (got, bound)
        return got if got <= bound else self.inf

    def _measure(self, i: int, j: int, bound: float) -> float:
        import numpy as np
        lo = np.maximum(self.lo[i], self.lo[j]) - bound
        hi = np.minimum(self.hi[i], self.hi[j]) + bound
        if np.any(lo > hi):
            return self.inf
        pa = self.pts[i][np.all((self.pts[i] >= lo) & (self.pts[i] <= hi),
                                axis=1)]
        if not len(pa):
            return self.inf
        if self.kd is None:
            pb = self.pts[j][np.all((self.pts[j] >= lo) & (self.pts[j] <= hi),
                                    axis=1)]
            return _grid_gap(pa, pb, bound) if len(pb) else self.inf
        if j not in self.trees:
            self.trees[j] = self.kd(self.pts[j])
        # The tree leaves out a neighbour exactly at its bound; the grid keeps
        # it. Asked a hair wider and cut here, both keep it.
        d, _ = self.trees[j].query(pa, k=1,
                                   distance_upper_bound=np.nextafter(bound, np.inf))
        found = float(d.min())
        return found if found <= bound else self.inf

    def nearest(self, i: int, among: list[int]) -> list[int]:
        """The strokes in `among` within `SERIES_CONTACT_PX` of the one
        nearest stroke `i`.

        The search is bounded before it starts. The closest pair among 32
        sampled vertices of each stroke is a distance two real vertices are
        apart, so the nearest stroke is no farther than that. Only strokes
        within that distance plus `SERIES_CONTACT_PX` are measured."""
        import numpy as np
        others = [j for j in among if j != i]
        if not others:
            return []
        own = self._sample(i)
        bound = min(float(np.hypot(*(own[:, None, :]
                                     - self._sample(j)[None, :, :]).T).min())
                    for j in others) + SERIES_CONTACT_PX
        found = {}
        for j in others:
            reach = np.maximum(0.0, np.maximum(self.lo[j] - self.hi[i],
                                               self.lo[i] - self.hi[j]))
            if float(np.hypot(*reach)) <= bound:
                found[j] = self.gap(i, j, bound)
        near = min(found.values())
        return [j for j, g in found.items() if g <= near + SERIES_CONTACT_PX]

    def _sample(self, i: int) -> np.ndarray:
        import numpy as np
        p = self.pts[i]
        return p[np.linspace(0, len(p) - 1, min(len(p), 32)).astype(int)]


def _grid_gap(pa: np.ndarray, pb: np.ndarray, bound: float) -> float:
    """The smallest distance between a vertex of `pa` and one of `pb` when it
    is at most `bound`, else infinity: `_StrokeGaps` without scipy, exact and
    bounded in memory.

    Cells `bound` wide, so two vertices within `bound` sit in the same or
    neighbouring cells. Each vertex of `pa` is paired only with the vertices of
    `pb` in its nine cells, and the pairs are measured `GRID_PAIR_CAP` at a time.
    A dense all-pairs block per chunk of `pa`, which this replaces, came to
    1.7GB per chunk on three noisy 20000-point lines."""
    import numpy as np
    origin = np.minimum(pa.min(axis=0), pb.min(axis=0))
    step = max(float(bound), 1e-9)
    ca = np.floor((pa - origin) / step).astype(np.int64)
    cb = np.floor((pb - origin) / step).astype(np.int64)
    width = int(max(ca[:, 1].max(), cb[:, 1].max())) + 3
    key_b = (cb[:, 0] + 1) * width + (cb[:, 1] + 1)
    order = np.argsort(key_b, kind="stable")
    key_b, pb = key_b[order], pb[order]
    best = np.inf
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            key_a = (ca[:, 0] + 1 + dx) * width + (ca[:, 1] + 1 + dy)
            first = np.searchsorted(key_b, key_a, side="left")
            count = np.searchsorted(key_b, key_a, side="right") - first
            has = np.flatnonzero(count)
            if not len(has):
                continue
            ends = np.cumsum(count[has])
            start = 0
            while start < len(has):
                stop = int(np.searchsorted(ends, (ends[start - 1] if start
                                                  else 0) + GRID_PAIR_CAP,
                                           side="right"))
                stop = max(stop, start + 1)
                rows = has[start:stop]
                n = count[rows]
                ia = np.repeat(rows, n)
                offset = np.arange(int(n.sum())) - np.repeat(
                    np.cumsum(n) - n, n)
                ib = np.repeat(first[rows], n) + offset
                d = pa[ia] - pb[ib]
                best = min(best, float(np.sqrt((d * d).sum(axis=1)).min()))
                start = stop
    return best if best <= bound else np.inf


def _area_px(artist: Any) -> tuple[list[np.ndarray], bool]:
    """The outlines an area artist draws, in display pixels, and whether it
    paints inside them (`_fills`). Only a painted outline is closed; an
    unfilled one is its stroke, and closing it would draw a chord.

    Each path goes through the transforms matplotlib draws it with. A patch
    takes its whole transform. A collection takes `_prepare_points`, the
    helper `Collection.draw` calls, which applies the non-affine part of the
    transform; then, as `RendererBase._iter_collection_raw_paths` and
    `_iter_collection` do, each path's own transform, the affine part, and
    its offset. `get_path_collection_extents`, which this replaces, applies
    only the affine part, and put a `fill_between` band on a log axis
    hundreds of pixels from where it is drawn. Its box also covered page a
    diagonal band never fills.
    """
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.transforms import Affine2D, IdentityTransform
    try:
        if not isinstance(artist, Collection):
            paths = [artist.get_transform().transform_path(artist.get_path())]
        else:
            master, offset_trf, offsets, raw = artist._prepare_points()
            per = artist.get_transforms()
            drawn = [raw[k % len(raw)].transformed(
                         (Affine2D(per[k % len(per)]) if len(per)
                          else IdentityTransform()) + master)
                     for k in range(max(len(raw), len(per)) if len(raw) else 0)]
            shift = (offset_trf.transform(offsets) if len(offsets)
                     else np.zeros((1, 2)))
            paths = [drawn[k % len(drawn)].transformed(
                         Affine2D().translate(*shift[k % len(shift)]))
                     for k in range(max(len(drawn), len(shift)) if drawn else 0)]
    except (ValueError, TypeError, AttributeError, RuntimeError):
        return [], False
    filled = _fills(artist)
    out = []
    for path in paths:
        for poly in path.to_polygons(closed_only=filled):
            # A list, not an array, for an unclosed path with no codes.
            poly = np.asarray(poly, dtype=float)
            poly = poly[np.isfinite(poly).all(axis=1)]
            if len(poly) >= 2:
                out.append(poly)
    return out, filled


def _fills(artist: Any) -> bool:
    """Whether an area artist paints its inside: a hatch, a collection's face
    (`_is_filled`), or a patch's fill in a colour that is not transparent."""
    from matplotlib.collections import Collection
    if getattr(artist, "get_hatch", lambda: None)():
        return True
    if isinstance(artist, Collection):
        return _is_filled(artist)
    return bool(artist.get_fill() and artist.get_facecolor()[3] > 0)


def _enters(stroke: np.ndarray, polys: list[np.ndarray],
            outline: np.ndarray | None, tol: float) -> bool:
    """Whether a stroke's densified vertices lie inside an area's painted
    outlines (`polys`) or within `tol` of the part of an outline that is
    drawn."""
    from matplotlib.path import Path
    if any(Path(p).contains_points(stroke).any() for p in polys):
        return True
    return (outline is not None and len(outline) > 0
            and _StrokeGaps([stroke, outline]).gap(0, 1, tol) <= tol)


def _dash(line: Any) -> Any:
    """A `Line2D`'s or `LineCollection`'s on-off dash sequence before
    linewidth scaling, or None for a solid line. `get_linestyle()` reports
    every dash tuple as '--', which made `(0, (4, 2))` and `(0, (1, 1))` one
    dash. The offset is dropped: it shifts a dash along the line without
    changing how it looks. A collection whose segments differ gives the tuple
    of their sequences. The private attributes are on matplotlib 3.8.4 and
    3.11.1; the style name stands in where they are missing."""
    def seq(pattern: Any) -> Any:
        dashes = pattern[1]
        return (None if dashes is None
                else tuple(round(float(x), 3) for x in dashes))

    patterns = getattr(line, "_us_linestyles", None)
    if patterns is not None:
        seqs = tuple(dict.fromkeys(seq(p) for p in patterns))
        return seqs[0] if len(seqs) == 1 else seqs
    pattern = getattr(line, "_unscaled_dash_pattern", None)
    if pattern is None:
        return str(line.get_linestyle())
    return seq(pattern)


def _second_channel(artist: Any, kind: str) -> tuple[Any, ...]:
    """What besides hue tells this artist's series apart: mark type, dash,
    marker shape and hatch. `_carried` compares two series by these.

    A marker is compared as the path it draws, on both sides. `scatter` keeps
    only the path and `plot` only the marker name, and comparing a name with a
    path called the same circle two markers."""
    import numpy as np
    from matplotlib.lines import Line2D
    from matplotlib.markers import MarkerStyle

    def shape(path: Any) -> tuple[float, ...]:
        return tuple(np.round(path.vertices, 3).ravel())

    hatch = getattr(artist, "get_hatch", lambda: None)() or None
    if isinstance(artist, Line2D):
        marker = artist.get_marker()
        drawn = None
        if not _no_marker(marker):
            style = MarkerStyle(marker)
            drawn = shape(style.get_path().transformed(style.get_transform()))
        return (kind, _dash(artist) if kind == "line" else None, drawn, hatch)
    if kind == "marks":
        paths = artist.get_paths()
        return (kind, None, shape(paths[0]) if len(paths) else None, hatch)
    if kind == "line":
        return (kind, _dash(artist), None, hatch)    # vlines, errorbar bars
    return (kind, None, None, hatch)


def _carried(a: dict[str, set[tuple[Any, ...]]],
             b: dict[str, set[tuple[Any, ...]]]) -> bool:
    """Whether something besides hue tells two series apart, given each one's
    `_second_channel`s by kind: they draw no kind in common, or in some kind
    both draw they share no channel. A line and its band in each of two hues,
    the lines dashed differently, are told apart by their lines; asking every
    artist to differ let the two plain bands cancel the dash."""
    shared = a.keys() & b.keys()
    return not shared or any(a[k].isdisjoint(b[k]) for k in shared)


def _channels(ax: Axes, artists: list[tuple[Any, str | None, str, list[str]]],
              ) -> dict[str, dict[str, set[tuple[Any, ...]]]]:
    """`{hex: {kind: {_second_channel, ...}}}` for one panel's `_data_artists`,
    which is what `_carried` compares."""
    channels: dict[str, dict[str, set[tuple[Any, ...]]]] = {}
    # Error bars are their own kind: plain in every series, filed as lines
    # they cancelled the dash or marker on the series' line.
    bars = _errorbar_bars(ax)
    for artist, _, kind, hexes in artists:
        key = "bars" if id(artist) in bars else kind
        for h in hexes:
            channels.setdefault(h, {}).setdefault(key, set()).add(
                _second_channel(artist, kind))
    return channels


def _separation(cp: Any, ax: Axes, distinct: list[str],
                artists: list[tuple[Any, str | None, str, list[str]]],
                ) -> tuple[list[str], list[str]]:
    """The two separation rows for one panel, as `(fails, notes)`.

    Each gated pair is measured on its own with `check_palette.pair_separation`,
    so the row can say which pair a second channel carries. A pair under
    `CVD_TARGET` that one carries is a note, not a failure: the constant's own
    comment makes secondary encoding mandatory below it, and the row's [FIX]
    asks for it. `NORMAL_FLOOR` is excused by nothing, as its comment says.
    `artists` is `_data_artists(ax)`, harvested once by the caller."""
    channels = _channels(ax, artists)
    measured = []
    for i, j in sorted(_gated_pairs(ax, distinct, artists)):
        a, b = distinct[i], distinct[j]
        carried = _carried(channels.get(a, {}), channels.get(b, {}))
        measured.append((a, b, cp.pair_separation(a, b), carried))
    if not measured:
        return [], []
    # Tritan is printed, never gated, and the number printed is the panel's
    # worst over the gated pairs, as one `check` call over the panel reported
    # it, not the tritan distance of whichever pair is worst under protan or
    # deutan.
    tritan = min(sep["tritan"] for _, _, sep, _ in measured)

    # Both clauses open "worst a vs b", so each is named for the vision it
    # measured; the palette table names them in its row labels instead.
    def cvd(a: str, b: str, sep: dict[str, Any]) -> str:
        return "CVD " + cp._cvd_detail(a, b, sep["cvd"], sep["cvd_kind"],
                              sep["cvd_severity"], tritan, fix=False)

    fails, notes = [], []
    # CVD: a pair under the target fails unless a second channel carries it.
    hard = [m for m in measured if m[2]["cvd"] < cp.CVD_TARGET and not m[3]]
    if hard:
        a, b, sep, _ = min(hard, key=lambda m: m[2]["cvd"])
        # `check_palette`'s remedy is for a list of hexes. Here the channels
        # the row can see are the ones worth naming.
        fails.append(cvd(a, b, sep)
                     + "  [FIX] separate the pair by dash, marker, hatch "
                       "or mark type as well as hue, and name both, or move "
                       "one of the pair")
    else:
        a, b, sep, _ = min(measured, key=lambda m: m[2]["cvd"])
        detail = cvd(a, b, sep)
        if sep["cvd"] < cp.CVD_TARGET:
            detail += (" - carried by a second channel (mark type, dash, "
                       "marker or hatch)")
        notes.append(detail)
    # Normal vision: excused by nothing.
    a, b, sep, _ = min(measured, key=lambda m: m[2]["normal"])
    detail = "normal vision " + cp._normal_detail(a, b, sep["normal"])
    (fails if sep["normal"] < cp.NORMAL_FLOOR else notes).append(detail)
    return fails, notes


def _faint_unnamed(
        fig: Figure,
        by_ax: dict[Axes, list[tuple[Any, str | None, str, list[str]]]]
) -> list[str]:
    """Series under `MARK_CONTRAST_MIN` that only a legend names, described.

    `check_palette` asks a direct label of these hues, because a legend leaves
    the reader matching a faint swatch to a faint curve. Read at full opacity:
    a band's own transparency is not the hue's. An outline that reaches the
    floor carries its fill. With no legend, `check_identity_channel` says it.
    A panel holding an image is skipped, since its ground is not one colour.
    Texts are matched to series as that row matches them.
    """
    panels = _all_axes(fig)
    if not any(lg.get_visible() for lg in _all_legends(fig)):
        return []
    labels: dict[str, set[str]] = {}
    ratios: dict[str, float] = {}
    for ax, artists in by_ax.items():
        if any(im.get_visible() for im in ax.images):
            continue
        behind = [255 * g for g in _ground_rgb(fig, ax)]
        for artist, label, _, hexes in artists:
            if not label:
                continue
            paints = [p for element in _paints(artist) for p in element]
            best = max((_contrast_255([255 * c for c in p[:3]], behind)
                        for p in paints), default=math.inf)
            for h in hexes:
                labels.setdefault(h, set()).add(label)
                ratios[h] = min(ratios.get(h, math.inf), best)
    if len(labels) < 2:
        return []
    texts = [t for ax in panels for t in ax.texts
             if t.get_visible() and str(t.get_text()).strip()]
    unnamed, spare = _unnamed_series(labels, texts)
    if len(unnamed) <= spare:
        return []
    return [f"{min(names)!r} in {h} at {_round_down(ratios[h]):.1f}:1"
            for h, names in labels.items()
            if ratios[h] < MARK_CONTRAST_MIN and min(names) in unnamed]


@_measured
def check_series_color(fig: Figure) -> tuple[bool | str, str]:
    """The hues actually drawn, put through the palette gates.

    Warns, rather than fails, on a series under 3:1 that only a legend names.

    The hole this closes: `check_palette.py` judges a list of hexes someone
    remembered to paste into a terminal, and this file never looked at color at
    all. A figure on matplotlib's default `tab10` cycle - whose orange and green
    measure CAM02-UCS dE 1.6 under protanopia, against a floor of 10.5 - passed
    every composition check
    clean. Two scripts in one project that never spoke.

    Only what is never legitimate is gated: separation under color blindness,
    and separation in normal vision. The lightness-band and chroma-floor rows
    are deliberately *not* applied to harvested colors. A black or gray series
    is legal - a reference curve, a control group - and failing it is precisely
    the noise that teaches people to skim past the row.

    Scoped per panel. The comparison, the hue count and the all-pairs mode are
    all asked of one axes at a time, because the panel is the unit a reader
    separates hues within - a figure-wide bag gated hues that never share a
    frame against each other.

    **A single-hue ordinal ramp is judged categorically here on purpose, and
    the standing complaint about it does not survive measurement.** The
    complaint is that this rejects every 4-step single-hue ramp, leaving
    ordered stacks unconditionally red. It does not. Measured on an ordered
    stacked bar chart, `#0c0c0c #595959 #a5a5a5 #f2f2f2` passes both separation
    rows, and so does a 3-step blue. What fails is a scheme whose steps are too
    close: ColorBrewer Blues 4 fails because `#eff3ff` and `#bdd7e7` are dE 9.5
    apart under protanopia, and `check_palette`'s *ordinal* rows fail the same
    end independently, for contrast against the surface. The row is asking for
    wider steps, which is what its own advice says, and that is achievable.

    There is a real ceiling underneath, worth stating rather than leaving to be
    rediscovered: one hue has a finite lightness range and the adjacent floors
    want about 21 dE, so a single-hue ordinal encoding runs out of room at five
    steps even in grey.

    The exemption was built and thrown away, which is the part to keep.
    Detecting "these hues are a ramp" and swapping in the ordinal rows sounds
    obvious, and at these lengths a colour-only detector is a coin flip:
    reaching past `cmap_kind`'s `CMAP_QUALITATIVE_N` guard to the underlying
    monotone-lightness test calls random draws from an
    Okabe-Ito/tab10/Set2/Dark2 pool a ramp about **2/k!** of the time, which is
    just the chance that k arbitrary colours come out sorted - 35% at three
    steps and 10% at four. Each false positive silently disables the CVD
    separation gate, which is the only reason this row exists. That guard is a
    decision, not an oversight. `check_series_color`'s four
    `single_hue`/`ramp_detector` tests pin both halves.

    The escape hatch `_data_colors_by_axes` documents - draw an ordinal ramp as
    `c=values, cmap=...` and it is read as the value it is - is genuinely
    unavailable to a stacked bar chart, which has no colormap route. That is
    the grain of truth in the complaint, and the answer to it is to step the
    ramp wider rather than to guess at intent from four hexes.
    """
    artists_by_ax = _data_artists_by_axes(fig)
    by_ax = {ax: _flatten(artists) for ax, artists in artists_by_ax.items()}
    if not by_ax:
        return True, NOTHING_TO_CHECK + "no categorical series colors"

    fails: list[str] = []
    notes: list[str] = []
    cp: Any = _sibling("check_palette")
    if cp is None:
        notes.append("check_palette.py is not importable beside this file, "
                     "so separation went unchecked")
    else:
        # Vendored one file at a time, the sibling can be older than this file.
        missing = [n for n in ("pair_separation", "_cvd_detail",
                               "_normal_detail") if not hasattr(cp, n)]
        if missing:
            notes.append("check_palette.py beside this file has no "
                         + ", ".join(missing)
                         + ", so separation went unchecked")
            cp = None

    # Each finding is tagged with its panel, and a finding several panels share
    # is said once with all of them named: two panels drawing one pair printed
    # the same clauses twice, with nothing to say which panel was which.
    panel = {ax: i for i, ax in enumerate(_all_axes(fig))}
    found: dict[tuple[bool, str], list[int | str]] = {}

    for ax, items in by_ax.items():
        distinct = list(dict.fromkeys(h for h, _, _ in items))
        ax_fails: list[str] = []
        ax_notes: list[str] = []

        if len(distinct) > MAX_SERIES_HUES:
            ax_fails.append(f"{len(distinct)} distinct data hues in one panel, "
                         f"theme has {MAX_SERIES_HUES}  [FIX] fold the tail into "
                         "'Other' or facet")

        # One hue carrying two identities is what a seventh series looks like
        # once the cycler wraps: matplotlib reuses slot 1 without complaint and
        # the legend confidently lists both. Narrowed to labels on artists of the
        # *same kind*: a wrap reuses one artist type, whereas a band, its mean
        # line and its points in one hue is one series shown three ways, each
        # legitimately labelled. Keyed on kind, that reads as one identity.
        by_hue_kind: dict[Any, set[Any]] = {}
        for h, label, kind in items:
            if label:
                by_hue_kind.setdefault((h, kind), set()).add(label)
        for (h, kind), labels in sorted(by_hue_kind.items()):
            if len(labels) > 1:
                ax_fails.append(f"{h} carries {len(labels)} identities "
                             f"{sorted(labels)} on {kind} artists"
                             "  [FIX] set an explicit color per series, or facet"
                             "  [WHY] the color cycle wrapped")

        if len(distinct) >= 2 and cp is not None:
            fails_ax, notes_ax = _separation(cp, ax, distinct,
                                             artists_by_ax[ax])
            ax_fails += fails_ax
            ax_notes += notes_ax

        for failed, texts in ((True, ax_fails), (False, ax_notes)):
            if texts:
                found.setdefault((failed, "; ".join(texts)), []).append(
                    panel.get(ax, "?"))

    for (failed, text), where in found.items():
        tagged = ", ".join(f"ax{i}" for i in where) + ": " + text
        (fails if failed else notes).append(tagged)

    max_per_panel = max(
        (len(list(dict.fromkeys(h for h, _, _ in items)))
         for items in by_ax.values()), default=0)
    head = f"up to {max_per_panel} data hues per panel"
    faint = _faint_unnamed(fig, artists_by_ax)
    advice = (f"under {MARK_CONTRAST_MIN}:1 on the ground and named only in "
              f"the legend: {', '.join(faint[:4])}  [FIX] label each at the "
              "mark  [WHY] a legend leaves the reader matching a faint swatch "
              "to a faint mark") if faint else ""
    if fails:
        return False, f"{head}; " + "; ".join(fails + [advice] * bool(faint))
    if cp is None:
        # The hue-count and identity-collision checks above ran; separation,
        # the reason this row exists, did not. A pass would say otherwise.
        return "warn", (DID_NOT_RUN + f"{head}; " + "; ".join(notes)
                        + "  [FIX] copy check_palette.py in beside it, or "
                        "install the package"
                        + (f"; {advice}" if faint else ""))
    if faint:
        return "warn", f"{head}; " + "; ".join(notes + [advice])
    if max_per_panel < 2 and not notes:
        return True, NOTHING_TO_CHECK + f"{head}, so no pair to separate"
    return True, f"{head}; " + ("; ".join(notes) if notes else "nothing to compare")


# --- structure --------------------------------------------------------------

def _has_data(ax: Axes) -> bool:
    return any(a.get_visible() for a in
               list(ax.lines) + list(ax.patches)
               + list(ax.collections) + list(ax.images))


def check_dual_axis(fig: Figure) -> tuple[bool | str, str]:
    """Two data scales in one frame: axes at the same position, both drawing
    data. `twinx` and `twiny` both land here.

    Both scales are set by the author, so the crossing point of the two curves
    is an artifact of the limits chosen rather than anything in the data. Move
    the limits and the story changes; a reader cannot tell that from the figure.

    The escape hatch is the one legitimate case: a *pure unit relabel* - degrees
    C against degrees F, eV against nm - where the twin is furniture and carries
    no data of its own. So the discriminator is data on both, not a shared
    frame, which keeps the gate off `secondary_yaxis` and off correct work.
    """
    pairs = []
    axes = _all_axes(fig)
    for i, j in itertools.combinations(range(len(axes)), 2):
        a, b = axes[i], axes[j]
        if any(abs(x - y) > FRAME_TOL for x, y in
               zip(a.get_position().bounds, b.get_position().bounds)):
            continue
        if _has_data(a) and _has_data(b):
            pairs.append(f"ax{i}+ax{j}")
    if not pairs:
        return True, "one data scale per frame"
    # "two scales", not "two y scales": `twiny` lands here on exactly the same
    # argument, and naming the wrong axis sends the reader looking for a defect
    # on the one that is fine.
    return False, (f"two data scales sharing a frame: {', '.join(pairs)}  [FIX] "
                   "the crossing point is set by the limits, not the data. Two "
                   "panels, small multiples, or index both to a common base")


# How many rectangles standing on one baseline are enough to call them bars.
# Two is a real chart - before and after - and the constraints below are what
# keep the count this low: the rectangles have to be plain `Rectangle`, drawn
# in data space, unrotated, standing on a shared edge, and *varying* along the
# other axis. That last one is what a bar is: length encodes the value. It also
# excludes the two shapes most likely to be mistaken for bars, a single-row
# heatmap and a rug, both of which are equal-length by construction.
FORM_BAR_MIN_PATCHES = 2

# A shared baseline is shared to within this fraction of the axis span. Bars
# built by hand from a loop over floats do not always land on the same bit
# pattern, and a baseline is a drawing decision rather than a measurement.
FORM_BAR_BASELINE_TOL = 1e-6


def _bar_rects(ax: Axes) -> list[Any]:
    """The rectangles on `ax` that could be bars, by four exact constraints.

    - `type(p) is Rectangle` exactly. `FancyBboxPatch` is not a subclass, so an
      annotation's background box is already out, and being strict keeps a
      future subclass from arriving as a bar.
    - drawn in data space. `axvspan` and `axhspan` are `Rectangle`s too, and a
      pair of shaded bands shares a baseline and varies in extent, which is
      every other test here. They are drawn in a blended transform instead, so
      `get_data_transform()` is not `ax.transData` and they never reach the
      rest of this. `test_a_shaded_span_is_not_a_bar` pins that.
    - unrotated, because a rotated rectangle has no baseline to stand on.
    - visible, with finite geometry. A bar for a missing value is NaN high,
      draws nothing, and has no edge to compare.

    `ax.bar` puts its rectangles here too, so this reaches the container
    spelling and the hand-drawn one alike.
    """
    from matplotlib.patches import Rectangle

    return [p for p in ax.patches
            if type(p) is Rectangle
            and p.get_visible()
            and all(math.isfinite(v) for v in (p.get_x(), p.get_y(),
                                               p.get_width(), p.get_height()))
            and p.get_data_transform() is ax.transData
            and not abs(getattr(p, "get_angle", lambda: 0.0)() or 0.0) > 0.0]


def _bar_axis(ax: Axes, vertical: bool) -> tuple[Callable, Callable, Callable,
                                                 tuple[float, float]]:
    """`(base_of, span_of, cross_of, lim)` for one bar direction."""
    if vertical:
        return (lambda p: p.get_y(), lambda p: p.get_height(),
                lambda p: (p.get_x(), p.get_width()), ax.get_ylim())
    return (lambda p: p.get_x(), lambda p: p.get_width(),
            lambda p: (p.get_y(), p.get_height()), ax.get_xlim())


def bars_rest_on_a_shared_edge(ax: Axes, vertical: bool) -> bool:
    """Whether these bars stand on one edge or each carries its own offset.

    What separates a bar chart from a Gantt chart or a waterfall, and the only
    thing `check_form` needs to know once a `BarContainer` has already said
    these are bars.

    A bar chart's lengths are all measured from one edge, so cutting that edge
    misstates every one of them. A Gantt bar's length is a duration and its
    position is a start date; a waterfall segment's length is a delta and its
    base is the running total. Neither is measured from the axis edge, so
    neither has a baseline to truncate, and the row's own advice, to start the
    axis at zero, is not actionable against them.

    The shared edge is the modal one rather than a unanimous one, so a stacked
    chart is read by its bottom row rather than not at all. On its own that is
    too loose: a four-step waterfall had two segments land on the same edge by
    arithmetic. So every rectangle off the modal edge has to *stand on* the top
    of another one in its own column, which is what stacking is and what
    floating is not. "In its column" means its centre lies inside the other's
    width: a stack's layers need not have equal widths, and positions computed
    two ways differ in the last bit.

    This is deliberately narrower than the detection path that reads a heap of
    loose rectangles, which has to decide whether they are a bar chart *at all*
    and carries two guards for that: at least `FORM_BAR_MIN_PATCHES` of them,
    and more than one distinct length. Both are right for detection and wrong
    once a container has already answered the question. A single truncated bar
    and a row of equal truncated bars are bar charts on the container's own
    word, and they still misstate their values; measured, both pass
    `check_form` if the detection guards are reused for this question.

    Args:
        ax: The panel.
        vertical: The bar direction, from the container.

    Returns:
        True when the bars share a baseline, including by stacking on it, and
        when there is nothing here to judge.
    """
    rects = _bar_rects(ax)
    if not rects:
        return True                          # the container's word stands
    base_of, span_of, cross_of, lim = _bar_axis(ax, vertical)
    lo, hi = lim
    tol = abs(hi - lo) * FORM_BAR_BASELINE_TOL
    if not tol:
        return True
    key, _ = Counter(round(base_of(p) / tol) for p in rects).most_common(1)[0]

    # By rounded top, so a histogram of n bars is not n^2 comparisons.
    tops: dict[int, list[tuple[float, float, float]]] = {}
    for p in rects:
        top = base_of(p) + span_of(p)
        side, width = cross_of(p)
        tops.setdefault(round(top / tol), []).append(
            (top, min(side, side + width), max(side, side + width)))

    def grounded(p: Any) -> bool:
        base = base_of(p)
        if abs(base - key * tol) <= tol:
            return True
        side, width = cross_of(p)
        centre = side + width / 2
        slot = round(base / tol)
        return any(abs(base - top) <= tol and left <= centre <= right
                   for k in (slot - 1, slot, slot + 1)
                   for top, left, right in tops.get(k, ()))

    return all(grounded(p) for p in rects)


def _bars_from_zero(ax: Axes, con: Any, vertical: bool) -> bool:
    """Whether every bar in this container is measured from zero.

    `bars_rest_on_a_shared_edge` reads the whole panel, so floating bars beside
    an ordinary series answer for both. A container whose own bars all start at
    zero is cut by a truncated axis whatever else is drawn. A container of
    zero-length bars, as drawn for a legend entry, encodes nothing.
    """
    own = {id(p) for p in con}
    rects = [p for p in _bar_rects(ax) if id(p) in own]
    base_of, span_of, _, lim = _bar_axis(ax, vertical)
    tol = abs(lim[1] - lim[0]) * FORM_BAR_BASELINE_TOL
    return (any(span_of(p) for p in rects)
            and all(abs(base_of(p)) <= tol for p in rects))


def _baselined_bars(ax: Axes) -> str | None:
    """`"vertical"`, `"horizontal"` or None: bars drawn as raw patches.

    `ax.bar` leaves a `BarContainer` and `check_form` reads it. The same
    figure drawn with `ax.add_patch(Rectangle(...))` leaves nothing but
    patches, and carried a truncated baseline past the gate. Matplotlib is not
    the only thing that draws bars this way: a script building a chart by hand
    does, and so does any library that lays out its own geometry.

    Four constraints, each closing a specific thing that is not a bar chart.
    Three of them are `_bar_rects`; the fourth is standing on a *shared* edge
    and varying along the other one, which is `bars_rest_on_a_shared_edge`.

    Two further guards belong to detection alone and are the reason this is a
    separate function rather than the shared-edge test with an orientation
    bolted on. At least `FORM_BAR_MIN_PATCHES` rectangles have to stand on the
    edge, and their lengths have to differ: equal-length rectangles on a common
    edge encode nothing by length, and are a rug, a single-row heatmap or a row
    of swatches. Neither guard is right once a `BarContainer` has already said
    these are bars, which is what `bars_rest_on_a_shared_edge` documents.

    The shared-edge test is also what keeps this off the offset baselines that
    are an open argument rather than a defect. A Gantt chart shares no edge at
    all, and a waterfall's segments neither share one nor sit on each other, so
    neither reaches a verdict here.

    Returns:
        The bar direction, or None when these patches are not bars.
    """
    rects = _bar_rects(ax)
    if len(rects) < FORM_BAR_MIN_PATCHES:
        return None

    for direction in ("vertical", "horizontal"):
        vertical = direction == "vertical"
        base_of, span_of, _, lim = _bar_axis(ax, vertical)
        lo, hi = lim
        tol = abs(hi - lo) * FORM_BAR_BASELINE_TOL
        if not tol:
            continue

        bases = [base_of(p) for p in rects]
        key, count = Counter(round(b / tol) for b in bases).most_common(1)[0]
        if count < FORM_BAR_MIN_PATCHES:
            continue

        standing = [p for b, p in zip(bases, rects) if round(b / tol) == key]
        if len({round(span_of(p), 12) for p in standing}) < 2:
            continue

        if bars_rest_on_a_shared_edge(ax, vertical):
            return direction
    return None


def _scale_holds_zero(axis: Any) -> bool:
    """Whether this axis could show zero, and so whether leaving it out was a
    choice. Asked of the scale rather than read off its name, so `symlog`,
    `asinh` and a project's own scale are answered too.

    Both questions are needed. A log scale clips zero to a finite number, and
    only its limits refuse it; a `function` scale built on `np.log` accepts zero
    as a limit, and only its transform refuses it.
    """
    import numpy as np
    low, _ = axis.limit_range_for_scale(0.0, 1.0)
    with np.errstate(all="ignore"):
        at_zero = axis.get_transform().transform(np.array([0.0]))
    return low == 0 and bool(np.isfinite(at_zero).all())


@_measured
def check_form(fig: Figure) -> tuple[bool | str, str]:
    """The mechanical subset of form choice - the three cases where the form is
    wrong no matter what the data is: a pie or donut (any `Wedge`), a 3D axes,
    and bars standing on a shared baseline along an axis that could show zero
    and stops short of it. `references/choosing-a-form.md` carries the
    judgement calls this cannot make.

    Returns False naming each case found, else True.
    """
    from matplotlib.container import BarContainer
    from matplotlib.patches import Wedge

    bad = []
    for i, ax in enumerate(_all_axes(fig)):
        if any(isinstance(p, Wedge) for p in ax.patches):
            bad.append(f"ax{i} pie/donut  [FIX] draw a dot plot or a bar chart"
                       "  [WHY] both are read as position, which is judged more "
                       "accurately than angle or area")
        if hasattr(ax, "get_zlim"):
            bad.append(f"ax{i} 3D  [FIX] facet, or use color for the third "
                       "variable  [WHY] perspective distorts the encoding and "
                       "hides data")
        bars: dict[str, list[Any]] = {}
        for con in getattr(ax, "containers", []):
            if isinstance(con, BarContainer):
                bars.setdefault(getattr(con, "orientation", None) or "vertical",
                                []).append(con)
        # Bars drawn by hand leave no container behind, so the patches are read
        # directly when there is none. Same verdict either way, which is the
        # point: the two spellings draw the identical figure.
        if not bars:
            drawn = _baselined_bars(ax)
            directions = [drawn] if drawn else []
        # A container says these are bars; it does not say they stand on a
        # baseline. `ax.barh(left=...)` draws a Gantt chart and
        # `ax.bar(bottom=...)` draws a waterfall, and each bar there carries
        # its own offset, so there is no shared edge for a truncated axis to
        # cut. `_baselined_bars` excludes both on the hand-drawn route.
        else:
            directions = [
                d for d, cons in bars.items()
                if bars_rest_on_a_shared_edge(ax, d == "vertical")
                or any(_bars_from_zero(ax, c, d == "vertical") for c in cons)]

        for direction in directions:
            vertical = direction == "vertical"
            lim = ax.get_ylim() if vertical else ax.get_xlim()
            scaled = ax.yaxis if vertical else ax.xaxis
            # A log axis cannot include zero, so a log bar chart is truncated by
            # construction and this gate has nothing to say about it.
            # Negative bars hang from zero too, so an axis that stops short of
            # zero from below cuts them the same way.
            # Within the tolerance a base is read with: `0.1 + 0.2 - 0.3` is
            # 5.6e-17, and is zero on the page.
            tol = abs(lim[1] - lim[0]) * FORM_BAR_BASELINE_TOL
            if ((min(lim) > tol or max(lim) < -tol)
                    and _scale_holds_zero(scaled)):
                axis = "y" if vertical else "x"
                edge = min(lim) if min(lim) > 0 else max(lim)
                bad.append(
                    f"ax{i} bars on a truncated {axis} axis (stops at "
                    f"{edge:.4g}, short of zero): bar length encodes the value, "
                    "so a cut baseline misstates every ratio  [FIX] start "
                    "the axis at zero; if zero is not meaningful, use a dot "
                    "plot")
    if not bad:
        return True, "no pie, no 3D, no truncated bar baseline"
    return False, "; ".join(bad)


def _unnamed_series(labels: dict[str, set[str]],
                    texts: Sequence[Any]) -> tuple[list[str], int]:
    """`(names, spare)`: the series no text names, and how many texts name none.

    A text names a series when it carries the label as a word, is itself part of
    the label, or is drawn in the series' hue. `labels` is `{hex: labels}`, and
    one hue's artists are one series: naming the curve names its band.
    """
    from matplotlib.colors import to_hex

    def flat(s: Any) -> str:
        return " ".join(str(s).split()).casefold()

    def holds(whole: str, part: str) -> bool:
        return re.search(rf"(?<!\w){re.escape(part)}(?!\w)", whole) is not None

    words = [(flat(t.get_text()), to_hex(t.get_color())) for t in texts]
    used: set[int] = set()
    unnamed: dict[tuple[str, ...], str] = {}
    for hue, names in labels.items():
        hits = {i for i, (text, color) in enumerate(words)
                if color == hue
                or any(holds(text, flat(n))
                       or (len(text) > 2 and holds(flat(n), text))
                       for n in names)}
        used |= hits
        if not hits:
            unnamed.setdefault(tuple(sorted(names)), min(names))
    return list(unnamed.values()), len(words) - len(used)


def check_identity_channel(fig: Figure) -> tuple[bool | str, str]:
    """Series the figure draws in different hues and never names.

    A warning rather than a gate, and the reason is honesty about what the
    script can see. A text that names a series by its label or its hue is a
    direct label. A text that does neither may still be one, worded differently
    from the `label=` it stands for, so it is counted against the series left
    over: one stray "n = 12" does not name two curves, and two unrelated notes
    are still taken for two labels.
    """
    labels: dict[str, set[str]] = {}
    for h, label in _data_colors(fig):
        if label:
            labels.setdefault(h, set()).add(label)
    if len(labels) < 2:
        return True, NOTHING_TO_CHECK + "fewer than two identified series"
    panels = _all_axes(fig)
    if _all_legends(fig):
        return True, f"{len(labels)} series, legend present"
    texts = [t for ax in panels for t in ax.texts
             if t.get_visible() and str(t.get_text()).strip()]
    unnamed, spare = _unnamed_series(labels, texts)
    if not unnamed:
        return True, f"{len(labels)} series, each named by a direct label"
    if len(unnamed) <= spare:
        return True, f"{len(labels)} series, in-axes text (assumed direct labels)"

    channels: dict[str, dict[str, set[tuple[Any, ...]]]] = {}
    for ax, artists in _data_artists_by_axes(fig).items():
        for h, kinds in _channels(ax, artists).items():
            for kind, seen in kinds.items():
                channels.setdefault(h, {}).setdefault(kind, set()).update(seen)
    carried = all(_carried(channels[a], channels[b])
                  for a, b in itertools.combinations(labels, 2))
    apart = ("told apart by more than hue, but not named" if carried
             else "told apart by hue alone")
    missing = ("no text in the axes" if not texts else
               "no text in the axes naming " + ", ".join(map(repr, unnamed[:4])))
    return "warn", (f"{len(labels)} series {apart} - no legend and {missing}"
                    "  [FIX] add direct labels rather than a legend: they remove "
                    "the match-the-swatch step, and orange and sky blue are "
                    "under 3:1 on white, where that step is hardest")


def _densify_px(pts: np.ndarray) -> np.ndarray | None:
    """Display-space vertices with no gap over 2px, per run of finite ones.

    Vertices alone are not enough on a sparsely sampled stroke: two points 200px
    apart say nothing about the line between them, and that line is what the
    label actually lands next to.

    A break in the data is a break in the stroke, and the two sides of it are
    not joined on the page. The first version dropped non-finite vertices and
    then densified across what was left, which bridges every gap: a 100-point
    sine with `y[40:60] = nan` came back with 326 invented points strung across
    the hole, and `check_label_attribution` measured a label against a curve
    that is not there. Masked arrays land here the same way, because `Line2D`
    fills a masked input with NaN on recache. Densify per run of consecutive
    finite vertices instead.
    """
    import numpy as np
    finite = np.flatnonzero(np.isfinite(pts).all(axis=1))
    if not len(finite):
        return None
    out = []
    for run in np.split(finite, np.flatnonzero(np.diff(finite) != 1) + 1):
        seg = pts[run]
        if len(seg) < 2:
            out.append(seg)
            continue
        step = seg[1:] - seg[:-1]
        counts = np.maximum(1, np.ceil(np.hypot(step[:, 0], step[:, 1]) / 2.0)
                            ).astype(int)
        out.extend(p + (np.arange(k) / k)[:, None] * d
                   for p, d, k in zip(seg[:-1], step, counts))
        out.append(seg[-1:])
    return np.vstack(out)


def _drawstyle_xy(line: Any) -> np.ndarray:
    """A line's data vertices after its drawstyle, which is the shape drawn.

    `get_xydata` returns what was passed in. `ax.step` keeps those same points
    and draws a staircase through them, so densifying the raw vertices lays the
    harvested geometry along the diagonal chord of each riser. Measured on a
    six-point square wave: 836 harvested points, 785 of them on blank page.

    matplotlib expands the drawstyle in `Line2D._transform_path`, using the
    `pts_to_*step` helpers in `matplotlib.cbook`. Those are read here rather
    than reimplemented, because a staircase written twice is a staircase that
    can disagree with itself. The read is asserted in the suite: if a matplotlib
    release moves them, that goes red rather than quietly reverting every step
    plot to its chords.
    """
    import numpy as np
    xy = np.asarray(line.get_xydata(), dtype=float)
    style = str(line.get_drawstyle() or "default")
    if style == "default" or xy.ndim != 2 or len(xy) < 2:
        return xy
    from matplotlib import cbook
    fn = {"steps": cbook.pts_to_prestep,
          "steps-pre": cbook.pts_to_prestep,
          "steps-mid": cbook.pts_to_midstep,
          "steps-post": cbook.pts_to_poststep}.get(style)
    if fn is None:
        return xy
    return np.column_stack(fn(xy[:, 0], xy[:, 1]))


def _polyline_px(line: Any, ax: Axes) -> np.ndarray | None:
    """A `Line2D`'s stroke in display space, drawstyle expanded and densified.

    Through the line's own transform, as `_path_px` does: `axvline` and
    `axhline` draw in a blended one, and read through `transData` an
    `axvline`'s stroke spans data y 0 to 1 rather than the panel."""
    import numpy as np
    from matplotlib.lines import Line2D
    if not isinstance(line, Line2D):
        # A `LineCollection` (`vlines`, errorbar bars) keeps its strokes as
        # paths and has no `get_xydata`.
        return _path_px(line, ax)
    xy = _drawstyle_xy(line)
    if xy.ndim != 2 or len(xy) == 0:
        return None
    return _densify_px(np.asarray(line.get_transform().transform(xy),
                                  dtype=float))


def _path_px(artist: Any, ax: Axes) -> np.ndarray | None:
    """A path-drawn collection's outline in display space.

    `step`, `stackplot` and contour sets put their geometry in paths rather than
    in offsets, so the offsets branch returned nothing for them and a label on a
    stacked band or in a contour field was invisible to the attribution gate
    twice over: the band could not own a label, and it could not be the
    neighbour that made one ambiguous.

    `Path.to_polygons` is what turns codes into vertex runs. Reading
    `path.vertices` directly would take the dummy vertex a CLOSEPOLY carries and
    the jump a MOVETO makes as points on the stroke, which is the same bridging
    defect NaN handling exists to avoid, one level down.
    """
    import numpy as np
    transform = artist.get_transform()
    runs = []
    for path in artist.get_paths():
        if not len(path.vertices):
            continue
        for poly in path.to_polygons(closed_only=False):
            if len(poly) < 1:
                continue
            got = _densify_px(np.asarray(transform.transform(poly),
                                         dtype=float))
            if got is not None and len(got):
                runs.append(got)
    if not runs:
        return None
    return np.vstack(runs)


def _is_filled(artist: Any) -> bool:
    """Whether a collection paints its interior rather than only its outline.

    A `LineCollection` and an unfilled contour set report no face colours at
    all; `stackplot`, `fill_between` and `contourf` report one per path.
    """
    import numpy as np
    try:
        faces = np.asarray(artist.get_facecolor(), dtype=float)
    except Exception:
        return False
    return bool(faces.ndim == 2 and len(faces) and faces[:, 3].max() > 0)


def _series_px(artist: Any, ax: Axes) -> np.ndarray | None:
    """The positions one series actually put on the page, in display pixels.

    A `Line2D` that draws a stroke gets densified. A scatter is a set of marks
    and is already the answer, so its offsets go through the transform its own
    collection uses rather than through `ax.transData`, which is the same
    transform on an ordinary axes and is not on one with an offset transform of
    its own.

    A `Line2D` that draws no stroke is marks too, and is read as marks. It has
    no chords, so densifying one invents a polyline joining marks the figure
    never connected, which is the failure `_densify_px`'s docstring warns about
    and `_marks_px` already exists to avoid one gate over. `_artist_kind` is the
    discriminator in both places. The cost of getting this wrong is not only a
    wrong verdict: `gallery.orbit` draws 168,000 points as `linestyle="none",
    marker=","` in scattered order, and densifying to a 2px gap returned
    10,308,917 of them, 157 MB, 61x the input, which is most of what an
    `audit()` of that figure peaked at. Markers are read from the raw vertices
    rather than through `_drawstyle_xy` because matplotlib draws them there:
    "Markers *must* be drawn ignoring the drawstyle" (`lines.py`, `Line2D.draw`).

    A scatter is recognised by carrying sizes, the same discriminator
    `check_overplotting` uses. Everything else with paths is read as paths.
    `fill_between` and the other `PolyCollection`s report a single zero offset
    and no sizes; taking that at face value would plant a phantom series at data
    (0, 0) in every figure with a shaded band in it.

    Filled collections are harvested like any other. A filled region is often a
    band bound to somebody else's curve - a confidence interval, a shaded span -
    and a band lies on top of the curve it belongs to, so counting it as a rival
    fails the label on every curve that wears one. That is handled where it
    belongs, by `_encloses` at the point rivals are chosen, and not here by
    refusing to see the band at all.

    Requiring a fill to carry a legend-visible label was tried here first and
    did not work. A band labelled for the legend, which is the normal reason to
    label one, went straight back to failing its own curve: `plot(label=
    "signal")` under `fill_between(label="95% CI")` with the word "signal"
    printed on the curve returned "0px from its own curve and 0px from another".
    Whether a band is a rival is a question about geometry, and the label is not
    evidence about geometry.
    """
    from matplotlib.lines import Line2D
    import numpy as np
    if isinstance(artist, Line2D):
        if _artist_kind(artist) == "marks":
            pts = _marks_px(artist, ax)
            if pts is None:
                return None
            pts = pts[np.isfinite(pts).all(axis=1)]
            return pts if len(pts) else None
        return _polyline_px(artist, ax)
    try:
        if len(getattr(artist, "get_sizes", lambda: [])()):
            # A masked offset draws no mark; `np.asarray` keeps its value.
            offsets = np.ma.filled(
                np.ma.asarray(artist.get_offsets(), dtype=float), np.nan)
            transform = (artist.get_offset_transform()
                         if hasattr(artist, "get_offset_transform")
                         else ax.transData)
            pts = transform.transform(offsets)
            if pts.ndim != 2 or not len(pts):
                return None
            return pts[np.isfinite(pts).all(axis=1)]
        if not hasattr(artist, "get_paths"):
            return None
        return _path_px(artist, ax)
    except Exception:
        return None


def _legend_text_ids(fig: Figure) -> set[int]:
    """Ids of every Text that belongs to a legend: figure-, subfigure- or
    axes-level.

    A legend is a lookup key placed *away* from the curves by design, so its
    entries can never pass a proximity check - and they slip past the `t.axes is
    ax` guard, because a legend child's `.axes` resolves to the parent axes. The
    attribution check has to drop them explicitly or it fails every figure that
    keeps a legend."""
    return {id(t) for lg in _all_legends(fig) for t in lg.get_texts()}


def _box_distance(bb: Any, pts: np.ndarray) -> float:
    """Shortest distance from a text's box to any point on a polyline, in px.
    Zero when the stroke passes under the text."""
    import numpy as np
    if len(pts) == 0:
        return float('inf')
    dx = np.maximum.reduce([bb.x0 - pts[:, 0], pts[:, 0] - bb.x1,
                            np.zeros(len(pts))])
    dy = np.maximum.reduce([bb.y0 - pts[:, 1], pts[:, 1] - bb.y1,
                            np.zeros(len(pts))])
    return float(np.min(np.hypot(dx, dy)))


def _encloses(artist: Any, pts: np.ndarray) -> bool:
    """Whether a filled region holds essentially all of another series' ink.

    This is what tells a band apart from a rival, and it is the relation the
    reader is using: ink drawn *inside* a region is that region's own, so a
    curve under its confidence band is not two series competing for one label.
    Geometric, so it holds whether or not the band was labelled for a legend.

    `SERIES_ENCLOSED_FRAC` is measured, not chosen. Two neighbouring
    `stackplot` bands share a dividing edge, so each holds part of the other's
    outline and they must stay rivals; over 200 random stackplots, of two to
    five bands each and including degenerate near-flat ones, the largest such
    reading was 43.9%. A `fill_between` band drawn over its curve's whole range
    reads 100.0%. The floor sits between them with the wider margin on the side
    that would break a figure: at 0.7 the adjacency ceiling is clear by a factor
    of 1.6, and a rival wrongly dismissed is a defect shipped, where a band
    wrongly kept is a false failure the author can see is false.

    The residual is a band covering only part of its curve, which reads in
    proportion: 88.1% over nine tenths of the range, 48.3% over half. Below the
    floor those go back to failing the label on the curve they belong to. Not
    fixed here, and worth fixing only with a figure that actually does it.
    """
    import numpy as np
    if not _is_filled(artist) or pts is None or not len(pts):
        return False
    try:
        transform = artist.get_transform()
        inside = np.zeros(len(pts), dtype=bool)
        for path in artist.get_paths():
            # `path.transformed(t)`, not `contains_points(pts, transform=t)`.
            # The keyword form hands the C containment test only the
            # transform's AFFINE part, so on a log axis the outline is tested
            # at the wrong coordinates and every point reads as outside, with
            # nothing raised. `Path.transformed` applies the whole transform.
            inside |= path.transformed(transform).contains_points(pts)
        return bool(inside.mean() >= SERIES_ENCLOSED_FRAC)
    except Exception:
        # Geometry that cannot be tested for containment is not evidence of a
        # band, so the two stay rivals and the gate keeps judging them.
        return False


def _series_distance(artist: Any, bb: Any, pts: np.ndarray) -> float:
    """How far a label's box is from one series, in px.

    For a stroke or a set of marks that is the distance to the nearest ink. For
    a filled region it is zero anywhere inside it, because the region's ink is
    its interior and a label printed on a band belongs to that band.

    Boundary distance alone gets adjacent bands exactly wrong. `stackplot`
    hands neighbouring bands the same dividing edge, so a label inside the upper
    band is the same distance from the lower band's outline as from its own, and
    every stacked label reads as ambiguous.
    """
    centre = ((bb.x0 + bb.x1) / 2.0, (bb.y0 + bb.y1) / 2.0)
    if _is_filled(artist):
        try:
            transform = artist.get_transform()
            if any(p.contains_point(centre, transform=transform)
                   for p in artist.get_paths()):
                return 0.0
        except Exception:
            # A path that cannot be tested for containment is treated as a
            # stroke and judged on outline distance, rather than failing the
            # gate over geometry the reader cannot see anyway.
            pass
    return _box_distance(bb, pts)


def _furniture_text_ids(fig: Figure) -> set[int]:
    """Text that labels the frame rather than pointing into it.

    A title, an axis label and a colorbar label all report the axes as their
    `.axes`, so they satisfied `check_label_attribution`'s `t.axes is ax` guard
    and were judged as direct labels by proximity. Each of them routinely
    repeats a series name without pointing at that series, and a title sitting
    above the panel is nearer whichever curve happens to run high.

    Excluded by identity rather than by string, because a genuine direct label
    may carry the same string and must still be judged.
    """
    ids: set[int] = set()
    for ax in _all_axes(fig):
        ids.add(id(ax.title))
        ids.add(id(ax.xaxis.label))
        ids.add(id(ax.yaxis.label))
        for extra in ("_left_title", "_right_title"):
            t = getattr(ax, extra, None)
            if t is not None:
                ids.add(id(t))
    return ids


def _attribution_box(t: Any, r: Any, bb: Any) -> Any:
    """Where a direct label points, for the proximity test.

    A leader line is the remedy this row prints and `docs/gates.md` recommends,
    and taking that advice could not discharge the row. The point of a leader is
    that the string is set away from the ink, so its glyph box lands nearer
    whatever curve happens to lie in between: the measured case had "Tuned"
    205px from the curve it names and 145px from its neighbour, with the arrow
    the only thing saying which was meant. Removing the arrow from the box, on
    its own, moves the box away from both curves and leaves the rival nearest.

    So an annotation carrying an arrow is judged at the arrow's anchor instead
    of at its string. The row's premise is unchanged - a reader still has to be
    able to tell which series is meant - but a leader is read as what it is, an
    explicit statement of the attribution that proximity is otherwise guessing
    at. A leader drawn to the wrong curve still fails, which a blanket
    exemption for annotations would not catch.
    """
    if getattr(t, "arrow_patch", None) is None:
        return bb
    try:
        x, y = t._get_position_xy(r)
    except Exception:
        # Private API. A matplotlib that moves it should fall back to measuring
        # the string, rather than dropping the label out of the gate entirely.
        return bb
    from matplotlib.transforms import Bbox
    return Bbox.from_bounds(float(x), float(y), 0.0, 0.0)


def check_label_attribution(fig: Figure, r: Any) -> tuple[bool | str, str]:
    """A direct label sitting nearer some other series than the one it names.

    `check_collisions` compares text against text, so a label that clears every
    other label and still floats in the corridor between two curves passes it
    clean. That is not hypothetical: `examples/demo.py` shipped with "Tuned"
    closer to a neighbouring curve than to its own and the whole suite was
    green. Text against text and text against data are different questions.

    Harvested narrowly on purpose - only text whose string matches exactly one
    series label is judged, because only there is the intent known. A callout,
    a panel letter, an "n = 300" attributes nothing to a curve, and failing
    those is the noise that teaches people to skim the row.

    The threshold is a ratio rather than a distance because the judgement the
    reader makes is comparative: a label is unambiguous when its own curve is
    plainly the closest thing to it, not when it is some absolute number of
    points away.

    Scatters count as series alongside lines, and so do the path-drawn ones:
    `step`'s staircase, a `stackplot` band, a contour set. Reading `ax.lines`
    and offsets alone left a label sitting on top of a dense point cloud or
    inside a stacked band invisible to the gate twice over: the series could not
    own a label, and it could not be the neighbour that made one ambiguous. The
    premise here is that a reader resolves a direct label by proximity, and a
    reader does not know what artist class drew the ink.

    A filled region that encloses the named series is not a rival for its label,
    and neither is a series enclosed by a named region. A confidence band lies
    on top of the curve it belongs to, so on distance alone it is always tied
    with that curve at zero and every direct label under a band failed. The test
    is `_encloses`, and it is geometric: an unlabelled band and one labelled for
    the legend get the same answer, which the label-based test this replaced did
    not - it passed `_child3` and failed `95% CI`.
    """
    bad, checked = [], 0
    legend_ids = _legend_text_ids(fig) | _furniture_text_ids(fig)
    all_texts = _texts(fig, r)
    for ax in _all_axes(fig):
        px = {}
        for artist in (*ax.lines, *ax.collections):
            if not artist.get_visible():
                continue
            p = _series_px(artist, ax)
            if p is not None and len(p):
                px[artist] = p
        if len(px) < 2:
            continue

        lines_list = list(px.keys())
        owners: dict[Any, Any] = {}
        for i, line in enumerate(lines_list):
            owners.setdefault(str(line.get_label()).strip(), []).append(i)

        for t, bb in all_texts:
            if t.axes is not ax or id(t) in legend_ids:
                continue
            match = owners.get(str(t.get_text()).strip())
            if not match or len(match) != 1:
                continue
            own_line = lines_list[match[0]]
            checked += 1
            # An annotation with a leader is judged at its anchor, not at its
            # string. See `_attribution_box`.
            bb = _attribution_box(t, r, bb)
            # A floor on the own-curve distance: without it a label printed
            # directly on its line divides by ~zero, and every other line in
            # the figure reads as infinitely far.
            d_own = max(_series_distance(own_line, bb, px[own_line]), 0.5)
            # The minimum over every OTHER curve, box-to-polyline, taken per
            # curve. A KD-tree over the pooled points is the wrong tool: it
            # returns the nearest *points*, and beside a dense own curve every
            # near point is the label's own, so `d_other` never leaves
            # infinity and the label passes.
            # Rivals only. A band that encloses this series, or a series this
            # one encloses, is the same thing on the page and cannot be the
            # neighbour a reader confuses it with.
            rivals = [(line, p) for line, p in px.items()
                      if line is not own_line
                      and not _encloses(line, px[own_line])
                      and not _encloses(own_line, p)
                      and not _rides_on(line, own_line, px[own_line], ax)]
            if not rivals:
                continue
            d_other = min(_series_distance(line, bb, p) for line, p in rivals)
            if d_other < LABEL_MARGIN * d_own:
                bad.append(f"{str(t.get_text())[:22]!r} is {d_own:.0f}px from "
                           f"its own curve and {d_other:.0f}px from another")
    if not checked:
        return True, NOTHING_TO_CHECK + "no direct labels matched to a series"
    if not bad:
        return True, f"{checked} direct label{'s' if checked != 1 else ''}, "\
                     f"each nearest the curve it names"
    return False, ("; ".join(bad) + "  [FIX] the reader resolves a direct label "
                   "by proximity, so it has to be plainly nearest its own "
                   "curve. Move it to where that curve is furthest from its "
                   "neighbours, or draw a leader line to the anchor")


# --- the sheet itself -------------------------------------------------------

def _style_sheet() -> Path | None:
    """`STYLE_SHEET` if the project set one, else `figure.mplstyle` in the two
    places it is laid out: beside this file -- which covers both the installed
    package and a vendored copy -- and `assets/` next to `scripts/`, as this
    repository keeps it.

    A configured path is returned whether or not it exists: a sheet named and
    missing is a mistake worth a row, not a silent fall-through to a sheet the
    project did not ask for.
    """
    if STYLE_SHEET is not None:
        return Path(STYLE_SHEET)
    here = Path(__file__).resolve().parent
    for cand in (here / "figure.mplstyle",
                 here.parent / "assets" / "figure.mplstyle"):
        if cand.is_file():
            return cand
    return None


def _is_dashed_linestyle(ls: Any) -> bool:
    """True if a linestyle value is not solid.

    Accepts strings ('dashed', '--', '-.', ':') and (offset, dashes) tuples.
    """
    if isinstance(ls, str):
        return ls.lower() not in ("solid", "-", "", "none")
    if isinstance(ls, (tuple, list)):
        if len(ls) < 2:
            return False
        dashes = ls[1]
        return dashes is not None and bool(dashes)
    return False


def _negative_levels_are_dashed(cs: Any) -> bool:
    """Whether matplotlib dashed a ContourSet's negative levels by default.

    Asked of the strokes the set actually drew — `get_linestyle()` returns one
    (offset, dashes) per level, and a `dashes` of None is solid — rather than
    inferred from `negative_linestyles`. The artist is the thing that decides,
    and reading it is what keeps this gate honest about the case matplotlib
    silently handles for you.

    Falls back to the configured `negative_linestyles` when the drawn styles do
    not line up one-per-level (matplotlib broadcasts a single entry, and older
    versions did so more often), so the gate degrades to the previous, coarser
    reading rather than to no reading at all.
    """
    levels = getattr(cs, "levels", None)
    if levels is None or len(levels) == 0:
        return False
    negative = [i for i, lv in enumerate(levels) if lv < 0]
    if not negative:
        return False
    # `linestyles` holds what the caller passed. Dashes the author asked for
    # are not matplotlib's default.
    if getattr(cs, "linestyles", None) is not None:
        return False

    try:
        drawn = list(cs.get_linestyle())
    except (AttributeError, TypeError):
        drawn = []
    if len(drawn) == len(levels):
        return any(_is_dashed_linestyle(drawn[i]) for i in negative)

    if not getattr(cs, "monochrome", False):
        return False
    nl = getattr(cs, "negative_linestyles", None)
    if nl is None:
        return False
    # A scalar (string or tuple) or a list; any non-solid entry triggers.
    styles = nl if isinstance(nl, list) else [nl]
    return any(_is_dashed_linestyle(s) for s in styles)


def check_contour_dash(fig: Figure) -> tuple[bool | str, str]:
    """Warns when a monochrome contour set draws its negative levels dashed.

    In a monochrome contour, `rcParams["contour.negative_linestyle"]` is
    "dashed" by default, so negative-Z contours ship dashed isolines nobody
    chose. The skill's own convention is dashing = unobserved / projected /
    threshold, making this a silent semantic error every existing gate misses.

    Non-monochrome (colored) contours are always solid and unaffected.

    The rule is "any negative level", asked of the drawn strokes, not "every
    level non-positive": `contour` over data spanning zero draws levels either
    side of it and matplotlib dashes the negative half, and that signed field
    is the case this gate is for.
    """
    from matplotlib.contour import ContourSet

    warned = []
    for i, ax in enumerate(_all_axes(fig)):
        for c in ax.collections:
            if not isinstance(c, ContourSet):
                continue
            if _negative_levels_are_dashed(c):
                warned.append(
                    f"ax{i}: negative-level contours auto-dashed — dashing "
                    "reads as projected/unobserved here"
                    '  [FIX] pass linestyles="solid" to contour on signed data')
                break

    if not warned:
        return True, "no auto-dashed negative contours"
    return "warn", "; ".join(warned)


def _collection_widths(artist: Any) -> list[float]:
    """A collection's stroke widths, however many it reports.

    `Collection.get_linewidth` returns the sequence it was given, and
    `EventCollection` overrides it to return the single number instead, because
    every event in one plot is drawn at one width. `list()` over that raises
    TypeError, and `_rows` turns a raising non-advisory gate into a hard False,
    so a spike raster failed the line-weight row on a defect in the checker
    rather than on anything in the figure. The branch had never run: nothing in
    the corpus drew a `LineCollection` until `gallery.raster` did.
    """
    raw = artist.get_linewidth()
    try:
        return [float(w) for w in raw]
    except TypeError:
        return [float(raw)]


def _ground(ax: Axes, points: Any = None,
            image: Any = None) -> tuple[float, float, float]:
    """The most common colour Agg has drawn at `points`, as RGB in 0-1.

    `_ground_image` up to this axes, read at each point. Reading the axes' own
    facecolor instead took an `axis("off")` panel's undrawn grey, a
    translucent face's unblended colour and an inset's `none` for the ground,
    and each flipped `check_line_weight` on a halo edge.

    Args:
        ax: The axes the marks belong to.
        points: `(N, 2)` display coordinates; the axes' centre if omitted or
            empty. Points off the image are dropped; white if none remain.
        image: `_ground_image(fig, upto=ax)`, or `below=` the artist whose
            marks these are, if the caller already has it.
    """
    import numpy as np

    img = _ground_image(_root_figure(ax), upto=ax) if image is None else image
    h, w = img.shape[:2]
    if points is None or len(points) == 0:
        bb = ax.bbox
        points = [((bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2)]
    pts = np.asarray(points, dtype=float).reshape(-1, 2)
    pts = pts[np.isfinite(pts).all(axis=1)
              & (pts[:, 0] >= 0) & (pts[:, 0] < w)
              & (pts[:, 1] >= 0) & (pts[:, 1] < h)]
    if len(pts) == 0:
        return (1.0, 1.0, 1.0)
    # Agg's origin is top-left, the figure's is bottom-left
    px = img[h - 1 - pts[:, 1].astype(int),
             pts[:, 0].astype(int)].astype(np.int64)
    # One integer per colour, and the smallest colour still wins a tie.
    # `np.unique(axis=0)` sorts rows, which is slower than sorting one integer
    # per colour.
    keys, counts = np.unique((px[:, 0] << 16) | (px[:, 1] << 8) | px[:, 2],
                             return_counts=True)
    key = int(keys[int(np.argmax(counts))])
    return ((key >> 16) / 255.0, (key >> 8 & 255) / 255.0, (key & 255) / 255.0)


def _root_figure(ax: Axes) -> Figure:
    """The `Figure` an axes is drawn on, through any subfigures."""
    from matplotlib.figure import SubFigure

    fig = ax.figure
    while isinstance(fig, SubFigure):
        fig = fig._parent
    return fig


def _drawn_rows(rows: Any, artist: Any, ax: Axes) -> Any:
    """The rows of `rows`, display x and y first, whose point Agg draws for
    `artist`: inside the box it is clipped to (`_on_page`) and its clip path."""
    import numpy as np
    rows = _on_page(rows, artist, ax)
    if rows is None:
        return np.empty((0, 2))
    clip = artist.get_clip_path()
    if artist.get_clip_on() and clip is not None and len(rows):
        rows = rows[clip.get_fully_transformed_path().contains_points(
            rows[:, :2])]
    return rows


def _marks_display(artist: Any, ax: Axes) -> Any:
    """`_marks_px` without the marks its clip box (`_on_page`) or clip path
    hides.

    Kept for tests; `_marks_rim` filters through `_drawn_rows` the same way.
    """
    return _drawn_rows(_marks_px(artist, ax), artist, ax)


def _marks_rim(artist: Any, ax: Axes) -> Any:
    """Display points round the outer edge of each mark `_drawn_rows`
    keeps, where its outline meets what it is drawn against.

    Sixteen points on an ellipse of the drawn mark's half width and half
    height, edge stroke included, kept where Agg draws. A line's marks are
    sized by `marker_extent_pt`; a scatter's path at `sqrt(s)` is widened by
    `_scatter_box_pt` the same way. Read at the centres, the ground was
    what lay under the faces: a line drawn by its own `plot` along a scatter was the
    ground for its marks whatever its width, and one `'o-'` line's own stroke
    never was. Read here, a line under its own marks is their ground once it
    covers most of the rim, past about 0.7 of the marks' drawn width.
    """
    import numpy as np
    from matplotlib.lines import Line2D

    fig = _root_figure(ax)
    k = fig.dpi / 72.0
    if isinstance(artist, Line2D):
        px = _marks_px(artist, ax)
        if px is None:
            return np.empty((0, 2))
        w, h = marker_extent_pt(artist, fig.dpi)
        rows = np.c_[px, np.tile([w * k / 2, h * k / 2], (len(px), 1))]
    else:
        offsets = np.ma.filled(np.ma.asarray(artist.get_offsets(),
                                             dtype=float), np.nan)
        paths = artist.get_paths()
        sizes = np.asarray(artist.get_sizes(), dtype=float)
        if offsets.ndim != 2 or not len(offsets) or not paths or not sizes.size:
            return np.empty((0, 2))
        px = np.asarray(artist.get_offset_transform().transform(offsets),
                        dtype=float)
        # matplotlib cycles paths and sizes over the offsets.
        diameter = np.sqrt(np.resize(sizes, len(px)))
        drawn = np.empty((len(px), 2))
        for i, path in enumerate(paths[:len(px)]):
            drawn[i::len(paths)] = _scatter_box_pt(artist, path,
                                                   diameter[i::len(paths)])
        rows = np.c_[px, drawn * k / 2][np.isfinite(px).all(axis=1)]
    rows = _drawn_rows(rows, artist, ax)
    if not len(rows):
        return np.empty((0, 2))
    turn = np.linspace(0.0, 2 * np.pi, 16, endpoint=False)
    ring = np.c_[np.cos(turn), np.sin(turn)]
    rim = (rows[:, None, :2] + rows[:, None, 2:] * ring[None]).reshape(-1, 2)
    return _drawn_rows(rim, artist, ax)


def _marker_outline_pt(artist: Any, background: Callable[[], Any]) -> float:
    """The width of a marker outline the reader has to see, in points.

    An outline carries the mark when the marker is unfilled (`+`, `x`) or
    hollow, or when it is a second colour on the fill. It carries nothing when
    it repeats the fill colour, which is matplotlib's `"face"` edge and every
    seaborn sheet's, or when it is the ground under the marks (`_ground`),
    which is a halo.

    Args:
        artist: A `Line2D` with markers or a `PathCollection` from `scatter`.
        background: Returns the colour the outlines are drawn against, from
            `_ground`; called only when an outline differs from its fill.

    Returns:
        The outline width in points, or 0.0 if no outline carries the mark.
    """
    import numpy as np
    from matplotlib.colors import to_rgba, to_rgba_array
    from matplotlib.lines import Line2D
    from matplotlib.markers import MarkerStyle

    if isinstance(artist, Line2D):
        if _no_marker(artist.get_marker()):
            return 0.0
        width = marker_stroke_pt(artist)
        if width <= 0.0:
            return 0.0
        style = MarkerStyle(artist.get_marker(), artist.get_fillstyle())
        if not style.is_filled() or artist.get_fillstyle() == "none":
            return width
        edges = to_rgba_array(artist.get_markeredgecolor())
        faces = to_rgba_array(artist.get_markerfacecolor())
    else:
        width = collection_stroke_pt(artist)
        if width <= 0.0:
            return 0.0
        edges = np.asarray(artist.get_edgecolors(), dtype=float)
        faces = np.asarray(artist.get_facecolors(), dtype=float)
    if faces.size == 0 or faces[:, 3].max() <= 0.0:
        return width                                   # hollow
    n = max(len(edges), len(faces))
    edges, faces = np.resize(edges, (n, 4)), np.resize(faces, (n, 4))
    bg = None
    for edge, face in zip(edges, faces):
        if edge[3] <= 0.0 or np.allclose(edge[:3], face[:3], atol=1e-3):
            continue
        if bg is None:
            bg = np.asarray(to_rgba(background()), dtype=float)[:3]
        if np.allclose(edge[:3], bg, atol=1e-3):
            continue
        return width
    return 0.0


@_measured
def check_line_weight(fig: Figure, scale: float | None = None,
                      placed_frac: float = 1.0,
                      venue: str | None = None) -> tuple[bool | str, str]:
    """Every drawn stroke against the printer's floor, measured ON THE PAGE.

    SIAM's instructions for authors ask for lines one point or thicker, because
    thinner lines break up or disappear. A stroke shrinks with the figure as
    type does -- 0.8pt authored in a 9-inch figure placed at 5.5 inches prints
    at 0.49pt -- so every width is multiplied by the page scale before it is
    judged.

    Data strokes are held to `LINE_FLOOR_PT`: lines, line collections, unfilled
    contour sets, stroked patch edges and annotation arrows. Furniture is held
    to the lower `FURNITURE_FLOOR_PT`: spines, the major and minor gridlines
    and the major and minor tick marks. So are marker outlines that carry the
    mark (see `_marker_outline_pt`): an outline is not a line, and Science's
    0.5pt minimum covers every line width. A gridline that drops out costs the
    reader a reference; a data curve that drops out costs them the finding.

    Not measured: colorbar axes, whose dividers are matplotlib's and not the
    author's; filled contour sets, whose linewidth is the seam between two
    fills; and any artist that is invisible or draws no stroke.

    Args:
        fig: The figure to read strokes from.
        scale: Placed size over authored size, overriding `page_scale`.
        placed_frac: Fraction of the content width the figure is placed at.
        venue: A key of `VENUE_WIDTH_PT`, overriding `CONTENT_WIDTH_PT`.

    Returns:
        `(False, detail)` naming up to four strokes under a floor, data
        first, then marker outlines, then furniture. Otherwise `(True, detail)` with the thinnest width of each
        kind measured.
    """
    from matplotlib.lines import Line2D
    from matplotlib.collections import LineCollection, PathCollection

    if scale is None:
        scale = page_scale(fig, placed_frac, venue)

    thin: list[str] = []          # data strokes under LINE_FLOOR_PT
    thin_furniture: list[str] = []   # furniture under FURNITURE_FLOOR_PT
    thin_outline: list[str] = []     # marker outlines under FURNITURE_FLOOR_PT
    widths: list[float] = []
    furniture_widths: list[float] = []

    def measure(width: Any, name: str) -> None:
        """Put one authored data width on the page and judge it there."""
        on_page = float(width) * scale
        if on_page <= 0:
            return
        widths.append(on_page)
        if _below_floor(on_page, LINE_FLOOR_PT):
            thin.append(f"{name} at {_round_down(on_page, 2):.2f}pt")

    def measure_furniture(width: Any, name: str) -> None:
        """The same, against the lower floor furniture is held to."""
        on_page = float(width) * scale
        if on_page <= 0:
            return
        furniture_widths.append(on_page)
        if _below_floor(on_page, FURNITURE_FLOOR_PT):
            thin_furniture.append(f"{name} at {_round_down(on_page, 2):.2f}pt")

    def measure_outline(width: float, name: str) -> None:
        """A marker outline, against the furniture floor."""
        on_page = width * scale
        if on_page <= 0:
            return
        furniture_widths.append(on_page)
        if _below_floor(on_page, FURNITURE_FLOOR_PT):
            thin_outline.append(f"the marker outlines of {name} at "
                                f"{_round_down(on_page, 2):.2f}pt")

    def stroked(artist: Any) -> bool:
        """Whether this patch actually puts an edge on the page.

        Three ways it does not, and all three are ordinary: `edgecolor="none"`
        or a fully transparent one, a zero linewidth, and `linestyle="none"`.
        A bar drawn with no edge is the default `ax.bar` gives, so reading its
        `patch.linewidth` of 1.0 as a stroke would count ink nobody drew.
        """
        from matplotlib.colors import to_rgba
        try:
            if to_rgba(artist.get_edgecolor())[3] <= 0:
                return False
        except (ValueError, TypeError):
            return False
        if str(artist.get_linestyle()).strip().lower() in ("none", "", " "):
            return False
        return float(artist.get_linewidth() or 0.0) > 0.0

    forward = _ForwardGround()

    def ground(ax: Axes, artist: Any) -> tuple[float, float, float]:
        """`_ground` round an artist's marks (`_marks_rim`): what Agg draws
        before them, an image under a scatter and a line under its own
        markers included."""
        return _ground(ax, _marks_rim(artist, ax), forward.image(ax, artist))

    for ax in _all_axes(fig):
        # A colorbar's dividers ship at 0.4pt and are matplotlib's, not
        # anybody's design decision — the same reason `check_ink` skips this
        # axes entirely.
        if ax.get_label() == "<colorbar>":
            continue
        gridlines = {id(g) for axis in (ax.xaxis, ax.yaxis)
                     for g in axis.get_gridlines()}
        for artist in list(ax.lines) + list(ax.collections):
            if not artist.get_visible() or id(artist) in gridlines:
                continue
            label = str(artist.get_label() or "")
            named = label if label and not label.startswith("_") else None
            if isinstance(artist, (Line2D, PathCollection)):
                measure_outline(_marker_outline_pt(
                    artist, functools.partial(ground, ax, artist)),
                                named or "a series")
            name = named or "a stroke"
            if isinstance(artist, Line2D):
                stroke = str(artist.get_linestyle()).strip().lower()
                if stroke in ("none", "", " "):
                    continue
                raw = [artist.get_linewidth()]
            elif isinstance(artist, LineCollection):
                raw = _collection_widths(artist)
            elif getattr(artist, "filled", None) is False:
                # An unfilled ContourSet is strokes. A *filled* one is bands
                # whose linewidth is the seam between two fills, which no
                # reader is being asked to see.
                raw = _collection_widths(artist)
            else:
                continue
            for w in raw:
                measure(w, name)

        # Patch edges and the arrow on an annotation. A schematic is drawn
        # entirely out of these, and none of it reached the loop above.
        for patch in _drawn_patches(ax):
            if patch.get_visible() and stroked(patch):
                measure(patch.get_linewidth(),
                        f"a {type(patch).__name__} edge")
        for text in ax.texts:
            arrow = getattr(text, "arrow_patch", None)
            if arrow is not None and arrow.get_visible() and stroked(arrow):
                measure(arrow.get_linewidth(), "an annotation arrow")

        # Furniture: the axis rule, the ticks and the grid, against the lower
        # floor. `set_axis_off` stops `Axes.draw` drawing any of it, and a
        # hidden axis draws neither its ticks nor its grid.
        if not ax.axison:
            continue
        for side, spine in ax.spines.items():
            if spine.get_visible():
                measure_furniture(spine.get_linewidth(), f"the {side} spine")
        for axis_name, axis in (("x", ax.xaxis), ("y", ax.yaxis)):
            if not axis.get_visible():
                continue
            # Both grids. `get_gridlines` is the major one only, and a minor
            # grid is authored the same way and drops out the same way, so
            # reading only the majors would leave the second half of the grid
            # at a floor of zero.
            for which, grid in (
                    ("", axis.get_gridlines()),
                    (" minor", [t.gridline for t in axis.get_minor_ticks()])):
                for gridline in grid:
                    if not gridline.get_visible():
                        continue
                    if str(gridline.get_linestyle()).strip().lower() in (
                            "none", "", " "):
                        continue
                    measure_furniture(gridline.get_linewidth(),
                                      f"an {axis_name}{which} gridline")
            # A tick mark is a marker: its width is the stroke
            # `marker_stroke_pt` reads, zero for `color="none"`. Only the
            # ticks at a located position are drawn; the rest of
            # `get_major_ticks()` is matplotlib's spare template.
            for which, locs, get in (
                    ("major", axis.get_majorticklocs(), axis.get_major_ticks),
                    ("minor", axis.get_minorticklocs(), axis.get_minor_ticks)):
                for tick in get(len(locs)):
                    for mark in (tick.tick1line, tick.tick2line):
                        if mark.get_visible() and mark.get_markersize() > 0:
                            measure_furniture(
                                marker_stroke_pt(mark),
                                f"the {axis_name} {which} tick marks")

    if not widths and not furniture_widths:
        return True, "no strokes to measure"

    if thin:
        seen = list(dict.fromkeys(thin))
        return False, (f"under {LINE_FLOOR_PT}pt on page at scale {scale:.2f}: "
                       f"{seen[:4]}  [FIX] set linewidth to at least "
                       f"{_advise_at_least(LINE_FLOOR_PT, scale, 2):.2f} at "
                       "this scale"
                       "  [WHY] SIAM: lines thinner than one point break up or "
                       "disappear in print")
    if thin_outline:
        seen = list(dict.fromkeys(thin_outline))
        return False, (f"under {FURNITURE_FLOOR_PT}pt on page at scale "
                       f"{scale:.2f}: {seen[:4]}  [FIX] set markeredgewidth "
                       "to at least "
                       f"{_advise_at_least(FURNITURE_FLOOR_PT, scale, 2):.2f} "
                       "at this scale  [WHY] Science: line widths have a "
                       "minimum of 0.5 point at the final reduced size")
    if thin_furniture:
        seen = list(dict.fromkeys(thin_furniture))
        how = ("linewidth, or `tick_params(which=\"both\", width=...)` for "
               "ticks," if any("tick marks" in s for s in seen[:4])
               else "linewidth")
        return False, (f"furniture under {FURNITURE_FLOOR_PT}pt on page at "
                       f"scale {scale:.2f}: {seen[:4]}  [FIX] set {how} to "
                       "at least "
                       f"{_advise_at_least(FURNITURE_FLOOR_PT, scale, 2):.2f} "
                       "at this scale  [WHY] Science: line widths have a "
                       "minimum of 0.5 point at the final reduced size")

    data = (f"{len(widths)} strokes, thinnest {min(widths):.2f}pt on page "
            f"(floor {LINE_FLOOR_PT})" if widths else
            "no data strokes to measure")
    if not furniture_widths:
        return True, data
    return True, (f"{data}; {len(furniture_widths)} furniture, thinnest "
                  f"{min(furniture_widths):.2f}pt (floor {FURNITURE_FLOOR_PT})")


def _banking_segments(ax: Axes) -> np.ndarray | None:
    """`(|dx|, |dy|)` in display pixels for each authored segment of the
    strokes in one panel, or None where banking is not a question this panel
    answers.

    Four exclusions, each measured against the corpus rather than reasoned into
    existence. A line with `linestyle="none"` draws marks, not a stroke, and the
    orbit figure's 168000-point cloud is one. A fixed aspect is a statement
    about the data - a map, a phase portrait - and the whole point of banking is
    that the aspect is free. Fewer than `BANKING_MIN_POINTS` vertices is
    furniture rather than a rate. And an x that does not run one way is a
    parametric curve, where "the typical slope" is not a rate of anything.

    A line whose rise on the page is under its own stroke width is dropped
    too: it draws as a level line, Heer & Agrawala's slopeless line, a
    reference level the aspect cannot bank. Dropping only an exactly flat one
    banked float noise on a converged metric. Nothing else is culled.
    Arc length needs no cull for flat segments: a saturating curve's flat tail
    contributes its run and pulls the aspect only as far as its share of the
    curve's length."""
    import numpy as np
    if ax.get_aspect() != "auto":
        return None
    runs = []
    for line in ax.lines:
        if not line.get_visible():
            continue
        if line.get_linestyle() in ("", " ", "None", "none", None):
            continue
        xy = np.asarray(line.get_xydata(), dtype=float)
        if xy.ndim != 2 or len(xy) < BANKING_MIN_POINTS:
            continue
        # Through the line's own transform, as `_polyline_px` reads it. A
        # non-finite vertex is a gap in the stroke, so segments are taken
        # within each finite run and never across one.
        # A log or logit axis clips a value it cannot place to a far-off
        # number, which reads as a stroke of thousands of inches.
        carries = line.get_transform().contains_branch_seperately(ax.transData)
        xy = xy.copy()
        for k, (on, axis) in enumerate(zip(carries, (ax.xaxis, ax.yaxis))):
            kind = axis.get_scale()
            if on and kind in ("log", "logit"):
                xy[xy[:, k] <= 0, k] = np.nan
            if on and kind == "logit":
                xy[xy[:, k] >= 1, k] = np.nan
        pts = line.get_transform().transform(xy)
        finite = np.isfinite(pts).all(axis=1)
        if finite.sum() < BANKING_MIN_POINTS:
            continue
        d = np.diff(pts, axis=0)[finite[1:] & finite[:-1]]
        # A repeated x is a step in the curve, and is kept.
        if not len(d) or not d[:, 0].any() or not (
                np.all(d[:, 0] >= 0) or np.all(d[:, 0] <= 0)):
            continue
        d = np.abs(d)
        if np.ptp(pts[finite, 1]) < line.get_linewidth() * ax.figure.dpi / 72:
            continue
        runs.append(d)
    if not runs:
        return None
    # Pooled across the panel's strokes, because the aspect is one choice made
    # for all of them and banking each curve separately is not on offer.
    return np.concatenate(runs)


def _banking_factor(ax: Axes) -> float | None:
    """The factor by which banking would multiply the panel's height-to-width
    ratio, or None where `_banking_segments` finds nothing to bank.

    Talbot, Gerth & Hanrahan (2011): the aspect that minimises the summed
    length of the strokes while the plot keeps its area. Scaling the height by
    sqrt(a) and the width by 1/sqrt(a) gives each segment length
    sqrt(dx^2/a + dy^2 a). Each term is convex in log(a), as their paper's
    search parameter is, so the sum has one minimum and a golden-section search
    over log(a) finds it. Unlike the median slope it replaced, it moves little
    with how a curve was sampled; `choosing-a-form.md` samples one curve three
    ways."""
    import numpy as np
    seg = _banking_segments(ax)
    if seg is None:
        return None
    dx2, dy2 = seg[:, 0] ** 2, seg[:, 1] ** 2

    def length(s: float) -> float:
        return float(np.sum(np.sqrt(dx2 * math.exp(-s) + dy2 * math.exp(s))))

    # One new probe per step, the survivor reused, until the bracket on
    # log(a) is 1e-9 wide: the factor to about nine digits.
    lo, hi = -30.0, 30.0
    ratio = (math.sqrt(5.0) - 1.0) / 2.0
    a, b = hi - ratio * (hi - lo), lo + ratio * (hi - lo)
    fa, fb = length(a), length(b)
    while hi - lo > 1e-9:
        if fa < fb:
            hi, b, fb = b, a, fa
            a = hi - ratio * (hi - lo)
            fa = length(a)
        else:
            lo, a, fa = a, b, fb
            b = lo + ratio * (hi - lo)
            fb = length(b)
    return math.exp((lo + hi) / 2.0)


@_measured
def check_banking(fig: Figure) -> tuple[bool | str, str]:
    """Whether a panel's aspect ratio lets the reader compare rates of change.

    Banking to 45 degrees is Cleveland's, a starting point and not an optimum:
    `choosing-a-form.md` cites the later experiment. The aspect used here is
    Talbot, Gerth & Hanrahan's, the one minimising the strokes' arc length at
    constant area; `_banking_factor` says why that and not the median slope. A
    cycle that is plain in one aspect ratio is invisible in another, and the
    wrong one is usually the one the default produced.

    The failure is a resolution failure, and it is measurable. On a saw wave
    whose decay limbs alternate between two rates, one exactly twice the other:
    at 2.4 x 5.2 inches the two limbs land 1.6 degrees apart on the page and the
    alternation cannot be seen at all; at 6.4 x 1.9 they land 10.6 degrees
    apart and it is the first thing you see. Same data, same axes, same limits.

    Advisory, and loose, because the right aspect is a judgement about what the
    reader's job is and this cannot know that. `BANKING_SLOPE_MAX` is a factor
    of ten either side of banked, which for one straight line is a stroke
    steeper than 84 degrees or flatter than 6. See `_banking_segments` for what
    is excluded and why; a scatter, a map at fixed aspect and a parametric curve
    are all cases where banking means nothing.
    """
    floor = 1.0 / BANKING_SLOPE_MAX
    bad, seen = [], []
    for i, ax in enumerate(_all_axes(fig)):
        factor = _banking_factor(ax)
        if factor is None:
            continue
        # A factor over 1 multiplies the height-to-width ratio: the panel
        # should be taller. Under 1 it should be wider by the reciprocal.
        by = max(factor, 1.0 / factor)
        seen.append(by)
        if floor <= factor <= BANKING_SLOPE_MAX:
            continue
        bad.append(f"ax{i} banking wants the panel {by:.3g}x "
                   + ("taller" if factor > 1 else "wider"))
    if not seen:
        return True, NOTHING_TO_CHECK + "no line panel whose aspect encodes a rate"
    if not bad:
        lo, hi = f"{min(seen):.2g}", f"{max(seen):.2g}"
        return True, (f"{len(seen)} line panel"
                      f"{'s' if len(seen) != 1 else ''}, "
                      f"{lo if lo == hi else lo + '-' + hi}x from banked")
    return "warn", ("; ".join(bad)
                    + "  [FIX] set the panel aspect, or the figure size, to the "
                      "ratio named above"
                      "  [WHY] Cleveland banks to 45 degrees; at this aspect two "
                      "rates that differ by a factor of two can land under 2 "
                      "degrees apart")


# The names matplotlib gives a colormap it built itself, from colours the
# author handed to an artist. `contour(colors=[...])` produces one, and it must
# not be read as a colour encoding: three near-black levels are one encoding in
# one hue, not three categories, and classifying them qualitative fails them
# against the all-pairs separation floor.
#
# The name is version-dependent and that is why this is a list rather than one
# string. matplotlib 3.8.4, 3.9.4 and 3.10.0 call it "from_list"; 3.11.1 calls
# it "unnamed". A missing spelling fails every contour figure on the versions
# that use it. `test_matplotlib_still_names_an_author_built_colormap_something_we_skip`
# fails loudly if a future version invents a fourth spelling.
ANONYMOUS_CMAP_NAMES = ("_no_name", "unnamed", "from_list", None)


# A ramp the author evaluated themselves and handed over as plain colours draws
# no array, so the loop below sees no colormap at all, and `check_series_color`
# sees only hues: six `jet` steps built with `cmap(i / 5)` and passed to
# `ax.plot` sit within `MAX_SERIES_HUES`. These constants catch that ramp. The
# rule is the one `_data_colors_by_axes` states: draw an ordinal ramp
# `c=values, cmap=...`, "never as a pre-evaluated RGBA list".
#
# Recognised by reverse lookup, not by classifying the drawn colours. Handing
# the panel's hues to `cmap_kind_rgb` would condemn every categorical palette,
# Okabe-Ito included: a set of hues chosen to be told apart is not ordered in
# lightness and was never meant to be. The narrow question is asked instead -
# are these colours evenly spaced samples of a *registered* ramp a reader
# cannot order - and it is answered against the 16 such maps matplotlib ships,
# each in both directions.
#
# The candidate set inherits the `CMAP_QUALITATIVE_N` split the classifier
# branch below makes, and that filter is load-bearing rather than tidy: without
# it `tab10`, `Set2`, `Dark2` and matplotlib's registered `okabe_ito` all
# classify `misc` over 256 samples, and using Okabe-Ito as a series palette -
# the thing the skill tells people to do - would fail this row.
RAMP_LUT_N = 256
RAMP_CHANNEL_TOL = 3.0 / 255.0
RAMP_SPACING_TOL = 0.02
# Two colours make one step, and one step is even by definition, so k=2 tests
# only whether both hues sit on some ramp: 17 of 4000 four-way draws from the
# Okabe-Ito/tab10/Set2/Dark2 pool matched something. At three the same 4000
# draws matched nothing, and neither did 4000 uniform-random sRGB palettes, at
# every size from three to six. The discriminating test turns out to be the
# channel tolerance rather than the spacing one - a ramp is a curve through a
# cube, and little lands within 3/255 of one by accident - so ordering is not
# required either, and the positions are sorted before they are differenced.
# That costs nothing measurable and catches the author who draws their series
# out of ramp order.
RAMP_MIN_STEPS = 3

_RAMP_LUTS: dict[str, Any] | None = None


def _unorderable_ramps() -> dict[str, Any]:
    """`{name: (RAMP_LUT_N, 3) array}` for every registered continuous colormap
    a reader cannot put two values of in order.

    Built once and kept, because it costs a `cmap_kind_rgb` over 256 samples of
    each of matplotlib's ~180 registered maps and the answer cannot change
    inside a process. A map registered after the first call is missed, which is
    the trade taken: an author who registers their own `jet` under a new name
    is not the case this is for.
    """
    global _RAMP_LUTS
    if _RAMP_LUTS is not None:
        return _RAMP_LUTS

    cp = _sibling("check_palette")
    if cp is None:
        _RAMP_LUTS = {}
        return _RAMP_LUTS

    import matplotlib as mpl
    import numpy as np

    luts = {}
    for name in sorted(mpl.colormaps):
        cmap = mpl.colormaps[name]
        # Categorical maps are lists of hues, not ramps. See the note above.
        if cmap.N < cp.CMAP_QUALITATIVE_N:
            continue
        floats = [tuple(cmap(i / (cp.CMAP_SAMPLES - 1))[:3])
                  for i in range(cp.CMAP_SAMPLES)]
        if cp.cmap_kind_rgb(floats) != "misc":
            continue
        luts[name] = np.array([cmap(i / (RAMP_LUT_N - 1))[:3]
                               for i in range(RAMP_LUT_N)])
    _RAMP_LUTS = luts
    return _RAMP_LUTS


def _sampled_ramp(hexes: Sequence[str]) -> str | None:
    """The registered unorderable colormap these colours are evenly spaced
    samples of, or None.

    Args:
        hexes: Distinct data colours drawn in one panel, in the order drawn.

    Returns:
        The colormap's name, or None when the colours are not a sampled ramp.
    """
    luts = _unorderable_ramps()
    if len(hexes) <= RAMP_MIN_STEPS - 1 or not luts:
        return None

    import numpy as np
    from matplotlib.colors import to_rgb

    rgb = np.array([to_rgb(h) for h in hexes])
    for name, lut in luts.items():
        # Nearest LUT entry per colour, by worst channel rather than by mean:
        # a hue that matches on two channels and misses on the third is not on
        # this ramp, and an average would forgive it.
        gaps = np.abs(lut[None, :, :] - rgb[:, None, :]).max(axis=2)
        nearest = gaps.argmin(axis=1)
        if gaps[np.arange(len(rgb)), nearest].max() > RAMP_CHANNEL_TOL:
            continue
        steps = np.diff(np.sort(nearest / (RAMP_LUT_N - 1)))
        mean = steps.mean()
        # A mean step no larger than the tolerance means the colours are piled
        # at one point on the ramp rather than spread along it, which is one
        # hue repeated and not an author stepping through a colormap.
        if mean > RAMP_SPACING_TOL and abs(steps - mean).max() <= RAMP_SPACING_TOL:
            return name
    return None


def check_colormap(fig: Figure) -> tuple[bool | str, str]:
    """Whether each colormap in the figure encodes what its data is.

    Samples every named colormap an artist actually draws with, hands the
    samples to `check_palette.cmap_kind`, and fails the two kinds that are not
    an encoding. `misc` is a ramp whose lightness reverses, or is flat, or ends
    somewhere neither cyclic nor diverging would: a reader cannot put two of its
    values in order. A qualitative map is judged by the same all-pairs
    separation floor a hand-built palette is, because an image puts every
    category beside every other one.

    A ramp the author evaluated themselves is caught too, by reverse lookup
    rather than by classification: six `jet` steps handed to `ax.plot` as plain
    colours carry no array, so the sampling above finds nothing to judge and
    every row on the figure passes. See `_sampled_ramp` for how a sampled ramp
    is told from a categorical palette, which is the whole difficulty.

    One way this row passes without having judged anything, and it is
    deliberate: a colormap matplotlib built from colours the author set on an
    artist is skipped, since `contour(colors=[...])` is three levels of one hue
    rather than three categories, and classifying it qualitative would fail it.

    The other way was not. The row needs `check_palette.py` importable beside
    this file, and without it there is nothing to classify with, so the row
    warns rather than passing a gate that never ran. The warn cannot fail a
    build -- `ok` turns on
    hard `False` only -- so a vendored copy that deliberately left the palette
    module out still audits, and says which rows went unjudged.
    """
    cp = _sibling("check_palette")
    if cp is None:
        return "warn", (DID_NOT_RUN + "check_palette.py is not importable "
                        "beside this file, so no colormap was classified  "
                        "[FIX] copy check_palette.py in beside it, or install "
                        "the package")

    import matplotlib as mpl
    from matplotlib.colors import to_hex

    seen: dict[Any, Any] = {}
    for ax in _all_axes(fig):
        if ax.get_label() == "<colorbar>":
            continue
        for artist in list(ax.images) + list(ax.collections):
            if not artist.get_visible():
                continue
            if getattr(artist, "get_array", lambda: None)() is None:
                continue
            cmap = getattr(artist, "get_cmap", lambda: None)()
            if cmap is not None:
                name = getattr(cmap, "name", "")
                # An unnamed colormap means the artist has explicit colours set
                # (e.g. `contour(colors="black")`), rather than a continuous
                # encoding named by the author.
                if not name or name in ANONYMOUS_CMAP_NAMES:
                    continue
                seen.setdefault(name, cmap)

    fails, notes = [], []

    # A ramp the author sampled themselves never reaches the loop above, so it
    # is looked for in the drawn colours instead. See `_sampled_ramp`.
    panel = {ax: i for i, ax in enumerate(_all_axes(fig))}
    for ax, items in _data_colors_by_axes(fig).items():
        distinct = list(dict.fromkeys(h for h, _, _ in items))
        name = _sampled_ramp(distinct)
        if name is None:
            continue
        ramp = mpl.colormaps[name]
        floats = [tuple(ramp(i / (cp.CMAP_SAMPLES - 1))[:3])
                  for i in range(cp.CMAP_SAMPLES)]
        fails.append(
            f"ax{panel.get(ax, '?')}: {len(distinct)} series colors are "
            f"{name} sampled at even steps, and its lightness reverses over "
            f"{cp.cmap_back_travel_rgb(floats):.0%} of its span  [FIX] a "
            "reader cannot order two values in it. Draw the ramp as data - "
            "c=values, cmap='viridis' - so it carries a colorbar, or step a "
            "sequential map  [WHY] evaluating a colormap yourself hands over "
            "plain colors, and the encoding stops being visible to anything "
            "downstream, this row included")

    if not seen:
        if fails:
            return False, "; ".join(fails)
        return True, NOTHING_TO_CHECK + "no colormapped artists"

    for name, cmap in sorted(seen.items()):
        if cmap.N < cp.CMAP_QUALITATIVE_N:
            levels = [to_hex(cmap(i)) for i in range(cmap.N)]
            floats = [tuple(cmap(i)[:3]) for i in range(cmap.N)]
        else:
            levels = [to_hex(cmap(i / (cp.CMAP_SAMPLES - 1)))
                      for i in range(cp.CMAP_SAMPLES)]
            # Classified before the 8-bit round trip. Rounding each channel to
            # 1/255 puts oscillations of about 0.001 OKLab into a smooth ramp,
            # and back travel divides by the lightness span, so a narrow-span
            # map turns that wobble into a large fraction: `winter` measured
            # 0.0343 through hex against 0.0139 in float, straddling the 0.02
            # floor, so a sequential map classified `misc`. `levels` stays hex
            # because the qualitative branch below hands it to `cp.check`,
            # which takes hex.
            floats = [tuple(cmap(i / (cp.CMAP_SAMPLES - 1))[:3])
                      for i in range(cp.CMAP_SAMPLES)]

        kind = cp.cmap_kind_rgb(floats)

        if kind == "misc":
            fails.append(
                f"{name}: lightness reverses over "
                f"{cp.cmap_back_travel_rgb(floats):.0%} of its span  [FIX] a "
                "reader cannot order two values in it. viridis for sequential, "
                "RdBu for diverging, twilight for cyclic")
            continue

        if kind == "qualitative":
            _, rows = cp.check(levels, all_pairs=True)
            bad = [detail.split("  [FIX]")[0].strip()
                   for row_name, status, detail in rows
                   if row_name.startswith(("CVD separation",
                                            "Normal-vision floor"))
                   and status is False]
            if bad:
                fails.append(f"{name} ({cmap.N} categories): " + "; ".join(bad)
                             + "  [FIX] re-step the categories onto hues that "
                               "separate at every pair, or cut their number"
                               "  [WHY] an image puts every category beside every "
                               "other, so every pair has to separate")
                continue

        notes.append(f"{name} {kind}")

    if fails:
        return False, "; ".join(fails)
    return True, ", ".join(notes)


def check_fonts(fig: Figure) -> tuple[bool | str, str]:
    """Two silent failures between the figure on screen and the file you submit.

    *Type 3.* Matplotlib defaults `pdf.fonttype` and `ps.fonttype` to 3, which
    some venues do not accept; `style-guide.md` names two and quotes them.
    Nothing warns you: the figure renders identically. Type 42 embeds TrueType
    outlines instead. `figure.mplstyle` sets it; this catches the project that
    did not copy the sheet, and the notebook that called `rcParams.update`
    afterwards.

    *Silent substitution.* When none of the faces named in `font.<family>` is
    installed, matplotlib falls back to its own default and logs nothing at
    default verbosity. The guide calls the typeface the single largest visual
    lever in the whole method, so a figure set in DejaVu because someone named
    "Times New Roman" on a machine that does not have it is the lever quietly
    disengaged. Falling back *within* the named list is not flagged — that is
    what a fallback list is for, and the sheet ships one on purpose.

    A warning rather than a gate, for the same reason `check_style_sheet` is:
    both read the *global* rcParams rather than anything the figure carries, so
    neither can tell a figure built under someone else's settings from a figure
    built under none. A figure that will only ever be a PNG in a README is also
    genuinely unaffected by the PDF font type. What is gated instead is the
    thing this repo controls — the shipped `figure.mplstyle` declares 42, and
    the suite fails if that line ever goes missing.
    """
    import matplotlib as mpl
    from matplotlib.font_manager import FontProperties, findfont, get_font

    notes = []
    type3 = [k for k in ("pdf.fonttype", "ps.fonttype")
             if int(mpl.rcParams[k]) == 3]
    if type3:
        notes.append(f"{' and '.join(type3)} = 3 (Type 3)  [FIX] set "
                     "pdf.fonttype and ps.fonttype to 42  [WHY] some venues do "
                     "not accept Type 3 fonts, and nothing on screen shows it")

    family = mpl.rcParams["font.family"]
    families = ([family] if isinstance(family, str) else list(family)) or [
        "sans-serif"]
    generic = families[0]
    # `font.family` holds generic names, concrete face names, or both. A
    # generic name stands for its `font.<generic>` list; a concrete one is
    # itself, and when it is missing nothing else in the list says so.
    wanted = []
    for name in families:
        key = {"sans": "sans-serif", "sans serif": "sans-serif"}.get(
            name.lower(), name.lower())
        if key in ("serif", "sans-serif", "cursive", "fantasy", "monospace"):
            wanted.extend(mpl.rcParams.get(f"font.{key}", []))
        else:
            wanted.append(name)
    if wanted:
        try:
            got = get_font(findfont(FontProperties(family=families))).family_name
        except Exception:
            got = None
        if got is not None and not any(got.lower() == w.lower() for w in wanted):
            notes.append(f"asked for {wanted[:3]}, rendering in {got!r} — none "
                         "of the named faces is installed on this machine")

    if notes:
        return "warn", "; ".join(notes)
    return True, f"Type 42 embedding, {generic} face resolves within the list"


ALT_TEXT_ATTR = "_figure_gate_alt"
# Under this many characters a description is naming the figure, not describing
# it. "Validation loss" is a title; the alt text has to carry what the reader
# would have taken from looking.
ALT_TEXT_MIN_CHARS = 60


def describe(fig: Figure, text: str) -> Figure:
    """Attach a text description to a figure, for readers who cannot see it.

    Across 100,000 public Jupyter notebooks, 99.81% of programmatically
    generated images shipped with no alt text at all, and matplotlib was the
    charting library imported most. Matplotlib has no field for this, so the
    description is stashed on the figure and handed to `savefig`:

        describe(fig, "Validation loss against training epoch for three "
                      "optimisers. All three fall; the Bayesian run reaches "
                      "0.05 by epoch 6, the baseline is still at 0.25 at 12.")
        fig.savefig(path, metadata=alt_metadata(fig, path))

    Say what the reader would have taken from looking, not what the figure is
    made of. "A line chart with three lines" describes the file; the numbers
    and the direction describe the finding.

    Args:
        fig: The figure to attach the description to.
        text: The description. `ALT_TEXT_MIN_CHARS` is the gate's floor. It
            is stashed on `fig` for `alt_metadata` to read.

    Returns:
        `fig`, as 0.10.0 did.
    """
    setattr(fig, ALT_TEXT_ATTR, str(text))
    return fig


# What each output format does with a description, measured rather than
# assumed. `test_alt_metadata_matches_what_each_format_accepts` saves a real
# figure in every format named here and checks the result, because three of
# these five behaviours are ones no documentation states:
#
#   png            any key, lands in a tEXt chunk
#   pdf            a closed info dictionary (PDF 1.7 §14.3.3). `Description` is
#                  not in it: matplotlib warns "Unknown infodict keyword" on
#                  every save. `Subject` is the slot that carries a description
#   svg / svgz     a Dublin Core subset. `Description` lands -- and `Subject`
#                  RAISES ValueError, so the pdf spelling cannot just be used
#                  everywhere
#   ps / eps       accepts the kwarg and carries nothing into the file
#   jpg and the
#   other rasters  `metadata=` RAISES ValueError for any key at all
#
# That last row is why this is a table and not a default: the documented call
# is `savefig(path, metadata=alt_metadata(fig, path))`, and handing a non-empty
# dict to a jpeg save turns the happy path into a traceback.
ALT_TEXT_KEY_BY_SUFFIX = {
    ".png": "Description",
    ".pdf": "Subject",
    ".svg": "Description",
    ".svgz": "Description",
}
ALT_TEXT_KEY_DEFAULT = "Description"
# Formats that either drop the description or reject the kwarg outright. Named
# rather than inferred from "not in the table above", so that an unrecognised
# suffix keeps the old behaviour instead of silently losing the description.
ALT_TEXT_UNSUPPORTED_SUFFIXES = frozenset({
    ".ps", ".eps",                                    # carried nowhere
    ".jpg", ".jpeg", ".webp", ".tif", ".tiff",        # raise on any key
    ".raw", ".rgba", ".pgf",
})


def _savefig_suffix(path: Any) -> str | None:
    """The lowercased suffix of a savefig target, or None when there is not one.

    `savefig` also takes an open file or a buffer. An open file knows the name
    it was opened under; a `BytesIO` does not, and its format lives in a
    `format=` kwarg this function never sees. None means "no format to read",
    which the caller treats the same as being passed no path at all.
    """
    import os

    name = getattr(path, "name", path)
    if not isinstance(name, (str, os.PathLike)):
        return None
    return Path(os.fspath(name)).suffix.lower() or None


def alt_metadata(fig: Figure, path: Any = None) -> dict[str, str] | None:
    """The `metadata=` dict for `savefig`, carrying whatever `describe` set.

    Pass the same `path` you are about to save to, so the description lands in
    a field the target format actually has:

        fig.savefig(path, metadata=alt_metadata(fig, path))

    PNG, PDF and SVG all keep a description and none of them agrees with the
    others about what to call it, so the key is chosen from the suffix.

    For a format that carries no description -- ps, or any of the rasters --
    this returns `None` rather than an empty dict, and the difference is not
    cosmetic. matplotlib's guard is `elif metadata is not None: raise`, so an
    empty dict is rejected exactly as hard as a full one; `savefig(path,
    metadata={})` on a jpeg is a traceback. `None` is `savefig`'s own default
    for the argument and the only value those formats accept.

    Called without a path, or with a buffer whose format cannot be read, it
    returns `Description`. That is right for PNG and SVG and is what every
    earlier version returned unconditionally.

    Args:
        fig: The figure `describe` was called on.
        path: The path about to be saved to. The suffix picks the key.

    Returns:
        A dict for `savefig(metadata=)`, or `None` for a format that carries
        no description. Empty when `describe` was never called.
    """
    # Before the empty-description check, because a format that rejects the
    # kwarg rejects `{}` too -- the figure having nothing to say does not make
    # the jpeg save survive.
    suffix = _savefig_suffix(path) if path is not None else None
    if suffix in ALT_TEXT_UNSUPPORTED_SUFFIXES:
        return None
    text = getattr(fig, ALT_TEXT_ATTR, None)
    if not text:
        return {}
    if suffix is None:
        return {ALT_TEXT_KEY_DEFAULT: text}
    return {ALT_TEXT_KEY_BY_SUFFIX.get(suffix, ALT_TEXT_KEY_DEFAULT): text}


def check_alt_text(fig: Figure) -> tuple[bool | str, str]:
    """Whether the figure carries a description for a reader who cannot see it.

    A warning rather than a gate, and deliberately: on a paper the description
    frequently *is* the caption, and the caption lives in the .tex file where
    this cannot see it. Hard-failing every figure in that entirely reasonable
    setup is how a row becomes something everyone learns to skip, which is worse
    than not having it. Where there is no caption — a notebook, a README, a
    slide, a web page — nothing else is carrying this and the row is the only
    thing that will say so.
    """
    text = str(getattr(fig, ALT_TEXT_ATTR, "") or "").strip()
    if not text:
        return "warn", ("no description attached  [FIX] describe(fig, \"...\") "
                        "and pass alt_metadata(fig, path) to savefig, or "
                        "ignore this row if the caption already describes "
                        "the figure")
    if len(text) < ALT_TEXT_MIN_CHARS:
        return "warn", (f"description is {len(text)} characters, under "
                        f"{ALT_TEXT_MIN_CHARS}  [FIX] say what the axes carry "
                        "and what the data shows  [WHY] that names the figure "
                        "rather than describing it")
    return True, f"described in {len(text)} characters"


def _check_alt_text_required(fig: Figure) -> tuple[bool | str, str]:
    """`check_alt_text`, failing where it warns, for a figure with no caption
    to lean on."""
    status, detail = check_alt_text(fig)
    if status is True:
        return status, detail
    return False, detail.replace(
        ", or ignore this row if the caption already describes the figure", "")


def _ground_rgb(fig: Figure, ax: Axes) -> tuple[float, float, float]:
    """The colour behind a panel's marks, 0-1: the page, then the figure's
    face, then the face of each axes sharing the panel's frame. A twin hides
    its own face, so its marks sit on its host's."""
    from matplotlib.colors import to_rgba
    layers = [to_rgba(fig.get_facecolor())]
    owner = ax.figure
    if owner is not None and owner is not fig:
        layers.append(to_rgba(owner.get_facecolor()))
    here = ax.get_position().bounds
    for other in _all_axes(fig):
        if (other is ax or (other.figure is owner and max(
                abs(a - b) for a, b in zip(other.get_position().bounds, here))
                <= FRAME_TOL)):
            if other.get_visible() and other.axison and other.patch.get_visible():
                layers.append(to_rgba(other.get_facecolor()))
    ground = (1.0, 1.0, 1.0)
    for layer in layers:
        ground = _over(layer[:3], layer[3], ground)
    return ground


def _paints(artist: Any) -> list[list[tuple[float, ...]]]:
    """The RGBA paints of each element an artist draws. One element is a line
    with its markers, a patch, or one member of a collection; its face and its
    edge are two paints, and either can make it visible."""
    import numpy as np
    from matplotlib.collections import Collection
    from matplotlib.colors import to_rgba
    from matplotlib.lines import Line2D
    if isinstance(artist, Line2D):
        alpha = artist.get_alpha()
        out = []
        stroke = str(artist.get_linestyle()).strip().lower()
        if stroke not in ("none", "", " ") and artist.get_linewidth() > 0:
            out.append(to_rgba(artist.get_color(), alpha))
        if not _no_marker(artist.get_marker()):
            if str(artist.get_fillstyle()) != "none":
                out.append(to_rgba(artist.get_markerfacecolor(), alpha))
            if artist.get_markeredgewidth() > 0:
                out.append(to_rgba(artist.get_markeredgecolor(), alpha))
        elements = [out]
    elif isinstance(artist, Collection):
        faces = [to_rgba(c) for c in artist.get_facecolor()]
        edges = [to_rgba(c) for c in artist.get_edgecolor()]
        # `EventCollection.get_linewidth` returns one number, not a list.
        widths = [float(w) for w in np.atleast_1d(artist.get_linewidth())]
        widths = widths or [0.0]
        # Cycled independently by matplotlib, so an element is a triple.
        elements = [
            ([faces[k % len(faces)]] if faces else [])
            + ([edges[k % len(edges)]]
               if edges and widths[k % len(widths)] > 0 else [])
            for k in range(max(len(faces), len(edges)))]
    else:
        out = [artist.get_facecolor()] if artist.get_fill() else []
        if artist.get_linewidth() > 0:
            out.append(artist.get_edgecolor())
        elements = [out]
    kept = [tuple(p for p in el if p[3] > 0) for el in elements]
    return [list(el) for el in dict.fromkeys(kept) if el]


def check_mark_contrast(fig: Figure) -> tuple[bool | str, str]:
    """Whether each categorical mark reaches `MARK_CONTRAST_MIN` against the
    ground of its panel, with transparency applied. Run by
    `strict_accessibility` only.

    A mark passes when its face or its edge reaches the floor, so a dark
    outline carries a pale fill. A direct label does not excuse a mark: WCAG
    exempts a graphic whose values are also given as text, and a label that
    names a series gives no values.

    Not measured, so a pass does not cover it: gridlines, marks in
    `INK_TOKENS`, contrast between touching marks, and the colours inside an
    image. Marks over an image or a filled colormap, and marks coloured by
    value, warn as not measured. The ratio is compared unrounded, as WCAG
    asks.
    """
    import math

    from matplotlib.colors import to_hex
    from matplotlib.collections import LineCollection, PathCollection
    from matplotlib.lines import Line2D

    found: dict[str, list[int]] = {}
    unmeasured: list[str] = []
    measured = 0
    lines = others = False
    for i, ax in enumerate(_all_axes(fig)):
        if not ax.get_visible():
            continue
        mapped = [c for c in ax.collections if c.get_visible()
                  and c.get_array() is not None]
        by_value = [c for c in mapped
                    if isinstance(c, (LineCollection, PathCollection))]
        marks = [artist for artist, *_ in _data_artists(ax)]
        if by_value:
            unmeasured.append(f"ax{i} has marks coloured by value")
        if marks and (len(mapped) > len(by_value)
                      or any(im.get_visible() for im in ax.images)):
            unmeasured.append(f"ax{i} has marks over an image or a colormap")
            continue
        ground = _ground_rgb(fig, ax)
        behind = [255 * g for g in ground]
        for artist in marks:
            for paints in _paints(artist):
                measured += 1
                best, paint = max(
                    (_contrast_255([255 * c for c in _over(p[:3], p[3], ground)],
                                   behind), p) for p in paints)
                if best < MARK_CONTRAST_MIN:
                    # A stroke has no edge to darken: an outline drawn as a
                    # path effect is not read.
                    if (isinstance(artist, LineCollection)
                            or isinstance(artist, Line2D)
                            and _no_marker(artist.get_marker())):
                        lines = True
                    else:
                        others = True
                    alpha = f" at alpha {paint[3]:.2g}" if paint[3] < 1 else ""
                    # Floored, so 2.996 cannot print as the 3.00 it misses.
                    said = (f"{to_hex(paint)}{alpha} at "
                            f"{math.floor(best * 100) / 100:.2f}:1")
                    panels = found.setdefault(said, [])
                    if i not in panels:
                        panels.append(i)
    skipped = "; not measured: " + ", ".join(unmeasured) if unmeasured else ""
    if found:
        outline = (f"outline the mark in a dark edge of {FURNITURE_FLOOR_PT}pt "
                   "or more on the page, or ") if others else ""
        return False, (
            f"under {MARK_CONTRAST_MIN}:1 on the ground: "
            + "; ".join(", ".join(f"ax{i}" for i in where) + ": " + said
                        for said, where in found.items())
            + skipped + f"  [FIX] {outline}use a darker hue"
            + (" for a line" if lines and others else "") + "; on white "
            + ", ".join(MARK_CONTRAST_HUES) + " clear it  [WHY] WCAG 2.2 "
            "SC 1.4.11: a reader with low vision may not see the mark at all")
    if unmeasured:
        return "warn", ((f"{measured} marks reach {MARK_CONTRAST_MIN}:1"
                         if measured else "no mark measured")
                        + skipped + "  [FIX] check those marks by eye, or "
                        "give them a dark edge")
    if not measured:
        return True, NOTHING_TO_CHECK + "no categorical marks"
    return True, f"{measured} marks reach {MARK_CONTRAST_MIN}:1 on the ground"


def _rc_equal(a: Any, b: Any) -> bool:
    """Two rcParams values compared, a numpy array of comparisons folded."""
    same = a == b
    if not isinstance(same, bool):
        same = bool(getattr(same, "all", lambda: same)())
    return same


def check_style_sheet(fig: Figure) -> tuple[bool | str, str]:
    """Every key in the sheet against the rcParams that are actually in effect.

    Three separate silent failures land here at once: a color written with a
    leading `#`, a forgotten `plt.style.use`, and an rcParams override applied
    later. All three ship stock matplotlib while every other check passes.

    The first cannot be seen by comparing values. `#` starts a comment in this
    format, so `grid.color: #e1e0d9` parses to no value and matplotlib drops
    the key: the sheet and the live rcParams agree on its absence. So the keys
    the file names are read off its text as well, and any that matplotlib
    knows but did not parse are reported as dropped.

    A warning, not a gate, for one honest reason: a figure built on a *different*
    project's sheet is correct work, and this compares against the global
    rcParams rather than what the figure was drawn under, so a figure built
    inside an `rc_context` that has since exited reads as drift when it is not.
    Both make a hard failure the wrong instrument. The row names the keys.

    Finding no sheet at all warns too, as a `STYLE_SHEET` pointing at a
    missing file does: either way the figure may be stock matplotlib, the case
    this gate was written for. Installed, the sheet is inside the package and
    is always found; only a vendored copy that took the script without it
    reaches this.
    """
    import matplotlib as mpl
    path = _style_sheet()
    if path is None:
        return "warn", (DID_NOT_RUN + "no figure.mplstyle beside this script "
                        "or in assets/, so nothing was compared and a "
                        "forgotten plt.style.use would read clean  [FIX] copy "
                        "figure.mplstyle in beside it, or set STYLE_SHEET")
    if not path.is_file():
        return "warn", (f"STYLE_SHEET is set to {path}, which is not a file: "
                        "nothing was compared, and the sheet you meant is not "
                        "the one in effect either")
    written = mpl.rc_params_from_file(path, use_default_template=False)
    named = []
    for line in path.read_text(encoding="utf-8").splitlines():
        before_comment = line.split("#", 1)[0]
        if ":" in before_comment:
            named.append(before_comment.split(":", 1)[0].strip())
    dropped = sorted({k for k in named if k in mpl.rcParams
                      and k not in written})
    drift = [key for key, value in written.items()
             if key in mpl.rcParams and not _rc_equal(mpl.rcParams[key], value)]
    if dropped:
        return "warn", (f"{len(dropped)} keys in {path.name} did not parse and "
                        f"were dropped: {dropped[:5]}"
                        f"{' ...' if len(dropped) > 5 else ''}  [FIX] write "
                        "colors bare, e1e0d9 not #e1e0d9: # starts a comment "
                        "in a style sheet")
    if not drift:
        return True, f"all {len(written)} keys match {path.name}"
    stock = mpl.rcParamsDefault
    foreign = [k for k in drift if not _rc_equal(mpl.rcParams[k], stock[k])]
    if (len(drift) >= STYLE_FOREIGN_DRIFT_FRAC * len(written)
            and len(foreign) >= STYLE_FOREIGN_KEYS_MIN):
        return True, (NOTHING_TO_CHECK + f"a different sheet is in effect "
                      f"({len(drift)} of {len(written)} keys differ from "
                      f"{path.name}, {len(foreign)} set away from matplotlib's "
                      "defaults)")
    return "warn", (f"{len(drift)} of {len(written)} keys differ from "
                    f"{path.name}: {sorted(drift)[:5]}"
                    f"{' ...' if len(drift) > 5 else ''}  [FIX] the sheet is not "
                    "the one in effect: check plt.style.use, and check no color "
                    "in the sheet was written with a leading #")


# Everything `audit` can hand a gate, named once. A gate asks for a subset of
# these in its `needs`, and a gate that takes one of them without asking runs on
# the default instead - measuring against a 1.0 page scale, say, on a figure
# placed at half width. The test suite reads this to catch that.
GATE_INPUTS = ("r", "canvas", "scale", "placed_frac", "venue", "context_axes")


class Gate(NamedTuple):
    """One row of the audit: what it is called, what runs it, what it needs.

    `func(fig, **needs)` returns `(status, detail)`: `status` is True, False
    or "warn", and a gate marked `advisory` never returns False. `detail` is
    the text the report prints beside the row.

    `name` is the row's stable id, the first item of every row `audit` returns
    and the JSON `name` key. `label`, when set, is what `report` prints in its
    place, for a name a reader cannot decode; empty means print `name`.

    `needs` is the part worth having. The gates do not take the same arguments
    - some want the renderer, some the already-drawn canvas, some the page
    scale - and for as long as `audit` spelled each call out by hand, that
    variation was one hand-written argument list per gate, and nobody could see
    its shape. Declaring it makes the variation data: `audit` supplies what a gate
    asks for, and a new gate says what it wants rather than being wired in.

    The signatures themselves stay as they are. A gate that takes a renderer
    says so in its own parameters, and `check_ink(fig, context_axes=[ax])` is a
    call the style guide teaches a reader to write. Hiding both behind one
    context object would cost more than the uniformity is worth.
    """
    name: str
    func: Callable[..., tuple[bool | str, str]]
    advisory: bool = False
    needs: tuple[str, ...] = ()
    label: str = ""


GATES = (
    Gate("Clipping", check_clipping, needs=("r",)),
    Gate("Text collision", check_collisions, needs=("r",)),
    Gate("Text readability", check_text_readability,
         needs=("r", "canvas", "scale", "placed_frac", "venue")),
    Gate("Contrast stack", check_contrast_stack, label="Opacity levels"),
    Gate("Mark ratio", check_mark_ratio),
    Gate("Overplotting", check_overplotting, advisory=True),
    Gate("Axis redundancy", check_redundancy, needs=("r",)),
    Gate("Type size", check_type_size,
         needs=("r", "scale", "placed_frac", "venue")),
    Gate("Line weight", check_line_weight,
         needs=("scale", "placed_frac", "venue")),
    Gate("Banking", check_banking, advisory=True, label="Aspect (banking)"),
    Gate("Ink coverage", check_ink, advisory=True,
         needs=("context_axes", "canvas")),
    Gate("Series color", check_series_color),
    Gate("Dual axis", check_dual_axis),
    Gate("Form", check_form, label="Chart form"),
    Gate("Identity channel", check_identity_channel, advisory=True,
         label="Hue-only identity"),
    Gate("Label attribution", check_label_attribution, needs=("r",)),
    Gate("Style sheet", check_style_sheet, advisory=True),
    Gate("Contour dash", check_contour_dash, advisory=True),
    Gate("Colormap kind", check_colormap),
    Gate("Fonts", check_fonts, advisory=True),
    Gate("Alt text", check_alt_text, advisory=True),
)

ADVISORY_GATES = _advisory_gates()

# What `strict_accessibility` runs after the rest of `GATES`. The first stands
# in for the advisory row of the same name. Kept out of `GATES`, so the default
# audit returns the rows it always has.
ACCESSIBILITY_GATES = (
    Gate("Alt text", _check_alt_text_required),
    Gate("Mark contrast", check_mark_contrast),
)

# The name `report` prints for a row, where a gate sets one. `audit`, the JSON
# and `suggest_fixes` keep `Gate.name`.
GATE_LABELS = {gate.name: gate.label for gate in GATES if gate.label}


def audit(fig: Figure, scale: float | None = None, placed_frac: float = 1.0,
          *,
          context_axes: Sequence[Axes] | None = None,
          venue: str | None = None,
          strict_accessibility: bool = False,
          ) -> tuple[bool, list[tuple[str, bool | str, str]]]:
    """Run every gate over a figure. Returns `(ok, rows)`.

    `check_palette.check` returns the same shape.

    `rows` are `(label, status, detail)`, one per gate, in the order the report
    prints them. `status` is True, False, or the string "warn"; only a hard
    False sets `ok` to False, so an advisory row reports without gating a
    build.

    `placed_frac` is the fraction of the content width the figure is placed at,
    and `venue` names a row of `VENUE_WIDTH_PT` instead of setting
    `CONTENT_WIDTH_PT` by hand; between them they decide the page scale every
    type and stroke measurement runs through. `scale` overrides that
    calculation outright. `context_axes` names axes whose fill is a context
    surface rather than data ink, which is what stops a filled contourf panel
    reading as saturated.

    `context_axes` and `venue` are keyword-only. `context_axes` is iterated and
    a string is iterable, so a venue in that slot would be read as axes rather
    than raise, and the figure measured at the wrong width.

    Args:
        fig: The built figure. Measured through an Agg canvas at `MEASURE_DPI`
            and handed back on the dpi it arrived on, as `savefig` does, so the
            verdict depends on neither the backend it was made on nor the
            resolution it was set to. Under a HiDPI backend that is the
            authored dpi times the device pixel ratio; `_original_dpi` stays
            the authored one.
        scale: Placed size over authored size, overriding `page_scale`
            outright. Raises ValueError unless finite and above 0.
        placed_frac: Fraction of the content width the figure is placed at.
            Raises ValueError outside (0, 1].
        venue: A key of `VENUE_WIDTH_PT`, overriding `CONTENT_WIDTH_PT`.
        context_axes: Axes whose fill is a context surface, not data ink.
        strict_accessibility: Fail a missing or short description, and add
            the `Mark contrast` row. See `ACCESSIBILITY_GATES`.

    Returns:
        `(ok, rows)`. `rows` are `(label, status, detail)`, one per gate, in
        report order; `ok` is False only when a row is a hard False.
    """
    # Before the gates run: `_rows` catches what a gate raises and calls it a
    # defect in the checker, and these are the caller's.
    if scale is not None:
        _positive("scale", scale)
    _check_placed_frac(placed_frac)
    with _measuring(fig):
        rows = _rows(fig, scale, placed_frac, venue, context_axes,
                     strict_accessibility)
    return all(s is not False for _, s, _ in rows), rows


def _rows(fig: Figure, scale: float | None, placed_frac: float,
          venue: str | None, context_axes: Sequence[Axes] | None,
          strict_accessibility: bool = False,
          ) -> list[tuple[str, bool | str, str]]:
    """Every gate's row, measured on one canvas at `MEASURE_DPI`.

    `audit` calls this inside `_measuring`, so the figure's canvas, layout,
    rcParams and dpi are restored however this returns. A gate that
    raises is caught here, per gate, and becomes a row: False for a hard gate,
    "warn" for an advisory one.
    """
    r, canvas = _renderer(fig)
    available = dict(zip(GATE_INPUTS,
                         (r, canvas, scale, placed_frac, venue, context_axes)))
    # Passed by name, not by position. The gates take these in different
    # orders, and a registry that supplied them positionally would hand a
    # renderer to a `scale` parameter the moment a signature was reordered,
    # which is a wrong number rather than an exception.
    rows: list[tuple[str, bool | str, str]] = []
    gates: tuple[Gate, ...] = GATES
    if strict_accessibility:
        hard = {gate.name for gate in ACCESSIBILITY_GATES}
        gates = (*(g for g in GATES if g.name not in hard),
                 *ACCESSIBILITY_GATES)
    for gate in gates:
        try:
            status, detail = gate.func(
                fig, **{n: available[n] for n in gate.needs})
        except Exception as exc:                            # noqa: BLE001
            # Caught per gate, so a gate that raises costs its own row and
            # every other gate still reports. These gates read matplotlib
            # internals and `matplotlib>=3.8` has no upper bound, so a release
            # nobody has tested against can break one.
            #
            # The verdict follows the gate's own severity rather than being
            # uniformly soft. An advisory that crashed warns; a hard gate that
            # crashed fails, because a gate that measured nothing has not
            # cleared the figure, and reporting it as a pass is the green run
            # that quietly stopped checking.
            #
            # The detail says whose defect it is. A reader whose build just
            # turned red should not go looking at their own figure first.
            status = "warn" if gate.advisory else False
            detail = (f"{GATE_RAISED}{type(exc).__name__}: {exc}  [FIX] this is "
                      f"a defect in the checker, or a matplotlib change it has "
                      f"not caught up with -- not something wrong with the "
                      f"figure. Please report it.")
        rows.append((gate.name, status, detail))
    return rows


def report(fig: Figure, name: str = "", scale: float | None = None,
           placed_frac: float = 1.0,
           *,
           context_axes: Sequence[Axes] | None = None,
           venue: str | None = None, suggest: bool = False,
           strict_accessibility: bool = False) -> bool:
    """`audit()`, printed. Returns the same `ok` bool and nothing else.

    The arguments are `audit`'s, plus `name` for the heading. Advisory rows
    print as WARN and do not change the verdict, so a figure can pass
    with advisories; only a hard FAIL makes this return False.

    `suggest=True` prints what `suggest_fixes.py` has to offer for the marked
    rows, under the table. Off by default and kept in that file rather than
    this one: a gate measures, and what to do about it is a separate claim that
    can be wrong on its own. Several rows get more than one suggestion, because
    the choice between them is the author's.

    This is what the examples and the CLI call. Use `audit()` when the rows
    themselves are wanted rather than a printed table.

    `context_axes`, `venue` and `suggest` are keyword-only, for the reason
    `audit` gives.

    Args:
        fig: The built figure.
        name: A heading for the table.
        scale: Placed size over authored size, overriding `page_scale`
            outright.
        placed_frac: Fraction of the content width the figure is placed at.
        venue: A key of `VENUE_WIDTH_PT`, overriding `CONTENT_WIDTH_PT`.
        context_axes: Axes whose fill is a context surface, not data ink.
        suggest: Print `suggest_fixes` remedies under the table.
        strict_accessibility: Fail a missing or short description, and add
            the `Mark contrast` row. See `ACCESSIBILITY_GATES`.

    Returns:
        `audit`'s `ok` bool. Advisory rows print as WARN without changing it.
    """
    ok, rows = audit(fig, scale, placed_frac,
                     context_axes=context_axes, venue=venue,
                     strict_accessibility=strict_accessibility)
    mode = " (strict accessibility)" if strict_accessibility else ""
    print(f"\nComposition audit{mode}{': ' + name if name else ''}")
    warned = False
    for name, status, detail in rows:
        tag = "WARN" if status == "warn" else ("PASS" if status else "FAIL")
        warned = warned or status == "warn"
        print(f"  [{tag}] {GATE_LABELS.get(name, name):<18} {detail}")
    verdict = VERDICT_PASS if ok else VERDICT_FAIL
    if ok and warned:
        verdict += VERDICT_ADVISORIES
    print(f"\n  -> {verdict}\n")
    if suggest:
        _print_suggestions(rows)
    return ok


def _print_suggestions(rows: Sequence[tuple[str, bool | str, str]]) -> None:
    """The suggestion block, when `report` was asked for one.

    Imported here rather than at module scope, the way `check_palette` is: these
    scripts are meant to be copied into a project one at a time, and a top-level
    import would make the audit unrunnable without a file that only adds advice.
    """
    suggest_fixes = _sibling("suggest_fixes")
    if suggest_fixes is None:
        print("  suggest_fixes.py is not importable beside this file, so no "
              "remedies were offered\n")
        return
    # A vendored `suggest_fixes.py` can predate the `labels` argument.
    import inspect
    takes = inspect.signature(suggest_fixes.format_suggestions).parameters
    extra = {"labels": GATE_LABELS} if "labels" in takes else {}
    lines = suggest_fixes.format_suggestions(rows, indent="  ", **extra)
    if not lines:
        return
    print("  What to do about the marked rows:")
    for line in lines:
        print(line)
    print()


# The one wire format both checkers emit. Bumped when a consumer that reads the
# current one would read the next one wrong; adding a key does not bump it,
# because a reader that indexes by name ignores keys it does not know.
AUDIT_SCHEMA = "figure-gate/audit/1"

# `status` is True, False or "warn" in the tuples, and a JSON consumer should not
# have to know that a bool and a string share a field. Three names, so a filter
# reads `row["status"] == "fail"` rather than `row["status"] is False`.
_STATUS_JSON = {True: "pass", False: "fail", "warn": "warn"}


def _rows_json(rows: list[tuple[str, bool | str, str]]) -> list[dict[str, str]]:
    """`(label, status, detail)` triples as JSON objects, in report order."""
    return [{"name": label, "status": _STATUS_JSON[status], "detail": detail}
            for label, status, detail in rows]


def audit_json(fig: Figure, scale: float | None = None,
               placed_frac: float = 1.0,
               *,
               name: str = "",
               context_axes: Sequence[Axes] | None = None,
               venue: str | None = None,
               strict_accessibility: bool = False) -> str:
    """`audit()`, as a JSON document. Returns the text, and prints nothing.

    `report` is for a person reading a terminal; this is for a build that has to
    decide something. The arguments are `audit`'s, plus `name`, and the verdict
    is the same object `audit` computed: this function serialises, it does not
    re-measure.

    The document carries the measurement context as well as the rows, because a
    verdict without the width it was measured against cannot be read later. A
    figure that passes at `venue="neurips"` and fails at `icml-column` is one
    figure and two true answers, and a stored artifact that records only the
    answer is the one that gets quoted at the wrong width. `scale` is the one the
    gates actually ran at, resolved from `placed_frac` and `venue` rather than
    echoed from the argument, so it is filled in even when the caller passed
    neither.

    `scale` is `page_scale`'s number, which is a ratio and not a length: placed
    size over authored size, `1.0` for a figure measured as authored. The field
    is named for the argument rather than for a unit, because there is no unit to
    name.

    `status` is `"pass"`, `"fail"` or `"warn"`, not the tuple API's
    `True`/`False`/`"warn"`. A JSON consumer should not have to know that one
    field holds a bool for two of the three cases, and `ok` is already the bool
    worth branching on.

    `schema` is `AUDIT_SCHEMA`, and `check_palette.check_json` emits the same
    one. The two documents differ only in `tool` and `inputs`, so a CI step that
    collects both can read `ok` and `rows` out of either without asking which
    checker produced it.

    Args:
        fig: The built figure, measured exactly as `audit` measures it.
        scale: Placed size over authored size, overriding `page_scale`
            outright.
        placed_frac: Fraction of the content width the figure is placed at.
        name: Recorded as `inputs.name`, for telling stored artifacts apart.
        venue: A key of `VENUE_WIDTH_PT`, overriding `CONTENT_WIDTH_PT`.
        context_axes: Axes whose fill is a context surface, not data ink.
        strict_accessibility: Fail a missing or short description, and add
            the `Mark contrast` row. See `ACCESSIBILITY_GATES`.

    Returns:
        A JSON object as text, with `schema`, `tool`, `ok`, `inputs` and `rows`.
    """
    import json

    ok, rows = audit(fig, scale, placed_frac,
                     context_axes=context_axes, venue=venue,
                     strict_accessibility=strict_accessibility)
    return json.dumps({
        "schema": AUDIT_SCHEMA,
        "tool": "check_figure",
        "ok": ok,
        "inputs": {
            "name": name,
            "placed_frac": placed_frac,
            "venue": venue,
            "content_width_pt": content_width_pt(venue),
            "scale": (scale if scale is not None
                      else page_scale(fig, placed_frac, venue)),
            "figsize_in": list(fig.get_size_inches()),
            "context_axes": 0 if context_axes is None else len(context_axes),
            "strict_accessibility": strict_accessibility,
        },
        "rows": _rows_json(rows),
    }, indent=2)


def self_test_figure() -> Figure:
    """A figure that breaks several checks on purpose.

    Kept as a function rather than inlined under __main__ so the test suite can
    assert the gate still fails on it. A gate nobody has watched fail is
    decoration, and this one silently stopped working twice while it was being
    written.
    """
    import matplotlib.pyplot as plt
    fig, (a, b) = plt.subplots(1, 2, figsize=(4, 2))
    for ax in (a, b):
        ax.scatter([1, 2, 3], [1, 2, 3], s=12, alpha=0.4)
        ax.scatter([2], [2], marker="*", s=400, alpha=0.7)
        ax.set_xlabel("a very long axis label that will not fit")
        ax.set_ylabel("Batch size")
    return fig


def figures_from_script(path: Any, argv: Sequence[str] = (), *,
                        cwd: Any = None) -> list[tuple[str, Figure]]:
    """Run a matplotlib script and return the figures it built, as `(name, fig)`.

    A figure is collected when the script saves it, named by the path it was
    saved to, and when it is still open at the end, named `figure N`. A figure
    closed unsaved is not collected, and neither is one open before the call. The script runs as `__main__` on the Agg
    backend, with `argv` as its arguments and its own directory first on
    `sys.path`. `savefig` still writes its file and `show` returns at once.

    Args:
        path: The script.
        argv: Its arguments, without the script name.
        cwd: The directory to run it in. The current one when omitted.

    Returns:
        Saved figures in the order they were first saved, then open ones in
        figure-number order.

    Raises:
        SystemExit: When the script exits with a nonzero code. Any other
            exception the script raises propagates.
    """
    import os
    import runpy

    import matplotlib
    matplotlib.use("agg")
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure as _Figure

    script = Path(path).resolve()
    found: dict[int, tuple[str, Figure]] = {}
    real_savefig, real_show = _Figure.savefig, plt.show

    def savefig(self: Figure, fname: Any, *args: Any, **kwargs: Any) -> Any:
        if id(self) not in found:
            found[id(self)] = (os.fspath(fname) if isinstance(fname, (str, os.PathLike))
                               else f"figure {getattr(self, 'number', '?')}", self)
        return real_savefig(self, fname, *args, **kwargs)

    already_open = set(plt.get_fignums())
    saved_argv, saved_path, saved_cwd = list(sys.argv), list(sys.path), os.getcwd()
    _Figure.savefig = savefig  # type: ignore[method-assign]
    plt.show = lambda *args, **kwargs: None
    try:
        sys.argv = [str(script), *argv]
        sys.path.insert(0, str(script.parent))
        if cwd is not None:
            os.chdir(cwd)
        try:
            runpy.run_path(str(script), run_name="__main__")
        except SystemExit as stop:
            if stop.code not in (None, 0):
                raise
        for num in sorted(set(plt.get_fignums()) - already_open):
            fig = plt.figure(num)
            if id(fig) not in found:
                found[id(fig)] = (f"figure {num}", fig)
    finally:
        _Figure.savefig = real_savefig  # type: ignore[method-assign]
        plt.show = real_show
        sys.argv, sys.path[:] = saved_argv, saved_path
        os.chdir(saved_cwd)
    return list(found.values())


def _parse_args(argv: Sequence[str]) -> Any:
    """The command line as a namespace: `venues`, `config`, `script`, `venue`,
    `script_argv`. Anything it cannot act on exits 2, because falling through
    to the self-test exits 0 without reading the caller's figure."""
    import argparse

    head, rest = list(argv), []
    split = "--" in head
    if split:
        at = head.index("--")
        head, rest = head[:at], head[at + 1:]
    ap = argparse.ArgumentParser(
        prog="check-figure", allow_abbrev=False,
        usage="%(prog)s [-h] [--venues | --config | "
              "--script PATH [--venue NAME] [--strict-accessibility] "
              "[-- ARGS ...]]",
        description="Audit the figures a matplotlib script draws. With no "
                    "arguments, run the self-test on a deliberately bad figure.")
    ap.add_argument("--script", metavar="PATH",
                    help="run PATH and audit every figure it saves or leaves "
                         "open; arguments after -- go to it")
    ap.add_argument("--venue", metavar="NAME",
                    help="the venue whose width and type limits apply")
    ap.add_argument("--strict-accessibility", action="store_true",
                    help="fail a figure with no description, or with a mark "
                         "under 3:1 against its background")
    ap.add_argument("--venues", action="store_true",
                    help="list the venue names and widths")
    ap.add_argument("--config", action="store_true",
                    help="print the configuration in effect and its keys")
    args, extra = ap.parse_known_args(head)
    if extra:
        hint = next((f"; to audit a script, use --script {a}" for a in extra
                     if a.endswith(".py") and args.script is None), "")
        ap.error("unrecognized arguments: " + " ".join(extra) + hint)
    if args.script is None and (args.venue is not None or split
                                or args.strict_accessibility):
        ap.error("--venue, --strict-accessibility and arguments after -- "
                 "need --script PATH")
    args.script_argv = rest
    return args


def main() -> None:
    """The `check-figure` command. With no arguments it runs the self-test and
    exits 0 when the gate correctly rejects a bad figure, so a build can verify
    the checker itself is still working."""
    import sys
    args = _parse_args(sys.argv[1:])
    # Before the matplotlib import, not after: `--venues` prints a dict of
    # numbers and needs nothing installed to do it.
    if args.venues:
        print("\nContent widths, in points. Pass one as venue= to audit().")
        print("Verify against `\\the\\textwidth` in your own document before "
              "trusting one for anything that matters.\n")
        for name, pt in sorted(VENUE_WIDTH_PT.items()):
            print(f"  {name:<16} {pt:>7.2f} pt   ({_round_down(pt / 72, 2):.2f} in)")
        print()
        return

    # Same reason as `--venues`: reading a TOML file and listing the keys it may
    # set needs tomllib and nothing else. A project checking which file its build
    # picks up should not have to have matplotlib to find out.
    if args.config:
        found = find_config()
        if found is None:
            print("\nNo configuration file found at or above this directory.")
            print("Write a figure-gate.toml, or a [tool.figure-gate] table in "
                  "pyproject.toml.\n")
        else:
            applied = load_config(found)
            print(f"\n{found}")
            if applied:
                for name, value in sorted(applied.items()):
                    print(f"  {name:<32} {value!r}")
            else:
                print("  sets nothing")
            print()
        print("Keys this version accepts:")
        for name in config_keys():
            print(f"  {name}")
        print()
        return

    try:
        import matplotlib
    except ImportError:
        raise SystemExit(
            "check_figure.py needs matplotlib (numpy comes with it; scipy is "
            "optional and only a speed-up):\n"
            "    pip install matplotlib\n\n"
            "The composition RULES are library-agnostic and written up in the "
            "style guide; only this automated check is matplotlib-specific. On "
            "another plotting stack, apply the rules by hand or port the "
            "checks - each one reads geometry any library can report.") from None

    matplotlib.use("agg")
    if args.script is not None:
        script, venue = args.script, args.venue
        found = find_config()
        if found is not None:
            load_config(found)
            print(f"\nThresholds from {found}")
        figures = figures_from_script(script, args.script_argv)
        if not figures:
            print(f"{script} built no figure, so nothing was audited",
                  file=sys.stderr)
            raise SystemExit(2)
        passed = [report(fig, name, venue=venue,
                         strict_accessibility=args.strict_accessibility)
                  for name, fig in figures]
        raise SystemExit(0 if all(passed) else 1)

    composed = report(self_test_figure(), "self-test (expected: FAIL)")
    if composed:
        raise SystemExit(
            "The self-test figure passed, which means the checker is broken.")
    print("  The gate correctly rejected a deliberately bad figure.\n")


if __name__ == "__main__":
    main()

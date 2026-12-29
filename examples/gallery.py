"""Twenty-four figures hard enough to be worth checking.

    python examples/gallery.py [output-directory]

`demo.py` is the method in miniature: one panel, three curves, every rule
visible at once. It is also easy for a gate to pass, which is the wrong thing
for a gate to be good at. This file is the other half of the evidence — the
compositions where the checks have somewhere to hide:

    gallery-small-multiples.png   shared scales, panel letters, per-panel color
    gallery-field.png             a filled field, isolines, a colorbar
    gallery-schematic.png         boxes and arrows, no axes at all
    gallery-forms.png             the three forms `choosing-a-form.md` argues for
    gallery-convergence.png       log-log error against h, with a slope triangle
    gallery-orbit.png             a dense attractor, where density IS the finding
    gallery-encoding.png          three colormap kinds, one per panel
    gallery-uncertainty.png       bands, direct labels under them, a log scale
    gallery-counts.png            bars from zero, and a second unit for them
    gallery-residual.png          a signed field: the fourth colormap kind
    gallery-density.png           marks that vary in area, then bins instead
    gallery-callout.png           an annotation that points with a leader line
    gallery-secondary-scale.png   one quantity carried on two unit scales
    gallery-survival.png          a Kaplan-Meier staircase, with censoring ticks
    gallery-raster.png            spike times by trial, drawn as an event plot
    gallery-rose.png              a direction, on the projection it belongs on
    gallery-parity.png            predicted against observed, and a 1:1 line
    gallery-phase.png             boundaries named by labels set along them
    gallery-trendmap.png          a field with its own significance faded out
    gallery-broadening.png        an inset carrying its own four curves
    gallery-classifiers.png       crossing ROC curves keyed by a legend
    gallery-abundance.png         grouped bars keyed by one figure legend
    gallery-dose-response.png     a red-green pair carried by marker and dash
    gallery-interrupted.png       a coloured rule-change line across a series

Figures eight to eleven exist because measuring the first seven against every
gate found rows that had never seen anything: no figure drew a band, a bar, a
diverging map, a signed contour set or a `scatter`, so five checks had returned
a passing row seven times over without once running the code that decides. A
gate that passes by having seen nothing looks exactly like a gate that passed.

The twentieth is there for a construct rather than a form. Ten rows were taught
to look inside `ax.inset_axes` and the corpus had no figure with one carrying
data, so the sweep that shipped that fix had nothing it could move.

The last four are there for the series-colour row, whose pair selection the
corpus barely reached: most panels compared one pair, orange against sky blue.
Each draws one way a pair comes in front of the gates: a legend, a figure
legend, a second channel, and a reference line crossing a series.

Figures fourteen to nineteen answer the same question asked mechanically rather
than by eye. Run under coverage, the thirteen never reached a rotated label's
oriented box, a `LineCollection`'s widths, a step drawstyle, a polar axes, a
per-point alpha array, or the equal-radii path in the overplotting gate: 281
statements of `check_figure.py` the corpus could not speak for. Each of the six
is a form a reader would recognise before it is a branch, which is the order
that matters, and together they took that 281 down to 239. The palette audit
below took `check_palette.py` from 74% to 82% on the same measurement.

Each one is audited and the script exits non-zero if any figure fails, so these
are regression tests with pictures attached rather than decoration. `main` also
runs `check_palette` over the sheet's own palette, which no figure exercises:
the composition gates read hues off the artists, which is a different question
from whether the palette was sound before anything was drawn with it.

Importing this file builds nothing. The twenty-four builders are importable and
each returns its figure, so a change to a gate can be measured against the
corpus:

    import gallery
    gallery.OUT = None                  # build, audit, write nothing
    fig = gallery.field()

Writing them found defects in the checks themselves. Nine are named below, and
the comments say which; 0.9.0's changelog names the rows the callout and
secondary-axis figures exposed. The readability gate reported a schematic's
invisible tick labels, `check_ink` called every colorbar a saturated panel, the
line-weight gate measured a colorbar's own dividers, a path and its start
marker in one hue read as a wrapped color cycle, testing a label's backdrop
against its dominant color failed every annotation ever placed on a heatmap,
`check_label_attribution` was passing nearly everything it was given, and
`_encloses` tested a band's outline through the affine part of the transform
only, so on a log axis a confidence band stopped being its own curve's band and
became its rival.

The last two came in with those six figures, and both were in code no figure
had ever run: `check_line_weight` raised TypeError on an `EventCollection`,
because a collection reports one width where every other reports a sequence;
and `check_label_attribution` counted a curve's own censoring ticks as a rival
series, which sits 0px away by construction because it is drawn ON the curve,
so no placement of the label could clear it.

Four defects were in the FIGURES and no gate caught any: the schematic's
feedback loop ran off the bottom of the canvas, the convergence plot's slope
triangle sat in the only corner its direct labels could use, the survival
curves stopped at the last event and left their tail censoring ticks floating
with no line beneath them, and the regime diagram's boundary labels were
rotated by the data slope rather than the slope on the page, which on log axes
is a different number and left both strings lying flat beside a rising curve.
All four were obvious in the PNG and invisible to every check. That is step 7
of SKILL.md's procedure, "render a PNG and look at it", and it is why the
procedure has a step 7.
"""

from pathlib import Path
import functools
import sys

import matplotlib
import numpy as np

matplotlib.use("agg")
import matplotlib.pyplot as plt
from matplotlib import patheffects as pe
from matplotlib.patches import FancyBboxPatch

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / "skill"
sys.path.insert(0, str(SKILL / "scripts"))

import check_figure as cf          # noqa: E402

STYLE = SKILL / "assets" / "figure.mplstyle"

# Where `finish` writes. Same optional argument as `demo.py`, and for the same
# reason: a test that runs this file must not rewrite the committed PNGs.
# Resolved in `main` rather than from `sys.argv` at import,
# because under a test runner `sys.argv[1]` is the runner's own argument and
# this file would take it for an output directory.
OUT: Path | None = HERE

# Read under the sheet, not with it left in effect, for the reason `demo.py`
# gives. See `styled`.
with plt.style.context(str(STYLE)):
    SERIES = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    SURFACE = plt.rcParams["axes.facecolor"]
INK = "#000000"
MUTED = "#777570"

results: list[tuple[str, bool]] = []


def styled(build):
    """Run one builder with the skill's sheet in effect, and only then.

    The sheet has to be live while the figure is constructed, and it has to be
    live through `finish`, because `check_style_sheet` compares the rcParams
    that are in effect against the sheet on disk. Both happen inside the
    builder, so wrapping the builder covers both and leaves the import inert.
    """
    @functools.wraps(build)
    def run(*args, **kwargs):
        with plt.style.context(str(STYLE)):
            return build(*args, **kwargs)
    return run


def finish(fig, name, description, **audit_kw):
    """Describe, audit, save. In that order, on purpose — `describe` before
    `audit` because the alt-text row is part of what is being checked, and
    `audit` before `savefig` because a figure that fails should still be
    written out so you can look at what failed.

    Returns the figure, and with `OUT` set to None writes nothing and leaves it
    open. That is the mode for measuring a change against this corpus, which
    is the evidence a gate is checked against.
    """
    cf.describe(fig, description)
    ok = cf.report(fig, name, **audit_kw)
    results.append((name, ok))
    if OUT is None:
        return fig
    out = OUT / f"{name}.png"
    # `alt_metadata` takes the path so it can pick a key the format has. PNG
    # takes `Description`; PDF's info dictionary does not have one, and asking
    # for it there makes matplotlib warn on every save.
    fig.savefig(out, metadata=cf.alt_metadata(fig, out))
    plt.close(fig)
    return fig


# --- 1. small multiples ------------------------------------------------------
# Four panels, one shared pair of scales. The composition rule is that panels
# sharing a scale share their axis furniture, and the gate that enforces it
# (`check_redundancy`) is the reason this is a `subplots(..., sharex, sharey)`
# rather than four independently labelled axes.

@styled
def small_multiples():
    rng = np.random.default_rng(11)
    epochs = np.arange(1, 41)
    datasets = ("CIFAR-10", "CIFAR-100", "SVHN", "Tiny-ImageNet")
    floors = (0.08, 0.31, 0.05, 0.44)

    fig, axes = plt.subplots(2, 2, figsize=(7.2, 5.0), sharex=True,
                             sharey=True, constrained_layout=True)

    for k, (ax, name, floor) in enumerate(zip(axes.flat, datasets, floors)):
        for j, (color, rate, label) in enumerate(
                zip(SERIES[:2], (0.09, 0.16), ("SGD", "Adam"))):
            y = floor + (1.0 - floor) * np.exp(-rate * epochs)
            y = y + 0.012 * rng.standard_normal(epochs.size)
            ax.plot(epochs, y, color=color, label=label)
            # Direct labels once, in the first panel only. Repeating them in
            # all four would be the identity restated three times it was not
            # needed; putting them in a legend would leave the reader matching
            # a faint swatch to a faint curve, which is the thing the guide
            # spends most of its color section arguing against.
            #
            # ALIGNMENT: these curves fall, so clear ground above one runs to
            # the RIGHT of the anchor and clear ground below runs to the LEFT.
            # `ha="center"` puts both ends of the box back down on the line.
            if k == 0:
                side = 1 if j == 0 else -1
                at, span = 14, 9
                lo, hi = ((at, at + span) if side > 0 else (at - span, at))
                w = (epochs >= lo) & (epochs <= hi)
                y_at = y[w].max() if side > 0 else y[w].min()
                ax.annotate(label, (at, y_at), textcoords="offset points",
                            xytext=(0, 6 * side),
                            ha="left" if side > 0 else "right",
                            va="bottom" if side > 0 else "top", color=INK)
        # The panel letter register. `(a)` in the title slot rather than a
        # free-floating text call, so constrained_layout reserves room for it
        # and the type-size gate measures it like any other string.
        ax.set_title(f"({'abcd'[k]}) {name}", loc="left")

    # One label per shared scale, not one per panel: the sharing runs along the
    # axis the panels are stacked on, and repeating it four times is the exact
    # redundancy the gate names.
    fig.supxlabel("Training epoch")
    fig.supylabel("Validation loss")

    return finish(fig, "gallery-small-multiples",
           "Validation loss against training epoch on four datasets, SGD "
           "against Adam. Adam falls faster on all four and reaches a lower "
           "floor on CIFAR-10 and SVHN; on CIFAR-100 and Tiny-ImageNet the two "
           "converge to the same floor and only the speed differs.")


# --- 2. a filled field with isolines and a colorbar --------------------------
# The context-surface case for `check_ink`: a contourf backdrop covers the
# whole panel, so measured as data ink it reads 100% and the row warns. `context_axes` says the fill is
# ground rather than figure, and the ink fraction is measured off what sits on
# top of it.

@styled
def field():
    gx, gy = np.meshgrid(np.linspace(-2.2, 2.2, 400),
                         np.linspace(-1.6, 2.4, 400))
    # Rosenbrock, on a log scale so the valley is visible rather than a single
    # black hairline against a saturated everything-else.
    z = np.log10(1.0 + (1 - gx) ** 2 + 60 * (gy - gx ** 2) ** 2)

    fig, ax = plt.subplots(figsize=(6.4, 4.4), constrained_layout=True)
    fill = ax.contourf(gx, gy, z, levels=24, cmap="viridis")
    # Isolines over the fill: structure on the context surface, not a fourth
    # series, so they take the surface color rather than a palette slot. The
    # guide's rule is that a context surface gets structure and not just a hue
    # — an unstructured gradient gives the eye no edge to hold.
    #
    # Six levels. Isoline density is a legibility budget and the labels are
    # spending from the same one: at sixteen no band in the panel is wide
    # enough to set a word in, and the readability check measured 41% of
    # 'start' on other ink.
    ax.contour(gx, gy, z, levels=6, colors=SURFACE, linewidths=1.0,
               alpha=1.0, linestyles="solid")

    # A descent path over the field. Drawn as a path because these points ARE
    # ordered — the encoding asserts a sequence and the sequence exists.
    # f = (1 - x)^2 + 60(y - x^2)^2, so the step is the true gradient rather
    # than a plausible-looking one: a figure that illustrates gradient descent
    # and descends along something else is a diagram of nothing.
    p = np.array([[-1.75, 2.15]])
    for _ in range(6000):
        x0, y0 = p[-1]
        grad = np.array([-2 * (1 - x0) - 240 * x0 * (y0 - x0 ** 2),
                         120 * (y0 - x0 ** 2)])
        p = np.vstack([p, p[-1] - 0.0009 * grad])
    ax.plot(p[:, 0], p[:, 1], color=SERIES[4], lw=1.8, zorder=3,
            solid_capstyle="round", label="descent path")
    ax.plot(*p[0], marker="o", color=SERIES[4], ms=5, zorder=4, linestyle="none",
            label="start")
    ax.plot(1.0, 1.0, marker="*", color=SURFACE, ms=11, zorder=4,
            linestyle="none", markeredgecolor=INK, markeredgewidth=0.8,
            label="optimum")

    # THE ONE FIGURE HERE THAT DOES NOT GET DIRECT LABELS, and the exception is
    # the interesting part. Direct labels beat a legend everywhere else in this
    # repo. On a field they need clear ground, and this field has none: a scan
    # of every position in the panel found flat, dark-enough ground only in the
    # valley basin, nowhere near either point being named. Casing does not
    # rescue it either — over a field a halo does not sit behind the label, it
    # deletes the field under the label.
    #
    # So the labels come off the field and onto the page, where the surface is
    # uniform by construction. `check_identity_channel` is satisfied without
    # color doing the work alone, because the three handles are a line, a dot
    # and a star.
    fig.legend(loc="outside lower center", ncols=3, frameon=False)

    ax.set_xlabel("$x_1$")
    ax.set_ylabel("$x_2$")
    # contourf fills exactly the sampled rectangle; without this matplotlib
    # pads the view and the figure ships with a bare strip of page along two
    # edges of what reads as a continuous field.
    ax.set_xlim(gx.min(), gx.max())
    ax.set_ylim(gy.min(), gy.max())
    bar = fig.colorbar(fill, ax=ax, pad=0.02)
    bar.set_label(r"$\log_{10}(1 + f)$")
    # The colorbar's own outline is furniture; matplotlib draws it in the
    # foreground color, which on this sheet is the axis rule already.
    bar.outline.set_linewidth(0.0)

    return finish(fig, "gallery-field",
           "Rosenbrock function on a log scale as a filled viridis field with "
           "isolines, and a 6000-step gradient descent path from "
           "(-1.75, 2.15). The path drops into the curved valley within two "
           "steps and then crawls along it, ending at (0.93, 0.86), still "
           "short of the optimum at (1, 1).",
           context_axes=[ax])


# --- 3. a schematic with no axes ---------------------------------------------
# The figure the checker understands least and the reader understands fastest.
# Nothing here is data, so most gates have nothing to say — which is the point
# of including it. What still applies is type size, clipping, readability, and
# whether the ink is legible; those are the ones that break schematics in
# practice, and they are exactly the ones that survive `ax.axis("off")`.

@styled
def schematic():
    fig, ax = plt.subplots(figsize=(7.2, 2.6), constrained_layout=True)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 34)
    ax.axis("off")

    stages = [("Candidate\npool", 6), ("Surrogate\nmodel", 29),
              ("Acquisition", 52), ("Wet lab", 75)]
    W, H, Y = 19, 13, 11

    for label, x in stages:
        # White fill, colored rule, ink text. A colored FILL would put the text
        # on a surface it has to clear 4.5:1 against, and only two slots in the
        # palette manage that with black text — so the identity rides on the
        # edge, where the 3:1 mark threshold applies and the whole palette
        # qualifies.
        ax.add_patch(FancyBboxPatch(
            (x, Y), W, H, boxstyle="round,pad=0,rounding_size=1.2",
            linewidth=1.0, edgecolor=SERIES[0], facecolor=SURFACE))
        ax.text(x + W / 2, Y + H / 2, label, ha="center", va="center",
                color=INK, linespacing=1.35)

    for _, x in stages[:-1]:
        ax.annotate("", xy=(x + W + 5.2, Y + H / 2), xytext=(x + W + 1.0,
                                                             Y + H / 2),
                    arrowprops=dict(arrowstyle="-|>", color=MUTED, lw=1.0,
                                    shrinkA=0, shrinkB=0))

    # The feedback edge is the whole point of the diagram, so it gets the
    # second slot and a weight the forward arrows do not have. It is drawn
    # solid: dashing means unobserved, projected or threshold, and this loop is
    # none of those — it is the measured labels going back into the model.
    # Drawn as an explicit three-segment path rather than with
    # `connectionstyle="bar"`. The bar's drop is a FRACTION of the span between
    # the two ends, so on a wide loop it reached fifteen units below an axes
    # that stops at zero and the figure shipped with two vertical stubs running
    # off the bottom edge and no loop between them. Nothing gates that — the
    # stubs are inside the canvas, so the clipping check is satisfied — which
    # is what step 7 of the procedure is for.
    LOOP_Y = 5.0
    ax.plot([75 + W / 2, 75 + W / 2, 29 + W / 2],
            [Y, LOOP_Y, LOOP_Y], color=SERIES[1], lw=1.4,
            solid_joinstyle="miter", zorder=1)
    ax.annotate("", xy=(29 + W / 2, Y), xytext=(29 + W / 2, LOOP_Y),
                arrowprops=dict(arrowstyle="-|>", color=SERIES[1], lw=1.4,
                                shrinkA=0, shrinkB=0))
    ax.text((29 + 75) / 2 + W / 2, LOOP_Y - 1.4,
            "measured labels retrain the surrogate",
            ha="center", va="top", color=INK)

    return finish(fig, "gallery-schematic",
           "A four-stage active learning loop: a candidate pool feeds a "
           "surrogate model, an acquisition function ranks its predictions, "
           "and the top candidates go to the wet lab. Measured labels return "
           "from the wet lab to retrain the surrogate.")


# --- 4. three forms in one figure --------------------------------------------
# Three panels that deliberately do NOT share a scale, so the redundancy gate
# has to tell "repeated furniture" apart from "three different measurements".
# Each panel is a form `choosing-a-form.md` argues for against a more obvious
# alternative, and the caption of each names the alternative it beats.
#
# Panel (a) warns for overplotting, at 71% of its fourteen marks in contact, and
# the warning is right: rendered on its own the strip draws those fourteen as
# seven blobs, so half of them are not separately countable and "every point" is
# doing less work here than the comment below claims. It is left as it stands
# because widening the jitter is a change to the figure and not to the gate, and
# because it is the corpus's only worked example of a small-n cloud tripping a
# row whose remedy ("thin counts or switch to hexbin") has nothing to offer at
# n = 14. Measured: at +/-0.20 jitter the same fourteen marks fall to 43%.

@styled
def forms():
    rng = np.random.default_rng(4)
    fig, (a, b, c) = plt.subplots(1, 3, figsize=(7.6, 2.9),
                                  constrained_layout=True)

    # (a) Every point, because n is small. A box plot here would hide both n
    # and the bimodality in the second group, and both are the finding.
    groups = ("Control", "Treated")
    samples = [rng.normal(0.42, 0.06, 14),
               np.concatenate([rng.normal(0.38, 0.04, 7),
                               rng.normal(0.71, 0.04, 7)])]
    for i, (_name, vals) in enumerate(zip(groups, samples)):
        jitter = rng.uniform(-0.09, 0.09, vals.size)
        a.plot(np.full(vals.size, i) + jitter, vals, linestyle="none",
               marker="o", ms=4.5, color=SERIES[i], alpha=1.0)
        a.plot([i - 0.19, i + 0.19], [vals.mean()] * 2, color=INK, lw=1.4)
    a.set_xticks(range(len(groups)), groups)
    a.set_xlim(-0.5, 1.5)
    a.set_ylabel("Binding fraction")
    a.set_title("(a) every point", loc="left")

    # (b) Paired measurements as a slope graph. Two bars would throw the
    # pairing away, and the pairing is what the panel is about: every one of
    # the twelve individuals rises, and the spread they start from is wider
    # than the change itself, neither of which survives a pair of means.
    # `after` adds a normal centred at 0.11 with a spread of 0.05, so a drop
    # needs a draw 2.2 sigma low, and under this seed the smallest gain is
    # 0.047. `test_alt_text_numbers.py` counts the rises.
    before = rng.uniform(0.22, 0.68, 12)
    after = before + rng.normal(0.11, 0.05, 12)
    for lo, hi in zip(before, after):
        b.plot([0, 1], [lo, hi], color=MUTED, lw=1.0, zorder=1)
    b.plot(np.zeros(12), before, linestyle="none", marker="o", ms=4,
           color=SERIES[0], zorder=2)
    b.plot(np.ones(12), after, linestyle="none", marker="o", ms=4,
           color=SERIES[1], zorder=2)
    b.set_xticks([0, 1], ["Before", "After"])
    b.set_xlim(-0.35, 1.35)
    b.set_title("(b) pairing kept", loc="left")

    # (c) A reliability diagram against the diagonal. The diagonal is the
    # reference, so it wears an ink token rather than a series slot — a
    # reference line is not a third condition.
    # Ten bins of 200 cases, each at its mean prediction, with a 95% Wilson
    # interval on the observed frequency.
    per_bin, z = 200, 1.96
    predicted = np.sort(rng.uniform(0, 1, 10 * per_bin))
    event = rng.uniform(size=predicted.size) < predicted ** 1.45
    at = predicted.reshape(10, per_bin).mean(axis=1)
    observed = event.reshape(10, per_bin).mean(axis=1)
    shrink = 1 + z ** 2 / per_bin
    centre = (observed + z ** 2 / (2 * per_bin)) / shrink
    half = z / shrink * np.sqrt(observed * (1 - observed) / per_bin
                                + z ** 2 / (4 * per_bin ** 2))
    c.plot([0, 1], [0, 1], color=MUTED, lw=1.0, zorder=1)
    c.vlines(at, centre - half, centre + half, color=SERIES[2], lw=1.2,
             zorder=2)
    c.plot(at, observed, marker="o", ms=4, color=SERIES[2], zorder=3)
    c.set_xlabel("Predicted, 200 per bin")
    c.set_ylabel("Observed")
    c.set_xlim(0, 1)
    c.set_ylim(0, 1)
    c.set_aspect("equal")
    c.set_title("(c) against the ideal", loc="left")

    return finish(fig, "gallery-forms",
           "Three panels. (a) Binding fraction for 14 controls and 14 treated "
           "samples, every point shown: the treated group is bimodal, which a "
           "box plot would hide. (b) Twelve paired before-and-after "
           "measurements as a slope graph: all twelve rise. (c) A "
           "reliability diagram, 200 cases per bin with 95% intervals: "
           "observed frequency is below the predicted probability in every "
           "bin, so the model over-predicts.")


# --- 5. the convergence plot -------------------------------------------------
# The characteristic figure of numerical analysis, and the one with the most
# convention attached to it: error against step size on log-log axes, with a
# slope triangle stating the observed order. The convention exists because the
# reader's question is not "how big is the error" but "what power of h is it",
# and on log-log a power law is a straight line whose SLOPE is the answer. Every
# rule below follows from that one fact.

@styled
def convergence():
    h = np.logspace(-3.2, -0.6, 12)
    methods = (("forward Euler", 1, 0.55),
               ("Heun", 2, 0.40),
               ("RK4", 4, 0.30))

    fig, ax = plt.subplots(figsize=(5.4, 4.2), constrained_layout=True)
    for (name, order, c), color in zip(methods, SERIES):
        # Round-off floor added on purpose: a convergence plot that descends
        # forever is a plot of the model, not of the computation. RK4 hits
        # double-precision noise at the left edge, which is the finding a real
        # study reports and the reason the fitted slope is taken from the
        # asymptotic middle rather than from the whole range.
        err = c * h ** order + 2e-16 / h
        ax.loglog(h, err, marker="o", ms=3.5, color=color, label=name)
        # Labelled at the LEFT, not at the right end past the last marker. Out
        # in the right margin the three labels sit 29px from their own curve and
        # 35px from a neighbour's, and `check_label_attribution` fails all
        # three: a label outside the data is not resolved by proximity to
        # anything. On a log-log fan the curves
        # are three decades apart at small h and the labels are unambiguous
        # there.
        #
        # ALIGNMENT: these curves rise left to right, so clear ground above one
        # runs to the LEFT of the anchor. Anchored on the highest sample across
        # the label's own span, so the box clears the round-off wobble too.
        at = 4
        window = slice(max(at - 3, 0), at + 1)
        ax.annotate(name, (h[at], err[window].max()),
                    textcoords="offset points", xytext=(0, 6),
                    ha="right", va="bottom", color=INK)

    # The slope triangle. It is a *statement of the observed order*, so it is
    # drawn against the fitted slope rather than the theoretical one, and it
    # sits on clear ground rather than on the curve it describes.
    # Bottom right, under RK4. The upper left is the only clear ground for the
    # direct labels, and two things in one empty corner collide.
    x0, x1 = 3.0e-2, 1.0e-1
    y0 = 1.0e-10
    y1 = y0 * (x1 / x0) ** 2
    ax.plot([x0, x1, x1, x0], [y0, y0, y1, y0], color=MUTED, lw=1.0)
    ax.annotate("2", ((x0 * x1) ** 0.5, y0), textcoords="offset points",
                xytext=(0, -9), ha="center", va="top", color=INK)

    ax.set_xlabel("Step size $h$")
    ax.set_ylabel(r"$\max_n |y_n - y(t_n)|$")
    # No equal aspect. One decade of x is not one decade of y here and cannot
    # be: the errors span twelve decades and the step sizes three, so forcing
    # it would produce a sliver four times taller than it is wide. This is
    # exactly why the slope triangle is drawn rather than left to the reader —
    # it states the reference slope IN THE PANEL'S OWN distorted space, where a
    # protractor would be useless and a comparison against the triangle is not.
    ax.set_xlim(h[0] / 1.6, h[-1] * 1.6)

    return finish(fig, "gallery-convergence",
           "Maximum global error against step size for forward Euler, Heun and "
           "RK4 on log-log axes, over step sizes from 1e-3.2 to 1e-0.6. Each "
           "method is a straight line of slope 1, 2 and 4 respectively; a slope "
           "triangle marks slope 2 for reference. RK4 flattens at the smallest "
           "step sizes, where double-precision round-off dominates truncation.")


# --- 6. a dense orbit diagram ------------------------------------------------
# The case where overplotting is the message rather than a defect: a bifurcation
# diagram IS a density plot, and the black mass in the chaotic regime is the
# finding. The gate warns, correctly, and the warning is one to read and accept
# — which is the whole reason the context-dependent checks warn instead of
# failing. A gate everyone learns to ignore is worse than no gate.
#
# The row warns at 95% of 168000 marks in contact. `check_overplotting` reads
# marker-only `plot` lines as well as `ax.collections`, and the number is what a
# one-pixel marker gives — `marker=","` is the one marker matplotlib does not
# scale by `markersize`, so reading the size off the property instead of off the
# drawn path put this at a radius seventeen times its own and reported 100%.

@styled
def orbit():
    rs = np.linspace(2.5, 4.0, 1400)
    keep, burn = 120, 400
    x = np.full(rs.size, 0.4)
    for _ in range(burn):
        x = rs * x * (1 - x)
    xs = np.empty((keep, rs.size))
    for k in range(keep):
        x = rs * x * (1 - x)
        xs[k] = x

    fig, ax = plt.subplots(figsize=(6.8, 4.0), constrained_layout=True)
    # One mark, one opacity, one hue: this is a single object seen at density,
    # not several series. Ink rather than a palette slot for the same reason —
    # nothing here carries a categorical identity.
    ax.plot(np.repeat(rs, keep), xs.T.ravel(), linestyle="none", marker=",",
            color=INK, alpha=0.35, rasterized=True)

    # The two structural facts a reader wants marked, on clear ground above the
    # attractor rather than inside it.
    for r, _name in ((3.0, "period doubles"), (3.5699, "chaos onset")):
        ax.axvline(r, color=MUTED, lw=1.0, zorder=1)
    ax.annotate("first doubling\n$r = 3$", (3.0, 0.06), textcoords="offset points",
                xytext=(-6, 0), ha="right", va="bottom", color=INK)
    ax.annotate("onset of chaos\n$r \\approx 3.57$", (3.5699, 0.06),
                textcoords="offset points", xytext=(-6, 0), ha="right",
                va="bottom", color=INK)

    ax.set_xlabel("$r$")
    ax.set_ylabel("attractor of $x \\mapsto rx(1-x)$")
    ax.set_xlim(rs[0], rs[-1])
    ax.set_ylim(0, 1)
    ax.grid(False)

    return finish(fig, "gallery-orbit",
           "Orbit diagram of the logistic map for r from 2.5 to 4. A single "
           "fixed point splits at r = 3, doubles repeatedly at an accelerating "
           "rate, and dissolves into a dense chaotic band at r about 3.57, with "
           "windows of periodic behaviour inside it; the widest is a period-3 "
           "window near r = 3.83.")


# --- 7. three encodings, three colormap kinds --------------------------------

@styled
def encoding():
    UNMEASURED = "#d9d7d2"
    from matplotlib.patches import Patch

    fig, (a, b, c) = plt.subplots(1, 3, figsize=(7.9, 3.1),
                                  constrained_layout=True)

    # (a) escape time -- a quantity, so a sequential ramp.
    n = 400
    budget = 60
    ax_x = np.linspace(-2.05, 0.65, n)
    ax_y = np.linspace(-1.25, 1.25, n)
    cc = ax_x[None, :] + 1j * ax_y[:, None]
    z = np.zeros_like(cc)
    escape = np.full(cc.shape, np.nan)
    for k in range(budget):
        z = z * z + cc
        out = np.abs(z) > 2.0
        escape[out & np.isnan(escape)] = k
        z[out] = 2.0
    ramp = plt.get_cmap("viridis").with_extremes(bad=UNMEASURED)
    escaped = a.imshow(np.ma.masked_invalid(escape), cmap=ramp, origin="lower",
                       extent=(ax_x[0], ax_x[-1], ax_y[0], ax_y[-1]),
                       interpolation="nearest", aspect="auto")
    a.set_title("(a) quantity: sequential", loc="left")
    a.set_xlabel(r"$\Re c$")
    # Ticks set by hand, here and in (b) and (c): the automatic count follows the tick
    # font, and `tests/test_style_context_invariance.py` audits under two.
    a.set_xticks([-2, -1, 0])
    a.set_ylabel(r"$\Im c$")
    # A ramp without a scale is a picture of a quantity nobody can read back.
    # The neutral is NOT on this bar and cannot be: the bar is the range that
    # was measured, and "did not escape" is outside it. That is the whole point
    # the panel exists to make, so it takes a key of its own rather than a
    # silently unexplained grey.
    bar_a = fig.colorbar(escaped, ax=a, pad=0.02)
    bar_a.set_label("escape iterations")
    bar_a.outline.set_linewidth(0.0)
    a.legend(handles=[Patch(facecolor=UNMEASURED, edgecolor="none",
                            label="did not escape")],
             loc="upper center", bbox_to_anchor=(0.5, -0.25), frameon=False,
             handlelength=1.1, borderpad=0.0, borderaxespad=0.0)

    # (b) Newton basins -- a category, so separated hues and no ramp at all.
    bx = np.linspace(-1.4, 1.4, n)
    by = np.linspace(-1.4, 1.4, n)
    w = bx[None, :] + 1j * by[:, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        for _ in range(40):
            w = w - (w ** 3 - 1) / (3 * w ** 2)
    roots = np.array([1.0 + 0j,
                      -0.5 + 0.8660254037844386j,
                      -0.5 - 0.8660254037844386j])
    basin = np.argmin(np.abs(w[..., None] - roots[None, None, :]), axis=-1)
    from matplotlib.colors import ListedColormap
    basins = ListedColormap(list(SERIES[:3]), name="newton-basins")
    b.imshow(basin, cmap=basins, origin="lower",
             extent=(bx[0], bx[-1], by[0], by[-1]),
             interpolation="nearest", aspect="auto")
    b.set_title("(b) category: qualitative", loc="left")
    b.set_xlabel(r"$\Re z_0$")
    b.set_xticks([-1, 0, 1])
    b.set_yticks([-1, 0, 1])
    # A legend and not a colorbar, and the difference IS the panel's argument:
    # a colorbar is a ruler, and three basins have nothing to be a ruler along.
    # The key names the roots because "orange" is not what the reader wants back.
    b.legend(handles=[Patch(facecolor=col, edgecolor="none", label=lab)
                      for col, lab in zip(SERIES[:3],
                                          ("$1$", r"$e^{2\pi i/3}$",
                                           r"$e^{-2\pi i/3}$"))],
             loc="upper center", bbox_to_anchor=(0.5, -0.25), ncols=3,
             frameon=False, handlelength=1.1, borderpad=0.0,
             borderaxespad=0.0, columnspacing=1.2)

    # (c) phase -- an angle, so a cyclic map.
    px = np.linspace(-2.0, 2.0, n)
    py = np.linspace(-2.0, 2.0, n)
    v = px[None, :] + 1j * py[:, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        f = (v ** 2 - 1.0) / (v ** 2 + 0.5j)
    phase = c.imshow(np.angle(f), cmap="twilight", origin="lower",
                     vmin=-np.pi, vmax=np.pi,
                     extent=(px[0], px[-1], py[0], py[-1]),
                     interpolation="nearest", aspect="auto")
    c.set_title("(c) angle: cyclic", loc="left")
    c.set_xlabel(r"$\Re z$")
    c.set_xticks([-2, -1, 0, 1, 2])
    c.set_yticks([-2, -1, 0, 1, 2])
    # Ticked at the wrap and at both ends, so the bar shows the reader that its
    # two ends are the same angle. A bar whose ends match is the visible claim
    # that the colormap closes the loop -- exactly what `cmap_kind` measures as
    # a wrap dE below `CMAP_WRAP_DE_MAX`.
    bar_c = fig.colorbar(phase, ax=c, pad=0.02,
                         ticks=[-np.pi, 0.0, np.pi])
    bar_c.set_ticklabels([r"$-\pi$", "$0$", r"$\pi$"])
    bar_c.set_label(r"$\arg f(z)$")
    bar_c.outline.set_linewidth(0.0)

    return finish(fig, "gallery-encoding",
           "Three complex-plane images, each on a colormap matched to what it "
           "encodes, and each with the key that kind of encoding takes. (a) "
           "Mandelbrot escape time in viridis, a sequential ramp, read against "
           "a colorbar running 0 to 60 iterations; the set's interior is a "
           "neutral keyed separately as 'did not escape', because that is a "
           "separate class and not a small value. (b) Newton basins for "
           "z^3 - 1 in three separated hues with a legend naming the three "
           "roots, because a basin is a category, nothing orders them, and a "
           "colorbar would be a ruler along nothing. (c) The phase of "
           "(z^2 - 1)/(z^2 + i/2) in twilight, a cyclic map, on a colorbar "
           "ticked at -pi, 0 and pi whose two ends are the same colour because "
           "they are the same angle.",
           context_axes=[a, b, c])


# --- 8. a band around each curve ---------------------------------------------
# The shape `check_label_attribution` is hardest on: a direct label under a
# confidence band. A band lies on top of the curve it belongs to, so on distance
# alone it is tied with that curve at zero, and `_encloses` is what tells the
# two apart. The log x axis is deliberate: `_encloses` has to apply the whole
# transform, not only its affine part, or the band's outline is tested at the
# wrong coordinates and both labels fail against their own bands at 0px.
#
# It is also the one figure here that is audited for a PLACE rather than for
# the canvas: `venue` and `placed_frac` mirror
# `\includegraphics[width=0.75\textwidth]` in a NeurIPS paper, so the type and
# stroke floors are measured at 0.90x, the size this actually prints at.

@styled
def uncertainty():
    n = np.array([25, 50, 100, 200, 400, 800, 1600])
    # (label, amplitude, exponent, floor, color, anchor, side, ha)
    # The amplitude is picked so the two curves cross at 40 samples on the
    # drawn segments, not just in the closed form: the alt text states the
    # crossing and `test_alt_text_numbers.py` reads it off the plotted
    # vertices, which is the only crossing a reader can see.
    fits = (("Gaussian process", 3.36, 0.62, 0.060, SERIES[0], 5, -1, "right"),
            ("random forest", 0.75, 0.22, 0.075, SERIES[1], 4, +1, "left"))

    # The 95% t interval for a mean over `draws` training sets, from the SD
    # between them. 2.262 is the 0.975 quantile of t on 9 degrees of freedom.
    draws, t_975 = 10, 2.262

    fig, ax = plt.subplots(figsize=(4.6, 3.0), constrained_layout=True)

    for label, a, b, floor, color, at, side, ha in fits:
        mid = a * n ** -b + floor
        sd = 1.25 * mid / np.sqrt(n)
        half = t_975 * sd / np.sqrt(draws)
        # The band takes its series' hue at one alpha and no edge. An edge here
        # is a second stroke saying what the fill already says, and it is the
        # stroke the line-weight floor then has to be argued with about.
        ax.fill_between(n, mid - half, mid + half, color=color, alpha=0.25,
                        linewidth=0.0)
        ax.plot(n, mid, color=color, label=label)
        # Anchored on the BAND's edge, not the curve's, and on the side of the
        # curve that has clear ground: below for the lower series, above for
        # the upper one. Anchoring on the curve puts the box inside the fill,
        # where the readability row reads it as a label on data ink.
        edge = (mid + half)[at] if side > 0 else (mid - half)[at]
        ax.annotate(label, (n[at], edge), textcoords="offset points",
                    xytext=(0, 7 * side), ha=ha,
                    va="bottom" if side > 0 else "top", color=INK)

    # Doubling sample sizes are a log axis or they are six points crammed
    # against the left edge and one at the right.
    ax.set_xscale("log", base=2)
    ax.set_xticks(n, [str(v) for v in n])
    ax.set_xlabel("Training set size")
    ax.set_ylabel("Held-out RMSE")
    ax.set_ylim(0, 0.78)
    ax.set_xlim(n[0] / 1.3, n[-1] * 1.3)

    return finish(fig, "gallery-uncertainty",
           "Mean held-out RMSE against training set size for a Gaussian "
           "process and a random forest, each drawn as a line inside a shaded "
           "95% confidence interval for the mean over ten training draws. The random forest is lower at 25 training points; "
           "the curves cross at 40 and the Gaussian process is lower from "
           "there on, ending at 0.10 against 0.22 at 1600.",
           venue="neurips", placed_frac=0.75)


# --- 9. counts, and a second unit for them -----------------------------------
# The only Cartesian bar chart in the corpus, and the `BarContainer` that
# `check_form`'s truncated-baseline rule reads. Counts from zero is the one
# comparison `choosing-a-form.md` sends to a bar rather than to a dot plot, so
# this is the passing case that proves the row looks.
#
# The right-hand axis is the other half: a second scale that is a pure relabel
# of the same bars carries no data of its own, which is the case `check_dual_axis`
# exists to permit. `secondary_yaxis` is how to say that — it derives its ticks
# from the left scale through the two functions, so the two cannot drift apart.
# A `twinx` with hand-set limits looks identical and silently can.

@styled
def counts():
    bins = ("<1.5", "1.5-1.9", "2.0-2.4", "2.5-2.9", "3.0-3.4", r"$\geq$3.5")
    n = np.array([38, 147, 268, 191, 112, 56])
    total = int(n.sum())

    fig, ax = plt.subplots(figsize=(5.2, 3.2), constrained_layout=True)
    ax.bar(range(len(bins)), n, color=SERIES[3], width=0.72)
    ax.set_xticks(range(len(bins)), bins)
    ax.set_xlabel(r"Resolution ($\AA$)")
    ax.set_ylabel("Structures")
    # Stated rather than inherited. A bar encodes its value as length, so the
    # baseline has to be zero and the top has to be a round number the reader
    # can divide by rather than whatever the tallest bar happened to need.
    ax.set_ylim(0, 300)
    # The bars ARE the categories; a vertical gridline behind each one is a
    # rule through the middle of a bar and measures nothing.
    ax.grid(axis="x", visible=False)

    share = ax.secondary_yaxis(
        "right", functions=(lambda c: 100.0 * c / total,
                            lambda p: p * total / 100.0))
    share.set_yticks([0, 10, 20, 30])
    share.set_ylabel(f"Share of {total} (%)")

    return finish(fig, "gallery-counts",
           "Counts of 812 deposited structures by resolution bin, as bars "
           "from a zero baseline. The distribution peaks at 268 structures in "
           "the 2.0 to 2.4 angstrom bin and falls away on both sides; the "
           "right-hand axis relabels the same bars as a share of the 812.")


# --- 10. a signed field ------------------------------------------------------
# The encoding figure covers three of the four colormap kinds and this one
# covers the fourth. A residual has a meaningful zero and two directions away
# from it, which is the definition of a diverging scale.
#
# The isolines are the other reason. `rcParams["contour.negative_linestyle"]` is
# "dashed", so a monochrome contour over signed data ships its negative half
# dashed with nobody having chosen that — and in this repo's vocabulary dashing
# means unobserved, projected or threshold, none of which is true of half a
# measured field. `check_contour_dash` warns on it, and this is the corpus's
# signed contour set.

@styled
def residual():
    gx, gy = np.meshgrid(np.linspace(0, 1, 240), np.linspace(0, 1, 240))
    z = (0.42 * np.sin(3.1 * np.pi * gx) * np.cos(2.3 * np.pi * gy)
         - 0.18 * (gx - 0.5) + 0.11 * (gy - 0.35) ** 2)

    fig, ax = plt.subplots(figsize=(5.6, 4.0), constrained_layout=True)
    # Symmetric levels, from the data's own extreme. A diverging map centred
    # anywhere but zero puts the neutral on a value that is not neutral, and
    # then the reader takes "pale" for "no residual" everywhere it is not.
    lim = float(np.abs(z).max())
    fill = ax.contourf(gx, gy, z, levels=np.linspace(-lim, lim, 21),
                       cmap="RdBu_r")
    ax.contour(gx, gy, z, levels=np.linspace(-lim, lim, 9), colors=SURFACE,
               linewidths=1.0, linestyles="solid")

    ax.set_xlabel("Normalised flow rate")
    ax.set_ylabel("Normalised temperature")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    bar = fig.colorbar(fill, ax=ax, pad=0.02,
                       ticks=[-0.4, -0.2, 0.0, 0.2, 0.4])
    bar.set_label("Observed minus fitted yield")
    bar.outline.set_linewidth(0.0)

    return finish(fig, "gallery-residual",
           "Observed minus fitted yield across a grid of flow rate against "
           "temperature, as a diverging red-blue field centred on zero with "
           "solid isolines. The residual is not noise: it alternates in a "
           "checkerboard of positive and negative cells across both factors, "
           "so the fitted model is missing an interaction term.",
           context_axes=[ax])


# --- 11. marks, then bins ----------------------------------------------------
# A true `scatter` for `check_overplotting`, with mark area carrying a third
# variable so the radii vary and the octave path runs rather than the equal-radii
# shortcut. The orbit diagram reaches the row too, as a marker-only `plot`, but
# at one radius.
#
# Panel (b) is the answer the row's own message gives at 40000 points: past some
# density a scatter is a silhouette of its own support, and the count per bin is
# the thing the reader wanted. Both panels are the same measurement, so they
# share one pair of scales — and the shared window is set rather than inherited,
# because limits driven by the large panel's tails squeezed the 110 marks of (a)
# into a corner until the overplotting row fired at 73%.

@styled
def density():
    rng = np.random.default_rng(23)
    genotypes = (("wild type", 0.0, SERIES[3]), ("mutant", 0.55, SERIES[4]))

    def draw(shift, size):
        x = rng.normal(2.4 + shift, 0.62, size)
        return x, 0.62 * x + rng.normal(0.0, 0.48, size) + shift

    fig, (a, b) = plt.subplots(1, 2, figsize=(7.2, 3.2), sharex=True,
                               sharey=True, constrained_layout=True)

    small, area_per_ng = 55, 12.0
    for label, shift, color in genotypes:
        x, y = draw(shift, small)
        # Area, not diameter: `s` is a squared diameter, so a value carried
        # into it is carried as area, which is what `check_mark_ratio` measures
        # and caps at 5x. The range here is 4x, deliberately under the cap.
        mass = rng.uniform(0.5, 2.0, small)
        a.scatter(x, y, s=area_per_ng * mass, color=color,
                  linewidths=0.0, label=label)
    a.set_xlabel("log expression")
    a.set_ylabel("log activity")
    a.set_title(f"(a) {2 * small} cells", loc="left")
    # A legend and not direct labels: the two clouds interpenetrate, so there
    # is no point in either that is plainly nearest one group and not the other
    # — which is the condition a direct label needs and this panel cannot meet.
    # Blue and vermillion rather than the first two slots, which are under 3:1
    # on white and need the direct label.
    # Area carries mass, so the key names it as well as the hue.
    masses = [plt.Line2D([], [], linestyle="none", marker="o",
                         markersize=(area_per_ng * m) ** 0.5,
                         markeredgewidth=0.0, color=MUTED,
                         label=f"mass {m} ng") for m in (0.5, 2.0)]
    a.legend(handles=a.get_legend_handles_labels()[0] + masses,
             loc="upper left")

    large = 20000
    pooled = [np.concatenate(v) for v in
              zip(*(draw(shift, large) for _label, shift, _color in genotypes))]
    # `mincnt=1` leaves empty bins unpainted. Without it the panel ships a
    # rectangle of the ramp's darkest color over everything the sample never
    # reached, and "no cells here" reads as the smallest measured value.
    hb = b.hexbin(*pooled, gridsize=40, cmap="viridis", mincnt=1,
                  linewidths=0.0)
    b.set_xlabel("log expression")
    b.set_title(f"(b) {2 * large} cells", loc="left")
    bar = fig.colorbar(hb, ax=b, pad=0.02)
    bar.set_label("cells per bin")
    bar.outline.set_linewidth(0.0)
    a.set_xlim(0.3, 5.0)
    a.set_ylim(-0.6, 4.6)

    return finish(fig, "gallery-density",
           "Two panels of log activity against log expression on one pair of "
           "scales. (a) 110 cells as a scatter, the two genotypes in two "
           "hues, with mark area carrying cell mass, keyed at 0.5 and 2.0 "
           "nanograms. (b) the same measurement "
           "on 40000 cells, where the marks would merge, drawn as a hexbin "
           "whose color is the count per bin.",
           context_axes=[b])


# --- 12. a callout that points -----------------------------------------------
# `check_collisions`, `check_label_attribution` and `check_text_readability` all
# read one box per string. On an Annotation with a leader, the window extent
# spans the arrow too -- a one-character callout measures 285 points wide -- so
# the gates read the string's own box, and `check_label_attribution` judges the
# annotation at its anchor. This is the corpus's leader line.

@styled
def callout():
    x = np.linspace(0, 10, 120)
    y = np.exp(-0.3 * x) * np.cos(2 * x)

    fig, ax = plt.subplots(figsize=(4.2, 2.8), constrained_layout=True)
    ax.plot(x, y, color=SERIES[0], lw=1.6)
    trough = int(np.argmin(y))
    # Set above the curve and led down to the anchor, rather than beside it.
    # A callout dropped below the trough lands on the x-axis label, which is a
    # real collision and one this figure should not be shipping.
    ax.annotate("first trough", xy=(x[trough], y[trough]),
                xytext=(x[trough] + 2.7, 0.42), ha="center",
                arrowprops=dict(arrowstyle="->", lw=1.0, color=MUTED))
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Amplitude (mV)")
    return finish(fig, "gallery-callout",
           "A damped oscillation in millivolts against time in seconds. The "
           "amplitude decays from 1.0 at time zero, each swing smaller "
           "than the last, and a leader line marks the first trough at "
           "about 1.5 seconds, where the signal reaches -0.63.")


# --- 13. two scales for one quantity -----------------------------------------
# A secondary axis is a child axes, so it never reaches `fig.axes`. `_texts`
# finds its tick labels through `findobj` while `_ghost_ticks` walked `fig.axes`
# only, so ticks the locator placed outside the secondary's own view were read
# as clipped rather than as ghosts.

@styled
def secondary_scale():
    x = np.linspace(1, 12, 60)

    fig, ax = plt.subplots(figsize=(4.2, 2.8), constrained_layout=True)
    ax.plot(x, 2.0 * x + 1.0, color=SERIES[1], lw=1.6)
    ax.set_xlabel("Length (in)")
    ax.set_ylabel("Load (lb)")
    # Pinned to the measured span rather than autoscaled. The secondary axis
    # converts whatever the primary's limits are, so a 5% margin on the inches
    # becomes a millimetre range that ends at 319 while the data ends at 305,
    # and the alt text would be describing the margin rather than the data.
    ax.set_xlim(x[0], x[-1])
    ax.secondary_xaxis("top", functions=(lambda v: v * 25.4,
                                         lambda v: v / 25.4)
                       ).set_xlabel("Length (mm)")
    return finish(fig, "gallery-secondary-scale",
           "Load in pounds rising linearly with length in inches, from 3 "
           "pounds at one inch to 25 pounds at twelve. A second axis across "
           "the top carries the same lengths in millimetres, 25 to 305, so "
           "the figure can be read in either unit.")


# --- 14. a survival curve ----------------------------------------------------
# The first staircase in the corpus. `ax.step` keeps the points it was handed
# and draws risers between them, so `_drawstyle_xy` expands the drawstyle before
# any geometry is harvested; without it the label gate and the banking gate read
# the diagonal chord of each riser rather than the two segments actually drawn.
# Every other line here is a function sampled finely enough that its polyline
# IS its shape.
#
# Kaplan-Meier is where a staircase is not a stylistic choice: the estimate only
# changes at an observed event, and drawing through the flat stretch between two
# events would assert a decline nobody measured.

@styled
def survival():
    rng = np.random.default_rng(11)

    def arm(scale, n):
        """Right-censored times: the event, or the end of follow-up, whichever
        came first. Censoring is what makes this an estimator rather than a
        cumulative count, and the ticks below mark where it happened."""
        event_time = rng.exponential(scale, n)
        leaves = rng.uniform(4.0, 24.0, n)
        return np.minimum(event_time, leaves), event_time <= leaves

    def kaplan_meier(time, observed):
        order = np.argsort(time)
        time, observed = time[order], observed[order]
        xs, ys = [0.0], [1.0]
        surviving = 1.0
        for t in np.unique(time[observed]):
            at_risk = int((time >= t).sum())
            events = int(((time == t) & observed).sum())
            surviving *= 1.0 - events / at_risk
            xs.append(float(t))
            ys.append(surviving)
        # Held flat to the last person still under observation, not stopped at
        # the last event. Ending the line at the final death drew the tail
        # censoring ticks with no curve beneath them, floating in the corner as
        # marks belonging to nothing: the estimate does not stop there, it stops
        # being able to change there.
        xs.append(float(time.max()))
        ys.append(surviving)
        return np.array(xs), np.array(ys)

    def held_at(xs, ys, when):
        """The estimate at `when`. Right-continuous, so the value at a step is
        the one after the drop, which is what the staircase draws."""
        return ys[max(int(np.searchsorted(xs, when, side="right")) - 1, 0)]

    fig, ax = plt.subplots(figsize=(4.6, 3.5), constrained_layout=True)
    # Both labels at one month, chosen where the arms are furthest apart so each
    # is plainly nearest the curve it names. Set out at the right-hand end they
    # sat in empty page with both curves long since flat, and each was nearer
    # its rival than its own.
    label_month = 5.0
    # The lower arm is labelled BELOW its curve, not above it. Above, the page
    # between the two arms belongs to the upper one: the control label placed
    # up-and-right at month 5 landed on the treated curve, 0px from a series it
    # does not name. Below the lower curve there is nothing but page.
    months = range(0, 25, 5)
    ax.set_xticks(months)
    for scale, color, name, side, row in (
            (7.0, SERIES[0], "treated", 1, -44),
            (3.4, SERIES[1], "control", -1, -58)):
        time, observed = arm(scale, 90)
        # Numbers at risk, under the axis: the tail of each curve rests on a
        # handful of people, and the staircase alone does not show it.
        # Offset in points: placed as a fraction of the axes, the rows move
        # when constrained layout resizes it to fit them, and end up clipped.
        below = dict(xycoords=ax.get_xaxis_transform(),
                     textcoords="offset points", va="center", color=INK)
        ax.annotate(f"at risk, {name}", (0, 0), xytext=(-12, row), ha="right",
                    **below)
        for month in months:
            ax.annotate(str(int((time >= month).sum())), (month, 0),
                        xytext=(0, row), ha="center", **below)
        xs, ys = kaplan_meier(time, observed)
        # `where="post"` because the estimate holds its old value up to the
        # event and drops at it. "pre" would drop one event early, which on a
        # survival curve is a claim about who was still alive when.
        #
        # Labelled, because `check_label_attribution` joins a string to a series
        # by the artist's own label and skips any figure where nothing matches.
        # Drawn unlabelled, these two curves carried two direct labels the gate
        # reported as "no direct labels matched to a series", which reads as a
        # pass and is the row seeing nothing.
        ax.step(xs, ys, where="post", color=color, lw=1.6, label=name)
        censored = np.sort(time[~observed])
        ax.plot(censored, [held_at(xs, ys, t) for t in censored],
                linestyle="none", marker="|", markersize=5,
                markeredgewidth=1.0, color=color)
        # Up and to the RIGHT of the anchor, not centred over it. A survival
        # curve only falls, so the page above a point is where the curve was a
        # moment earlier: a centred label runs back into its own ink, which is
        # what the readability row said when this was `ha="center"`.
        #
        # In ink, not in the curve's own hue. Okabe-Ito is a series palette and
        # #e69f00 on this page is 2.1:1, so a label set in it fails the
        # readability floor no matter where it is put; the curve it names is
        # what identifies it.
        ax.annotate(name, (label_month, held_at(xs, ys, label_month)),
                    textcoords="offset points", xytext=(5 * side, 7 * side),
                    ha="left" if side > 0 else "right",
                    va="bottom" if side > 0 else "top", color=INK)

    ax.set_xlabel("Months since randomisation")
    ax.set_ylabel("Surviving fraction")
    ax.set_xlim(0, 24)
    ax.set_ylim(0, 1)
    return finish(fig, "gallery-survival",
           "Surviving fraction against months since randomisation, as two "
           "Kaplan-Meier staircases over 24 months. Both arms start at 1.0 and "
           "step down only at an observed event; the treated arm stays above "
           "the control after the first week, and short vertical ticks on each "
           "curve mark the times where follow-up ended without an event. "
           "Counts under the axis give the number still at risk every 5 "
           "months, from 90 in each arm.")


# --- 15. a spike raster ------------------------------------------------------
# `eventplot` draws an `EventCollection`, which is a `LineCollection`, and
# `check_line_weight` reads a collection's widths as a sequence rather than as
# one number. This is the corpus's line collection: the rest draw lines as
# `Line2D` and fields as meshes. A gate measuring the wrong widths passes for
# the same reason it fails, so the branch needs material rather than a fixture.

@styled
def raster():
    rng = np.random.default_rng(3)
    onset, offset = 0.0, 0.4

    def trial():
        """Poisson background, plus a driven burst while the stimulus is on."""
        background = rng.uniform(-0.5, 1.0, rng.poisson(6))
        driven = rng.normal(0.16, 0.07, rng.poisson(9)) + onset
        spikes = np.concatenate([background, driven[(driven > onset)
                                                    & (driven < offset)]])
        return np.sort(spikes)

    trials = [trial() for _ in range(18)]

    fig, ax = plt.subplots(figsize=(4.6, 3.0), constrained_layout=True)
    # The stimulus window as two rules rather than a shaded span: a span is a
    # patch behind every spike in the window, and the thing being read here is
    # when a spike happened, not how bright the background is.
    for edge in (onset, offset):
        ax.axvline(edge, color=MUTED, lw=1.0)
    ax.eventplot(trials, colors=INK, linewidths=1.0, linelengths=0.72)

    ax.set_xlabel("Time from stimulus onset (s)")
    ax.set_ylabel("Trial")
    ax.set_xlim(-0.5, 1.0)
    ax.set_ylim(-1, 18)
    ax.set_yticks([0, 5, 10, 15])
    # The grid stays on time and comes off trial, which is the same rule
    # `counts` applies to its bars: a trial is a category, and a rule drawn
    # through the middle of one row of spikes measures nothing. Time is the
    # axis a reader actually reads a value off.
    ax.grid(axis="y", visible=False)
    return finish(fig, "gallery-raster",
           "Spike times against trial, one row per trial, over 18 trials from "
           "-0.5 to 1.0 seconds around stimulus onset. Two vertical rules mark "
           "the stimulus window. Spikes are sparse and evenly spread outside "
           "it and pile up inside it, so the response is locked to the "
           "stimulus rather than to the trial.")


# --- 16. a polar histogram ---------------------------------------------------
# The first polar axes in the corpus, and `check_text_readability` carries a
# clause written for one: radial tick labels sit on the data by construction, so
# the gate sets them aside rather than reporting every ordinary polar plot at
# 2.0:1. This is the polar axes `_polar_radial_ticks` finds them on.
#
# A direction is the case where a linear axis is wrong rather than ugly: 350
# degrees and 10 degrees are 20 apart, and a bar chart of compass bins puts them
# at opposite ends of the page.

@styled
def rose():
    rng = np.random.default_rng(5)
    directions = np.concatenate([rng.normal(1.05, 0.42, 320),
                                 rng.normal(3.6, 0.75, 150)]) % (2 * np.pi)
    edges = np.linspace(0, 2 * np.pi, 17)
    counts, _ = np.histogram(directions, bins=edges)

    fig, ax = plt.subplots(figsize=(3.8, 3.8), constrained_layout=True,
                           subplot_kw={"projection": "polar"})
    # Bars from r = 0, for the reason a linear bar chart needs a zero baseline:
    # the bar encodes the count as length. The area of a polar wedge grows
    # faster than its length, which is a separate and well-known distortion;
    # equal-width bins keep it uniform across the figure.
    ax.bar(edges[:-1], counts, width=np.diff(edges), bottom=0.0,
           align="edge", color=SERIES[2], edgecolor=SURFACE, linewidth=1.0)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_thetagrids(np.arange(0, 360, 45),
                      ["N", "NE", "E", "SE", "S", "SW", "W", "NW"])
    ax.set_rlim(0, 80)
    # The radial labels go in the emptiest sector. At 112.5 degrees they sat
    # under the east lobe and the innermost of the three disappeared into a bar,
    # which is the one failure a polar plot has that a rectangular one does not:
    # the radial axis runs through the data wherever it is put.
    ax.set_rgrids([20, 40, 60], angle=145.0)
    ax.set_xlabel("Observations per 22.5 degree bin")
    return finish(fig, "gallery-rose",
           "Counts of wind direction in 16 bins of 22.5 degrees, drawn as bars "
           "from the centre on a compass rose reading up to 80 per bin. The "
           "distribution is bimodal: a dominant lobe covering northeast "
           "through east, and a smaller one from the south-southwest, with "
           "almost nothing from the north, the northwest or the southeast.")


# --- 17. observed against predicted ------------------------------------------
# The corpus's equal-radii scatter. The others vary mark area, so they take
# `check_overplotting`'s mixed-radius path; this one takes the shortcut an
# ordinary `scatter` reaches, which is the branch most figures are judged by.
#
# A parity plot is where equal marks are the point. Each mark is one case and
# nothing about it is being ranked, so varying the area would encode a variable
# that does not exist.

@styled
def parity():
    rng = np.random.default_rng(19)
    observed = rng.uniform(0.6, 9.2, 84)
    predicted = observed + rng.normal(0.0, 0.55, observed.size) + 0.1

    fig, ax = plt.subplots(figsize=(3.8, 3.6), constrained_layout=True)
    lims = (0.0, 10.0)
    # The 1:1 line first, so the marks sit on top of it. It is furniture, not a
    # fit: a fitted line here would be a second claim, and the question a parity
    # plot asks is how far the marks are from equality.
    ax.plot(lims, lims, color=MUTED, lw=1.0)
    ax.scatter(observed, predicted, s=18.0, color=SERIES[0], edgecolors="none")

    ax.set_xlabel("Observed solubility (mg/mL)")
    ax.set_ylabel("Predicted solubility (mg/mL)")
    ax.set_xlim(*lims)
    ax.set_ylim(*lims)
    ax.set_aspect("equal")
    return finish(fig, "gallery-parity",
           "Predicted against observed solubility for 84 compounds, both axes "
           "from 0 to 10 milligrams per millilitre, with a 1:1 line. The marks scatter "
           "evenly about the line across the whole range rather than fanning "
           "out or bending away from it, so the error is roughly constant and "
           "the model is not biased at either end.")


# --- 18. a regime diagram ----------------------------------------------------
# The corpus's rotated labels, for the oriented-box path three gates share:
# `_corners` reconstructs a
# rotated label's four corners, and `_oriented_mask` asks which sampled pixels
# the label actually covers. On one 45-degree string, four fifths of the block
# an axis-aligned box samples belongs to the label only through that box, and
# `check_text_readability` was reporting strokes 30 pixels away from any glyph.
#
# A boundary label is where rotation is the right answer rather than a space
# saving: the label names the curve, so it is set along it, and a reader follows
# the two together.

@styled
def phase():
    ratio = np.logspace(-0.3, 0.9, 200)

    def boundary(coefficient):
        return coefficient * ratio ** 2.2

    def label_along(x, y, text, at, offset):
        """Set the string at the angle the curve has ON THE PAGE.

        Measured by transforming two neighbouring vertices and taking the angle
        between them in display space, because that is the only place the
        question has an answer. `text(rotation=...)` is in screen degrees, and
        on this figure the data-space slope is not the screen slope: a decade of
        Rayleigh number is a different number of points than a doubling of
        aspect ratio. `transform_angles` was tried first and is the wrong tool
        here, because it differentiates in DATA coordinates, and the data slope
        of a power law on log axes is not the slope of the straight line drawn.
        It returned about 3 degrees for a line the eye reads at 40, so both
        labels came out flat beside a rising curve.

        Called after a draw, for the same reason: `constrained_layout` sizes the
        axes during one, so an angle measured before it is the angle of a panel
        that is about to change shape.
        """
        i = int(at * (len(x) - 2))
        (x0, y0), (x1, y1) = ax.transData.transform([[x[i], y[i]],
                                                     [x[i + 1], y[i + 1]]])
        angle = float(np.degrees(np.arctan2(y1 - y0, x1 - x0)))
        ax.text(x[i], y[i] * offset, text, rotation=angle, rotation_mode="anchor",
                ha="center", va="bottom", color=INK)

    fig, ax = plt.subplots(figsize=(4.4, 3.2), constrained_layout=True)
    ax.set_xscale("log")
    ax.set_yscale("log")
    # Limits before the labels: `transform_angles` reads the transform that is
    # in effect, and an autoscale that runs afterwards rotates every curve out
    # from under its own string.
    ax.set_xlim(0.5, 8.0)
    ax.set_ylim(1e3, 1e7)
    # Named ticks rather than the log locator's. Half a decade of x carries the
    # minor labels 2x10^-1 and 3x10^-1, which run off the left edge and collide
    # with each other; the aspect ratios a reader wants named are the round ones.
    ax.set_xticks([0.5, 1.0, 2.0, 4.0, 8.0], ["0.5", "1", "2", "4", "8"])
    ax.set_xticks([], minor=True)
    steady, oscillatory = boundary(2.4e4), boundary(6.0e5)
    ax.plot(ratio, steady, color=SERIES[0], lw=1.6, label="steady onset")
    ax.plot(ratio, oscillatory, color=SERIES[1], lw=1.6,
            label="oscillatory onset")
    # Drawn once before the labels are placed, so the angles are measured
    # against the panel `constrained_layout` actually settles on.
    fig.canvas.draw()
    # Clear of the curve, not resting on it: a label set along a stroke is a
    # label on data ink, and the gate that reads its backdrop is right to say
    # so. Placed at different points along the two curves, because the upper
    # boundary leaves the top of the panel and a label two thirds along it would
    # be set outside the frame.
    label_along(ratio, steady, "steady onset", 0.62, 1.9)
    label_along(ratio, oscillatory, "oscillatory onset", 0.30, 1.9)

    ax.set_xlabel("Aspect ratio")
    ax.set_ylabel("Rayleigh number")
    return finish(fig, "gallery-phase",
           "Two onset boundaries on a log-log plane of Rayleigh number from "
           "1000 to 10000000 against aspect ratio from 0.5 to 8. Both are "
           "straight on these axes and rise together at the same slope, so "
           "they never meet; each is named by a label set along it, steady "
           "onset on the lower and oscillatory onset on the upper.")


# --- 19. a trend map with its own significance -------------------------------
# matplotlib has taken a per-artist alpha ARRAY since 3.4, and `float()` raises
# on one. `check_contrast_stack` reads the array rather than the scalar for
# exactly this figure, counting a ramp across one artist as one alpha decision
# and not as one per cell; a `pcolormesh` read the other way reports sixteen
# levels of haze and fails a figure that made a single choice. This is the
# corpus's alpha array.
#
# Fading the cells that are not significant is the alternative to stippling
# them, and it is the same statement: the map is the estimate, and the reader is
# being told which parts of it to spend attention on.

def trend_field():
    """`(lon, lat, trend, se)` on the grid, `se` the trend's standard error."""
    lon, lat = np.meshgrid(np.linspace(-30, 30, 61), np.linspace(-20, 20, 41))
    trend = (0.42 * np.sin(np.radians(4.0 * lon))
             * np.cos(np.radians(6.0 * lat)) - 0.006 * lat)
    # The significance mask is a second field, not a threshold on the first: a
    # small trend measured precisely can be significant and a large one need
    # not be, so masking on magnitude would be drawing the map twice.
    se = 0.04 * np.cos(np.radians(9.0 * lon + 5.0 * lat)) + 0.06
    return lon, lat, trend, se


@styled
def trendmap():
    lon, lat, trend, se = trend_field()
    # Cell by cell, with no correction for testing 2501 of them.
    significant = np.abs(trend) > 2.0 * se

    fig, ax = plt.subplots(figsize=(5.2, 3.4), constrained_layout=True)
    lim = float(np.abs(trend).max())
    mesh = ax.pcolormesh(lon, lat, trend, cmap="RdBu_r", vmin=-lim, vmax=lim,
                         shading="nearest", rasterized=True)
    mesh.set_alpha(np.where(significant, 1.0, 0.3).ravel())

    ax.set_xlabel("Longitude (deg)")
    ax.set_ylabel("Latitude (deg)")
    ax.set_xlim(-30, 30)
    ax.set_ylim(-20, 20)
    bar = fig.colorbar(mesh, ax=ax, pad=0.02, ticks=[-0.4, -0.2, 0.0, 0.2, 0.4])
    bar.set_label("Trend (K per decade)")
    bar.outline.set_linewidth(0.0)
    return finish(fig, "gallery-trendmap",
           "Temperature trend in kelvin per decade across longitude -30 to 30 "
           "and latitude -20 to 20, as a diverging red-blue field centred on "
           "zero. A cooling lobe fills the western half and a warming lobe of "
           "the same size the eastern half, with weaker lobes of the opposite "
           "sign at the corners. Cells where the trend is smaller than twice "
           "its standard error, each judged alone, are drawn faded, so the two strong lobes stand out "
           "from a background that is not being claimed.",
           context_axes=[ax])


# --- 20. an inset that carries its own data ----------------------------------
# `ax.inset_axes` is added through `add_child_axes` and never reaches
# `fig.axes`, so a gate walking `fig.axes` audits the host panel and skips the
# child. This is the corpus's inset with data in it.
#
# Three things at once, which is why it is one figure and not three. The inset
# carries four curves of its own, so the child-axes traversal has artists to
# find. Those four are drawn in colours sampled off `viridis` for an ordered
# variable, which is the case `check_colormap`'s sampled-ramp reader is for.
# And the two panels are stacked on one x, the direction `check_redundancy`
# compares same-column panels in.
#
# The zoom is the point of the form rather than decoration: the doublet is
# 3.4 wavenumbers wide inside a 100-wavenumber window, so at the scale that
# shows the band it is one stroke, and at the scale that resolves it the band
# is off the page. `indicate_inset_zoom` draws the connectors, so the reader is
# told where the inset came from instead of being asked to infer it.

@styled
def broadening():
    nu = np.linspace(1000.0, 1100.0, 2400)
    temps = (100, 200, 300, 400)
    # Two collisionally broadened lines on a band that grows with temperature.
    # The band separates the curves everywhere, which is what lets each one
    # wear a direct label; the doublet is what the inset is for.
    spectra = []
    coldest_width = 0.30 + 0.0056 * temps[0]
    for t in temps:
        half_width = 0.30 + 0.0056 * t
        # Broadening at constant line strength. A Lorentzian's area is
        # pi * peak * half-width, so a line that widens by a factor loses that
        # factor in height. Written with the peak held instead, broadening only
        # ADDED absorbance: the lower panel came out positive at every one of
        # the 2400 samples, including at the two line centres where the alt
        # text says it is negative, and the figure was arguing for physics it
        # was not drawing.
        peak = 0.26 * coldest_width / half_width
        band = (0.14 + 0.0011 * t) * np.exp(-0.5 * ((nu - 1064.0) / 13.0) ** 2)
        doublet = sum(peak * half_width ** 2
                      / ((nu - centre) ** 2 + half_width ** 2)
                      for centre in (1043.0, 1046.4))
        spectra.append(band + doublet)

    # Sampled off the ramp rather than out of the categorical cycle, because
    # temperature is ordered and the six series slots are not. Ends trimmed:
    # viridis runs to a yellow that is 1.9:1 on this page, and the darkest end
    # is hard to tell from the ink the axis furniture is drawn in.
    ramp = plt.get_cmap("viridis")(np.linspace(0.12, 0.80, len(temps)))

    fig, (band_ax, diff_ax) = plt.subplots(
        2, 1, sharex=True, figsize=(6.4, 4.8), height_ratios=(3, 1),
        constrained_layout=True)

    for t, y, color in zip(temps, spectra, ramp):
        band_ax.plot(nu, y, color=color, lw=1.5, label=f"{t} K")

    # Direct labels in the gap above each curve, centred ON the band's apex.
    # Both halves of that matter. The apex is where the four are furthest
    # apart, and it is also the only place the curve above is flat across the
    # width of a label: set four points to the RIGHT of the same anchor
    # instead, the box runs 54px down the descending flank, the neighbour above
    # falls 36px across that span, and every label but the top one measured 0px
    # from a curve it does not name. Centred, the neighbour moves 7px over the
    # box and the clearance holds. Placed on the curves themselves at 1078 they
    # failed readability as well: a label centred on a stroke is 0px from it.
    at = 1064.0
    heights = sorted(float(np.interp(at, nu, y)) for y in spectra)
    gap = heights[1] - heights[0]
    # In ink, not in the curve's own hue, for the reason `survival` gives: the
    # light end of this ramp is 1.9:1 on this page and fails the readability
    # floor wherever it is put. The curve underneath is what identifies it.
    for t, height in zip(temps, heights):
        band_ax.annotate(f"{t} K", (at, height + 0.26 * gap),
                         ha="center", va="center", color=INK)
    band_ax.set_ylabel("Absorbance")
    band_ax.set_ylim(0, 0.72)

    zoom = band_ax.inset_axes((0.07, 0.50, 0.32, 0.40))
    # Opaque, because the inset sits over the host's own curves and a
    # transparent one puts its tick labels on top of them: the readability row
    # measured '1044' at 14% of its box on data ink and 2.7:1 against it.
    zoom.set_facecolor(SURFACE)
    zoom.patch.set_alpha(1.0)
    for y, color in zip(spectra, ramp):
        zoom.plot(nu, y, color=color, lw=1.5)
    zoom.set_xlim(1038.0, 1052.0)
    # Its own y window, not the host's. Held to the host's the doublet is
    # 0.22 of a 0.72 scale drawn in a box two fifths of the panel's height, so
    # the thing the inset exists to resolve came out smaller inside it than
    # outside.
    zoom.set_ylim(0.04, 0.41)
    zoom.set_xticks((1040, 1045, 1050))
    zoom.set_yticks((0.1, 0.2, 0.3, 0.4))
    # Cased, which is the remedy the readability row names for a gridline and
    # refuses for a curve. An inset's tick labels are the only text on this
    # sheet that lands inside a panel: the host's own sit outside the frame on
    # bare page, where #777570 is 4.60:1 and clears the floor by a tenth, and
    # these sit on the host's gridlines, where the same grey measured 3.5:1.
    #
    # A `bbox` was tried first and passed nothing, correctly. The backdrop is
    # sampled with the text hidden, `set_visible(False)` takes the box with it,
    # and the gridline is back under the sample. `_halo` reads a stroke path
    # effect and only that, so a casing the gate can see has to be one.
    for label in (*zoom.get_xticklabels(), *zoom.get_yticklabels()):
        label.set_path_effects([pe.withStroke(linewidth=2.4,
                                              foreground=SURFACE)])
    indicator = band_ax.indicate_inset_zoom(zoom, edgecolor=MUTED, lw=1.0)
    # 3.8 and 3.9 return a `(rectangle, connectors)` tuple. 3.10 returns an
    # `InsetIndicator`, which unpacks into the same two with a deprecation
    # warning until 3.12 stops it (matplotlib/inset.py, `__getitem__`).
    connectors = (indicator[1] if isinstance(indicator, tuple)
                  else indicator.connectors)
    # matplotlib picks which corners to join by where the inset sits, and from
    # up and to the left it chose one connector that ran the full diagonal of
    # the panel, through all four curves. The two upward ones say the same
    # thing over clear ground.
    #
    # The width is set again on each connector because `lw=` above reaches the
    # indicator rectangle and, on matplotlib 3.8, not the connectors: they keep
    # `patch.linewidth`, which this sheet ships at 0.7, and `Line weight` is
    # right to fail a 0.70pt stroke that the author asked to be 1.0. Setting it
    # here is the figure agreeing with the row rather than the row being taught
    # to look away.
    for connector, shown in zip(connectors, (False, True, False, True)):
        connector.set_visible(shown)
        connector.set_linewidth(1.0)

    for y, color in zip(spectra[1:], ramp[1:]):
        diff_ax.plot(nu, y - spectra[0], color=color, lw=1.3)
    diff_ax.axhline(0.0, color=MUTED, lw=1.0, zorder=1)
    diff_ax.set_ylabel("Minus 100 K")
    diff_ax.set_xlabel("Wavenumber (cm$^{-1}$)")
    diff_ax.set_xlim(nu[0], nu[-1])

    return finish(fig, "gallery-broadening",
           "Infrared absorbance against wavenumber from 1000 to 1100 inverse "
           "centimetres, for four temperatures from 100 to 400 kelvin, drawn "
           "in samples of a single purple-to-green ramp and labelled on the "
           "curves where they are furthest apart. A broad band centred near "
           "1064 grows with temperature, while a narrow doublet on its "
           "short-wavenumber flank broadens and loses height as it broadens. "
           "An inset over the upper left, joined to the region it magnifies, "
           "holds wavenumbers 1038 to 1052: the doublet is two resolved lines "
           "at the coldest temperature and a single merged peak by 300 "
           "kelvin. The lower panel, on the same wavenumber scale, is each "
           "spectrum minus the coldest; it is positive across the band and "
           "dips below zero at the two line centres, which is what "
           "broadening at constant line strength looks like.")



# --- 21. classifiers compared on one ROC -------------------------------------
# A legend asks the reader to match every curve against every swatch, so
# `check_series_color` gates every pair in a panel that carries one, not only
# neighbours in draw order. Here the curves also gate every pair by touching:
# each runs from (0, 0) to (1, 1). The four colours are the sheet's blue,
# vermillion, green and purple, the four that clear 3:1 on white and so may be
# keyed by a legend alone. That puts both pairs Stone et al.'s model
# disagrees with CAM02-UCS on (#0072b2/#cc79a7 and #009e73/#cc79a7) side by
# side. After Fig 4 of doi:10.1371/journal.pone.0330044.

@styled
def classifiers():
    from statistics import NormalDist
    normal = NormalDist()
    false_pos = np.linspace(0.0, 1.0, 400)[1:-1]
    threshold = np.array([normal.inv_cdf(1.0 - f) for f in false_pos])

    fig, ax = plt.subplots(figsize=(3.4, 3.3), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=MUTED, lw=1.0, ls=(0, (4, 3)))
    # Binormal ROC curves, TPR = Phi(a - b z). Unequal slopes `b` are what
    # make two curves cross.
    for name, a, b, color in (("logistic", 1.55, 1.00, SERIES[3]),
                              ("random forest", 1.75, 1.45, SERIES[4]),
                              ("SVM", 1.45, 0.75, SERIES[2]),
                              ("naive Bayes", 1.30, 1.10, SERIES[5])):
        tpr = np.array([normal.cdf(a - b * z) for z in threshold])
        x, y = np.r_[0.0, false_pos, 1.0], np.r_[0.0, tpr, 1.0]
        auc = float(np.sum(np.diff(x) * (y[1:] + y[:-1]) / 2.0))
        ax.plot(x, y, color=color, lw=1.4, label=f"{name} ({auc:.2f})")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal")
    ax.set_xlabel("False positive rate")
    ax.set_ylabel("True positive rate")
    ax.legend(title="Model (AUC)", loc="lower right")
    return finish(fig, "gallery-classifiers",
           "ROC curves for four classifiers, true positive rate against false "
           "positive rate, with the chance diagonal dashed. The curves cross: "
           "the SVM has the highest true positive rate up to a false positive "
           "rate of about 0.33 and the random forest beyond it. Areas under "
           "the curve, 0.81 to 0.88, are given in the legend.")


# --- 22. grouped bars keyed by one figure legend -----------------------------
# A figure legend keys every panel, so each panel answers to the all-pairs rule
# though none carries a legend of its own. Bars never touch as strokes, so in
# a bar panel without a legend only neighbours in draw order are compared:
# here blue and purple are drawn first and third and meet only through the key.
# After Fig 2D-E of doi:10.1371/journal.pone.0358560.

@styled
def abundance():
    sites = ("Upper airway", "Lower airway", "Gut")
    phyla = ("Firmicutes", "Proteobacteria", "Bacteroidota")
    colors = (SERIES[3], SERIES[0], SERIES[5])
    # Mean relative abundance per (control, asthma), by phylum.
    share = {"Upper airway": ((0.42, 0.36), (0.31, 0.40), (0.12, 0.09)),
             "Lower airway": ((0.30, 0.22), (0.44, 0.55), (0.10, 0.08)),
             "Gut": ((0.48, 0.40), (0.06, 0.14), (0.38, 0.33))}

    fig, axes = plt.subplots(1, 3, figsize=(6.4, 2.6), sharey=True,
                             constrained_layout=True)
    x, width = np.arange(2), 0.26
    for ax, site in zip(axes, sites):
        for k, (phylum, color) in enumerate(zip(phyla, colors)):
            ax.bar(x + (k - 1) * width, share[site][k], width, color=color,
                   label=phylum if ax is axes[0] else None)
        ax.set_xticks(x, ["Control", "Asthma"])
        ax.set_title(site)
    axes[0].set_ylabel("Relative abundance")
    axes[0].set_ylim(0, 0.6)
    fig.legend(loc="outside upper center", ncols=3)
    return finish(fig, "gallery-abundance",
           "Relative abundance of three bacterial phyla in control and asthma "
           "samples at three body sites, as grouped bars. Proteobacteria rise "
           "with asthma in both airway sites, to 0.55 in the lower airway, "
           "while Firmicutes fall at every site.")


# --- 23. a pair that hue alone cannot carry ----------------------------------
# Red against green is dE 5.2 under deuteranopia, under `CVD_TARGET`, and the
# constant's comment makes secondary encoding mandatory below it. Here it is
# given: circles and a solid curve against squares and a dashed one, in the
# legend as on the panel. `check_series_color` passes the pair as carried by a
# second channel and still holds it to `NORMAL_FLOOR`, which it clears. The
# design is Fig 16 of doi:10.1371/journal.pone.0280576, two reds told apart by
# circles and triangles, drawn here as a dose-response plot.

@styled
def dose_response():
    from matplotlib.lines import Line2D
    red, green = "#d62728", "#2ca02c"
    dose = np.logspace(-2, 2, 9)
    fine = np.logspace(-2.2, 2.2, 200)
    rng = np.random.default_rng(4)

    def hill(d, ec50, n):
        return 100.0 / (1.0 + (ec50 / d) ** n)

    def fit_hill(d, y):
        """Least-squares `(ec50, n)`, by Gauss-Newton on `(log ec50, n)`.
        numpy only: this file runs where scipy is not installed."""
        log_ec50, n = float(np.log(d[np.argmin(np.abs(y - 50.0))])), 1.0
        for _ in range(50):
            p = hill(d, np.exp(log_ec50), n) / 100.0
            slope = 100.0 * p * (1.0 - p)
            jac = np.column_stack([-n * slope, (np.log(d) - log_ec50) * slope])
            step = np.linalg.lstsq(jac, y - 100.0 * p, rcond=None)[0]
            log_ec50, n = log_ec50 + step[0], n + step[1]
        return np.exp(log_ec50), n

    fig, ax = plt.subplots(figsize=(3.6, 2.8), constrained_layout=True)
    handles = []
    for name, ec50, n, color, marker, ls in (
            ("agonist A", 0.4, 1.2, red, "o", "-"),
            ("agonist B", 6.0, 1.6, green, "s", (0, (4, 2)))):
        measured = hill(dose, ec50, n) + rng.normal(0.0, 3.0, dose.size)
        ax.plot(dose, measured, linestyle="none", marker=marker, markersize=4,
                color=color)
        ax.plot(fine, hill(fine, *fit_hill(dose, measured)), color=color,
                lw=1.3, linestyle=ls)
        # One handle drawing both channels. Labelling the points alone put a
        # marker in the key and no dash, so the key carried half the encoding.
        handles.append(Line2D([], [], color=color, lw=1.3, linestyle=ls,
                              marker=marker, markersize=4, label=name))
    ax.set_xscale("log")
    ax.set_xlabel("Dose (µM)")
    ax.set_ylabel("Response (% of max)")
    ax.set_ylim(-10, 110)
    ax.legend(handles=handles, loc="upper left")
    return finish(fig, "gallery-dose-response",
           "Response against dose on a log axis for two agonists, measured "
           "points with fitted Hill curves. Agonist A, circles and a solid "
           "curve, reaches half its maximum near 0.4 µM; agonist B, squares "
           "and a dashed curve, near 5.9 µM.")


# --- 24. an interrupted time series ------------------------------------------
# No legend, so the series-colour row compares lines whose strokes meet and
# each line with its nearest. The rule-change line is drawn third and crosses
# the observed series, which is drawn first: contact puts that pair, blue
# against purple, in front of the gates whatever the order. `axvline` draws
# in a blended transform, so the test has to read it through that transform;
# through `transData` it spans data y 0 to 1, far below these values. After
# Fig 4 of doi:10.1371/journal.pone.0358360.

@styled
def interrupted():
    rng = np.random.default_rng(7)
    season = np.arange(2005, 2026)
    cut = 2018.5
    pre, post = season < cut, season > cut
    pace = np.where(pre, 90.2 + 0.47 * (season - 2005),
                    99.9 - 0.25 * (season - 2019))
    pace = pace + rng.normal(0.0, 0.6, season.size)

    fig, ax = plt.subplots(figsize=(4.4, 2.8), constrained_layout=True)
    ax.plot(season, pace, color=SERIES[3], lw=1.0, marker="o", markersize=3.5,
            label="observed")
    fits = [np.poly1d(np.polyfit(season[m], pace[m], 1)) for m in (pre, post)]
    for m, fit in zip((pre, post), fits):
        ax.plot(season[m], fit(season[m]), color=SERIES[4], lw=1.4,
                label="segmented fit" if m is pre else None)
    ax.axvline(cut, color=SERIES[5], lw=1.2, label="rule change")

    ax.annotate("rule change", (cut, 91), textcoords="offset points",
                xytext=(5, 0), ha="left", va="center", color=INK)
    # Observed and fitted run within a possession of each other the whole way,
    # so neither label has ground beside its own curve that is not also beside
    # the other. Both are set in the empty page above the early seasons and led
    # down to a season where the curve they name is the upper one, so the
    # leader meets it before the other.
    lead = dict(arrowstyle="-", lw=1.0, color=MUTED)
    ax.annotate("observed", xy=(2012, pace[season == 2012][0]),
                xytext=(2014.5, 98.6), ha="center", va="bottom", color=INK,
                arrowprops=lead)
    ax.annotate("segmented fit", xy=(2010, fits[0](2010)),
                xytext=(2008, 96.6), ha="center", va="bottom", color=INK,
                arrowprops=lead)
    ax.set_xticks(range(2005, 2026, 5))
    ax.set_xlabel("Season")
    ax.set_ylabel("Possessions per game")
    ax.set_xlim(2004.5, 2025.5)
    ax.set_ylim(89, 101.5)
    return finish(fig, "gallery-interrupted",
           "Possessions per game by season, 2005 to 2025, with a segmented "
           "linear fit either side of a rule change in 2018. Pace rises about "
           "half a possession a season before the change, jumps to near 100 "
           "after it, and then drifts down.")

BUILDERS = (small_multiples, field, schematic, forms, convergence, orbit,
            encoding, uncertainty, counts, residual, density, callout,
            secondary_scale, survival, raster, rose, parity, phase, trendmap,
            broadening, classifiers, abundance, dose_response, interrupted)


# --- the palette these figures are drawn with --------------------------------
# `check_palette.py` is the other half of the package and no figure exercises
# it: `check_figure.check_series_color` reads the hues off the artists, which is
# a different question from whether the palette was sound before anything was
# drawn with it. The corpus was measuring one module and claiming the pair.
#
# Both shapes are checked, because they are different rows and not a flag: a
# categorical palette is gated on separation between slots, an ordinal ramp on
# monotone lightness and even steps. The colours are read out of the sheet and
# out of the colormaps these figures actually use, so this cannot drift from
# what the pictures above are drawn with.

def palettes():
    """Gate the sheet's series palette and the ramps the figures use.

    Returns `[(name, ok), ...]`, the same shape `results` carries, and prints
    each row the way `check_figure.report` prints its own.
    """
    import check_palette as cp                                   # noqa: PLC0415
    from matplotlib.colors import to_hex

    def sample(name, lo, hi, n):
        cmap = plt.get_cmap(name)
        return [to_hex(cmap(t)) for t in np.linspace(lo, hi, n)]

    # `check_palette` parses six-digit hex and nothing else, deliberately: it
    # imports nothing outside the standard library, so it has no colour
    # converter to lean on. `SURFACE` comes off `axes.facecolor`, which the
    # sheet writes as the name `white`, so the conversion happens here rather
    # than being wished on a module that cannot do it.
    surface = to_hex(SURFACE)
    # `t` in [0.05, 0.70], which is `VIRIDIS_WINDOW` in the style guide's
    # appendix and not a range picked to pass: full-range viridis ends at
    # #fde725, 1.26:1 on this page, and the Light-end contrast row is right to
    # fail it. Windowing is what the guide tells a reader to do before drawing
    # discrete tiers as standalone lines, so it is what the row should be
    # handed. `check_figure.check_colormap` covers the continuous case, which
    # is a different question and has a colorbar to answer it with.
    tiers = sample("viridis", 0.05, 0.70, 5)
    checks = (
        ("figure.mplstyle series", dict(colors=SERIES, surface=surface,
                                        ink=frozenset((INK, MUTED)))),
        ("windowed viridis tiers", dict(colors=tiers, surface=surface,
                                        ordinal=True)),
    )

    out = []
    for name, kwargs in checks:
        ok, rows = cp.check(**kwargs)
        print(f"\nPalette audit: {name}")
        for label, status, detail in rows:
            tag = "WARN" if status == "warn" else ("PASS" if status else "FAIL")
            print(f"  [{tag}] {label:<28} {detail}")
        out.append((name, ok))

    # `cmap_kind` reads a ramp's lightness profile and names it, and it is what
    # `check_colormap` reports per artist -- through `cmap_kind_rgb`, its
    # sibling, so the hex-sampled entry point the CLI uses had no caller here.
    #
    # `CMAP_QUALITATIVE_N` samples, not a handful: under 40 the function reads
    # its input as a bag of category colours and answers "qualitative", which
    # is the documented behaviour and not a disagreement with `check_colormap`.
    # Sampling a colormap too coarsely and reading the answer as a defect is
    # the mistake this call is here to keep visible.
    kind = cp.cmap_kind(sample("viridis", 0.0, 1.0, cp.CMAP_QUALITATIVE_N))
    ok = kind == "sequential"
    print(f"\n  [{'PASS' if ok else 'FAIL'}] {'cmap_kind':<28} "
          f"viridis reads as {kind}")
    out.append(("viridis reads as sequential", ok))
    return out


def main(argv=None):
    """Build all twenty-four, audit each, and report. Returns a process exit code.

    Called only under `if __name__ == "__main__"`, so that importing this file
    builds nothing, writes no PNG, reads no `sys.argv` and does not exit the
    interpreter.
    """
    global OUT
    argv = sys.argv[1:] if argv is None else list(argv)
    OUT = Path(argv[0]) if argv else HERE

    results.clear()
    for build in BUILDERS:
        build()

    # Kept out of `results`, which is the figure roster: a palette row has no
    # PNG to name, and the roster is what the docs and the suite count.
    palette_results = palettes()

    print("\n" + "=" * 62)
    for name, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}.png")
    for name, ok in palette_results:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    print("=" * 62 + "\n")
    return 0 if all(ok for _, ok in results + palette_results) else 1


if __name__ == "__main__":
    sys.exit(main())

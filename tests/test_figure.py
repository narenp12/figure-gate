"""Gates for check_figure.py.

The point of this file is the same as the point of the checker: a gate nobody
has watched fail is decoration. Each test below builds a figure with exactly one
defect and asserts that the matching gate is the one that catches it. Asserting
only "audit returned False" would pass even if every check had silently broken
except one, which is close to what happened twice while the checker was written.
"""

import io
import re
import shutil
import sys

import matplotlib
import matplotlib.pyplot as plt
import pytest

import check_figure as cf


@pytest.fixture
def clean():
    """A figure with nothing wrong with it, built without the style sheet so
    these tests measure the checker rather than the defaults."""
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    ax.plot([0, 1, 2], [0, 1, 0], lw=1.6)
    ax.set_xlabel("Time")
    ax.set_ylabel("Signal")
    yield fig
    plt.close(fig)


def gates(rows):
    return {name: status for name, status, _ in rows}


def test_a_clean_figure_passes_every_check(clean):
    ok, rows = cf.audit(clean)
    assert ok, [r for r in rows if r[1] is not True]


def test_clipping_catches_text_off_canvas():
    fig, ax = plt.subplots(figsize=(2, 2))       # no layout manager on purpose
    ax.set_xlabel("an axis label far too long to fit inside two inches")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Clipping"] is False


def hidpi(fig):
    """Make `fig` look like it was built under a HiDPI GUI backend.

    A Retina macosx canvas, or Qt on a scaled desktop, sets `fig.dpi` to the
    authored dpi times the display's device pixel ratio at creation time and
    reports `get_width_height()` back in logical pixels. Those two lines are the
    whole of it, so the condition reproduces here without a display — which
    matters, because conftest pins Agg and so does every gallery script, and
    that is exactly why this class of bug survived a green suite.
    """
    fig.canvas._device_pixel_ratio = 2
    fig.dpi = 2 * fig._original_dpi
    return fig


def test_a_clean_figure_passes_on_a_hidpi_canvas(clean):
    """The regression: text extents come back in physical pixels, the canvas
    reports its width in logical ones, and the clipping check called every
    label past the midpoint clipped. A figure's verdict is a property of the
    figure, not of the display the checker happened to run on."""
    ok, rows = cf.audit(hidpi(clean))
    assert ok, [r for r in rows if r[1] is not True]


def test_hidpi_does_not_move_any_verdict():
    """Clipping was the loud half. The quiet half is that every threshold
    calibrated in pixels — the edge window, the footprint floor — covers half
    the distance it was calibrated for once dpi has been doubled underneath it.
    Same figure, both canvases, every row identical including the messages."""
    def build():
        fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
        ax.plot([0, 1, 2, 3], [0, 1, 0.5, 2], lw=1.6)
        ax.set_xlabel("Time")
        ax.set_ylabel("Signal")
        return fig

    normal = build()
    _, normal_rows = cf.audit(normal)
    plt.close(normal)

    retina = hidpi(build())
    _, retina_rows = cf.audit(retina)
    plt.close(retina)

    assert retina_rows == normal_rows


def test_hidpi_figure_comes_back_as_it_arrived():
    """The figure is borrowed, not kept, and comes back on the canvas and dpi
    it arrived with, as `savefig` leaves it. On a HiDPI canvas that dpi is the
    authored value times the device pixel ratio; `savefig` writes at
    `_original_dpi` either way, so its output does not move.
    """
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    before = _png_size(fig)
    entry = hidpi(fig).dpi
    cf.audit(fig)
    after = (fig.dpi, _png_size(fig))
    plt.close(fig)
    assert after == (entry, before)


def test_collision_catches_two_labels_in_the_same_place():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.text(0.5, 0.5, "first label", ha="center")
    ax.text(0.5, 0.5, "second label", ha="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Text collision"] is False


def test_contrast_stack_catches_a_figure_with_nothing_opaque():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], alpha=0.4)
    ax.plot([0, 1], [1, 0], alpha=0.5)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contrast stack"] is False


def test_contrast_stack_catches_too_many_alpha_levels():
    """Haze, rather than hierarchy. This one is worth separating from the
    nothing-opaque case because the fix is different: fewer levels, not a
    solid mark."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])                       # opaque, so the other half passes
    for a in (0.2, 0.35, 0.5, 0.65, 0.8):
        ax.plot([0, 1], [a, a], alpha=a)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contrast stack"] is False


def test_crossing_leader_arrows_are_not_a_text_collision():
    """get_window_extent on an Annotation spans text and arrow together, so a
    one-character label measured 285pt wide and two labels at opposite corners
    were reported as overlapping."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 2.6), constrained_layout=True)
    x = np.linspace(0, 10, 60)
    ax.plot(x, np.sin(x))
    ax.annotate("A", xy=(8, np.sin(8)), xytext=(2, 0.9),
                arrowprops=dict(arrowstyle="->"))
    ax.annotate("B", xy=(2, np.sin(2)), xytext=(8, -0.9),
                arrowprops=dict(arrowstyle="->"))
    r, _ = cf._renderer(fig)
    status, detail = cf.check_collisions(fig, r)
    assert status is True, detail
    plt.close(fig)


def test_the_leader_line_remedy_discharges_label_attribution():
    """gates.md and the row's own [FIX] both offer 'draw a leader line'. Taking
    that advice used to create the failure it was offered to cure."""
    fig, ax = plt.subplots(figsize=(4, 2.6))
    x = [0, 2, 4, 6, 8, 10]
    ax.plot(x, [1.0] * 6, label="Tuned")
    ax.plot(x, [1.2] * 6, label="Baseline")
    ax.set_ylim(0.9, 1.9)          # so the callout sits inside the view
    ax.annotate("Tuned", xy=(5.0, 1.0), xytext=(5.0, 1.7), ha="center",
                arrowprops=dict(arrowstyle="-", lw=1.0))
    r, _ = cf._renderer(fig)
    status, detail = cf.check_label_attribution(fig, r)
    assert status is not False, detail
    plt.close(fig)


def test_the_callout_and_secondary_builders_pass():
    """Both were added because they broke the checker. They stay in the corpus
    so the next change has to keep them passing."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "examples"))
    import gallery
    gallery.OUT = None
    for name in ("callout", "secondary_scale"):
        fig = getattr(gallery, name)()
        ok, rows = cf.audit(fig)
        plt.close(fig)
        assert ok, (name, [r for r in rows if r[1] is False])


def test_colormap_kind_passes_winter():
    """winter failed the row on quantisation artifacts of about 0.001 OKLab,
    not on anything a reader could see."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.imshow(np.arange(16).reshape(4, 4), cmap="winter")
    status, detail = cf.check_colormap(fig)
    assert status is True, detail
    plt.close(fig)


def test_colormap_kind_still_fails_a_map_that_really_reverses():
    import numpy as np
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.imshow(np.arange(16).reshape(4, 4), cmap="jet")
    status, detail = cf.check_colormap(fig)
    assert status is False, detail
    assert "jet" in detail
    plt.close(fig)


def test_a_secondary_axis_does_not_report_clipped_ticks():
    """A secondary axis is a child axes, so it is not in fig.axes. _texts finds
    its tick labels through findobj, but _ghost_ticks walked fig.axes only, so
    ticks outside the secondary's own view were never recognised as ghosts."""
    fig, ax = plt.subplots(figsize=(3.4, 2.4), constrained_layout=True)
    ax.plot([1, 2, 3], [1, 4, 9])
    ax.secondary_xaxis("top", functions=(lambda v: v * 2, lambda v: v / 2))
    r, _ = cf._renderer(fig)
    status, detail = cf.check_clipping(fig, r)
    assert status is True, detail
    plt.close(fig)


def test_a_secondary_y_axis_does_not_report_clipped_ticks():
    fig, ax = plt.subplots(figsize=(3.4, 2.4), constrained_layout=True)
    ax.plot([1, 2, 3], [1, 4, 9])
    ax.secondary_yaxis("right", functions=(lambda v: v * 2, lambda v: v / 2))
    r, _ = cf._renderer(fig)
    status, detail = cf.check_clipping(fig, r)
    assert status is True, detail
    plt.close(fig)


def test_a_secondary_axis_on_the_identity_does_not_report_clipped_ticks():
    fig, ax = plt.subplots(figsize=(3.4, 2.4), constrained_layout=True)
    ax.plot([1, 2, 3], [1, 4, 9])
    ax.secondary_xaxis("top", functions=(lambda v: v, lambda v: v))
    r, _ = cf._renderer(fig)
    status, detail = cf.check_clipping(fig, r)
    assert status is True, detail
    plt.close(fig)


def test_text_really_off_the_canvas_still_clips():
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0, 1], [0, 1])
    ax.text(-3.5, 0.5, "far outside the canvas indeed")
    r, _ = cf._renderer(fig)
    status, _ = cf.check_clipping(fig, r)
    assert status is False
    plt.close(fig)


def test_different_units_with_coinciding_ticks_are_not_redundant():
    """gates.md promises 'panels on a shared scale repeat tick labels'. The
    code compared tick strings only, so two unrelated quantities whose ticks
    happen to read the same were told to use sharey."""
    fig, (a, b) = plt.subplots(1, 2, figsize=(5, 2.4), constrained_layout=True)
    a.plot([0, 1], [0, 2])
    a.set_ylabel("Distance (km)")
    b.plot([0, 1], [0, 2])
    b.set_ylabel("Duration (s)")
    r, _ = cf._renderer(fig)
    status, detail = cf.check_redundancy(fig, r)
    assert status is True, detail
    plt.close(fig)


def test_panels_really_on_one_scale_still_fail():
    fig, (a, b) = plt.subplots(1, 2, figsize=(5, 2.4), constrained_layout=True)
    for panel in (a, b):
        panel.plot([0, 1], [0, 2])
        panel.set_ylim(0, 2)
        panel.set_ylabel("Signal (V)")
    r, _ = cf._renderer(fig)
    status, detail = cf.check_redundancy(fig, r)
    assert status is False, detail
    plt.close(fig)


def test_a_row_spanning_mosaic_panel_is_not_redundant():
    """A panel spanning two rows lands in both, and its tick column then reads
    as repeated against itself.

    `a` and `b` are given distinct x quantities so that only the spanning panel
    is under test. They sit one above the other on an identical x scale, which
    is a real repeated tick row and was a real fire once the x direction was
    measured at all. Leaving it in would have this test go red for something it
    is not about.
    """
    fig, axd = plt.subplot_mosaic([["a", "c"], ["b", "c"]],
                                  figsize=(5, 3), constrained_layout=True)
    axd["a"].plot([0, 1], [0, 1])
    axd["a"].set_xlabel("Distance (km)")
    axd["b"].plot([0, 1], [0, 10])
    axd["b"].set_xlabel("Duration (s)")
    axd["c"].plot([0, 1], [0, 100])
    r, _ = cf._renderer(fig)
    status, detail = cf.check_redundancy(fig, r)
    assert status is True, detail
    plt.close(fig)


# --- the x direction of the same row ----------------------------------------
# Tick duplication is judged in both directions: a column of panels repeating
# an x tick row fails like the same figure rotated, a row repeating a y tick
# column. The x direction inherits the shared-scale requirement rather than
# re-deciding it; see the four keys in `check_redundancy`.


def _stacked(labels=("Signal (V)", "Signal (V)"), xlabels=(None, None),
             sharex=False):
    fig, axes = plt.subplots(2, 1, figsize=(3.2, 4), constrained_layout=True,
                             sharex=sharex)
    for ax, ylab, xlab in zip(axes, labels, xlabels):
        ax.plot([0, 5, 10], [0, 1, 0])
        ax.set_xlim(0, 10)
        ax.set_ylabel(ylab)
        if xlab:
            ax.set_xlabel(xlab)
    return fig, axes


def test_stacked_panels_repeating_an_x_tick_row_fail():
    fig, _ = _stacked()
    r, _r2 = cf._renderer(fig)
    try:
        status, detail = cf.check_redundancy(fig, r)
    finally:
        plt.close(fig)
    assert status is False, detail
    assert "repeated x tick row" in detail, detail


def test_the_two_directions_of_one_defect_reach_the_same_verdict():
    """A row of panels repeating a y column and a column of panels repeating an
    x row are the same duplicated ink. Only the first was measured."""
    wide, (a, b) = plt.subplots(1, 2, figsize=(5, 2.4), constrained_layout=True)
    for panel in (a, b):
        panel.plot([0, 1], [0, 2])
        panel.set_ylim(0, 2)
        panel.set_ylabel("Signal (V)")
    tall, _ = _stacked()
    try:
        rw, _ = cf._renderer(wide)
        rt, _ = cf._renderer(tall)
        assert cf.check_redundancy(wide, rw)[0] is cf.check_redundancy(tall, rt)[0]
    finally:
        plt.close(wide)
        plt.close(tall)


def test_stacked_panels_on_a_shared_x_axis_pass():
    """The over-fire control, and the fix the message names. `sharex` hides the
    upper tick labels, so the visible strings differ and nothing is repeated."""
    fig, _ = _stacked(sharex=True)
    r, _r2 = cf._renderer(fig)
    try:
        status, detail = cf.check_redundancy(fig, r)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_stacked_panels_of_different_quantities_are_not_redundant():
    """The shared-scale requirement, inherited rather than re-decided.

    `docs/gates.md` promises this row fires on panels sharing limits, scale
    type and axis title. Comparing tick text alone told two panels carrying
    kilometres and seconds to use `sharex`, and taking that advice would put
    unrelated data on one axis. Half a gate keeping that promise is the same
    stale claim as none of it keeping it.
    """
    fig, _ = _stacked(xlabels=("Distance (km)", "Duration (s)"))
    r, _r2 = cf._renderer(fig)
    try:
        status, detail = cf.check_redundancy(fig, r)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_both_directions_repeated_at_once_are_both_named():
    fig, axd = plt.subplot_mosaic([["a", "b"], ["c", "d"]],
                                  figsize=(5, 4), constrained_layout=True)
    for ax in axd.values():
        ax.plot([0, 5, 10], [0, 1, 0])
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 1)
    r, _r2 = cf._renderer(fig)
    try:
        status, detail = cf.check_redundancy(fig, r)
    finally:
        plt.close(fig)
    assert status is False, detail
    assert "repeated y tick column" in detail, detail
    assert "repeated x tick row" in detail, detail


def test_a_column_spanning_mosaic_panel_is_not_redundant():
    """The mirror of the row-spanning case above. A panel spanning two columns
    must not read as repeated against itself in the x direction."""
    fig, axd = plt.subplot_mosaic([["a", "b"], ["c", "c"]],
                                  figsize=(5, 3), constrained_layout=True)
    # Distinct y scales throughout, so only the x direction is under test here.
    axd["a"].plot([0, 1], [0, 1])
    axd["a"].set_ylabel("Volts")
    axd["b"].plot([0, 10], [0, 10])
    axd["b"].set_ylabel("Amps")
    axd["c"].plot([0, 100], [0, 100])
    axd["c"].set_ylabel("Watts")
    r, _r2 = cf._renderer(fig)
    try:
        status, detail = cf.check_redundancy(fig, r)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_a_panel_title_is_not_a_direct_label():
    """A title's .axes is the parent axes, so it satisfied the `t.axes is ax`
    guard and was judged by proximity. A title repeating a series name does not
    point at that series."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 2.6), constrained_layout=True)
    x = np.linspace(0, 10, 50)
    ax.plot(x, np.sin(x), label="Baseline")
    ax.plot(x, np.sin(x) * 1.2, label="Ours")
    ax.set_title("Baseline", fontsize=11)
    r, _ = cf._renderer(fig)
    status, detail = cf.check_label_attribution(fig, r)
    assert status is not False, detail
    plt.close(fig)


def test_an_axis_label_is_not_a_direct_label():
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 2.6), constrained_layout=True)
    x = np.linspace(0, 10, 50)
    ax.plot(x, np.sin(x), label="Signal")
    ax.plot(x, np.cos(x), label="Noise")
    ax.set_ylabel("Signal")
    r, _ = cf._renderer(fig)
    status, detail = cf.check_label_attribution(fig, r)
    assert status is not False, detail
    plt.close(fig)


def test_a_colorbar_label_is_not_a_direct_label():
    """A colorbar's label is its own axes' yaxis.label, and colorbar axes are
    in fig.axes, so the same identity exclusion covers it."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 2.6), constrained_layout=True)
    x = np.linspace(0, 10, 50)
    ax.plot(x, np.sin(x), label="Signal")
    ax.plot(x, np.cos(x), label="Noise")
    im = ax.scatter(x, np.sin(x) * 0.5, c=x, cmap="viridis")
    fig.colorbar(im, ax=ax).set_label("Signal")
    r, _ = cf._renderer(fig)
    status, detail = cf.check_label_attribution(fig, r)
    assert status is not False, detail
    plt.close(fig)


def test_a_real_direct_label_nearer_a_rival_still_fails():
    """The exclusion must be by identity, not by string, or the row loses its
    reason to exist."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 2.6), constrained_layout=True)
    x = np.linspace(0, 10, 50)
    ax.plot(x, np.full_like(x, 1.0), label="Tuned")
    ax.plot(x, np.full_like(x, 2.0), label="Baseline")
    ax.text(5.0, 1.95, "Tuned", ha="center")
    r, _ = cf._renderer(fig)
    status, detail = cf.check_label_attribution(fig, r)
    assert status is False, detail
    plt.close(fig)


def test_a_leader_drawn_to_the_wrong_curve_still_fails():
    """The leader is read as a statement of attribution, not as an exemption
    for annotations. One pointing at the rival curve is exactly the defect this
    row exists to catch, and it has to keep failing."""
    fig, ax = plt.subplots(figsize=(4, 2.6))
    x = [0, 2, 4, 6, 8, 10]
    ax.plot(x, [1.0] * 6, label="Tuned")
    ax.plot(x, [1.2] * 6, label="Baseline")
    ax.set_ylim(0.9, 1.9)
    ax.annotate("Tuned", xy=(5.0, 1.2), xytext=(5.0, 1.7), ha="center",
                arrowprops=dict(arrowstyle="-", lw=1.0))
    r, _ = cf._renderer(fig)
    status, detail = cf.check_label_attribution(fig, r)
    assert status is False, detail
    plt.close(fig)


def test_strings_that_really_overlap_still_collide():
    """The over-fire fix must not blind the row to a real collision."""
    fig, ax = plt.subplots(figsize=(4, 2.6))
    ax.plot([0, 1], [0, 1])
    ax.annotate("Overlapping", xy=(0.5, 0.5), xytext=(0.5, 0.5),
                arrowprops=dict(arrowstyle="->"))
    ax.annotate("Overlapping", xy=(0.5, 0.5), xytext=(0.5, 0.5),
                arrowprops=dict(arrowstyle="->"))
    r, _ = cf._renderer(fig)
    status, _ = cf.check_collisions(fig, r)
    assert status is False
    plt.close(fig)


def test_contrast_stack_survives_a_per_point_alpha_array():
    """matplotlib has taken array alpha since 3.4. float() raises on one, and
    _rows turns a raising non-advisory gate into False, so a legal figure was
    hard-failed by a defect in the checker."""
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.scatter([0, 1], [0, 1], s=40, alpha=[0.5, 1.0])
    status, detail = cf.check_contrast_stack(fig)
    assert status is True, detail
    assert "raised" not in detail
    plt.close(fig)


def test_an_alpha_ramp_is_one_level_not_sixteen():
    """A continuous alpha ramp across one artist is one decision the reader
    resolves, not sixteen. Counting each value made an ordinary pcolormesh
    report '16 levels reads as haze'."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.pcolormesh(np.arange(16).reshape(4, 4),
                  alpha=np.linspace(0.2, 1.0, 16).reshape(4, 4))
    status, detail = cf.check_contrast_stack(fig)
    assert status is True, detail
    plt.close(fig)


def test_an_array_alpha_with_nothing_opaque_still_fails():
    """The over-fire fix must not blind the row to the defect it exists for.

    Also the boundary of the flat-alpha exemption below. This lands at one
    level too, and it is not exempt: the ramp itself asserts a ranking, so
    nothing being opaque leaves that ranking headless."""
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.scatter([0, 1, 2], [0, 1, 2], s=40, alpha=[0.2, 0.4, 0.6])
    status, detail = cf.check_contrast_stack(fig)
    assert status is False
    assert "nothing is opaque" in detail
    plt.close(fig)


# --- alpha that is doing work: a fan chart, and a flat wash

def _fan(ax, n, colour):
    """`n` nested prediction bands about one median line, one colour."""
    import numpy as np
    x = np.linspace(0, 10, 100)
    mid = np.sin(x)
    for i, w in enumerate(np.linspace(2.5, 0.5, n)):
        ax.fill_between(x, mid - w, mid + w, color=colour, alpha=0.12 * (n - i))
    ax.plot(x, mid, color=colour, lw=1.6)


def test_a_fan_chart_is_one_alpha_decision_not_one_per_band():
    """The per-point branch has always held that a continuous alpha encoding
    is a single decision. A fan chart is that encoding spelled across separate
    artists, and it was counted once per band."""
    fig, ax = plt.subplots(figsize=(4, 3))
    _fan(ax, 5, OKABE[0])
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is True, detail
    assert detail.count(",") == 1, ("the five bands should have collapsed to "
                                    f"one level beside the median: {detail}")


def test_a_three_band_fan_chart_was_failing_on_the_line_the_row_demands():
    """The sharpest form of the defect. With `ALPHA_LEVELS_MAX` at 3, the
    opaque median line this row requires for a focal point took one of the
    three slots, so a fan chart was allowed two bands before it failed and the
    advice was to draw fewer prediction intervals."""
    fig, ax = plt.subplots(figsize=(4, 3))
    _fan(ax, 3, OKABE[0])
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is True, detail


def test_a_fan_chart_with_no_median_line_is_still_headless():
    """The over-fire control for the collapse. Bands alone assert a ranking
    with nothing at the top of it, which is the defect the opacity half is
    for, and collapsing them must not hide it."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3))
    x = np.linspace(0, 10, 50)
    for i, w in enumerate([2.5, 1.7, 0.9]):
        ax.fill_between(x, -w, w, color=OKABE[0], alpha=0.15 * (4 - i))
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is False and "nothing is opaque" in detail, detail


def test_graded_lines_of_one_colour_are_haze_and_not_a_fan():
    """The other over-fire control, and the reason the collapse is scoped to
    filled regions. Overlapping fills in one colour are one interval encoding;
    lines in one colour are separate series told apart by opacity, which is
    exactly the haze this row exists to catch."""
    fig, ax = plt.subplots(figsize=(4, 3))
    for v in (0.15, 0.25, 0.35, 0.45, 0.55, 0.65):
        ax.plot([0, 1], [v, v], alpha=v, lw=2, color=OKABE[3])
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is False, detail
    assert "0.45" in detail, ("the six lines collapsed, and they are six "
                              f"decisions: {detail}")


def test_a_flat_single_alpha_is_not_a_stack():
    """"Nothing is opaque, so the figure has no focal point" presupposes
    something to focus on among alternatives. A density scatter drawn wholly
    at one alpha asserts no hierarchy, and the remedy the row printed - raise
    the artist that carries the point to alpha 1 - destroys the encoding."""
    import numpy as np
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.scatter(rng.normal(size=3000), rng.normal(size=3000), s=8,
               color=OKABE[0], alpha=0.3)
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is True, detail


def test_whether_a_pale_figure_reads_is_measured_off_pixels_not_alpha():
    """Why the flat-alpha exemption does not open a hole. Alpha alone cannot
    tell a readable density field from an invisible one, and `Ink coverage`
    can: 3000 marks at alpha 0.01 still lay ink across the panel, while three
    lines at 0.02 do not and that row warns."""
    import numpy as np
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.scatter(rng.normal(size=3000), rng.normal(size=3000), s=8,
               color=OKABE[0], alpha=0.01)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Ink coverage"] is True

    fig, ax = plt.subplots(figsize=(4, 3))
    for i in range(3):
        ax.plot([0, 1], [i, i], color=OKABE[i], alpha=0.02, lw=1.6)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Ink coverage"] == "warn"


def test_the_contrast_floor_this_row_does_not_use_would_condemn_okabe_ito():
    """A rejected approach, pinned with the measurement that rejected it.

    Compositing each artist over its panel and requiring WCAG 2.1's 3:1
    non-text ratio sounds principled and fails the project's own palette.
    Okabe-Ito orange never clears it at any alpha, including full opacity, and
    the green needs 0.9. It is also a floor `check_palette` deliberately keeps
    advisory, where a sub-3:1 hue is legal and merely obligates a second
    channel."""
    import numpy as np
    from matplotlib.colors import to_rgb
    page = np.array([255.0, 255.0, 255.0])
    opaque = {name: cf._contrast_255(np.array(to_rgb(hexc)) * 255.0, page)
              for name, hexc in (("orange", "#E69F00"), ("green", "#009E73"),
                                 ("blue", "#0072B2"))}
    assert opaque["orange"] < 3.0, opaque
    assert round(opaque["orange"], 2) == 2.25, opaque
    assert opaque["green"] > 3.0 and opaque["blue"] > 3.0, opaque


def test_mark_ratio_catches_an_ornamental_star():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.scatter([1, 2, 3], [1, 2, 3], s=12)
    ax.scatter([2], [2], marker="*", s=400)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Mark ratio"] is False


def test_mark_ratio_still_judges_a_size_encoded_scatter():
    """The answer to a standing argument, written down rather than assumed.

    The docstring used to end "this gate is about marks whose size is not
    carrying the value", which reads as an exemption for a bubble chart. It is
    not one, and nothing else in the project ever behaved as though it were.
    The bar exemption is about the channel: Cleveland and McGill put length
    near the top of the perceptual ranking and area near the bottom, so a bar
    thirty times another bar is read as thirty and a mark thirty times another
    mark is not, whoever meant what by it."""
    import numpy as np
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter(rng.random(60), rng.random(60), s=rng.uniform(1, 40, 60) * 20)
    try:
        ok, detail = cf.check_mark_ratio(fig)
    finally:
        plt.close(fig)
    assert ok is False, detail


def test_mark_ratio_never_prints_a_failure_as_its_limit():
    fig, ax = plt.subplots()
    marks = ax.scatter([0, 1], [0, 1], s=[10, 50.1])
    failed, detail = cf.check_mark_ratio(fig)
    marks.set_sizes([10, 50])
    at_limit, _ = cf.check_mark_ratio(fig)
    plt.close(fig)
    assert failed is False and "area 5.1x" in detail, detail
    assert at_limit is True


def test_mark_ratio_tells_an_ornament_from_an_encoding_in_its_advice():
    """The verdict is the same for both; the advice must not be. Capping the
    range is right for one mark stuck on top of a plot and destroys a graded
    one, so the row says which it is looking at."""
    import numpy as np
    rng = np.random.default_rng(0)

    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([0, 1, 2], [0, 1, 2], s=[10, 10, 900])
    try:
        ok, ornament = cf.check_mark_ratio(fig)
    finally:
        plt.close(fig)
    assert ok is False
    assert f"cap at {cf.MARK_RATIO_MAX}x" in ornament, ornament

    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter(rng.random(60), rng.random(60), s=rng.uniform(1, 40, 60) * 20)
    try:
        ok, graded = cf.check_mark_ratio(fig)
    finally:
        plt.close(fig)
    assert ok is False
    assert "the fix is the form" in graded, graded
    assert "cap at" not in graded, graded


def test_mark_ratio_sees_line_markers_not_only_scatter():
    """`ax.plot(marker=...)` is a mark like any other. Reading only
    `collections` meant a 3pt marker beside a 30pt one passed clean."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([1, 2, 3], [1, 2, 3], marker="o", markersize=3)
    ax.plot([1, 2, 3], [3, 2, 1], marker="s", markersize=30)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Mark ratio"] is False


def test_scatter_size_is_a_squared_diameter_not_an_area():
    """The premise `scatter_diameter_pt` rests on, pinned against matplotlib
    rather than against its own docstring.

    matplotlib documents `s` as "the marker size in points**2", and every
    conversion in this module would be wrong by 4/pi if that were an area. It
    is not: `scatter(s=d**2)` and `plot(markersize=d)` draw the same disc. This
    asserts it in ink, so a matplotlib release that changed the scaling would
    land here rather than silently re-skewing two gates.
    """
    import numpy as np

    def ink(draw):
        fig, ax = plt.subplots(figsize=(3, 3), dpi=200)
        ax.set_axis_off()
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        draw(ax)
        fig.canvas.draw()
        buf = np.asarray(fig.canvas.buffer_rgba())[..., :3]
        plt.close(fig)
        return int((buf.sum(axis=2) < 400).sum())

    scatter = ink(lambda ax: ax.scatter([0.5], [0.5], s=100.0, color="k"))
    line = ink(lambda ax: ax.plot([0.5], [0.5], marker="o", markersize=10.0,
                                  color="k")[0])
    assert scatter == line, (
        f"scatter(s=100) drew {scatter}px and plot(markersize=10) drew "
        f"{line}px; scatter_diameter_pt assumes markersize == sqrt(s)")
    assert cf.scatter_diameter_pt(100.0) == 10.0


def test_mark_ratio_measures_both_mark_kinds_in_the_same_unit():
    """`plot(markersize=...)` is a diameter in points and `scatter(s=...)` is
    that diameter squared, despite matplotlib calling `s` an area. Feeding `s`
    straight in as an area leaves the operands 4/pi = 1.27x apart — invisible
    on a figure drawing one kind, because the bias cancels in the ratio, and a
    standing 27% error on any figure mixing the two.

    Two assertions, because one alone is satisfiable by a broken conversion.
    Marks of identical drawn area must report 1.0x, which the old code failed
    at 1.3x on two marks measurably 741 pixels each. And the second figure is
    sized so the two formulas straddle the threshold: truly 4.5x apart in drawn
    area, which is legal, and 5.73x apart if `s` is read as an area, which is
    not. It asserts the verdict rather than a substring of the message, so it
    does not have to be rewritten the next time anyone changes how the row is
    phrased.
    """
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.scatter([1, 2], [1, 2], s=100.0)
    ax.plot([1, 2], [2, 1], marker="o", markersize=10.0, linestyle="none")
    ok, rows = cf.audit(fig)
    detail = {r[0]: r[2] for r in rows}["Mark ratio"]
    plt.close(fig)
    assert "1.0x" in detail, (
        f"scatter(s=100) and plot(markersize=10) draw the same disc, so the "
        f"ratio is 1.0x; got {detail!r}")

    # markersize 10 draws a disc of area pi * 25; s = 450 draws pi * 450 / 4,
    # which is 4.5x it. Reading `s` as an area makes the same pair 5.73x.
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.scatter([1, 2], [1, 2], s=450.0)
    ax.plot([1, 2], [2, 1], marker="o", markersize=10.0, linestyle="none")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Mark ratio"] is True, (
        "4.5x apart in drawn area is inside MARK_RATIO_MAX; only reading `s` "
        "as an area puts it over")


def test_mark_ratio_ignores_bar_height():
    """A bar thirty times another bar is the encoding working. Counting patch
    area here would fail every honest bar chart, and a gate that fires on
    correct work is how a suite gets ignored."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.bar([1, 2, 3], [1, 2, 30])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Mark ratio"] is True


def test_axis_redundancy_catches_a_repeated_y_label():
    fig, (a, b) = plt.subplots(1, 2, figsize=(8, 3), constrained_layout=True)
    for ax in (a, b):
        ax.plot([0, 1], [0, 1])
        ax.set_ylabel("Batch size")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Axis redundancy"] is False


def test_side_by_side_x_labels_are_not_redundant():
    """A false positive spends the credibility the gate runs on. Sharing runs
    along the axis the panels are stacked on -- two panels side by side each
    legitimately need their own x label."""
    fig, (a, b) = plt.subplots(1, 2, figsize=(8, 3), constrained_layout=True,
                               sharey=True)
    for ax, lab in ((a, "Epoch"), (b, "Learning rate")):
        ax.plot([0, 1], [0, 1])
        ax.set_xlabel(lab)
    a.set_ylabel("Loss")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Axis redundancy"] is True


def test_ticks_outside_the_view_are_not_reported_as_clipped():
    """matplotlib keeps tick artists for locations outside the current limits.
    They never render, so counting them as clipped reports a defect that is not
    there."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 10], [0, 10])
    ax.set_xlim(2, 3)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Clipping"] is True


def test_hidden_axes_do_not_trip_the_checks():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.axis("off")
    ax.text(0.5, 0.5, "diagram label", ha="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert ok, [r for r in rows if r[1] is not True]


# --- type size --------------------------------------------------------------

def test_type_size_uses_the_rendered_size_not_the_source(clean):
    """The check this replaced was a regex over the source hunting for
    `fontsize=`, which saw nothing set through rcParams. Setting a size the
    regex could never have found still has to be caught."""
    with plt.rc_context({"xtick.labelsize": 4}):
        fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
        ax.plot([0, 1], [0, 1])
        ok, rows = cf.audit(fig)
        plt.close(fig)
    assert gates(rows)["Type size"] is False


def test_type_floor_is_measured_on_the_page_not_in_the_figure():
    """A 10pt label is comfortable in a narrow figure and illegible in a wide
    one placed at the same width. That per-figure difference is the entire
    reason this check exists."""
    def smallest(width_in):
        fig, ax = plt.subplots(figsize=(width_in, 4), constrained_layout=True)
        ax.set_xlabel("Time", fontsize=10)
        ok, rows = cf.audit(fig)
        plt.close(fig)
        return gates(rows)["Type size"]

    saved = cf.CONTENT_WIDTH_PT
    try:
        cf.CONTENT_WIDTH_PT = 750          # a 16:9 slide, margins removed
        assert smallest(8.0) is True       # scale 1.30 -> 13.0pt on page
        assert smallest(20.0) is False     # scale 0.52 ->  5.2pt on page
    finally:
        cf.CONTENT_WIDTH_PT = saved


# --- mathtext is measured, against its own floor ----------------------------
# `get_fontsize()` is the size the author asked for. Mathtext draws each script
# level at 0.7 of the level above, so an 11pt label puts a glyph on the page at
# 3.77pt and reported 11.0. Both halves of the fix are load-bearing: reading
# the property let that glyph pass, and judging a script against the *body*
# floor failed matplotlib's own log tick labels on three of twenty corpus
# figures. See `cf.MATH_SCRIPT_FLOOR_PT`.


def _labelled(label, base):
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    ax.set_xlabel(label, fontsize=base)
    ax.set_ylabel("y", fontsize=11)
    ax.tick_params(labelsize=11)
    return fig, ax


def _type_size(label, base):
    fig, _ax = _labelled(label, base)
    try:
        r, _ = cf._renderer(fig)
        return cf.check_type_size(fig, r, scale=1.0)
    finally:
        plt.close(fig)


def test_a_deeply_nested_script_is_caught_though_the_property_says_11pt():
    """The defect. Three levels of subscript at a nominal 11pt puts a `k` on
    the page at 3.77pt, and `get_fontsize()` returns 11.0 for all of it."""
    fig, ax = _labelled(r"$x_{i_{j_{k}}}$", 11)
    try:
        assert ax.xaxis.label.get_fontsize() == 11.0
        assert cf._script_min_pt(ax.xaxis.label) == pytest.approx(3.773, abs=1e-3)
    finally:
        plt.close(fig)
    status, detail = _type_size(r"$x_{i_{j_{k}}}$", 11)
    assert status is False, detail
    assert "mathtext script" in detail, detail


def test_a_first_level_script_is_not_held_to_the_body_floor():
    """The over-fire control, and the reason this row has a second floor.

    A subscript at a 10pt base renders at 7.0pt. That is under
    `TYPE_FLOOR_PT`, and failing it is what condemned matplotlib's own
    `$\\mathdefault{10^{-11}}$` log tick labels on three of the twenty corpus
    figures. Setting a script smaller than its base is not a defect; it is how
    mathematics has been typeset for a century, and 7.0pt is exactly the
    *maximum* text size Nature publishes for figure text.
    """
    status, detail = _type_size(r"$x_i$", 10)
    assert status is True, detail
    status, detail = _type_size(r"$\mathdefault{10^{-11}}$", 10)
    assert status is True, detail


def test_the_script_floor_is_where_latex_and_nature_agree():
    """5.0 is not chosen, it is where two independent sources land.

    LaTeX's own table maps every body size from 5pt to 25pt to a script and a
    scriptscript size and never goes below 5pt at any of them. Nature publishes
    5pt as the minimum for any text in a figure. A second-level script at a
    10pt base lands at 4.9pt, under both, and fires; at an 11pt base it lands
    at 5.39pt and does not.
    """
    assert cf.MATH_SCRIPT_FLOOR_PT == 5.0
    assert _type_size(r"$x_{i_j}$", 11)[0] is True
    assert _type_size(r"$x_{i_j}$", 10)[0] is False


def test_matplotlib_still_shrinks_scripts_without_a_floor():
    """The divergence being caught is matplotlib's, and it is pinned here.

    LaTeX has three math sizes and `\\scriptscriptstyle` serves every level
    below the first, so nesting deeper than two stops shrinking. matplotlib
    multiplies by `SHRINK_FACTOR` for `NUM_SIZE_LEVELS` levels with no floor.
    If a release ever clamps it, this row has nothing left to catch and this
    test is where that shows up.
    """
    from matplotlib import _mathtext
    assert _mathtext.SHRINK_FACTOR == 0.7
    assert _mathtext.NUM_SIZE_LEVELS >= 3
    # `style-guide.md`: "down to a sixth of the base".
    assert round(1 / 0.7 ** (_mathtext.NUM_SIZE_LEVELS - 1)) == 6
    sizes = [cf._script_min_pt(_labelled(lbl, 10)[1].xaxis.label)
             for lbl in (r"$x_i$", r"$x_{i_j}$", r"$x_{i_{j_k}}$")]
    plt.close("all")
    assert sizes == pytest.approx([7.0, 4.9, 3.43], abs=1e-3), sizes
    assert sizes[2] < 5.0, (
        "matplotlib has started clamping script sizes; the gate this pins is "
        "no longer catching anything")


def test_the_script_measurement_does_not_depend_on_dpi():
    """It is compared against an on-page floor, so it must not carry the
    measuring dpi. Pinned because nothing else in the row would notice."""
    from matplotlib.mathtext import MathTextParser
    import matplotlib.font_manager as fm
    prop = fm.FontProperties(size=11.0)
    seen = {tuple(round(g[1], 6) for g in
                  MathTextParser("path").parse(r"$x_{i_j}$", dpi=d,
                                               prop=prop).glyphs)
            for d in (72, 100, cf.MEASURE_DPI)}
    assert len(seen) == 1, seen


def test_a_two_line_label_carrying_mathtext_parses_per_line():
    """Handing the whole string to the parser makes it warn that it has no
    glyph for U+000A and substitute a dummy, printed at every audit of a figure
    whose only crime is a two-line axis label.

    The filter names that warning rather than raising on every warning. Under a
    blanket `simplefilter("error")` this test measures matplotlib's
    dependencies instead of this file: on the declared 3.8.4 floor the parse
    reaches `_fontconfig_pattern`, which calls pyparsing's deprecated
    `parseString` and `resetCache`, and `_script_min_pt` turns any exception
    into None on purpose, so the test failed with `None == 3.773` for a reason
    that had nothing to do with per-line parsing.
    """
    import warnings
    fig, ax = _labelled("first line\n" + r"$x_{i_{j_{k}}}$", 11)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            measured = cf._script_min_pt(ax.xaxis.label)
    finally:
        plt.close(fig)
    newline = [w for w in caught
               if "\\n" in str(w.message) or "0a" in str(w.message).lower()]
    assert not newline, [str(w.message) for w in newline]
    assert measured == pytest.approx(3.773, abs=1e-3)


def test_an_unparsable_math_string_returns_no_measurement():
    """A gate that raises is a hard fail, so a label with an unbalanced brace
    must not report a defect in the checker as a defect in the figure.

    Only the helper is exercised, and deliberately: matplotlib refuses to
    render this figure at all, raising out of `_renderer` before any gate is
    reached, so there is no audit to assert about. That makes the guard
    belt-and-braces rather than a live path today, which is the right amount of
    caution for a parser this file does not own and whose grammar moves between
    releases.
    """
    fig, ax = _labelled(r"$\frac{1$", 11)
    try:
        assert cf._script_min_pt(ax.xaxis.label) is None
    finally:
        plt.close(fig)


def test_a_usetex_string_is_exempt_because_latex_clamps():
    """Exempt on the merits, not for convenience. The defect is matplotlib's
    uncapped nesting; real LaTeX stops at scriptscript, so a string it
    typesets has nothing to catch, and this file cannot measure it anyway."""
    fig, ax = _labelled(r"$x_{i_{j_{k}}}$", 11)
    try:
        ax.xaxis.label.set_usetex(True)
        assert cf._script_min_pt(ax.xaxis.label) is None
    finally:
        plt.close(fig)


def test_placed_frac_measures_the_width_the_figure_actually_ships_at():
    """A half-width figure is half the size on the page. Measured as full
    width it is certified at twice the type it ships at, which is the wrong
    direction for a legibility gate to be wrong in."""
    fig, ax = plt.subplots(figsize=(6.0, 4), constrained_layout=True)
    ax.set_xlabel("Time", fontsize=9)

    saved = cf.CONTENT_WIDTH_PT
    try:
        cf.CONTENT_WIDTH_PT = 430              # a single-column page
        _, full = cf.audit(fig)                # scale 1.00 -> 9.0pt, fine
        _, half = cf.audit(fig, placed_frac=0.5)   # scale 0.50 -> 4.5pt, not
        assert gates(full)["Type size"] is True
        assert gates(half)["Type size"] is False
    finally:
        cf.CONTENT_WIDTH_PT = saved
        plt.close(fig)


def test_placed_frac_without_a_content_width_is_a_contradiction():
    """With CONTENT_WIDTH_PT unset the checker assumes you authored at the
    placed width, which already fixes the scale at 1.0. Silently ignoring a
    fractional placement there would report a legibility pass nobody earned."""
    fig, _ = plt.subplots(figsize=(6, 4))
    try:
        with pytest.raises(ValueError, match="CONTENT_WIDTH_PT"):
            cf.page_scale(fig, placed_frac=0.5)
    finally:
        plt.close(fig)


def test_scale_of_none_means_points_are_points():
    assert cf.CONTENT_WIDTH_PT is None, "shipped default should be project-neutral"
    fig, ax = plt.subplots(figsize=(20, 4))
    assert cf.page_scale(fig) == 1.0
    plt.close(fig)


# --- the meta-test ----------------------------------------------------------

def test_the_self_test_figure_fails_several_gates_at_once():
    """The module's own `python check_figure.py` demo. If this ever passes, the
    checker has stopped working and every downstream build is green for the
    wrong reason."""
    fig = cf.self_test_figure()
    ok, rows = cf.audit(fig)
    plt.close(fig)
    failed = {name for name, status, _ in rows if status is False}
    assert not ok
    assert {"Clipping", "Contrast stack", "Mark ratio",
            "Axis redundancy"} <= failed


# --- series color -----------------------------------------------------------

TAB10 = ["#1f77b4", "#ff7f0e", "#2ca02c"]
OKABE = ["#e69f00", "#56b4e9", "#009e73", "#0072b2", "#d55e00", "#cc79a7"]


def test_series_color_catches_the_default_matplotlib_cycle():
    """The failure that motivated the gate. A figure on matplotlib's own `tab10`
    cycle passed Clipping, Text collision, Contrast stack, Mark ratio, Axis
    redundancy, Type size and Ink coverage clean, and its orange and green
    measure CAM02-UCS dE 1.6 under protanopia -- one hue to a reader who cannot
    separate them. `check_palette.py` had always known; nothing asked it."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, c in enumerate(TAB10):
        ax.plot([0, 1], [i, i + 1], color=c)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is False


def test_series_color_passes_the_palette_the_guide_prescribes():
    """The nearest legitimate case: the theme's own six slots, in order, as
    lines. If this ever fails the gate is rejecting the thing it exists to
    prescribe."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, c in enumerate(OKABE):
        ax.plot([0, 1], [i, i + 1], color=c)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True


def test_pairs_mode_is_inferred_from_the_marks():
    """Drawn as lines a reader compares neighbours; drawn as scatter every
    series lands beside every other, and the mode has to follow the marks.

    The palette is not the shipped cycle any more. Before 0.8.0 the cycle's six
    slots cleared adjacent and failed all-pairs, so it demonstrated the two
    modes for free; under CAM02-UCS its worst all-pairs view is 12.8 against a
    10.5 floor and it clears both. That is a real result and it is pinned in
    `test_the_whole_cycle_now_clears_all_pairs` -- but it leaves this test
    needing a palette that still separates the modes, so it builds one: blue and
    violet are dE 8.9 apart under deuteranopia and never adjacent, with orange
    between them.
    """
    palette = ["#0072b2", "#d55e00", "#87019f"]

    def audit_three(scatter):
        fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
        for i, c in enumerate(palette):
            if scatter:
                ax.scatter([0, 1], [i, i + 1], color=c)
            else:
                ax.plot([0, 1], [i, i + 1], color=c)
        ok, rows = cf.audit(fig)
        plt.close(fig)
        return gates(rows)["Series color"]

    assert audit_three(scatter=False) is True
    assert audit_three(scatter=True) is False


def test_the_whole_cycle_now_clears_all_pairs():
    """What the metric change bought, stated as a test rather than left in a
    changelog entry.

    The style sheet ships six slots and the guide used to say only the first
    five could be used where every series sits beside every other, because the
    sixth pair measured 7.7 against an OKLab floor of 8.0. In CAM02-UCS the same
    pair is 12.8 against 10.5. The restriction was an artefact of measuring in a
    space with no calibrated threshold, and removing it is the only place a
    reader gets *more* room out of 0.8.0 rather than less.
    """
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, c in enumerate(OKABE):
        ax.scatter([0, 1], [i, i + 1], color=c)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True, gates(rows)


def test_series_color_catches_a_seventh_hue():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, c in enumerate(OKABE + ["#7f4fc9"]):
        ax.plot([0, 1], [i, i + 1], color=c)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is False
    assert "7 distinct data hues" in dict(
        (n, d) for n, _, d in rows)["Series color"]


# --- single-hue ordinal ramps: a negative result, with the measurement
#
# Filed complaint: "Series color rejects every 4-step single-hue ramp, so
# ordered stacks are unconditionally red." The premise is false, and the
# exemption that would have been built for it is worse than the problem.
# These four tests hold both halves so neither has to be rediscovered.

def _ordered_stack(colors):
    """Four categories stacked in order, one band per colour."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
    base = np.zeros(4)
    for i, c in enumerate(colors):
        h = np.array([3.0, 4.0, 2.0, 5.0]) + i
        ax.bar([0, 1, 2, 3], h, bottom=base, color=c, label=f"band {i}")
        base += h
    ax.set_ylim(0, base.max() * 1.1)
    ax.legend()
    return fig


def test_a_four_step_single_hue_ordered_stack_passes_when_it_is_stepped():
    """The premise, refuted by construction. A 4-step single-hue ramp on an
    ordered stack is not rejected; one whose steps are too close is."""
    fig = _ordered_stack(["#0c0c0c", "#595959", "#a5a5a5", "#f2f2f2"])
    try:
        status, detail = cf.check_series_color(fig)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_the_ramp_that_does_fail_fails_on_a_light_end_both_modes_flag():
    """ColorBrewer Blues 4 is the case the complaint was really about, and the
    row is not asking a wrong question of it. Its two lightest steps are dE 9.5
    apart under protanopia, and `check_palette`'s *ordinal* rows independently
    fail the same end for contrast against the surface. Two different questions,
    one answer: the light end of that scheme does not hold up on a white page."""
    blues = ["#eff3ff", "#bdd7e7", "#6baed6", "#2171b5"]
    fig = _ordered_stack(blues)
    try:
        status, detail = cf.check_series_color(fig)
    finally:
        plt.close(fig)
    assert status is False
    assert "#eff3ff" in detail and "#bdd7e7" in detail, detail

    cp = pytest.importorskip("check_palette")
    _, rows = cp.check(blues, ordinal=True)
    ordinal = {n: s for n, s, _ in rows}
    assert ordinal["Lightness monotone"] is True, ordinal
    assert ordinal["Light-end contrast"] is False, ordinal


def test_a_single_hue_ramp_runs_out_of_room_at_five_steps():
    """The real constraint, stated rather than left to be rediscovered. One
    hue has a finite lightness range and the adjacent floors want about 21 dE,
    which caps a single-hue ordinal encoding at four steps even in grey, the
    most separable hue there is."""
    cp = pytest.importorskip("check_palette")
    import numpy as np
    for k, want in ((4, True), (5, False)):
        greys = [f"#{int(v * 255):02x}{int(v * 255):02x}{int(v * 255):02x}"
                 for v in np.linspace(0.05, 0.95, k)]
        _, rows = cp.check(greys)
        got = {n: s for n, s, _ in rows}["Normal-vision floor (adjacent)"]
        assert got is want, (k, got, greys)


def test_a_colour_only_ramp_detector_is_a_coin_flip_at_these_lengths():
    """Why no exemption was built, pinned so the idea does not come back.

    The obvious fix is to notice that a panel's hues are a ramp and swap the
    categorical rows for the ordinal ones. `cmap_kind` refuses to classify
    fewer than `CMAP_QUALITATIVE_N` samples for exactly this reason, and
    reaching past it to the underlying monotone-lightness test shows why: on
    random draws from an Okabe-Ito/tab10/Set2/Dark2 pool it calls them a ramp
    about 2/k! of the time, which is simply the chance that k arbitrary colours
    come out sorted. At four steps that is roughly one panel in ten silently
    losing its CVD separation gate, which is the row's whole reason to exist."""
    cp = pytest.importorskip("check_palette")
    import matplotlib as mpl
    import numpy as np

    pool = list(dict.fromkeys(
        OKABE
        + [mpl.colors.to_hex(mpl.colormaps["tab10"](i)) for i in range(10)]
        + [mpl.colors.to_hex(mpl.colormaps["Set2"](i)) for i in range(8)]))
    rng = np.random.default_rng(0)
    rate = {}
    for k in (3, 4):
        hits = 0
        for _ in range(1500):
            pick = list(rng.choice(pool, size=k, replace=False))
            ls = [cp.linear_to_oklab(cp.hex_to_linear(h))[0] for h in pick]
            if (cp._back_travel(ls) < cp.CMAP_BACKTRAVEL_MAX
                    and max(ls) - min(ls) >= cp.CMAP_SPAN_MIN):
                hits += 1
        rate[k] = hits / 1500.0

    assert 0.25 < rate[3] < 0.45, rate      # 2/3! = 0.33
    assert 0.04 < rate[4] < 0.16, rate      # 2/4! = 0.083
    assert rate[4] < rate[3], rate

    # And the classifier this project actually ships declines to guess.
    assert cp.cmap_kind(["#eff3ff", "#bdd7e7", "#6baed6", "#2171b5"]) \
        == "qualitative"


def test_series_color_catches_two_identities_sharing_a_hue():
    """What a seventh series looks like after the cycler wraps: matplotlib
    reuses slot 1 without complaint and the legend confidently lists both."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=OKABE[0], label="Baseline")
    ax.plot([0, 1], [1, 0], color=OKABE[0], label="Tuned")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is False


def test_one_identity_drawn_twice_in_one_hue_is_not_a_collision():
    """A fit and its data, or a solid and a dashed segment of one curve, share a
    label because they share an identity. Keying the check on the artist count
    instead of the label text would fail every one of them."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=OKABE[0], label="Baseline")
    ax.plot([1, 2], [1, 2], color=OKABE[0], ls="--", label="Baseline")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True


def test_a_gray_series_is_legal():
    """The lightness-band and chroma-floor rows are deliberately not applied to
    harvested colors. A gray control curve beside a colored one is correct work,
    and failing it is the noise that teaches people to skim past the row."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color="#808080", label="Control")
    ax.plot([0, 1], [1, 0], color=OKABE[0], label="Treated")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True


def test_a_colormapped_artist_is_not_a_categorical_palette():
    """Scatter colored by magnitude is a continuous encoding answering to the
    viridis rule. Harvesting its per-point colors would hand the palette gates
    256 hues and fail every heatmap in the world."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.scatter([1, 2, 3, 4], [1, 4, 2, 3], c=[0.1, 0.4, 0.7, 1.0], cmap="viridis")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True


def test_grid_and_reference_ink_are_not_counted_as_series_hues():
    """Furniture drawn in the sheet's own ink tokens lands in `ax.lines`
    alongside the data. Counting it would fail a figure for the color of its
    own axis rules."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=OKABE[0], label="Signal")
    ax.axhline(0.5, color="#52514e")          # ink secondary
    ax.axvline(0.5, color="#c3c2b7")          # axis
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True
    assert "1 data hue" in dict((n, d) for n, _, d in rows)["Series color"]


def test_series_color_scopes_the_comparison_to_a_panel():
    """Two hues in different panels never sit side by side for a reader, so
    gating them against each other is a defect the reader can't see. The
    figure-wide harvest did exactly that: a flow-chart node in panel a measured
    against a regression curve in panel b. Each panel here separates internally;
    only the cross-panel pair is close, and that pair is not a comparison."""
    # Ordered so the close cross-panel pair (blue vs violet) is consecutive in
    # the figure-wide harvest -- otherwise adjacent mode never compares them and
    # the old figure-wide code passes for the wrong reason.
    #
    # Violet against blue collapses to dE 8.9 under deuteranopia, and
    # violet is dE 33.3 from the pink in its own panel under CVD, so only the
    # cross-panel pair is close. A teal here read 9.8 against that pink, under
    # `CVD_TARGET`, and the fixture stopped isolating the cross-panel pair.
    fig, (a, b) = plt.subplots(1, 2, figsize=(8, 4), constrained_layout=True)
    a.plot([0, 1], [1, 0], color="#d55e00", label="Acquisition")  # orange
    a.plot([0, 1], [0, 1], color="#0072b2", label="GP mean")      # blue
    b.plot([0, 1], [0, 1], color="#87019f", label="DMTA node")    # violet, dE 8.9 vs blue
    b.plot([0, 1], [1, 0], color="#cc79a7", label="Assay")        # pink
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True


def test_a_scatter_in_one_panel_does_not_force_all_pairs_on_another():
    """The mode is decided per panel: a scatter two panels over must not
    flip line-only panels into the stricter regime. Blue, orange and violet
    clear adjacent separation (what lines need) and fail all-pairs, blue and
    violet dE 8.9 apart under deuteranopia, so only the per-panel mode passes
    them. `test_pairs_mode_is_inferred_from_the_marks` uses the same three."""
    import check_palette as cp
    blue_violet = cp.delta_e(cp.simulate(cp.hex_to_linear("#0072b2"), "deutan"),
                             cp.simulate(cp.hex_to_linear("#87019f"), "deutan"))
    assert round(blue_violet, 1) == 8.9 < cp.CVD_TARGET
    fig, (a, b) = plt.subplots(1, 2, figsize=(8, 4), constrained_layout=True)
    for i, c in enumerate(["#0072b2", "#d55e00", "#87019f"]):
        a.plot([0, 1], [i, i + 1], color=c)          # three lines: adjacent-legal
    b.scatter([0, 1], [0, 1], color="#0072b2")       # one scatter, one hue
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True


def test_one_series_drawn_as_band_line_and_points_is_one_identity():
    """A posterior shown as a credible band, its mean line and its observed
    points is one series in one hue, drawn three ways -- each artist legitimately
    labelled. The wrap check keyed on 'distinct labels sharing a hue', which
    can't tell that from an actual cycler wrap. A wrap reuses one artist type;
    this is three kinds, so it is not a wrap."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.fill_between([0, 1], [0, 0], [1, 1], color=OKABE[3], alpha=0.3,
                    label="95% credible band")
    ax.plot([0, 1], [0.5, 0.6], color=OKABE[3], label="Posterior mean")
    ax.scatter([0.2, 0.8], [0.3, 0.7], color=OKABE[3], label="Observations")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is True


def test_two_lines_in_one_hue_still_read_as_a_wrapped_cycler():
    """The narrowing must not blunt the check it narrows: two *lines* in one hue
    with two labels is the wrap the gate exists to catch. Same kind, two
    identities -- still a failure."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=OKABE[0], label="Baseline")
    ax.plot([0, 1], [1, 0], color=OKABE[0], label="Tuned")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is False


# --- dual axis --------------------------------------------------------------

def test_dual_axis_catches_twinx_carrying_its_own_data():
    """Both scales are chosen by the author, so where the two curves cross is
    an artifact of the limits rather than anything in the data. This figure
    passed every other check in this file clean."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1, 2], [1, 2, 3], color=OKABE[0])
    tw = ax.twinx()
    tw.plot([0, 1, 2], [300, 200, 100], color=OKABE[1])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Dual axis"] is False


def test_dual_axis_catches_twiny_carrying_its_own_data():
    """`check_dual_axis` says `twiny` lands in the same place as `twinx`."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([1, 2, 3], [0, 1, 2], color=OKABE[0])
    tw = ax.twiny()
    tw.plot([300, 200, 100], [0, 1, 2], color=OKABE[1])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Dual axis"] is False


def test_a_bare_unit_relabel_axis_is_not_a_dual_axis():
    """The one legitimate second scale: a pure unit relabel, where the twin is
    furniture and carries no data of its own. Failing this would ban degrees
    C against degrees F."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1, 2], [0, 10, 20], color=OKABE[0])
    ax.secondary_yaxis("right", functions=(lambda c: c * 9 / 5 + 32,
                                           lambda f: (f - 32) * 5 / 9))
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Dual axis"] is True


def test_an_inset_is_not_a_dual_axis():
    """An inset carries its own data on its own scale and is correct work. It
    is told apart by geometry: it does not share the parent's frame."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1, 2], [0, 1, 2], color=OKABE[0])
    sub = ax.inset_axes([0.6, 0.15, 0.3, 0.3])
    sub.plot([0, 1], [1, 0], color=OKABE[1])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Dual axis"] is True


def test_dual_axis_catches_a_twin_on_an_inset():
    """`sub.twinx()` lands in `fig.axes` and the inset it twins does not, so
    pairing `fig.axes` compared the twin with everything but its own frame.
    Insets follow `fig.axes` in the names, so the host stays ax0."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1, 2], [0, 1, 2], color=OKABE[0])
    sub = ax.inset_axes([0.6, 0.15, 0.3, 0.3])
    sub.plot([0, 1], [1, 0], color=OKABE[1])
    sub.twinx().plot([0, 1], [100, 0], color=OKABE[2])
    status, detail = cf.check_dual_axis(fig)
    plt.close(fig)
    assert status is False and "ax1+ax2" in detail, detail


# --- form -------------------------------------------------------------------

def test_form_catches_a_pie_chart():
    fig, ax = plt.subplots(figsize=(4, 4), constrained_layout=True)
    ax.pie([3, 4, 5])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Form"] is False


def test_form_catches_a_3d_axes():
    fig = plt.figure(figsize=(4, 4))
    ax = fig.add_subplot(projection="3d")
    ax.plot([0, 1], [0, 1], [0, 1])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Form"] is False


def test_form_catches_a_truncated_bar_baseline():
    """Bar length encodes the value, so a cut baseline misstates every ratio on
    the chart. The row names the axis first: starting it at zero clears it."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.bar([1, 2, 3], [101, 103, 108])
    ax.set_ylim(100, 110)
    ok, rows = cf.audit(fig)
    assert gates(rows)["Form"] is False
    assert "[FIX] start the axis at zero" in cf.check_form(fig)[1]
    ax.set_ylim(0, 110)
    assert cf.check_form(fig)[0] is True
    plt.close(fig)


def test_an_honest_bar_chart_keeps_its_baseline_and_passes():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.bar([1, 2, 3], [101, 103, 108])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Form"] is True


def test_a_log_axis_bar_chart_is_not_a_truncated_baseline():
    """A log axis cannot include zero, so it is truncated by construction. This
    gate has nothing to say about it, and saying something would be a false
    positive on every order-of-magnitude comparison."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.bar([1, 2, 3], [10, 1000, 100000])
    ax.set_yscale("log")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Form"] is True


def test_a_dot_plot_is_the_sanctioned_alternative_and_passes():
    """The fix the truncated-bar message names has to itself clear the suite,
    or the gate is telling people to trade one failure for another."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.scatter([101, 103, 108], [1, 2, 3], color=OKABE[0], zorder=3)
    ax.set_xlim(100, 110)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Form"] is True


@pytest.mark.parametrize("horizontal", [False, True])
@pytest.mark.parametrize("scale, kw", [
    ("symlog", {}), ("asinh", {}),
    ("function", {"functions": (lambda v: v ** 0.5, lambda v: v ** 2)}),
], ids=["symlog", "asinh", "sqrt"])
def test_a_cut_baseline_is_read_on_any_scale_that_holds_zero(scale, kw, horizontal):
    """Only `linear` was read, and these can all start at zero."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    (ax.barh if horizontal else ax.bar)([1, 2, 3], [20, 25, 30])
    (ax.set_xscale if horizontal else ax.set_yscale)(scale, **kw)
    verdicts = []
    for low in (10, 0):
        (ax.set_xlim if horizontal else ax.set_ylim)(low, 31)
        verdicts.append(cf.check_form(fig)[0])
    plt.close(fig)
    assert verdicts == [False, True]


def _ln(v):
    import numpy as np
    return np.log(v)


def _exp(v):
    import numpy as np
    return np.exp(v)


@pytest.mark.parametrize("scale, kw, lim", [
    ("log", {}, (10, 31)), ("log", {"nonpositive": "mask"}, (10, 31)),
    ("logit", {}, (0.1, 0.9)),
    ("function", {"functions": (_ln, _exp)}, (10, 31)),
    ("functionlog", {"functions": (lambda v: v * 2, lambda v: v / 2)}, (10, 31)),
], ids=["log", "log mask", "logit", "function log", "functionlog"])
def test_a_scale_that_cannot_hold_zero_is_not_a_cut_baseline(scale, kw, lim):
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.bar([1, 2, 3], [0.8 * lim[1], 0.6 * lim[1], 0.9 * lim[1]])
    ax.set_yscale(scale, **kw)
    ax.set_ylim(*lim)
    ok, detail = cf.check_form(fig)
    plt.close(fig)
    assert ok is True, detail


# --- bars drawn as raw patches ----------------------------------------------
# `ax.bar` leaves a `BarContainer`, which the gate read. The same chart built
# from `ax.add_patch(Rectangle(...))` leaves nothing but patches and carried a
# truncated baseline straight through. `cf._baselined_bars` is the reader; the
# tests below are the defect, then the eleven things drawn with rectangles that
# are not a truncated bar chart.


def _patch_bars(vals, ylim, horizontal=False):
    """A bar chart built the way a hand-written script builds one."""
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, v in enumerate(vals):
        xy = (0, i - 0.4) if horizontal else (i - 0.4, 0)
        wh = (v, 0.8) if horizontal else (0.8, v)
        ax.add_patch(Rectangle(xy, *wh, color=OKABE[0]))
    cat = (-0.5, len(vals) - 0.5)
    ax.set_ylim(*(cat if horizontal else ylim))
    ax.set_xlim(*(ylim if horizontal else cat))
    return fig


def test_form_catches_a_truncated_baseline_drawn_as_patches():
    fig = _patch_bars([104, 108, 106, 111], (100, 115))
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is False, detail
    assert "truncated y axis" in detail, detail


def test_the_two_spellings_of_a_truncated_bar_chart_read_identically():
    """The equality that says this is one defect and not two rows.

    `ax.bar` and a loop of `Rectangle`s draw the same figure, and the detail
    string has to come out the same, not merely the verdict.
    """
    drawn = plt.subplots(figsize=(6, 4), constrained_layout=True)
    fig_c, ax = drawn
    ax.bar(range(4), [104, 108, 106, 111], width=0.8, color=OKABE[0])
    ax.set_xlim(-0.5, 3.5)
    ax.set_ylim(100, 115)
    fig_p = _patch_bars([104, 108, 106, 111], (100, 115))
    try:
        assert cf.check_form(fig_c) == cf.check_form(fig_p)
    finally:
        plt.close(fig_c)
        plt.close(fig_p)


def test_horizontal_patch_bars_name_the_x_axis():
    fig = _patch_bars([104, 108, 106, 111], (100, 115), horizontal=True)
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is False, detail
    assert "truncated x axis" in detail, detail


def test_stacked_patch_bars_are_read_by_their_bottom_row():
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, (a, b) in enumerate([(60, 44), (70, 38), (65, 41)]):
        ax.add_patch(Rectangle((i - 0.4, 0), 0.8, a, color=OKABE[0]))
        ax.add_patch(Rectangle((i - 0.4, a), 0.8, b, color=OKABE[1]))
    ax.set_xlim(-0.5, 2.5)
    ax.set_ylim(100, 115)
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is False, detail


def test_patch_bars_that_keep_their_baseline_pass():
    """The over-fire control, and it passes on a tree without this check too."""
    fig = _patch_bars([104, 108, 106, 111], (0, 120))
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_a_waterfall_is_not_read_as_bars():
    """The false positive the modal-baseline rule produced on its own.

    Two of this chart's four segments land on the same edge by arithmetic, and
    that was enough to read them as a two-bar chart. Whether an offset baseline
    is a defect at all is an open argument in this project, so deciding it here
    by accident is the wrong answer twice over. Segments that rest on nothing
    are what the stacking test excludes.
    """
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    base = 100.0
    for i, d in enumerate([4, -2, 5, -1]):
        ax.add_patch(Rectangle((i - 0.4, min(base, base + d)), 0.8, abs(d),
                               color=OKABE[0]))
        base += d
    ax.set_xlim(-0.5, 3.5)
    ax.set_ylim(98, 112)
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_a_gantt_chart_is_not_read_as_bars():
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, (start, width) in enumerate([(2, 3), (4, 2), (5, 4)]):
        ax.add_patch(Rectangle((start, i - 0.4), width, 0.8, color=OKABE[0]))
    ax.set_ylim(-0.5, 2.5)
    ax.set_xlim(1, 10)
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


# --- an offset baseline is not a cut one

def _gantt():
    """Length is a duration, position is a start date. `ax.barh` leaves a
    `BarContainer`, so this is the spelling that reached the verdict."""
    fig, ax = plt.subplots(figsize=(6, 3), constrained_layout=True)
    ax.barh([0, 1, 2], [3, 2, 4], left=[2, 4, 5], color=OKABE[0])
    ax.set_xlim(1, 10)
    ax.set_ylim(-0.5, 2.5)
    return fig


def _waterfall():
    """Length is a delta, base is the running total."""
    fig, ax = plt.subplots(figsize=(6, 3.4), constrained_layout=True)
    base, bottoms, heights = 100.0, [], []
    for d in [4, -2, 5, -1]:
        bottoms.append(min(base, base + d))
        heights.append(abs(d))
        base += d
    ax.bar([0, 1, 2, 3], heights, bottom=bottoms, color=OKABE[0])
    ax.set_ylim(98, 112)
    return fig


def _stacked_bars(lim):
    """`bottom=` as well, and the trap: the bottom row rests on a real
    baseline and the total length IS measured from it."""
    fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
    low = [100, 104, 102, 107]
    ax.bar([0, 1, 2, 3], low, color=OKABE[0])
    ax.bar([0, 1, 2, 3], [4, 4, 4, 4], bottom=low, color=OKABE[1])
    ax.set_ylim(*lim)
    return fig


def test_a_gantt_drawn_with_barh_is_not_a_truncated_bar_chart():
    """`_baselined_bars` has always excluded a Gantt chart, and the container
    route never asked it. `ax.barh(left=...)` leaves a `BarContainer`, which
    said "bars" and settled the verdict, so the same figure passed drawn by
    hand and failed drawn the documented way."""
    fig = _gantt()
    try:
        assert cf._baselined_bars(fig.axes[0]) is None
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_a_waterfall_drawn_with_bar_bottom_is_not_a_truncated_bar_chart():
    """The container spelling of `test_a_waterfall_is_not_read_as_bars`."""
    fig = _waterfall()
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_a_stacked_bar_chart_on_a_cut_axis_still_fails():
    """The over-fire control, and the reason "has a `bottom=` offset" is not
    the discriminator. A stack uses `bottom=` too, its bottom row stands on a
    real baseline, and cutting that baseline misstates every total."""
    fig = _stacked_bars((99, 115))
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is False and "truncated y axis" in detail, detail

    fig = _stacked_bars((0, 120))
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


@pytest.mark.parametrize("draw", [
    lambda ax, np: ax.bar([0, 1, 2], [20, np.nan, 25]),
    lambda ax, np: ax.bar([0, 1, 2], [20, np.inf, 25]),
    lambda ax, np: ax.bar([0, 1, 2], [20, 22, 25], bottom=[0, np.nan, 0]),
    lambda ax, np: ax.bar([0, 1, 2], np.ma.masked_values([20, -1, 25], -1)),
    lambda ax, np: ax.bar([0, 1, 2], [np.nan] * 3),
], ids=["nan", "inf", "nan bottom", "masked", "all nan"])
def test_a_missing_bar_does_not_stop_the_others_being_read(draw):
    """Rounding a NaN base raised, and one missing category failed the build."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
    draw(ax, np)
    verdicts = []
    for low in (10, 0):
        ax.set_ylim(low, 30)
        verdicts.append(cf.check_form(fig)[0])
    _, rows = cf.audit(fig)
    plt.close(fig)
    assert verdicts == [False, True]
    assert not [r for r in rows if cf.GATE_RAISED in r[2]]


@pytest.mark.parametrize("by_hand", [False, True])
@pytest.mark.parametrize("nudge, width", [(1e-16, 0.1), (0.0, 0.06), (0.0, 0.14)],
                         ids=["float noise", "narrower top", "wider top"])
def test_a_stack_with_uneven_columns_is_still_a_stack(by_hand, nudge, width):
    """Columns were matched by exact x and width. 0.1 * 3 is not 0.3, and every
    one of 400 truncated stacks whose layers computed x those two ways passed."""
    from matplotlib.patches import Rectangle
    low, high = [4.0, 5.0, 3.0, 6.0], [2.0, 1.0, 3.0, 2.5]
    fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
    for i in range(4):
        x = i * 0.1 * 3 if nudge else i * 0.3
        for at, w, h, b in ((x, 0.1, low[i], 0), (i * 0.3, width, high[i], low[i])):
            if by_hand:
                ax.add_patch(Rectangle((at - w / 2, b), w, h, color=OKABE[0]))
            else:
                ax.bar(at, h, w, bottom=b, color=OKABE[0])
    ax.set_xlim(-0.2, 1.1)
    verdicts = []
    try:
        for bottom in (0.5, 0):
            ax.set_ylim(bottom, 10)
            assert cf.bars_rest_on_a_shared_edge(ax, vertical=True)
            verdicts.append(cf.check_form(fig)[0])
    finally:
        plt.close(fig)
    assert verdicts == [False, True]


def test_touching_waterfall_segments_are_not_a_stack():
    """At width 1 each segment shares an edge with the next, and an edge is not
    a column."""
    fig, ax = plt.subplots(figsize=(6, 3.4), constrained_layout=True)
    ax.bar([0, 1, 2, 3], [4, 2, 5, 1], width=1.0, bottom=[100, 104, 106, 111],
           color=OKABE[0])
    ax.set_ylim(98, 114)
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


@pytest.mark.parametrize("floating_first", [True, False])
def test_floating_bars_do_not_excuse_a_cut_series_beside_them(floating_first):
    """The panel was judged as one set of bars, so one floating bar cleared
    every ordinary one."""
    fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
    draw = [lambda: ax.bar([0, 1, 2], [2, 3, 4], bottom=[11, 14, 18]),
            lambda: ax.bar([4, 5, 6], [20, 22, 25])]
    for one in draw if floating_first else draw[::-1]:
        one()
    try:
        ax.set_ylim(10, 30)
        cut, detail = cf.check_form(fig)
        ax.set_ylim(0, 30)
        whole, _ = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert cut is False and "truncated y axis" in detail, detail
    assert whole is True


def test_both_bar_directions_on_one_axes_are_read():
    """The first container's direction stood for the panel."""
    fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
    ax.barh([12, 15], [3, 2], left=[2, 4], color=OKABE[0])
    ax.bar([6, 7, 8], [20, 22, 25], color=OKABE[1])
    ax.set_xlim(1, 10)
    ax.set_ylim(10, 30)
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is False and "truncated y axis" in detail, detail
    assert "truncated x axis" not in detail, detail


def test_a_zero_length_legend_bar_does_not_make_a_waterfall_a_bar_chart():
    fig = _waterfall()
    fig.axes[0].bar([0], [0], color=OKABE[1], label="decrease")
    fig.axes[0].set_ylim(98, 112)
    try:
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_the_detection_guards_are_not_reused_for_the_baseline_question():
    """`_baselined_bars` returns None for a single bar and for a row of equal
    bars, and both answers are right for deciding whether a heap of rectangles
    is a bar chart at all. Neither is right once a `BarContainer` has said so:
    a single truncated bar and three equal truncated bars still misstate their
    values, and routing the container through the detection guards would have
    opened a hole exactly there."""
    for name, heights in (("one bar", [104]), ("equal bars", [104, 104, 104])):
        fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
        ax.bar(range(len(heights)), heights, color=OKABE[0])
        ax.set_ylim(100, 112)
        try:
            assert cf._baselined_bars(ax) is None, name
            assert cf.bars_rest_on_a_shared_edge(ax, vertical=True), name
            ok, detail = cf.check_form(fig)
        finally:
            plt.close(fig)
        assert ok is False, (name, detail)


def test_the_two_spellings_of_one_gantt_agree():
    """The hand-drawn route and the container route are the same figure, so
    they answer alike. That equality is the whole defect this closes."""
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(6, 3), constrained_layout=True)
    for i, (start, width) in enumerate([(2, 3), (4, 2), (5, 4)]):
        ax.add_patch(Rectangle((start, i - 0.4), width, 0.8, color=OKABE[0]))
    ax.set_xlim(1, 10)
    ax.set_ylim(-0.5, 2.5)
    try:
        by_hand = cf.check_form(fig)
    finally:
        plt.close(fig)

    fig = _gantt()
    try:
        by_container = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert by_hand == by_container, (by_hand, by_container)


def test_a_shaded_span_is_not_a_bar():
    """`axvspan` and `axhspan` are `Rectangle`s, and a pair of them shares a
    baseline and varies in extent, which is every other test in
    `_baselined_bars`. They are drawn in a blended transform rather than
    `transData`, and that is the only thing separating them.

    Pinned rather than assumed: if a matplotlib release ever draws a span in
    `transData`, this goes red instead of shading turning into a gate failure
    on every figure that highlights a region.
    """
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 10], [100, 110], color=OKABE[0])
    vs = ax.axvspan(2, 3, color="#eeeeee")
    hs = ax.axhspan(101, 102, color="#eeeeee")
    ax.set_ylim(100, 115)
    try:
        assert vs.get_data_transform() is not ax.transData
        assert hs.get_data_transform() is not ax.transData
        assert cf._baselined_bars(ax) is None
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_equal_length_rectangles_on_a_baseline_encode_nothing():
    """A rug and a single-row heatmap both stand on one edge. Neither uses
    length to say anything, which is what a bar does and the whole reason a
    truncated baseline lies."""
    import numpy as np
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [101, 109], color=OKABE[0])
    for x in np.linspace(0.05, 0.95, 20):
        ax.add_patch(Rectangle((x, 100.2), 0.004, 0.5, color="#333333"))
    ax.set_ylim(100, 115)
    try:
        assert cf._baselined_bars(ax) is None
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_an_annotation_background_box_is_not_a_bar():
    """`FancyBboxPatch` is not a `Rectangle` subclass, and `_baselined_bars`
    requires the exact type so a future one cannot arrive as a bar."""
    from matplotlib.patches import FancyBboxPatch, Rectangle
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 10], [100, 110], color=OKABE[0])
    for x, y, h in ((2, 102, 0.8), (7, 108, 1.4)):
        ax.add_patch(FancyBboxPatch((x, y), 1.0, h, boxstyle="round",
                                    color="#eeeeee"))
    ax.set_ylim(100, 115)
    try:
        assert not any(isinstance(p, Rectangle) for p in ax.patches)
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_a_rotated_rectangle_has_no_baseline_to_stand_on():
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, v in enumerate([4, 8, 6, 11]):
        ax.add_patch(Rectangle((i, 0), 0.5, v, angle=35, color=OKABE[0]))
    ax.set_xlim(-0.5, 6)
    ax.set_ylim(100, 115)
    try:
        assert cf._baselined_bars(ax) is None
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_one_highlight_rectangle_is_not_a_bar_chart():
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 10], [100, 110], color=OKABE[0])
    ax.add_patch(Rectangle((2, 102), 3, 4, fill=False, edgecolor="#333333"))
    ax.set_ylim(100, 115)
    try:
        assert cf.FORM_BAR_MIN_PATCHES == 2
        assert cf._baselined_bars(ax) is None
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_a_log_axis_patch_bar_chart_is_not_a_truncated_baseline():
    """The log carve-out reaches the patch route too, or the two spellings
    disagree on the one figure the gate deliberately says nothing about."""
    fig = _patch_bars([10, 1000, 100000], (1, 1e6))
    try:
        fig.axes[0].set_yscale("log")
        ok, detail = cf.check_form(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


# --- identity channel -------------------------------------------------------

def test_identity_channel_warns_on_color_alone_and_does_not_gate():
    """A warning, not a gate: the script can count the hues but cannot tell a
    direct label from any other annotation, and failing on that guess would
    fire on correct work."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=OKABE[0], label="Baseline")
    ax.plot([0, 1], [1, 0], color=OKABE[1], label="Tuned")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Identity channel"] == "warn"
    assert ok, [r for r in rows if r[1] is False]


def test_identity_channel_is_satisfied_by_a_legend():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=OKABE[0], label="Baseline")
    ax.plot([0, 1], [1, 0], color=OKABE[1], label="Tuned")
    ax.legend()
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Identity channel"] is True


def _two_named_lines(texts=(), **second):
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=OKABE[0], label="Baseline")
    ax.plot([0, 1], [1, 0], color=OKABE[1], label="Tuned (ours)", **second)
    for i, (text, kw) in enumerate(texts):
        ax.text(0.5, 0.2 + 0.2 * i, text, **kw)
    try:
        return cf.check_identity_channel(fig)
    finally:
        plt.close(fig)


@pytest.mark.parametrize("texts, missing", [
    ([("n = 12", {})], ["Baseline", "Tuned (ours)"]),
    ([("Baseline", {})], ["Tuned (ours)"]),
    ([("Baseline", {}), ("Tuned", {"visible": False})], ["Tuned (ours)"]),
], ids=["a note", "one of two", "a hidden label"])
def test_text_that_names_no_series_does_not_satisfy_identity(texts, missing):
    """Any text in the axes silenced the row."""
    status, detail = _two_named_lines(texts)
    assert status == "warn", detail
    head = detail.split("  [FIX]")[0]
    for name in ("Baseline", "Tuned (ours)"):
        assert (repr(name) in head) == (name in missing), detail


@pytest.mark.parametrize("texts", [
    [("Baseline", {}), ("Tuned (ours)", {})],
    [("baseline, n = 12", {}), ("Tuned", {})],
    [("ours", {"color": OKABE[1]}), ("theirs", {"color": OKABE[0]})],
], ids=["exact", "reworded", "by hue"])
def test_a_direct_label_names_its_series(texts):
    status, detail = _two_named_lines(texts)
    assert status is True and "named by a direct label" in detail, detail


def test_labels_in_other_words_are_assumed_and_said_to_be():
    status, detail = _two_named_lines([("before", {}), ("after", {})])
    assert status is True and "assumed" in detail, detail


def test_a_label_on_the_curve_names_the_band_in_its_hue():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for i, name in enumerate(("one", "two")):
        ax.plot([0, 1], [i, i + 1], color=OKABE[i], label=name)
        ax.fill_between([0, 1], [i - .1, i + .9], [i + .1, i + 1.1],
                        color=OKABE[i], alpha=0.3, label=f"{name}: 95% CI")
        ax.text(0.5, i + 0.7, name)
    status, detail = cf.check_identity_channel(fig)
    plt.close(fig)
    assert status is True and "named by a direct label" in detail, detail


def test_identity_says_hue_alone_only_when_it_is():
    status, detail = _two_named_lines()
    assert status == "warn" and "by hue alone" in detail, detail
    for second in ({"linestyle": "--"}, {"marker": "o"}):
        status, detail = _two_named_lines(**second)
        assert status == "warn" and "hue alone" not in detail, detail
        assert "more than hue" in detail, detail


# --- label attribution ------------------------------------------------------

def _two_lines_with_a_drifting_label(offset):
    """Two flat curves 0.4 apart, with `Alpha`'s direct label lifted `offset`
    off its own line and toward the other one."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    x = [0, 5, 10]
    ax.plot(x, [1.0] * 3, color=OKABE[0], label="Alpha")
    ax.plot(x, [1.4] * 3, color=OKABE[1], label="Beta")
    ax.annotate("Alpha", (5, 1.0 + offset), ha="center", va="center")
    return fig


def test_label_attribution_catches_a_label_nearer_the_wrong_curve():
    """The defect text-on-text collision cannot see. This figure has exactly one
    annotation, so nothing overlaps anything and `Text collision` is clean while
    the label reads as belonging to the curve above it."""
    fig = _two_lines_with_a_drifting_label(0.28)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is False
    assert gates(rows)["Text collision"] is True


def test_label_attribution_passes_a_label_hugging_its_own_curve():
    """The same figure with the label where it belongs. A gate that fired here
    would fire on every correct direct label in the project."""
    fig = _two_lines_with_a_drifting_label(0.02)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is True


def test_label_attribution_ignores_text_that_names_no_series():
    """A callout, a panel letter or an `n = 300` attributes nothing to a curve.
    Judging those means guessing intent, and guessing wrong is what teaches
    people to skim the row."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 5, 10], [1.0] * 3, color=OKABE[0], label="Alpha")
    ax.plot([0, 5, 10], [1.4] * 3, color=OKABE[1], label="Beta")
    ax.annotate("n = 300", (5, 1.2), ha="center", va="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is True


def test_label_attribution_ignores_legend_entries():
    """A legend is a lookup key placed *away* from the curves by design, so
    judging its entries by proximity to those curves can only ever fail. The
    entries' strings match the series labels and a legend child's `.axes` is the
    parent axes, so the `t.axes is ax` guard let them through -- a figure that
    keeps its legend got failed by the attribution check for doing so."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    # Own curves sit low-left and low-right; the legend rides the upper-right
    # corner, so each entry is nearer the *other* curve than its own.
    ax.plot([0, 2, 4], [0.0, 0.2, 0.0], color=OKABE[0], label="Small eta")
    ax.plot([6, 8, 10], [0.0, 0.2, 0.0], color=OKABE[1], label="Large eta")
    ax.legend(loc="upper center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is True


def test_label_attribution_is_quiet_on_a_single_curve():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 5, 10], [1.0] * 3, color=OKABE[0], label="Alpha")
    ax.annotate("Alpha", (5, 1.0), ha="center", va="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is True


# --- style sheet ------------------------------------------------------------

def test_style_sheet_row_notices_the_sheet_is_not_in_effect():
    """A forgotten `plt.style.use` ships stock matplotlib with every other row
    green."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Style sheet"] == "warn"
    assert ok, "advisory only -- another project's sheet is correct work"


def test_style_sheet_row_passes_when_the_sheet_is_the_one_in_effect():
    from conftest import STYLE_SHEET
    with plt.style.context(str(STYLE_SHEET)):
        fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
        ax.plot([0, 1], [0, 1])
        ok, rows = cf.audit(fig)
        plt.close(fig)
    assert gates(rows)["Style sheet"] is True


def test_style_sheet_row_notices_a_color_written_with_a_hash(tmp_path,
                                                             monkeypatch):
    """`#` starts a comment in an mplstyle, so `grid.color: #e1e0d9` parses to
    no value and matplotlib drops the key. The sheet and the live rcParams
    then agree on its absence, and comparing the two finds no drift."""
    sheet = tmp_path / "hashed.mplstyle"
    sheet.write_text("grid.color: #e1e0d9\naxes.linewidth: 0.8\n",
                     encoding="utf-8")
    monkeypatch.setattr(cf, "STYLE_SHEET", sheet)
    with plt.style.context(str(sheet)):
        fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
        ax.plot([0, 1], [0, 1])
        status, detail = cf.check_style_sheet(fig)
        plt.close(fig)
    assert status == "warn", detail
    assert "grid.color" in detail, detail


# --- contour dash ---------------------------------------------------------


def _grid():
    import numpy as np
    return np.meshgrid(np.linspace(-2, 2, 50), np.linspace(-2, 2, 50))


def test_contour_dash_warns_on_a_signed_field():
    """The case the gate is named for, and the one it used to miss entirely.

    The condition was that EVERY level be non-positive, which a genuinely
    signed field never satisfies: `contour` over data spanning zero draws levels
    either side of it and matplotlib dashes the negative half. The only test
    this gate had drew `-(X**2 + Y**2)` — non-positive throughout, the one shape
    that met the condition — so a gate that fired on nothing real looked green.
    """
    import numpy as np
    X, Y = _grid()
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    cs = ax.contour(X, Y, np.sin(X) * np.cos(Y), colors="black")
    assert min(cs.levels) < 0 < max(cs.levels), "the field has to span zero"
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contour dash"] == "warn"
    assert ok


def test_contour_dash_warns_on_negative_levels():
    X, Y = _grid()
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.contour(X, Y, -(X**2 + Y**2), colors="black")   # monochrome: auto-dash
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contour dash"] == "warn"
    assert ok


def test_contour_dash_passes_with_explicit_solid_linestyle():
    X, Y = _grid()
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.contour(X, Y, -(X**2 + Y**2), linestyles="solid")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contour dash"] is True


def test_contour_dash_passes_on_a_signed_field_drawn_solid():
    """The fix the warning tells you to make has to actually clear the row."""
    import numpy as np
    X, Y = _grid()
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.contour(X, Y, np.sin(X) * np.cos(Y), colors="black", linestyles="solid")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contour dash"] is True


@pytest.mark.parametrize("styles", ["dashed", [":", "-", "--"]])
def test_contour_dash_leaves_the_dashes_an_author_chose(styles):
    """They were reported as "auto-dashed", with a fix that removes them."""
    import numpy as np
    X, Y = _grid()
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.contour(X, Y, np.sin(X) * np.cos(Y), colors="black", linestyles=styles)
    status, detail = cf.check_contour_dash(fig)
    plt.close(fig)
    assert status is True, detail


def test_contour_dash_does_not_fire_without_a_negative_level():
    """Nothing is dashed when there is nothing negative to dash, so widening
    the condition to 'any negative level' must not start firing on ordinary
    positive-valued fields."""
    X, Y = _grid()
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    cs = ax.contour(X, Y, X**2 + Y**2 + 1.0, colors="black")
    assert min(cs.levels) > 0
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contour dash"] is True


def test_contour_dash_does_not_fire_on_a_colormapped_contour():
    """A non-monochrome contour is solid at every level: matplotlib only
    applies `negative_linestyles` when one color is doing all the work."""
    import numpy as np
    X, Y = _grid()
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.contour(X, Y, np.sin(X) * np.cos(Y), cmap="viridis")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contour dash"] is True


def test_contour_dash_does_not_fire_on_a_filled_contour():
    """`contourf` draws bands, not isolines. There is no stroke to be dashed."""
    import numpy as np
    X, Y = _grid()
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.contourf(X, Y, np.sin(X) * np.cos(Y), cmap="viridis")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contour dash"] is True


def test_contour_dash_does_not_fire_on_clean_figure(clean):
    ok, rows = cf.audit(clean)
    plt.close(clean)
    assert gates(rows).get("Contour dash", True) is True


def test_ink_coverage_warns_and_does_not_gate():
    """A heatmap legitimately measures near 1.0. Failing on that would train
    everyone to ignore the row, which is worse than not having it."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.imshow([[1, 2], [3, 4]])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Ink coverage"] in (True, "warn")
    assert ok


def test_context_ink_does_not_warn():
    """A contourf backdrop should not trigger the ink WARN when declared as
    a context surface."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    X, Y = np.meshgrid(np.linspace(0, 10, 50), np.linspace(0, 10, 50))
    Z = np.sin(X) * np.cos(Y)
    ax.contourf(X, Y, Z, levels=20, cmap="viridis")
    ax.scatter([2, 4, 6, 8], [2, 4, 6, 8], c="red", s=30)
    ok, rows = cf.audit(fig, context_axes=[ax])
    plt.close(fig)
    assert gates(rows)["Ink coverage"] is True


def test_overplotting_warns_on_dense_scatter():
    """~70 points packed into a tiny cluster at large size should WARN."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    rng = np.random.default_rng(42)
    x = rng.normal(0.5, 0.015, 70)
    y = rng.normal(0.5, 0.015, 70)
    ax.scatter(x, y, s=160, alpha=0.5)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] == "warn"


def test_transparency_does_not_move_the_overplotting_row():
    """`choosing-a-form.md` says transparency does not clear this row, because
    the gate reads positions and sizes. The same cloud at two alphas, measured."""
    import numpy as np
    rng = np.random.default_rng(42)
    x = rng.normal(0.5, 0.015, 70)
    y = rng.normal(0.5, 0.015, 70)
    rows_at = {}
    for alpha in (1.0, 0.1):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        ax.scatter(x, y, s=160, alpha=alpha)
        rows_at[alpha] = cf.check_overplotting(fig)
        plt.close(fig)
    assert rows_at[1.0] == rows_at[0.1]
    assert rows_at[0.1][0] == "warn"


def test_overplotting_clean_on_spread_scatter():
    """Well-separated points should not trigger the overplotting WARN."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([1, 2, 3, 4, 5, 6, 7, 8], [1, 4, 2, 5, 3, 6, 8, 7], s=40)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] is True


def test_overplotting_catches_discs_that_touch_without_swallowing_centres():
    """The regression the radius arithmetic was hiding.

    A grid of marks spaced at 1.5x the drawn radius: every disc overlaps each
    neighbour by a quarter of its diameter, and the 64 of them render as one
    solid square. The old test was `nn_dist < radius_px` on a radius computed
    as `sqrt(s / pi)`, so it wanted the centres 1.13 radii apart when contact
    happens at 2, and it called this figure clean.

    Spacing is set in display pixels and mapped back through the data
    transform, so the geometry does not move if the figure size or the default
    dpi changes underneath it.
    """
    import numpy as np
    size = 400.0
    fig, ax = plt.subplots(figsize=(4, 4), dpi=100)
    ax.set_xlim(0, 400)
    ax.set_ylim(0, 400)
    radius_px = cf.scatter_diameter_pt(size) / 2.0 * fig.dpi / 72.0
    inv = ax.transData.inverted()
    origin = inv.transform((100.0, 100.0))
    step = inv.transform((100.0 + 1.5 * radius_px,
                          100.0 + 1.5 * radius_px)) - origin
    grid = np.arange(8)
    x, y = np.meshgrid(origin[0] + step[0] * grid, origin[1] + step[1] * grid)
    ax.scatter(x.ravel(), y.ravel(), s=size)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] == "warn", (
        "discs 1.5 radii apart overlap by a quarter of their diameter and "
        "render as one blob")


def test_overplotting_uses_both_radii_when_sizes_differ():
    """Contact is `d < r_i + r_j`. With one big mark and one small one, testing
    against a single radius asks the wrong question of whichever point it is
    reading, and which one that is depends on iteration order."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 4), dpi=100)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    big, small = 900.0, 25.0          # radii 15.0 and 2.5 pt
    r_big = cf.scatter_diameter_pt(big) / 2.0 * fig.dpi / 72.0
    r_small = cf.scatter_diameter_pt(small) / 2.0 * fig.dpi / 72.0
    # Sit them where the discs plainly overlap but the centres are further
    # apart than either radius alone.
    gap = 0.95 * (r_big + r_small)
    assert gap > r_big and gap > r_small
    inv = ax.transData.inverted()
    a = inv.transform((150.0, 150.0))
    b = inv.transform((150.0 + gap, 150.0))
    ax.scatter([a[0], b[0]], [a[1], b[1]], s=np.array([big, small]))
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] == "warn"


def _eclipsed_marks(figsize=(6, 4.5), dpi=200):
    """40 small marks in pairs, each pair under a disc that swallows both.

    Within a pair the two small marks are each other's nearest neighbour and
    sit 8px apart, clear of contact at radius 3. The big mark is 20px off, so
    it is nobody's nearest neighbour, and its radius is 60, so it covers both.
    Geometry is laid out in display pixels and mapped back through the data
    transform, so it does not move if the default figure size changes.
    """
    import numpy as np
    r_small, r_big, spread, offset = 3.0, 60.0, 8.0, 20.0

    def size_for(radius_px):
        return (2.0 * radius_px * 72.0 / dpi) ** 2

    fig, ax = plt.subplots(figsize=figsize, dpi=dpi)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    fig.canvas.draw()
    bb = ax.get_window_extent()
    up = np.sqrt(offset ** 2 - (spread / 2) ** 2)
    px, sizes = [], []
    for cx in np.arange(bb.x0 + 90, bb.x1 - 90, 150.0):
        for cy in np.arange(bb.y0 + 90, bb.y1 - 90, 150.0):
            px += [(cx - spread / 2, cy), (cx + spread / 2, cy), (cx, cy + up)]
            sizes += [size_for(r_small)] * 2 + [size_for(r_big)]
    data = ax.transData.inverted().transform(np.array(px))
    ax.scatter(data[:, 0], data[:, 1], s=sizes)
    return fig


def test_overplotting_catches_a_mark_eclipsed_by_a_non_nearest_neighbour():
    """Nearest is the wrong neighbour to ask about once radii vary.

    Contact is `d < r_i + r_j`, and the `j` that minimises `d` need not be the
    `j` that maximises `r_j`. Measured on this fixture: all 60 marks are in
    contact and 40 of them do not appear in the render at all, while the 1-NN
    test found 33% and the gate returned "no scatter overplotting".

    The render assertion is what makes it a defect rather than an arithmetic
    quibble: the small marks' colour is not on the page.
    """
    import numpy as np
    fig = _eclipsed_marks()
    coll = fig.axes[0].collections[0]
    xy = fig.axes[0].transData.transform(coll.get_offsets())
    rad = (cf.scatter_diameter_pt(np.asarray(coll.get_sizes(), float)) / 2.0
           * fig.dpi / 72.0)
    d = np.hypot(xy[:, 0][:, None] - xy[None, :, 0],
                 xy[:, 1][:, None] - xy[None, :, 1])
    np.fill_diagonal(d, np.inf)
    nn = d.argmin(axis=1)
    by_nn = (d[np.arange(len(xy)), nn] < rad + rad[nn]).mean()
    truth = (d < rad[:, None] + rad[None, :]).any(axis=1).mean()
    assert by_nn <= cf.OVERPLOT_THRESHOLD < truth, (
        f"the fixture stopped separating the two tests: 1-NN {by_nn:.0%}, "
        f"truth {truth:.0%}")

    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] == "warn"


def test_eclipse_is_caught_without_scipy_too(monkeypatch):
    """CI installs no scipy, so the numpy path is the one that runs there. The
    eclipse fixture has to fail on both or the gate is only fixed on a dev
    machine."""
    _without_scipy(monkeypatch)
    fig = _eclipsed_marks()
    verdict = cf.check_overplotting(fig)
    plt.close(fig)
    assert verdict[0] == "warn", verdict


def _dense_contact_fraction(xy, radius):
    """Every pair, enumerated, as the reference the two real paths are held to.

    This used to be `_contact_fraction`'s own scipy-free branch. It is a test
    fixture now because it is quadratic in memory as well as in time, which is
    what took the near-bare CI leg down on a 168000-mark figure; the shipped
    fallback walks a uniform grid instead. Keeping the enumeration here keeps
    the differential tests below pointed at brute force rather than at the
    other implementation.
    """
    import numpy as np
    d = np.hypot(xy[:, 0][:, None] - xy[None, :, 0],
                 xy[:, 1][:, None] - xy[None, :, 1])
    np.fill_diagonal(d, np.inf)
    return float((d < radius[:, None] + radius[None, :]).any(axis=1).sum()) / len(xy)


def test_contact_fraction_fast_path_agrees_with_the_exact_one():
    """The uniform-radii shortcut rests on one identity: where `r_i + r_j` is a
    constant, some mark is within it exactly when the nearest mark is. Assert it
    against the full pair enumeration rather than against the derivation, so a
    change to either path that broke the agreement shows up here."""
    import numpy as np
    cKDTree = pytest.importorskip("scipy.spatial").cKDTree
    rng = np.random.default_rng(7)
    for spread in (12.0, 30.0, 90.0):
        xy = rng.uniform(0, 400, size=(300, 2))
        radius = np.full(len(xy), spread / 2.0)
        fast = cf._contact_fraction(xy, radius, cKDTree)
        exact = _dense_contact_fraction(xy, radius)
        assert fast == pytest.approx(exact), (
            f"at radius {spread / 2}: nearest-neighbour {fast}, all-pairs "
            f"{exact}")
        assert cf._contact_fraction(xy, radius, None) == pytest.approx(exact), (
            "the scipy-free grid disagrees with the enumeration")
        # And nudging one radius off constant moves it onto the pair path
        # without moving the answer.
        radius[0] += 1e-9
        assert cf._contact_fraction(xy, radius, cKDTree) == pytest.approx(exact)


def test_contact_fraction_is_exact_across_radius_octaves():
    """Both paths group marks by radius octave and bound each group by its own
    largest radius rather than the scatter's. That bound is the whole
    correctness argument, so assert both against the full pair enumeration on
    the shapes that stress it: graded radii spanning six octaves, a single
    oversized mark among uniform ones, and zero-radius marks, which draw
    nothing and can still be contacted."""
    import numpy as np
    cKDTree = pytest.importorskip("scipy.spatial").cKDTree
    rng = np.random.default_rng(11)
    for trial in range(24):
        n = int(rng.integers(2, 250))
        xy = rng.uniform(0, 300, size=(n, 2))
        shape = trial % 4
        if shape == 0:              # graded, every octave populated
            radius = np.exp(rng.uniform(np.log(0.5), np.log(32.0), n))
        elif shape == 1:            # one mark far larger than the rest
            radius = np.full(n, 4.0)
            radius[rng.integers(0, n)] = 90.0
        elif shape == 2:            # zero-radius marks mixed in
            radius = rng.choice([0.0, 2.0, 50.0], n)
        else:                       # everything sub-pixel
            radius = rng.uniform(0.0, 2.0, n)
        exact = _dense_contact_fraction(xy, radius)
        assert cf._contact_fraction(xy, radius, cKDTree) == exact, (
            f"trial {trial}: shape {shape}, n {n}")
        assert cf._contact_fraction(xy, radius, None) == exact, (
            f"scipy-free, trial {trial}: shape {shape}, n {n}")


def test_the_scipy_free_contact_path_answers_a_cloud_it_cannot_enumerate():
    """The fallback has to be near-linear, not merely correct.

    `gallery.orbit` draws the logistic map's attractor as 168000 marks in a
    stroke-less `Line2D`, and `check_overplotting` measures it on every audit.
    The scipy-free branch answered that by enumerating every pair, which at
    this n is a 168000 x 168000 float64 matrix: 226GB. macOS maps it and the
    kernel kills the process, so the CI leg that installs matplotlib and
    nothing else came back on SIGKILL, `returncode -9`, taking two xdist
    workers with it and losing the buffered stdout that would have said why.
    Linux refuses the mapping instead, which is why only the one leg was red.

    The fixture is the real attractor rather than a uniform cloud because the
    grid's cost is a function of how the marks pile up, and this is the pile
    that has to be affordable. Asserted against scipy rather than against the
    enumeration for the reason the test exists: the enumeration does not fit.
    """
    import numpy as np
    cKDTree = pytest.importorskip("scipy.spatial").cKDTree
    rs = np.linspace(2.5, 4.0, 1400)
    keep, burn = 120, 400
    x = np.full(rs.size, 0.4)
    for _ in range(burn):
        x = rs * x * (1 - x)
    xs = np.empty((keep, rs.size))
    for k in range(keep):
        x = rs * x * (1 - x)
        xs[k] = x
    xy = np.column_stack([np.repeat(rs, keep) * 400.0, xs.T.ravel() * 400.0])
    radius = np.full(len(xy), 0.5)

    assert len(xy) * len(xy) * 8 > 200e9, (
        "this fixture no longer reproduces the allocation it was written for")
    assert (cf._contact_fraction(xy, radius, None)
            == cf._contact_fraction(xy, radius, cKDTree))


def test_contact_fraction_does_not_inflate_the_query_radius():
    """One oversized mark used to set the candidate radius for every other mark
    in the scatter. At 50000 uniform points with a single mark 13x their radius
    that enumerated 62 million candidate pairs into a 994MB array, and on a
    Gaussian cloud of 60000 it did not return at all. Grouped by octave, the
    oversized mark is a group of one. Asserted as a candidate count rather than
    as a running time, because a timing threshold measures the CI runner."""
    import numpy as np
    cKDTree = pytest.importorskip("scipy.spatial").cKDTree
    rng = np.random.default_rng(3)
    n = 20000
    xy = rng.uniform(0, 600, size=(n, 2))
    radius = np.full(n, 3.0)
    radius[0] = 40.0

    inflated = cKDTree(xy).count_neighbors(cKDTree(xy), 2.0 * radius.max())
    assert inflated > 5_000_000, (
        "this fixture no longer reproduces the blowup it was written for")

    groups = cf._radius_octaves(radius)
    assert sorted(len(g) for g in groups) == [1, n - 1]
    # A mark in group A is asked about group B out to `r_i + max(r_B)`, and
    # `r_i <= max(r_A)`, so `max(r_A) + max(r_B)` bounds every candidate the
    # grouped path can look at. The oversized mark widens only the two pairings
    # its own one-point group takes part in.
    trees = {id(g): cKDTree(xy[g]) for g in groups}
    bounded = sum(
        trees[id(a)].count_neighbors(trees[id(b)],
                                     radius[a].max() + radius[b].max())
        for a in groups for b in groups)
    assert bounded < inflated / 50, (inflated, bounded)


# --- overplotting boundary conditions ---------------------------------------

def test_overplotting_threshold_is_strict_greater_than():
    """Exactly 50% overlapping points should pass (frac > 0.5, not >=)."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([0, 0, 50, -50], [0, 0.01, 50, -50], s=100)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] is True


def test_overplotting_single_point_is_skipped():
    """Fewer than 2 offsets: no pairwise distance to compute."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([0.5], [0.5], s=200)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] is True


def test_overplotting_all_points_overlap():
    """Every point on top of every other: fraction should be 1.0."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([0.5] * 10, [0.5] * 10, s=100)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] == "warn"


def test_overplotting_two_points_overlap():
    """2 of 3 overlapping = 0.67 > 0.5, should warn."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([0, 0, 100], [0, 0, 100], s=100)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] == "warn"


def test_overplotting_empty_sizes_is_skipped():
    """A PathCollection with no sizes should be skipped (len(sizes) == 0)."""
    from matplotlib.collections import PathCollection
    from matplotlib.path import Path
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    coll = PathCollection(
        [Path([(0, 0), (1, 1)])],
        sizes=np.array([]),
        offsets=np.column_stack([[1, 2, 3], [1, 2, 3]]),
        offset_transform=ax.transData)
    ax.add_collection(coll)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] is True


# --- overplotting reads a cloud spelled as plot markers ----------------------

def _dense_cloud(n=400, seed=0):
    import numpy as np
    rng = np.random.default_rng(seed)
    return rng.normal(size=n), rng.normal(size=n)


def test_overplotting_reads_a_cloud_drawn_with_plot_markers():
    """`ax.plot(x, y, "o")` is a scatter spelled differently, and for seven
    releases this row could not see it: a marker-only Line2D has no offsets."""
    x, y = _dense_cloud()
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot(x, y, "o", ms=4)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] == "warn"


def test_the_two_spellings_of_one_cloud_report_the_same_number():
    """`plot(ms=4)` and `scatter(s=16)` draw the same 4pt disc, so the row has
    to answer identically.

    Under bare matplotlib defaults they really do draw the same mark, stroke
    included: `lines.markeredgewidth` and `patch.linewidth` are both 1.0 and
    both spellings render 5.16pt of ink. The agreement is measured, not bought
    by leaving the stroke off both sides."""
    x, y = _dense_cloud()
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot(x, y, "o", ms=4)
    from_plot = cf.check_overplotting(fig)[1]
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter(x, y, s=16)
    from_scatter = cf.check_overplotting(fig)[1]
    plt.close(fig)

    assert (from_plot.replace("line0", "MARKS")
            == from_scatter.replace("col0", "MARKS")), (from_plot, from_scatter)


@pytest.mark.parametrize("marker", [".", "|", "D", "s"])
def test_the_two_spellings_agree_for_every_marker_shape(marker):
    """`scatter` scales its marker path by `sqrt(s)`, so `"."` is half as wide
    as `"o"` and `"|"` is as wide as its stroke. Read as `sqrt(s)` discs, a
    `"."` cloud at `s=36` warned 72% merging where `plot(".", ms=6)` of the
    same points passed."""
    import numpy as np
    rng = np.random.default_rng(0)
    x, y = rng.random(400), rng.random(400)
    rows = []
    for spell in ("scatter", "plot"):
        fig, ax = plt.subplots(figsize=(4, 3))
        if spell == "scatter":
            ax.scatter(x, y, s=36, marker=marker, lw=0)
        else:
            ax.plot(x, y, marker, ms=6, mew=0)
        status, detail = cf.check_overplotting(fig)
        rows.append((status, detail.replace("col0", "M").replace("line0", "M")))
        plt.close(fig)
    assert rows[0] == rows[1], rows


# --- the edge stroked around a mark is ink

def test_the_marker_stroke_widens_the_drawn_mark():
    """A stroke is centred on the outline, so it puts half its width outside
    on each side and the bounding box grows by one full `markeredgewidth`.
    Rendered at 600 dpi, `"o"` at ms 5 measures 6.12pt against a 5pt path."""
    fig, ax = plt.subplots()
    line, = ax.plot([0.0], [0.0], marker="o", ms=5, mew=1.0, ls="none",
                    mec="#333333")
    w, h = cf.marker_extent_pt(line, 150.0)
    plt.close(fig)
    assert (round(w, 6), round(h, 6)) == (6.0, 6.0)


def test_a_bar_marker_gains_the_stroke_across_and_not_along():
    """Marker strokes are butt-capped, so a segment does not grow past its own
    ends. Ink minus path at 600 dpi is +1.20 across and +0.04 along at mew 1,
    and +2.04 against +0.16 at mew 2: the stroke widens an axis exactly when
    the path has extent in the other one."""
    fig, ax = plt.subplots()
    line, = ax.plot([0.0], [0.0], marker="|", ms=5, mew=2.0, ls="none",
                    mec="#333333")
    w, h = cf.marker_extent_pt(line, 150.0)
    plt.close(fig)
    assert (round(w, 6), round(h, 6)) == (2.0, 5.0)


def _inked_box_pt(spell, marker, stroke, size=6.0, dpi=1200):
    """The box of one unsnapped mark's ink, in points, off the render."""
    import numpy as np
    fig = plt.figure(figsize=(0.4, 0.4), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.axis("off")
    ax.set(xlim=(-1, 1), ylim=(-1, 1))
    if spell == "plot":
        mark, = ax.plot([0], [0], marker=marker, ms=size, mew=stroke,
                        ls="none", mfc="k", mec="k")
    else:
        mark = ax.scatter([0], [0], s=size ** 2, marker=marker, lw=stroke,
                          color="k")
    mark.set_snap(False)
    fig.canvas.draw()
    ink = np.asarray(fig.canvas.buffer_rgba())[..., 0] < 255
    if spell == "plot":
        said = cf.marker_extent_pt(mark, dpi)
    else:
        said = tuple(cf._scatter_box_pt(mark, mark.get_paths()[0],
                                        np.array([size]))[0])
    plt.close(fig)
    drawn = [(np.ptp(np.flatnonzero(ink.any(axis=a))) + 1) * 72 / dpi
             for a in (0, 1)]
    return said, drawn


@pytest.mark.parametrize("stroke", [1.0, 2.0])
@pytest.mark.parametrize("marker", ["o", "s", "^", "v", "<", ">", "D", "d", "*",
                                    "p", "h", "8", "P", "X", "+", "x", "|",
                                    "_", "1", "."])
@pytest.mark.parametrize("spell", ["plot", "scatter"])
def test_a_stroked_mark_is_as_large_as_the_render_draws_it(spell, marker,
                                                           stroke):
    """One stroke width was added to every shape. At 1pt that was 0.6pt short
    on `"^"`, whose mitred corners reach further, and 0.9pt over on `"+"`,
    whose butt caps do not. Any inked pixel counts, so three pixels of slack."""
    said, drawn = _inked_box_pt(spell, marker, stroke)
    assert said == pytest.approx(drawn, abs=3 * 72 / 1200)


@pytest.mark.parametrize("ratio", [3.8, 4.2])
def test_a_spike_past_the_miter_limit_is_drawn_as_a_bevel(ratio):
    """Agg draws a miter up to 4 half-widths long and bevels a longer one.
    `ratio` is the miter's length in half-widths, set by the spike's angle."""
    import numpy as np
    from matplotlib.markers import MarkerStyle
    from matplotlib.path import Path
    half_angle = np.arcsin(1 / ratio)
    x = np.tan(half_angle)
    spike = Path([(-x, -0.5), (0, 0.5), (x, -0.5), (-x, -0.5)], closed=True)
    said, drawn = _inked_box_pt(
        "plot", MarkerStyle(spike, joinstyle="miter"), 1.0)
    assert said == pytest.approx(drawn, abs=3 * 72 / 1200)


def test_an_edge_that_is_not_drawn_widens_nothing():
    """`figure.mplstyle` ships `lines.markeredgewidth: 0.0`, and a width of
    zero or a transparent edge colour is the artist declining to stroke."""
    fig, ax = plt.subplots()
    unstroked, = ax.plot([0.0], [0.0], marker="o", ms=5, mew=0.0, ls="none")
    colourless, = ax.plot([1.0], [1.0], marker="o", ms=5, mew=2.0, ls="none",
                          mec="none")
    assert cf.marker_stroke_pt(unstroked) == 0.0
    assert cf.marker_stroke_pt(colourless) == 0.0
    assert cf.marker_extent_pt(colourless, 150.0) == (5.0, 5.0)
    plt.close(fig)


def test_a_scatter_spelled_edgecolors_none_is_not_widened_by_its_linewidth():
    """The false positive the naive version of this change would have shipped.
    `edgecolors="none"` leaves `get_edgecolors()` an empty array while
    `get_linewidths()` still reports the `patch.linewidth` default, so a width
    read on its own widens the mark by a stroke that is never laid down. This
    is how `gallery-parity` is spelled."""
    import numpy as np
    fig, ax = plt.subplots()
    coll = ax.scatter([0.0, 1.0], [0.0, 1.0], s=18.0, edgecolors="none")
    plt.close(fig)
    assert len(coll.get_edgecolors()) == 0
    assert float(np.max(coll.get_linewidths())) > 0.0
    assert cf.collection_stroke_pt(coll) == 0.0


def test_a_scatter_that_does_stroke_its_edge_is_widened_by_it():
    """The other half: an edge that is drawn is ink, and two marks whose
    strokes meet have met."""
    fig, ax = plt.subplots()
    coll = ax.scatter([0.0, 1.0], [0.0, 1.0], s=18.0, facecolor="#4477aa",
                      edgecolors="#333333", linewidths=0.7)
    plt.close(fig)
    assert cf.collection_stroke_pt(coll) == pytest.approx(0.7)


def test_counting_the_stroke_does_not_fire_on_a_parity_style_scatter():
    """The corpus figure the question reaches. Taking its reported 0.70pt as
    drawn carries it past `OVERPLOT_THRESHOLD`; reading whether the edge is
    drawn at all leaves it where the render puts it."""
    import numpy as np
    rng = np.random.default_rng(19)
    observed = rng.uniform(0.6, 9.2, 84)
    predicted = observed + rng.normal(0.0, 0.55, observed.size) + 0.1
    fig, ax = plt.subplots(figsize=(3.8, 3.6), constrained_layout=True)
    ax.set_xlim(0.0, 10.0)
    ax.set_ylim(0.0, 10.0)
    ax.set_aspect("equal")
    ax.scatter(observed, predicted, s=18.0, edgecolors="none")
    verdict, detail = cf.check_overplotting(fig)
    plt.close(fig)
    assert verdict is True, detail


def test_overplotting_leaves_a_marked_line_alone():
    """Marks strung on a visible line are stops on a path, not a cloud. The
    path carries an ordering that touching marks would otherwise lose."""
    x, y = _dense_cloud()
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot(x, y, "o-", ms=4)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] is True


def test_the_pixel_marker_is_not_measured_at_its_markersize():
    """`marker=","` is the one marker matplotlib does not scale: `lines.py`
    skips the scale for it, so the mark is one device pixel however large
    `markersize` is. Reading the property instead of the drawn path put
    `gallery-orbit` at a radius seventeen times its own and reported 100%.

    Two marks a full markersize apart therefore do not touch, and a row that
    took `markersize` for the diameter would say they do.
    """
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot([0.0, 0.0], [0.0, 0.02], linestyle="none", marker=",", ms=20)
    ax.set_ylim(-1, 1)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] is True


def test_the_pixel_markers_size_comes_from_the_dpi_not_the_property():
    """One device pixel is a length only once a resolution is fixed, which is
    what `MEASURE_DPI` is for."""
    fig, ax = plt.subplots(figsize=(4, 3))
    (line,) = ax.plot([0.0], [0.0], linestyle="none", marker=",", ms=20)
    width, height = cf.marker_extent_pt(line, 144.0)
    plt.close(fig)
    assert width == height == pytest.approx(0.5)


def test_a_bar_marker_is_not_read_as_a_disc_of_its_long_axis():
    """`"|"` has zero extent across the stroke, so what it draws across it is
    `markeredgewidth`. Nineteen censoring ticks spread along a survival curve
    are not nineteen five-point discs, and `gallery-survival` was reported at
    63% and 83% while they were read that way."""
    fig, ax = plt.subplots(figsize=(4, 3))
    (line,) = ax.plot([0.0], [0.0], linestyle="none", marker="|",
                      markersize=5, markeredgewidth=1.0)
    width, height = cf.marker_extent_pt(line, cf.MEASURE_DPI)
    plt.close(fig)
    assert (width, height) == (1.0, 5.0)


def test_the_point_marker_draws_at_half_the_size_it_is_given():
    """`"."` carries a `scale(0.5)` in its own transform. Measured against the
    render, `"." at ms=6` and `"o" at ms=3` each lay down 101 pixels."""
    fig, ax = plt.subplots(figsize=(4, 3))
    (dot,) = ax.plot([0.0], [0.0], linestyle="none", marker=".", ms=6)
    (disc,) = ax.plot([0.0], [0.0], linestyle="none", marker="o", ms=3)
    dpi = cf.MEASURE_DPI
    assert cf.marker_extent_pt(dot, dpi) == cf.marker_extent_pt(disc, dpi)
    plt.close(fig)


# --- multi-panel attribution ------------------------------------------------

def test_label_attribution_is_scoped_per_panel():
    """Labels in one panel must not be judged against curves in another panel.
    Panel A has two close curves; panel B has a label naming B's own curve
    that sits nearer A's curve in absolute space. That must not fail."""
    fig, (a, b) = plt.subplots(1, 2, figsize=(8, 4), constrained_layout=True)
    a.plot([0, 5, 10], [0, 2, 0], color=OKABE[0], label="Alpha")
    a.plot([0, 5, 10], [0, 3, 0], color=OKABE[1], label="Beta")
    b.plot([0, 5, 10], [10, 10, 10], color=OKABE[2], label="Gamma")
    b.annotate("Gamma", (5, 10), ha="center", va="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is True


def test_label_attribution_in_one_panel_does_not_break_another():
    """A misattached label in panel A must not stop panel B from being
    checked. Both panels have two curves; panel A's label is misattached
    and should fail, panel B's label is correct."""
    fig, (a, b) = plt.subplots(1, 2, figsize=(8, 4), constrained_layout=True)
    a.plot([0, 5, 10], [0, 2, 0], color=OKABE[0], label="Alpha")
    a.plot([0, 5, 10], [0, 3, 0], color=OKABE[1], label="Beta")
    a.annotate("Alpha", (5, 2.8), ha="center", va="center")
    b.plot([0, 5, 10], [10, 10, 10], color=OKABE[2], label="Gamma")
    b.plot([0, 5, 10], [8, 8, 8], color=OKABE[3], label="Delta")
    b.annotate("Gamma", (5, 10), ha="center", va="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is False


# --- _legend_text_ids -------------------------------------------------------

def test_legend_text_ids_returns_only_legend_texts():
    """Direct unit test for _legend_text_ids: only legend text IDs, not
    axis label IDs."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], label="Signal")
    ax.set_xlabel("Time")
    ax.legend()
    ids = cf._legend_text_ids(fig)
    plt.close(fig)
    assert isinstance(ids, set)
    ax_label_ids = {id(t) for t in ax.get_xticklabels() + ax.get_yticklabels()}
    assert not ids & ax_label_ids, "legend texts should not include tick labels"
    assert len(ids) >= 1, "should contain at least one legend text"


def test_legend_text_ids_handles_figure_level_legend():
    """fig.legend() creates a figure-level legend; _legend_text_ids must
    include its texts."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], label="Signal")
    ax.plot([1, 0], [0, 1], label="Noise")
    fig.legend()
    ids = cf._legend_text_ids(fig)
    plt.close(fig)
    assert len(ids) >= 2, "figure-level legend should have 2+ entries"


def _panel_with_a_kept_legend(second=True):
    """Two labelled curves keyed by a legend that `ax.get_legend()` does not
    return: a later legend replaced it, or it was only ever added as an artist.
    """
    from matplotlib.legend import Legend
    fig, ax = plt.subplots(figsize=(4, 3))
    lines = [ax.plot([0, 1], [y, y], label=name, color=color)[0]
             for y, name, color in ((0.1, "one", "#56B4E9"),
                                    (0.2, "two", "#0072B2"))]
    ax.set_ylim(0, 1)
    kept = Legend(ax, lines, ["one", "two"], loc="upper left")
    ax.add_artist(kept)
    if second:
        ax.legend(handles=[plt.Line2D([], [], color="0.4", label="mass")],
                  loc="upper right")
    return fig, ax, kept


def test_a_legend_kept_beside_a_second_one_is_not_read_as_direct_labels():
    """`ax.add_artist(ax.legend(...))` is matplotlib's way to draw two legends.
    The first one's entries failed the row as labels far from their curves."""
    fig, _ax, kept = _panel_with_a_kept_legend()
    r, _canvas = cf._renderer(fig)
    status, detail = cf.check_label_attribution(fig, r)
    ids = cf._legend_text_ids(fig)
    plt.close(fig)
    assert status is True, detail
    assert {id(t) for t in kept.get_texts()} <= ids and len(ids) == 3


def test_a_legend_only_added_as_an_artist_is_a_legend_to_every_reader():
    fig, ax, _kept = _panel_with_a_kept_legend(second=False)
    assert ax.get_legend() is None
    _status, identity = cf.check_identity_channel(fig)
    artists = cf._data_artists_by_axes(fig)
    all_pairs = cf._axes_all_pairs(ax, artists[ax])
    faint = cf._faint_unnamed(fig, artists)
    plt.close(fig)
    assert "legend present" in identity
    assert all_pairs
    assert any("#56b4e9" in item.lower() for item in faint), faint


def test_legend_text_ids_empty_when_no_legend():
    """No legends on the figure means an empty set."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], label="Signal")
    ids = cf._legend_text_ids(fig)
    plt.close(fig)
    assert ids == set()


# --- text readability -------------------------------------------------------

def test_readability_catches_a_label_printed_on_its_own_curve():
    """The defect that motivated the check: a direct label sitting on the line
    it names. Attribution is perfect — it is nearest its own curve by a mile —
    and the curve runs straight through the letterforms."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    x = np.linspace(0, 10, 400)
    y = np.exp(-0.2 * x)
    ax.plot(x, y, color=OKABE[0], lw=1.6)
    at = 200
    ax.annotate("Baseline", (x[at], y[at]), ha="center", va="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Text readability"] is False
    assert gates(rows)["Label attribution"] is True


def test_halo_reads_withstroke():
    """`_halo` reads `Stroke._gc`, a matplotlib internal with no public
    accessor, and returns `(None, 0.0)` when it cannot find it.

    That fallback is the dangerous shape: a rename upstream would not raise,
    it would silently mean 'this label wears no casing', and every cased label
    in every figure would then be judged against the raw backdrop the casing
    exists to survive. Correct work would start failing and nothing would say
    why. Asserting the read directly turns a matplotlib upgrade that moves the
    attribute into a red suite here instead.
    """
    from matplotlib import patheffects as pe
    fig, ax = plt.subplots()
    t = ax.text(0.5, 0.5, "cased",
                path_effects=[pe.withStroke(linewidth=3.0, foreground="white")])
    color, width = cf._halo(t)
    plt.close(fig)
    assert color == "white", "the casing color did not come back off the artist"
    assert width == 3.0


def test_halo_is_none_without_a_stroke_effect():
    fig, ax = plt.subplots()
    t = ax.text(0.5, 0.5, "bare")
    assert cf._halo(t) == (None, 0.0)
    plt.close(fig)


def test_casing_does_not_launder_a_label_sitting_on_a_curve():
    """A white halo makes the finished render look clean by punching a gap
    through the data. Measuring the backdrop instead of the render is what
    stops the casing from hiding the collision it caused."""
    import numpy as np
    from matplotlib import patheffects as pe
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    x = np.linspace(0, 10, 400)
    y = np.exp(-0.2 * x)
    ax.plot(x, y, color=OKABE[0], lw=1.6)
    ax.annotate("Baseline", (x[200], y[200]), ha="center", va="center",
                path_effects=[pe.withStroke(linewidth=3.0, foreground="white")])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Text readability"] is False


def test_readability_passes_a_label_on_clear_ground():
    """Same figure, label moved off the line. Gridlines still pass behind it."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    x = np.linspace(0, 10, 400)
    y = np.exp(-0.2 * x)
    ax.plot(x, y, color=OKABE[0], lw=1.6)
    ax.annotate("Baseline", (x[200], y[200] + 0.35), ha="left", va="bottom")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Text readability"] is True


def test_readability_does_not_fire_on_a_gridline_behind_a_label():
    """Casing exists so a gridline can pass behind a label. Furniture is read
    off the figure's own gridlines, so a project that changed the grid color
    does not get every label failed."""
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    ax.grid(True, color="#c9c9c9", linewidth=1.2)
    ax.plot([0, 1], [0, 1], color=OKABE[0])
    ax.text(0.5, 0.2, "Annotation on the grid", ha="center", va="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Text readability"] is True


def test_readability_catches_faint_text_on_the_page():
    """WCAG's text threshold, not the 3:1 a mark gets: a glyph stem is thinner
    than a mark, so text that clears the mark gate can still be unreadable."""
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=OKABE[0])
    ax.text(0.5, 0.5, "Barely there", color="#aaaaaa", ha="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Text readability"] is False


def _rotated_labels(rotation, places, figsize=(5, 4)):
    fig, ax = plt.subplots(figsize=figsize, dpi=100)
    ax.set_axis_off()
    for text, x, y in places:
        ax.text(x, y, text, rotation=rotation, transform=ax.transAxes,
                fontsize=11)
    return fig


def test_oriented_box_round_trips_the_extent_matplotlib_reports():
    """`_corners` reconstructs the oriented box from the rotated AABB and the
    unrotated extent. The reconstruction is only sound if the AABB of the
    corners comes back as the AABB matplotlib gave, so assert that across a
    spread of angles rather than trusting the derivation.

    The second assertion is the point of the exercise: the oriented box holds
    the same area at every angle, because it is the same string, while the
    axis-aligned one reaches 5x that at 45 degrees.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 4), dpi=100)
    ax.set_axis_off()
    r, _ = cf._renderer(fig)
    areas = {}
    for rotation in (0, 15, 30, 45, 60, 90, 120, -37):
        t = ax.text(0.4, 0.4, "ascending label", rotation=rotation,
                    transform=ax.transAxes, fontsize=11)
        bb = t.get_window_extent(renderer=r)
        box = cf._corners(t, bb, r)
        span = box.max(axis=0) - box.min(axis=0)
        assert span[0] == pytest.approx(bb.width, abs=0.5)
        assert span[1] == pytest.approx(bb.height, abs=0.5)
        edge_a, edge_b = box[1] - box[0], box[3] - box[0]
        areas[rotation] = float(np.hypot(*edge_a) * np.hypot(*edge_b))
        t.remove()
    plt.close(fig)
    upright = areas[0]
    for rotation, area in areas.items():
        assert area == pytest.approx(upright, rel=0.02), (
            f"the same string at {rotation} degrees came back as a box of "
            f"{area:.0f} against {upright:.0f} upright")


def test_collisions_do_not_fire_on_separated_oblique_labels():
    """Two parallel 45-degree labels with clear page between them. Their
    axis-aligned boxes overlap heavily and their ink does not touch, which is
    the false positive the oriented box exists to remove."""
    import numpy as np
    places = [("ascending label", 0.05, 0.05), ("parallel label", 0.05, 0.28)]

    def ink(one):
        fig = _rotated_labels(45, [one])
        fig.canvas.draw()
        mask = np.asarray(fig.canvas.buffer_rgba())[..., :3].sum(axis=2) < 700
        plt.close(fig)
        return mask

    assert not (ink(places[0]) & ink(places[1])).any(), (
        "the fixture stopped being a false positive: the glyphs now touch")

    fig = _rotated_labels(45, places)
    r, _ = cf._renderer(fig)
    ok, detail = cf.check_collisions(fig, r)
    plt.close(fig)
    assert ok is True, detail


def test_collisions_still_fire_on_oblique_labels_that_do_overlap():
    """The other half. Removing a false positive by never firing is not a fix,
    so the same two labels moved on top of each other still collide."""
    fig = _rotated_labels(45, [("ascending label", 0.30, 0.30),
                               ("parallel label", 0.33, 0.27)])
    r, _ = cf._renderer(fig)
    ok, _detail = cf.check_collisions(fig, r)
    plt.close(fig)
    assert ok is False


def test_clipping_is_unaffected_by_rotation():
    """Why `check_clipping` was left on the axis-aligned box.

    An AABB is the bounding box of the oriented box's own corners, so every
    extreme it reports is attained by a real corner of the label and a min/max
    test against the canvas gives the same answer on either shape. Asserted so
    the next reader does not 'fix' this gate the way the collision gate needed
    fixing, and so a change to `_corners` that broke the identity is caught.
    """
    fig = _rotated_labels(45, [("ascending label", 0.62, 0.62)])
    r, _ = cf._renderer(fig)
    for t, bb in cf._texts(fig, r):
        box = cf._corners(t, bb, r)
        assert box[:, 0].min() == pytest.approx(bb.x0, abs=0.5)
        assert box[:, 0].max() == pytest.approx(bb.x1, abs=0.5)
        assert box[:, 1].min() == pytest.approx(bb.y0, abs=0.5)
        assert box[:, 1].max() == pytest.approx(bb.y1, abs=0.5)
    plt.close(fig)


def _oblique_label_with_strokes(offsets):
    """A 45-degree label with strokes laid parallel to it, `offsets` pixels off
    perpendicular. Positive offsets put them in the empty upper-left triangle of
    the label's axis-aligned box; offsets near zero run them through the glyphs.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3), dpi=200)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.set_xticks([])
    ax.set_yticks([])
    t = ax.text(5, 5, "annotation text", rotation=45, ha="center", va="center",
                fontsize=11, color="#000000")
    r, _ = cf._renderer(fig)
    bb = t.get_window_extent(renderer=r)
    inv = ax.transData.inverted()
    centre = np.array([(bb.x0 + bb.x1) / 2.0, (bb.y0 + bb.y1) / 2.0])
    along = np.array([1.0, 1.0]) / np.sqrt(2.0)
    perp = np.array([-1.0, 1.0]) / np.sqrt(2.0)
    for off in offsets:
        mid = centre + off * perp
        half = bb.width / np.sqrt(2.0) - abs(off) - 4
        seg = inv.transform(np.array([mid - half * along, mid + half * along]))
        ax.plot(seg[:, 0], seg[:, 1], color=OKABE[1], lw=2.0,
                solid_capstyle="butt")
    return fig


def test_readability_does_not_sample_the_page_beside_an_oblique_label():
    """The clutter fraction was measured over the axis-aligned block, which for
    an oblique label is mostly page the label does not sit on.

    Measured on this fixture: a 191.5 x 191.5 block, 36669 pixels, around an
    oriented box of 239.5 x 31.3, 7505. Six strokes laid in the empty upper-left
    triangle, none of them touching a glyph, came back as 'data ink over 14% of
    its box'. The first assertion is what makes that a false positive rather
    than a threshold argument: the mask the gate now measures over contains none
    of the stroke ink.
    """
    import numpy as np
    from matplotlib.colors import to_rgb
    fig = _oblique_label_with_strokes((34, 44, 54, 64, 74, 84))
    r, canvas = cf._renderer(fig)
    backdrop = np.asarray(canvas.buffer_rgba())[..., :3]
    H, W = backdrop.shape[:2]
    (t, bb), = [(t, bb) for t, bb in cf._texts(fig, r)]
    xa, xb = max(int(bb.x0) - 1, 0), min(int(bb.x1) + 2, W)
    ya, yb = max(int(bb.y0) - 1, 0), min(int(bb.y1) + 2, H)
    block = backdrop[H - yb:H - ya, xa:xb]
    mask = cf._oriented_mask(cf._corners(t, bb, r), xa, yb, block.shape[:2])
    stroke = (np.abs(block.astype(int)
                     - np.array(to_rgb(OKABE[1])) * 255).sum(axis=2) < 30)
    assert stroke.any(), "the fixture drew no strokes to be a false alarm about"
    assert not (stroke & mask).any(), (
        "the fixture stopped being a false positive: the strokes now cross the "
        "label's oriented box")

    ok, detail = cf.check_text_readability(fig, r, canvas)
    plt.close(fig)
    assert ok is True, detail


def test_readability_still_catches_ink_crossing_an_oblique_label():
    """The other half. Removing a false positive by never firing is not a fix,
    so the same strokes moved onto the glyphs still fail."""
    fig = _oblique_label_with_strokes((-12, -6, 0, 6, 12))
    r, canvas = cf._renderer(fig)
    ok, _detail = cf.check_text_readability(fig, r, canvas)
    plt.close(fig)
    assert ok is False


def test_oriented_mask_covers_the_box_and_nothing_else():
    """The mask is the oriented box rasterised, so its pixel count has to be
    that box's area, and every pixel it selects has to be inside the corners.

    Asserted against `_corners` rather than against a stored number: the two
    have to stay the same rectangle, and a mask that quietly drifted a few
    degrees off would still look plausible by area alone.
    """
    import numpy as np
    fig = _rotated_labels(37, [("ascending label", 0.35, 0.35)])
    r, _ = cf._renderer(fig)
    (t, bb), = cf._texts(fig, r)
    box = cf._corners(t, bb, r)
    xa, yb = int(bb.x0) - 1, int(bb.y1) + 2
    shape = (yb - (int(bb.y0) - 1), (int(bb.x1) + 2) - xa)
    mask = cf._oriented_mask(box, xa, yb, shape)
    plt.close(fig)

    edge_a, edge_b = box[1] - box[0], box[3] - box[0]
    area = float(np.hypot(*edge_a) * np.hypot(*edge_b))
    assert int(mask.sum()) == pytest.approx(area, rel=0.02)

    ys, xs = np.nonzero(mask)
    pts = np.column_stack([xa + xs + 0.5, yb - ys - 0.5]) - box[0]
    for edge in (edge_a, edge_b):
        proj = pts @ edge
        assert proj.min() >= 0 and proj.max() <= float(edge @ edge)


def test_oriented_mask_is_the_whole_block_for_an_upright_box():
    """An upright label keeps the numbers it was measured on. `_corners` hands
    back the axis-aligned box there, and a mask built from it selects the block
    entire, so the caller's shortcut of passing None costs nothing."""
    import numpy as np
    box = np.array([(10.0, 20.0), (70.0, 20.0), (70.0, 44.0), (10.0, 44.0)])
    mask = cf._oriented_mask(box, 10, 44, (24, 60))
    assert mask.all()


def test_separating_axis_agrees_with_the_old_test_on_upright_boxes():
    """`_overlap` used to be a min/max comparison of two axis-aligned boxes.
    SAT has to give that same answer wherever both boxes are upright, or this
    change moved verdicts on every figure that draws no rotated text."""
    import numpy as np

    def box(x0, y0, x1, y1):
        return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=float)

    def aabb_overlap(a, b):
        dx = min(a[2][0], b[2][0]) - max(a[0][0], b[0][0])
        dy = min(a[2][1], b[2][1]) - max(a[0][1], b[0][1])
        return dx > 0 and dy > 0

    cases = [
        ((0, 0, 10, 10), (5, 5, 15, 15)),        # corner overlap
        ((0, 0, 10, 10), (10, 0, 20, 10)),       # edge to edge, touching
        ((0, 0, 10, 10), (11, 0, 20, 10)),       # clear
        ((0, 0, 10, 10), (2, 2, 4, 4)),          # contained
        ((0, 0, 10, 10), (0, 0, 10, 10)),        # identical
        ((0, 0, 10, 2), (0, 1, 10, 3)),          # thin, overlapping
        ((0, 0, 10, 2), (0, 2, 10, 4)),          # thin, touching
    ]
    for first, second in cases:
        a, b = box(*first), box(*second)
        assert cf._overlap(a, b) == bool(aabb_overlap(a, b)), (first, second)


def test_contrast_field_agrees_with_the_scalar_helper():
    """`_contrast_field_255` is the vectorisation of `_contrast_255`, not a
    second definition of WCAG contrast. Walk a spread of colours through both
    and they cannot drift apart without this going red."""
    import numpy as np
    swatches = np.array([
        [0, 0, 0], [255, 255, 255], [128, 128, 128], [10, 10, 10],
        [253, 231, 37], [68, 1, 84], [33, 145, 140], [0, 114, 178],
        [1, 2, 3], [254, 0, 128],
    ], dtype=float)
    for fg in ([255, 255, 255], [0, 0, 0], [230, 159, 0]):
        field = cf._contrast_field_255(fg, swatches)
        for row, got in zip(swatches, field):
            assert got == pytest.approx(cf._contrast_255(fg, row), rel=1e-12)


def test_worst_backdrop_reads_a_smooth_field_not_its_mean():
    """The regression the `pix // 8` binning was hiding.

    A viridis ramp under a label's box splits into dozens of 8-cubes, none of
    them covering `TEXT_BACKDROP_MIN_SHARE` of it, so the old code fell through
    to the mean of the whole box -- the summary its own docstring rules out,
    returned by the branch written to avoid it. Measured there: 76 bins, a 3.5%
    mode, and a verdict identical to the mean against a true worst pixel of
    1.34:1.

    Asserted as a bound rather than a fixed number: the point is that the
    verdict tracks the dark tenth of the box and not its average, and pinning
    the exact ratio would make this a test of viridis's sample values.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3), dpi=200)
    Z = np.linspace(0, 1, 200)[None, :].repeat(200, 0)
    ax.imshow(Z, cmap="viridis", aspect="auto")
    r, canvas = cf._renderer(fig)
    block = np.asarray(canvas.buffer_rgba())[..., :3][100:130, 100:700]
    plt.close(fig)

    fg = np.array([255.0, 255.0, 255.0])
    _, ratio = cf._worst_backdrop(block, fg, cf.TEXT_BACKDROP_MIN_SHARE)

    pix = block.reshape(-1, 3).astype(float)
    per_pixel = cf._contrast_field_255(fg, pix)
    mean_of_box = cf._contrast_255(fg, pix.mean(axis=0))

    assert ratio < mean_of_box / 2, (
        f"the box mean reads {mean_of_box:.2f}:1 and the verdict came back "
        f"{ratio:.2f}:1, which is the mean again rather than the dark tenth")
    assert per_pixel.min() <= ratio <= float(np.percentile(per_pixel, 15))

    # And the colour reported alongside it is a pixel that is really there.
    color, _ = cf._worst_backdrop(block, fg, cf.TEXT_BACKDROP_MIN_SHARE)
    assert (pix == color).all(axis=1).any()


def test_worst_backdrop_still_reads_a_flat_fill_as_itself():
    """The case the binning got right has to keep working: a box entirely on
    one colour reports that colour's contrast, with no quantile artefact."""
    import numpy as np
    block = np.full((30, 60, 3), 0x00, dtype=np.int16)
    block[..., 1] = 0x72
    block[..., 2] = 0xB2                                    # solid #0072b2
    fg = np.array([255.0, 255.0, 255.0])
    color, ratio = cf._worst_backdrop(block, fg, cf.TEXT_BACKDROP_MIN_SHARE)
    assert list(color) == [0x00, 0x72, 0xB2]
    assert ratio == pytest.approx(cf._contrast_255(fg, (0x00, 0x72, 0xB2)))


def test_uniform_fill_under_a_label_is_a_background_not_clutter():
    """A label on a heatmap cell has the cell as its surface. Only the contrast
    clause governs there, which is the correct division: a flat fill is a
    background, a curve is not."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.set_facecolor("#0072b2")
    ax.plot([0, 1], [0, 1], color="white")
    ax.text(0.5, 0.2, "On the fill", color="white", ha="center", va="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Text readability"] is True


def _annotated_heatmap(grid=False, crossing=False):
    """A labelled 5x5 heatmap, optionally with major gridlines through the cell
    centres, optionally with a curve drawn across the middle row.

    Dark cells and white labels, with a mid-grey grid, so every string clears
    the contrast floor and the clutter clause is the only one these tests are
    reading. That matters: on a *white*-gridded heatmap the contrast clause
    fires on its own and correctly, because white text lying on a white rule is
    1.0:1 and unreadable at that spot."""
    import numpy as np
    rng = np.random.default_rng(1)
    d = rng.uniform(0.75, 0.98, (5, 5))
    fig, ax = plt.subplots(figsize=(4, 3.4), constrained_layout=True)
    ax.imshow(d, cmap="Blues", vmin=0.0, vmax=1.0)
    if grid:
        ax.grid(True, color="#666666", lw=1.0)
    if crossing:
        ax.plot([-0.5, 4.5], [2, 2], color="#D55E00", lw=2.5)
    for i in range(5):
        for j in range(5):
            ax.text(j, i, f"{d[i, j]:.2f}", ha="center", va="center",
                    color="white", fontsize=7)
    return fig


def _clutter_without_the_ground_anchor(block, furniture, tol, mask=None):
    """`_foreign_ink` as it stood before the ground was made an anchor, so a
    test can show the artefact was really there rather than assert it was."""
    import numpy as np
    field = block.astype(float)
    local = cf._box_blur(field, cf.TEXT_EDGE_WINDOW)
    edge = np.linalg.norm(field - local, axis=2) > cf.TEXT_EDGE_TOL
    if mask is not None:
        edge = edge & mask
        area = int(mask.sum())
    else:
        area = edge.size
    if area == 0 or not edge.any():
        return 0.0
    pix = field[edge].reshape(-1, 3)
    return float(edge.sum() - cf._near_any(pix, furniture, tol).sum()) / area


def _worst_clutter(fig, measure=None):
    """The largest clutter fraction over the figure's labels, off the backdrop
    the row itself measures. `measure` defaults to the shipped `_foreign_ink`."""
    import numpy as np
    measure = measure or cf._foreign_ink
    with cf._at_draw_rc(fig), cf._at_measure_dpi(fig):
        r, canvas = cf._renderer(fig)
        items = cf._texts(fig, r)
        fig.set_layout_engine("none")
        for t, _ in items:
            t.set_visible(False)
        canvas.draw()
        backdrop = np.asarray(canvas.buffer_rgba())[:, :, :3].astype(float)
        for t, _ in items:
            t.set_visible(True)
        furniture = cf._furniture(fig)
        H, W = backdrop.shape[:2]
        worst = 0.0
        for _t, bb in items:
            xa, xb = max(int(bb.x0) - 1, 0), min(int(bb.x1) + 2, W)
            ya, yb = max(int(bb.y0) - 1, 0), min(int(bb.y1) + 2, H)
            block = backdrop[slice(H - yb, H - ya), slice(xa, xb)]
            if block.size // 3 < cf.TEXT_FOOTPRINT_MIN_PX:
                continue
            worst = max(worst, measure(block, furniture, cf.TEXT_BLEND_TOL))
    return worst


def test_a_gridline_crossing_a_heatmap_label_is_not_data_ink():
    """The pixels a gridline puts wrong are not the gridline's own.

    `TEXT_EDGE_WINDOW` is 9, so the local average within four pixels of a white
    rule is pulled toward white and the flat cell either side reads as an edge
    while still carrying the cell's colour, which an exemption that only knows
    furniture can never forgive. Measured on a viridis heatmap with white
    rules: 450 of 646 pixels flagged, 106 of them the rule, and the other 344
    the cell at `(31, 146, 140)`."""
    plain = _annotated_heatmap()
    try:
        assert _worst_clutter(
            plain, _clutter_without_the_ground_anchor) <= cf.TEXT_CLUTTER_MAX
    finally:
        plt.close(plain)

    fig = _annotated_heatmap(grid=True)
    try:
        before = _worst_clutter(fig, _clutter_without_the_ground_anchor)
        after = _worst_clutter(fig)
        status, detail = cf.check_text_readability(fig, None)
    finally:
        plt.close(fig)
    # Without the ground anchor, one gridline takes a clean figure past ten
    # times `TEXT_CLUTTER_MAX`; with it, the figure stays under.
    assert before > cf.TEXT_CLUTTER_MAX * 10, f"{before:.0%}"
    assert after <= cf.TEXT_CLUTTER_MAX, f"{after:.0%}"
    assert "sits on data ink" not in detail, detail
    assert status is True, detail


def test_a_curve_across_a_heatmap_label_is_still_data_ink():
    """The over-fire control, and the one that says the fix removed the
    artefact rather than the clause. Same figure, same gridlines, one curve
    drawn across the middle row."""
    fig = _annotated_heatmap(grid=True, crossing=True)
    try:
        worst = _worst_clutter(fig)
        status, detail = cf.check_text_readability(fig, None)
    finally:
        plt.close(fig)
    assert worst > cf.TEXT_CLUTTER_MAX * 3, f"{worst:.0%}"
    assert "sits on data ink" in detail, detail
    assert status is False


def test_the_ground_anchor_does_not_forgive_ink_on_a_plain_page():
    """The hole the obvious fix would have opened. Dilating the furniture
    match instead would blind this: the page colour is furniture, so on a white
    figure every pixel sits next to page."""
    import numpy as np
    rng = np.random.default_rng(3)
    fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
    x = np.linspace(0, 10, 200)
    ax.plot(x, np.sin(x), color="#D55E00", lw=2)
    ax.text(5.0, float(np.sin(5.0)), "crossed", ha="center", va="center",
            fontsize=10)
    try:
        crossed = _worst_clutter(fig)
    finally:
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(5, 3.4), constrained_layout=True)
    ax.scatter(rng.random(300), rng.random(300), s=30, color="#009E73")
    ax.text(0.5, 0.5, "in the cloud", ha="center", va="center", fontsize=10)
    try:
        in_cloud = _worst_clutter(fig)
    finally:
        plt.close(fig)

    assert crossed > cf.TEXT_CLUTTER_MAX, f"{crossed:.0%}"
    assert in_cloud > cf.TEXT_CLUTTER_MAX, f"{in_cloud:.0%}"


# --- fonts ------------------------------------------------------------------

def test_fonts_warns_on_type_3_and_does_not_gate():
    """Type 3 is read off global rcParams, not off anything the figure carries,
    so it cannot tell another project's settings from none — the same reason
    the style-sheet row is advisory."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    with plt.rc_context({"pdf.fonttype": 3, "ps.fonttype": 3}):
        ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Fonts"] == "warn"
    assert ok


def test_fonts_passes_on_type_42():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    with plt.rc_context({"pdf.fonttype": 42, "ps.fonttype": 42}):
        ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Fonts"] is True


def test_fonts_warns_when_no_named_face_is_installed():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    with plt.rc_context({"pdf.fonttype": 42, "ps.fonttype": 42,
                         "font.family": "serif",
                         "font.serif": ["No Such Face Anywhere"]}):
        ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Fonts"] == "warn"


# --- alt text ---------------------------------------------------------------

def test_alt_text_warns_when_absent(clean):
    ok, rows = cf.audit(clean)
    assert gates(rows)["Alt text"] == "warn"
    assert ok, "a missing description is advisory: the caption may carry it"


def test_alt_text_warns_on_a_title_masquerading_as_a_description(clean):
    cf.describe(clean, "Validation loss")
    ok, rows = cf.audit(clean)
    assert gates(rows)["Alt text"] == "warn"


def test_alt_text_passes_on_a_real_description(clean):
    cf.describe(clean, "Validation loss against training epoch for three "
                       "optimisers. All three fall; the Bayesian run reaches "
                       "0.05 by epoch 6 while the baseline is still at 0.25.")
    ok, rows = cf.audit(clean)
    assert gates(rows)["Alt text"] is True


def test_alt_metadata_is_what_savefig_wants(clean):
    assert cf.alt_metadata(clean) == {}
    cf.describe(clean, "x" * 80)
    assert cf.alt_metadata(clean) == {"Description": "x" * 80}


def test_alt_metadata_uses_a_key_the_pdf_format_has(clean):
    """PDF's info dictionary is a closed set and `Description` is not in it."""
    cf.describe(clean, "x" * 80)
    assert cf.alt_metadata(clean, "out.pdf") == {"Subject": "x" * 80}
    assert cf.alt_metadata(clean, "OUT.PDF") == {"Subject": "x" * 80}
    for other in ("out.png", "out.svg"):
        assert cf.alt_metadata(clean, other) == {"Description": "x" * 80}


def test_alt_metadata_is_none_for_a_format_that_carries_nothing(clean):
    """jpeg and the other rasters reject `metadata=` outright, and matplotlib's
    guard is `is not None` -- so an empty dict raises exactly as hard as a full
    one. `None` is the only value the documented call can survive there, with
    or without a description attached."""
    for suffix in sorted(cf.ALT_TEXT_UNSUPPORTED_SUFFIXES):
        assert cf.alt_metadata(clean, f"out{suffix}") is None, suffix
    cf.describe(clean, "x" * 80)
    for suffix in sorted(cf.ALT_TEXT_UNSUPPORTED_SUFFIXES):
        assert cf.alt_metadata(clean, f"out{suffix}") is None, suffix


def test_alt_metadata_falls_back_when_there_is_no_readable_format(clean):
    """A buffer keeps its format in a `savefig` kwarg this never sees, so the
    only honest answer is the one every earlier version always gave."""
    import io
    cf.describe(clean, "x" * 80)
    assert cf.alt_metadata(clean, io.BytesIO()) == {"Description": "x" * 80}
    assert cf.alt_metadata(clean, "out") == {"Description": "x" * 80}
    assert cf.alt_metadata(clean) == {"Description": "x" * 80}


def test_alt_metadata_reads_the_name_of_an_open_file(clean, tmp_path):
    """`savefig` takes an open file, and an open file knows its own path."""
    cf.describe(clean, "x" * 80)
    with open(tmp_path / "fig.pdf", "wb") as fh:
        assert cf.alt_metadata(clean, fh) == {"Subject": "x" * 80}


@pytest.mark.parametrize("suffix", sorted(cf.ALT_TEXT_KEY_BY_SUFFIX))
def test_alt_metadata_matches_what_each_format_accepts(clean, tmp_path, suffix):
    """The format table, saved for real in every format it names.

    Three of its rows are behaviours nothing documents: PDF warns on
    `Description`, SVG *raises* on `Subject`, and the rasters raise on any key.
    A table of those written from memory is a table that rots, so this asks
    matplotlib instead -- no warning, and the text present in the bytes.
    """
    import warnings
    cf.describe(clean, "x" * 80)
    path = tmp_path / f"fig{suffix}"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        clean.savefig(path, metadata=cf.alt_metadata(clean, path))
    assert not caught, [str(w.message) for w in caught]
    blob = path.read_bytes()
    if suffix == ".svgz":
        import gzip
        blob = gzip.decompress(blob)
    assert b"x" * 80 in blob, f"{suffix} did not carry the description"


@pytest.mark.parametrize(
    "suffix", sorted(cf.ALT_TEXT_UNSUPPORTED_SUFFIXES - {".pgf"}))
def test_saving_an_unsupported_format_does_not_raise(clean, tmp_path, suffix):
    """The other half of the table: the documented call has to survive a format
    that has nowhere to put a description."""
    pytest.importorskip("PIL")          # matplotlib routes the rasters through it
    cf.describe(clean, "x" * 80)
    path = tmp_path / f"fig{suffix}"
    clean.savefig(path, metadata=cf.alt_metadata(clean, path))
    assert path.is_file()


def test_pgf_rejects_the_metadata_kwarg_at_any_value(clean, tmp_path):
    """The one format `alt_metadata` cannot rescue, asserted rather than skipped.

    Every other entry in the unsupported set accepts `metadata=None` — which is
    why returning None is the fix. The PGF backend does not take the argument at
    all, so `savefig(path, metadata=anything)` raises there no matter what this
    module returns, and `savefig(path)` is the only call that works.

    Stated as a test because a skip would assert nothing: if matplotlib gives
    PGF the kwarg later, this goes red and the row comes out of the table.

    Running it needs a real TeX on PATH, which is why CI installs texlive-xetex
    on one leg. `clean` is a constrained_layout figure with axis labels, so the
    PGF renderer measures its text through `pgf.texsystem` before savefig gets
    near the kwarg. With no xelatex the call still raises, but it raises
    LatexManager's "'xelatex' not found", which says nothing about the row this
    test guards. That is a missing tool, not a broken claim, so it skips.
    """
    pytest.importorskip("matplotlib.backends.backend_pgf")
    texsystem = matplotlib.rcParams["pgf.texsystem"]
    if shutil.which(texsystem) is None:
        pytest.skip(f"{texsystem} is not installed, so the PGF renderer cannot "
                    "measure text and savefig fails before reaching the kwarg")
    cf.describe(clean, "x" * 80)
    path = tmp_path / "fig.pgf"
    assert cf.alt_metadata(clean, path) is None
    with pytest.raises(TypeError):
        clean.savefig(path, metadata=None)


@pytest.mark.parametrize("suffix", ["png", "pdf", "svg"])
def test_saving_with_alt_metadata_is_warning_free(clean, tmp_path, suffix):
    """The documented call, run for real, in each format the guide names.

    `metadata={"Description": ...}` made matplotlib warn "Unknown infodict
    keyword" on every PDF save — the one format a paper figure ships as — while
    writing a key no reader looks for. A warning on the happy path is how a
    documented workflow teaches people it is doing something wrong.
    """
    import warnings
    cf.describe(clean, "x" * 80)
    path = tmp_path / f"fig.{suffix}"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        clean.savefig(path, metadata=cf.alt_metadata(clean, path))
    assert not [w for w in caught if "infodict" in str(w.message)], (
        [str(w.message) for w in caught])
    assert b"x" * 80 in path.read_bytes(), "the description did not reach the file"


# --- venue widths -----------------------------------------------------------

def test_venue_overrides_the_module_level_width():
    """A 7in figure on NeurIPS' 397.48pt textwidth shrinks to 0.79x, and the
    type floor moves with it."""
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    scale = cf.page_scale(fig, venue="neurips")
    plt.close(fig)
    assert scale == pytest.approx(397.48 / (7 * 72), rel=1e-6)


def test_unknown_venue_names_the_ones_it_knows():
    with pytest.raises(KeyError) as exc:
        cf.content_width_pt("nurips")
    assert "neurips" in str(exc.value)


def test_venue_and_placed_frac_compose():
    fig, ax = plt.subplots(figsize=(3.2, 2.4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    scale = cf.page_scale(fig, placed_frac=0.48, venue="acl")
    plt.close(fig)
    assert scale == pytest.approx(455.24 * 0.48 / (3.2 * 72), rel=1e-6)


def _type_at(size_pt, width_pt):
    """A figure authored at `width_pt`, so it places at scale 1, with every
    string at `size_pt`."""
    fig, ax = plt.subplots(figsize=(width_pt / 72, 2.4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    ax.tick_params(labelsize=size_pt)
    ax.set_xlabel("Dose (mg)", fontsize=size_pt)
    return fig


@pytest.mark.parametrize("size_pt, ok", [(5.9, False), (7.0, True), (7.5, False)])
def test_nature_caps_the_floor_at_its_ceiling(size_pt, ok):
    """Under Nature the band is 6pt to its 7pt maximum. The old 7.5pt floor sat
    above the maximum, and the SkillsBench A/B failed every with-skill Nature
    figure that held 7.5pt (issue #107)."""
    fig = _type_at(size_pt, cf.VENUE_WIDTH_PT["nature-column"])
    verdict = gates(cf.audit(fig, venue="nature-column")[1])["Type size"]
    plt.close(fig)
    assert (verdict is not False) is ok


def test_a_venue_without_a_ceiling_drops_the_configured_one(monkeypatch):
    """`venue=` replaces the configured venue the way it replaces
    `CONTENT_WIDTH_PT`: a project written for Nature does not carry Nature's
    ceiling into a call for NeurIPS."""
    monkeypatch.setattr(cf, "_CONFIG_VENUE", "nature-column")
    fig = _type_at(9.0, cf.VENUE_WIDTH_PT["neurips"])
    assert gates(cf.audit(fig, venue="neurips")[1])["Type size"] is True
    assert gates(cf.audit(fig, scale=1.0)[1])["Type size"] is False
    plt.close(fig)


def test_a_house_ceiling_holds_under_any_venue(monkeypatch):
    """`TYPE_CEILING_PT` is the project's own maximum, so `venue=` does not
    lift it."""
    monkeypatch.setattr(cf, "TYPE_CEILING_PT", 8.0)
    assert cf.type_ceiling_pt("ieee") == 8.0
    assert cf.type_ceiling_pt("nature") == 7.0
    fig = _type_at(9.0, cf.VENUE_WIDTH_PT["ieee"])
    assert gates(cf.audit(fig, venue="ieee")[1])["Type size"] is False
    plt.close(fig)


def _nature_with(text, **style):
    fig = _type_at(7.0, cf.VENUE_WIDTH_PT["nature-column"])
    fig.axes[0].set_title(text, loc="left", fontsize=8.0, **style)
    return fig


@pytest.mark.parametrize("text, style, ok", [
    ("a", dict(fontweight="bold"), True),
    ("a", {}, False),                                   # not bold
    ("A", dict(fontweight="bold"), False),              # not lowercase
    ("a", dict(fontweight="bold", fontstyle="italic"), False),
    ("Dose", dict(fontweight="bold"), False),           # not a letter
])
def test_nature_panel_labels_may_be_8pt_bold_lowercase(text, style, ok):
    """Nature: "8-pt bold, upright (not italic) and lowercase a, b, c". The
    rest of its text stays at 7pt."""
    fig = _nature_with(text, **style)
    status, detail = cf.check_type_size(fig, cf._renderer(fig)[0],
                                        venue="nature-column")
    plt.close(fig)
    assert (status is not False) is ok, detail


def test_the_ceiling_fix_names_the_authored_size():
    """At scale 0.5 the page size and the authored size differ twofold, and
    the fix has to say the one the author types."""
    fig = _type_at(7.0, 2 * cf.VENUE_WIDTH_PT["nature-column"])
    fig.axes[0].set_title("Title", fontsize=20.0)
    status, detail = cf.check_type_size(fig, cf._renderer(fig)[0],
                                        venue="nature-column")
    plt.close(fig)
    assert status is False
    assert "set text at 14.0pt as authored, 7.0pt on the page" in detail


def _xlabel_type(size_pt, scale, **kw):
    with plt.rc_context({"font.family": kw.pop("family", "DejaVu Sans")}):
        fig, ax = plt.subplots(figsize=(4, 2.4), constrained_layout=True)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_xlabel("dose", fontsize=size_pt)
        result = cf.check_type_size(fig, cf._renderer(fig)[0], scale=scale,
                                    **kw)
    plt.close(fig)
    return result


def test_the_ceiling_fix_names_a_size_under_the_ceiling():
    """7 / 0.745 is 9.396pt. Rounded to 9.4 it is 7.003pt on the page, over
    Nature's 7pt maximum, so the fix rounds down to 9.3."""
    status, detail = _xlabel_type(9.4, 0.745, venue="nature")
    assert status is False, detail
    assert "set text at 9.3pt as authored" in detail, detail
    assert _xlabel_type(9.3, 0.745, venue="nature")[0] is not False


def test_the_x_height_fix_names_a_size_that_clears_it():
    """8.9 / 0.745 is 11.946pt. Rounded to 11.9 the x-height stays under
    4pt, so the fix rounds up to 12.0."""
    status, detail = _xlabel_type(10.0, 0.745, family="STIXGeneral")
    assert status == "warn", detail
    assert "set it at 12.0pt as authored" in detail, detail
    assert _xlabel_type(11.9, 0.745, family="STIXGeneral")[0] == "warn"
    assert _xlabel_type(12.0, 0.745, family="STIXGeneral")[0] is True


def test_a_failing_size_never_prints_as_its_limit():
    """5.996pt fails a 6pt floor and 7.003pt a 7pt maximum. Each is shown
    rounded away from the limit, not onto it."""
    status, detail = _xlabel_type(8.0, 0.7495)
    assert status is False and "(5.99, 'dose')" in detail, detail
    # Rounded to 0.1pt first, as before the fix, 5.95pt read as 6.0 and passed.
    assert _xlabel_type(5.95, 1.0)[0] is False
    status, detail = _xlabel_type(9.4, 0.745, venue="nature")
    assert status is False and "(7.01, 'dose')" in detail, detail


def test_a_size_failing_by_the_slack_prints_under_the_floor():
    """2e-6pt under the floor is past `_PT_TOL` and fails. It prints under
    6, not as 6."""
    status, detail = _xlabel_type(8.0, (6.0 - 2e-6) / 8.0)
    assert status is False and "(5.99, 'dose')" in detail, detail


def test_the_slack_is_under_a_printer_dot_and_over_float_error():
    """The numbers the `_PT_TOL` comment states, and the rounding it relies
    on: a difference under 5e-9pt is absorbed, one past `_PT_TOL` is not."""
    assert cf._PT_TOL < 72 / 2400
    assert cf._PT_TOL > 10.0 * sys.float_info.epsilon
    assert cf._round_down(6.0 - 4e-9, 2) == 6.0
    assert cf._round_up(1.34 + 4e-9, 2) == 1.34
    assert cf._round_down(6.0 - 1.1e-6, 2) == 5.99
    assert cf._round_up(7.0 + 1.1e-6, 2) == 7.01


def _x_height_type(x_pt, scale=1.0, monkeypatch=None, **kw):
    """A 'dose' label whose x-height is `x_pt` on the page, DejaVu's
    fraction pinned so the size is exact."""
    monkeypatch.setattr(cf, "_x_height_fraction_of", lambda t: 0.5)
    return _xlabel_type(2 * x_pt / scale, scale, **kw)


def test_an_x_height_just_under_the_floor_prints_under_it(monkeypatch):
    """An x-height 1.1e-6pt under 4pt warns as 3.99, not 4.0. One 1e-12pt
    under is float error and passes."""
    status, detail = _x_height_type(4.0 - 1.1e-6, monkeypatch=monkeypatch)
    assert status == "warn" and "('dose', 3.99)" in detail, detail
    assert _x_height_type(4.0 - 1e-12, monkeypatch=monkeypatch)[0] is True


def test_the_x_height_fix_rounds_the_need_once(monkeypatch):
    """DejaVu at 7pt and scale 0.93 needs 7.31pt on a 7.4pt maximum. Rounding
    the need to 7.4 first advised 8.0pt, 7.44 on the page, and reported that
    the maximum allows no larger. 7.9pt fits and clears."""
    monkeypatch.setattr(cf, "TYPE_CEILING_PT", 7.4)
    status, detail = _xlabel_type(7.0, 0.93)
    assert status == "warn", detail
    assert "set it at 7.9pt as authored" in detail, detail
    assert _xlabel_type(7.9, 0.93)[0] is True


def test_the_x_height_fix_falls_back_to_hundredths(monkeypatch):
    """A 7.35pt need at scale 0.93: 7.9pt lands at 7.347, under the need, and
    8.0pt at 7.44, over a 7.4pt maximum. 7.91pt fits both."""
    monkeypatch.setattr(cf, "TYPE_CEILING_PT", 7.4)
    monkeypatch.setattr(cf, "_x_height_fraction_of", lambda t: 4.0 / 7.35)
    status, detail = _xlabel_type(7.0, 0.93)
    assert status == "warn", detail
    assert "set it at 7.91pt as authored, 7.35pt on the page" in detail, detail
    assert "allows no larger" not in detail, detail


def test_a_base_on_the_maximum_by_float_error_can_raise_a_script(monkeypatch):
    """A 5.1pt base with a 0.7 script needs 5.1 * 5 / (5.1 * 0.7), which is
    9e-16 over a 5 / 0.7 maximum in float. The fix still says to raise the
    base."""
    assert 5.1 * 5.0 / (5.1 * 0.7) > 5 / 0.7
    monkeypatch.setattr(cf, "TYPE_CEILING_PT", 5 / 0.7)
    monkeypatch.setattr(cf, "_script_min_pt", lambda t: (
        float(t.get_fontsize()) * 0.7 if "$" in t.get_text() else None))
    fig = plt.figure()
    fig.text(0.5, 0.5, r"$10^{2}$", fontsize=5.1)
    status, detail = cf.check_type_size(fig, cf._renderer(fig)[0], scale=0.5)
    plt.close(fig)
    assert status is False, detail
    assert "raise the base size" in detail, detail


def test_the_line_weight_fix_names_a_width_that_clears_it():
    """1 / 0.745 is 1.342. Printed to two places it was 1.34, 0.998pt on the
    page and still failing; the fix rounds up to 1.35."""
    def weight(lw):
        fig, ax = plt.subplots(figsize=(3, 2))
        ax.plot([0, 1], [0, 1], lw=lw)
        result = cf.check_line_weight(fig, scale=0.745)
        plt.close(fig)
        return result
    status, detail = weight(1.0)
    assert status is False and "at least 1.35 at this scale" in detail, detail
    assert weight(1.35)[0] is not False


def test_float_error_does_not_fail_a_script(monkeypatch):
    """The script floor takes the slack the body floor does, and shows a
    failing script to 0.01pt."""
    monkeypatch.setattr(cf, "_script_min_pt", lambda t: 5.0 - 1e-12)
    assert _xlabel_type(8.0, 1.0)[0] is True
    monkeypatch.setattr(cf, "_script_min_pt", lambda t: 4.996)
    status, detail = _xlabel_type(8.0, 1.0)
    assert status is False and "(4.99, 'dose')" in detail, detail


def test_float_error_does_not_fail_a_stroke():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=cf.LINE_FLOOR_PT - 1e-12)
    status, detail = cf.check_line_weight(fig, scale=1.0)
    ax.lines[0].set_linewidth(cf.LINE_FLOOR_PT - 0.004)
    thin_status, thin_detail = cf.check_line_weight(fig, scale=1.0)
    plt.close(fig)
    assert status is not False, detail
    assert thin_status is False and "at 0.99pt" in thin_detail, thin_detail


def test_float_error_does_not_fail_furniture_or_an_outline():
    """The furniture and marker-outline floors take the same slack and
    print a failing width to 0.01pt."""
    def widths(w):
        fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
        ax.plot([0, 1], [0, 1], lw=2.0, marker="o", mfc="none", mew=w)
        for spine in ax.spines.values():
            spine.set_linewidth(w)
        ax.tick_params(width=2.0)
        result = cf.check_line_weight(fig, scale=1.0)
        plt.close(fig)
        return result
    status, detail = widths(cf.FURNITURE_FLOOR_PT - 1e-12)
    assert status is not False, detail
    status, detail = widths(cf.FURNITURE_FLOOR_PT - 0.004)
    assert status is False, detail
    assert "at 0.49pt" in detail and "marker outlines" in detail, detail
    assert "0.50pt" not in detail, detail


def test_a_panel_label_need_is_not_advised_for_body_text(monkeypatch):
    """Under Nature, body text needing 6.9pt and a label needing 7.6pt get a
    size each. One size of 7.6pt would put body text over its 7pt maximum."""
    fracs = {"dose": 4.0 / 6.9, "a": 4.0 / 7.6}
    monkeypatch.setattr(cf, "_x_height_fraction_of",
                        lambda t: fracs.get(t.get_text()))
    fig, ax = plt.subplots(figsize=(4, 2.4), constrained_layout=True)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("dose", fontsize=6.5)
    ax.text(0, 1, "a", fontsize=7.0, fontweight="bold")
    status, detail = cf.check_type_size(fig, cf._renderer(fig)[0], scale=1.0,
                                        venue="nature")
    plt.close(fig)
    assert status == "warn", detail
    assert ("set it at 6.9pt as authored, 6.9pt on the page; set a panel "
            "label at 7.6pt as authored, 7.6pt on the page") in detail, detail


def test_nature_log_ticks_fail_with_a_fix_that_works():
    """Under a 7pt maximum a first-level script is 4.9pt, under the 5pt floor,
    and raising the base would breach the maximum. The fix has to name a route
    out, and the route has to pass."""
    import matplotlib.ticker as mticker
    fig = _type_at(7.0, cf.VENUE_WIDTH_PT["nature-column"])
    ax = fig.axes[0]
    ax.set_xscale("log")
    ax.set_xlim(1, 1000)
    status, detail = cf.check_type_size(fig, cf._renderer(fig)[0],
                                        venue="nature-column")
    assert status is False
    assert "raise the base size" not in detail
    assert "LogFormatter()" in detail
    ax.xaxis.set_major_formatter(mticker.LogFormatter())
    status, detail = cf.check_type_size(fig, cf._renderer(fig)[0],
                                        venue="nature-column")
    plt.close(fig)
    assert status is not False, detail
    assert "mathtext script" not in detail, detail


def test_placed_frac_without_any_width_still_refuses():
    """The guard that predates the venue table has to keep holding: a
    fractional placement with no width to measure against is a contradiction,
    not a default."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    with pytest.raises(ValueError, match="placed_frac"):
        cf.page_scale(fig, placed_frac=0.5)
    plt.close(fig)


def test_venue_cannot_be_passed_positionally():
    """The 4th positional is context_axes. A venue string lands there, is
    iterated into a frozenset of ids because a string is iterable, nothing
    raises, and the venue is discarded: a failing figure reported green."""
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.plot([0, 1], [0, 1])
    ax.set_xlabel("x", fontsize=6)
    with pytest.raises(TypeError):
        cf.audit(fig, None, 1.0, "neurips")
    assert gates(cf.audit(fig, venue="neurips")[1])["Type size"] is False
    plt.close(fig)


@pytest.mark.parametrize("kw, says", [
    ({"scale": float("nan")}, "scale must be"),
    ({"scale": float("inf")}, "scale must be"),
    ({"scale": 0}, "scale must be"),
    ({"scale": -1.0}, "scale must be"),
    ({"placed_frac": 48, "venue": "neurips"}, "Write 48% as 0.48"),
    ({"placed_frac": 0, "venue": "neurips"}, "placed_frac must be"),
    ({"placed_frac": float("nan"), "venue": "neurips"}, "placed_frac must be"),
])
def test_a_scale_no_figure_can_have_is_the_callers_error(kw, says):
    """NaN passed Type size with "smallest nanpt", and 48 for 0.48 passed it at
    530pt. Raised from inside a gate it would read as a defect in the checker."""
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([0, 1], [0, 1])
    try:
        for call in (cf.audit, cf.audit_json, cf.report):
            with pytest.raises(ValueError, match=says):
                call(fig, **kw)
        if "scale" not in kw:
            with pytest.raises(ValueError, match=says):
                cf.page_scale(fig, **kw)
        assert cf.audit(fig, placed_frac=1.0, venue="neurips")
    finally:
        plt.close(fig)


def test_scale_and_placed_frac_stay_positional():
    """The break is scoped to the two arguments that were being confused."""
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([0, 1], [0, 1])
    cf.audit(fig, 0.5)
    cf.audit(fig, None, 0.5)
    plt.close(fig)


# --- label attribution: the case a KD-tree silently passed -------------------

def test_polyline_does_not_bridge_a_gap_in_the_data():
    """A break in the data is a break in the stroke.

    Dropping non-finite vertices and then densifying across what is left joins
    the two sides of every hole: a 100-point sine with `y[40:60] = nan` came
    back with 326 invented points strung across a stretch of blank page, and
    `check_label_attribution` measured labels against a curve that is not
    there. Both spellings of a break are checked, because `Line2D` fills a
    masked array with NaN on recache and they arrive here as the same thing.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3), dpi=100)
    x = np.linspace(0, 10, 101)

    nan_y = np.sin(x)
    nan_y[40:60] = np.nan
    masked_y = np.ma.masked_where((x >= x[40]) & (x <= x[59]), np.sin(x))

    edges = ax.transData.transform(np.column_stack([x, np.zeros_like(x)]))[:, 0]
    lo, hi = edges[39], edges[60]

    for label, y in (("nan", nan_y), ("masked", masked_y)):
        line, = ax.plot(x, y)
        pts = cf._polyline_px(line, ax)
        inside = int(((pts[:, 0] > lo + 2) & (pts[:, 0] < hi - 2)).sum())
        assert inside == 0, f"{label}: {inside} points invented across the gap"
        # and the stroke that IS drawn is still densified on both sides
        assert len(pts) > 101
        line.remove()
    plt.close(fig)


def test_a_strokeless_line_is_read_as_marks_not_as_a_polyline():
    """A `Line2D` that draws no stroke has no chords to measure a label against.

    `plot(..., linestyle="none", marker=",")` is the ordinary spelling of a
    dense cloud, and it is a `Line2D`, so `_series_px` sent it to `_polyline_px`
    and densified the chords between marks the figure never joined. That is the
    failure `_densify_px`'s docstring warns about and `_marks_px` already exists
    to avoid in `_rides_on`; the same discriminator belongs here.

    `gallery.orbit` is the figure that pays for it: 168,000 marks in scattered
    order came back as 10,308,917 points, 157 MB, 61x the input.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 4), dpi=100)
    xy = np.array([(0.5, 0.5), (9.5, 9.5)] * 10)
    cloud, = ax.plot(xy[:, 0], xy[:, 1], linestyle="none", marker=",")
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    fig.canvas.draw()
    got = cf._series_px(cloud, ax)
    plt.close(fig)

    assert got is not None
    assert len(got) == len(xy), (
        f"{len(got) - len(xy)} points invented along chords the figure never "
        "drew"
    )


def test_a_cloud_drawn_as_plot_markers_is_not_a_rival_along_its_chords():
    """The correctness half of the same defect, at the gate.

    The cloud's marks sit in two far corners and nothing it draws comes near
    the centre. Densified, its chords run corner to corner straight under the
    label on the curve that owns it, so `Alpha` read as 0px from a neighbour
    and the gate failed a figure whose ink is plainly unambiguous.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 4), dpi=100)
    ax.plot([0, 10], [5, 5], color=OKABE[0], label="Alpha")
    corners = np.array([(0.4, 0.4), (9.6, 9.6)] * 8)
    ax.plot(corners[:, 0], corners[:, 1], linestyle="none", marker="o",
            color=OKABE[1], label="Beta")
    ax.annotate("Alpha", (5, 5), ha="center", va="center")
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ok, rows = cf.audit(fig)
    plt.close(fig)

    assert gates(rows)["Label attribution"] is True, (
        "the cloud's marks are in the corners; only its invented chords are "
        "anywhere near the label"
    )


def test_label_attribution_sees_a_scatter_as_a_series():
    """`ax.lines` alone left a point cloud invisible twice over: it could not
    own a label, and it could not be the neighbour that made one ambiguous. A
    reader resolving a direct label by proximity does not know what artist
    class drew the ink."""
    fig, ax = plt.subplots(figsize=(5, 4), dpi=100)
    ax.plot([0, 1, 2, 3], [0, 1, 2, 3], label="Line")
    ax.scatter([0, 0.5, 1, 1.5, 2], [2.2, 2.3, 2.4, 2.5, 2.6], s=40,
               label="Cloud")
    ax.text(1.0, 2.0, "Line", ha="center")
    r, _ = cf._renderer(fig)
    ok, detail = cf.check_label_attribution(fig, r)
    plt.close(fig)
    assert ok is False, detail
    assert "another" in detail


def test_a_shaded_band_is_not_a_phantom_series_at_the_origin():
    """`fill_between` and the other `PolyCollection`s report a single zero
    offset and no sizes. Taking that at face value plants a series at data
    (0, 0) in every figure with a band in it, which is a neighbour no reader
    can see and the gate would measure every label against. A band is read
    through its paths, so what comes back is the outline actually drawn."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 4), dpi=100)
    ax.plot([1, 2, 3], [1, 2, 3], label="A")
    ax.plot([1, 2, 3], [3, 2, 1], label="B")
    band = ax.fill_between([1, 2, 3], [0.5, 1.5, 2.5], [1.5, 2.5, 3.5],
                           alpha=0.3)
    fig.canvas.draw()
    got = cf._series_px(band, ax)
    origin = ax.transData.transform((0, 0))
    inside = ax.transData.transform([(1, 0.5), (3, 3.5)])
    plt.close(fig)

    assert got is not None and len(got) > 2
    assert not (np.hypot(got[:, 0] - origin[0],
                         got[:, 1] - origin[1]) < 1.0).any(), (
        "the band is being read as a single offset at data (0, 0)")
    assert got[:, 0].min() >= inside[0, 0] - 1
    assert got[:, 1].max() <= inside[1, 1] + 1


def test_step_geometry_follows_the_staircase_not_the_chord():
    """`get_xydata` returns what was passed in, and `ax.step` draws a staircase
    through those points rather than the chords between them.

    Measured on this square wave: 836 harvested points, 785 of them on blank
    page. Asserted against the render rather than against a reimplementation of
    the staircase — every point the gate would measure a label against has to
    have ink within 2px of it, or the gate is judging a line nobody drew.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 3), dpi=150)
    x = np.arange(6, dtype=float)
    line, = ax.step(x, [1.0, 5.0, 1.0, 5.0, 1.0, 5.0], where="post",
                    label="stepped")
    fig.canvas.draw()
    pts = cf._polyline_px(line, ax)
    buf = np.asarray(fig.canvas.buffer_rgba())[..., :3]
    H = buf.shape[0]
    ink = np.abs(buf.astype(int) - buf[0, 0]).sum(axis=2) > 40
    plt.close(fig)

    off = 0
    for p in pts:
        col, row = int(round(p[0])), H - int(round(p[1])) - 1
        if not (0 <= row < ink.shape[0] and 0 <= col < ink.shape[1]):
            continue
        if not ink[max(row - 2, 0):row + 3, max(col - 2, 0):col + 3].any():
            off += 1
    assert off == 0, (
        f"{off} of {len(pts)} harvested points sit on blank page, so the "
        "geometry is the chord and not the staircase")


def test_the_step_expansion_is_still_where_matplotlib_keeps_it():
    """`_drawstyle_xy` reads `cbook.pts_to_*step` rather than reimplementing
    the staircase.

    That read has the dangerous failure shape: a rename upstream would not
    raise, it would mean 'this line has no drawstyle', and every step plot would
    quietly revert to its chords with correct work starting to fail and nothing
    saying why. Assert the three helpers resolve and that the expansion they
    give is the one matplotlib draws.
    """
    import numpy as np
    from matplotlib import cbook
    for name in ("pts_to_prestep", "pts_to_midstep", "pts_to_poststep"):
        assert hasattr(cbook, name), f"matplotlib moved cbook.{name}"

    fig, ax = plt.subplots(figsize=(4, 3), dpi=100)
    x = np.arange(5, dtype=float)
    y = np.array([2.0, 4.0, 1.0, 5.0, 3.0])
    for where, fn in (("pre", cbook.pts_to_prestep),
                      ("mid", cbook.pts_to_midstep),
                      ("post", cbook.pts_to_poststep)):
        line, = ax.step(x, y, where=where)
        assert cf._drawstyle_xy(line) == pytest.approx(
            np.column_stack(fn(x, y)))
        line.remove()
    # and an ordinary line is left exactly as it came in
    line, = ax.plot(x, y)
    assert cf._drawstyle_xy(line) == pytest.approx(np.column_stack([x, y]))
    plt.close(fig)


def test_label_attribution_reads_a_stacked_band():
    """A `stackplot` band is `PolyCollection` geometry with no offsets, so the
    offsets harvest returned nothing for it and a label sitting in the wrong
    band passed clean.

    Bands share their dividing edge, which is why the filled case is judged on
    containment: on boundary distance alone a label inside the upper band is
    exactly as far from the lower band's outline as from its own, and every
    stacked label reads as ambiguous.
    """
    import numpy as np
    x = np.arange(6, dtype=float)
    lower, upper = np.full(6, 4.0), np.full(6, 4.0)

    def figure(text_y):
        fig, ax = plt.subplots(figsize=(5, 4), dpi=100)
        ax.stackplot(x, lower, upper, labels=("lower", "upper"),
                     colors=(OKABE[0], OKABE[1]))
        ax.text(2.5, text_y, "upper", ha="center", va="center")
        return fig

    fig = figure(2.0)                       # in the lower band, named "upper"
    r, _ = cf._renderer(fig)
    wrong = cf.check_label_attribution(fig, r)
    plt.close(fig)

    fig = figure(6.0)                       # in the upper band, named "upper"
    r, _ = cf._renderer(fig)
    right = cf.check_label_attribution(fig, r)
    plt.close(fig)

    assert wrong[0] is False, wrong
    assert right[0] is True, right


def test_label_attribution_reads_a_contour_set_as_a_neighbour():
    """Contour lines are `LineCollection`-shaped geometry with no offsets and
    no legend label, and they were harvested as nothing. A label on a curve
    threading a contour field had no neighbour to be ambiguous against."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 4), dpi=100)
    g = np.linspace(-3, 3, 60)
    X, Y = np.meshgrid(g, g)
    cs = ax.contour(X, Y, X ** 2 + Y ** 2, levels=[1.0, 4.0])
    plt.close(fig)
    assert cf._series_px(cs, ax) is not None, (
        "an unfilled contour set is a stroke and has to be read as one")


@pytest.mark.parametrize("band_label", [None, "95% CI"])
def test_an_error_band_is_not_a_rival_for_its_own_curves_label(band_label):
    """The over-fire the path harvest could have introduced.

    A confidence band lies on top of the curve it belongs to, so counting it as
    a rival puts a competitor at distance zero from every direct label on that
    curve and fails correct work.

    Parametrised because the first fix for this asked whether the band carried
    a legend-visible label, and that got the labelled case exactly backwards:
    labelling a band for the legend is the normal reason to label one, and it
    made the gate fail a figure it had passed unlabelled. The band's relation to
    the curve is the same either way, so the verdict has to be too.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(6, 4), dpi=100)
    x = np.linspace(0, 10, 200)
    y = np.sin(x)
    ax.plot(x, y, color=OKABE[0], label="Alpha")
    ax.plot(x, y - 3.0, color=OKABE[1], label="Beta")
    ax.fill_between(x, y - 0.4, y + 0.4, color=OKABE[0], alpha=0.25,
                    **({"label": band_label} if band_label else {}))
    ax.annotate("Alpha", (5, np.sin(5.0)), ha="center", va="center")

    fig.canvas.draw()
    band = ax.collections[0]
    line = ax.lines[0]
    assert cf._encloses(band, cf._series_px(line, ax)), (
        "the band does not read as enclosing the curve it was drawn around")
    _ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is True


@pytest.mark.parametrize("scale", ["linear", "log"])
def test_a_band_encloses_its_curve_on_a_nonlinear_scale(scale):
    """`_encloses` on an axis whose transform is not affine.

    Every fixture above draws on linear axes, and on those the defect this
    catches is invisible. `Path.contains_points(pts, transform=t)` freezes `t`
    and hands it to the C containment test, which applies its AFFINE part only:
    on a log axis the band's outline was tested at coordinates it does not
    occupy, every point of the curve read as outside, and `_encloses` returned
    False without raising. The band then went back to being a rival for the
    curve it covers, sitting at 0px from any label on that curve, so a direct
    label under a confidence band failed `check_label_attribution` on every
    log-scaled figure. `examples/gallery.py`'s `uncertainty` figure is one, and
    is what found this.

    Parametrised over both scales so the linear case stays asserted beside it:
    the fix has to leave the case that already worked working.
    """
    import numpy as np
    fig, ax = plt.subplots(figsize=(6, 4), dpi=100)
    x = np.array([1.0, 2.0, 4.0, 8.0, 16.0, 32.0])
    y = 1.0 / x
    ax.fill_between(x, y * 0.8, y * 1.2, color=OKABE[0], alpha=0.25)
    line, = ax.plot(x, y, color=OKABE[0], label="rate")
    ax.set_xscale(scale)
    fig.canvas.draw()

    assert cf._encloses(ax.collections[0], cf._series_px(line, ax)), (
        f"on a {scale} x axis the band does not read as enclosing the curve "
        "it was drawn around")
    plt.close(fig)


def test_adjacent_stacked_bands_stay_rivals():
    """The other side of `SERIES_ENCLOSED_FRAC`. Neighbouring `stackplot` bands
    share a dividing edge, so each holds part of the other's outline; dismissing
    them as each other's bands would pass every mislabelled stackplot. The
    swapped-label figure below is the defect the gate exists for."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(6, 4), dpi=100)
    xs = np.arange(20)
    ax.stackplot(xs, np.ones(20), np.ones(20) * 3, labels=["low", "high"])
    low, high = ax.collections[0], ax.collections[1]
    fig.canvas.draw()
    assert not cf._encloses(low, cf._series_px(high, ax))
    assert not cf._encloses(high, cf._series_px(low, ax))

    # Labels on the wrong bands, which is only reachable while they are rivals.
    ax.text(10, 2.5, "low", ha="center", va="center")
    ax.text(10, 0.5, "high", ha="center", va="center")
    r, _ = cf._renderer(fig)
    ok, detail = cf.check_label_attribution(fig, r)
    plt.close(fig)
    assert ok is False, detail


def test_label_attribution_catches_a_label_in_the_corridor():
    """The regression that motivated dropping the KD-tree. A label in the
    corridor between two curves, nearer its own but inside LABEL_MARGIN.

    Querying the k nearest *points* passes this: every near point belongs to
    the label's own curve, so no other curve is ever reached and the comparison
    distance stays infinite. Which is to say the gate passed every label whose
    own curve was nearest — which is nearly all of them, and exactly the
    population it was written to judge."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    x = np.linspace(0, 10, 600)
    ax.plot(x, np.zeros_like(x), color=OKABE[0], label="Alpha")
    ax.plot(x, np.ones_like(x), color=OKABE[1], label="Beta")
    # Nearer Alpha, but not by the factor of two the gate asks for: 0.4 to its
    # own curve against 0.6 to Beta. Alpha is dense, so every one of the k
    # nearest POINTS to the label belongs to it and a point-wise query never
    # reaches Beta at all.
    ax.annotate("Alpha", (5, 0.4), ha="center", va="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is False


def test_label_attribution_still_passes_a_well_separated_label():
    import numpy as np
    fig, ax = plt.subplots(figsize=(7, 4), constrained_layout=True)
    x = np.linspace(0, 10, 600)
    ax.plot(x, np.full_like(x, 1.0), color=OKABE[0], label="Alpha")
    ax.plot(x, np.full_like(x, 5.0), color=OKABE[1], label="Beta")
    ax.annotate("Alpha", (5, 1.0), textcoords="offset points",
                xytext=(0, -8), ha="center", va="top")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Label attribution"] is True


# --- no hard scipy dependency -----------------------------------------------

def _without_scipy(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def no_scipy(name, *args, **kwargs):
        if name.split(".")[0] == "scipy":
            raise ImportError("scipy is not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_scipy)


def test_the_checker_runs_with_scipy_unimportable(monkeypatch, clean):
    """The docs promise three files and no install. A hard scipy import
    quietly broke that, so the one place it is still used has a numpy path."""
    _without_scipy(monkeypatch)
    ok, rows = cf.audit(clean)
    assert ok, [r for r in rows if r[1] is not True]


def test_overplotting_agrees_with_and_without_scipy(monkeypatch):
    """Both branches, same verdict.

    `clean` draws no scatter, so the test above never reached the KD-tree at
    all: it proved the import was soft, not that the fallback computes the same
    nearest-neighbour distance. Which branch runs is a property of the machine
    — CI installs no scipy, a dev checkout does — so without this, one of the
    two paths is only ever exercised somewhere nobody is looking.
    """
    def dense():
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        ax.scatter([0.5] * 8 + [3.0], [0.5] * 8 + [3.0], s=120)
        return fig

    pytest.importorskip("scipy.spatial")
    fig = dense()
    with_scipy = cf.check_overplotting(fig)
    plt.close(fig)

    _without_scipy(monkeypatch)
    fig = dense()
    without_scipy = cf.check_overplotting(fig)
    plt.close(fig)

    assert with_scipy[0] == "warn", with_scipy
    assert without_scipy == with_scipy, (
        f"the numpy path disagrees with the KD-tree: {without_scipy} vs "
        f"{with_scipy}")


def test_box_blur_matches_scipy_uniform_filter():
    """The numpy replacement has to be the same filter, not a similar one."""
    ndimage = pytest.importorskip("scipy.ndimage")
    import numpy as np
    rng = np.random.default_rng(3)
    field = rng.uniform(0, 255, (23, 31, 3))
    mine = cf._box_blur(field, 9)
    theirs = np.dstack([ndimage.uniform_filter(field[:, :, c], size=9,
                                               mode="nearest")
                        for c in range(3)])
    assert np.allclose(mine, theirs, atol=1e-9)


# --- line weight ----------------------------------------------------------
#
# CONTRIBUTING asks each gate for a test showing it fails and one showing it
# does not over-fire. These are `check_line_weight`'s.


def test_line_weight_catches_a_hairline_stroke():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=0.4)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Line weight"] is False


def test_line_weight_catches_a_stroke_thinned_by_placement():
    """1.2pt is legal as authored and 0.6pt on the page at half width. The
    whole point of the gate is that the second number is the one that prints."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.2)
    ok, rows = cf.audit(fig, scale=0.5)
    plt.close(fig)
    assert gates(rows)["Line weight"] is False


def test_line_weight_does_not_fire_on_a_legal_stroke():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Line weight"] is True


def test_line_weight_does_not_fire_on_the_grid():
    """The bundled sheet ships the grid at 0.7pt on purpose. Holding furniture
    to the data floor would be failing the sheet's own design."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.grid(True, lw=0.7)
    ax.plot([0, 1], [0, 1], lw=1.5)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Line weight"] is True


def test_line_weight_catches_a_schematic_drawn_entirely_in_patches():
    """The defect: a schematic is boxes and arrows and no `Line2D` at all, so
    one drawn wholly at 0.15pt reported `no strokes to measure`. The gate was
    silent on the figure whose every stroke was the defect."""
    from matplotlib.patches import Circle, FancyArrowPatch, Rectangle
    fig, ax = plt.subplots(figsize=(5, 3), constrained_layout=True)
    for i in range(3):
        ax.add_patch(Rectangle((i * 3, 0), 2, 1, facecolor="none",
                               edgecolor="#333333", linewidth=0.15))
    ax.add_patch(Circle((8, 0.5), 0.4, facecolor="none", edgecolor="#333333",
                        linewidth=0.15))
    ax.add_patch(FancyArrowPatch((2, 0.5), (3, 0.5), linewidth=0.15,
                                 color="#333333", arrowstyle="->"))
    ax.annotate("", xy=(6, 0.5), xytext=(5, 0.5),
                arrowprops=dict(arrowstyle="->", linewidth=0.15,
                                color="#333333"))
    ax.set_xlim(-0.5, 9)
    ax.set_ylim(-0.5, 1.5)
    ax.axis("off")
    try:
        assert not ax.lines and not ax.collections
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is False, detail
    assert "Rectangle edge" in detail, detail
    assert "annotation arrow" in detail, detail


def test_a_patch_edge_at_a_legal_weight_passes():
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(5, 3), constrained_layout=True)
    ax.add_patch(Rectangle((0, 0), 2, 1, facecolor="none",
                           edgecolor="#333333", linewidth=1.4))
    ax.set_xlim(-0.5, 3)
    ax.set_ylim(-0.5, 1.5)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_a_bar_with_no_edge_is_not_a_hairline():
    """`patch.linewidth` defaults to 1.0 and `ax.bar` draws no edge, so reading
    the width without asking whether an edge is drawn would count ink nobody
    put on the page. Here it would have counted it at half scale."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.bar([1, 2, 3], [1, 2, 3])
    ax.plot([1, 3], [1, 3], lw=3.0)
    # The half scale is what makes a miscounted 1.0pt patch edge land under the
    # data floor, so it has to stay. It also takes the default 0.8pt axis rule
    # and ticks to 0.40pt, under `FURNITURE_FLOOR_PT`, which is a true fire
    # about a different stroke and would mask the one this test is about.
    for spine in ax.spines.values():
        spine.set_linewidth(1.2)
    ax.tick_params(width=1.2)
    from matplotlib.colors import to_rgba
    try:
        assert ax.patches, "the fixture needs bars to be about anything"
        assert all(to_rgba(p.get_edgecolor())[3] <= 0 for p in ax.patches), (
            "matplotlib changed the default bar edge; this test is now "
            "measuring something else")
        assert all(p.get_linewidth() > 0 for p in ax.patches), (
            "the width is still there to be misread, which is the point")
        status, detail = cf.check_line_weight(fig, scale=0.5)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_line_weight_catches_a_hairline_spine():
    """The axis rule is furniture, but 0.2pt is under the furniture floor too.

    This went unreported until `FURNITURE_FLOOR_PT` existed: spines were
    skipped outright, and the docstring's claim that furniture is "held to a
    lower floor" described something the code did not do. A floor of zero is
    not a lower floor.
    """
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    for spine in ax.spines.values():
        spine.set_linewidth(0.2)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Line weight"] is False


def test_line_weight_catches_a_hairline_gridline():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    ax.grid(True, lw=0.2)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Line weight"] is False


def test_line_weight_catches_a_hairline_minor_gridline():
    """The major grid is not the whole grid.

    `Axis.get_gridlines` hands back the major gridlines alone, so reading only
    those would leave a minor grid at a floor of zero -- the same defect this
    round set out to close, one artist further in. A minor grid is authored the
    same way, by `ax.grid(which="minor", ...)`, and drops out at the printer
    the same way. The majors here are legal so the fire can only be the minors.
    """
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    ax.grid(True, which="major", lw=0.7)
    ax.minorticks_on()
    ax.grid(True, which="minor", lw=0.1)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is False, detail
    assert "minor gridline" in detail


def test_line_weight_does_not_fire_on_a_figure_with_minor_ticks_and_no_grid():
    """Reading the minor grid means asking for minor ticks, which is where a
    false fire would come from: an invisible gridline still carries a width.
    The visibility check is what stops it, and this is the control for it."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    ax.minorticks_on()
    ax.grid(True, which="major", lw=0.7)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_line_weight_does_not_fire_on_the_sheets_own_furniture():
    """The nearest legitimate figure to the two tests above.

    `figure.mplstyle` sets `axes.linewidth: 0.8` and `grid.linewidth: 0.7`, and
    both are deliberate. Measured across the corpus, all 982 furniture strokes
    on the twenty-one figures are under the 1.0pt data floor and every one of
    them clears 0.5, the thinnest at 0.63pt. This is the test that stops the
    furniture floor becoming the data floor by drift.
    """
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    for spine in ax.spines.values():
        spine.set_linewidth(0.8)
    ax.grid(True, lw=0.7)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Line weight"] is True


def test_line_weight_holds_furniture_to_a_lower_floor_than_data():
    """The same 0.7pt, drawn as each kind, judged differently. That asymmetry
    is the whole content of the two constants, so it is asserted directly
    rather than inferred from two verdicts that happen to differ."""
    assert cf.FURNITURE_FLOOR_PT < cf.LINE_FLOOR_PT

    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=0.7)
    try:
        as_data, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    ax.grid(True, lw=0.7)
    try:
        as_furniture, _ = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)

    assert as_data is False, detail
    assert as_furniture is True


def test_line_weight_measures_furniture_at_the_placed_scale():
    """Science's number is stated "at the final reduced size", so the furniture
    floor goes through `page_scale` exactly as the data floor does. A 0.8pt
    axis rule is legal as authored and 0.4pt on the page at half width."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=4.0)
    for spine in ax.spines.values():
        spine.set_linewidth(0.8)
    try:
        status, detail = cf.check_line_weight(fig, scale=0.5)
    finally:
        plt.close(fig)
    assert status is False
    assert "furniture" in detail


def test_line_weight_measures_tick_marks():
    """Ticks are furniture and held to `FURNITURE_FLOOR_PT`. This reverses the
    decision this test pinned before, which skipped them on two arguments.

    "Judging a default nobody chose reports the library." The printed tick is
    ink whoever chose its width, and agents do choose it: in the SkillsBench
    `worldphones-grayscale-implicit` runs one set `xtick.major.width: 2.0` and
    another shipped 1.2pt ticks in a 9in figure printed at 3.6in, 0.48pt on the
    page. Science's 0.5pt minimum applies to every line width.

    "The substrates disagree." `check_svg.py` (archived at
    `archive/r-svg-substrate`) measures ticks. Measuring them here ends that
    disagreement; its pinned 10/13 is untouched.

    The corpus does not move: every tick clears 0.5pt on the 21 figures of
    `examples/` and on 84 more, three builders under each of the 28 external
    styles, `classic` at exactly 0.5.
    """
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    ax.tick_params(width=0.2)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is False
    assert "tick marks" in detail


def test_line_weight_default_ticks_fail_only_when_shrunk():
    """matplotlib's 0.8pt major ticks clear the floor at full size and fail
    once the figure prints at under 0.5 / 0.8 of its authored width."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=3.0)
    ax.spines[:].set_linewidth(2.0)
    try:
        full, _ = cf.check_line_weight(fig, scale=1.0)
        shrunk, detail = cf.check_line_weight(fig, scale=0.4)
    finally:
        plt.close(fig)
    assert full is True
    assert shrunk is False
    assert "tick marks" in detail
    assert "tick_params" in detail, "the fix has to name the tick setter"


def test_line_weight_skips_ticks_that_draw_nothing():
    """A zero-length tick lays down no ink, whatever its width."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=1.5)
    ax.tick_params(width=0.2, length=0)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is True, detail


def _outline_fixture(**marker):
    """One marked series with every other stroke well clear of both floors,
    so the only stroke the check can fail is the marker outline."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1, 2], [0, 1, 0], lw=1.5, label="series", **marker)
    ax.spines[:].set_linewidth(1.0)
    ax.tick_params(width=1.0)
    return fig


@pytest.mark.parametrize("marker", [
    dict(marker="o", mfc="white", mec="black", mew=0.3),   # hollow
    dict(marker="s", mfc="none", mec="black", mew=0.3),    # unfilled face
    dict(marker="+", mew=0.3),                             # unfilled marker
    dict(marker="o", mfc="tab:blue", mec="black", mew=0.3),  # second colour
])
def test_line_weight_catches_a_thin_marker_outline(marker):
    """An outline the reader needs, under Science's 0.5pt."""
    fig = _outline_fixture(**marker)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is False
    assert "marker outlines of series" in detail


@pytest.mark.parametrize("marker", [
    dict(marker="o", mfc="tab:blue", mec="tab:blue", mew=0.3),  # the face
    dict(marker="o", mfc="tab:blue", mec="white", mew=0.3),     # a halo
    dict(marker="o", mfc="white", mec="black", mew=0.6),        # clears 0.5
])
def test_line_weight_passes_an_outline_that_carries_nothing_or_clears(marker):
    """seaborn's sheets draw 0.24 to 0.48pt edges in the face colour; dropping
    out, they lose nothing."""
    fig = _outline_fixture(**marker)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_line_weight_catches_a_thin_hollow_scatter():
    """The scatter route: `facecolors="none"` with a 0.3pt edge."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.scatter([0, 1, 2], [0, 1, 0], facecolors="none", edgecolors="black",
               linewidths=0.3, label="series")
    ax.spines[:].set_linewidth(1.0)
    ax.tick_params(width=1.0)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is False
    assert "marker outlines of series" in detail


def test_line_weight_skips_ticks_with_no_colour():
    """`tick_params(color="none")` keeps the width and draws no ink."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1], lw=3.0)
    ax.spines[:].set_linewidth(2.0)
    ax.tick_params(color="none")
    try:
        status, detail = cf.check_line_weight(fig, scale=0.5)
    finally:
        plt.close(fig)
    assert status is True, detail


@pytest.mark.parametrize("hide", ["axis_off", "x_hidden"])
def test_line_weight_skips_furniture_that_is_not_drawn(hide):
    """`set_axis_off` drops the spines, ticks and grid from `Axes.draw`; a
    hidden axis drops its own ticks and grid. An imshow panel with no axes is
    the ordinary case."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.imshow([[0, 1], [1, 0]])
    ax.grid(True, lw=0.2)
    if hide == "axis_off":
        ax.set_axis_off()
    else:
        ax.spines[:].set_linewidth(2.0)
        ax.yaxis.set_tick_params(width=2.0)
        ax.yaxis.grid(False)
        ax.xaxis.set_visible(False)
    try:
        status, detail = cf.check_line_weight(fig, scale=0.33)
    finally:
        plt.close(fig)
    assert status is True, detail


def test_line_weight_reads_a_transparent_axes_as_the_page_under_it():
    """`set_facecolor("none")` is RGBA (0, 0, 0, 0). Its RGB is black, so a
    black outline read against it looked like a halo and went unmeasured."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.set_facecolor("none")
    ax.scatter([0, 1, 2], [0, 1, 0], edgecolors="k", linewidths=0.2,
               label="series")
    ax.spines[:].set_linewidth(1.0)
    ax.tick_params(width=1.0)
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is False
    assert "marker outlines of series at 0.20pt" in detail


def test_line_weight_names_an_unlabelled_outline_a_series():
    fig = _outline_fixture(marker="+", mew=0.3)
    fig.axes[0].lines[0].set_label("_child0")
    try:
        status, detail = cf.check_line_weight(fig, scale=1.0)
    finally:
        plt.close(fig)
    assert status is False
    assert "marker outlines of a series" in detail


# --- banking ---------------------------------------------------------------


def _alternating_rates(figsize):
    """A saw wave whose decay limbs alternate between two rates, one exactly
    twice the other. Telling the two apart is the reader's whole job."""
    import numpy as np
    xs, ys = [0.0], [1.0]
    for cycle in range(10):
        steps = 12 if cycle % 2 == 0 else 6
        for k in range(1, steps + 1):
            xs.append(xs[-1] + 1.0)
            ys.append(1.0 - k / steps)
        xs.append(xs[-1] + 1.0)             # the rise back to 1, one step wide
        ys.append(1.0)
    x, y = np.array(xs), np.array(ys)
    fig, ax = plt.subplots(figsize=figsize, dpi=150)
    ax.plot(x, y, lw=1.2)
    ax.set_xlim(x.min(), x.max())
    ax.set_ylim(0, 1)
    fig.canvas.draw()
    return fig, x, y


def _limb_orientations(fig, x, y):
    """Mean on-page orientation of the slow and the fast decay limbs, degrees."""
    import numpy as np
    ax = fig.axes[0]
    p = ax.transData.transform(np.column_stack([x, y]))
    d = np.diff(p, axis=0)
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0]))
    dy = np.diff(y)
    fast = (dy < 0) & (np.abs(dy) > 0.12)      # 1/6 = 0.167 against 1/12
    slow = (dy < 0) & ~fast
    return float(ang[slow].mean()), float(ang[fast].mean())


def test_banking_warns_when_the_aspect_collapses_two_rates_into_one():
    """The named failure, measured rather than asserted.

    Two decay rates differing by exactly a factor of two. At 2.4 x 5.2 inches
    they land 1.6 degrees apart on the page, which is not a difference any
    reader resolves; the first assertion is what makes that a fact about the
    figure rather than about the gate.
    """
    fig, x, y = _alternating_rates((2.4, 5.2))
    slow, fast = _limb_orientations(fig, x, y)
    assert abs(slow - fast) < 3.0, (
        f"the fixture stopped collapsing the two rates: {abs(slow - fast):.1f} "
        "degrees apart")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Banking"] == "warn"


def test_banking_is_quiet_on_the_same_data_banked():
    """The other half, and the one that says the gate is about the aspect and
    not about the data: same points, same limits, a shape that separates the
    two rates by 10.6 degrees instead of 1.6."""
    fig, x, y = _alternating_rates((6.4, 1.9))
    slow, fast = _limb_orientations(fig, x, y)
    assert abs(slow - fast) > 8.0, (
        f"the banked fixture only separates the limbs by {abs(slow - fast):.1f}"
        " degrees, so it is not the counter-example it claims to be")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Banking"] is True


def test_banking_never_returns_a_hard_failure():
    """Advisory by design. The right aspect is a judgement about what the
    reader's job is, and a gate that failed a build over it would be turned
    off."""
    fig, _x, _y = _alternating_rates((2.4, 5.2))
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Banking"] == "warn"
    assert "Banking" in cf.ADVISORY_GATES
    assert ok is not False or gates(rows)["Banking"] is not False


def test_banking_skips_the_panels_where_banking_means_nothing():
    """Four exclusions, each with a case. A steep aspect is applied to all four
    so that a panel which is *not* skipped would warn, which is what keeps this
    from passing by drawing nothing."""
    import numpy as np

    def steep(build):
        fig, ax = plt.subplots(figsize=(2.0, 6.0), dpi=100)
        build(ax)
        fig.canvas.draw()
        return fig, cf._banking_segments(ax)

    # A full-amplitude zigzag, so the typical segment is far steeper than the
    # panel's own diagonal and a panel that is read cannot help but warn.
    x = np.arange(30, dtype=float)
    y = np.tile([0.0, 100.0], 15)

    cases = {
        "marks, not a stroke":
            lambda ax: ax.plot(x, y, linestyle="none", marker="."),
        "fixed aspect":
            lambda ax: (ax.plot(x, y), ax.set_aspect("equal")),
        "furniture, under BANKING_MIN_POINTS vertices":
            lambda ax: ax.plot(x[:4], y[:4]),
        "parametric, x does not run one way":
            lambda ax: ax.plot(np.cos(np.linspace(0, 6.2, 200)),
                               np.sin(np.linspace(0, 6.2, 200))),
    }
    for why, build in cases.items():
        fig, slopes = steep(build)
        plt.close(fig)
        assert slopes is None, f"{why}: got {slopes}"

    # and the same aspect with an ordinary stroke in it is read, and warns
    fig, slopes = steep(lambda ax: ax.plot(x, y))
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert slopes is not None and len(slopes)
    assert gates(rows)["Banking"] == "warn"


def test_banking_needs_no_cull_for_a_saturating_curve():
    """A converged training run is mostly flat tail. The median slope read it
    as banked only after culling the tail, because unculled its median sat
    under the floor and asked for a panel far taller. Arc length counts the
    tail as the run it is and banks the curve without a cull."""
    import numpy as np
    x = np.arange(120, dtype=float)
    y = 1.0 - np.exp(-x / 6.0)
    fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=100)
    ax.plot(x, y, lw=1.5)
    fig.canvas.draw()
    d = np.abs(np.diff(ax.transData.transform(np.column_stack([x, y])), axis=0))
    raw = float(np.median(d[:, 1] / d[:, 0]))
    ok, rows = cf.audit(fig)
    factor = cf._banking_factor(ax)
    plt.close(fig)
    # The case the cull existed for: an unculled median would have warned.
    assert raw < 1.0 / cf.BANKING_SLOPE_MAX, raw
    assert 1.0 / cf.BANKING_SLOPE_MAX <= factor <= cf.BANKING_SLOPE_MAX, factor
    assert gates(rows)["Banking"] is True
    assert ok is True


# --- regressions: gates that fired on correct figures ----------------------


def test_polar_radial_tick_labels_are_not_judged():
    """Radial tick labels sit inside the disc on every polar plot matplotlib
    draws; there is no outside to move them to. Failing them told the author to
    "move the label to clear ground", which is not an available move.

    Eight seeds, not one. Exempting these labels from the clutter clause alone
    left the contrast clause failing the same figures at 2.0:1, and a single
    example passed the whole time it was still broken."""
    import numpy as np
    theta = np.linspace(0, 2 * np.pi, 80)
    for seed in range(8):
        rng = np.random.default_rng(seed)
        fig = plt.figure(figsize=(5, 5))
        ax = fig.add_subplot(projection="polar")
        ax.plot(theta, rng.random(80))
        ok, rows = cf.audit(fig)
        detail = dict((n, d) for n, _, d in rows)["Text readability"]
        plt.close(fig)
        assert gates(rows)["Text readability"] is True, (seed, detail)
        assert "not judged" in detail, detail


def test_polar_still_catches_an_illegible_label():
    """The exemption is for the radial ticks specifically, not for polar axes.
    A label the author placed on top of the curve is still a defect."""
    import numpy as np
    theta = np.linspace(0, 2 * np.pi, 200)
    fig = plt.figure(figsize=(5, 5))
    ax = fig.add_subplot(projection="polar")
    ax.plot(theta, np.ones_like(theta), lw=6, color="#d55e00")
    ax.text(0, 1.0, "on the curve", ha="center", va="center", fontsize=14)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Text readability"] is False


def test_redundancy_ignores_panels_with_their_axes_turned_off():
    """Three image panels at axis("off") display no tick column at all. The
    gate read the Text objects matplotlib keeps for ticks that never render,
    and advised sharey on panels with nothing to share."""
    import numpy as np
    rng = np.random.default_rng(0)
    fig, axes = plt.subplots(1, 3, figsize=(9, 3), constrained_layout=True)
    for a in axes:
        a.imshow(rng.random((8, 8)))
        a.axis("off")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Axis redundancy"] is True


def test_redundancy_still_catches_a_repeated_tick_column():
    fig, axes = plt.subplots(1, 3, figsize=(9, 3), constrained_layout=True)
    for a in axes:
        a.plot([0, 1], [0, 1])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Axis redundancy"] is False


def test_ink_coverage_flags_a_panel_that_was_never_filled():
    """The blank subplot in a grid -- the case that actually ships in papers.
    The frame and ticks alone measure 0.03, over the 0.02 floor, so the pixel
    fraction never caught it."""
    import numpy as np
    rng = np.random.default_rng(1)
    fig, axes = plt.subplots(2, 3, figsize=(9, 5), constrained_layout=True)
    for a in axes.flat[:5]:
        a.plot(np.linspace(0, 1, 40), rng.random(40))
    # axes.flat[5] is left empty on purpose
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Ink coverage"] == "warn"
    assert "ax5" in dict((n, d) for n, _, d in rows)["Ink coverage"]


def test_ink_coverage_does_not_call_a_sparse_panel_empty():
    """Two points is a legitimate panel. Only a panel with no data artist at
    all is empty.

    The weights are written out rather than left to the rcParams. At the
    defaults this figure measures 0.0198 on matplotlib 3.8 and 0.0216 on 3.11 --
    a two-thousandth of rendering difference either side of the 0.02 floor, so
    the same figure passed on one supported matplotlib and warned on another,
    for a reason that has nothing to do with whether a two-point panel is
    empty. The margin is asserted below so a future drift toward the floor
    fails here saying that, instead of turning back into a version-dependent
    verdict.
    """
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot([0, 1], [0.2, 0.8], marker="o", linewidth=3, markersize=12)
    assert cf._axes_drew_anything(ax) is True
    ok, rows = cf.audit(fig)
    detail = dict((n, d) for n, _, d in rows)["Ink coverage"]
    plt.close(fig)
    assert gates(rows)["Ink coverage"] is True
    measured = float(re.search(r"ax0 ([\d.]+)", detail).group(1))
    assert measured >= cf.INK_MIN + 0.01, (
        f"the sparse panel now measures {measured}, back within rounding of "
        f"the {cf.INK_MIN} floor: this test is meant to exercise the structural "
        "clause, not to sit on the fraction one")


def test_ink_coverage_does_not_call_a_table_panel_empty():
    """A table lives in `ax.tables` and in none of the containers the
    dual-axis helper looks at. The emptiness check has to be the broader
    question -- was this panel used -- not the narrower one."""
    fig, ax = plt.subplots(figsize=(5, 3), constrained_layout=True)
    ax.axis("off")
    ax.table(cellText=[[1, 2], [3, 4]], colLabels=["a", "b"], loc="center")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Ink coverage"] is True


def test_ink_coverage_emptiness_is_structural_not_just_a_low_fraction():
    """The two clauses are separate on purpose. A panel holding one small
    annotation covers under 2% of its area and still warns -- that is the
    fraction clause, and it is right to. The structural clause exists for the
    panel the fraction clause cannot see, where the frame carries it over the
    floor with nothing drawn inside it."""
    fig, ax = plt.subplots(figsize=(5, 3), constrained_layout=True)
    ax.axis("off")
    ax.annotate("start", xy=(0.7, 0.5), xytext=(0.2, 0.5),
                arrowprops=dict(arrowstyle="->"))
    assert cf._axes_drew_anything(ax) is True
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Ink coverage"] == "warn"
    assert ok, "the ink row is advisory and must not gate"


def ink_fraction(fig):
    """The number the ink row reports for the first panel, read back out of it.

    Two decimals, because that is what the row prints. It is enough: what
    follows asks whether the fraction is the right quantity, not whether it is
    right in the fourth place.
    """
    return float(re.search(r"ax0 ([\d.]+)", cf.check_ink(fig)[1]).group(1))


@pytest.mark.parametrize("covered", [0.10, 0.25, 0.50])
def test_the_ink_fraction_is_the_share_of_the_panel_that_was_drawn_on(covered):
    """The row reports a number, and until now every test around it asserted
    only the verdict the number produced. A fraction that had drifted to half
    of the coverage it names would keep every one of those tests green and
    would move where the floor and the ceiling actually sit.

    Measured against a rectangle of known size in axes coordinates, with the
    furniture switched off so the only ink is the rectangle.
    """
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.axis("off")
    ax.add_patch(plt.Rectangle((0, 0), 1, covered, transform=ax.transAxes,
                               color="black"))
    measured = ink_fraction(fig)
    plt.close(fig)
    assert abs(measured - covered) <= 0.02, (
        f"a panel covered {covered} deep reports {measured}: the ink row is no "
        "longer reporting the share of the panel carrying ink, and INK_MIN and "
        "INK_MAX are thresholds on something else")


@pytest.mark.parametrize("figsize,blank", [((3, 1.5), (0.02, 0.03)),
                                           ((6, 3), (0.01, 0.01))])
def test_what_furniture_alone_measures_depends_on_the_panel_size(figsize, blank):
    """Why the emptiness clause is structural, as a measurement rather than as
    a comment in the checker.

    A blank panel's ink is its frame and ticks: a perimeter, against an area
    that grows with the panel. The blank half of a 3x1.5in pair lands on the
    0.02 floor and the blank half of a 6x3in pair lands under it -- the same
    defect, on either side of the threshold, which is exactly why asking the
    number whether a panel is empty does not work.

    The small pair is given as a range because it is the reading that moved:
    0.02 on matplotlib 3.8 and 0.03 on 3.11. A panel whose verdict hangs on
    that difference is one this suite should not be building, and
    `test_ink_coverage_does_not_call_a_sparse_panel_empty` is where that was
    learned.
    """
    fig, axes = plt.subplots(1, 2, figsize=figsize, constrained_layout=True)
    axes[0].plot([0, 1], [0, 1])
    detail = cf.check_ink(fig)[1]
    empty = float(re.search(r"ax1 ([\d.]+)", detail).group(1))
    drew = cf._axes_drew_anything(axes[1])
    plt.close(fig)
    assert blank[0] <= empty <= blank[1], (
        f"the blank half of a {figsize} pair now measures {empty}, outside the "
        f"{blank} this was measured at")
    assert drew is False, (
        "the structural clause is what catches this panel at either reading, "
        "and it is the clause that just stopped firing")


# --- the rows report the quantity they name -----------------------------------
# Every test above this section asserts a verdict: the row that should have
# fired, fired. None of them asks whether the number the row prints is the
# number it says it is, and a gate whose measurement had drifted while its
# verdict stayed correct on the constructed figure would pass all of them --
# while every threshold in the file quietly moved, because a threshold is only
# as meaningful as the quantity it is compared against. These build a figure
# whose answer is known by arithmetic and read the number back out of the row.

@pytest.mark.parametrize("sizes,ratio", [([10, 90], 9.0), ([20, 20], 1.0),
                                         ([4, 100], 25.0)])
def test_the_mark_ratio_row_reports_the_ratio_of_the_marker_areas(sizes, ratio):
    """`s` is a squared diameter, so drawn area is in proportion to it and
    the ratio the row names is the ratio of the two numbers the caller passed
    -- exactly, before any rendering. The drawn areas printed beside it are measured and will move
    with a renderer; this one cannot."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([0, 1], [0, 1], s=sizes)
    _, detail = cf.check_mark_ratio(fig)
    plt.close(fig)
    assert f"{ratio}x" in detail, (
        f"marks of {sizes} pt^2 report {detail!r}, and the ratio in it is not "
        f"{ratio}x")


@pytest.mark.parametrize("authored,scale", [(10.0, 0.5), (12.0, 0.25)])
def test_the_type_row_reports_the_size_the_label_lands_at(authored, scale):
    """The type gate's whole claim is that it measures the page and not the
    file: a label is authored at one size and arrives at another. That product
    is the measurement, and it is the one number a reader is asked to trust
    when the row tells them to cut words."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.set_xticks([])
    ax.set_yticks([])          # so the label is the only string in the row
    ax.set_xlabel("x label", fontsize=authored)
    renderer, _ = cf._renderer(fig)
    status, detail = cf.check_type_size(fig, renderer, scale=scale)
    plt.close(fig)
    assert status is False and f"({authored * scale}, 'x label')" in detail, (
        f"a {authored}pt label at scale {scale} should land at "
        f"{authored * scale}pt on the page; the row says {detail!r}")


@pytest.mark.parametrize("authored,scale", [(0.8, 0.5), (1.5, 0.5), (0.6, 1.0)])
def test_the_line_weight_row_reports_the_stroke_the_printer_gets(authored, scale):
    """Same measurement, same reason, on the other artist a page scale moves.
    The remedy is checked with it: the linewidth it names has to be the one
    that clears the floor at this scale, or the row is telling a reader to
    make a change that leaves them under it."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot([0, 1], [0, 1], linewidth=authored)
    status, detail = cf.check_line_weight(fig, scale=scale)
    plt.close(fig)
    assert status is False, "the figure was built to be under the floor"
    assert f"a stroke at {authored * scale:.2f}pt" in detail, (
        f"a {authored}pt stroke at scale {scale} lands at "
        f"{authored * scale:.2f}pt on the page; the row says {detail!r}")
    assert f"at least {cf.LINE_FLOOR_PT / scale:.2f}" in detail


@pytest.mark.parametrize("stacked,share", [(2, 67), (3, 75), (9, 90)])
def test_the_overplotting_row_reports_the_share_of_marks_that_merged(stacked, share):
    """A dozen tests above assert that this row warns. The percentage in it is
    what a reader thins against -- 67% of the marks buried is a different
    figure from 100% -- and it is stated in three of those docstrings without
    being asserted in any of them. One mark is placed clear of the pile so the
    share is a fraction rather than everything."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([0] * stacked + [100], [0] * stacked + [100], s=100)
    _, detail = cf.check_overplotting(fig)
    plt.close(fig)
    assert f"{share}%" in detail, (
        f"{stacked} marks on one point and one clear of them is {share}% "
        f"merged; the row says {detail!r}")


def test_the_contrast_stack_row_reports_the_alpha_levels_it_found():
    """The remedy is "keep to three levels", so the levels are the working
    part of the row: a reader picks which one to drop out of that list. It has
    to be the alphas that were drawn, sorted and deduplicated -- the same value
    twice is one level, not two."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    for alpha in (1.0, 0.8, 0.8, 0.6, 0.4):
        ax.plot([0, 1], [alpha, alpha], alpha=alpha)
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is False and "alpha levels [0.4, 0.6, 0.8, 1.0]" in detail, (
        f"four levels, one of them drawn twice, report {detail!r}")


# --- the colormap kind gate --------------------------------------------------

# Deliberately here and not at the top: every test above imports numpy inside
# the function that needs it, so the file states per test what that test needs.
# This section is the one place several helpers share it.
import numpy as np  # noqa: E402


def heat(cmap, n=24):
    import matplotlib.pyplot as plt
    z = np.add.outer(np.linspace(0, 1, n), np.linspace(0, 1, n))
    fig, ax = plt.subplots()
    ax.imshow(z, cmap=cmap)
    return fig


@pytest.mark.parametrize("cmap", ["viridis", "cividis", "twilight", "RdBu",
                                  "coolwarm", "magma"])
def test_a_legible_colormap_passes(cmap):
    fig = heat(cmap)
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


@pytest.mark.parametrize("cmap", ["jet", "hsv", "rainbow", "nipy_spectral",
                                  "gist_ncar"])
def test_a_rainbow_colormap_fails(cmap):
    fig = heat(cmap)
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is False
    assert cmap in detail


def test_hsv_fails_and_twilight_passes_which_is_the_phase_portrait_case():
    bad, good = heat("hsv"), heat("twilight")
    try:
        assert cf.check_colormap(bad)[0] is False
        assert cf.check_colormap(good)[0] is True
    finally:
        plt.close(bad)
        plt.close(good)


@pytest.mark.parametrize("draw,cmap", [
    ("imshow", "viridis"),
    ("pcolormesh", "magma"),
    ("contourf", "viridis"),
    ("hexbin", "cividis"),
    ("scatter_c", "plasma"),
])
def test_harvest_reaches_every_colormapped_call(draw, cmap):
    import matplotlib.pyplot as plt
    rng = np.random.default_rng(0)
    gx, gy = np.meshgrid(np.linspace(-2, 2, 40), np.linspace(-2, 2, 40))
    z = gx ** 2 + gy ** 2
    fig, ax = plt.subplots()
    if draw == "imshow":
        ax.imshow(z, cmap=cmap)
    elif draw == "pcolormesh":
        ax.pcolormesh(gx, gy, z, cmap=cmap)
    elif draw == "contourf":
        ax.contourf(gx, gy, z, levels=12, cmap=cmap)
    elif draw == "hexbin":
        ax.hexbin(rng.normal(size=300), rng.normal(size=300), cmap=cmap)
    elif draw == "scatter_c":
        ax.scatter(rng.random(20), rng.random(20), c=rng.random(20), cmap=cmap)
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail
    assert cmap in detail, detail


def test_a_figure_with_no_colormapped_artist_says_so_and_passes():
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ax.plot([0, 1, 2], [0, 1, 4])
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True
    assert detail == cf.NOTHING_TO_CHECK + "no colormapped artists"


def test_matplotlib_still_names_an_author_built_colormap_something_we_skip():
    """The version-dependent fact the test below rests on, asked of matplotlib.

    `ANONYMOUS_CMAP_NAMES` is a list of spellings, not one string, because the
    name changes between releases: 3.8.4, 3.9.4 and 3.10.0 say "from_list" and
    3.11.1 says "unnamed". The gate shipped knowing only the 3.11 spelling, so
    on the two CI jobs running older matplotlib every contour drawn with
    explicit colours was classified qualitative and hard-failed, including
    `gallery-field.png`. Every local run was on 3.11 and stayed green.

    So the fact is asserted rather than assumed. If a future matplotlib invents
    a fourth spelling this fails here, naming the new one, instead of silently
    failing every contour figure in the suite.
    """
    import matplotlib
    import matplotlib.pyplot as plt
    import numpy as np
    gx, gy = np.meshgrid(np.linspace(-2, 2, 20), np.linspace(-2, 2, 20))
    fig, ax = plt.subplots()
    ax.contour(gx, gy, gx * gy, levels=3,
               colors=["#000000", "#0a0a0a", "#141414"])
    try:
        names = {artist.get_cmap().name for artist in ax.collections
                 if artist.get_array() is not None}
    finally:
        plt.close(fig)

    assert names, ("matplotlib no longer hands `contour(colors=...)` a "
                   "colormap this can read the name off")
    unknown = names - set(cf.ANONYMOUS_CMAP_NAMES)
    assert not unknown, (
        f"matplotlib {matplotlib.__version__} names an author-built colormap "
        f"{unknown}, which is not in ANONYMOUS_CMAP_NAMES. Every contour drawn "
        "with explicit colours is now classified as a colour encoding")


def test_a_contour_given_explicit_colors_is_not_read_as_a_colormap():
    """The load-bearing half of the harvest guard, and the one the `get_array`
    rule does not cover.

    `contour(colors=[...])` builds a ListedColormap that matplotlib leaves
    anonymously named, and its `get_array()` IS the level values -- so the array
    test alone lets it through. Three near-black contour lines would then be
    classified qualitative and put through all-pairs separation, which they
    fail by construction: they are ONE encoding drawn in one hue with the
    levels labelled, not three categories that have to be told apart by colour.
    Naming is the discrimination that works here -- an author who wrote
    `cmap="viridis"` chose a continuous encoding, and one who wrote
    `colors="black"` chose not to encode in colour at all."""
    import matplotlib.pyplot as plt
    import numpy as np
    gx, gy = np.meshgrid(np.linspace(-2, 2, 50), np.linspace(-2, 2, 50))
    fig, ax = plt.subplots()
    ax.contour(gx, gy, gx * gy, levels=3,
               colors=["#000000", "#0a0a0a", "#141414"])
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True
    assert detail == cf.NOTHING_TO_CHECK + "no colormapped artists"


def test_an_unmapped_scatter_is_not_gated_against_a_ramp_it_never_used():
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    art = ax.scatter([1, 2, 3], [1, 2, 3], color="#0072b2")
    try:
        assert art.get_cmap() is not None
        assert art.get_array() is None
        assert cf.check_colormap(fig) == (True, cf.NOTHING_TO_CHECK + "no colormapped artists")
    finally:
        plt.close(fig)


def test_a_colorbar_does_not_report_its_parents_colormap_twice():
    import matplotlib.pyplot as plt
    z = np.add.outer(np.linspace(0, 1, 12), np.linspace(0, 1, 12))
    fig, ax = plt.subplots()
    im = ax.imshow(z, cmap="viridis")
    fig.colorbar(im, ax=ax)
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True
    assert detail.count("viridis") == 1, detail


def test_a_qualitative_colormap_that_does_not_separate_fails():
    fig = heat("tab10")
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is False
    assert "tab10" in detail
    assert "dE" in detail, detail


def test_a_qualitative_colormap_that_does_separate_passes():
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    basins = ListedColormap(["#e69f00", "#56b4e9", "#009e73"], name="basins")
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots()
    ax.imshow(rng.integers(0, 3, (20, 20)), cmap=basins)
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail
    assert "qualitative" in detail


def test_the_qualitative_route_does_not_apply_the_band_and_chroma_rows():
    """`#f0e442` is deliberately not in this fixture; see the test below it.

    The row under test is the band-and-chroma one, and Okabe-Ito's yellow fails
    a different row for a real reason, so leaving it here would have this test
    go red for something it is not about.
    """
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    okabe = ListedColormap(["#e69f00", "#56b4e9", "#009e73", "#0072b2"],
                           name="okabe4")
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots()
    ax.imshow(rng.integers(0, 4, (20, 20)), cmap=okabe)
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_okabe_ito_yellow_beside_its_orange_misses_the_normal_vision_floor():
    """The 0.8.0 floors' sharpest consequence, and the strongest evidence for
    them that this project has.

    `NORMAL_FLOOR` was derived from Stone, Szafir & Setlur and from a measured
    colour-space bridge, with no reference to any palette. Run against the
    published Okabe-Ito eight-colour set it clears 27 of the 28 pairs and misses
    one: orange `#e69f00` against yellow `#f0e442`, at 20.75 against a floor of
    21.0.

    Yellow is one of the two colours `figure.mplstyle` already leaves out of its
    cycle. The floor was not tuned to produce that answer and the agreement is
    the reason to trust it -- so the result is pinned here rather than sanded off
    by choosing a friendlier fixture, and if a future change makes Okabe-Ito
    clear this floor completely, that is a finding and this is where it lands.
    """
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    okabe = ListedColormap(["#e69f00", "#56b4e9", "#009e73", "#f0e442"],
                           name="okabe4")
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots()
    ax.imshow(rng.integers(0, 4, (20, 20)), cmap=okabe)
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is False, detail
    assert "#e69f00" in detail and "#f0e442" in detail, detail

    import check_palette as cp
    measured = cp.delta_e(cp.hex_to_linear("#e69f00"),
                          cp.hex_to_linear("#f0e442"))
    assert measured == pytest.approx(20.75, abs=0.1), measured
    assert measured < cp.NORMAL_FLOOR

    # The rest of the published set clears the floor it misses.
    rest = ["#56b4e9", "#009e73", "#0072b2", "#d55e00", "#cc79a7", "#000000"]
    worst = min(cp.delta_e(cp.hex_to_linear(a), cp.hex_to_linear(b))
                for i, a in enumerate(["#e69f00", *rest])
                for b in ["#e69f00", *rest][i + 1:])
    assert worst >= cp.NORMAL_FLOOR, (
        f"dropping yellow no longer rescues the set: worst remaining pair "
        f"{worst:.2f} against a floor of {cp.NORMAL_FLOOR}")


def test_a_heatmap_is_not_gated_twice_under_two_different_rules():
    fig = heat("viridis")
    try:
        assert cf._data_colors_by_axes(fig) == {}
        assert cf.check_colormap(fig)[0] is True
    finally:
        plt.close(fig)


def test_the_gate_is_a_row_in_audit_between_contour_dash_and_fonts():
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    try:
        _, rows = cf.audit(fig)
    finally:
        plt.close(fig)
    names = [n for n, _, _ in rows]
    assert len(names) == 21, names
    assert names[names.index("Contour dash") + 1] == "Colormap kind"
    assert names[names.index("Colormap kind") + 1] == "Fonts"


def test_a_jet_heatmap_fails_the_whole_audit():
    fig = heat("jet")
    try:
        ok, rows = cf.audit(fig)
    finally:
        plt.close(fig)
    assert ok is False
    row = next(r for r in rows if r[0] == "Colormap kind")
    assert row[1] is False, row


def test_the_colormap_row_is_not_advisory():
    assert "Colormap kind" not in cf.ADVISORY_GATES


# --- a ramp the author evaluated themselves ----------------------------------
# `jet` sampled with `cmap(i / 5)` and handed to `ax.plot` draws no array, so
# the whole figure passed: nothing array-carrying for Colormap kind, and six
# hues against a ceiling of eight for Series color. The reverse lookup that
# closes it is `cf._sampled_ramp`, and the tests below are in two halves -- the
# defect, then the legitimate figures it must not touch.


def _ramp_lines(name, n=6, lo=0.0, hi=1.0):
    """`n` series drawn in colours sampled off `name`, the way a person does."""
    import matplotlib.pyplot as plt
    cmap = plt.get_cmap(name)
    fig, ax = plt.subplots()
    x = np.linspace(0, 1, 20)
    for i in range(n):
        p = lo if n == 1 else lo + (hi - lo) * i / (n - 1)
        ax.plot(x, x + i, color=cmap(p), label=f"s{i}")
    return fig


def test_a_pre_evaluated_jet_is_caught_though_no_artist_carries_an_array():
    fig = _ramp_lines("jet")
    try:
        assert not [a for a in fig.axes[0].lines
                    if getattr(a, "get_array", lambda: None)() is not None]
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is False, detail
    assert "jet" in detail, detail
    assert "ax0" in detail, detail


def test_the_sampled_ramp_and_the_colormapped_one_reach_the_same_verdict():
    """The equality that says this is one defect and not two rows.

    A `jet` image and six `jet` lines are the same encoding spelled two ways,
    and before this the first failed and the second passed clean.
    """
    drawn = heat("jet")
    sampled = _ramp_lines("jet")
    try:
        assert cf.check_colormap(drawn)[0] is cf.check_colormap(sampled)[0]
    finally:
        plt.close(drawn)
        plt.close(sampled)


def test_a_ramp_sampled_over_part_of_its_span_is_still_a_sampled_ramp():
    """`cmap(np.linspace(0.2, 0.8, 5))` is the other spelling people write."""
    fig = _ramp_lines("jet", n=5, lo=0.2, hi=0.8)
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is False, detail


def test_okabe_ito_series_are_not_read_as_a_sampled_ramp():
    """The false positive that killed the first draft of this check.

    Every categorical ListedColormap matplotlib registers -- `tab10`, `Set2`,
    `Dark2`, and this project's own `okabe_ito` -- classifies `misc` over 256
    samples, because a set of hues chosen to be told apart is not ordered in
    lightness and never was. Matching against them made drawing series in
    Okabe-Ito, the thing the skill tells people to do, fail this row. The
    `CMAP_QUALITATIVE_N` split in `_unorderable_ramps` is what keeps them out,
    and this is the test that fails if it is ever removed.

    An over-fire control, so it is written to pass on a tree without the check
    as well as one with it. A control that only runs one way proves the fix
    fires and nothing about what it spares.
    """
    import matplotlib.pyplot as plt
    okabe = ["#e69f00", "#56b4e9", "#009e73", "#0072b2", "#d55e00", "#cc79a7"]
    fig, ax = plt.subplots()
    x = np.linspace(0, 1, 20)
    for i, c in enumerate(okabe):
        ax.plot(x, x + i, color=c, label=f"s{i}")
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_a_pre_evaluated_viridis_is_not_gated_by_this_row():
    """Only ramps a reader cannot order are matched.

    Pre-evaluating viridis loses the colorbar, which is a real cost, but it is
    not this row's argument and gating it here would fire on every ordered
    single-hue stack in the corpus.
    """
    fig = _ramp_lines("viridis")
    try:
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_two_colors_are_not_enough_to_call_something_a_ramp():
    """Two colours make one step, and one step is evenly spaced by definition,
    so k=2 asks only whether both hues sit somewhere on some ramp. Measured: 17
    of 4000 pairs drawn from the Okabe-Ito/tab10/Set2/Dark2 pool matched. At
    three the same 4000 draws matched nothing, and neither did 4000
    uniform-random sRGB palettes at any size from three to six.
    """
    import matplotlib.pyplot as plt
    cmap = plt.get_cmap("jet")
    from matplotlib.colors import to_hex
    assert cf.RAMP_MIN_STEPS == 3
    assert cf._sampled_ramp([to_hex(cmap(0.0)), to_hex(cmap(1.0))]) is None
    assert cf._sampled_ramp(
        [to_hex(cmap(i / 2)) for i in range(3)]) == "jet"


def test_one_hue_repeated_is_not_a_ramp_piled_at_a_point():
    from matplotlib.colors import to_hex
    import matplotlib.pyplot as plt
    cmap = plt.get_cmap("jet")
    assert cf._sampled_ramp([to_hex(cmap(0.5))] * 4) is None


def test_the_ramps_matched_against_are_continuous_and_unorderable():
    """Pins the candidate set rather than the count: a matplotlib release that
    adds or drops a colormap should not turn this red, but one that lets a
    categorical palette in should.
    """
    import matplotlib as mpl
    import check_palette as cp
    luts = cf._unorderable_ramps()
    assert "jet" in luts and "rainbow" in luts and "hsv" in luts
    for name in ("viridis", "Blues", "RdBu", "tab10", "Set2", "twilight"):
        assert name not in luts, name
    for name in luts:
        cmap = mpl.colormaps[name]
        assert cmap.N >= cp.CMAP_QUALITATIVE_N, name
        floats = [tuple(cmap(i / (cp.CMAP_SAMPLES - 1))[:3])
                  for i in range(cp.CMAP_SAMPLES)]
        assert cp.cmap_kind_rgb(floats) == "misc", name


# --- a gate that raises ------------------------------------------------------
# `audit` catches an exception per gate, so a gate that raises costs its own row
# and the caller keeps the rest. One has raised on a stock figure: the test
# below pins it. These gates read deep matplotlib internals and
# `matplotlib>=3.8` has no upper bound, so another can.


def test_an_unclosed_filled_outline_does_not_break_series_color():
    """`Path.to_polygons` returns a plain list for an unclosed path with no
    codes, and `_area_px` indexed it as an array. A colorbar's outline
    can be one: 13 figures from 8 scripts in the matplotlib 3.11.1 gallery
    lost the row."""
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path as MplPath
    fig, ax = plt.subplots()
    ax.add_patch(PathPatch(MplPath([(0, 0), (1, 0), (1, 1), (0, 1)]),
                           facecolor="#0072B2"))
    ax.plot([0, 1], [0, 1], color="#D55E00")
    fig.canvas.draw()
    polys, filled = cf._area_px(ax.patches[0])
    assert filled and len(polys) == 1
    assert polys[0].shape == (5, 2), "the outline is closed"
    detail = cf.check_series_color(fig)[1]
    assert "2 data hues" in detail, detail
    plt.close(fig)


def _with_broken_gate(monkeypatch, *names):
    """`GATES` with the named gates replaced by ones that raise."""
    def boom(fig, **kwargs):
        raise RuntimeError("simulated matplotlib API change")

    monkeypatch.setattr(cf, "GATES", tuple(
        gate._replace(func=boom) if gate.name in names else gate
        for gate in cf.GATES))


def test_a_raising_gate_does_not_lose_the_other_rows(monkeypatch):
    _with_broken_gate(monkeypatch, "Clipping")
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    ok, rows = cf.audit(fig)
    assert len(rows) == len(cf.GATES), (
        "one raising gate cost the rest of the audit")


def test_a_raising_hard_gate_fails_rather_than_passing(monkeypatch):
    """A gate that measured nothing has not cleared the figure. Reporting it as
    a pass is the green run that quietly stopped checking."""
    _with_broken_gate(monkeypatch, "Clipping")
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    ok, rows = cf.audit(fig)
    row = next(r for r in rows if r[0] == "Clipping")
    assert row[1] is False, row
    assert "RuntimeError" in row[2], row
    assert ok is False


def test_a_raising_advisory_gate_warns_rather_than_failing(monkeypatch):
    """An advisory that crashed says so without gating a build, which is the
    verdict it would have had if it had run and found something."""
    _with_broken_gate(monkeypatch, "Fonts")
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    ok, rows = cf.audit(fig)
    row = next(r for r in rows if r[0] == "Fonts")
    assert row[1] == "warn", row
    assert ok is True, "a crashed advisory gated the build"


def test_the_row_says_the_defect_is_not_in_the_figure(monkeypatch):
    """A reader whose build just turned red should not start by looking at
    their own figure."""
    _with_broken_gate(monkeypatch, "Clipping")
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    _, rows = cf.audit(fig)
    detail = next(r for r in rows if r[0] == "Clipping")[2]
    assert "defect in the checker" in detail, detail


# --- child axes are panels too ----------------------------------------------
#
# `ax.inset_axes` and `secondary_xaxis`/`secondary_yaxis` go through
# `add_child_axes` and never reach `fig.axes`, so a row that walks `fig.axes`
# audits the host and skips the inset; the rows walk `cf._all_axes` instead.
# These build each defect inside `ax.inset_axes` and assert the row that owns
# it is the one that catches it. `mpl_toolkits.axes_grid1.inset_locator.
# inset_axes` goes through `add_axes` and reaches `fig.axes` either way, which
# is why the child-axes route is named exactly in every test below.

def _inset_host(inset=True):
    """A host whose data sits in the lower-left, so an inset in the upper-right
    is over ground rather than over the host's own curve. Otherwise the
    over-fire control fails Text readability on a real collision, which is a
    fact about the test figure rather than about child axes."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    x = np.linspace(0, 1, 50)
    ax.plot(x, 0.35 * x, lw=1.6, color=OKABE[3])
    ax.set_xlim(0, 2.4)
    ax.set_ylim(0, 2.4)
    ax.set_xlabel("Time")
    ax.set_ylabel("Signal")
    sub = ax.inset_axes([0.55, 0.58, 0.4, 0.38]) if inset else None
    return fig, ax, sub


CHILD_AXES_ROWS = [
    "Line weight", "Colormap kind", "Contrast stack", "Form", "Mark ratio",
    "Series color", "Overplotting", "Ink coverage", "Contour dash", "Banking",
]


def test_an_ordinary_inset_fires_none_of_the_rows_that_now_see_it():
    """The over-fire control for the whole section. Teaching ten rows to walk
    child axes is only safe if a well-made inset still passes all ten."""
    fig, ax, sub = _inset_host()
    sub.plot([0, 1, 2], [0, 0.6, 0.2], lw=1.6, color=OKABE[4])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    g = gates(rows)
    assert [r for r in CHILD_AXES_ROWS if g[r] is not True] == []


def test_line_weight_measures_a_hairline_inside_an_inset():
    fig, ax, sub = _inset_host()
    sub.plot([0, 1], [0, 1], lw=0.15, color=OKABE[3])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Line weight"] is False


def test_colormap_kind_sees_a_jet_heatmap_inside_an_inset():
    import numpy as np
    fig, ax, sub = _inset_host()
    sub.imshow(np.arange(64).reshape(8, 8), cmap="jet")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Colormap kind"] is False


def test_contrast_stack_counts_alpha_levels_inside_an_inset():
    fig, ax, sub = _inset_host()
    for v in (0.15, 0.25, 0.35, 0.45, 0.55, 0.65):
        sub.plot([0, 1], [v, v], alpha=v, lw=2, color=OKABE[3])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contrast stack"] is False


def test_form_catches_a_pie_inside_an_inset():
    fig, ax, sub = _inset_host()
    sub.pie([3, 2, 1, 1])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Form"] is False


def test_mark_ratio_measures_a_size_encoded_scatter_inside_an_inset():
    import numpy as np
    rng = np.random.default_rng(0)
    fig, ax, sub = _inset_host()
    sub.scatter(rng.random(20), rng.random(20), s=rng.random(20) * 900 + 4)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Mark ratio"] is False


def test_series_color_counts_hues_inside_an_inset():
    fig, ax, sub = _inset_host()
    for i in range(9):
        sub.plot([0, 1], [i, i], lw=2, color=plt.cm.tab20(i / 20))
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Series color"] is False


def test_an_inset_connector_is_not_a_data_hue():
    """`indicate_inset_zoom` builds its connectors out of `ConnectionPatch`,
    and matplotlib gives each one a facecolor off the property cycle even
    though the shape it draws is a line. Read as a filled area, two connectors
    put the cycle's first hue against the hues the panel actually encodes with.

    Caught on the declared 3.8.4 floor, where the connectors sit in
    `ax.patches`. The number this pins is the count, not a verdict: a hue
    nothing in the figure means must not reach the row at all.
    """
    from matplotlib.patches import ConnectionPatch
    fig, ax, sub = _inset_host()
    for i, color in enumerate(("#472a7a", "#2f6b8e", "#1fa187")):
        ax.plot([0, 1], [i, i], lw=2, color=color)
    indicator = ax.indicate_inset_zoom(sub)
    # The tuple and `InsetIndicator` returns, as in `gallery.broadening`.
    connectors = (indicator[1] if isinstance(indicator, tuple)
                  else indicator.connectors)
    assert any(isinstance(c, ConnectionPatch) for c in connectors), (
        "matplotlib stopped building the connectors out of ConnectionPatch; "
        "this test is measuring nothing")
    for connector in connectors:
        connector.set_visible(True)
        connector.set_facecolor("#e69f00")
    hues = {h for entries in cf._data_colors_by_axes(fig).values()
            for h, _, _ in entries}
    plt.close(fig)
    assert "#e69f00" not in hues, hues


def test_a_thin_inset_indicator_fails_line_weight():
    """A 0.1pt frame and 0.2pt connectors. From matplotlib 3.10 both are drawn
    by an `InsetIndicator` in `ax.artists`, not from `ax.patches`, and the
    gate passed them unmeasured."""
    fig, ax, sub = _inset_host()
    indicator = ax.indicate_inset_zoom(sub, lw=0.1)
    connectors = (indicator[1] if isinstance(indicator, tuple)
                  else indicator.connectors)
    for connector in connectors:
        connector.set_linewidth(0.2)
    status, detail = cf.check_line_weight(fig, scale=1.0)
    plt.close(fig)
    assert status is False, detail
    assert "a Rectangle edge at 0.10pt" in detail, detail
    assert "a ConnectionPatch edge at 0.20pt" in detail, detail


def test_contrast_stack_reads_an_inset_indicator_on_every_matplotlib():
    """The indicator's rectangle is drawn at alpha 0.5. It is in `ax.patches`
    on 3.8.4 and in an `InsetIndicator` from 3.10, and the row read alpha
    levels [0.5, 1.0] on one and [1.0] on the other."""
    fig, ax, sub = _inset_host()
    ax.indicate_inset_zoom(sub)
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert "alpha levels [0.5, 1.0]" in detail, detail


def test_overplotting_measures_a_blob_inside_an_inset():
    import numpy as np
    rng = np.random.default_rng(0)
    fig, ax, sub = _inset_host()
    sub.scatter(rng.normal(size=4000), rng.normal(size=4000), s=16)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Overplotting"] == "warn"


def test_ink_coverage_measures_a_saturated_inset():
    import numpy as np
    fig, ax, sub = _inset_host()
    sub.imshow(np.ones((8, 8)), cmap="Greys", vmin=0, vmax=1)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Ink coverage"] == "warn"


def test_contour_dash_sees_undashed_contours_inside_an_inset():
    import numpy as np
    fig, ax, sub = _inset_host()
    grid = np.linspace(-2, 2, 40)
    X, Y = np.meshgrid(grid, grid)
    sub.contour(X, Y, X ** 2 - Y ** 2, levels=[-2, -1, 0, 1, 2], colors="k")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Contour dash"] == "warn"


def test_banking_measures_the_aspect_of_an_inset():
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([0, 1], [0, 1], lw=1.5)
    sub = ax.inset_axes([0.45, 0.45, 0.5, 0.5])
    # 80, not 40: at 40 the inset is banked within a factor of 0.104, inside
    # the band, and the test is about the inset being read, not the band.
    t = np.linspace(0, 80, 800)
    sub.plot(t, np.sin(t))
    ok, rows = cf.audit(fig)
    plt.close(fig)
    detail = next(d for r, _, d in rows if r == "Banking")
    assert gates(rows)["Banking"] == "warn"
    assert detail.startswith("ax1 "), detail


def test_a_child_axes_does_not_renumber_the_panels_above_it():
    """The `ax{i}` names in the detail strings are `_all_axes` indices, so the
    order has to keep `fig.axes` first. A reader told 'ax1 pie' must find the
    pie in the second panel, not behind an inset that was inserted ahead of
    it."""
    fig, (a, b) = plt.subplots(1, 2, figsize=(7, 3), constrained_layout=True)
    a.plot([0, 1], [0, 1], lw=1.6, color=OKABE[3])
    b.pie([3, 2, 1])
    a.inset_axes([0.6, 0.6, 0.3, 0.3]).plot([0, 1], [0, 1], lw=1.6,
                                            color=OKABE[3])
    ok, rows = cf.audit(fig)
    order = cf._all_axes(fig)
    plt.close(fig)
    assert order[:2] == [a, b]
    assert order[2] not in (a, b)
    detail = next(d for r, _, d in rows if r == "Form")
    assert detail.startswith("ax1 pie"), detail


def test_a_secondary_axis_adds_no_new_fires():
    """A secondary axis is a child axes carrying no data of its own. Walking
    child axes must not turn a pure unit relabel into a finding."""
    fig, ax, _ = _inset_host(inset=False)
    ax.secondary_yaxis("right", functions=(lambda c: c * 2, lambda f: f / 2))
    ok, rows = cf.audit(fig)
    plt.close(fig)
    g = gates(rows)
    assert [r for r in CHILD_AXES_ROWS if g[r] is False] == []


# --- contrast stack: alpha baked into the colour ----------------------------
#
# `get_alpha()` is None whenever opacity was written into an RGBA colour
# rather than passed as a keyword, and the two draw the same pixels. Read as
# 1.0, None reports `alpha levels [1.0]` on a figure where nothing is opaque,
# so the row reads the colour's own alpha.

def test_contrast_stack_reads_alpha_baked_into_an_rgba_colour():
    fig, ax = plt.subplots(figsize=(4, 3))
    for i, a in enumerate([0.2, 0.35, 0.5, 0.65, 0.8, 0.9]):
        ax.plot([0, 1], [i, i], color=(0.1, 0.2, 0.7, a), lw=2)
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is False, detail
    assert "0.35" in detail, detail


def test_a_baked_alpha_and_a_keyword_alpha_agree():
    """The two spellings draw the same pixels, so they have to read the same.
    This is the defect stated as an equality rather than as a verdict."""
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([0, 1], [0, 1], color=(0.1, 0.2, 0.7, 0.4), lw=2)
    baked = cf.check_contrast_stack(fig)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([0, 1], [0, 1], color="#1a33b3", alpha=0.4, lw=2)
    keyword = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert baked == keyword


def test_a_plain_named_colour_still_counts_as_opaque():
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([0, 1], [0, 1], color="C0", lw=2)
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is True, detail
    assert detail == "alpha levels [1.0]"


def test_an_unfilled_patch_does_not_add_a_transparent_level():
    """`fill=False` is the artist saying it does not draw that part, not a
    level the reader has to resolve. Counting the face's alpha of 0 would put
    every unfilled rectangle a step closer to the haze ceiling."""
    fig, ax = plt.subplots(figsize=(4, 3))
    for i in range(3):
        ax.add_patch(plt.Rectangle((i, 0), 0.8, 1, fill=False, ec="k", lw=1.2))
    ax.set_xlim(0, 3)
    ax.set_ylim(0, 1.2)
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is True, detail
    assert detail == "alpha levels [1.0]"


def test_one_translucent_series_against_a_solid_one_still_passes():
    """The over-fire control: a translucent band under an opaque line is the
    ordinary way to draw an interval, and it has a focal point."""
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot([0, 1], [0, 1], color=(0.1, 0.2, 0.7, 0.4), lw=2)
    ax.plot([0, 1], [1, 0], color="k", lw=2)
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is True, detail
    assert "0.4" in detail and "1.0" in detail


# --- the JSON document ------------------------------------------------------

def test_audit_json_reports_the_verdict_audit_reported(clean):
    """The serialiser serialises. It does not re-measure.

    Every row `audit` returned, in order, with the same verdict and the same
    detail string. A document that disagreed with the tuple API would make the
    two routes two answers about one figure, and the printed table a third.
    """
    import json
    ok, rows = cf.audit(clean)
    document = json.loads(cf.audit_json(clean))
    assert document["ok"] is ok
    assert [row["name"] for row in document["rows"]] == [n for n, _, _ in rows]
    assert [row["detail"] for row in document["rows"]] == [d for _, _, d in rows]


def test_audit_json_spells_the_statuses_out(clean):
    """`pass`, `fail` and `warn`, never `True` or `False`.

    Asserted against the self-test figure as well as a clean one, because that
    figure exists to fail several gates and is the only input that puts a `fail`
    in the document without building a defect here to do it.
    """
    import json
    for fig in (clean, cf.self_test_figure()):
        document = json.loads(cf.audit_json(fig))
        statuses = {row["status"] for row in document["rows"]}
        assert statuses <= {"pass", "fail", "warn"}, statuses
        assert document["ok"] == (not any(
            row["status"] == "fail" for row in document["rows"]))
    plt.close("all")


def test_audit_json_records_the_scale_the_gates_ran_at(clean):
    """A verdict without the width it was measured against cannot be read back.

    One figure passes at one venue and fails at another, and both answers are
    true. `scale` is resolved rather than echoed, so it is filled in even when
    the caller passed neither `scale` nor `venue`, and it is `page_scale`'s
    number: a ratio of placed size to authored size, not a length.
    """
    import json
    document = json.loads(cf.audit_json(clean, venue="neurips", name="fig1"))
    inputs = document["inputs"]
    assert inputs["name"] == "fig1"
    assert inputs["venue"] == "neurips"
    assert inputs["content_width_pt"] == cf.VENUE_WIDTH_PT["neurips"]
    assert inputs["scale"] == cf.page_scale(clean, 1.0, "neurips")
    assert inputs["figsize_in"] == list(clean.get_size_inches())


def test_audit_json_records_an_explicit_scale_as_given(clean):
    """`scale` overrides `page_scale` outright, so the document must report the
    override rather than recomputing a number the gates did not use."""
    import json
    document = json.loads(cf.audit_json(clean, scale=2.5))
    assert document["inputs"]["scale"] == 2.5


def test_audit_json_counts_the_context_axes_rather_than_naming_them(clean):
    """Axes are not serialisable and their ids mean nothing to a later reader.

    The count is the part that explains a verdict: whether the run treated any
    panel's fill as a context surface rather than as data ink.
    """
    import json
    bare = json.loads(cf.audit_json(clean))
    assert bare["inputs"]["context_axes"] == 0
    with_context = json.loads(cf.audit_json(clean, context_axes=clean.axes))
    assert with_context["inputs"]["context_axes"] == len(clean.axes)


def test_audit_json_names_the_shared_schema(clean):
    """One `schema` string across both checkers, so a CI step collecting figure
    and palette verdicts reads `ok` and `rows` out of either without asking
    which one wrote the file."""
    import json
    document = json.loads(cf.audit_json(clean))
    assert document["schema"] == cf.AUDIT_SCHEMA
    assert document["tool"] == "check_figure"


def test_audit_json_leaves_the_figure_on_its_authored_dpi(clean):
    """`audit` measures through an Agg canvas at `MEASURE_DPI` and hands the
    figure back as authored. `audit_json` goes through `audit`, so it inherits
    that; this asserts it rather than assuming, because a serialiser that left a
    figure on the measurement dpi would silently change what a later `savefig`
    produced."""
    authored = clean.get_dpi()
    cf.audit_json(clean)
    assert clean.get_dpi() == authored


# --- a 6pt body floor, and an x-height advisory ----------------------------
# The gate is 6pt, the minimum PNAS publishes. Under it, Legge & Bigelow's
# 0.2 degree start of fluent reading, an x-height of 4.0pt at 40cm, is a
# warning: body size is x-height over the font's fraction, so 8pt is 4.38pt
# of x-height in DejaVu Sans and 3.60pt in STIXGeneral. Both fonts ship with
# matplotlib.


def _type_in(family, size_pt, label="Dose (mg)", **rc):
    with plt.rc_context({"font.family": family, **rc}):
        fig, ax = plt.subplots(figsize=(4, 2.4), constrained_layout=True)
        ax.plot([0, 1], [0, 1])
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_xlabel(label, fontsize=size_pt)
        status, detail = cf.check_type_size(fig, cf._renderer(fig)[0],
                                            scale=1.0)
    plt.close(fig)
    return status, detail


def test_the_x_height_fraction_is_read_off_the_font():
    """The fractions the advisory divides by, measured from the `x` glyph."""
    from matplotlib import font_manager as fm
    dejavu = fm.findfont("DejaVu Sans", fallback_to_default=False)
    stix = fm.findfont("STIXGeneral", fallback_to_default=False)
    assert cf.x_height_fraction(dejavu) == pytest.approx(0.547, abs=1e-3)
    assert cf.x_height_fraction(stix) == pytest.approx(0.450, abs=1e-3)


def test_a_font_with_no_x_has_no_fraction():
    """`cmex10` carries no `x`, so it says nothing about x-height."""
    from matplotlib import font_manager as fm
    assert cf.x_height_fraction(
        fm.findfont("cmex10", fallback_to_default=False)) is None


@pytest.mark.parametrize("size_pt, status", [
    (5.9, False), (6.0, "warn"), (8.8, "warn"), (8.9, True)])
def test_six_points_gate_and_the_x_height_warns(size_pt, status):
    """In STIXGeneral 4.0 / 0.450 is 8.89pt: between 6pt and that, the row
    warns rather than fails."""
    assert _type_in("STIXGeneral", size_pt)[0] == status


def test_the_warning_names_the_size_that_clears_it():
    status, detail = _type_in("STIXGeneral", 8.0)
    assert status == "warn", detail
    assert "smallest 8.0pt on page (floor 6.0)" in detail, detail
    assert "set it at 8.9pt as authored, 8.9pt on the page" in detail, detail


def test_the_floor_is_judged_before_rounding():
    """docs/design.md's 8pt label at 750/1008 must still fail."""
    with plt.rc_context({"font.family": "DejaVu Sans"}):
        fig, ax = plt.subplots(figsize=(4, 2.4), constrained_layout=True)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_xlabel("Dose (mg)", fontsize=8)
        status, detail = cf.check_type_size(fig, cf._renderer(fig)[0],
                                            scale=750 / 1008)
    plt.close(fig)
    assert status is False, detail
    assert "5.95" in detail, detail


def test_the_warning_names_a_size_that_clears_every_string():
    """'dose' at 6.5pt DejaVu Sans has the smaller x-height, but 'time' in
    STIXGeneral needs 8.9pt. The fix names the larger need."""
    with plt.rc_context({"font.family": "DejaVu Sans"}):
        fig, ax = plt.subplots(figsize=(4, 2.4), constrained_layout=True)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_xlabel("dose", fontsize=6.5)
        ax.set_ylabel("time", fontsize=8.5, family="STIXGeneral")
        status, detail = cf.check_type_size(fig, cf._renderer(fig)[0],
                                            scale=1.0)
    plt.close(fig)
    assert status == "warn", detail
    assert "set it at 8.9pt as authored" in detail, detail


def test_numerals_are_not_held_to_the_x_height():
    """A digit stands near cap height, not x-height, so a string with no
    lowercase letter gets the body floor alone."""
    assert _type_in("STIXGeneral", 7.0, label="1800")[0] is True
    assert _type_in("STIXGeneral", 7.0, label="DOSE (MG)")[0] is True
    assert _type_in("STIXGeneral", 7.0, label="Dose")[0] == "warn"


def test_a_house_type_floor_still_holds(monkeypatch):
    monkeypatch.setattr(cf, "TYPE_FLOOR_PT", 9.0)
    assert _type_in("DejaVu Sans", 8.0)[0] is False
    assert _type_in("DejaVu Sans", 9.0)[0] is True


def test_under_a_ceiling_the_warning_says_no_larger_size_exists():
    """STIXGeneral's 8.9pt is over Nature's 7pt maximum. The row passes the
    gate and warns, naming the face rather than a size it cannot have."""
    with plt.rc_context({"font.family": "STIXGeneral"}):
        fig = _type_at(7.0, cf.VENUE_WIDTH_PT["nature-column"])
        status, detail = cf.check_type_size(fig, cf._renderer(fig)[0],
                                            venue="nature-column")
    plt.close(fig)
    assert status == "warn", detail
    assert "the 7.0pt maximum allows no larger" in detail, detail


def _math_fraction(label, fontset):
    with plt.rc_context({"font.family": "DejaVu Sans",
                         "mathtext.fontset": fontset}):
        fig = plt.figure()
        t = fig.text(0.1, 0.5, label, fontsize=10)
        frac = cf._x_height_fraction_of(t)
    plt.close(fig)
    return frac


def test_mathtext_is_measured_in_the_font_it_draws_lowercase_in():
    assert _math_fraction(r"$x$", "dejavusans") == pytest.approx(0.547, abs=1e-3)
    assert _math_fraction(r"$x$", "stix") < 0.46


def test_a_symbol_glyph_does_not_set_the_fraction():
    """`\\sum` is drawn from a font with no `x`. It used to drag the string to
    a fallback fraction; it now counts for nothing."""
    assert _math_fraction(r"$\sum x$", "dejavusans") == \
        pytest.approx(0.547, abs=1e-3)
    assert _math_fraction(r"$\sum$", "dejavusans") is None


def test_usetex_text_is_not_measured():
    fig = plt.figure()
    t = fig.text(0.1, 0.5, "x", usetex=True)
    assert cf._x_height_fraction_of(t) is None
    plt.close(fig)


@pytest.mark.parametrize("family, size", [
    ("DejaVu Sans", 7.4), ("STIXGeneral", 8.9), ("STIX Two Text", 8.5),
    ("Helvetica", 7.7)])
def test_the_sizes_the_docs_quote(family, size):
    """The body size that clears the x-height advisory, as `gates.md` and the
    style guide quote it. The last two are system fonts and skip where
    absent."""
    import math
    from matplotlib import font_manager as fm
    path = None
    try:
        path = fm.findfont(family, fallback_to_default=False)
    except ValueError:
        # Family not available without fallback on this system; skip below.
        path = None
    if path is None:
        pytest.skip(f"{family} is not installed")
    frac = cf.x_height_fraction(path)
    assert math.ceil(round(cf.XHEIGHT_FLOOR_PT / frac * 10, 6)) / 10 == size


# --- invariances: a verdict is a property of the figure as drawn -------------
#
# Each test below pins a property the 2026-10-19 review found violated: the
# verdict moved with something the reader never sees (draw order, vertex
# density) or contradicted the remedy the row itself prints. Each comes with
# the control that keeps the fix from passing by switching the gate off.

# tab10's orange and green: dE 1.6 under protanopia, against `CVD_TARGET`.
CVD_PAIR = ("#ff7f0e", "#2ca02c")
# Okabe-Ito orange and yellow: clear `CVD_TARGET`, miss `NORMAL_FLOOR` at 20.8.
NORMAL_PAIR = ("#e69f00", "#f0e442")


def _three_lines(order, legend, crossing):
    """Orange, blue and green lines, drawn in `order`. Orange and green are the
    CVD failure and blue clears both; with `crossing` the lines meet, without
    it they are parallel and far apart."""
    import numpy as np
    x = np.linspace(0.0, 1.0, 50)
    shapes = ({"#ff7f0e": x, "#1f77b4": 0.95 + 0 * x, "#2ca02c": 1.0 - x}
              if crossing else
              {"#ff7f0e": 0 * x, "#1f77b4": 1 + 0 * x, "#2ca02c": 2 + 0 * x})
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    for c in order:
        ax.plot(x, shapes[c], color=c, label=c)
    if legend:
        ax.legend()
    else:
        for c in order:
            ax.text(1.02, float(shapes[c][-1]), c, fontsize=8)
    return fig


def _series_color(fig):
    ok, rows = cf.audit(fig)
    plt.close(fig)
    return gates(rows)["Series color"]


def test_a_legend_gates_every_pair_whatever_the_draw_order():
    """A legend asks the reader to identify each line against a swatch, which
    is every pair, not neighbours in a list the reader never sees. Before, the
    same figure passed or failed depending on which series was plotted
    second."""
    import itertools
    verdicts = {order: _series_color(_three_lines(order, legend=True,
                                                  crossing=False))
                for order in itertools.permutations(
                    ("#ff7f0e", "#1f77b4", "#2ca02c"))}
    assert set(verdicts.values()) == {False}, verdicts


def test_crossing_lines_are_neighbours_on_the_page():
    """Without a legend the reader still has to tell two strokes apart where
    they meet. Orange and green cross here with blue drawn between them."""
    fig = _three_lines(("#ff7f0e", "#1f77b4", "#2ca02c"), legend=False,
                       crossing=True)
    assert _series_color(fig) is False


def test_directly_labelled_lines_that_never_meet_keep_the_adjacent_rule():
    """The control. No legend and no contact: the non-adjacent pair is never
    compared, by swatch or on the page, so the adjacent rule still applies."""
    fig = _three_lines(("#ff7f0e", "#1f77b4", "#2ca02c"), legend=False,
                       crossing=False)
    assert _series_color(fig) is True


def _two_lines(colors, styles):
    import numpy as np
    x = np.linspace(0.0, 1.0, 12)
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    for k, (c, (ls, marker)) in enumerate(zip(colors, styles)):
        ax.plot(x, x * (k + 1), color=c, ls=ls, marker=marker, label=c)
    ax.legend()
    return fig


def test_a_second_channel_carries_a_pair_under_the_cvd_target():
    """`CVD_TARGET`'s own comment: below it, secondary encoding is mandatory.
    A pair that carries it - distinct dash and distinct marker - has done what
    the row's [FIX] asks, and failing it anyway contradicts the row."""
    ok = _series_color(_two_lines(CVD_PAIR, [("-", "o"), ("--", "s")]))
    assert ok is not False


def test_the_same_pair_without_a_second_channel_still_fails():
    ok = _series_color(_two_lines(CVD_PAIR, [("-", None), ("-", None)]))
    assert ok is False


def test_no_second_channel_excuses_the_normal_vision_floor():
    """`NORMAL_FLOOR` is the hard floor: "no secondary encoding excuses it"."""
    from check_palette import check
    _, rows = check(list(NORMAL_PAIR))
    status = gates(rows)
    assert status["CVD separation (adjacent)"] is True
    assert status["Normal-vision floor (adjacent)"] is False
    ok = _series_color(_two_lines(NORMAL_PAIR, [("-", "o"), ("--", "s")]))
    assert ok is False


def _subdivided(x, y, k):
    """The same polyline with every segment split into `k` equal pieces: the
    stroke on the page is identical, only the vertex count changes."""
    import numpy as np
    t = np.linspace(0.0, 1.0, k, endpoint=False)
    xs = np.concatenate([x[:-1, None] + np.diff(x)[:, None] * t, ], axis=None)
    ys = np.concatenate([y[:-1, None] + np.diff(y)[:, None] * t, ], axis=None)
    return np.append(xs, x[-1]), np.append(ys, y[-1])


@pytest.mark.parametrize("k", [1, 10, 100])
def test_banking_does_not_depend_on_how_finely_a_stroke_is_sampled(k):
    """Splitting every segment into k equal pieces leaves the drawn stroke and
    its length unchanged, so the factor must not move. A rise cull in pixels,
    under the median slope this replaced, made it move: at k=100 every segment
    rose under half a pixel, all were culled, and the panel the gate exists
    for read "no line panel"."""
    fig, x, y = _alternating_rates((2.4, 5.2))
    plt.close(fig)
    xs, ys = _subdivided(x, y, k)
    fig, ax = plt.subplots(figsize=(2.4, 5.2), dpi=150)
    ax.plot(xs, ys, lw=1.2)
    ax.set_xlim(x.min(), x.max())
    ax.set_ylim(0, 1)
    fig.canvas.draw()
    factor = cf._banking_factor(ax)
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert factor is not None
    base = _alternating_rates((2.4, 5.2))[0]
    want = cf._banking_factor(base.axes[0])
    plt.close(base)
    assert factor == pytest.approx(want, rel=1e-6)
    assert gates(rows)["Banking"] == "warn"


def test_a_repeated_label_on_panels_that_cannot_share_a_scale_is_not_redundant():
    """`sharey` on 0-1 and 0-1000 would flatten one panel to a line. The tick
    half of the row already keys on limits and scale for this reason; the label
    half has to as well, or it prints a remedy that destroys the figure."""
    fig, (a, b) = plt.subplots(1, 2, figsize=(8, 3), constrained_layout=True)
    a.plot([0, 1], [0, 1])
    b.plot([0, 1], [0, 1000])
    for ax in (a, b):
        ax.set_ylabel("Accuracy")
    ok, rows = cf.audit(fig)
    plt.close(fig)
    assert gates(rows)["Axis redundancy"] is True


# --- second review round: what the first round's fixes broke -----------------
#
# A code review of the invariance round found each of these on its own diff.
# Each test failed before its fix.

def test_banking_still_warns_on_a_panel_flat_throughout():
    """A line banked too flat everywhere is the finding. Under the median
    slope's cull it was culled to nothing and read "no line panel", so the
    flatter the panel the less the gate said."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(6, 4))
    x = np.arange(9.0)
    ax.plot(x, 0.0132 * x)
    ax.set_ylim(-5, 5)
    status, detail = cf.check_banking(fig)
    plt.close(fig)
    assert status == "warn" and "taller" in detail, detail


def test_banking_reads_an_unplaceable_log_value_as_a_gap():
    """matplotlib clips it to a far-off number. The panel was "368x wider"."""
    import numpy as np
    x = np.linspace(0.0, 1.0, 40)
    y = np.exp(3 * np.sin(6 * x))
    factors = []
    for hole in (0.0, -1.0, np.nan):
        fig, ax = plt.subplots(figsize=(4, 3))
        z = y.copy()
        z[[10, 25]] = hole
        ax.plot(x, z)
        ax.set_yscale("log")
        ax.set_ylim(0.01, 100)
        fig.canvas.draw()
        factors.append(cf._banking_factor(ax))
        plt.close(fig)
    assert factors == pytest.approx([factors[-1]] * 3)
    assert 0.1 < factors[-1] < 10


def test_banking_keeps_a_line_with_a_repeated_x():
    """One repeated value turned the row into "nothing to check". A vertical
    rule has no run at all and stays out."""
    import numpy as np
    x = np.linspace(0.0, 1.0, 40)
    found = []
    for xs in (x, np.where(x == x[20], x[19], x), np.zeros(40)):
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.plot(xs, x ** 2)
        fig.canvas.draw()
        found.append(cf._banking_factor(ax))
        plt.close(fig)
    assert found[1] == pytest.approx(found[0], rel=0.05)
    assert found[2] is None


def test_overplotting_ignores_a_hidden_scatter():
    import numpy as np
    verdicts = []
    for visible in (True, False):
        fig, ax = plt.subplots(figsize=(3, 3))
        pts = np.random.default_rng(0).normal(size=(2, 600))
        ax.scatter(*pts, s=80, visible=visible)
        cf._renderer(fig)
        verdicts.append(cf.check_overplotting(fig)[0])
        plt.close(fig)
    assert verdicts == ["warn", True]


def test_the_pie_and_3d_cases_name_a_fix():
    fig = plt.figure(figsize=(6, 3))
    pie, solid = fig.add_subplot(121), fig.add_subplot(122, projection="3d")
    pie.pie([1, 2, 3])
    solid.plot([0, 1], [0, 1], [0, 1])
    status, detail = cf.check_form(fig)
    plt.close(fig)
    assert status is False and detail.count("  [FIX] ") == 2, detail


def test_the_placed_fraction_warning_names_a_fix():
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.set_xlabel("Label", fontsize=12)
    r, _ = cf._renderer(fig)
    status, detail = cf.check_type_size(fig, r, scale=1.0, placed_frac=0.3)
    plt.close(fig)
    assert status == "warn" and "  [FIX] author at the width" in detail, detail


def test_banking_drops_a_constant_reference_line():
    """The control. A line with no rise is Heer & Agrawala's slopeless line,
    which the aspect cannot bank, so a horizontal reference line beside a
    banked curve leaves the panel banked."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 4))
    x = np.linspace(0.0, 1.0, 20)
    ax.plot(x, x)
    ax.plot(x, 0 * x + 0.5)
    status, detail = cf.check_banking(fig)
    plt.close(fig)
    assert status is True, detail


def _borrowed_scale(second, prepare=lambda ax: None, column=False):
    fig, (a, b) = plt.subplots(*((2, 1) if column else (1, 2)), figsize=(6, 4),
                               constrained_layout=True)
    for ax, lim in ((b, (0, 1)), (a, second)) if column else ((a, (0, 1)), (b, second)):
        ax.plot([0, 1], [0.2, 0.8])
        (ax.set_xlim if column else ax.set_ylim)(*lim)
        (ax.set_ylabel if column else ax.set_xlabel)(f"own {lim}")
    hides = a if column else b
    hides.tick_params(**{"labelbottom" if column else "labelleft": False})
    prepare(hides)
    r, _ = cf._renderer(fig)
    try:
        return cf.check_redundancy(fig, r)
    finally:
        plt.close(fig)


@pytest.mark.parametrize("column", [False, True])
def test_hidden_tick_labels_have_to_match_the_neighbours_scale(column):
    """A panel with no numbers is read on the numbers beside it."""
    status, detail = _borrowed_scale((0, 2), column=column)
    axis = "x" if column else "y"
    assert status is False and f"hides its {axis} tick labels" in detail, detail
    assert "one set of limits" in detail, detail
    assert _borrowed_scale((0, 1), column=column)[0] is True
    assert _borrowed_scale((0, 1.005), column=column)[0] is True


@pytest.mark.parametrize("prepare", [
    lambda ax: ax.set_yticks([]),
    lambda ax: ax.tick_params(left=False),
    lambda ax: ax.set_ylabel("Density (a.u.)"),
    lambda ax: ax.tick_params(labelright=True),
    lambda ax: ax.set_axis_off(),
], ids=["no ticks", "no marks", "own title", "labels at right", "axis off"])
def test_a_panel_that_borrows_no_scale_is_left_alone(prepare):
    status, detail = _borrowed_scale((0, 2), prepare)
    assert status is True, detail


@pytest.mark.parametrize("own_axes", [False, True])
def test_a_colorbar_does_not_lend_its_scale(own_axes):
    """Drawn into the caller's axes it has no `<colorbar>` label. Read as a
    panel, it failed three of matplotlib's `axes_grid1` examples."""
    fig, (ax, cax) = plt.subplots(1, 2, figsize=(5, 3), constrained_layout=True)
    im = ax.imshow([[0, 50], [70, 100]], aspect="auto")
    ax.tick_params(labelleft=False)
    if own_axes:
        fig.colorbar(im, cax=cax)
    else:
        cax.remove()
        fig.colorbar(im)
    r, _ = cf._renderer(fig)
    status, detail = cf.check_redundancy(fig, r)
    plt.close(fig)
    assert status is True, detail


def test_autoscaled_panels_naming_one_quantity_are_still_redundant():
    """Keying on exact float limits stopped the label half firing on the
    commonest small multiple: two panels autoscaled a few hundredths apart."""
    fig, (a, b) = plt.subplots(1, 2, figsize=(5, 2.4), constrained_layout=True)
    a.plot([0, 1], [0.10, 0.95])
    b.plot([0, 1], [0.12, 0.97])
    for ax in (a, b):
        ax.set_ylabel("Accuracy")
    r, _ = cf._renderer(fig)
    status, detail = cf.check_redundancy(fig, r)
    plt.close(fig)
    assert status is False and "ylabel 'Accuracy'" in detail, detail


# --- where SHARE_SPAN_RATIO_MAX sits ------------------------------------------
#
# The corpus cannot see this constant: no figure in it has two panels naming
# one quantity in a row or column. These cases are the evidence instead. Each is
# two autoscaled panels labelled "Value"; the number is the ratio
# `_largest_sharable` compares. Cases between 1.6 and 4.0 (0-1 beside 0-2,
# 0-2.5 or 0-3) are left out: whether `sharey` should take that much is the
# judgement the constant makes.

SHARE_SPAN_CASES = [
    # (data spans, log, should fire)        ratio
    (((0.10, 0.95), (0.12, 0.97)), False, True),    # 1.02, autoscale jitter
    (((0.2, 1.0), (0.3, 1.2)), False, True),        # 1.23, two loss curves
    (((1, 100), (10, 1000)), True, True),           # 1.45, a decade apart
    (((0, 50), (0, 80)), False, True),              # 1.60, two regions
    (((0, 1), (0, 4)), False, False),               # 4.00
    (((0, 1), (0.4, 0.6)), False, False),           # 5.00, a zoomed panel
    (((1, 10), (1, 1e6)), True, False),             # 6.00 decades
    (((0, 1), (0, 10)), False, False),              # 10.0
    (((20, 25), (80, 85)), False, False),           # 11.9, two regimes
]


@pytest.mark.parametrize("spans,log,fires", SHARE_SPAN_CASES)
def test_the_share_span_ratio_separates_the_adversarial_set(spans, log, fires):
    fig, axes = plt.subplots(1, 2, figsize=(4.4, 2.4), constrained_layout=True)
    for ax, (lo, hi) in zip(axes, spans):
        ax.plot([0, 1], [lo, hi])
        if log:
            ax.set_yscale("log")
        ax.set_ylabel("Value")
    (l1, h1), (l2, h2) = (sorted(ax.yaxis.get_transform().transform(
        ax.get_ylim())) for ax in axes)
    ratio = (max(h1, h2) - min(l1, l2)) / min(h1 - l1, h2 - l2)
    r, _ = cf._renderer(fig)
    status, detail = cf.check_redundancy(fig, r)
    plt.close(fig)
    # The bracket the `SHARE_SPAN_RATIO_MAX` comment quotes.
    assert ratio <= 1.6 + 1e-9 if fires else ratio >= 4.0 - 1e-9, ratio
    assert ("ylabel 'Value'" in detail) is fires, detail


def test_same_process_small_multiples_mostly_share_at_the_ratio():
    """Panels drawn from one stationary process should share an axis. Across
    900 seeded figures of 2 to 6 panels and 10 to 100 points, 3 join no pair
    at 2.0, and none at 2.5. A random walk is not stationary and is not here:
    its panels' ranges differ for real."""
    import numpy as np
    from matplotlib.figure import Figure
    rng = np.random.default_rng(0)
    draws = (lambda n: rng.normal(0, 1, n),
             lambda n: rng.lognormal(0, 1, n),
             lambda n: rng.poisson(40, n))
    missed = {2.0: 0, 2.5: 0}
    for i, draw in enumerate(draws):
        for k in (2, 3, 4, 6):
            for n in (10, 30, 100):
                for _ in range(25):
                    axes = Figure().subplots(1, k)
                    for ax in axes:
                        ax.plot(np.arange(n), draw(n))
                        if i == 1:
                            ax.set_yscale("log")
                    for t in missed:
                        with pytest.MonkeyPatch.context() as mp:
                            mp.setattr(cf, "SHARE_SPAN_RATIO_MAX", t)
                            missed[t] += cf._largest_sharable(list(axes), "y") < 2
    assert missed == {2.0: 3, 2.5: 0}


def test_the_same_circle_from_scatter_and_plot_is_one_marker():
    """`scatter(marker="o")` and `plot(..., "o")` draw the same circle. Read
    as two markers, they excused a dE 1.6 pair as carried by a second
    channel the reader cannot see."""
    import numpy as np
    x = np.linspace(0.0, 1.0, 8)
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter(x, x, color=CVD_PAIR[0], marker="o", label="a")
    ax.plot(x, 1 - x, "o", color=CVD_PAIR[1], label="b")
    assert _series_color(fig) is False


def test_a_vertical_rule_that_crosses_a_line_is_compared_with_it():
    """`axvline` draws in a blended transform. Read through `transData`, its
    stroke spanned data y 0 to 1 instead of the panel, and the crossing with
    the orange diagonal was missed."""
    import numpy as np
    x = np.linspace(0.0, 10.0, 50)
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot(x, x, color=CVD_PAIR[0])
    ax.plot(x, 0 * x + 9.5, color="#1f77b4")
    ax.axvline(5, color=CVD_PAIR[1])
    assert _series_color(fig) is False


def test_a_hidden_legend_does_not_change_which_pairs_are_compared():
    """A legend the reader never sees is not a key the reader matches against.
    `legend().set_visible(False)` must leave the verdict where no legend
    leaves it."""
    verdicts = []
    for hide in (False, True):
        fig = _three_lines(("#ff7f0e", "#1f77b4", "#2ca02c"), legend=hide,
                           crossing=False)
        if hide:
            fig.axes[0].get_legend().set_visible(False)
        verdicts.append(_series_color(fig))
    assert verdicts == [True, True]


def test_the_series_fix_names_only_channels_the_row_reads():
    """The row reads dash, marker, hatch and mark type. A [FIX] that sends the
    author to direct labels sends them to a change that leaves a legended
    panel failing."""
    fig = _two_lines(CVD_PAIR, [("-", None), ("-", None)])
    ok, rows = cf.audit(fig)
    plt.close(fig)
    detail = next(d for n, s, d in rows if n == "Series color")
    fix = detail.split("[FIX]", 1)[1]
    assert "direct label" not in fix
    assert all(w in fix for w in ("dash", "marker", "hatch")), fix


def test_tab10_orange_and_green_read_as_the_prose_says():
    """`check_series_color`'s docstring, SKILL.md and design.md quote this
    pair. The row reports the worst dichromacy model, Machado's."""
    from check_palette import check
    detail = dict((n, d) for n, _, d in check(list(CVD_PAIR))[1])[
        "CVD separation (adjacent)"]
    assert "dE 1.6 (protan at severity 1.0, Machado)" in detail, detail


def test_series_contact_is_the_densifier_spacing_and_not_configurable():
    """Two strokes crossing between vertices are at most the vertex spacing
    apart at the nearest vertex pair, so the slack has to be that spacing."""
    import numpy as np
    pts = np.array([[0.0, 0.0], [997.0, 13.0], [1500.0, -400.0]])
    dense = cf._densify_px(pts)
    assert np.hypot(*np.diff(dense, axis=0).T).max() <= cf.SERIES_CONTACT_PX
    assert "SERIES_CONTACT_PX" in cf.NOT_CONFIGURABLE


def _rings(n):
    """Two concentric rings of `n` vertices each, 10px apart everywhere, so
    nothing meets at a 3px tolerance. Most of the outer ring lies inside the
    inner ring's bounding box, so the prefilter cannot answer for the search."""
    import numpy as np
    t = np.linspace(0.0, 2 * np.pi, n)
    ring = np.column_stack([np.cos(t), np.sin(t)])
    return 100 * ring + 500, 90 * ring + 500


def test_the_numpy_contact_path_agrees_with_scipy(monkeypatch):
    import numpy as np
    pytest.importorskip("scipy")
    rng = np.random.default_rng(0)
    cases = [_rings(400)]
    for _ in range(40):
        a = np.cumsum(rng.normal(0, 3, (300, 2)), axis=0) + 300
        b = np.cumsum(rng.normal(0, 3, (300, 2)), axis=0) + 300
        cases.append((a, b))
    want = [cf._StrokeGaps([a, b]).gap(0, 1, 3.0) for a, b in cases]
    _without_scipy(monkeypatch)
    got = [cf._StrokeGaps([a, b]).gap(0, 1, 3.0) for a, b in cases]
    np.testing.assert_allclose(got, want, rtol=1e-12)
    assert np.isfinite(want).any() and np.isinf(want).any()


def test_the_numpy_contact_path_is_memory_bounded(monkeypatch):
    """`check_overplotting`'s fallback is capped by `GRID_PAIR_CAP`; this one
    built a (256, len(b), 2) block per chunk, 1.7GB on noisy lines."""
    import tracemalloc
    a, b = _rings(100_000)
    _without_scipy(monkeypatch)
    tracemalloc.start()
    try:
        assert cf._StrokeGaps([a, b]).gap(0, 1, 3.0) == float("inf")
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 200 * 2**20, f"peak {peak / 2**20:.0f} MiB"


# --- the gallery reaches each way a pair is chosen ---------------------------
#
# `check_series_color` picks the pairs it compares before it compares any
# (`_gated_pairs`), and a pair under `CVD_TARGET` passes when a second channel
# carries it. `gallery-classifiers`, `-abundance`,
# `-dose-response` and `-interrupted` exist so the corpus sweep reaches each.
# Each test names the pair and shows the path is what put it there.

def _gallery_figure(name):
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "examples"))
    import gallery
    gallery.OUT = None
    return getattr(gallery, name)()


def _gated(ax):
    distinct = list(dict.fromkeys(
        h for h, _, _ in cf._data_colors_by_axes(ax.figure)[ax]))
    pairs = cf._gated_pairs(ax, distinct, cf._data_artists(ax))
    return {frozenset((distinct[i], distinct[j])) for i, j in pairs}


def test_the_roc_legend_gates_both_pairs_stone_disagrees_on():
    fig = _gallery_figure("classifiers")
    ax = fig.axes[0]
    gated = _gated(ax)
    ax.get_legend().remove()
    unkeyed = _gated(ax)
    plt.close(fig)
    for pair in ({"#0072b2", "#cc79a7"}, {"#009e73", "#cc79a7"}):
        assert frozenset(pair) in gated, gated
    # Without the legend every pair is still compared: every ROC curve runs
    # from (0, 0) to (1, 1), so each touches every other. The legend is the
    # deciding path in `abundance`, below, not here.
    assert unkeyed == gated, unkeyed


def test_the_figure_legend_is_what_compares_blue_with_purple():
    fig = _gallery_figure("abundance")
    pair = frozenset({"#0072b2", "#cc79a7"})
    keyed = [_gated(ax) for ax in fig.axes]
    fig.legends[0].remove()
    unkeyed = [_gated(ax) for ax in fig.axes]
    plt.close(fig)
    assert all(pair in g for g in keyed), keyed
    assert not any(pair in g for g in unkeyed), unkeyed


def test_the_red_green_pair_passes_only_as_carried_by_a_second_channel():
    fig = _gallery_figure("dose_response")
    status, detail = cf.check_series_color(fig)
    # Control: the same hues with the markers and dashes taken away.
    for line in fig.axes[0].lines:
        line.set_marker("None")
        line.set_linestyle("-")
    bare, bare_detail = cf.check_series_color(fig)
    plt.close(fig)
    assert status is True, detail
    assert "dE 5.2 (deutan" in detail and "carried by a second channel" in detail
    assert bare is False, bare_detail


def test_contact_compares_the_rule_change_with_the_series():
    fig = _gallery_figure("interrupted")
    ax = fig.axes[0]
    distinct = list(dict.fromkeys(
        h for h, _, _ in cf._data_colors_by_axes(fig)[ax]))
    observed, rule = distinct.index("#0072b2"), distinct.index("#cc79a7")
    gated = _gated(ax)
    plt.close(fig)
    assert abs(observed - rule) > 1, distinct
    assert frozenset({"#0072b2", "#cc79a7"}) in gated, gated


# --- the series-colour row reads numbers, not strings ------------------------

def _two_series():
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0, 1], [0, 1], color=CVD_PAIR[0], label="a")
    ax.plot([0, 1], [1, 0], color=CVD_PAIR[1], label="b")
    ax.legend()
    return fig


def test_series_color_does_not_parse_check_palettes_detail_strings(monkeypatch):
    """`_separation` regex-parsed dE and tritan out of `check`'s prose, so a
    rewording of a detail string would have moved a verdict."""
    cp = cf._sibling("check_palette")
    fig = _two_series()
    expected = cf.check_series_color(fig)

    def no_check(*args, **kwargs):
        raise AssertionError("check_series_color called check_palette.check")
    monkeypatch.setattr(cp, "check", no_check)
    got = cf.check_series_color(fig)
    plt.close(fig)
    assert got == expected


def test_series_color_harvests_each_panel_once(monkeypatch):
    fig, axes = plt.subplots(1, 2, figsize=(4, 2))
    for ax in axes:
        ax.plot([0, 1], [0, 1], color=CVD_PAIR[0])
        ax.plot([0, 1], [1, 0], color=CVD_PAIR[1])
    calls = []
    real = cf._data_artists
    monkeypatch.setattr(cf, "_data_artists",
                        lambda ax: calls.append(ax) or real(ax))
    cf.check_series_color(fig)
    plt.close(fig)
    assert len(calls) == len(axes), calls


# --- third review round: what the second round's fixes left -------------------
#
# A code review of `main...review-invariances` found each of these. Each test
# failed before its fix.

_ORANGE_BLUE_GREEN = ("#ff7f0e", "#1f77b4", "#2ca02c")


def _clouds(order):
    """Three interleaved marker-only clouds drawn with `plot`, no legend."""
    import numpy as np
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    for c in order:
        ax.plot(rng.random(200), rng.random(200), "o", ms=2, color=c)
    return fig


def test_marker_only_plot_clouds_gate_every_pair_whatever_the_draw_order():
    """`plot(x, y, "o")` puts every series beside every other, as `scatter`
    does. Read as neither, orange beside green was compared only when they were
    neighbours in the plot calls."""
    import itertools
    verdicts = {order: _series_color(_clouds(order))
                for order in itertools.permutations(_ORANGE_BLUE_GREEN)}
    assert set(verdicts.values()) == {False}, verdicts


@pytest.mark.parametrize("crossing", [False, True])
def test_unkeyed_lines_get_one_verdict_in_every_draw_order(crossing):
    """Lines are compared where their strokes meet, never by draw order. Flat
    lines that never touch passed with blue plotted second and failed with
    green plotted second."""
    import itertools
    verdicts = {order: _series_color(_three_lines(order, legend=False,
                                                  crossing=crossing))
                for order in itertools.permutations(_ORANGE_BLUE_GREEN)}
    assert set(verdicts.values()) == {crossing is False}, verdicts


# Okabe-Ito blue bars beside `NORMAL_PAIR`: an orange bar and a yellow line.
_BARS_AND_LINE = ("#e69f00", "#0072b2", "#f0e442")


def _bars_and_line(order, line_y):
    """Orange and blue bars and a yellow line at height `line_y`, drawn in
    `order`, no legend."""
    import numpy as np
    x = np.linspace(-0.5, 1.5, 30)
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    for c in order:
        if c == "#f0e442":
            ax.plot(x, 0 * x + line_y, color=c)
        else:
            ax.bar([_BARS_AND_LINE.index(c)], [1.0], color=c)
    ax.set_ylim(0, 2)
    return fig


@pytest.mark.parametrize("line_y,fails", [(0.5, True), (1.8, False)])
def test_a_line_is_compared_with_the_areas_it_crosses(line_y, fails):
    """A line through the orange bar is beside it on the page whatever the
    plot calls' order. Mark type does not excuse `NORMAL_FLOOR`. The control
    line runs clear above both bars."""
    import itertools
    verdicts = {order: _series_color(_bars_and_line(order, line_y))
                for order in itertools.permutations(_BARS_AND_LINE)}
    assert set(verdicts.values()) == {not fails}, verdicts


def _panels(spans):
    from matplotlib.figure import Figure
    axes = Figure().subplots(1, len(spans))
    for ax, (lo, hi) in zip(axes, spans):
        ax.set_ylim(lo, hi)
    return list(axes)


def test_sharable_panels_are_judged_as_a_group_not_a_chain():
    """0-1 beside 0-2 and 0-2 beside 0-4 each fit `SHARE_SPAN_RATIO_MAX`, but
    one axis over all three squashes 0-1 to a quarter of its height. A chain
    of pairwise joins counted all three."""
    assert cf.SHARE_SPAN_RATIO_MAX == 2.0
    assert cf._largest_sharable(_panels([(0, 1), (0, 2), (0, 4)]), "y") == 2
    assert cf._largest_sharable(_panels([(0, 1), (0, 1.5), (0, 2)]), "y") == 3


def test_an_older_vendored_check_palette_warns_instead_of_raising(monkeypatch):
    """`_sibling` exists for files vendored one at a time. A `check_palette.py`
    from before `pair_separation` is a sibling that cannot answer, not a crash
    in `audit`."""
    cp = cf._sibling("check_palette")
    monkeypatch.delattr(cp, "pair_separation")
    fig = _two_series()
    status, detail = cf.check_series_color(fig)
    plt.close(fig)
    assert status == "warn" and "pair_separation" in detail, detail


@pytest.mark.parametrize("dashes,carried", [
    (((0, (4, 2)), (0, (1, 1))), True),
    (("--", (0, (1, 1))), True),
    (((0, (1, 1)), (0, (1, 1))), False),
    # The same dash shifted along the line reads as the same dash.
    (((0, (4, 2)), (2, (4, 2))), False),
])
def test_custom_dash_patterns_are_compared_as_drawn(dashes, carried):
    """`get_linestyle()` reports every dash tuple as '--', so two visibly
    different dashes read as one channel."""
    ok = _series_color(_two_lines(CVD_PAIR, [(d, None) for d in dashes]))
    assert (ok is not False) is carried


def _bank(draw):
    fig, ax = plt.subplots(figsize=(4, 3), dpi=100)
    draw(ax)
    fig.canvas.draw()
    factor = cf._banking_factor(ax)
    plt.close(fig)
    return factor


def test_banking_does_not_bridge_a_gap_in_a_line():
    """A NaN run is a gap on the page. Dropping the NaNs and then differencing
    banked an invented segment across it."""
    import numpy as np
    x = np.linspace(0.0, 1.0, 100)
    y = np.sin(6 * x) * x
    gappy = y.copy()
    gappy[40:60] = np.nan

    def one(ax):
        ax.plot(x, gappy)
        ax.set_ylim(-1, 1)

    def two(ax):
        ax.plot(x[:40], y[:40], color="C0")
        ax.plot(x[60:], y[60:], color="C0")
        ax.set_ylim(-1, 1)

    assert _bank(one) == pytest.approx(_bank(two), rel=1e-6)


def test_banking_reads_a_line_through_its_own_transform():
    """A line drawn in axes coordinates, read through `transData`, banked
    pixels it does not occupy."""
    import numpy as np
    u = np.linspace(0.0, 1.0, 50)
    v = 0.5 + 0.4 * np.sin(8 * u)

    def axes_coords(ax):
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 100)
        ax.plot(u, v, transform=ax.transAxes)

    def data_coords(ax):
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 100)
        ax.plot(10 * u, 100 * v)

    assert _bank(axes_coords) == pytest.approx(_bank(data_coords), rel=1e-6)


def test_pair_separation_simulates_each_colour_once(monkeypatch):
    """Twelve panels of the same six hues under a legend gate 180 pairs. Each
    hue needs simulating once per deficiency and severity, not once per pair."""
    import numpy as np
    cp = cf._sibling("check_palette")
    cp._cvd_views.cache_clear()
    calls = []
    real = cp.simulate_anomalous
    monkeypatch.setattr(cp, "simulate_anomalous",
                        lambda *a: calls.append(a) or real(*a))
    hues = ["#0072b2", "#e69f00", "#009e73", "#cc79a7", "#56b4e9", "#d55e00"]
    fig, axes = plt.subplots(3, 4, figsize=(8, 6))
    x = np.linspace(0.0, 1.0, 5)
    for ax in axes.flat:
        for k, h in enumerate(hues):
            ax.plot(x, x + k, color=h, label=h)
        ax.legend()
    cf.check_series_color(fig)
    plt.close(fig)
    per_hue = 2 * (len(cp.ANOMALOUS_SEVERITIES) + 1)
    assert len(calls) == len(hues) * per_hue, len(calls)


# The geometry `_gated_pairs` reads: the shape an area fills and the part of a
# stroke the panel shows, measured exactly. A review of the review-invariances
# branch found each case; each test failed before its fix.

def _drawn_pairs(fig, ax):
    fig.canvas.draw()
    gated = _gated(ax)
    plt.close(fig)
    return gated


def test_a_line_is_compared_with_an_area_whose_shape_it_enters():
    """A band along the diagonal has the whole panel for a bounding box, and
    green far above it was compared with orange. Blue sits between the band
    and green, so only the band can pair them. Green crossing the band is."""
    import numpy as np
    orange, green = CVD_PAIR
    x = np.linspace(0.0, 1.0, 50)
    for green_y, enters in ((0.9, False), (0.6, False), (0.3, True),
                            (0.15, True)):
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.plot(x, x, color=orange)
        ax.fill_between(x, x - 0.05, x + 0.05, color=orange, alpha=0.3)
        ax.plot([0, 0.25], [green_y - 0.05] * 2, color="#1f77b4")
        ax.plot([0, 0.25], [green_y] * 2, color=green)
        ax.set_ylim(-0.1, 1.1)
        assert (frozenset(CVD_PAIR) in _drawn_pairs(fig, ax)) is enters, green_y


def test_a_band_on_a_log_axis_is_read_where_it_is_drawn():
    """`get_path_collection_extents` applied only the affine part of the
    transform, which put a band from 10 to 1000 on a log axis above the panel,
    so a line inside it was never compared with it."""
    import numpy as np
    orange, green = CVD_PAIR
    x = np.linspace(1.0, 10.0, 50)
    for green_y, enters in ((100, True), (3, False)):
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.fill_between(x, 10, 1000, color=orange, alpha=0.4)
        ax.plot(x, 0 * x + green_y, color=green)
        ax.plot(x, 0 * x + 1.5, color="#1f77b4")
        ax.set_yscale("log")
        ax.set_ylim(1, 1e4)
        assert (frozenset(CVD_PAIR) in _drawn_pairs(fig, ax)) is enters, green_y


def test_lines_that_meet_only_beyond_the_limits_are_not_neighbours():
    """Green crosses orange at x = 2.5. With the panel cut at x = 0 the
    crossing is off the page and blue lies between them."""
    import numpy as np
    orange, green = CVD_PAIR
    x = np.linspace(-5.0, 5.0, 200)
    for xmax, meets in ((0, False), (5, True)):
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.plot(x, 0 * x + 10, color=orange)
        ax.plot(x, 0 * x + 5, color="#1f77b4")
        ax.plot(x, 4 * x, color=green)
        ax.set_xlim(-5, xmax)
        ax.set_ylim(-20, 12)
        assert (frozenset(CVD_PAIR) in _drawn_pairs(fig, ax)) is meets, xmax


def test_a_line_inside_its_own_dashed_bounds_is_compared_with_its_neighbour():
    """A line's dashed bounds touch it and are its own hue, so each stroke's
    nearest was a stroke of its own series: orange and green lines 0.3 apart,
    each between bounds 0.08 away, were not compared."""
    import numpy as np
    x = np.linspace(0, 6, 40)
    fig, ax = plt.subplots(figsize=(4, 3))
    for c, off in zip(CVD_PAIR, (0.0, 0.3)):
        ax.plot(x, np.sin(x) + off, color=c)
        for s in (0.08, -0.08):
            ax.plot(x, np.sin(x) + off + s, "--", color=c)
    assert frozenset(CVD_PAIR) in _drawn_pairs(fig, ax)


def test_error_bar_caps_do_not_change_which_pairs_are_compared():
    """Caps are marker-only lines, read as marks, so a capped error bar made
    its panel compare every pair and an uncapped one did not."""
    import numpy as np
    x = np.arange(6)
    gated = {}
    for capsize in (0, 2, 4):
        fig, ax = plt.subplots(figsize=(4, 3))
        for k, c in enumerate(_ORANGE_BLUE_GREEN):
            ax.errorbar(x, 0 * x + 10 * k, yerr=0.5, capsize=capsize, color=c)
        gated[capsize] = _drawn_pairs(fig, ax)
    assert gated[2] == gated[0] == gated[4], gated
    assert frozenset(CVD_PAIR) not in gated[0], gated[0]


def test_a_dash_carries_two_lines_that_each_have_a_plain_band():
    """Each series is a line and its band. The bands match in all but hue, and
    asking every artist of one series to differ from every artist of the other
    let them cancel the dash. The control: two solid lines carry nothing."""
    import numpy as np
    x = np.linspace(0.0, 1.0, 50)
    verdicts = {}
    for second in ("--", "-"):
        fig, ax = plt.subplots(figsize=(4, 3))
        for c, ls, off in ((CVD_PAIR[0], "-", 0.0), (CVD_PAIR[1], second, 0.02)):
            ax.plot(x, x + off, color=c, ls=ls, label=c)
            ax.fill_between(x, x + off - 0.05, x + off + 0.05, color=c,
                            alpha=0.2)
        ax.legend()
        verdicts[second] = _series_color(fig) is not False
    assert verdicts == {"--": True, "-": False}, verdicts


def test_an_open_outline_is_compared_only_where_it_is_drawn():
    """An unfilled `Polygon(closed=False)` draws an L. Closed, it gained the
    chord from its last vertex to its first, and a line along that chord, far
    from the L, was compared with it. The control crosses the L."""
    from matplotlib.patches import Polygon
    orange, green = CVD_PAIR
    for xs, ys, crosses in (([0.45, 0.55], [0.55, 0.45], False),
                            ([0.5, 0.5], [0.05, 0.15], True)):
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.add_patch(Polygon([[0.1, 0.9], [0.1, 0.1], [0.9, 0.1]],
                             closed=False, fill=False, edgecolor=orange))
        ax.plot(xs, ys, color=green)
        assert (frozenset(CVD_PAIR) in _drawn_pairs(fig, ax)) is crosses, xs


def _brute_gap(a, b):
    import numpy as np
    return min(float(np.sqrt(((a[i:i + 256, None] - b[None]) ** 2).sum(-1)).min())
               for i in range(0, len(a), 256))


def test_stroke_gaps_are_exact_with_and_without_scipy(monkeypatch):
    """Gaps were read on 256 sampled vertices per stroke, further apart than
    the `SERIES_CONTACT_PX` tie tolerance on a long stroke. Each stroke's
    nearest is checked against every vertex pair."""
    import numpy as np
    pytest.importorskip("scipy")
    rng = np.random.default_rng(3)
    strokes = [cf._densify_px(np.cumsum(rng.normal(0, 4, (400, 2)), axis=0)
                              + rng.normal(0, 60, 2) + 300) for _ in range(6)]
    gap = {(i, j): _brute_gap(strokes[i], strokes[j])
           for i in range(6) for j in range(6) if i != j}
    want = []
    for i in range(6):
        near = min(g for (a, _), g in gap.items() if a == i)
        want.append(sorted(j for (a, j), g in gap.items()
                           if a == i and g <= near + cf.SERIES_CONTACT_PX))
    for scipy in (True, False):
        if not scipy:
            _without_scipy(monkeypatch)
        gaps = cf._StrokeGaps(strokes)
        assert (gaps.kd is not None) is scipy
        assert [sorted(gaps.nearest(i, list(range(6)))) for i in range(6)] == want
        for (i, j), g in gap.items():
            assert gaps.gap(i, j, g + 1e-6) == pytest.approx(g, rel=1e-12)


def test_the_nearest_search_skips_a_stroke_whose_pairs_are_all_gated(
        monkeypatch):
    """120 random walks in six hues: comparing every pair of 256 samples of
    every pair of strokes took seven seconds. Every hue pair is gated by
    contact first, so no stroke is searched."""
    import numpy as np
    searched = []
    real = cf._StrokeGaps.nearest
    monkeypatch.setattr(cf._StrokeGaps, "nearest",
                        lambda self, i: searched.append(i) or real(self, i))
    rng = np.random.default_rng(1)
    hues = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"]
    fig, ax = plt.subplots(figsize=(4, 3))
    for k in range(120):
        ax.plot(np.cumsum(rng.normal(size=200)), color=hues[k % 6], lw=0.8)
    gated = _drawn_pairs(fig, ax)
    assert len(gated) == 15 and searched == [], (len(gated), len(searched))



def _level(sd, lw=1.5):
    import numpy as np
    rng = np.random.default_rng(1)
    fig, ax = plt.subplots(figsize=(4, 3))
    x = np.arange(100.0)
    ax.plot(x, 0.95 + sd * rng.normal(size=100), lw=lw)
    ax.set_ylim(0, 1)
    return fig


@pytest.mark.parametrize("sd", [1e-6, 1e-4, 1e-3])
def test_banking_drops_a_level_line_whatever_its_float_noise(sd):
    """A metric converged at 0.95, its noise narrower on the page than its
    stroke, draws as a level line. Only an exactly flat one was dropped, so
    float noise was banked where an exactly level line read no line panel."""
    fig = _level(sd)
    status = cf.check_banking(fig)
    plt.close(fig)
    assert status == (True, cf.NOTHING_TO_CHECK + "no line panel whose aspect encodes a rate"), status


def test_banking_keeps_a_line_whose_rise_is_wider_than_its_stroke():
    """The control, and the line drawn is what decides it: the same values
    rise about 2.5px, more than a 0.5pt stroke and less than a 4pt one."""
    verdicts = {}
    for lw in (0.5, 4.0):
        fig = _level(1.5e-3, lw)
        verdicts[lw] = cf.check_banking(fig)[1]
        plt.close(fig)
    assert verdicts[0.5].startswith("1 line panel"), verdicts
    assert verdicts[4.0] == cf.NOTHING_TO_CHECK + "no line panel whose aspect encodes a rate", verdicts

# --- matplotlib behaviours the third round leaned on --------------------------
#
# Each was found reading matplotlib 3.8.4 and 3.11.1, the two versions CI runs.


@pytest.mark.parametrize("area", ["fill_between", "vlines"])
def test_a_line_is_compared_with_a_collection_it_crosses(area):
    """`Collection.get_window_extent` returns a null box for `vlines` on both
    versions and for `fill_between` on 3.8.4, so a line crossing one was
    never compared with it."""
    import numpy as np
    x = np.linspace(0.0, 1.0, 30)
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    if area == "fill_between":
        ax.fill_between(x, 0.2, 0.8, color=NORMAL_PAIR[0])
    else:
        ax.vlines([0.3, 0.6], 0.0, 1.0, color=NORMAL_PAIR[0], lw=3)
    ax.plot(x, 0 * x + 0.5, color=NORMAL_PAIR[1])
    ax.set_ylim(0, 1)
    assert _series_color(fig) is False


def test_a_line_that_draws_nothing_is_not_a_series():
    """`plot(..., ls="none")` without a marker puts no ink on the page, yet it
    read as marks and made the panel gate every pair."""
    verdicts = []
    for ghost in (False, True):
        fig = _three_lines(_ORANGE_BLUE_GREEN, legend=False, crossing=False)
        if ghost:
            fig.axes[0].plot([0, 1], [0, 2], ls="none", color="#9467bd")
        verdicts.append(_series_color(fig))
    assert verdicts == [True, True]


# --- matplotlib-review fixes ---------------------------------------------------
# Each reproduces a wrong verdict found reading the gates against matplotlib's
# own artist model: what an artist draws, in the space it was placed in.

def _row(fig, name):
    _, rows = cf.audit(fig)
    plt.close(fig)
    return {r[0]: (r[1], r[2]) for r in rows}[name]


def test_casing_given_as_an_array_is_read_as_casing():
    """`withStroke(foreground=...)` takes any colour spec, an ndarray
    included. `if halo_color:` raised on one, and the gate's crash read as a
    hard FAIL."""
    import numpy as np
    from matplotlib import patheffects as pe
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    ax.text(0.2, 0.7, "Cased label", fontsize=10, path_effects=[
        pe.withStroke(linewidth=3, foreground=np.array([1.0, 1.0, 1.0]))])
    status, detail = _row(fig, "Text readability")
    assert "gate raised" not in detail, detail
    assert status is True, detail


@pytest.mark.parametrize("width, passes", [(0, False), (0.3, False), (2, True)])
def test_casing_too_thin_to_print_is_not_read_as_a_ground(width, passes):
    """A zero-width stroke draws nothing, and passed the label anyway."""
    import numpy as np
    from matplotlib import patheffects as pe
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.imshow(np.zeros((4, 4)), cmap="gray", vmin=0, vmax=1,
              extent=(0, 1, 0, 1), aspect="auto")
    ax.set_axis_off()
    ax.text(0.5, 0.5, "Cased label", fontsize=12, color="#333333", ha="center",
            path_effects=[pe.withStroke(linewidth=width, foreground="white")])
    status, detail = _row(fig, "Text readability")
    assert status is passes, detail


def test_a_stroke_with_no_width_draws_at_one_point():
    from matplotlib import patheffects as pe
    fig, ax = plt.subplots()
    t = ax.text(0.5, 0.5, "a", path_effects=[pe.withStroke(foreground="white")])
    plt.close(fig)
    assert cf._halo(t) == ("white", 1.0)


def test_a_failing_contrast_does_not_print_as_its_limit():
    fig, ax = plt.subplots(figsize=(4, 3), facecolor="white")
    ax.set_axis_off()
    ax.text(0.5, 0.5, "Near miss", fontsize=12, color="#777777", ha="center")
    status, detail = _row(fig, "Text readability")
    assert status is False and "at 4.4:1" in detail, detail


@pytest.mark.parametrize("scale", [1.0, 0.74, 0.5])
def test_the_type_floor_names_a_size_that_clears_it(scale):
    """"Cut words" was the whole fix, and no number of words moves a size."""
    import re
    def row(size):
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.set_axis_off()
        ax.text(0.5, 0.5, "Label", fontsize=size)
        r, _ = cf._renderer(fig)
        try:
            return cf.check_type_size(fig, r, scale=scale)
        finally:
            plt.close(fig)
    status, detail = row(4.0)
    assert status is False, detail
    advised = float(re.search(r"set text at ([\d.]+)pt or more", detail)[1])
    assert row(advised)[0] is not False
    assert row(advised - 0.2)[0] is False


def test_float_noise_at_zero_is_not_a_cut_baseline():
    fig, ax = plt.subplots()
    ax.bar([0, 1, 2], [1, 2, 3])
    verdicts = []
    for low in (0.1 + 0.2 - 0.3, 0.01):
        ax.set_ylim(low, 4)
        verdicts.append(cf.check_form(fig)[0])
    plt.close(fig)
    assert verdicts == [True, False]


def test_a_text_alpha_fades_its_casing_too():
    """`Stroke` draws with a copy of the text's graphics context. Black text at
    alpha 0.6, cased in white over black, gets a #999999 casing and holds
    3.8:1; read against unfaded white it held 5.7:1. A stroke that sets
    `alpha=1` keeps its casing white."""
    import numpy as np
    from matplotlib import patheffects as pe
    rows = []
    for stroke in ({}, {"alpha": 1.0}):
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.imshow(np.zeros((4, 4)), cmap="gray", vmin=0, vmax=1,
                  extent=(0, 1, 0, 1), aspect="auto")
        ax.set_axis_off()
        ax.text(0.5, 0.5, "Cased label", fontsize=14, color="black",
                alpha=0.6, ha="center", va="center", path_effects=[
                    pe.withStroke(linewidth=12, foreground="w", **stroke)])
        rows.append(_row(fig, "Text readability"))
    assert "at 3.8:1" in rows[0][1], rows[0][1]
    assert rows[1][0] is True, rows[1][1]


def test_translucent_text_is_judged_at_the_colour_it_draws():
    """Black text at alpha 0.15 lands as #d9d9d9 on white, about 1.4:1. It
    passed when the gate read `get_color()` and ignored `get_alpha()`."""
    verdicts = []
    for alpha in (1.0, 0.15):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        ax.plot([0, 1], [0, 1])
        ax.text(0.55, 0.2, "Faint label", fontsize=10, color="black",
                alpha=alpha)
        verdicts.append(_row(fig, "Text readability")[0])
    assert verdicts == [True, False], verdicts


def test_mark_ratio_reads_the_size_a_dot_marker_draws():
    """`"."` draws at half its markersize, as `marker_extent_pt` measures.
    Read raw, `"."` at ms 12 beside `"o"` at ms 5 was 5.8x and failed; drawn,
    the two are 6pt and 5pt across."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot([0, 1, 2], [0, 1, 2], ".", markersize=12)
    ax.plot([0, 1, 2], [2, 1, 0], "o", markersize=5)
    ok, detail = cf.check_mark_ratio(fig)
    plt.close(fig)
    assert ok is True, detail


def test_mark_ratio_skips_a_hidden_scatter():
    """The line loop skipped invisible artists and the scatter loop did not:
    a hidden s=2000 scatter failed the figure at 200x."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.scatter([0, 1, 2], [0, 1, 2], s=20)
    ax.scatter([1], [1], s=2000).set_visible(False)
    ok, detail = cf.check_mark_ratio(fig)
    plt.close(fig)
    assert ok is True, detail


def test_negative_bars_on_an_axis_that_stops_short_of_zero_are_truncated():
    """Negative bars hang from zero. `ylim(-9, -3)` cuts their baseline the
    way `ylim(3, 9)` cuts positive ones, and only the second was caught."""
    verdicts = []
    for sign in (1, -1):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        ax.bar([1, 2, 3], [sign * 5, sign * 7, sign * 8])
        ax.set_ylim(sorted((sign * 3, sign * 9)))
        ok, detail = cf.check_form(fig)
        plt.close(fig)
        verdicts.append(ok)
    assert verdicts == [False, False], detail
    assert "short of zero" in detail, detail


def test_overplotting_drops_a_mark_that_is_not_drawn():
    """A NaN offset draws nothing. `cKDTree` refuses non-finite data, so one
    NaN in a scatter turned the row into "gate raised ValueError"."""
    import numpy as np
    rng = np.random.default_rng(0)
    x, y = rng.random(400), rng.random(400)
    details = []
    for poison in (False, True):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        xs = x.copy()
        if poison:
            xs[0] = np.nan
        ax.scatter(xs, y, s=4)
        details.append(cf.check_overplotting(fig))
        plt.close(fig)
    assert all(isinstance(ok, bool) for ok, _ in details), details
    assert details[0][0] == details[1][0], details


def test_overplotting_places_a_scatter_in_its_own_coordinates():
    """`transform=ax.transAxes` puts offsets in axes fractions. Mapped through
    `transData` on a 0-1000 axis instead, a sparse cloud collapsed into one
    corner and read as 100% contact."""
    import numpy as np
    rng = np.random.default_rng(1)
    x, y = rng.random(200), rng.random(200)
    verdicts = []
    for in_axes in (False, True):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        if in_axes:
            ax.set_xlim(0, 1000)
            ax.set_ylim(0, 1000)
            ax.scatter(x, y, s=4, transform=ax.transAxes)
        else:
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.scatter(x, y, s=4)
        verdicts.append(cf.check_overplotting(fig))
        plt.close(fig)
    assert verdicts[0] == verdicts[1], verdicts
    assert verdicts[0][0] is True, verdicts


def test_overplotting_measures_marks_on_a_date_axis():
    """`np.asarray(get_xdata(), dtype=float)` raises on datetimes and the
    error was swallowed, so a dense marker-only cloud on a date axis read as
    "no scatter overplotting". `get_xydata` is after unit conversion."""
    import datetime as dt
    import numpy as np
    rng = np.random.default_rng(2)
    days, y = rng.random(3000) * 30, rng.random(3000)
    start = dt.datetime(2024, 1, 1)
    verdicts = []
    for dated in (False, True):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        x = ([start + dt.timedelta(days=float(d)) for d in days] if dated
             else days)
        ax.plot(x, y, "o", markersize=4, linestyle="none")
        verdicts.append(_row(fig, "Overplotting")[0])
    assert verdicts == ["warn", "warn"], verdicts


@pytest.mark.parametrize("style", ["ggplot", "seaborn-v0_8-darkgrid"])
def test_ink_reads_a_tinted_axes_face_as_ground(style):
    """These styles grey the axes and leave the figure white. The page colour
    was read off the figure's corner pixel, so the whole panel counted as ink
    and one sine line read 0.95."""
    import numpy as np
    with plt.style.context(style):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        x = np.linspace(0, 10, 200)
        ax.plot(x, np.sin(x))
        ok, detail = cf.check_ink(fig)
        plt.close(fig)
    assert ok is True, detail


def test_fonts_reports_a_missing_face_named_directly():
    """`font.family` may name a face rather than a generic family. There is
    no `font.<name>` list then, and the lookup that drove the check was empty,
    so a face that is not installed was never reported."""
    import logging
    import matplotlib as mpl
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
    with mpl.rc_context({"font.family": "NoSuchFontXYZ"}):
        ok, detail = cf.check_fonts(plt.figure())
    plt.close("all")
    assert ok == "warn", detail
    assert "NoSuchFontXYZ" in detail, detail


# --- matplotlib parity, second pass ------------------------------------------
#
# The rest of the 2026-10-25 review: places where the code disagreed with its
# own comment or with what matplotlib does. Each test fails on the code before
# the fix.

def test_contrast_stack_groups_fills_not_scatters():
    """The comment says only filled regions are grouped; the code grouped
    `ax.collections`. Three scatters in one colour collapsed to one level, and
    an `axvspan` fan, which lands in `ax.patches`, counted four. Patches were
    grouped on `get_fill()`, so outlines drawn by `fill(facecolor="none")`
    collapsed as a fan where the same strokes from `plot` read five levels."""
    fig, ax = plt.subplots()
    for a in (0.2, 0.4, 0.6):
        ax.scatter([0, 1], [a, a], alpha=a, color=OKABE[4])
    _, scatters = cf.check_contrast_stack(fig)
    plt.close(fig)
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1], color="k")
    for a in (0.1, 0.2, 0.3, 0.4):
        ax.axvspan(0.5 * a, 1 - 0.5 * a, alpha=a, color=OKABE[4])
    fan = cf.check_contrast_stack(fig)
    plt.close(fig)
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1], color="k")
    for a in (0.2, 0.4, 0.6, 0.8):
        ax.fill([0.1 * a, 1 - 0.1 * a, 0.5], [0, 0, a], facecolor="none",
                edgecolor=OKABE[4], alpha=a)
    outlines = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert "[0.2, 0.4, 0.6]" in scatters, scatters
    assert fan[0] is True, fan
    assert outlines[0] is False, outlines
    assert "[0.2, 0.4, 0.6, 0.8, 1.0]" in outlines[1], outlines


def test_corners_rotate_an_annotation_with_an_arrow():
    """The upright measure took `get_window_extent`, arrow included, so it
    never matched the text-only box and every rotated annotation fell back to
    the axis-aligned box."""
    import numpy as np
    fig, ax = plt.subplots()
    t = ax.annotate("rotated label", (0.1, 0.1), xytext=(0.5, 0.5),
                    rotation=45, arrowprops=dict(arrowstyle="->"))
    r, _ = cf._renderer(fig)
    bb = cf._text_only_extent(t, r)
    corners = cf._corners(t, bb, r)
    plt.close(fig)
    flat = np.array([(bb.x0, bb.y0), (bb.x1, bb.y0),
                     (bb.x1, bb.y1), (bb.x0, bb.y1)])
    assert not np.allclose(corners, flat)


@pytest.mark.parametrize("weight", ["demibold", "demi", "semibold", "bold",
                                    "heavy", "extra bold", "black", 600])
def test_is_bold_reads_every_weight_matplotlib_maps_to_600_or_more(weight):
    fig = plt.figure()
    t = fig.text(0, 0, "x", fontweight=weight)
    plt.close(fig)
    assert cf._is_bold(t)


@pytest.mark.parametrize("weight", ["normal", "medium", "roman", 500])
def test_is_bold_rejects_weights_under_600(weight):
    fig = plt.figure()
    t = fig.text(0, 0, "x", fontweight=weight)
    plt.close(fig)
    assert not cf._is_bold(t)


def test_describe_returns_the_figure_as_annotated():
    """0.10.0 returned `fig` under `-> None`; the annotation was the bug, so
    a caller chaining `fig = describe(fig, ...)` keeps working."""
    fig = plt.figure()
    out = cf.describe(fig, "A description long enough to carry a finding.")
    plt.close(fig)
    assert out is fig


def test_artist_kind_calls_a_line_collection_a_line():
    """`vlines` and errorbar bars are strokes; they were read as "area"."""
    fig, ax = plt.subplots()
    lc = ax.vlines([0, 1], 0, 1)
    plt.close(fig)
    assert cf._artist_kind(lc) == "line"


@pytest.mark.parametrize("draw", ["errorbar", "vlines"])
def test_series_color_reads_a_line_collection_beside_a_line(draw):
    """`_artist_kind` calls a `LineCollection` a line, and only `Line2D` has
    `get_xydata`: the stroke readers read a collection's paths, or the gate
    raises."""
    import numpy as np
    x = np.linspace(0, 1, 20)
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    if draw == "errorbar":
        ax.errorbar(x, x, yerr=0.1, color=OKABE[4])
    else:
        ax.vlines(x, 0, x, color=OKABE[4])
    ax.plot(x, 1 - x, color=OKABE[5])
    status, detail = _row(fig, "Series color")
    assert not detail.startswith(cf.GATE_RAISED), detail
    assert status is True, detail


def test_error_bar_series_are_compared_with_each_other():
    """Read as strokes, an error bar's bars touch its line in its own hue.
    Two error bar series 0.3 apart are still compared: a stroke's nearest is
    sought among strokes of another hue."""
    import numpy as np
    x = np.linspace(0, 6, 40)
    fig, ax = plt.subplots(figsize=(4, 3))
    for c, off in zip(CVD_PAIR, (0.0, 0.3)):
        ax.errorbar(x, np.sin(x) + off, yerr=0.05, color=c)
    assert frozenset(CVD_PAIR) in _drawn_pairs(fig, ax)


@pytest.mark.parametrize("fmt,carried", [(("o-", "s--"), True),
                                         (("none", "none"), False)])
def test_error_bars_neither_cancel_nor_make_a_second_channel(fmt, carried):
    """Error bars are plain in every series. Filed with each series' line,
    they cancelled the marker and dash that tell `fmt="o-"` from `"s--"`,
    which pass drawn with `plot`. Bars alone are told apart by nothing."""
    import numpy as np
    x = np.linspace(0, 6, 40)
    fig, ax = plt.subplots(figsize=(4, 3))
    for c, f, off in zip(CVD_PAIR, fmt, (0.0, 0.3)):
        ax.errorbar(x, np.sin(x) + off, yerr=0.05, fmt=f, color=c, label=c)
    ax.legend()
    status, detail = _row(fig, "Series color")
    assert status is carried, detail


def test_tick_and_polar_helpers_see_inset_axes():
    fig, ax, sub = _inset_host()
    sub.plot([0, 1], [0, 1])
    polar = ax.inset_axes([0.05, 0.05, 0.3, 0.3], projection="polar")
    fig.canvas.draw()
    ticks = cf._tick_texts(fig)
    radial = cf._polar_radial_ticks(fig)
    plt.close(fig)
    assert all(id(t) in ticks for t in sub.get_xticklabels())
    assert all(id(t) in radial for t in polar.get_yticklabels())


def test_furniture_helpers_see_inset_axes():
    from matplotlib.colors import to_rgb
    fig, ax, sub = _inset_host()
    sub.set_facecolor("#ddeeff")
    sub.set_title("Zoom")
    sub.plot([0, 1], [0, 1], label="a")
    sub.legend()
    colors = cf._furniture(fig)
    furniture_ids = cf._furniture_text_ids(fig)
    legend_ids = cf._legend_text_ids(fig)
    plt.close(fig)
    assert tuple(c * 255.0 for c in to_rgb("#ddeeff")) in colors
    assert id(sub.title) in furniture_ids
    assert all(id(t) in legend_ids for t in sub.get_legend().get_texts())


def test_identity_channel_sees_a_legend_inside_an_inset():
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.axis("off")
    sub = ax.inset_axes([0.1, 0.1, 0.8, 0.8])
    sub.plot([0, 1], [0, 1], color=OKABE[4], label="one")
    sub.plot([0, 1], [1, 0], color=OKABE[1], label="two")
    sub.legend()
    ok, detail = cf.check_identity_channel(fig)
    plt.close(fig)
    assert ok is True, detail


def test_legend_readers_see_a_subfigure_legend():
    """`subfig.legend()` lands in the subfigure's `legends`; both readers
    read only the root figure's, and the gate warned "no legend"."""
    fig = plt.figure(figsize=(6, 3))
    sf = fig.subfigures(1, 2)[1].subfigures(2, 1)[0]
    ax = sf.subplots()
    ax.plot([0, 1], color=OKABE[0], label="one")
    ax.plot([1, 0], color=OKABE[3], label="two")
    lg = sf.legend()
    ok, detail = cf.check_identity_channel(fig)
    ids = cf._legend_text_ids(fig)
    plt.close(fig)
    assert ok is True, detail
    assert all(id(t) in ids for t in lg.get_texts())


# --- matplotlib parity, review of the parity fixes ---------------------------

@pytest.mark.parametrize("case", ["dashed pair", "a line between"])
def test_series_color_reads_vlines_as_it_reads_the_same_plot(case):
    """`_second_channel` read dashes only from a `Line2D`, so a dashed
    `vlines` pair was told to separate by dash. A stroke between two `vlines`
    hues gates them as it gates two `plot` lines: neither is a draw-order
    neighbour."""
    import numpy as np
    verdicts = []
    for spell in ("plot", "vlines"):
        fig, ax = plt.subplots(figsize=(4, 3))
        if case == "dashed pair":
            x = np.linspace(0, 1, 12)
            for c, ls, dx in (("#0072b2", "-", 0), ("#2a6fb0", "--", 0.04)):
                if spell == "plot":
                    for xi in x:
                        ax.plot([xi + dx] * 2, [0, 1], color=c, lw=1.5, ls=ls)
                else:
                    ax.vlines(x + dx, 0, 1, color=c, lw=1.5, linestyles=ls)
        else:
            for c, xs in (("#0072b2", 2), (OKABE[1], 3), ("#2a6fb0", 4)):
                if spell == "plot" or c == OKABE[1]:
                    ax.plot([xs, xs], [0, 1], color=c, lw=2)
                else:
                    ax.vlines([xs], 0, 1, color=c, lw=2)
            ax.set_xlim(0, 6)
        status, detail = _row(fig, "Series color")
        verdicts.append((status, "by dash" in detail))
    assert verdicts[0] == verdicts[1], verdicts


def _sine_ink(fig, ax):
    import numpy as np
    x = np.linspace(0, 10, 200)
    ax.plot(x, np.sin(x))
    ok, detail = cf.check_ink(fig)
    plt.close(fig)
    return ok, detail


@pytest.mark.parametrize("hide", ["axis", "frame"])
def test_ink_ground_skips_an_axes_patch_agg_never_draws(hide):
    """Agg draws the axes patch only when `axison` and `frameon` are both
    True. Under `ggplot` the predicted grey ground was missing from the render
    and the whole panel read 1.00."""
    with plt.style.context("ggplot"):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        if hide == "axis":
            ax.axis("off")
        else:
            ax.set_frame_on(False)
        ok, detail = _sine_ink(fig, ax)
    assert ok is True, detail


def test_ink_ground_includes_a_subfigure_face():
    fig = plt.figure(figsize=(4, 3))
    sf = fig.subfigures(1, 1)
    sf.set_facecolor("#dddddd")
    ax = sf.subplots()
    ax.patch.set_alpha(0.0)
    ok, detail = _sine_ink(fig, ax)
    assert ok is True, detail


def test_ink_ground_blends_a_translucent_face_as_agg_does():
    """Agg clears to transparent white and a translucent face drawn onto it
    keeps its own colour; compositing it over opaque white predicted 153 where
    the buffer holds 51."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    fig.patch.set_facecolor((0.2, 0.2, 0.2, 0.5))
    ax.patch.set_alpha(0.3)
    ok, detail = _sine_ink(fig, ax)
    assert ok is True, detail


def test_mark_ratio_reads_a_scatter_marker_path_as_plot_does():
    """`scatter` applies the marker's own transform too, so `"."` draws at
    half of `sqrt(s)`. Read only on the `plot` side, two equal dot clouds
    read 4.0x at s=36 and ms=6."""
    import numpy as np
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots()
    ax.scatter(rng.random(10), rng.random(10), marker=".", s=36)
    ax.plot(rng.random(10), rng.random(10), ".", ms=6)
    ok, detail = cf.check_mark_ratio(fig)
    plt.close(fig)
    assert "mark area 1.0x" in detail, detail


def test_mark_gates_take_a_vertex_array_marker():
    """A marker may be an (N, 2) vertex array. `in (...)` compared it
    elementwise and raised."""
    import numpy as np
    verts = np.array([[0, 0], [1, 0], [0.5, 1]])
    fig, ax = plt.subplots()
    ax.plot([0, 1, 2], [0, 1, 0], ls="none", marker=verts)
    ax.plot([0, 1, 2], [1, 0, 1], "o")
    cf.check_mark_ratio(fig)
    cf.check_overplotting(fig)
    plt.close(fig)


def test_contrast_stack_groups_a_patch_collection_fan():
    from matplotlib.collections import PatchCollection
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1], color="k")
    for a in (0.2, 0.3, 0.4, 0.5):
        ax.add_collection(PatchCollection(
            [Rectangle((0.5 * a, 0), 1 - a, 1)], alpha=a,
            facecolor=OKABE[4], edgecolor="none"))
    ok, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert ok is True, detail


def _png_size(fig):
    import io
    import matplotlib.image as mpimg
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    buf.seek(0)
    return mpimg.imread(buf).shape[:2]


def test_a_second_audit_leaves_savefig_output_unchanged():
    """matplotlib 3.8.4's canvas `__init__` sets `_original_dpi = fig.dpi`,
    which inside `audit` is `MEASURE_DPI`. `savefig` reads `_original_dpi`, so
    after two audits it wrote at 150 dpi."""
    fig, ax = plt.subplots(dpi=100)
    ax.plot([0, 1], [0, 1])
    before = _png_size(fig)
    cf.audit(fig)
    cf.audit(fig)
    after = (fig.dpi, fig._original_dpi, _png_size(fig))
    plt.close(fig)
    assert after == (100, 100, before)


def _layout(fig):
    out = [tuple(ax._position.bounds) + tuple(ax._originalPosition.bounds)
           for ax in cf._all_axes(fig)]
    out.append(fig._suptitle.get_position())
    out.append(tuple(vars(fig.subplotpars).values()))
    out.extend(tuple(sf.bbox_relative.bounds) for sf in fig.subfigs)
    return out


@pytest.mark.parametrize("layout", ["constrained", "tight", "subfigures"])
def test_audit_leaves_the_layout_where_it_found_it(layout):
    """A layout engine runs on every draw and starts from where the last one
    left the axes. `audit` draws at `MEASURE_DPI`, so it used to move them,
    and the next `savefig` wrote the moved layout."""
    if layout == "subfigures":
        fig = plt.figure(figsize=(5, 3), layout="constrained")
        axs = [sf.add_subplot() for sf in fig.subfigures(1, 2, width_ratios=(2, 1))]
    else:
        fig, axs = plt.subplots(1, 2, figsize=(5, 3), layout=layout)
    for ax in axs:
        ax.plot([0, 1], [0, 1], label="a long legend entry")
        ax.set_ylabel("a label long enough to need room")
    axs[0].legend(ncols=2, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    fig.suptitle("A title")
    fig.savefig(io.BytesIO(), format="png")
    before = _layout(fig)
    cf.audit(fig)
    after = _layout(fig)
    plt.close(fig)
    assert after == before


@pytest.mark.parametrize("style", ["ggplot", "seaborn-v0_8-darkgrid"])
def test_ink_reads_a_twin_against_its_hosts_face(style):
    """`twinx` hides the twin's patch, so the host's face is the ground under
    it. Read against the figure's white instead, a grey-faced twin measured
    0.94 ink and warned."""
    with plt.style.context(style):
        fig, ax = plt.subplots(figsize=(4, 3))
        ax.plot([0, 1, 2], [0, 1, 0])
        ax.twinx().plot([0, 1, 2], [5, 3, 8], color="C1")
        ok, detail = cf.check_ink(fig)
    plt.close(fig)
    assert ok is True, detail


def _ink_truth(fig):
    """Each axes' ink fraction against a render with every axes emptied, so
    the ground is whatever Agg actually drew under the marks."""
    import numpy as np
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    full = np.asarray(canvas.buffer_rgba())[:, :, :3].astype(int).copy()
    hidden = [a for ax in cf._all_axes(fig) for a in ax.get_children()
              if a is not ax.patch and a.get_visible()]
    for a in hidden:
        a.set_visible(False)
    canvas.draw()
    ground = np.asarray(canvas.buffer_rgba())[:, :, :3].astype(int)
    for a in hidden:
        a.set_visible(True)
    canvas.draw()
    h, r = full.shape[0], canvas.get_renderer()
    out = []
    for ax in cf._all_axes(fig):
        bb = ax.get_window_extent(renderer=r)
        x0, x1 = int(max(bb.x0, 0)), int(min(bb.x1, full.shape[1]))
        y0, y1 = int(max(bb.y0, 0)), int(min(bb.y1, h))
        d = np.abs(full[h - y1:h - y0, x0:x1]
                   - ground[h - y1:h - y0, x0:x1]).sum(axis=2)
        out.append(float((d > cf.INK_DELTA_MIN).mean()))
    return out, canvas


@pytest.mark.parametrize("hatch", [None, "//"])
@pytest.mark.parametrize("face", ["translucent", "none", "polar"])
def test_ink_reads_an_axes_partly_over_another_as_agg_draws_it(face, hatch):
    """A later axes half over a grey one. The ground was one colour per
    panel, taken from a host that contained the panel whole, so a partial
    overlap read the grey half of each panel as ink: 0.41 and 0.47 where the
    render holds 0.06 and 0.05. A hatched face is ground too."""
    fig = plt.figure(figsize=(4, 3), dpi=cf.MEASURE_DPI)
    a = fig.add_axes((0.1, 0.1, 0.5, 0.8))
    a.set_facecolor("#888888")
    a.patch.set_hatch(hatch)
    b = fig.add_axes((0.35, 0.2, 0.55, 0.6),
                     projection="polar" if face == "polar" else None)
    if face == "translucent":
        b.patch.set_alpha(0.5)
    elif face == "none":
        b.set_facecolor("none")
    else:
        b.set_facecolor("#cccccc")
    b.patch.set_hatch(hatch)
    for ax in (a, b):
        ax.plot([0, 1], [0, 1], color="k")
    truth, canvas = _ink_truth(fig)
    _, detail = cf.check_ink(fig, canvas=canvas)
    plt.close(fig)
    got = [float(f) for f in re.findall(r"ax\d (\d\.\d\d)", detail)]
    assert got == pytest.approx(truth, abs=0.01), detail


@pytest.mark.parametrize("backdrop", ["add_artist", "patches", "figimage"])
def test_ink_reads_a_figure_level_backdrop_as_ground(backdrop):
    """A figure-level artist drawn before the axes is under every mark, as
    the figure's own patch is. Left out of the ground, a sine on a grey
    backdrop read 1.00 ink and warned."""
    import numpy as np
    from matplotlib.patches import Rectangle
    fig, axs = plt.subplots(1, 2, figsize=(5, 3), dpi=cf.MEASURE_DPI)
    x = np.linspace(0, 10, 200)
    for ax in axs:
        ax.set_facecolor("none")
        ax.plot(x, np.sin(x))
    if backdrop == "add_artist":
        fig.add_artist(Rectangle((0, 0), 1, 1, transform=fig.transFigure,
                                 color="#dddddd", zorder=-1))
    elif backdrop == "patches":
        fig.patches.append(Rectangle(
            (0.05, 0.05), 0.45, 0.9, transform=fig.transFigure,
            color="#dddddd", zorder=-1, figure=fig))
    else:
        fig.figimage(np.full((450, 750), 0.85), cmap="gray", vmin=0, vmax=1,
                     zorder=-1)
    truth, canvas = _ink_truth(fig)
    _, detail = cf.check_ink(fig, canvas=canvas)
    plt.close(fig)
    got = [float(f) for f in re.findall(r"ax\d (\d\.\d\d)", detail)]
    assert got == pytest.approx(truth, abs=0.01), detail


def test_ink_reads_a_figure_artist_between_axes_as_ground():
    """A figure-level rectangle at zorder 0.5, between an axes at 0 and one
    at 1. Only artists before the first axes counted as ground, so both
    panels read 1.00 ink where the render holds 0.04 and 0.03."""
    from matplotlib.patches import Rectangle
    fig = plt.figure(figsize=(4, 3), dpi=cf.MEASURE_DPI)
    a = fig.add_axes((0.1, 0.1, 0.5, 0.8), zorder=0)
    fig.add_artist(Rectangle((0.05, 0.05), 0.9, 0.9,
                             transform=fig.transFigure, color="#bbbbbb",
                             zorder=0.5))
    b = fig.add_axes((0.35, 0.2, 0.55, 0.6), zorder=1)
    for ax in (a, b):
        ax.set_facecolor("none")
        ax.plot([0, 1], [0, 1], color="k")
    truth, canvas = _ink_truth(fig)
    _, detail = cf.check_ink(fig, canvas=canvas)
    plt.close(fig)
    got = [float(f) for f in re.findall(r"ax\d (\d\.\d\d)", detail)]
    assert got == pytest.approx(truth, abs=0.01), detail

def _halo_case(case):
    fig, ax = plt.subplots(figsize=(4, 3))
    if case == "axis off":
        ax.set_facecolor("#e5e5e5")
        ax.axis("off")
        return fig, ax, "#ffffff", "#e5e5e5"
    if case == "frame off":
        ax.set_facecolor("#e5e5e5")
        ax.set_frame_on(False)
        return fig, ax, "#ffffff", "#e5e5e5"
    if case == "translucent":
        fig.set_facecolor("#333333")
        ax.set_facecolor((1, 1, 1, 0.5))
        return fig, ax, "#999999", "#ffffff"
    ax.set_facecolor("#e5e5e5")
    inset = ax.inset_axes((0.2, 0.2, 0.6, 0.6))
    inset.set_facecolor("none")
    return fig, inset, "#e5e5e5", "#ffffff"


@pytest.mark.parametrize("case", ["axis off", "frame off", "translucent",
                                  "inset"])
def test_a_halo_edge_is_read_against_the_ground_agg_drew(case):
    """`_ground` took the axes' own facecolor, drawn or not, unblended, or
    `none` falling through to the figure's. A 0.3pt edge in the colour
    actually under the marks failed the furniture floor, and one in the
    colour `_ground` guessed passed."""
    import numpy as np
    rng = np.random.default_rng(0)
    verdicts = {}
    for role in ("halo", "visible"):
        fig, ax, halo, other = _halo_case(case)
        ax.scatter(rng.random(30), rng.random(30), s=40, color=OKABE[4],
                   edgecolors=halo if role == "halo" else other,
                   linewidths=0.3)
        verdicts[role] = cf.check_line_weight(fig)
        plt.close(fig)
    assert verdicts["halo"][0] is True, verdicts["halo"][1]
    assert "marker outlines" in verdicts["visible"][1], verdicts["visible"][1]


def test_a_halo_edge_is_read_against_the_ground_under_the_drawn_marks():
    """`_ground` voted over every offset, clipped ones too. With most of a
    scatter outside a small dark axes, the margin's white outvoted the face:
    the `#333` halo failed as an outline and a white one passed as a halo."""
    import numpy as np
    verdicts = {}
    for role, edge in (("halo", "#333333"), ("visible", "#ffffff")):
        rng = np.random.default_rng(0)
        fig = plt.figure(figsize=(4, 3))
        ax = fig.add_axes((0.4, 0.4, 0.2, 0.2))
        ax.set_facecolor("#333333")
        ax.scatter(rng.random(200) * 5 - 2, rng.random(200) * 5 - 2, s=40,
                   color=OKABE[1], edgecolors=edge, linewidths=0.3)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        verdicts[role] = cf.check_line_weight(fig)
        plt.close(fig)
    assert verdicts["halo"][0] is True, verdicts["halo"][1]
    assert "marker outlines" in verdicts["visible"][1], verdicts["visible"][1]



@pytest.mark.parametrize("under", ["imshow", "pcolormesh", "inset", "twinx"])
def test_a_halo_edge_is_read_against_what_is_drawn_under_the_marks(under):
    """`_ground` stopped at the axes' patch. Over a black image on a white face
    a black edge, invisible against the image, failed as an outline and a
    white one passed as a halo. An inset with no face reads its parent's
    image the same way, and a twin its host's."""
    import numpy as np
    verdicts = {}
    for role, edge in (("halo", "#000000"), ("visible", "#ffffff")):
        rng = np.random.default_rng(0)
        fig, ax = plt.subplots(figsize=(4, 3))
        dark = np.zeros((8, 8))
        if under == "pcolormesh":
            ax.pcolormesh(np.linspace(0, 1, 9), np.linspace(0, 1, 9), dark,
                          cmap="gray", vmin=0, vmax=1)
        else:
            ax.imshow(dark, cmap="gray", vmin=0, vmax=1,
                      extent=(0, 1, 0, 1))
        if under == "inset":
            ax = ax.inset_axes((0.2, 0.2, 0.6, 0.6))
            ax.set_facecolor("none")
        elif under == "twinx":
            ax = ax.twinx()
            ax.set_ylim(0, 1)
        ax.scatter(rng.random(30), rng.random(30), s=40, color=OKABE[4],
                   edgecolors=edge, linewidths=0.3)
        verdicts[role] = cf.check_line_weight(fig)
        plt.close(fig)
    assert verdicts["halo"][0] is True, verdicts["halo"][1]
    assert "marker outlines" in verdicts["visible"][1], verdicts["visible"][1]


def test_mark_readers_skip_masked_offsets():
    """A masked offset draws no mark, and `_marks_px` read all ten offsets of
    a scatter with five masked. Each mark reader reads the five, as does
    `_series_px`, which `check_label_attribution` reads rivals through;
    `_marks_rim` sixteen points round each."""
    import numpy as np
    fig, ax = plt.subplots()
    x = np.arange(10.0)
    sc = ax.scatter(x, np.ma.masked_where(x % 2 == 1, x))
    fig.canvas.draw()
    try:
        assert len(cf._marks_px(sc, ax)) == 5
        assert len(cf._marks_display(sc, ax)) == 5
        assert len(cf._series_px(sc, ax)) == 5
        assert len(cf._marks_rim(sc, ax)) == 5 * 16
    finally:
        plt.close(fig)


def test_the_forward_ground_is_each_artists_ground_image():
    """`_ForwardGround` draws one buffer forward instead of one render per
    artist. Asked in creation order and back again, it returns exactly what
    `_ground_image(..., below=artist)` renders. Neither order is draw order:
    the scatter is created last and, at `zorder=1.5`, drawn first."""
    import numpy as np
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.imshow(np.linspace(0, 1, 64).reshape(8, 8), cmap="gray",
              extent=(0, 1, 0, 1), aspect="auto")
    rng = np.random.default_rng(0)
    artists = [ax.plot(rng.random(8), rng.random(8), "o-", mec="w", lw=3)[0]
               for _ in range(4)]
    artists.append(ax.scatter(rng.random(20), rng.random(20), s=80,
                              edgecolors="k", zorder=1.5))
    fig.canvas.draw()
    forward = cf._ForwardGround()
    try:
        for artist in artists + artists[::-1]:
            assert np.array_equal(forward.image(ax, artist),
                                  cf._ground_image(fig, upto=ax, below=artist))
    finally:
        plt.close(fig)


_OWN_LINES = ([(edges, lw, "o") for edges in ("halo", "open marker")
               for lw in (1, 1.5, 2, 3, 4, 5, 6, 8, 12)]
              + [("halo", 3, marker) for marker in "s^D"])


@pytest.mark.parametrize("edges, lw, marker", _OWN_LINES)
def test_marks_on_their_own_line_read_alike_in_both_spellings(edges, lw,
                                                              marker):
    """`plot` then a `scatter` along it, and one `'o-'` line, draw the same
    page. Read at the marks' centres, the separate line was ground and the
    one line's own stroke was not: a white halo edge was measured as an
    outline in the first spelling only, and an open marker's only edge passed
    there as a halo. Under 6pt marks a line from 5pt up is what their edges
    are seen against, in both spellings and at 100, 200 and 300 dpi."""
    import numpy as np
    x = np.linspace(0, 1, 12)
    y = 0.2 + 0.6 * x
    line, face, edge = {"halo": ("#222222", OKABE[0], "white"),
                        "open marker": (OKABE[3], "white", OKABE[3])}[edges]
    measured = []
    for dpi in (100, 200, 300):
        for spelling in ("plot and scatter", "one line"):
            fig, ax = plt.subplots(figsize=(4, 3), dpi=dpi)
            if spelling == "one line":
                ax.plot(x, y, marker + "-", color=line, lw=lw, ms=6,
                        mfc=face, mec=edge, mew=0.3)
            else:
                ax.plot(x, y, color=line, lw=lw)
                ax.scatter(x, y, s=36, marker=marker, facecolors=face,
                           edgecolors=edge, linewidths=0.3, zorder=3)
            measured.append("marker outlines"
                            in cf.check_line_weight(fig, scale=1.0)[1])
            plt.close(fig)
    assert measured == [(lw >= 5) == (edges == "halo")] * 6, measured


@pytest.mark.parametrize("lw, ground", [(4.0, False), (5.0, True)])
def test_a_line_is_ground_for_its_own_marks_once_it_covers_their_rim(lw,
                                                                     ground):
    """`_marks_rim`: a line under 6pt marks, 6.3pt drawn with their 0.3pt
    edge, is their ground past about 0.7 of that width. White edges are a
    halo on a 4pt line and an outline on a 5pt one."""
    import numpy as np
    x = np.linspace(0, 1, 12)
    fig, ax = plt.subplots(figsize=(4, 3))
    ax.plot(x, 0.2 + 0.6 * x, "o-", color="#222222", lw=lw, ms=6,
            mfc=OKABE[0], mec="white", mew=0.3)
    detail = cf.check_line_weight(fig, scale=1.0)[1]
    plt.close(fig)
    assert ("marker outlines" in detail) is ground, detail


@pytest.mark.parametrize("offset", [0.0, 0.078])
def test_a_band_reads_alike_drawn_as_a_wide_line_or_a_fill(offset):
    """White 0.3pt edges on marks inside a dark band are an outline whether
    the band is a 20pt line or a `fill_between` band about 23pt across. With
    strokes kept out of the ground, the line's band read as a halo. Marks
    along the band's edge read alike both ways too, at 100, 200 and 300
    dpi."""
    import numpy as np
    x = np.linspace(0, 1, 12)
    y = 0.2 + 0.6 * x
    measured = []
    for dpi in (100, 200, 300):
        for band in ("line", "fill"):
            fig, ax = plt.subplots(figsize=(4, 3), dpi=dpi)
            ax.set_xlim(-0.05, 1.05)
            ax.set_ylim(0, 1)
            if band == "line":
                ax.plot(x, y, color="#222222", lw=20, solid_capstyle="butt")
            else:
                ax.fill_between(x, y - 0.078, y + 0.078, color="#222222",
                                lw=0)
            ax.scatter(x, y + offset, s=36, color=OKABE[0],
                       edgecolors="white", linewidths=0.3, zorder=3)
            measured.append("marker outlines"
                            in cf.check_line_weight(fig, scale=1.0)[1])
            plt.close(fig)
    assert len(set(measured)) == 1, measured
    assert measured[0] or offset, measured


@pytest.mark.parametrize("layout", ["apart", "overlapping"])
def test_an_earlier_axes_is_ground_only_where_its_box_meets_the_marks(layout):
    """`_ground_layers` gives an earlier axes that does not hold the marks'
    axes its patch alone unless the two boxes meet. What that costs: an
    unclipped line drawn from a panel beside them, across the marks, is not
    ground."""
    fig = plt.figure(figsize=(6, 3))
    left = fig.add_axes((0.1, 0.1, 0.35, 0.8))
    right = fig.add_axes((0.55 if layout == "apart" else 0.3, 0.1, 0.35, 0.8))
    line, = left.plot([0, 3], [0.5, 0.5], lw=8, clip_on=False)
    left.set_xlim(0, 1)
    marks = right.scatter([0.5], [0.5], s=36, edgecolors="white")
    fig.canvas.draw()
    try:
        layers = cf._ground_layers(fig, upto=right, below=marks)
        assert any(a is left.patch for a in layers)
        assert any(a is line for a in layers) is (layout == "overlapping")
    finally:
        plt.close(fig)


def test_contrast_stack_reads_every_spelling_of_graded_fills_alike():
    """Three one-colour fills at graded alpha, written six ways matplotlib
    allows. Patches went ungrouped, so `bar` and `axvspan` read four levels
    where a `PatchCollection` of the same bars read two."""
    from matplotlib.collections import PatchCollection
    from matplotlib.colors import to_rgba
    from matplotlib.patches import Rectangle
    c, alphas = OKABE[4], (0.2, 0.4, 0.6)
    spellings = [
        lambda ax: [ax.bar([i], [1], color=c, alpha=a)
                    for i, a in enumerate(alphas)],
        lambda ax: ax.bar([0, 1, 2], [1, 1, 1],
                          color=[to_rgba(c, a) for a in alphas]),
        lambda ax: [ax.add_collection(PatchCollection(
            [Rectangle((i, 0), 0.8, 1)], facecolor=c, alpha=a))
            for i, a in enumerate(alphas)],
        lambda ax: ax.add_collection(PatchCollection(
            [Rectangle((i, 0), 0.8, 1) for i in range(3)],
            facecolor=[to_rgba(c, a) for a in alphas])),
        lambda ax: [ax.fill_between([i, i + 0.8], 0, 1, color=c, alpha=a)
                    for i, a in enumerate(alphas)],
        lambda ax: [ax.axvspan(i, i + 0.8, color=c, alpha=a)
                    for i, a in enumerate(alphas)],
    ]
    verdicts = set()
    for spell in spellings:
        fig, ax = plt.subplots()
        ax.plot([0, 3], [0, 1], color="k")
        spell(ax)
        verdicts.add(cf.check_contrast_stack(fig))
        plt.close(fig)
    assert len(verdicts) == 1, verdicts
    assert next(iter(verdicts))[0] is True, verdicts


@pytest.mark.parametrize("bands", [(0.2, 0.4), (0.2, 0.3, 0.4)])
def test_two_interval_bands_are_one_level_as_three_are(bands):
    """A median line, a shaded span and two bands failed at four levels.
    Adding a third band made the figure pass."""
    import numpy as np
    x = np.linspace(0, 1, 20)
    fig, ax = plt.subplots()
    ax.plot(x, x, color="#0072B2")
    ax.axvspan(0.6, 0.8, color="#777570", alpha=0.15)
    for k, a in enumerate(bands):
        ax.fill_between(x, x - 0.3 + 0.1 * k, x + 0.3 - 0.1 * k,
                        color="#0072B2", alpha=a, linewidth=0)
    status, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert status is True, detail


def test_contrast_stack_keeps_a_line_at_a_graded_bar_alpha():
    """A graded run was dropped by value, so a line at 0.4 beside bars at
    0.2, 0.4 and 0.6 lost its level: four levels read as three."""
    fig, ax = plt.subplots()
    for i, a in enumerate((0.2, 0.4, 0.6)):
        ax.bar([i], [1], color=OKABE[0], alpha=a)
    ax.plot([0, 2], [0, 1], color=OKABE[3], alpha=0.4)
    ax.plot([0, 2], [0.5, 0.5], color="k")
    ax.plot([0, 2], [0.2, 0.8], color=OKABE[5], alpha=0.8)
    ok, detail = cf.check_contrast_stack(fig)
    plt.close(fig)
    assert "[0.4, 0.6, 0.8, 1.0]" in detail, detail
    assert ok is False, detail


# --- detail strings a reader acts on ----------------------------------------

def test_the_fonts_fix_names_the_action_and_the_reason_follows():
    """The fix clause held the reason, with the action trailing after a
    semicolon."""
    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    ax.plot([0, 1], [0, 1])
    with plt.rc_context({"pdf.fonttype": 3, "ps.fonttype": 3}):
        _, rows = cf.audit(fig)
    plt.close(fig)
    detail = next(d for n, _, d in rows if n == "Fonts")
    fix = detail.split("  [FIX] ", 1)[1].split("  [WHY] ")[0]
    assert "42" in fix and "venues" not in fix, detail
    assert "venues" in detail.split("  [WHY] ", 1)[1], detail


@pytest.mark.parametrize("text", [None, "Validation loss"])
def test_both_alt_text_warnings_name_a_fix_in_plain_words(clean, text):
    if text:
        cf.describe(clean, text)
    _, rows = cf.audit(clean)
    detail = next(d for n, _, d in rows if n == "Alt text")
    assert "  [FIX] " in detail, detail
    assert "discharged" not in detail and "—" not in detail, detail


def _two_labelled(hues, legend=True, texts=(), draw="plot", **kw):
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    for i, h in enumerate(hues):
        if draw == "plot":
            ax.plot([0, 1], [i, i + 1], color=h, label=f"run {i}", **kw)
        else:
            ax.bar([i], [i + 1], color=h, label=f"run {i}", **kw)
    if legend:
        ax.legend()
    for i, s in enumerate(texts):
        ax.text(0.1, i + 0.5, s)
    status, detail = cf.check_series_color(fig)
    plt.close(fig)
    return status, detail


def test_a_faint_series_named_only_by_a_legend_warns():
    """`check_palette` warned on these two hues and `audit` passed them."""
    status, detail = _two_labelled(["#E69F00", "#56B4E9"])
    assert status == "warn" and "'run 0' in #e69f00 at 2.2:1" in detail, detail
    status, detail = _two_labelled(["#E69F00", "#0072B2"])
    assert status == "warn" and "run 1" not in detail, detail


@pytest.mark.parametrize("hues, kw", [
    (["#0072B2", "#D55E00"], {}),
    (["#E69F00", "#56B4E9"], {"texts": ("run 0", "run 1")}),
    (["#E69F00", "#56B4E9"], {"legend": False}),
    (["#E69F00", "#56B4E9"], {"draw": "bar", "edgecolor": "black", "linewidth": 1}),
], ids=["dark hues", "direct labels", "no legend", "outlined bars"])
def test_the_faint_series_warning_stays_off(hues, kw):
    """With no legend, `Identity channel` is the row that speaks."""
    status, detail = _two_labelled(hues, **kw)
    assert status is True, detail


@pytest.mark.parametrize("grey", ["#777570", "#777571", "gray", "#3a3a3a", "#c3c2b7"])
def test_an_unlabelled_neutral_line_is_furniture_in_any_grey(grey):
    """`#777570` passed and `#777571` failed, 7.8 dE from the green."""
    def row(label=None, color=grey):
        fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
        ax.plot([0, 1], [0, 1], color="#0072B2", label="a")
        ax.plot([0, 1], [1, 0], color="#009E73", label="b")
        ax.axhline(0.5, color=color, label=label)
        ax.legend()
        hues = {h for h, _ in cf._data_colors(fig)}
        status, detail = cf.check_series_color(fig)
        plt.close(fig)
        return status, detail, hues
    status, detail, hues = row()
    assert status is True and hues == {"#0072b2", "#009e73"}, detail
    # The controls: a label makes it a series, and a hue is never neutral.
    if grey == "#777571":
        assert "#777571" in row(label="control")[2]
        assert "#7a7090" in row(color="#7a7090")[2]


def _rounded(h):
    return tuple(round(c, 2) for c in matplotlib.colors.to_rgb(h))


@pytest.mark.parametrize("hue", ["#E69F00", "#56B4E9", "#009E73", "#0072B2",
                                 "#D55E00", "#CC79A7"])
def test_one_hue_in_two_spellings_is_one_series(hue):
    """A line in a hex and its band in rounded RGB failed for five of six."""
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    ax.plot([0, 1], [0, 1], color=hue, label="mean")
    ax.fill_between([0, 1], [-0.1, 0.9], [0.1, 1.1], color=_rounded(hue),
                    alpha=0.2)
    ax.scatter([0, 1], [0, 1], color=_rounded(hue), label="mean")
    color = cf.check_series_color(fig)
    named = cf.check_identity_channel(fig)
    plt.close(fig)
    assert color[0] is True and "up to 1 data hue" in color[1], color
    assert named[0] is True, named


@pytest.mark.parametrize("step, labels, ok", [
    (2, (None, None), True),
    (3, (None, None), False),
    (2, ("a", "a"), True),
    (2, ("a", "b"), False),
], ids=["within", "past", "same label", "two labels"])
def test_two_labels_in_nearly_one_hue_still_fail(step, labels, ok):
    fig, ax = plt.subplots(figsize=(4, 3), constrained_layout=True)
    for i, label in enumerate(labels):
        ax.plot([0, 1], [i, 1 - i], label=label,
                color=(0, (114 + i * step) / 255, 178 / 255))
    status, detail = cf.check_series_color(fig)
    plt.close(fig)
    assert (status is not False) is ok, detail


def test_every_ink_token_is_neutral_by_the_spread_rule():
    spreads = [max(c) - min(c) for c in
               (bytes.fromhex(h[1:]) for h in cf.INK_TOKENS)]
    assert max(spreads) == cf.NEUTRAL_SPREAD_MAX


def test_series_color_names_the_panel_and_says_a_shared_finding_once():
    """Two panels drawing the same pair printed the same two clauses twice,
    with nothing saying which panel each came from."""
    fig, (a, b) = plt.subplots(1, 2, figsize=(6, 2.4), constrained_layout=True)
    for ax in (a, b):
        ax.plot([0, 1], [0, 1], color="#0072B2", label="one")
        ax.plot([0, 1], [1, 0], color="#E69F00", label="two")
        ax.legend()
    _, rows = cf.audit(fig)
    plt.close(fig)
    detail = next(d for n, _, d in rows if n == "Series color")
    assert detail.count("ax0, ax1: ") == 1 and "ax0: " not in detail, detail
    assert "CVD worst" in detail and "normal vision worst" in detail, detail


def test_series_color_keeps_findings_that_differ_by_panel_apart():
    fig, (a, b) = plt.subplots(1, 2, figsize=(6, 2.4), constrained_layout=True)
    a.plot([0, 1], [0, 1], color="#0072B2")
    a.plot([0, 1], [1, 0], color="#E69F00")
    b.plot([0, 1], [0, 1], color="#009E73")
    b.plot([0, 1], [1, 0], color="#CC79A7")
    _, rows = cf.audit(fig)
    plt.close(fig)
    detail = next(d for n, _, d in rows if n == "Series color")
    assert "ax0: " in detail and "ax1: " in detail, detail

"""Every suggestion that ships a snippet is executed against a figure that
fails its gate, and the gate has to pass afterwards.

This is the only test shape that can catch a suggestion which does not work.
Reading the message tells you a fix was named; running it tells you the fix
was real. `check_overplotting` advised adding transparency for as long as
nobody ran it, against a gate that measures nearest-neighbour distance in
pixels and never reads alpha.
"""

import matplotlib.pyplot as plt
import numpy as np
import pytest

import check_figure as cf
import suggest_fixes as sf


# A figure that fails the named gate, one per remedy that ships code. Kept here
# rather than beside the remedy because a broken figure is test scaffolding,
# while the remedy is the thing being shipped.
def _broken_clipping():
    # Rotated tick labels taller than the default bottom margin: the case
    # constrained layout exists for. A label physically longer than the figure
    # would be a fixture no layout engine can rescue, which would report the
    # snippet as broken when the figure is.
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.plot(range(5), range(5))
    ax.set_xticks(range(5))
    ax.set_xticklabels([f"category number {i}" for i in range(5)], rotation=90)
    return fig


def _broken_axis_redundancy():
    fig, axes = plt.subplots(1, 2, figsize=(6, 2))
    for ax in axes:
        ax.plot([0, 1], [0, 1])
        ax.set_ylabel("shared quantity")
    return fig


def _broken_contour_dash():
    fig, ax = plt.subplots()
    x = np.linspace(-3, 3, 40)
    X, Y = np.meshgrid(x, x)
    ax.contour(X, Y, np.sin(X) * np.cos(Y), colors="black")
    return fig


def _broken_fonts():
    plt.rcParams["pdf.fonttype"] = 3
    plt.rcParams["ps.fonttype"] = 3
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    return fig


def _broken_alt_text():
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    return fig


def _broken_contrast_stack():
    fig, ax = plt.subplots()
    for alpha in (0.3, 0.4):
        ax.plot([0, 1], [0, 1], alpha=alpha)
    return fig


def _broken_mark_ratio():
    fig, ax = plt.subplots()
    ax.scatter([0, 1, 2], [0, 1, 2], s=[10, 10, 900])
    return fig


def _broken_colormap():
    fig, ax = plt.subplots()
    ax.imshow(np.random.default_rng(0).random((8, 8)), cmap="jet")
    return fig


BROKEN = {
    "Clipping": _broken_clipping,
    "Axis redundancy": _broken_axis_redundancy,
    "Contour dash": _broken_contour_dash,
    "Fonts": _broken_fonts,
    "Alt text": _broken_alt_text,
    "Contrast stack": _broken_contrast_stack,
    "Mark ratio": _broken_mark_ratio,
    "Colormap kind": _broken_colormap,
}

GATE_BY_NAME = {g.name: g for g in cf.GATES}

WITH_CODE = [r for r in sf.REMEDIES if r.code]


def _run_gate(gate, fig):
    """A gate, given whatever `audit` would have given it."""
    r, canvas = cf._renderer(fig)
    available = {"r": r, "canvas": canvas, "scale": None, "placed_frac": 1.0,
                 "venue": None, "context_axes": None}
    return gate.func(fig, **{n: available[n] for n in gate.needs})


@pytest.mark.parametrize("remedy", WITH_CODE,
                         ids=lambda r: f"{r.gate}: {r.suggestion[:32]}")
def test_a_suggestion_with_code_actually_fixes_its_gate(remedy):
    """Build the defect, run the shipped snippet, and require the verdict to
    move. A snippet that leaves the gate where it was is a wrong suggestion,
    however well it reads."""
    gate = GATE_BY_NAME[remedy.gate]
    fig = BROKEN[remedy.gate]()
    try:
        before, detail = _run_gate(gate, fig)
        assert before is not True, (
            f"the fixture for {remedy.gate} does not fail it, so this test "
            f"would pass without the snippet doing anything: {detail}")

        exec(remedy.code, {"fig": fig, "plt": plt, "check_figure": cf})

        after, detail = _run_gate(gate, fig)
        assert after is True, (
            f"{remedy.gate} still reports {after!r} after running the snippet "
            f"this file offers as the fix: {detail}")
    finally:
        plt.close(fig)


def test_the_shared_axis_snippet_puts_the_panels_on_one_scale():
    """`label_outer` alone cleared the row on +-1.10 beside +-2.09, with only
    the left scale labelled."""
    x = np.linspace(0, 10, 100)
    fig, (a, b) = plt.subplots(1, 2, figsize=(6, 2.5), constrained_layout=True)
    a.plot(x, np.sin(x))
    b.plot(x, 1.9 * np.sin(x))
    for ax in (a, b):
        ax.set_ylabel("Signal")
    remedy = next(r for r in WITH_CODE if r.gate == "Axis redundancy")
    try:
        assert _run_gate(GATE_BY_NAME["Axis redundancy"], fig)[0] is False
        exec(remedy.code, {"fig": fig, "plt": plt})
        ok, detail = _run_gate(GATE_BY_NAME["Axis redundancy"], fig)
        assert a.get_ylim() == b.get_ylim()
    finally:
        plt.close(fig)
    assert ok is True, detail


def test_the_mark_ratio_clip_clears_any_sizes_it_is_given():
    """`5 * min` over `min` lands a few ulp over 5, and the clip left the row
    failing on 139 of 400 random size arrays. A size of 0 draws nothing, and
    clipped the whole collection to 0."""
    clip = next(r for r in WITH_CODE if r.gate == "Mark ratio")
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots()
    try:
        for trial in range(200):
            s = rng.uniform(1, 500, 20)
            s[0] = 0 if trial % 2 else s[0]
            coll = ax.scatter(range(20), range(20), s=s)
            exec(clip.code, {"fig": fig, "plt": plt})
            ok, detail = cf.check_mark_ratio(fig)
            assert ok is True, (trial, detail)
            assert coll.get_sizes()[1:].min() == s[1:].min()
            coll.remove()
    finally:
        plt.close(fig)


def test_the_colormap_snippet_leaves_the_maps_the_row_did_not_name():
    fig, axes = plt.subplots(1, 3)
    data = np.random.default_rng(0).random((8, 8))
    for ax, name in zip(axes, ("jet", "RdBu", "twilight")):
        ax.imshow(data, cmap=name)
    remedy = next(r for r in WITH_CODE if r.gate == "Colormap kind")
    try:
        exec(remedy.code, {"fig": fig, "plt": plt})
        names = [ax.images[0].get_cmap().name for ax in axes]
        ok, detail = cf.check_colormap(fig)
    finally:
        plt.close(fig)
    assert names == ["viridis", "RdBu", "twilight"]
    assert ok is True, detail


def test_every_remedy_names_a_gate_that_exists():
    """A remedy for a renamed or deleted gate is unreachable, and `suggest`
    would drop it silently rather than raise."""
    unknown = sorted({r.gate for r in sf.REMEDIES} - set(GATE_BY_NAME))
    assert not unknown, f"REMEDIES names gates that are not in GATES: {unknown}"


def test_every_code_backed_remedy_has_a_fixture():
    """The round-trip is the point. A snippet with no figure to run against is
    an untested claim wearing the same shape as a tested one."""
    missing = sorted({r.gate for r in WITH_CODE} - set(BROKEN))
    assert not missing, (
        f"these remedies ship code with no broken figure to prove it on: "
        f"{missing}")


def test_suggest_offers_nothing_for_a_clean_run():
    rows = [(g.name, True, "fine") for g in cf.GATES]
    assert sf.suggest(rows) == []


def test_suggest_covers_a_gate_that_warns_not_only_one_that_fails():
    """Advisory rows are where most of the remedies are: Overplotting, Alt
    text, Contour dash and Fonts never fail a build, and are exactly the rows
    a reader is most likely to want an answer for."""
    rows = [(g.name, "warn" if g.name == "Alt text" else True, "d")
            for g in cf.GATES]
    assert [name for name, _ in sf.suggest(rows)] == ["Alt text"]


def test_a_gate_with_no_remedy_is_skipped_rather_than_padded():
    """`check_collisions` has no remedy anywhere in this project, because
    which of two colliding labels is free to move is not something either
    file can see. It should produce nothing, not a restatement."""
    rows = [(g.name, g.name != "Text collision", "d") for g in cf.GATES]
    assert sf.suggest(rows) == []


def test_the_overplotting_remedy_does_not_advise_transparency():
    """The suggestion this whole file exists to have caught. `check_overplotting`
    reads offsets and sizes; alpha is not among them, so transparency cannot
    move the row and must not be offered as though it could."""
    text = " ".join(r.suggestion.lower() for r in sf.REMEDIES
                    if r.gate == "Overplotting")
    assert "transparen" in text, (
        "the remedy no longer mentions transparency at all; it should still "
        "say why transparency is not the answer, or this row goes back to "
        "being advice people retry")
    assert "do not help" in text or "does not help" in text


def test_the_overplotting_docstring_does_not_advise_what_its_message_rules_out():
    """The gate's message says transparency and hollow markers do not move the
    row, and the test below measures it. The docstring listed both as fixes."""
    doc = " ".join(cf.check_overplotting.__doc__.split()).lower()
    for advice in ("add transparency", "use hollow markers"):
        assert advice not in doc, (
            f"check_overplotting's docstring advises '{advice}', which its own "
            "message and test_transparency_really_does_not_move_the_overplotting_gate "
            "rule out")


def test_the_mark_ratio_clip_says_what_it_costs():
    """The snippet is right for one ornament among alike marks and wrong for a
    size encoding, and the round trip above cannot tell the two apart: its
    fixture is an ornament, and the assertion is that the gate goes green,
    which clipping achieves either way. So the text has to carry the warning
    the harness cannot."""
    clip = next(r for r in sf.REMEDIES if r.gate == "Mark ratio" and r.code)
    assert "clip" in clip.suggestion.lower() and "destroy" in clip.suggestion, (
        "the clip remedy no longer says that clipping destroys a size "
        "encoding, which is the only thing standing between a reader and a "
        "green audit on a figure that no longer says what it said")
    graded = [r for r in sf.REMEDIES if r.gate == "Mark ratio" and not r.code]
    assert graded, "there is no remedy left for the graded case"


def test_clipping_a_size_encoding_really_does_destroy_it():
    """The measurement behind the remedy above, asserted rather than trusted.

    This is the shape of defect the round-trip harness is blind to by
    construction: the snippet moves the gate to green, so the test passes,
    while the figure it produces no longer carries the data it was drawn to
    carry."""
    rng = np.random.default_rng(0)
    value = rng.uniform(1, 40, 60)
    fig, ax = plt.subplots()
    try:
        coll = ax.scatter(rng.random(60), rng.random(60), s=value * 20.0)
        assert cf.check_mark_ratio(fig)[0] is False
        assert len({round(float(v), 6) for v in coll.get_sizes()}) == 60

        clip = next(r for r in sf.REMEDIES if r.gate == "Mark ratio" and r.code)
        exec(clip.code, {"fig": fig, "plt": plt, "check_figure": cf})

        after = coll.get_sizes()
        assert cf.check_mark_ratio(fig)[0] is True, (
            "the snippet no longer moves the gate, so this test proves nothing")
        flattened = int((after == after.max()).sum())
        assert flattened == 52, flattened
        drawn_alike = value[after == after.max()]
        assert drawn_alike.max() / drawn_alike.min() > 6.0, (
            "the clipped marks no longer span a wide range of values, so the "
            "cost this test exists to state has gone away")
    finally:
        plt.close(fig)


def test_transparency_really_does_not_move_the_overplotting_gate():
    """The measurement behind the remedy above, asserted rather than trusted."""
    rng = np.random.default_rng(0)
    xy = rng.normal(size=(4000, 2))
    figs = []
    try:
        for kwargs in ({}, {"alpha": 0.15}, {"facecolors": "none"}):
            fig, ax = plt.subplots()
            figs.append(fig)
            ax.scatter(xy[:, 0], xy[:, 1], s=400, **kwargs)
            status, _ = cf.check_overplotting(fig)
            assert status == "warn", (
                f"scatter with {kwargs or 'no adjustment'} no longer "
                "overplots, so this test proves nothing")

        fig, ax = plt.subplots()
        figs.append(fig)
        ax.hexbin(xy[:, 0], xy[:, 1], gridsize=30)
        assert cf.check_overplotting(fig)[0] is True, (
            "binning is what the remedy offers instead, and it no longer works")
    finally:
        for fig in figs:
            plt.close(fig)


# --- the rows that did not run ------------------------------------------------
# The three gates that cannot always run warn when they do not, so `suggest`
# reaches their rows, and every remedy in this file answers the question its
# gate asks when it does run. Without the mark, a missing style sheet is
# answered with "apply the sheet inside the same rc_context" and a missing
# `check_palette.py` with "use viridis", which are answers to questions nobody
# asked.

def _rows_that_could_not_run(monkeypatch):
    """The three real details, from the three checks, with nothing to run on."""
    monkeypatch.setattr(cf, "_sibling", lambda name: None)
    monkeypatch.setattr(cf, "_style_sheet", lambda: None)
    fig, ax = plt.subplots()
    try:
        ax.plot([0, 1], [0, 1], color="#0072b2", label="a")
        ax.plot([0, 1], [1, 0], color="#d55e00", label="b")
        ax.imshow(np.random.default_rng(0).random((4, 4)), cmap="viridis")
        return [("Series color", *cf.check_series_color(fig)),
                ("Colormap kind", *cf.check_colormap(fig)),
                ("Style sheet", *cf.check_style_sheet(fig))]
    finally:
        plt.close(fig)


def test_the_three_rows_that_can_report_they_did_not_run_say_so(monkeypatch):
    for name, status, detail in _rows_that_could_not_run(monkeypatch):
        assert status == "warn", name
        assert detail.startswith(cf.DID_NOT_RUN), (name, detail)


def test_a_row_that_did_not_run_gets_no_remedy(monkeypatch):
    rows = _rows_that_could_not_run(monkeypatch)
    assert {name for name, _, _ in rows} <= {r.gate for r in sf.REMEDIES}, (
        "this test proves nothing unless all three gates have a remedy to skip")
    assert sf.suggest(rows) == []

    unmarked = [(n, s, d[len(cf.DID_NOT_RUN):]) for n, s, d in rows]
    assert [n for n, _ in sf.suggest(unmarked)] == [n for n, _, _ in rows], (
        "the mark is what skips the row, and the gate name is not")


def test_both_files_carry_the_same_mark():
    """Written out in each rather than imported, because this one is the
    optional third file and cannot require the module it describes."""
    assert sf.DID_NOT_RUN == cf.DID_NOT_RUN


def test_a_gate_that_raised_gets_no_remedy(monkeypatch):
    """A crashed gate measured nothing about the figure, so `suggest` gives
    it no remedy."""
    gate = next(g for g in cf.GATES if g.name in {r.gate for r in sf.REMEDIES})

    def boom(fig, **_):
        raise RuntimeError("boom")
    monkeypatch.setattr(cf, "GATES", [gate._replace(func=boom)])
    fig = plt.figure()
    _, rows = cf.audit(fig)
    plt.close(fig)
    assert rows[0][2].startswith(cf.GATE_RAISED), rows
    assert sf.suggest(rows) == []


def test_both_files_carry_the_same_crash_mark():
    assert sf.GATE_RAISED == cf.GATE_RAISED

"""`strict_accessibility`: the opt-in mode that fails what the default audit
warns about or does not measure.

Two rows change. A missing or short description fails instead of warning, and
`Mark contrast` holds each categorical mark to 3:1 against the ground it is
drawn on. The default audit's rows stay as they are.
"""
import json
import pathlib
import re

import matplotlib.pyplot as plt
import numpy as np
import pytest

import check_figure as cf
from test_script_route import run_cli, write

TEXT = ("Two runs against time. Run 0 rises from 0 to 9 over the ten seconds "
        "while run 1 falls from 9 to 0; they cross at 5 s.")
DARK, OTHER, PALE = "#0072B2", "#D55E00", "#F7F3A0"


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def lines(*colors, text=TEXT, **kw):
    fig, ax = plt.subplots(constrained_layout=True)
    for i, c in enumerate(colors):
        ax.plot([0, 1, 2], [i, i + 1, i + 3], color=c, label=f"run {i}", **kw)
    if text:
        cf.describe(fig, text)
    return fig, ax


def strict(fig):
    ok, rows = cf.audit(fig, strict_accessibility=True)
    return ok, {name: (status, detail) for name, status, detail in rows}


def contrast(fig):
    return strict(fig)[1]["Mark contrast"]


def test_the_default_audit_keeps_its_rows():
    fig, _ = lines(DARK, PALE, text=None)
    rows = {name: status for name, status, _ in cf.audit(fig)[1]}
    assert list(rows) == [g.name for g in cf.GATES]
    assert rows["Alt text"] == "warn"


def test_a_described_figure_in_dark_hues_passes():
    fig, _ = lines(DARK, OTHER)
    ok, rows = strict(fig)
    assert rows["Mark contrast"][0] is True, rows["Mark contrast"]
    assert rows["Alt text"][0] is True
    assert ok


@pytest.mark.parametrize("text", [None, "Loss by epoch."])
def test_a_missing_or_short_description_fails(text):
    fig, _ = lines(DARK, OTHER, text=text)
    ok, rows = strict(fig)
    assert not ok
    assert rows["Alt text"][0] is False
    assert "[FIX]" in rows["Alt text"][1]
    assert "ignore this row" not in rows["Alt text"][1]


def test_a_pale_line_fails_and_is_named_with_its_ratio():
    fig, _ = lines(DARK, PALE)
    status, detail = contrast(fig)
    assert status is False
    assert PALE.lower() in detail and DARK.lower() not in detail
    assert "ax0" in detail and "[FIX]" in detail


def test_transparency_counts():
    """#0072B2 is 5.2:1 on white and falls under 3:1 at alpha 0.3."""
    assert contrast(lines(DARK)[0])[0] is True
    assert contrast(lines(DARK, alpha=0.3)[0])[0] is False


def test_the_ground_is_the_axes_face_and_not_white():
    fig, ax = lines(PALE)
    ax.set_facecolor("#111111")
    assert contrast(fig)[0] is True
    fig, ax = lines(DARK)
    ax.set_facecolor("#003355")
    assert contrast(fig)[0] is False


def test_a_twin_axes_is_read_on_its_hosts_face():
    fig, ax = plt.subplots()
    ax.set_facecolor("#111111")
    ax.twinx().plot([0, 1, 2], [0, 1, 3], color=PALE)
    assert contrast(fig)[0] is True


@pytest.mark.parametrize("draw", [
    lambda ax, edge: ax.bar([0, 1], [1, 2], color=PALE, edgecolor=edge),
    lambda ax, edge: ax.scatter([0, 1], [1, 2], color=PALE, edgecolor=edge),
    lambda ax, edge: ax.fill_between([0, 1], [1, 2], color=PALE,
                                     edgecolor=edge),
    lambda ax, edge: ax.plot([0, 1], [1, 2], "o", color=PALE, mec=edge),
], ids=["bar", "scatter", "fill_between", "markers"])
def test_a_dark_outline_carries_a_pale_fill(draw):
    for edge, want in (("#333333", True), (PALE, False)):
        fig, ax = plt.subplots()
        draw(ax, edge)
        assert contrast(fig)[0] is want, (edge, contrast(fig))


def test_one_pale_point_in_a_dark_scatter_fails():
    fig, ax = plt.subplots()
    ax.scatter([0, 1, 2], [0, 1, 2], c=[DARK, DARK, PALE])
    status, detail = contrast(fig)
    assert status is False and PALE.lower() in detail


def test_an_edge_that_is_not_drawn_does_not_rescue_a_fill():
    fig, ax = plt.subplots()
    ax.bar([0, 1], [1, 2], color=PALE, edgecolor="#333333", linewidth=0)
    assert contrast(fig)[0] is False


def test_an_event_plot_is_measured():
    """`EventCollection.get_linewidth` returns a number where every other
    collection returns a list. Two matplotlib gallery scripts raised on it."""
    for color, want in ((DARK, True), (PALE, False)):
        fig, ax = plt.subplots()
        ax.eventplot([1, 2, 3], colors=color)
        assert contrast(fig)[0] is want, contrast(fig)


def test_what_it_cannot_measure_warns_rather_than_passes():
    fig, ax = plt.subplots()
    ax.imshow(np.eye(4))
    assert contrast(fig)[0] is True
    assert contrast(fig)[1].startswith(cf.NOTHING_TO_CHECK)
    ax.plot([0, 3], [0, 3], color=PALE)
    status, detail = contrast(fig)
    assert status == "warn" and "ax0" in detail
    fig, ax = plt.subplots()
    ax.scatter([0, 1, 2], [0, 1, 2], c=[0.0, 0.5, 1.0])
    assert contrast(fig)[0] == "warn"


def test_a_failure_is_not_hidden_by_an_unmeasured_panel():
    fig, (a, b) = plt.subplots(1, 2)
    a.imshow(np.eye(4))
    a.plot([0, 3], [0, 3], color=DARK)
    b.plot([0, 3], [0, 3], color=PALE)
    status, detail = contrast(fig)
    assert status is False and "ax1" in detail and "ax0" in detail


def test_the_ratio_is_not_rounded_up_to_the_floor(monkeypatch):
    """WCAG: 2.999:1 does not meet 3:1."""
    fig, _ = lines("#959595")
    ratio = cf._contrast_255((149,) * 3, (255,) * 3)
    assert ratio == pytest.approx(2.9958, abs=1e-3)
    status, detail = contrast(fig)
    assert status is False
    assert "2.99:1" in detail


def test_the_four_house_hues_the_fix_names_pass():
    fig, _ = lines(*cf.MARK_CONTRAST_HUES)
    assert contrast(fig)[0] is True
    import check_palette as cp
    assert cp.check(list(cf.MARK_CONTRAST_HUES), "#ffffff", True)[0]


def test_json_records_the_mode():
    fig, _ = lines(DARK, PALE)
    plain = json.loads(cf.audit_json(fig))
    hard = json.loads(cf.audit_json(fig, strict_accessibility=True))
    assert plain["inputs"]["strict_accessibility"] is False
    assert hard["inputs"]["strict_accessibility"] is True
    assert plain["ok"] and not hard["ok"]


def test_the_report_says_which_mode_ran(capsys):
    fig, _ = lines(DARK, OTHER)
    assert cf.report(fig, "f", strict_accessibility=True)
    assert "strict accessibility" in capsys.readouterr().out
    cf.report(fig, "f")
    assert "strict accessibility" not in capsys.readouterr().out


SCRIPT = """
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(constrained_layout=True)
    ax.plot([0, 1, 2], [0, 1, 3], color="#0072B2")
    ax.set_xlabel("time (s)")
    fig.savefig("line.png")
"""


def test_the_cli_flag_turns_a_passing_script_into_a_failing_one(tmp_path):
    write(tmp_path, SCRIPT)
    assert run_cli("--script", "plot.py", cwd=tmp_path).returncode == 0
    done = run_cli("--script", "plot.py", "--strict-accessibility",
                   cwd=tmp_path)
    assert done.returncode == 1
    assert "[FAIL] Alt text" in done.stdout


def test_the_cli_flag_alone_is_an_error(tmp_path):
    done = run_cli("--strict-accessibility", cwd=tmp_path)
    assert done.returncode == 2 and "--script" in done.stderr


def test_the_page_states_how_many_example_figures_fail(monkeypatch):
    """`docs/gates.md` gives the count, parsed back out and compared. Every
    example is described, so Mark contrast is the only strict row that fails."""
    root = pathlib.Path(__file__).resolve().parents[1]
    page = " ".join((root / "docs" / "gates.md")
                    .read_text(encoding="utf-8").split())
    said = re.search(r"(\d+) of the (\d+) example figures fail the row", page)
    assert said, "docs/gates.md no longer states the count"
    monkeypatch.syspath_prepend(str(root / "examples"))
    import corpus_sweep
    import gallery
    monkeypatch.setattr(gallery, "OUT", None)
    real = cf.audit
    monkeypatch.setattr(cf, "audit", lambda fig, *args, **kw: real(
        fig, *args, **{**kw, "strict_accessibility": True}))
    figures = corpus_sweep.sweep()["figures"]
    status = [{row: s for row, s, _ in rows} for rows in figures.values()]
    assert all(s["Alt text"] == "True" for s in status)
    failing = sum(s["Mark contrast"] == "False" for s in status)
    assert (failing, len(figures)) == tuple(map(int, said.groups()))


@pytest.mark.parametrize("kind", ["line", "bar"])
def test_the_contrast_fix_offers_an_outline_only_where_one_is_read(kind):
    """An outlined line still failed: a path effect is not an edge."""
    fig, ax = plt.subplots()
    if kind == "line":
        ax.plot([0, 1], [0, 1], color="#E69F00")
    else:
        ax.bar([0, 1], [1, 2], color="#E69F00")
    status, detail = cf.check_mark_contrast(fig)
    plt.close(fig)
    assert status is False and "use a darker hue" in detail
    assert ("outline" in detail) is (kind == "bar"), detail
    assert ("edge of 0.5pt or more" in detail) is (kind == "bar"), detail

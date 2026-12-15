"""A PASS that measured nothing says so.

Six rows pass when the figure holds nothing they read. Their detail opens with
`NOTHING_TO_CHECK`, so a reader and a program can tell that PASS apart from one
that measured something and found it clean. The status stays `True`.
"""

import matplotlib.pyplot as plt
import numpy as np
import pytest

import check_figure as cf
import suggest_fixes as sf

ROWS = ("Mark ratio", "Series color", "Identity channel", "Label attribution",
        "Banking", "Colormap kind")


def _rows(fig):
    try:
        _ok, rows = cf.audit(fig)
    finally:
        plt.close(fig)
    return {name: (status, detail) for name, status, detail in rows}


def _empty():
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.bar([0, 1, 2], [1, 2, 3], color="#444444")
    return fig


def _full():
    fig, (ax0, ax1) = plt.subplots(1, 2, figsize=(6, 2.4))
    x = np.linspace(0, 6, 60)
    for k, (colour, name) in enumerate((("#e69f00", "slow"),
                                        ("#0072b2", "fast"))):
        ax0.plot(x, np.sin(x * (k + 1)) + 3 * k, color=colour, label=name)
        ax0.text(x[-1], np.sin(x[-1] * (k + 1)) + 3 * k, name, color=colour)
    ax0.scatter([1, 2, 3], [0, 1, 2], s=[10, 40, 90], color="#444444")
    ax1.imshow(np.arange(16.0).reshape(4, 4), cmap="viridis")
    return fig


@pytest.mark.parametrize("name", ROWS)
def test_a_row_with_nothing_to_read_says_so(name):
    status, detail = _rows(_empty())[name]
    assert status is True, (name, detail)
    assert detail.startswith(cf.NOTHING_TO_CHECK), (name, detail)


def test_a_row_that_measured_something_carries_no_mark():
    rows = _rows(_full())
    marked = {n: d for n, (_s, d) in rows.items()
              if n in ROWS and d.startswith(cf.NOTHING_TO_CHECK)}
    assert marked == {}, marked


def test_the_mark_is_only_on_passing_rows():
    for fig in (_empty(), _full()):
        for name, (status, detail) in _rows(fig).items():
            if detail.startswith(cf.NOTHING_TO_CHECK):
                assert status is True, (name, detail)


def test_a_marked_row_gets_no_remedy():
    """`suggest` skips passing rows already; the mark must not change that."""
    rows = [(n, s, d) for n, (s, d) in _rows(_empty()).items()]
    assert [n for n, _ in sf.suggest(rows)
            if n in ROWS] == []


def _style_row(setup):
    import matplotlib as mpl
    fig, _ax = plt.subplots(figsize=(3, 2))
    try:
        with mpl.rc_context():
            mpl.rcdefaults()
            setup(mpl)
            return cf.check_style_sheet(fig)
    finally:
        plt.close(fig)


def test_a_different_sheet_in_effect_is_nothing_to_check():
    status, detail = _style_row(lambda mpl: plt.style.use("ggplot"))
    assert status is True, detail
    assert detail.startswith(cf.NOTHING_TO_CHECK + "a different sheet"), detail


def test_a_forgotten_sheet_still_warns():
    status, detail = _style_row(lambda mpl: None)
    assert status == "warn", detail
    assert not detail.startswith(cf.NOTHING_TO_CHECK), detail


def test_an_override_on_this_sheet_still_warns():
    def setup(mpl):
        plt.style.use(str(cf._style_sheet()))
        mpl.rcParams["lines.linewidth"] = 3.0
        mpl.rcParams["axes.grid"] = not mpl.rcParams["axes.grid"]
    status, detail = _style_row(setup)
    assert status == "warn", detail

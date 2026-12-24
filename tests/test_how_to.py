"""The task and reference pages against the code they quote. Only what a page
states: the behaviour behind the recipes is gate-side already, and asserting it
twice is what `test_suite_balance.py` catches.

The pages split by Diataxis mode, so what this file reads is spread over three
of them: `how-to.md` holds the recipes and the values they quote,
`gates.md` holds the every-row remedy table, and `cli.md` holds the venue count.
One file still, because the three claims are one claim about `suggest_fixes.py`
and `VENUE_WIDTH_PT` and splitting the test would let a page drop its half
quietly.
"""

import re
import subprocess
import sys

import pytest

from conftest import SCRIPTS

import matplotlib.pyplot as plt

import check_figure as cf
import suggest_fixes as sf

DOCS = SCRIPTS.parent.parent / "docs"
TEXT = (DOCS / "how-to.md").read_text(encoding="utf-8")
GATES_TEXT = (DOCS / "gates.md").read_text(encoding="utf-8")
CLI_TEXT = (DOCS / "cli.md").read_text(encoding="utf-8")

# Counts the pages write in words. A `KeyError` is one that moved.
WORDS = {8: "eight", 9: "nine", 10: "ten", 11: "Eleven", 12: "twelve",
         21: "twenty-one"}


def table_rows():
    """`(row name, has a suggest() entry)` for the first-move table."""
    lines = GATES_TEXT.splitlines()
    start = next(i for i, l in enumerate(lines)
                 if l.startswith("| Row | First move |"))
    end = next(i for i, l in enumerate(lines[start:], start)
               if not l.startswith("|"))
    cells = [l.strip().strip("|").split("|") for l in lines[start + 1:end]]
    return [(c[0].strip(), c[2].strip() == "yes") for c in cells
            if set(c[0].strip()) != {"-"}]


def test_the_table_is_every_gate_in_order_marked_where_a_remedy_exists():
    """A row a reader meets in a report and cannot find here is the failure
    that table exists to fix; a `suggest()` mark on a row with no remedy
    promises a line that will not print. Length first: a parser that matched
    nothing would agree with anything."""
    assert len(table_rows()) > 1
    assert [n for n, _ in table_rows()] == [g.name for g in cf.GATES]
    assert ({n for n, marked in table_rows() if marked}
            == {r.gate for r in sf.REMEDIES})


def test_the_prose_counts_the_remedies_it_marks():
    with_remedy = len({r.gate for r in sf.REMEDIES})
    assert (f"{WORDS[with_remedy]} rows carry a remedy" in GATES_TEXT
            and f"{WORDS[sum(1 for r in sf.REMEDIES if r.code)]} of those"
            in GATES_TEXT)
    # One of the rest, `check_collisions`, names the two strings and no fix,
    # so the page's count of the others excludes it.
    other = len(cf.GATES) - with_remedy
    assert (f"{WORDS[other - 1].capitalize()} of the other {WORDS[other]} "
            "name their fix" in " ".join(GATES_TEXT.split()))
    assert "Text collision names the two strings and no fix" in \
        " ".join(GATES_TEXT.split())


def dejavu_x_height(scale):
    """The x-height a 10pt DejaVu Sans label lands at, on the page."""
    from matplotlib import font_manager as fm
    frac = cf.x_height_fraction(fm.findfont("DejaVu Sans",
                                            fallback_to_default=False))
    return 10 * scale * frac


def quoted_from_code():
    """`(page text, string)` the pages state, computed from what each is about.

    The figure is the placement section's own: 4 inches wide, 10pt labels."""
    fig, ax = plt.subplots(figsize=(4, 2.5))
    ax.plot([0, 1], [0, 1])
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    try:
        out = [f">>> check_form(fig)\n{cf.check_form(fig)}"]
        for call, kwargs in ((")", {}), (", placed_frac=0.48)", {"placed_frac": 0.48})):
            scale = cf.page_scale(fig, venue="neurips", **kwargs)
            # `float()` is quoted too: the scale is a numpy.float64.
            out.append(f'>>> float(page_scale(fig, venue="neurips"{call})\n'
                       f"{float(scale)!r}")
    finally:
        plt.close(fig)
    listed = subprocess.run([sys.executable, "check_figure.py", "--venues"],
                            cwd=SCRIPTS, capture_output=True, text=True).stdout
    venues = len(re.findall(r"^\s+\S+\s+[\d.]+ pt", listed, re.M))
    return ([("how-to.md", q) for q in out]
            + [("how-to.md", f"over the {cf.TYPE_FLOOR_PT:g}pt floor, but "
                             "their DejaVu Sans x-height is "
                             f"{dejavu_x_height(0.6624666666666666):.1f}pt"),
               ("how-to.md",
                f"passes at {cf.ALT_TEXT_MIN_CHARS} characters or more"),
               ("cli.md", f"prints all {WORDS[venues]} widths")])


@pytest.mark.parametrize("page,quoted", quoted_from_code(),
                         ids=lambda q: q[:40] if isinstance(q, str) else q)
def test_the_page_quotes_what_the_code_returns(page, quoted):
    assert quoted in {"how-to.md": TEXT, "cli.md": CLI_TEXT}[page]


# --- the venue table ---------------------------------------------------------
# The count above says the table has as many rows as the dict, not what the
# numbers in them are. Each width is read off a LaTeX log, and each is a chance
# to transpose a digit between the log and the page. A width that
# disagrees with the dict certifies type against a width nothing measures.

def cli_venue_table():
    """`{venue: points}` parsed out of cli.md's venue table."""
    rows = {}
    for line in CLI_TEXT.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0] in cf.VENUE_WIDTH_PT:
            rows[cells[0]] = float(cells[1])
    return rows


def test_the_venue_table_states_the_widths_the_dict_holds():
    assert cli_venue_table() == pytest.approx(dict(cf.VENUE_WIDTH_PT))


@pytest.mark.parametrize("venue, paper_pt", [
    ("article-letter", 8.5 * 72.27), ("article-a4", 210 / 25.4 * 72.27)])
def test_an_article_row_is_the_width_the_class_sets(venue, paper_pt):
    """size10.clo caps `\\textwidth` at 345pt, or the paper less 2in when that
    is narrower. The a4 row held 418.25, which is what `geometry` sets."""
    assert cf.VENUE_WIDTH_PT[venue] == min(345.0, paper_pt - 2 * 72.27)


def test_the_venue_table_states_each_width_in_inches():
    """The second column, at the same two decimals `--venues` prints."""
    for venue, pt in cli_venue_table().items():
        cells = next(
            [c.strip() for c in line.strip().strip("|").split("|")]
            for line in CLI_TEXT.splitlines()
            if line.startswith(f"| {venue} |"))
        assert float(cells[2]) == cf._round_down(pt / 72, 2), venue


@pytest.mark.parametrize("venue", sorted(cf.VENUE_WIDTH_PT))
def test_the_printed_width_does_not_shrink_a_one_point_line(venue):
    """`icml` at 6.78in, rounded to nearest, printed a 1pt line at 0.99pt."""
    row = re.search(rf"^\| {venue} \| [\d.]+ \| ([\d.]+) \|", CLI_TEXT, re.M)
    fig = plt.figure(figsize=(float(row[1]), 3))
    scale = cf.page_scale(fig, venue=venue)
    plt.close(fig)
    assert not cf._below_floor(1.0 * scale, cf.LINE_FLOOR_PT)


def test_the_venues_flag_prints_the_widths_the_table_does():
    out = subprocess.run([sys.executable, str(SCRIPTS / "check_figure.py"),
                          "--venues"], capture_output=True, text=True,
                         check=True).stdout
    printed = dict(re.findall(r"^  ([\w-]+) +[\d.]+ pt +\(([\d.]+) in\)", out, re.M))
    assert printed == dict(re.findall(
        r"^\| ([\w-]+) \| [\d.]+ \| ([\d.]+) \|", CLI_TEXT, re.M))
    assert len(printed) == len(cf.VENUE_WIDTH_PT)

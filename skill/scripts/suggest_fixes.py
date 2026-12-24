"""What to do about a gate that fired.

Deliberately not part of the gates. A gate measures; it says what broke, then in
a `[FIX]` clause what kind of thing fixes it and in a `[WHY]` clause why the row
fired at all. This file holds the other half: the statement you would actually
write. Keeping them apart means a gate stays a measurement, and a remedy can be
wrong without a gate being wrong.

Nothing here is applied for you. `suggest` returns text and a snippet; which of
several a figure wants is the author's call, and several gates fire on figures
where the right answer is to draw something different rather than to patch what
is there.

`Remedy.code` is a template against a bound `fig`, not a drop-in. Where it says
"the artist that carries the point", the code picks one and the choice is yours.
Where the fix needs the figure rebuilt rather than adjusted, `code` is empty and
the suggestion stands alone.

What `code` buys is that the suggestion is checked. Every non-empty snippet is
executed by `tests/test_suggest_fixes.py` against a figure that fails its gate,
and the gate has to pass afterwards. That is not decoration: `check_overplotting`
used to advise adding transparency, and the gate measures nearest-neighbour
distance in pixels, so alpha could never have moved it. A round-trip test is the
only thing that catches a suggestion that does not work.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple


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
    "DID_NOT_RUN", "GATE_RAISED", "Remedy", "REMEDIES", "suggest", "format_suggestions",
]


# `check_figure.DID_NOT_RUN`, written out rather than imported: these files are
# vendored one at a time, and this one is the optional third, so it cannot
# require the module it describes. `tests/test_suggest_fixes.py` asserts the two
# copies are the same string, the way `AUDIT_SCHEMA` is gated across the two
# checkers.
DID_NOT_RUN = "did not run: "

# `check_figure.GATE_RAISED`, written out for the same reason.
GATE_RAISED = "gate raised "


class Remedy(NamedTuple):
    """One thing a reader could do about a gate that fired.

    `gate` is a `check_figure.Gate` name, and several remedies may share one:
    a gate that fires for two reasons wants two answers, and picking between
    them is what the reader is for.
    """
    gate: str
    suggestion: str
    code: str = ""


REMEDIES = (
    Remedy(
        "Clipping",
        "let a layout engine place the artists, or widen the figure",
        'fig.set_layout_engine("constrained")',
    ),
    Remedy(
        "Axis redundancy",
        "share the furniture between panels: sharex/sharey when the axes are "
        "created. On a figure that already exists, give the panels one set of "
        "limits before label_outer, which hides a scale without matching it. "
        "The snippet is for a row of panels; use xlim for a column",
        "panels = fig.axes  # the panels the row names\n"
        "lims = [v for ax in panels for v in ax.get_ylim()]\n"
        "for ax in panels:\n"
        "    ax.set_ylim(min(lims), max(lims))\n"
        "    ax.label_outer()",
    ),
    Remedy(
        "Contour dash",
        'draw signed contours solid, so dashing keeps meaning "projected" '
        "rather than \"negative\"",
        "from matplotlib.contour import ContourSet\n"
        "for ax in fig.axes:\n"
        "    for c in ax.collections:\n"
        "        if isinstance(c, ContourSet):\n"
        '            c.set_linestyle("solid")',
    ),
    Remedy(
        "Fonts",
        "embed Type 42, which is what the submission systems check",
        'plt.rcParams["pdf.fonttype"] = 42\n'
        'plt.rcParams["ps.fonttype"] = 42',
    ),
    Remedy(
        "Alt text",
        "attach a description of what a reader who cannot see it would have "
        "seen, then pass alt_metadata(fig, path) to savefig",
        "check_figure.describe(\n"
        "    fig,\n"
        '    "Measured throughput against offered load, with the fitted "\n'
        '    "model overlaid; throughput saturates near 80% of capacity.")',
    ),
    Remedy(
        "Contrast stack",
        "raise the artist that carries the point to full opacity, so the "
        "figure has somewhere to look",
        "# the artist that carries the point; here, the last line drawn\n"
        "for ax in fig.axes:\n"
        "    if ax.lines:\n"
        "        ax.lines[-1].set_alpha(1.0)",
    ),
    Remedy(
        "Contrast stack",
        "keep to at most three alpha levels; more reads as haze rather than "
        "as depth",
    ),
    Remedy(
        "Mark ratio",
        "when one mark is an ornament among marks that are otherwise alike, "
        "cap the size range so the largest still reads as a mark. Read the "
        "sizes first: this clips, and clipping a size encoding destroys it",
        "for ax in fig.axes:\n"
        "    for c in ax.collections:\n"
        "        s = c.get_sizes()\n"
        "        if (s > 0).any():\n"
        "            c.set_sizes(s.clip(None, s[s > 0].min() * 5.0))",
    ),
    Remedy(
        "Mark ratio",
        "when the sizes are graded they are encoding a quantity, and the fix "
        "is the form rather than the numbers: carry it by position, on a "
        "second axis or as a dot plot. Area is among the weakest channels the "
        "eye reads, so a wide size range is unreadable whether or not it was "
        "meant as the encoding",
    ),
    Remedy(
        "Colormap kind",
        "use a ramp whose lightness runs one way: viridis for sequential, "
        "RdBu for diverging, twilight for cyclic. Put the names the row gives in "
        "`flagged`, so the panels it did not name keep their maps",
        'flagged = {"jet"}\n'
        "for ax in fig.axes:\n"
        "    for artist in list(ax.images) + list(ax.collections):\n"
        '        if (getattr(artist, "get_array", lambda: None)() is not None\n'
        "                and artist.get_cmap().name in flagged):\n"
        '            artist.set_cmap("viridis")',
    ),
    Remedy(
        "Overplotting",
        "thin the counts or bin the data. Transparency and hollow markers do "
        "not help: the gate measures how close the marks are, not how dark "
        "the pile is, and neither moves a point",
    ),
    Remedy(
        "Series color",
        "fold the tail of the series into 'Other', or facet into panels. Both "
        "need the figure redrawn rather than adjusted",
    ),
    Remedy(
        "Style sheet",
        "apply the sheet where the figure is drawn, inside the same "
        "rc_context. Note this row reads the rcParams in effect and not the "
        "figure, so applying the sheet afterwards clears the row without "
        "changing anything that was already rendered",
    ),
)


def suggest(rows: Sequence[tuple[str, bool | str, str]],
            ) -> list[tuple[str, list[Remedy]]]:
    """Remedies for the rows of an `audit` that are not passing.

    Takes `rows` rather than the figure: what is on offer depends on which
    gates fired, and nothing here needs to look at the figure again. Returns
    `[(gate_name, [Remedy, ...]), ...]` in the order the gates reported, and
    skips gates with nothing to offer rather than padding them with a
    restatement of the failure.

    A row whose detail opens with `DID_NOT_RUN` is skipped as well. The remedies
    here answer the question a gate asks when it runs, and three rows can report
    that they did not: no style sheet to compare against, and no `check_palette`
    to classify a colour with. "Apply the sheet inside the same rc_context" is
    the wrong answer to "there is no sheet", and each of those rows already
    carries the right one in its own `[FIX]` clause. A row opening with
    `GATE_RAISED` is skipped for the same reason: the gate crashed and measured
    nothing about the figure.

    Args:
        rows: `(label, status, detail)` triples, as `audit` or `check`
            returned them. Passing rows are ignored.

    Returns:
        `[(gate_name, [Remedy, ...]), ...]`, in the order the gates reported.
        Empty when nothing fired that this file has an answer for.
    """
    marked = [name for name, status, detail in rows
              if status is not True
              and not detail.startswith((DID_NOT_RUN, GATE_RAISED))]
    out = []
    for name in marked:
        found = [r for r in REMEDIES if r.gate == name]
        if found:
            out.append((name, found))
    return out


def format_suggestions(rows: Sequence[tuple[str, bool | str, str]],
                       indent: str = "      ",
                       labels: Mapping[str, str] | None = None) -> list[str]:
    """`suggest`, as lines ready to print under a report.

    Args:
        rows: `(label, status, detail)` triples, as `audit` returned them.
        indent: Leading whitespace for each line.
        labels: Display name per row name, as `check_figure.GATE_LABELS`
            holds; a row not in it prints its own name.

    Returns:
        A list of lines. Empty when nothing fired that this file has an
        answer for.
    """
    lines = []
    for name, remedies in suggest(rows):
        lines.append(f"{indent}{(labels or {}).get(name, name)}:")
        for remedy in remedies:
            lines.append(f"{indent}  - {remedy.suggestion}")
            for code_line in remedy.code.splitlines():
                lines.append(f"{indent}      {code_line}")
    return lines

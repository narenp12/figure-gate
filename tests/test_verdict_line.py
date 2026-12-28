"""Both CLIs end on the same verdict line.

Each checker carries its own copy of the wording, because the files are
vendored one at a time. These tests hold the copies equal and check each CLI
prints them.
"""

import subprocess
import sys
from pathlib import Path

import pytest

import check_figure as cf
import check_palette as cp

SCRIPTS = Path(cf.__file__).resolve().parent


@pytest.mark.parametrize("name", ["VERDICT_PASS", "VERDICT_FAIL",
                                  "VERDICT_ADVISORIES"])
def test_both_checkers_carry_the_same_wording(name):
    assert getattr(cf, name) == getattr(cp, name)


def _last_line(args):
    out = subprocess.run([sys.executable, str(SCRIPTS / "check_palette.py"),
                          *args], capture_output=True, text=True).stdout
    return out.strip().splitlines()[-1].strip()


def test_the_palette_cli_ends_on_the_shared_verdict():
    assert _last_line(["#000000,#000001"]) == f"-> {cp.VERDICT_FAIL}"
    assert _last_line(["#0072b2,#d55e00"]).startswith(
        f"-> {cp.VERDICT_PASS}")


def test_report_ends_on_the_shared_verdict(capsys):
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0, 1], [0, 1])
    try:
        ok = cf.report(fig)
    finally:
        plt.close(fig)
    last = capsys.readouterr().out.strip().splitlines()[-1].strip()
    assert last.startswith(f"-> {cf.VERDICT_PASS if ok else cf.VERDICT_FAIL}")


def test_a_label_replaces_the_name_in_report_only(capsys):
    import json

    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0, 1], [0, 1])
    try:
        names = [name for name, _, _ in cf.audit(fig)[1]]
        cf.report(fig)
        document = json.loads(cf.audit_json(fig))
    finally:
        plt.close(fig)
    printed = capsys.readouterr().out
    assert set(cf.GATE_LABELS) <= set(names)
    assert set(cf.GATE_LABELS) <= {row["name"] for row in document["rows"]}
    for name, label in cf.GATE_LABELS.items():
        assert f"] {label} " in printed, label
        assert f"] {name} " not in printed, name


def test_every_label_fits_the_report_column():
    assert all(len(label) <= 18 for label in cf.GATE_LABELS.values())


def test_the_suggestions_block_uses_the_same_label():
    import suggest_fixes as sf
    rows = [("Contrast stack", False, "alpha levels [0.1, 0.2, 0.3, 0.5]")]
    lines = sf.format_suggestions(rows, indent="", labels=cf.GATE_LABELS)
    assert lines[0] == f"{cf.GATE_LABELS['Contrast stack']}:"
    assert sf.format_suggestions(rows, indent="")[0] == "Contrast stack:"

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

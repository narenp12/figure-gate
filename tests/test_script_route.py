"""`check-figure --script`: a figure reached from the script that draws it.

The audit takes a live `Figure`, so a script that ends in `savefig` had no way
in without editing it to call `audit`. These run real scripts in a subprocess
or through `figures_from_script`, and pin which figures the route collects.
"""
import os
import pathlib
import subprocess
import sys
import textwrap

import pytest

import check_figure as cf

SCRIPTS = pathlib.Path(cf.__file__).parent


def write(tmp_path, body, name="plot.py"):
    path = tmp_path / name
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


def run_cli(*args, cwd):
    env = {**os.environ, "MPLBACKEND": "agg"}
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "check_figure.py"), *args],
        capture_output=True, text=True, cwd=cwd, env=env, timeout=300)


def test_a_saved_and_closed_figure_is_collected_under_its_file_name(tmp_path):
    """The common script ends `savefig` then `close`, so nothing is open by
    the end. Collecting only open figures would audit nothing."""
    path = write(tmp_path, """
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots()
        ax.plot([0, 1], [0, 1])
        fig.savefig("line.png")
        plt.close(fig)
    """)
    found = cf.figures_from_script(path, cwd=tmp_path)
    assert [name for name, _ in found] == ["line.png"]
    assert (tmp_path / "line.png").exists(), "the script's own output is kept"


def test_an_open_unsaved_figure_is_collected_once(tmp_path):
    path = write(tmp_path, """
        import matplotlib.pyplot as plt
        a = plt.figure(num=901)
        b = plt.figure()
        b.savefig("b.png")
        plt.show()
    """)
    found = cf.figures_from_script(path, cwd=tmp_path)
    assert [name for name, _ in found] == ["b.png", "figure 901"]


def test_the_script_gets_its_arguments_and_its_own_directory_on_the_path(tmp_path):
    write(tmp_path, "WIDTH = 3\n", name="helper.py")
    path = write(tmp_path, """
        import sys
        import matplotlib.pyplot as plt
        from helper import WIDTH
        assert sys.argv[1:] == ["--n", "2"], sys.argv
        plt.figure(figsize=(WIDTH, 2))
    """)
    before = (list(sys.argv), list(sys.path))
    found = cf.figures_from_script(path, ["--n", "2"], cwd=tmp_path)
    assert len(found) == 1
    assert (list(sys.argv), list(sys.path)) == before, "state leaked out"


def test_a_script_that_exits_zero_still_yields_its_figures(tmp_path):
    path = write(tmp_path, """
        import sys
        import matplotlib.pyplot as plt
        plt.figure()
        sys.exit(0)
    """)
    assert len(cf.figures_from_script(path, cwd=tmp_path)) == 1


def test_a_script_that_fails_raises_rather_than_auditing_a_partial_run(tmp_path):
    path = write(tmp_path, """
        import matplotlib.pyplot as plt
        plt.figure()
        raise ValueError("no data")
    """)
    with pytest.raises(ValueError, match="no data"):
        cf.figures_from_script(path, cwd=tmp_path)


def test_savefig_and_show_are_restored_afterwards(tmp_path):
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure
    before = (Figure.savefig, plt.show)
    cf.figures_from_script(write(tmp_path, "pass\n"), cwd=tmp_path)
    assert (Figure.savefig, plt.show) == before


def test_the_cli_exits_one_when_a_figure_fails(tmp_path):
    """The self-test figure, drawn by a script: the route reaches the same
    verdict `report` does on the figure built in-process."""
    write(tmp_path, """
        import check_figure
        check_figure.self_test_figure().savefig("bad.png")
    """)
    result = run_cli("--script", "plot.py", cwd=tmp_path)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Composition audit: bad.png" in result.stdout
    assert cf.VERDICT_FAIL in result.stdout


def test_the_cli_says_so_when_the_script_built_no_figure(tmp_path):
    write(tmp_path, "print('hello')\n")
    result = run_cli("--script", "plot.py", cwd=tmp_path)
    assert result.returncode == 2
    assert "built no figure" in result.stderr


def test_the_cli_passes_arguments_after_a_double_dash(tmp_path):
    write(tmp_path, """
        import sys
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(3.3, 2.2), constrained_layout=True)
        ax.plot([0, 1, 2], [0, 1, 4])
        ax.set_xlabel(sys.argv[1])
        fig.savefig("out.png")
    """)
    result = run_cli("--script", "plot.py", "--venue", "ieee-column",
                     "--", "Epoch", cwd=tmp_path)
    assert "Composition audit: out.png" in result.stdout, result.stderr


@pytest.mark.parametrize("args, says", [
    (["plot.py"], "--script plot.py"),
    (["--scirpt", "plot.py"], "unrecognized arguments"),
    (["--venue", "neurips"], "--script"),
    (["--", "--n", "2"], "--script"),
    (["--script"], "expected one argument"),
])
def test_arguments_it_cannot_act_on_exit_two(args, says, tmp_path):
    """Each of these ran the self-test and exited 0, so a build step with a
    mistyped flag passed without reading a figure."""
    write(tmp_path, "raise SystemExit('the script ran')")
    done = run_cli(*args, cwd=tmp_path)
    assert done.returncode == 2, done.stdout + done.stderr
    assert says in done.stderr
    assert "self-test" not in done.stdout


def test_help_prints_the_options_and_not_the_self_test(tmp_path):
    done = run_cli("--help", cwd=tmp_path)
    assert done.returncode == 0
    for flag in ("--script", "--venue", "--venues", "--config"):
        assert flag in done.stdout
    assert "Composition audit" not in done.stdout


def test_no_arguments_still_runs_the_self_test(tmp_path):
    """The conda recipe's test and CI both call it bare."""
    done = run_cli(cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    assert "correctly rejected" in done.stdout

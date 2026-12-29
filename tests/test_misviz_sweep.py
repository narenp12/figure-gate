"""`examples/misviz_synth_sweep.py` against a fake archive in Misviz-synth's layout.

The real archive is not downloaded here. Its layout comes from the labels file
and upstream's loaders: `code_path` reads `code_snippets/<id>.py`, siblings of
`data_tables/` and `png/` under `vis_output/`. These pin what the harness does
with that layout and with snippets that fail in each way a third-party chart
can, so a sweep's error counts mean what its report says.
"""
import importlib.util
import json
import pathlib
import textwrap

import pytest

import check_figure as cf

HARNESS = pathlib.Path(__file__).resolve().parents[1] / "examples" / "misviz_synth_sweep.py"


def _load_harness():
    spec = importlib.util.spec_from_file_location("misviz_synth_sweep", HARNESS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sweep = _load_harness()

BAR = """
    import csv
    import matplotlib.pyplot as plt
    with open("data_tables/{id}.csv") as f:
        rows = list(csv.DictReader(f))
    fig, ax = plt.subplots()
    ax.bar([r["k"] for r in rows], [float(r["v"]) for r in rows])
    ax.set_ylim(90, 110)
    print("chart output with no newline", end="")
    plt.savefig("png/{id}.png")
    plt.close()
"""
LINE = """
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ax.plot([0, 1, 2], [1, 3, 2])
    fig.savefig("png/{id}.png", format="svg")
"""
SNIPPETS = {
    # id: (body, misleader, chart_type)
    "bar": (BAR, ["truncated axis"], ["bar chart"]),
    "line": (LINE, [], ["line chart"]),
    "nomodule": ("import not_a_module_misviz_needs\n", [], ["map"]),
    "twofigs": ("import matplotlib.pyplot as plt\nplt.figure()\nplt.figure()\n",
                ["3d"], ["bar chart"]),
    "exits": ("import sys\nsys.exit(3)\n", [], ["pie chart"]),
    "hangs": ("import time\ntime.sleep(60)\n", ["dual axis"], ["line chart"]),
}


def make_archive(top: pathlib.Path) -> pathlib.Path:
    """`top/vis_output/...` plus the labels file at `top`, with one record
    whose code file is absent."""
    vis = top / "vis_output"
    for sub in ("code_snippets", "data_tables", "png"):
        (vis / sub).mkdir(parents=True)
    (vis / "data_tables" / "bar.csv").write_text("k,v\na,100\nb,104\n")
    records = []
    for cid, (body, misleader, chart) in SNIPPETS.items():
        (vis / "code_snippets" / f"{cid}.py").write_text(
            textwrap.dedent(body).replace("{id}", cid))
        records.append({"code_path": f"code_snippets/{cid}.py", "split": "test",
                        "misleader": misleader, "chart_type": chart})
    records.append({"code_path": "code_snippets/absent.py", "split": "test",
                    "misleader": [], "chart_type": ["line chart"]})
    records.append({"code_path": "code_snippets/bar.py", "split": "train",
                    "misleader": [], "chart_type": ["bar chart"]})
    (top / "misviz_synth.json").write_text(json.dumps(records))
    return top


@pytest.fixture(scope="module")
def swept(tmp_path_factory):
    top = make_archive(tmp_path_factory.mktemp("download"))
    out = top.parent / "out.json"
    assert sweep.main([str(top), str(out), "--timeout", "8", "--jobs", "4"]) == 0
    return top, out, json.loads(out.read_text())


def by_path(data):
    return {r["code_path"].split("/")[-1][:-3]: r for r in data["results"]}


def test_code_is_found_under_vis_output_and_only_the_split_runs(swept):
    _, _, data = swept
    assert data["summary"]["charts"] == len(SNIPPETS) + 1  # the train record is out


def test_each_failure_is_recorded_with_its_stage_and_type(swept):
    got = {k: (r.get("stage"), r.get("error")) for k, r in by_path(swept[2]).items()}
    assert got["nomodule"] == ("chart", "ModuleNotFoundError")
    assert got["twofigs"] == ("chart", "FigureCount")
    assert got["exits"] == ("chart", "SystemExit")
    assert got["hangs"] == ("chart", "Timeout")
    assert got["absent"] == ("input", "MissingCode")
    assert swept[2]["summary"]["errors"] == 5


def test_a_snippet_reading_its_table_and_printing_is_audited(swept):
    """`bar` reads `data_tables/` from its scratch directory and leaves an
    unterminated line on stdout; its rows still come back."""
    rows = dict(by_path(swept[2])["bar"]["rows"])
    assert set(rows) == {g.name for g in cf.GATES}
    assert set(rows.values()) <= set(sweep.OUTCOMES)


def test_the_archive_is_not_written_to(swept):
    top = swept[0]
    assert list((top / "vis_output" / "png").iterdir()) == []
    assert (top / "vis_output" / "data_tables" / "bar.csv").read_text() == "k,v\na,100\nb,104\n"


def test_the_table_keeps_mapped_rows_for_labels_and_every_row_for_none(swept):
    table = swept[2]["summary"]["table"]
    assert {(t["label"], t["row"]) for t in table if t["label"] != "none"} == {
        ("truncated axis", "Form")}
    assert {t["row"] for t in table if t["label"] == "none"} == {g.name for g in cf.GATES}


def test_resume_runs_nothing_already_streamed(swept, monkeypatch):
    top, out, data = swept
    monkeypatch.setattr(sweep, "run_one", lambda *a: pytest.fail("reran a chart"))
    assert sweep.main([str(top), str(out), "--resume"]) == 0
    assert json.loads(out.read_text())["summary"] == data["summary"]


def test_base_is_found_one_folder_down_and_absence_is_loud(tmp_path):
    top = make_archive(tmp_path / "TUdatalib-5003")
    records = json.loads((top / "misviz_synth.json").read_text())
    assert sweep.find_base(tmp_path, records) == top / "vis_output"
    assert sweep.find_labels(tmp_path, None) == top / "misviz_synth.json"
    with pytest.raises(SystemExit, match="no chart code found"):
        sweep.find_base(tmp_path / "TUdatalib-5003" / "vis_output" / "png", records)


def test_limit_samples_with_its_seed_across_the_whole_split():
    records = [{"code_path": f"{i:03d}.py", "split": "test", "misleader": [],
                "chart_type": ["bar chart"]} for i in range(200)]
    first = sweep.select(records, "test", None, 20, seed=0)
    assert first == sweep.select(records, "test", None, 20, seed=0)
    assert first == sorted(first, key=lambda r: r["code_path"])
    assert max(int(r["code_path"][:3]) for r in first) >= 20  # not the first 20
    assert sweep.select(records, "test", ["map"], None, 0) == []


def test_misleader_keeps_the_labels_named_and_none_means_unlabelled():
    records = [{"code_path": f"{m or 'clean'}.py", "split": "test",
                "misleader": [m] if m else [], "chart_type": ["bar chart"]}
               for m in ("3d", "dual axis", "inverted axis", None)]
    paths = {r["code_path"] for r in sweep.select(
        records, "test", None, None, 0, ["3d", "none"])}
    assert paths == {"3d.py", "clean.py"}


def test_a_file_without_misviz_keys_is_refused():
    with pytest.raises(SystemExit, match="lacks"):
        sweep.select([{"image_path": "png/x.png"}], "test", None, None, 0)


@pytest.mark.parametrize("status, detail, expected", [
    (False, "fails", "fail"),
    ("warn", "advisory", "warn"),
    (True, "fine", "pass"),
    (True, cf.NOTHING_TO_CHECK + "no colormap", "nothing"),
    ("warn", cf.DID_NOT_RUN + "no sheet", "did_not_run"),
    ("warn", cf.GATE_RAISED + "ValueError", "gate_raised"),
])
def test_rows_that_measured_nothing_are_counted_apart(status, detail, expected):
    assert sweep.outcome(cf, status, detail) == expected


def test_wilson_interval():
    assert sweep.wilson(0, 0) == (0.0, 1.0)
    low, high = sweep.wilson(5, 10)
    assert (round(low, 3), round(high, 3)) == (0.237, 0.763)


def _results(label, outcomes):
    """One chart per outcome, for the row `label` is mapped to."""
    row = sweep.MAPPED.get(label, "Dual axis")
    return [{"code_path": str(i), "labels": [label], "chart_type": ["bar chart"],
             "rows": [[row, result]]} for i, result in enumerate(outcomes)]


@pytest.mark.parametrize("label, judged", [("dual axis", 13), ("none", 10)])
def test_the_rate_is_over_the_charts_the_row_judged(label, judged):
    """Ten failures beside rows that gave no answer read as 10 of 20, an
    interval of 0.30 to 0.70. "Nothing to check" on a chart that carries the
    defect is a miss, so it stays in that rate and leaves the clean one."""
    outcomes = (["fail"] * 10 + ["did_not_run"] * 6 + ["gate_raised"] * 4
                + ["nothing"] * 3)
    line, = sweep.summarise(_results(label, outcomes))["table"]
    assert (line["n"], line["judged"]) == (23, judged)
    low, high = sweep.wilson(10, judged)
    assert line["fail_ci95"] == [round(low, 3), round(high, 3)]

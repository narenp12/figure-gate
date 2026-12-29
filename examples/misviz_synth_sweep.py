"""Fire rates over Misviz-synth, the one corpus labelled outside this project.

Misviz-synth (Tonglet et al. 2026, ACL; arXiv:2508.21675) ships 57,665 matplotlib
charts, each with the code that drew it and a `misleader` list written by its
generator. Four of its twelve misleaders are defects a row here claims to
catch, in `MAPPED`. For those, the fire rate on charts carrying the misleader
is the row's sensitivity. For every row, the fire rate on charts carrying no
misleader is how often it fires on material another project calls clean.

"Clean" is Misviz's word for one misleader at a time, not this project's: a
chart with none of the twelve can still set 5pt type. A row that fires on those
charts is not wrong by that alone. `DESIGNED_DISAGREEMENTS` names the cases
where the two projects disagree on purpose, so they are counted apart.

Inputs. The labels are `data/misviz_synth/misviz_synth.json` in
github.com/UKPLab/acl2026-misviz. The chart code is in the TUdatalib archive
(handle tudatalib/5003). Its `code_path` values read `code_snippets/<id>.py`,
and upstream's loaders join its other paths under `vis_output/`, so ROOT may be
that folder or any folder above it by one level; `find_base` looks for it.

    python examples/misviz_synth_sweep.py ROOT out.json --labels misviz_synth.json
    python examples/misviz_synth_sweep.py ROOT out.json --limit 50 --seed 0
    python examples/misviz_synth_sweep.py ROOT out.json --misleader "dual axis" \
        --misleader "truncated axis" --misleader 3d \
        --misleader "inappropriate use of pie chart"

`--limit` draws a seeded random sample, because the labels file is ordered by
misleader and its first 50 test records are all one kind. A sample of the whole
split holds few charts carrying a `MAPPED` label; `--misleader` keeps charts
carrying the labels named, `none` included. Results stream to
`OUT.partial.jsonl`; `--resume` skips the charts already in it.

Each chart's code is third-party code. It runs in its own `python -I`
subprocess, in a scratch directory holding a link to `data_tables` and nothing
else of the archive, and its `savefig` renders to memory, so the archive is not
written to. A crash, a hang past `--timeout` or a leaked rcParam stays in that
chart's record. An error is recorded with the stage it came from: `chart` when
the snippet raised, `audit` when this project's audit raised on the figure it
drew, which is a defect here rather than there.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skill" / "scripts"
LABELS_NAME = "misviz_synth.json"
REQUIRED_KEYS = ("code_path", "chart_type", "misleader", "split")
# Archive folders the snippet may read, linked into its scratch directory.
READ_DIRS = ("data_tables",)
# The child's result line opens with this, so chart output on stdout cannot
# be mistaken for it.
MARK = "MISVIZ-SWEEP-RESULT "

# Misviz label -> the row that claims to catch it.
MAPPED = {
    "3d": "Form",
    "truncated axis": "Form",
    "inappropriate use of pie chart": "Form",
    "dual axis": "Dual axis",
}

# Where the projects disagree on purpose, as `(label, chart type, row)`. Form
# fails every pie, part-to-whole or not, and fails only bars for a cut axis,
# while Misviz flags a cut axis whatever the mark.
DESIGNED_DISAGREEMENTS = {
    ("none", "pie chart", "Form"),
    ("truncated axis", "line chart", "Form"),
    ("truncated axis", "scatter plot", "Form"),
}

NONE = "none"
OUTCOMES = ("fail", "warn", "pass", "nothing", "did_not_run", "gate_raised")


def judged(label: str, c: Counter) -> int:
    """The charts a fire rate is over: those where the row gave an answer.

    A row that did not run or raised gave none. A row that found nothing to
    read missed the defect on a chart that carries one, and had no chance to
    fire wrongly on a chart that carries none.
    """
    answered = c["fail"] + c["warn"] + c["pass"]
    return answered if label == NONE else answered + c["nothing"]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """The 95% Wilson interval for k of n."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def outcome(cf, status, detail: str) -> str:
    """One row's result, with the passes and warnings that measured nothing
    taken out, so they do not count as the gate looking and finding no defect."""
    if detail.startswith(cf.GATE_RAISED):
        return "gate_raised"
    if detail.startswith(cf.DID_NOT_RUN):
        return "did_not_run"
    if status is False:
        return "fail"
    if status == "warn":
        return "warn"
    return "nothing" if detail.startswith(cf.NOTHING_TO_CHECK) else "pass"


def audit_one(code: str) -> dict:
    """Run in the child: draw the chart, audit it, return each row's outcome."""
    import io

    import matplotlib
    matplotlib.use("agg")
    from matplotlib.figure import Figure

    real_savefig = Figure.savefig

    def to_memory(self, fname, *args, **kwargs):
        fmt = kwargs.pop("format", None)
        if fmt is None and isinstance(fname, (str, os.PathLike)):
            fmt = Path(fname).suffix.lstrip(".") or None
        return real_savefig(self, io.BytesIO(), *args, format=fmt, **kwargs)

    Figure.savefig = to_memory  # figures_from_script wraps this one
    sys.path.insert(0, str(SCRIPTS))
    import check_figure as cf
    try:
        figures = cf.figures_from_script(code)
    except SystemExit as stop:
        return {"stage": "chart", "error": "SystemExit",
                "message": f"exit {stop.code}"}
    except Exception as exc:  # third-party code: any failure is its record
        return {"stage": "chart", "error": type(exc).__name__,
                "message": str(exc)[:300]}
    if len(figures) != 1:
        return {"stage": "chart", "error": "FigureCount",
                "message": f"drew {len(figures)} figures"}
    try:
        ok, rows = cf.audit(figures[0][1])
    except Exception as exc:
        return {"stage": "audit", "error": type(exc).__name__,
                "message": str(exc)[:300]}
    return {"ok": ok, "rows": [[name, outcome(cf, status, detail)]
                               for name, status, detail in rows]}


def find_base(root: Path, records: list[dict], probe: int = 20) -> Path:
    """The folder `code_path` is relative to: ROOT, ROOT/vis_output, or
    ROOT/*/vis_output, whichever holds most of the first `probe` snippets."""
    sample = [r["code_path"] for r in records[:probe]]
    candidates = [root, root / "vis_output", *sorted(root.glob("*/vis_output"))]
    hits = [(sum((c / p).is_file() for p in sample), c) for c in candidates]
    best, base = max(hits, key=lambda h: h[0])
    if not sample or best == 0:
        tried = ", ".join(str(c) for c in candidates)
        raise SystemExit(f"no chart code found: {sample[:1]} is under none of {tried}")
    return base


def find_labels(root: Path, given: str | None) -> Path:
    """`--labels` when given, else the first `misviz_synth.json` in ROOT, one
    folder below it, or a clone's `data/misviz_synth/`."""
    if given:
        return Path(given)
    for path in [root / LABELS_NAME, *sorted(root.glob(f"*/{LABELS_NAME}")),
                 root / "data" / "misviz_synth" / LABELS_NAME]:
        if path.is_file():
            return path
    raise SystemExit(f"no {LABELS_NAME} under {root}; pass --labels")


def select(records: list[dict], split: str, chart_types: list[str] | None,
           limit: int | None, seed: int,
           misleaders: list[str] | None = None) -> list[dict]:
    """The records to run, sorted by `code_path`; `limit` samples at random.
    `misleaders` keeps charts carrying any of them, `none` for charts with none."""
    for i, rec in enumerate(records):
        missing = [k for k in REQUIRED_KEYS if k not in rec]
        if missing:
            raise SystemExit(f"record {i} lacks {missing}: not a Misviz-synth labels file")
    chosen = [r for r in records if r["split"] == split
              and (not chart_types or set(r["chart_type"]) & set(chart_types))
              and (not misleaders or set(r["misleader"] or [NONE]) & set(misleaders))]
    if limit is not None and limit < len(chosen):
        chosen = random.Random(seed).sample(chosen, limit)
    return sorted(chosen, key=lambda r: r["code_path"])


def run_one(base: Path, record: dict, timeout: float) -> dict:
    """One chart, in a subprocess, in a scratch directory."""
    result = {"code_path": record["code_path"],
              "labels": record["misleader"] or [NONE],
              "chart_type": record["chart_type"]}
    code = base / record["code_path"]
    if not code.is_file():
        return {**result, "stage": "input", "error": "MissingCode",
                "message": str(code)}
    scratch = Path(tempfile.mkdtemp(prefix="misviz-"))
    try:
        for name in READ_DIRS:
            if (base / name).is_dir():
                (scratch / name).symlink_to(base / name, target_is_directory=True)
        done = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve()), "--one", str(code)],
            capture_output=True, text=True, cwd=scratch, timeout=timeout,
            env={**os.environ, "MPLBACKEND": "agg"})
    except subprocess.TimeoutExpired:
        return {**result, "stage": "chart", "error": "Timeout",
                "message": f"after {timeout}s"}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)  # unlinks, does not follow
    lines = [ln for ln in done.stdout.splitlines() if ln.startswith(MARK)]
    if not lines:
        tail = (done.stderr.strip().splitlines() or ["no stderr"])[-1]
        return {**result, "stage": "chart", "error": "Crash",
                "message": f"exit {done.returncode}: {tail}"[:300]}
    return {**result, **json.loads(lines[-1][len(MARK):])}


def summarise(results: list[dict]) -> dict:
    """Outcome counts per (label, chart type, row), and errors by stage and type."""
    counts: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
    errors: Counter = Counter()
    errors_by_chart: Counter = Counter()
    for res in results:
        if "rows" not in res:
            errors[f"{res['stage']}: {res['error']}"] += 1
            for chart in res["chart_type"]:
                errors_by_chart[chart] += 1
            continue
        for label in res["labels"]:
            if label != NONE and label not in MAPPED:
                continue
            for chart in res["chart_type"]:
                for row, result in res["rows"]:
                    if label != NONE and MAPPED[label] != row:
                        continue
                    counts[(label, chart, row)]["n"] += 1
                    counts[(label, chart, row)][result] += 1
    table = []
    for (label, chart, row), c in sorted(counts.items()):
        of = judged(label, c)
        low, high = wilson(c["fail"], of)
        table.append({"label": label, "chart_type": chart, "row": row, "n": c["n"],
                      "judged": of,
                      **{k: c[k] for k in OUTCOMES},
                      "fail_ci95": [round(low, 3), round(high, 3)],
                      "designed": (label, chart, row) in DESIGNED_DISAGREEMENTS})
    return {"charts": len(results),
            "errors": sum(errors.values()),
            "errors_by_type": dict(errors.most_common()),
            "errors_by_chart_type": dict(errors_by_chart.most_common()),
            "table": table}


def load_partial(path: Path) -> dict[str, dict]:
    """The results already streamed, by `code_path`; a torn last line is dropped."""
    done = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            try:
                res = json.loads(line)
            except json.JSONDecodeError:
                continue
            done[res["code_path"]] = res
    return done


def sweep(base: Path, records: list[dict], partial: Path, *, resume: bool,
          jobs: int, timeout: float) -> list[dict]:
    """Run every record not already in `partial`, streaming each result to it."""
    done = load_partial(partial) if resume else {}
    todo = [r for r in records if r["code_path"] not in done]
    lock = threading.Lock()
    with partial.open("a" if resume else "w") as stream:
        def run(record):
            res = run_one(base, record, timeout)
            with lock:
                stream.write(json.dumps(res) + "\n")
                stream.flush()
            return res
        with ThreadPoolExecutor(jobs) as pool:
            fresh = {r["code_path"]: r for r in pool.map(run, todo)}
    merged = {**done, **fresh}
    return [merged[r["code_path"]] for r in records]


def report(summary: dict, records: list[dict]) -> None:
    """Print the table, the errors, and every mapped label the sample lacks."""
    print(f"{summary['charts']} charts, {summary['errors']} errors")
    for kind, n in summary["errors_by_type"].items():
        print(f"  error {kind}: {n}")
    if summary["errors"]:
        print("  errors by chart type: " + ", ".join(
            f"{k} {v}" for k, v in summary["errors_by_chart_type"].items()))
    present = {m for r in records for m in r["misleader"]}
    for label in sorted(set(MAPPED) - present):
        print(f"  no chart in this selection carries {label!r}")
    for line in summary["table"]:
        mark = " (designed)" if line["designed"] else ""
        print(f"  {line['label']:32s} {line['chart_type']:13s} {line['row']:18s} "
              f"fail {line['fail']:4d}/{line['judged']:<4d} {line['fail_ci95']} "
              f"of {line['n']} charts, warn {line['warn']} nothing {line['nothing']} "
              f"did-not-run {line['did_not_run']} raised {line['gate_raised']}{mark}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", metavar="PATH",
                        help="ROOT and OUT, or one code file with --one")
    parser.add_argument("--one", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--labels", help=f"the {LABELS_NAME} to read")
    parser.add_argument("--split", default="test")
    parser.add_argument("--chart-type", action="append",
                        help="keep charts of this type; repeat for more")
    parser.add_argument("--misleader", action="append",
                        help="keep charts carrying this label, or 'none'; repeat for more")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)

    if args.one:
        print("\n" + MARK + json.dumps(audit_one(args.paths[0])))
        return 0
    if len(args.paths) != 2:
        parser.error("a sweep takes ROOT and OUT")
    root, out = Path(args.paths[0]).resolve(), Path(args.paths[1])
    labels = find_labels(root, args.labels)
    records = select(json.loads(labels.read_text()), args.split,
                     args.chart_type, args.limit, args.seed, args.misleader)
    if not records:
        raise SystemExit(f"no records in split {args.split!r} of {labels}")
    base = find_base(root, records)
    missing = sum(not (base / r["code_path"]).is_file() for r in records)
    print(f"{len(records)} charts from {labels}, code under {base}"
          + (f"; {missing} code files missing" if missing else ""))
    partial = out.with_name(out.name + ".partial.jsonl")
    results = sweep(base, records, partial, resume=args.resume,
                    jobs=args.jobs, timeout=args.timeout)
    summary = summarise(results)
    out.write_text(json.dumps({"split": args.split, "labels": str(labels),
                               "seed": args.seed, "limit": args.limit,
                               "summary": summary, "results": results}, indent=1))
    report(summary, records)
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

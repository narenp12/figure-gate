# Contributing

## Reporting a defect

Open defects live in the issue tracker, and nowhere else: not under a "known
issues" heading in the README, and not as a caveat in the style guide. Prose in
this repo is gated: `tests/test_prose_claims.py` pins every number and every
backticked name in the reference material against the code. A bug description
is the one kind of sentence that cannot be gated, so a known-issues list cannot
be kept current in a file where everything else is checked. The 0.4.0 note
in the CHANGELOG names the general version of this: documentation standing in
for a fix. The CHANGELOG records what shipped; the tracker records what has not.

`.github/ISSUE_TEMPLATE/` has four forms, split by what the report is evidence
of rather than by severity:

- **A gate fired on a figure that is fine.** The report needs the case for the
  figure at the size it will print, because that is what decides whether the
  threshold moves or the figure is broken.
- **A broken figure passed.** The most valuable report here, since a gate that
  never fires is the failure mode this project guards against hardest.
- **Something else is broken.** Crashes, wrong numbers, and documents that
  describe behaviour the code does not have.
- **Propose a new gate.** Held to the four things below.

## The bar for a new gate

This project is a pile of elimination gates, and the failure mode it guards
against hardest is a gate that sounds sensible and never fires. So a new check
ships with four things:

1. **A named failure.** Not "figures should have good contrast", but a real
   figure that was broken, and how. The style guide is written this way
   throughout, and it is the reason the thresholds are arguable rather than
   arbitrary.
2. **A test showing it fails.** Build a figure with exactly that defect and
   assert *that* gate is the one that catches it. Asserting only that `audit`
   returned `False` would pass even if every other check had silently broken.
3. **A test showing it does not over-fire.** Use whatever legitimate case sits
   nearest the line, such as side-by-side panels each needing their own x
   label, or a heatmap at 0.98 ink coverage. A false positive teaches people to
   skip the row, and three of the existing checks fired on things that never
   render before they were tuned.
4. **A corpus diff.** Run `examples/corpus_sweep.py` on the base commit and on
   your branch, then diff the two runs; its docstring has the three commands.
   A moved verdict needs a reason in the changelog. A clean diff counts only if
   the corpus exercises the gate: count the corpus figures that have what the
   gate reads before trusting it. When few do, build a set of figures aimed
   at the threshold and test against that instead.

A proposal that fails item 3 ships as its measurement, not as a looser
threshold: a test pinning the arithmetic that killed it, so the next proposal
starts from the number.

If the right density or spacing depends on the form, make it a `WARN` rather
than a `FAIL`, so the row reports without failing a build.

## Changing a threshold

Thresholds are measured, except the ones `docs/gates.md` marks as judgement.
Their values are pinned in
`tests/test_thresholds_are_constants.py`, several palette ones again in
`tests/test_palette.py`, and many are quoted in `docs/gates.md` and the style
guide. If you change one, update all of them. A reader who catches the docs
quoting a number the code does not produce stops trusting the rest.

## Writing prose

`tests/test_prose_claims.py` sweeps the reference material rather than checking
named claims one at a time. Three things follow from that when you write a
sentence.

**Anything in backticks has to exist.** Constants, functions, files, flags,
rcParam keys, colormap names. A name that resolves nowhere fails, and the fix is
usually that the name is wrong. If it cannot resolve, such as a LaTeX package
or an error string quoted so a reader recognises it, add it to
`UNRESOLVED_SPANS` with the reason. That set is meant to stay small.

**A constant belongs to the module the paragraph names.** A paragraph about
`check_figure.py` that names a `check_palette.py` constant fails, because a
reader porting the checks greps the module the paragraph named. This is a real
defect that shipped.

**A claim about the world needs a source and a recorded verification.** Journal
type floors, font requirements, published results: those go in
`EXTERNAL_CLAIMS` with the document, an anchor phrase, the source, the date it
was checked, and the passage that supports it. No test can verify a claim about
the world; what the ledger does is make the human check enumerable, dated, and
auditable without repeating the search. The cited work also has to appear in the
document's own References, because a source only the test file knows about is
not a source the reader has.

Numbers keep working the way they already did: write them as
`` `NAME = value` `` and the doc suite pins them against the code.

## Style

Comments explain *why*, since the *what* is usually legible from the code.
Several of the longer comments exist to stop a future reader from "fixing"
something that was already tried and reverted for a measured reason; keep them.

## Running things

```bash
uv sync --group dev
uv run pytest -q                              # the suite
uv run ruff check .                           # lint
uv run mypy                                   # type check
uv run python skill/scripts/check_figure.py   # the checker rejects a bad figure
uv run python examples/demo.py                # end-to-end
```

`dev` is a dependency group, not an extra, so it is `--group dev` rather than
`.[dev]`.

CI's `test` matrix installs only `pytest`, `pytest-xdist` and `matplotlib`, one
leg at matplotlib 3.8.4. A test that needs anything else has to skip without
it, inside the test or with a module-level skip mark.
`test_no_test_module_skips_at_import` fails a skip at import, which drops the
whole file from collection without a word. To run a check against the oldest matplotlib:

```bash
uv run --no-project --python 3.11 --with matplotlib==3.8.4 --with pytest \
    pytest tests/test_figure.py -q
```

## The audit

```bash
make audit
```

Runs every mechanical check CI runs, cheapest failure first: `codespell`, then
ruff and mypy, then the five test files that join a document to the code it
describes, then the site build, then the public API against the last release
tag. `make help` lists the targets separately, and `make audit-prose` is the one
worth running in a loop while editing documentation.

Ruff includes four `DOC` rules. They fail on a docstring that names a parameter
the function does not take, or that documents a return, a yield or an exception
the body never produces. Their counterparts that flag an *absent* section are
deliberately off: this project writes narrative docstrings rather than sectioned
ones, and an absent section is an editorial choice where a contradicted one is a
defect.

The audit does not decide whether a claim about the world is true. That is
`EXTERNAL_CLAIMS`, which requires a source, a quote and a verification date, and
cannot require that anybody read the source.
`specs/2026-07-30-standardized-docs-audit.md` is the long form, including what
the audit deliberately does not cover.

Ruff runs at the project floor of 3.11 with one exception, set through
`per-file-target-version`: `check_palette.py` is read against the 3.8 grammar,
because that file is claimed to run on 3.8 when vendored. The `stdlib-only` CI
job checks that the two invocations it makes still work on 3.8; ruff reads the whole
file, and does it before the commit rather than after the push.

mypy runs with the strict flags off. Every function in `skill/scripts` is
annotated, but matplotlib and scipy ship incomplete stubs, so the strict flags
would report the ecosystem rather than this project. What is left is the
contradiction a reader would also catch: an attribute that cannot exist, a
return that cannot happen.

`check_palette.py` must keep importing nothing outside the standard library.
That is what makes it usable from a non-Python toolchain, and CI has a job with
no install step in it to make sure the claim stays true.

## Cutting a release

The version is written in six files and a tag. Do not edit any of them by
hand: `bump-my-version` writes `CHANGELOG.md`, `pyproject.toml`,
`skill/.claude-plugin/plugin.json`, `conda/recipe.yaml`, `uv.lock` and
`CITATION.cff` together, and 0.5.0 is what a hand-run bump costs: the recipe was
left at 0.4.0 and all three pytest jobs failed on the release PR.

`uv.lock` joined that list after 0.8.0 shipped with it still reading 0.7.0. It
matters more than a stale number in a generated file: any command that syncs the
environment rewrites the line itself, and a bump refuses to start on an unclean
tree, so the unmaintained site was blocking the command that maintains the
others.

Between releases the tree carries a development version, `X.Y.Z.devN`, and
cutting the release is the step that drops the suffix. So there are two bumps,
and only one of them is a release:

```bash
uv run bump-my-version bump dev      # 0.8.0.dev0 -> 0.8.0, cuts the release
uv run bump-my-version bump minor    # 0.8.0 -> 0.9.0.dev0, opens the next cycle
```

Write the notes first, under a `## Unreleased` heading. The release bump renames
that heading to the version and the date, and fails if there is no such heading,
so a release with nothing written about it stops before the tag rather than in
the workflow after it.

Only the release bump touches `CHANGELOG.md`. The cycle-opening bump rewrites
the five version sites and leaves the changelog alone, because it runs in the
window where the last heading has been consumed and the next one is unwritten.
Until 0.8.0 it required the heading, so it failed every time it ran. 0.7.0 left
the tree carrying the version it had just shipped instead of opening 0.8.0.dev0.
0.8.0 then had to be cut by naming the new version outright, because the dev
bump has nothing to drop from a version with no suffix.

Then, on a branch, because `main` takes no direct pushes:

1. Run the release bump, the first command above. It commits a message reading
   "chore: release" and the new version, and tags `v<new>` **on your branch**.
   While that tag exists locally, `make audit-api` compares the release commit
   with itself and passes whatever changed, because `audit_api.py` diffs
   against the newest tag it can reach. Run it before the bump, or after
   deleting the local tag.
2. Open the pull request and merge it. The release commit reaches `main` as a
   squash like every other change, which means the local tag from step 1 points
   at a commit that is not on `main` and must not be pushed. Delete it, then
   tag the merged commit: the v0.7.0 tag is on a785ef6, the merge of #56, not
   on the bump commit that produced it.

   ```bash
   git tag -d v<new>
   git fetch origin main
   git tag v<new> origin/main          # after confirming that is the release commit
   git push origin v<new>
   ```

3. Pushing the tag is what publishes. `release.yml` runs the suite, builds,
   uploads to PyPI with attestations, and cuts the GitHub release from the
   changelog section named after the version. The release also reaches
   Zenodo through a webhook, so check that the concept DOI in `CITATION.cff`
   now resolves to this version. If it does not, switch the repository off and
   on in Zenodo's GitHub settings, which recreates the webhook, and upload the
   missed version by hand as a new version of the same record.
4. Update `sha256` in `conda/recipe.yaml` with `conda/update_recipe.py`. It is
   the one version-shaped field the bump leaves alone, because it cannot be
   known until the sdist exists on PyPI. conda-forge's own feedstock is
   separate and its bot opens the update PR from PyPI; `conda/README.md` is
   that half.
5. Open the next cycle with the second command above, minor or patch or major,
   on a branch and through a pull request in the same way.

**Any tag matching `v*` is a publish, including a development one.**
`release.yml` triggers on the pattern, and its guard compares the tag with the
project version without judging the shape of either. A pushed v0.9.0.dev0 tag
would agree with itself and upload to PyPI. It would fail on the missing
changelog section only after the release is public and the version number is
spent. Both bumps tag; only the tag from the release bump is
ever pushed.

Rehearse anything that changes packaging on TestPyPI first. `testpypi.yml` is
manual and takes the branch you dispatch it on, and TestPyPI refuses version
reuse just as PyPI does, so a rehearsal needs a `.devN` version that is never
tagged and a branch that is never merged.
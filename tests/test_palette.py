"""Gates for check_palette.py.

Two jobs here. The obvious one is that good palettes pass and bad ones fail. The
less obvious one is that the *numbers quoted in the documentation* stay true:
the guide makes specific claims (adjacent CVD dE 32.0, orange and sky blue
differing in relative luminance by 0.011) and a reader who cannot trust those has no reason to
trust anything else in it. Pinning them here means a change to the color math
breaks a test instead of quietly making the prose wrong.
"""

import itertools
import math
import random
import re

import pytest

import check_palette as cp

OKABE_ITO = ["#000000", "#E69F00", "#56B4E9", "#009E73",
             "#F0E442", "#0072B2", "#D55E00", "#CC79A7"]
SERIES = [OKABE_ITO[i] for i in (1, 2, 3, 5, 6, 7)]


def gates(rows):
    return {name: status for name, status, _ in rows}


# --- the palette the guide actually recommends ------------------------------

def test_series_pairs_pass_adjacent():
    ok, rows = cp.check(SERIES[:2])
    assert ok, rows


def test_first_four_pass_all_pairs():
    """Scatter and small multiples compare every series against every other.
    The guide says the first six slots clear that;
    `test_the_whole_cycle_now_clears_all_pairs` in test_figure.py holds all
    six, and this holds the first four on their own."""
    ok, rows = cp.check(SERIES[:4], all_pairs=True)
    assert ok, rows


def test_okabe_ito_matches_matplotlib_builtin():
    """matplotlib ships this palette as of 3.11. If the hexes here ever drift
    from the builtin, the guide is teaching a private fork of a standard set."""
    colormaps = pytest.importorskip("matplotlib").colormaps
    if "okabe_ito" not in colormaps:
        pytest.skip("matplotlib < 3.11 has no okabe_ito colormap")
    from matplotlib.colors import to_hex
    builtin = [to_hex(colormaps["okabe_ito"](i)) for i in range(8)]
    assert builtin == [c.lower() for c in OKABE_ITO]


# --- documented measurements ------------------------------------------------

def test_adjacent_cvd_separation_matches_documented_value():
    lin = [cp.hex_to_linear(c) for c in SERIES]
    worst = min(
        cp.delta_e(cp.simulate(lin[i], k), cp.simulate(lin[i + 1], k))
        for i in range(len(lin) - 1) for k in ("protan", "deutan"))
    assert worst == pytest.approx(32.0, abs=0.1)


def test_orange_and_sky_blue_are_the_worst_grayscale_pair():
    """The guide's sharpest counterintuitive claim: the canonical *first two*
    slots are the pair that vanishes in grayscale. Taking slots in order buys
    colorblind safety, not photocopier safety."""
    def lum(h):
        return cp.relative_luminance(cp.hex_to_linear(h))

    gaps = {(a, b): abs(lum(a) - lum(b))
            for i, a in enumerate(SERIES) for b in SERIES[i + 1:]}
    worst_pair = min(gaps, key=gaps.get)
    assert worst_pair == ("#E69F00", "#56B4E9")
    assert gaps[worst_pair] == pytest.approx(0.011, abs=0.001)
    assert abs(lum("#E69F00") - lum("#0072B2")) == pytest.approx(0.264, abs=0.001)


def test_contrast_matches_wcag_reference_values():
    assert cp.contrast("#000000", "#ffffff") == pytest.approx(21.0, abs=0.01)
    assert cp.contrast("#ffffff", "#ffffff") == pytest.approx(1.0, abs=0.01)
    assert cp.contrast("#F0E442", "#ffffff") == pytest.approx(1.32, abs=0.01)


# --- each gate fails on something ------------------------------------------
# A gate that has never been observed to fail is decoration. Each of these
# targets one gate and asserts that specific gate is what caught it.

def test_lightness_band_rejects_a_color_that_is_too_light():
    ok, rows = cp.check(["#F0E442", "#0072B2"])
    assert not ok
    assert gates(rows)["Lightness band"] is False


def test_chroma_floor_rejects_gray():
    ok, rows = cp.check(["#808080", "#0072B2"])
    assert not ok
    assert gates(rows)["Chroma floor"] is False


def test_normal_vision_floor_rejects_two_near_identical_hues():
    ok, rows = cp.check(["#0072B2", "#0d76b5"])
    assert not ok
    assert gates(rows)["Normal-vision floor (adjacent)"] is False


def test_cvd_gate_rejects_a_red_green_pair_that_looks_fine_in_color():
    """The failure mode the whole validator exists for: a pair that is obvious
    to normal vision and collapses under protanopia."""
    a, b = "#c1272d", "#5a8f29"
    normal = cp.delta_e(cp.hex_to_linear(a), cp.hex_to_linear(b))
    assert normal >= cp.NORMAL_FLOOR, "should be clearly distinct in full color"
    ok, rows = cp.check([a, b])
    assert not ok
    assert gates(rows)["CVD separation (adjacent)"] is False


def test_low_contrast_warns_rather_than_fails():
    """Sub-3:1 is legal if it carries a direct label. Reporting it as FAIL while
    the run still passes would read as a contradiction, so it warns."""
    ok, rows = cp.check(["#E69F00", "#0072B2"])
    assert ok
    assert gates(rows)["Contrast vs surface"] == "warn"


# --- ordinal ramps ----------------------------------------------------------

def viridis_window(n, lo=0.05, hi=0.70):
    colormaps = pytest.importorskip("matplotlib").colormaps
    from matplotlib.colors import to_hex
    vir = colormaps["viridis"]
    return [to_hex(vir(lo + (hi - lo) * i / (n - 1))) for i in range(n)]


@pytest.mark.parametrize("n", [3, 4, 5])
def test_windowed_viridis_passes_ordinal_gates(n):
    ok, rows = cp.check(viridis_window(n), ordinal=True)
    assert ok, rows


def test_full_range_viridis_fails_light_end_contrast():
    """The reason discrete tiers get windowed at all: viridis finishes at
    #fde725, which is invisible as a hairline on a light page."""
    ok, rows = cp.check(viridis_window(4, 0.0, 1.0), ordinal=True)
    assert not ok
    assert gates(rows)["Light-end contrast"] is False


def test_jet_fails_lightness_monotone():
    """The guide replaced a 'single hue' gate with monotone lightness plus even
    steps, and claims jet still fails on the honest reason it was always
    unreadable. This is that claim, as a test."""
    colormaps = pytest.importorskip("matplotlib").colormaps
    from matplotlib.colors import to_hex
    jet = [to_hex(colormaps["jet"](i / 5)) for i in range(6)]
    ok, rows = cp.check(jet, ordinal=True)
    assert not ok
    assert gates(rows)["Lightness monotone"] is False


def test_uneven_steps_fail_even_when_monotone():
    """A ramp can descend in lightness the whole way and still read as having a
    boundary in it, because one step is much larger than the rest."""
    ok, rows = cp.check(["#f7f7f7", "#eaeaea", "#dddddd", "#111111"],
                        ordinal=True)
    assert not ok
    assert gates(rows)["Step uniformity"] is False


# --- ink flag ---------------------------------------------------------------


def test_palette_ink_exempts_from_chroma_floor():
    ok, rows = cp.check(["#0072B2", "#52514e"], ink={"#52514e"})
    assert gates(rows)["Chroma floor"] is True


def test_palette_ink_exempts_from_lightness_band():
    ok, rows = cp.check(["#0072B2", "#ffffff"], ink={"#ffffff"})
    assert gates(rows)["Lightness band"] is True


def test_palette_without_ink_still_fails_chroma_floor():
    ok, rows = cp.check(["#0072B2", "#52514e"])
    assert gates(rows)["Chroma floor"] is False


def test_palette_separation_rows_unchanged_by_ink_flag():
    ok_with, rows_with = cp.check(["#0072B2", "#52514e", "#009E73"],
                                  ink={"#52514e"})
    ok_without, rows_without = cp.check(["#0072B2", "#52514e", "#009E73"])
    for name in ("CVD separation (adjacent)", "Normal-vision floor (adjacent)",
                 "Contrast vs surface"):
        assert gates(rows_with)[name] == gates(rows_without)[name], name


# --- CLI --------------------------------------------------------------------

def test_cli_exit_codes(tmp_path):
    """Non-zero on failure is what makes this usable in a build."""
    import subprocess
    import sys
    script = str(__import__("pathlib").Path(cp.__file__))
    good = subprocess.run([sys.executable, script, ",".join(SERIES[:2])],
                          capture_output=True)
    bad = subprocess.run([sys.executable, script, "#808080,#0072B2"],
                         capture_output=True)
    assert good.returncode == 0
    assert bad.returncode == 1


def test_cli_json_exits_the_same_way_the_table_does(tmp_path):
    """`--json` changes what is printed, not what is decided.

    The flag exists so a build can read the rows. A build that already branches
    on `$?` must keep working, and a flag that quietly made a failing palette
    exit 0 would turn every such build green at once.
    """
    import json
    import subprocess
    import sys
    script = str(__import__("pathlib").Path(cp.__file__))
    for colors, expected in ((",".join(SERIES[:2]), 0), ("#808080,#0072B2", 1)):
        run = subprocess.run([sys.executable, script, colors, "--json"],
                             capture_output=True, text=True)
        assert run.returncode == expected, colors
        document = json.loads(run.stdout)
        assert document["ok"] is (expected == 0)


def test_cli_json_prints_the_document_and_nothing_else():
    """stdout is the document, parseable without stripping a table off it.

    `json.loads` on the whole of stdout is the assertion: a stray heading, a
    trailing verdict line, or the table printed alongside would all raise here.
    The table is for a person and this is for a machine, and a stream carrying
    both is neither.
    """
    import json
    import subprocess
    import sys
    script = str(__import__("pathlib").Path(cp.__file__))
    run = subprocess.run([sys.executable, script, ",".join(SERIES), "--json"],
                         capture_output=True, text=True)
    document = json.loads(run.stdout)
    assert "PASS" not in run.stdout and "->" not in run.stdout
    assert document["tool"] == "check_palette"


# --- the JSON document ------------------------------------------------------

def test_check_json_reports_the_verdict_check_reported():
    """The serialiser serialises. It does not re-gate.

    Every row `check` returned, in order, with the same verdict. A document that
    disagreed with the tuple API would make the two routes two answers, which is
    the defect `check` and `audit` were made to return the same shape to avoid.
    """
    import json
    ok, rows = cp.check(SERIES, all_pairs=True)
    document = json.loads(cp.check_json(SERIES, all_pairs=True))
    assert document["ok"] is ok
    assert [row["name"] for row in document["rows"]] == [n for n, _, _ in rows]
    assert [row["detail"] for row in document["rows"]] == [d for _, _, d in rows]


def test_check_json_spells_the_three_statuses_out():
    """`pass`, `fail` and `warn`, never `True` or `False`.

    A JSON consumer should not have to know that one field holds a bool for two
    of the three cases and a string for the third. The mapping is asserted
    against a palette chosen to produce all three at once: gray fails the chroma
    floor, and the Okabe-Ito oranges warn on contrast against white.
    """
    import json
    colors = ["#808080", "#E69F00", "#56B4E9"]
    ok, rows = cp.check(colors)
    document = json.loads(cp.check_json(colors))
    assert {row["status"] for row in document["rows"]} == {"pass", "fail", "warn"}
    for row, (_, status, _) in zip(document["rows"], rows):
        assert row["status"] == {True: "pass", False: "fail", "warn": "warn"}[status]


def test_check_json_records_the_inputs_that_produced_the_verdict():
    """A verdict without its surface and its mode cannot be read back.

    The same hexes pass on white and fail on a tinted page, and are gated by
    different rows as a ramp than as a categorical set. An artifact that stored
    only `ok` would be a number nobody can reproduce, which is the whole reason
    the inputs are in the document rather than in the caller's memory.
    """
    import json
    document = json.loads(cp.check_json(
        SERIES, surface="#eeeeee", all_pairs=True, ordinal=False,
        ink=["#52514e", "#000000"]))
    assert document["inputs"] == {
        "colors": list(SERIES),
        "surface": "#eeeeee",
        "pairs": "all",
        "ordinal": False,
        # Sorted, so two runs that passed the same set in two orders produce the
        # same bytes.
        "ink": ["#000000", "#52514e"],
    }


def test_check_json_is_stable_across_ink_ordering():
    """Two callers passing the same ink in two orders get identical bytes.

    `ink` is a set in the signature, so the order it arrived in is not
    information. Left unsorted it would land in the document anyway, and two
    identical runs would produce two files that diff.
    """
    first = cp.check_json(SERIES, ink=["#000000", "#52514e"])
    second = cp.check_json(SERIES, ink=["#52514e", "#000000"])
    assert first == second


def test_the_two_checkers_agree_on_the_schema():
    """`AUDIT_SCHEMA` is written out in both modules, and must be one string.

    Not imported from one into the other: `check_palette.py` is vendored on its
    own and imports nothing outside the standard library, so the constant is
    duplicated on purpose. A duplicated constant is one that can drift, and a
    consumer pinning the schema would then accept one checker's document and
    reject the other's.
    """
    cf = pytest.importorskip("check_figure")
    assert cp.AUDIT_SCHEMA == cf.AUDIT_SCHEMA


# --- colormap kind -----------------------------------------------------------

CMAP_KINDS = {
    "viridis": "sequential",
    "cividis": "sequential",
    "plasma": "sequential",
    "magma": "sequential",
    "gray": "sequential",
    "Blues": "sequential",
    "twilight": "cyclic",
    "twilight_shifted": "cyclic",
    "RdBu": "diverging",
    "Spectral": "diverging",
    "coolwarm": "diverging",
    "PuOr": "diverging",
    "turbo": "diverging",
    "rainbow": "misc",
    "jet": "misc",
    "hsv": "misc",
    "brg": "misc",
    "nipy_spectral": "misc",
    "gist_ncar": "misc",
    "Wistia": "misc",
    "tab10": "qualitative",
    "Set1": "qualitative",
}


def cmap_samples(name):
    colormaps = pytest.importorskip("matplotlib").colormaps
    from matplotlib.colors import to_hex
    cmap = colormaps[name]
    if cmap.N < cp.CMAP_QUALITATIVE_N:
        return [to_hex(cmap(i)) for i in range(cmap.N)]
    return [to_hex(cmap(i / (cp.CMAP_SAMPLES - 1)))
            for i in range(cp.CMAP_SAMPLES)]


@pytest.mark.parametrize("name,expected", sorted(CMAP_KINDS.items()))
def test_named_colormaps_classify_as_measured(name, expected):
    colormaps = pytest.importorskip("matplotlib").colormaps
    if name not in colormaps:
        pytest.skip(f"this matplotlib has no {name}")
    assert cp.cmap_kind(cmap_samples(name)) == expected


def test_winter_is_sequential_once_quantisation_is_out_of_the_way():
    """winter's only reversals are +/-0.001 OKLab artifacts of 1/255 channel
    steps in a linear ramp: 0.0139 measured in float against 0.0343 measured
    through hex, on a 0.02 floor."""
    colormaps = pytest.importorskip("matplotlib").colormaps
    np = pytest.importorskip("numpy")
    rgb = [tuple(c) for c in colormaps["winter"](np.linspace(0, 1, 256))[:, :3]]
    assert cp.cmap_back_travel_rgb(rgb) < cp.CMAP_BACKTRAVEL_MAX
    assert cp.cmap_kind_rgb(rgb) == "sequential"


def test_the_genuinely_reversing_maps_still_fail():
    colormaps = pytest.importorskip("matplotlib").colormaps
    np = pytest.importorskip("numpy")
    for name in ("spring", "cool", "gist_earth", "turbo", "jet", "hsv"):
        rgb = [tuple(c) for c in colormaps[name](np.linspace(0, 1, 256))[:, :3]]
        assert cp.cmap_back_travel_rgb(rgb) > cp.CMAP_BACKTRAVEL_MAX, name


def test_the_hex_api_is_unchanged():
    """Callers holding only hex keep working."""
    colormaps = pytest.importorskip("matplotlib").colormaps
    np = pytest.importorskip("numpy")
    from matplotlib.colors import to_hex
    hexes = [to_hex(c) for c in colormaps["viridis"](np.linspace(0, 1, 256))]
    assert cp.cmap_kind(hexes) == "sequential"


def test_only_the_quantisation_casualties_move_to_the_float_path():
    """Sweeping every installed colormap is what makes "one class of verdict
    moved" a measurement rather than a hope.

    Two maps move, each with its reverse, and both move in the same direction
    for the same reason: their lightness never actually reverses, and the hex
    path was reading 1/255 rounding as if it did. Back travel is divided by the
    lightness span, so a narrow-span map turns the same absolute wobble into a
    large fraction - `Wistia` spans 0.228 and reads 0.0561 through hex against
    0.0000 in float, `winter` spans 0.430 and reads 0.0343 against 0.0139.

    `Wistia` is not a new judgement. `tests/test_palette_oracle.py` already
    records it as sequential by kind and the `misc` verdict as this project's
    disagreement with cmasher, caused by exactly the rounding removed here. Its
    real defect, a lightness range too narrow to read as an order, is a
    separate measurement and is still deferred.
    """
    colormaps = pytest.importorskip("matplotlib").colormaps
    np = pytest.importorskip("numpy")
    from matplotlib.colors import to_hex
    t = np.linspace(0, 1, 256)
    movers = {}
    for name in sorted(colormaps):
        try:
            cols = colormaps[name](t)[:, :3]
        except Exception:
            continue
        old = cp.cmap_kind([to_hex(c) for c in cols])
        new = cp.cmap_kind_rgb([tuple(c) for c in cols])
        if old != new:
            movers[name] = (old, new)
    assert movers == {
        "winter": ("misc", "sequential"),
        "winter_r": ("misc", "sequential"),
        "Wistia": ("misc", "sequential"),
        "Wistia_r": ("misc", "sequential"),
    }, movers
    # Every mover moves out of `misc`, so the float path only ever removes
    # fires. A map that started passing and stopped would be a new failure
    # mode and is what this half of the assertion is watching for.
    assert all(old == "misc" for old, _new in movers.values()), movers


def test_viridis_is_not_misc():
    pytest.importorskip("matplotlib")
    assert cp.cmap_kind(cmap_samples("viridis")) == "sequential"


def lightness_with_one_reversal(reverse, n=101):
    ls = [i / (n - 1) for i in range(n)]
    ls[n // 2] = ls[n // 2 - 1] - reverse
    return ls


def test_the_back_travel_threshold_is_where_it_says_it_is():
    assert cp._back_travel(lightness_with_one_reversal(0.019)) < cp.CMAP_BACKTRAVEL_MAX
    assert cp._back_travel(lightness_with_one_reversal(0.021)) > cp.CMAP_BACKTRAVEL_MAX
    assert cp._back_travel(lightness_with_one_reversal(0.0)) == 0.0


def windowed_samples(name, lo, hi):
    from matplotlib import colormaps
    from matplotlib.colors import to_hex
    cmap = colormaps[name]
    n = cp.CMAP_SAMPLES
    return [to_hex(cmap(lo + (hi - lo) * i / (n - 1))) for i in range(n)]


def test_a_plateau_heavy_ramp_still_reads_as_monotone():
    # 8-bit sRGB rounding flattens consecutive samples, so a narrow window is
    # mostly plateaus. Counting those against ascending inverted the direction.
    ls = [(i // 4) / 64 for i in range(cp.CMAP_SAMPLES)]
    assert sum(1 for a, b in zip(ls, ls[1:]) if b == a) > len(ls) / 2
    assert cp._back_travel(ls) == 0.0
    assert cp._back_travel(ls[::-1]) == 0.0


def test_the_window_the_style_guide_asks_for_is_sequential():
    pytest.importorskip("matplotlib")
    # style-guide.md narrows viridis to t in [0.00, 0.38] beside status green.
    samples = windowed_samples("viridis", 0.00, 0.38)
    assert cp.cmap_kind(samples) == "sequential"
    assert cp.cmap_kind(windowed_samples("viridis", 0.05, 0.70)) == "sequential"


@pytest.mark.parametrize("lo,hi", [(0.1, 1.0), (0.3, 1.0), (0.4, 1.0),
                                   (0.0, 0.7)])
@pytest.mark.parametrize("name", [
    "RdBu", "RdYlBu", "RdYlGn", "Spectral", "coolwarm", "bwr", "seismic",
    "PiYG", "PRGn", "BrBG", "PuOr", "RdGy"])
def test_a_diverging_map_cut_to_unequal_arms_is_diverging(name, lo, hi):
    """Data from -2 to 5 takes a map cut like this to keep zero neutral. The
    split was at the middle sample only, so each one classified `misc`."""
    np = pytest.importorskip("numpy")
    colormaps = pytest.importorskip("matplotlib").colormaps
    cut = [tuple(c) for c in colormaps[name](np.linspace(lo, hi, 256))[:, :3]]
    assert cp.cmap_kind_rgb(cut) == "diverging"
    assert cp.cmap_kind_rgb(cut[::-1]) == "diverging"


def test_one_turn_at_a_saturated_colour_is_still_misc():
    """These four turn once, away from the middle, as a cut diverging map does.
    `CMAP_CENTER_CHROMA_MAX` sits between their turns and the named maps'."""
    np = pytest.importorskip("numpy")
    colormaps = pytest.importorskip("matplotlib").colormaps

    def turn_chroma(name):
        labs = [cp.linear_to_oklab(tuple(cp._srgb_to_linear(float(c))
                                         for c in rgb[:3]))
                for rgb in colormaps[name](np.linspace(0, 1, 256))]
        ls = [lab[0] for lab in labs]
        arms = [i for i in (ls.index(max(ls)), ls.index(min(ls)))
                if 0 < i < 255 and all(
                    cp._back_travel(arm) < cp.CMAP_BACKTRAVEL_MAX
                    for arm in (ls[:i + 1], ls[i:]))]
        return min(np.hypot(*labs[i][1:]) for i in arms)

    for name in ("jet", "cool", "ocean", "spring"):
        rgb = [tuple(c) for c in colormaps[name](np.linspace(0, 1, 256))[:, :3]]
        assert cp.cmap_kind_rgb(rgb) == "misc", name
    assert turn_chroma("ocean") == pytest.approx(0.141, abs=5e-4)
    assert min(turn_chroma(n) for n in ("jet", "cool", "spring")) \
        == pytest.approx(0.215, abs=5e-4)
    assert max(turn_chroma(n) for n in ("Spectral", "RdYlGn", "RdYlBu")) \
        == pytest.approx(0.082, abs=5e-4)


def test_a_narrow_window_classifies_the_same_read_either_way():
    pytest.importorskip("matplotlib")
    samples = windowed_samples("Greys", 0.20, 0.35)
    assert cp.cmap_kind(samples) == "sequential"
    assert cp.cmap_kind(samples[::-1]) == "sequential"


def test_an_isoluminant_ramp_is_misc_not_sequential():
    assert cp.cmap_kind(["#808080"] * 256) == "misc"


def test_fewer_than_forty_samples_is_qualitative_whatever_its_lightness():
    grays = ["#111111", "#333333", "#555555", "#777777",
             "#999999", "#bbbbbb", "#dddddd", "#ffffff"]
    assert cp.cmap_kind(grays) == "qualitative"


def test_the_cyclic_wrap_is_a_colour_distance_not_a_lightness_one():
    colormaps = pytest.importorskip("matplotlib").colormaps
    if "RdYlGn" not in colormaps:
        pytest.skip("this matplotlib has no RdYlGn")
    ends = cmap_samples("RdYlGn")
    lab = [cp.linear_to_oklab(cp.hex_to_linear(h)) for h in (ends[0], ends[-1])]
    assert abs(lab[0][0] - lab[1][0]) < 0.05
    assert cp.delta_e(cp.hex_to_linear(ends[0]),
                      cp.hex_to_linear(ends[-1])) > cp.CMAP_WRAP_DE_MAX
    assert cp.cmap_kind(ends) == "diverging"


def test_the_cyclic_wrap_threshold_sits_in_an_empty_band():
    """`CMAP_WRAP_DE_MAX` says any value between 0.4 and 27 sorts the registry
    the same way. Every map that reaches the wrap test, measured."""
    colormaps = pytest.importorskip("matplotlib").colormaps
    wraps = {"cyclic": [], "diverging": []}
    for name in colormaps:
        if name.endswith("_r") or colormaps[name].N < cp.CMAP_QUALITATIVE_N:
            continue
        samples = cmap_samples(name)
        kind = cp.cmap_kind(samples)
        if kind in wraps:
            wraps[kind].append(cp.delta_e(cp.hex_to_linear(samples[0]),
                                          cp.hex_to_linear(samples[-1])))
    assert wraps["cyclic"] and wraps["diverging"]
    assert max(wraps["cyclic"]) < 0.4 <= cp.CMAP_WRAP_DE_MAX
    assert cp.CMAP_WRAP_DE_MAX <= 27 < min(wraps["diverging"])


LSTAR_PER_OKLAB_L_MAPS = ("viridis", "cividis", "plasma", "magma", "inferno",
                          "Blues", "Greens", "Greys", "YlOrBr", "PuBu")


def test_the_oklab_lightness_floors_state_their_lstar_equivalent():
    """`ORDINAL_DL_MIN` says one OKLab L is a median 118 L* (p5 94, p95 130)
    along these maps, so the floor is about 7.1 L*, between Stone et al.'s
    lightness ND(50) at two degrees (5.45) and at 0.333 (7.33).
    `CMAP_SPAN_MIN` says ~2.4 L*."""
    import statistics
    ratios = []
    for name in LSTAR_PER_OKLAB_L_MAPS:
        ll = [(cp.linear_to_oklab(v)[0], _cielab(v)[0])
              for v in map(cp.hex_to_linear, cmap_samples(name))]
        ratios += [(s1 - s0) / (l1 - l0) for (l0, s0), (l1, s1)
                   in zip(ll, ll[1:]) if abs(l1 - l0) > 1e-3]
    ratios.sort()
    median = statistics.median(ratios)
    p5, p95 = (ratios[int(q * (len(ratios) - 1))] for q in (0.05, 0.95))
    assert round(median) == 118
    assert round(p5) == 94 and round(p95) == 130
    nd_hairline, nd_patch = 5.079 + 0.751 / (1 / 3), 5.079 + 0.751 / 2
    assert (round(nd_hairline, 2), round(nd_patch, 2)) == (7.33, 5.45)
    assert nd_patch < round(cp.ORDINAL_DL_MIN * median, 1) == 7.1 < nd_hairline
    assert round(cp.CMAP_SPAN_MIN * median, 1) == 2.4


def test_check_palette_still_imports_nothing_outside_the_standard_library():
    import ast
    from pathlib import Path
    source = Path(cp.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    # `__future__` and `collections.abc` are the annotations: the first makes
    # them strings, so `tuple[float, float, float]` is never evaluated and the
    # 3.8 floor holds, and the second is where `Sequence` comes from. Both are
    # standard library, which is what this test is about. A name that is not
    # belongs nowhere on this list.
    #
    # `json` is what `check_json` and `--json` serialise with, and the reason
    # the flag fits here: a wire format needing a third-party serialiser would
    # cost this file the claim it exists to keep. The walk is over
    # every `Import` node, so the function-local `import json` is on this list
    # rather than hidden by being deferred.
    #
    # `functools` is `lru_cache` on `_cvd_views`.
    assert imported <= {"__future__", "argparse", "collections", "functools",
                        "itertools", "json", "math"}, imported


# --- anomalous trichromacy ---------------------------------------------------

def test_the_severity_table_is_the_one_the_paper_publishes():
    """Four cells checked against Table 1 on the authors' own page, verified
    2026-07-31. The table is the whole substance of this feature, so a
    transcription slip would be a wrong answer wearing a citation."""
    published = {
        ("protan", 10): (0.152286, 1.052583, -0.204868,
                         0.114503, 0.786281, 0.099216,
                         -0.003882, -0.048116, 1.051998),
        ("protan", 6): (0.385450, 0.769005, -0.154455,
                        0.100526, 0.829802, 0.069673,
                        -0.007442, -0.022190, 1.029632),
        ("deutan", 10): (0.367322, 0.860646, -0.227968,
                         0.280085, 0.672501, 0.047413,
                         -0.011820, 0.042940, 0.968881),
        ("deutan", 4): (0.605511, 0.528560, -0.134071,
                        0.155318, 0.812366, 0.032316,
                        -0.009376, 0.023176, 0.986200),
    }
    for (kind, tenths), want in published.items():
        got = tuple(v for row in cp.MACHADO[kind][tenths] for v in row)
        assert got == pytest.approx(want, abs=5e-7), (kind, tenths)

    # every severity present, and each row a 3x3
    for kind in ("protan", "deutan"):
        assert sorted(cp.MACHADO[kind]) == list(range(1, 11))
        for m in cp.MACHADO[kind].values():
            assert len(m) == 3 and all(len(r) == 3 for r in m)


def test_the_severity_matrices_belong_on_linear_light():
    """Which transfer function the published table wants, settled by
    measurement rather than by assumption.

    The paper scales severity 1.0 to match Brettel, Vienot & Mollon (1997),
    and `simulate`'s protan and deutan are the same authors' 1999 model, so the
    domain that reproduces `simulate` is taken as the domain the matrices are
    written for. Applying them to gamma-encoded sRGB
    instead is roughly twice as far off, which is the size of error that would
    have sat under every number this feature produces.
    """
    def to_srgb(c):
        return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055

    def to_linear(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    swatches = ["#e69f00", "#56b4e9", "#009e73", "#0072b2", "#d55e00",
                "#cc79a7", "#7f3f1f", "#204080", "#b0d0a0", "#404040"]
    for kind in ("protan", "deutan"):
        on_linear = on_srgb = 0.0
        for h in swatches:
            lin = cp.hex_to_linear(h)
            reference = cp.simulate(lin, kind)
            on_linear += cp.delta_e(reference,
                                    cp.simulate_anomalous(lin, kind, 1.0))
            gamma = tuple(to_srgb(c) for c in lin)
            wrong = cp.simulate_anomalous(gamma, kind, 1.0)
            on_srgb += cp.delta_e(reference,
                                  tuple(to_linear(c) for c in wrong))
        # Linear light reproduces Vienot dichromacy better, and it is the
        # domain the table wants. In CAM02-UCS the mean is 4.34 dE on linear
        # light against 5.46 (protan) and 6.73 (deutan) on gamma-encoded sRGB:
        # ratios of 1.26 and 1.55, so 1.2 is the margin. A metric change may
        # move the ratio; one that flipped its sign is what this assertion is
        # for.
        assert on_linear < on_srgb / 1.2, (
            f"{kind}: linear light {on_linear:.1f}, sRGB {on_srgb:.1f} - the "
            "two domains stopped being distinguishable, so this test no longer "
            "says which one the table wants")


def test_dichromacy_is_not_the_worst_case():
    """The named failure. Two hues this file would accept as series slots,
    54.1 dE apart in full colour, that clear `CVD_TARGET` under both dichromacy
    models and miss it at protan severity 0.8.

    Measured over 244650 such pairs in CAM02-UCS, 0.13% of them do this, and
    dichromacy overstates separation by up to 10.7 dE.
    """
    a, b = "#1a80b8", "#fb00e4"
    la, lb = cp.hex_to_linear(a), cp.hex_to_linear(b)

    # Every dichromacy view under both models: the gate takes the worst of
    # them, so the claim is that all of them clear the floor.
    at_dichromacy = min(
        min(cp.delta_e(cp.simulate(la, kind), cp.simulate(lb, kind)),
            cp.delta_e(cp.simulate_anomalous(la, kind, 1.0),
                       cp.simulate_anomalous(lb, kind, 1.0)))
        for kind in ("protan", "deutan"))
    at_severity = cp.delta_e(cp.simulate_anomalous(la, "protan", 0.8),
                             cp.simulate_anomalous(lb, "protan", 0.8))
    assert at_dichromacy >= cp.CVD_TARGET > at_severity, (
        f"the fixture stopped crossing the floor: {at_dichromacy:.2f} at "
        f"dichromacy, {at_severity:.2f} at severity 0.8")
    assert cp.delta_e(la, lb) >= cp.NORMAL_FLOOR

    ok, rows = cp.check([a, b])
    assert ok is False
    row = next(r for r in rows if r[0].startswith("CVD separation"))
    assert row[1] is False
    assert "severity 0.8" in row[2], row[2]


def test_the_retracted_fixture_was_the_two_models_disagreeing():
    """`#8e4dc7` against `#1402ef` was the documented example until
    2026-10-19: 19.2 under Vienot, 8.3 at severity 0.9. Under Machado's own
    severity 1.0 it reads under 8.3, so within one model dichromacy was the
    worst case all along, and the gate now says so."""
    la, lb = cp.hex_to_linear("#8e4dc7"), cp.hex_to_linear("#1402ef")
    machado_1 = cp.delta_e(cp.simulate_anomalous(la, "protan", 1.0),
                           cp.simulate_anomalous(lb, "protan", 1.0))
    machado_9 = cp.delta_e(cp.simulate_anomalous(la, "protan", 0.9),
                           cp.simulate_anomalous(lb, "protan", 0.9))
    assert machado_1 < machado_9 < cp.CVD_TARGET
    _, rows = cp.check(["#8e4dc7", "#1402ef"])
    row = next(r for r in rows if r[0].startswith("CVD separation"))
    assert "severity 1.0, Machado" in row[2], row[2]


def test_the_bundled_cycle_survives_the_severity_sweep():
    """The over-fire guard, and the one that matters most: a sweep that failed
    the palette this project ships would be a gate nobody could satisfy.

    The worst adjacent pair in the style sheet's own cycle reads 31.7 dE at
    severity 0.1, three times the 10.5 floor.
    """
    cycle = ["#e69f00", "#56b4e9", "#009e73", "#0072b2", "#d55e00", "#cc79a7"]
    ok, rows = cp.check(cycle)
    assert ok, rows
    row = next(r for r in rows if r[0].startswith("CVD separation"))
    worst = float(re.search(r"dE ([\d.]+)", row[2]).group(1))
    assert worst > cp.CVD_TARGET * 1.5, row[2]


def test_severity_zero_is_normal_vision_and_the_ends_are_rejected_cleanly():
    lin = cp.hex_to_linear("#e69f00")
    assert cp.simulate_anomalous(lin, "protan", 0.0) == pytest.approx(lin)
    # read at the nearest published tenth, with no interpolation invented
    assert (cp.simulate_anomalous(lin, "deutan", 0.63)
            == cp.simulate_anomalous(lin, "deutan", 0.6))
    with pytest.raises(ValueError, match="protan and deutan only"):
        cp.simulate_anomalous(lin, "tritan", 0.5)
    with pytest.raises(ValueError, match="severity runs 0.0 to 1.0"):
        cp.simulate_anomalous(lin, "protan", 1.4)


def test_the_sweep_reads_dichromacy_under_both_models():
    """`ANOMALOUS_SEVERITIES` stops at 0.9, because 1.0 is dichromacy, and
    `check` reads 1.0 under Vienot and under Machado. With Vienot alone the
    sweep mixed two models and credited their disagreement to anomalous
    trichromacy."""
    assert 1.0 not in cp.ANOMALOUS_SEVERITIES
    assert max(cp.ANOMALOUS_SEVERITIES) == pytest.approx(0.9)
    assert min(cp.ANOMALOUS_SEVERITIES) == pytest.approx(0.1)
    # A pair only Machado's dichromacy fails: Vienot and every anomalous
    # severity clear the floor, 31.4 apart in full colour. Before, it passed.
    a, b = "#e303a6", "#8306bb"
    la, lb = cp.hex_to_linear(a), cp.hex_to_linear(b)
    kinds = ("protan", "deutan")
    vienot = min(cp.delta_e(cp.simulate(la, k), cp.simulate(lb, k))
                 for k in kinds)
    anomalous = min(cp.delta_e(cp.simulate_anomalous(la, k, s),
                               cp.simulate_anomalous(lb, k, s))
                    for k in kinds for s in cp.ANOMALOUS_SEVERITIES)
    machado = min(cp.delta_e(cp.simulate_anomalous(la, k, 1.0),
                             cp.simulate_anomalous(lb, k, 1.0)) for k in kinds)
    assert min(vienot, anomalous) >= cp.CVD_TARGET > machado
    ok, rows = cp.check([a, b])
    row = next(r for r in rows if r[0].startswith("CVD separation"))
    assert row[1] is False and "severity 1.0, Machado" in row[2], row[2]


# --- the tritan gate that was measured and not shipped -----------------------

def test_a_tritan_gate_at_cvd_target_would_fail_okabe_ito():
    """Why tritan is reported and not gated.

    Okabe-Ito's six series slots, all pairs, pass red-green at 12.8 and read
    tritan 10.1, orange against reddish purple: under `CVD_TARGET`. A floor
    proposed for tritan has to answer this number first.
    """
    cycle = ["#e69f00", "#56b4e9", "#009e73", "#0072b2", "#d55e00", "#cc79a7"]
    ok, rows = cp.check(cycle, all_pairs=True)
    assert ok, rows
    row = next(r for r in rows if r[0].startswith("CVD separation"))
    assert row[1] is True
    tritan = float(re.search(r"tritan ([\d.]+)", row[2]).group(1))
    assert tritan == pytest.approx(10.1, abs=0.05), row[2]
    assert tritan < cp.CVD_TARGET

    lin = {h: cp.hex_to_linear(h) for h in cycle}
    worst = min(itertools.combinations(cycle, 2), key=lambda p: cp.delta_e(
        cp.simulate(lin[p[0]], "tritan"), cp.simulate(lin[p[1]], "tritan")))
    assert set(worst) == {"#e69f00", "#cc79a7"}


# --- the size-weighted gate that was measured and not shipped ----------------

def _cielab(lin):
    """CIELAB under D65, for comparing this file's units to a published model's.

    Here rather than in `check_palette.py` on purpose: nothing in the validator
    computes CIELAB, and shipping a conversion with no caller into a file whose
    whole claim is that it is small and stdlib-only would be paying for an
    argument this test settles once.
    """
    m = ((0.4124564, 0.3575761, 0.1804375),
         (0.2126729, 0.7151522, 0.0721750),
         (0.0193339, 0.1191920, 0.9503041))
    white = [sum(row) for row in m]
    xyz = [sum(m[i][j] * lin[j] for j in range(3)) / white[i] for i in range(3)]

    def f(t):
        return t ** (1 / 3) if t > (6 / 29) ** 3 else t / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = (f(v) for v in xyz)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def _de_lab(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(_cielab(a), _cielab(b))))


def _slot_pairs(n, seed=0):
    """Random pairs of colours that clear the lightness band and chroma floor.

    The population the separation rows actually see. Sampling the whole sRGB
    cube instead is what makes the CIELAB bridge read 1.85 rather than 1.99, and
    that 7.6% moves both floors, so the choice is load-bearing and is made here
    rather than left to whoever writes the next test.
    """
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        pair = []
        while len(pair) < 2:
            h = "#{:02x}{:02x}{:02x}".format(
                *(rng.randrange(256) for _ in range(3)))
            lin = cp.hex_to_linear(h)
            L, a, b = cp.linear_to_oklab(lin)
            if cp.L_MIN <= L <= cp.L_MAX and math.hypot(a, b) >= cp.CHROMA_MIN:
                pair.append(lin)
        out.append(tuple(pair))
    return out


def test_the_separation_floors_reproduce_the_size_model_they_derive_from():
    """Where `CVD_TARGET` and `NORMAL_FLOOR` come from.

    A small target needs more colour difference than a large one, and Stone,
    Szafir & Setlur (2014) measured how much: it rises as C + K/s with s the
    visual angle in degrees, fitted from 0.333 to 6, giving 6.1 CIELAB at a
    two-degree patch and 10.4 at a third of a degree. Before 0.8.0 that model
    could only be used as a sanity check, because the floors were OKLab
    distances and the model is CIELAB and nothing converts between an
    uncalibrated metric and a calibrated one. Since 0.8.0 the floors are
    CAM02-UCS, the conversion is a measurement, and they are derived from the
    model rather than merely compared against it.

    This test is that derivation, run forwards. If a future change to the colour
    maths moves the bridge, both floors are wrong by the amount it moved and
    this is where that surfaces.
    """
    # C and K are the mean of Stone, Szafir & Setlur's Table 3 over L*, a*, b*.
    C, K = (5.079 + 5.339 + 5.349) / 3, (0.751 + 1.541 + 2.871) / 3
    assert C + K / 2.0 == pytest.approx(6.1, abs=0.1), (
        "the mean of their three axes no longer reproduces the paper's own "
        "'closer to 6' at two degrees")
    smallest_fitted = C + K / 0.333
    assert smallest_fitted == pytest.approx(10.4, abs=0.2)

    # One CAM02-UCS unit, in CIELAB dE*ab, over the gamut the gate sees.
    ratios = sorted(_de_lab(la, lb) / d
                    for la, lb in _slot_pairs(4000)
                    if (d := cp.delta_e(la, lb)) >= 1)
    per_unit = ratios[len(ratios) // 2]
    assert per_unit == pytest.approx(1.99, abs=0.06), per_unit

    # The derivation: 2x and 4x the model's hardest requirement, converted.
    assert cp.CVD_TARGET == pytest.approx(2 * smallest_fitted / per_unit, abs=0.4)
    assert cp.NORMAL_FLOOR == pytest.approx(4 * smallest_fitted / per_unit, abs=0.8)

    # And the pair the discarded size gate fired on, on a 1.6pt gallery curve.
    green, sky = cp.hex_to_linear("#009e73"), cp.hex_to_linear("#56b4e9")
    assert _de_lab(green, sky) > 5 * smallest_fitted, (
        "the gallery pair the size gate flagged is no longer comfortably clear "
        "of the size model's requirement, which is the whole reason the gate "
        "was not shipped")


STONE_ND_THIRD_DEGREE = [c + k * 3 for c, k in (
    (5.079, 0.751), (5.339, 1.541), (5.349, 2.871))]


def _stone_nd(la, lb):
    """Stone et al.'s per-axis distance at 0.333 degrees, in ND(50) units."""
    return math.sqrt(sum(((x - y) / n) ** 2 for x, y, n in zip(
        _cielab(la), _cielab(lb), STONE_ND_THIRD_DEGREE)))


@pytest.mark.parametrize("ordinal", [False, True])
def test_an_empty_palette_is_an_error(ordinal):
    """`check([])` passed, and `--ordinal` raised from inside `max`."""
    with pytest.raises(ValueError, match="no colors"):
        cp.check([], ordinal=ordinal)


@pytest.mark.parametrize("args", [[""], [" , "], ["", "--ordinal"], ["", "--json"]])
def test_the_cli_exits_2_when_it_is_given_no_colors(args):
    """An unset shell variable reached the CLI as "" and the build passed."""
    import subprocess
    import sys
    run = subprocess.run([sys.executable, cp.__file__, *args],
                         capture_output=True, text=True)
    assert run.returncode == 2, run.stdout
    assert "no colors given" in run.stderr


def test_a_ramp_of_one_step_has_no_steps_to_be_uneven():
    ok, rows = cp.check(["#44bf70"], ordinal=True)
    detail = {name: (status, d) for name, status, d in rows}["Step uniformity"]
    assert detail == (True, "single step")


def test_a_seventh_hue_can_clear_the_floors():
    """The guide said none could. Six is a chosen limit."""
    slots = ["#E69F00", "#56B4E9", "#009E73", "#0072B2", "#D55E00", "#CC79A7"]
    ok, rows = cp.check([*slots, "#90183c"], all_pairs=True)
    assert ok, rows


def test_the_six_slots_carry_the_evidence_for_the_floors():
    """15 pairs in the gamut the floors are defined on. Black and yellow are
    outside it, and the other 13 pairs each include one."""
    import itertools
    slots = ["#E69F00", "#56B4E9", "#009E73", "#0072B2", "#D55E00", "#CC79A7"]
    pairs = [cp.pair_separation(a, b) for a, b in itertools.combinations(slots, 2)]
    assert len(pairs) == 15 and 28 - len(pairs) == 13
    assert min(p["cvd"] for p in pairs) >= cp.CVD_TARGET
    assert min(p["normal"] for p in pairs) >= cp.NORMAL_FLOOR
    for out in ("#000000", "#F0E442"):
        rows = {n.split(" (")[0]: s for n, s, _ in cp.check([out])[1]}
        assert rows["Lightness band"] is False or rows["Chroma floor"] is False


def test_no_srgb_colour_leaves_a_cone_channel_negative():
    """The step into `_post_adapt` is linear in the colour, so the eight
    corners of the cube bound every colour in it."""
    seen = []
    with pytest.MonkeyPatch.context() as mp:
        real = cp._post_adapt
        mp.setattr(cp, "_post_adapt", lambda v, f: seen.append(min(v)) or real(v, f))
        for r in (0, 1):
            for g in (0, 1):
                for b in (0, 1):
                    cp.linear_to_cam02ucs((r, g, b))
    assert len(seen) == 8 and min(seen) > -1e-9, seen


def test_no_failing_value_prints_as_the_limit_it_misses():
    """15 of 2,380 failing pairs printed dE 10.5 against a target of 10.5, and
    8 of 2,003 printed 21.0 against 21."""
    assert cp._shown(10.47, 10.5) == "10.4"
    assert cp._shown(10.5, 10.5) == cp._shown(10.54, 10.5) == "10.5"
    assert cp._shown(9.96, 10.5) == "10.0"
    assert cp._shown(2.996, 3.0, 2) == "2.99"
    a, b = "#000000", "#ffffff"
    assert "dE 10.4 " in cp._cvd_detail(a, b, 10.47, "protan", "1.0", 9.0)
    assert "dE 20.9 " in cp._normal_detail(a, b, 20.97)


def test_the_floors_against_szafirs_thinnest_line():
    """`style-guide.md` states the two ratios, and the target size they leave
    the fitted range by."""
    line = (15.35 + 13.92 + 19.47) / 3
    assert round(line, 1) == 16.2
    assert round(cp.CVD_TARGET * 1.99 / line, 1) == 1.3
    assert round(cp.NORMAL_FLOOR * 1.99 / line, 1) == 2.6
    stroke = math.degrees(math.atan(25.4 / 72 / 400))
    assert round(stroke, 2) == 0.05
    assert round(0.333 / stroke, 1) == 6.6


def test_the_size_model_at_2x_fails_two_shipped_pairs_under_simulation():
    """`style-guide.md`: inside the 2 ND(50) the size model was measured to,
    it fails two shipped-cycle pairs that CAM02-UCS passes over `CVD_TARGET`.
    Kept as a measurement, not a gate."""
    shipped = ["#E69F00", "#56B4E9", "#009E73", "#0072B2", "#D55E00",
               "#CC79A7"]
    expected = {("#009E73", "#CC79A7", "deutan"): (1.54, 1.66, 14.76),
                ("#0072B2", "#CC79A7", "protan"): (1.94, 2.10, 13.96)}
    for (a, b, kind), (machado, vienot, ucs) in expected.items():
        assert a in shipped and b in shipped
        la, lb = cp.hex_to_linear(a), cp.hex_to_linear(b)
        m = [cp.simulate_anomalous(v, kind, 1.0) for v in (la, lb)]
        v = [cp.simulate(x, kind) for x in (la, lb)]
        assert round(_stone_nd(*m), 2) == machado < 2
        assert round(_stone_nd(*v), 2) == vienot
        assert round(cp.delta_e(*m), 2) == ucs > cp.CVD_TARGET


def test_the_size_model_itself_fails_three_okabe_ito_pairs():
    """`style-guide.md` says Stone et al.'s per-axis model at 0.333 degrees,
    floor 4 ND(50), fails three Okabe-Ito pairs where CAM02-UCS fails one.
    Coefficients are their Table 3, read from the paper 2026-10-20."""
    in_nd, in_ucs = {}, {}
    for a, b in itertools.combinations(OKABE_ITO, 2):
        la, lb = cp.hex_to_linear(a), cp.hex_to_linear(b)
        in_nd[a, b] = _stone_nd(la, lb)
        in_ucs[a, b] = cp.delta_e(la, lb)
    misses = {k: round(v, 2) for k, v in in_nd.items() if v < 4}
    assert misses == {
        ("#E69F00", "#F0E442"): 3.91, ("#E69F00", "#D55E00"): 3.59,
        ("#56B4E9", "#0072B2"): 3.42}
    assert [k for k, v in in_ucs.items() if v < cp.NORMAL_FLOOR] == [
        ("#E69F00", "#F0E442")]


def test_the_bridge_between_the_two_colour_spaces_is_population_dependent():
    """Why `_slot_pairs` exists, as an assertion rather than a comment.

    The floors are Stone et al.'s CIELAB numbers divided by this ratio, so
    sampling the whole sRGB cube instead of the gamut the gate gates would put
    `CVD_TARGET` at 11.3 rather than 10.5. A reader who wants to re-derive the
    floors has to know which population to draw from, and a test that measures
    both is a better place to learn it than a sentence.
    """
    rng = random.Random(0)
    cube = []
    while len(cube) < 4000:
        pair = tuple(cp.hex_to_linear("#{:02x}{:02x}{:02x}".format(
            *(rng.randrange(256) for _ in range(3)))) for _ in range(2))
        if cp.delta_e(*pair) >= 1:
            cube.append(pair)

    def median_ratio(pairs):
        r = sorted(_de_lab(la, lb) / d for la, lb in pairs
                   if (d := cp.delta_e(la, lb)) >= 1)
        return r[len(r) // 2]

    slot, whole = median_ratio(_slot_pairs(4000)), median_ratio(cube)
    assert slot == pytest.approx(1.99, abs=0.06), slot
    assert whole == pytest.approx(1.85, abs=0.06), whole
    assert slot / whole > 1.05, (
        f"slot gamut {slot:.3f}, whole cube {whole:.3f} - the two populations "
        "stopped disagreeing, so the sampling choice in `_slot_pairs` no longer "
        "needs defending and this test has nothing left to say")


def test_no_size_weighting_leaked_into_the_validator():
    """The gate was measured and dropped. A helper left behind with no caller is
    the shape of a thing that gets wired back in without the measurement."""
    assert not hasattr(cp, "size_factor")
    assert not hasattr(cp, "ND_SIZE_C")


# --- the public surface no gate happens to call -----------------------------
# `oklab_distance` and `cmap_back_travel` are in `__all__`, are rendered on
# `docs/api.md`, and are held against the last tag by `audit_api.py`. No gate
# calls either: the separation gates measure in CAM02-UCS and `check_colormap`
# reads the float-sRGB `cmap_back_travel_rgb`. The API gate protects a
# signature. It does not run a line, and a documented function nothing runs is a
# claim.

def test_oklab_distance_is_the_oklab_metric_it_documents():
    """Zero on a colour against itself, symmetric, and x100 the euclidean
    distance in the space `linear_to_oklab` returns."""
    blue = cp.hex_to_linear("#0072b2")
    orange = cp.hex_to_linear("#d55e00")
    assert cp.oklab_distance(blue, blue) == 0.0
    assert cp.oklab_distance(blue, orange) == cp.oklab_distance(orange, blue)
    a, b = cp.linear_to_oklab(blue), cp.linear_to_oklab(orange)
    expected = 100 * math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
    assert cp.oklab_distance(blue, orange) == pytest.approx(expected)


def test_oklab_distance_is_not_delta_e():
    """The two are different metrics on the same pair, which is why the
    migration to CAM02-UCS was a migration and not a rename."""
    blue, orange = cp.hex_to_linear("#0072b2"), cp.hex_to_linear("#d55e00")
    assert cp.oklab_distance(blue, orange) != pytest.approx(
        cp.delta_e(blue, orange), abs=0.5)


@pytest.mark.parametrize("name", ("viridis", "Greys"))
def test_cmap_back_travel_agrees_with_the_float_srgb_route(name):
    """`cmap_back_travel_rgb` is the covered one. The hex route is the same
    measurement through an 8-bit round trip, so it has to land within it."""
    import matplotlib.pyplot as plt

    cmap = plt.get_cmap(name)
    rgb = [cmap(i / (cp.CMAP_SAMPLES - 1))[:3] for i in range(cp.CMAP_SAMPLES)]
    hexes = ["#{:02x}{:02x}{:02x}".format(*(round(c * 255) for c in channel))
             for channel in rgb]
    assert cp.cmap_back_travel(hexes) == pytest.approx(
        cp.cmap_back_travel_rgb(rgb), abs=0.01)


def test_cmap_back_travel_reads_zero_on_a_monotone_ramp():
    """0.0 is the documented reading for a ramp that never runs backwards."""
    grey = [f"#{v:02x}{v:02x}{v:02x}" for v in range(0, 256, 8)]
    assert cp.cmap_back_travel(grey) == 0.0


def test_cmap_back_travel_sees_a_ramp_that_turns_around():
    """The other side of the same line: out and back reads as travel."""
    out = list(range(0, 256, 8))
    there_and_back = [f"#{v:02x}{v:02x}{v:02x}" for v in out + out[::-1]]
    assert cp.cmap_back_travel(there_and_back) > cp.CMAP_BACKTRAVEL_MAX


@pytest.mark.parametrize("bad", ("#fff", "0072b2ff", "", "#0072b"))
def test_hex_to_linear_refuses_anything_that_is_not_six_digits(bad):
    """The only raise in the module's entry point, and it was unexercised. A
    three-digit hex is the shorthand a reader is likeliest to try."""
    with pytest.raises(ValueError, match="expected 6-digit hex"):
        cp.hex_to_linear(bad)


def test_cmap_back_travel_has_no_travel_to_report_on_one_sample():
    """`_back_travel`'s emptiness guard, reached through the public name. One
    colour has no steps between colours."""
    assert cp.cmap_back_travel(["#0072b2"]) == 0.0


def test_cmap_back_travel_has_no_span_to_divide_by_on_a_flat_ramp():
    """The other guard. Travel is reported as a fraction of the span, and a
    ramp of one lightness has none."""
    assert cp.cmap_back_travel(["#777570"] * 8) == 0.0


def test_cmap_kind_rgb_calls_a_flat_ramp_misc():
    """`misc` is the verdict the guide's colour rules exist to produce, and the
    float-sRGB route reached it nowhere in the suite."""
    flat = [(0.47, 0.46, 0.44)] * cp.CMAP_QUALITATIVE_N
    assert cp.cmap_kind_rgb(flat) == "misc"


# --- the numbers behind the separation rows ----------------------------------
# `check_figure._separation` used to call `check` once per pair and read dE and
# tritan back out of the detail strings with a regex. `pair_separation` hands
# over the numbers instead; this holds them to what `check` prints.

def _pairs_to_compare():
    rng = random.Random(0)
    shipped = ["#E69F00", "#56B4E9", "#009E73", "#0072B2", "#D55E00",
               "#CC79A7", "#ff7f0e", "#2ca02c", "#d62728", "#1f77b4"]
    drawn = [f"#{rng.randrange(1 << 24):06x}" for _ in range(30)]
    pairs = list(itertools.combinations(shipped, 2))
    pairs += list(zip(drawn[::2], drawn[1::2]))
    return pairs


@pytest.mark.parametrize("a,b", _pairs_to_compare())
def test_pair_separation_is_the_numbers_check_prints(a, b):
    rows = {name.split(" (")[0]: detail for name, _, detail in cp.check([a, b])[1]}
    sep = cp.pair_separation(a, b)
    cvd = re.search(r"dE (\d+\.\d) \((\w+) at severity ([^)]*)\) - tritan "
                    r"(\d+\.\d)", rows["CVD separation"])
    normal = re.search(r"dE (\d+\.\d)", rows["Normal-vision floor"])
    assert f"{sep['cvd']:.1f}" == cvd.group(1)
    assert sep["cvd_kind"] == cvd.group(2)
    assert sep["cvd_severity"] == cvd.group(3)
    assert f"{sep['tritan']:.1f}" == cvd.group(4)
    assert f"{sep['normal']:.1f}" == normal.group(1)


@pytest.mark.parametrize("drawn, ink", [("#52514E", "#52514e"),
                                        ("#52514e", "52514e"),
                                        ("52514E", "#52514e")])
def test_ink_tokens_match_regardless_of_case(drawn, ink):
    """`#52514E` passed as ink against `#52514e` in the palette was not
    exempted, and failed Chroma floor. Nor was `52514e`, though
    `hex_to_linear` reads the `#` as optional."""
    ok, rows = cp.check(["#0072b2", "#e69f00", drawn],
                        ink=frozenset({ink}))
    chroma = next(r for r in rows if r[0] == "Chroma floor")
    assert chroma[1] is True, chroma


@pytest.mark.parametrize("severity, tenth", [
    (0.05, 0.1), (0.15, 0.2), (0.25, 0.3), (0.35, 0.4), (0.45, 0.5),
    (0.55, 0.6), (0.65, 0.7), (0.75, 0.8), (0.85, 0.9), (0.95, 1.0)])
def test_anomalous_severity_rounds_half_up(severity, tenth):
    """Every half-tenth rounds up. `round` is half-to-even, and read 0.05,
    0.25, 0.45, 0.65 and 0.85 a tenth low."""
    rgb = (0.2, 0.5, 0.1)
    assert (cp.simulate_anomalous(rgb, "deutan", severity)
            == cp.simulate_anomalous(rgb, "deutan", tenth))


# --- every row that does not pass says what to do ----------------------------

# One input per row that can fail or warn, chosen so that row fires.
UNPASSED_CASES = [
    (["#F0E442", "#0072B2"], {}),                    # Lightness band
    (["#777777", "#0072B2"], {}),                    # Chroma floor
    (["#E69F00", "#E8A00A"], {"all_pairs": True}),   # CVD and normal floor
    (["#E69F00", "#56B4E9"], {}),                    # Contrast vs surface
    (["#3182bd", "#deebf7", "#9ecae1"], {"ordinal": True}),  # monotone
    (["#deebf7", "#dbe9f6", "#3182bd"], {"ordinal": True}),  # dL, end, steps
]
UNPASSED_ROWS = {"Lightness band", "Chroma floor", "CVD separation",
                 "Normal-vision floor", "Contrast vs surface",
                 "Lightness monotone", "Adjacent dL", "Light-end contrast",
                 "Step uniformity"}


def _unpassed():
    for colors, kw in UNPASSED_CASES:
        _, rows = cp.check(colors, **kw)
        yield from ((name, status, detail) for name, status, detail in rows
                    if status is not True)


def test_the_unpassed_cases_reach_every_row():
    """The test below is only as wide as its inputs."""
    reached = {name.split(" (")[0] for name, _, _ in _unpassed()}
    assert reached == UNPASSED_ROWS, UNPASSED_ROWS ^ reached


def test_every_row_that_does_not_pass_names_a_fix():
    """Six rows failed with a measurement and no action. A reader at a red
    build then has to find the guide to learn what the number asks for."""
    bare = [(name, detail) for name, _, detail in _unpassed()
            if "  [FIX] " not in detail]
    assert not bare, bare


def test_a_categorical_fix_does_not_talk_about_a_ramp():
    """`re-step the ramp` reached categorical palettes, which have no ramp."""
    for colors, kw in UNPASSED_CASES:
        if kw.get("ordinal"):
            continue
        _, rows = cp.check(colors, **kw)
        for name, _, detail in rows:
            assert "ramp" not in detail and "re-step" not in detail, (
                name, detail)


def test_cli_table_details_start_in_one_column():
    """The name column was 28 wide and `Normal-vision floor (all-pairs)` is
    31, so that row's detail started three columns late."""
    import subprocess
    import sys
    script = str(__import__("pathlib").Path(cp.__file__))
    run = subprocess.run([sys.executable, script, ",".join(SERIES),
                          "--pairs", "all"], capture_output=True, text=True)
    rows = [line for line in run.stdout.splitlines()
            if line.lstrip().startswith("[")]
    details = [d for _, _, d in cp.check(SERIES, all_pairs=True)[1]]
    starts = {line.index(d) for line, d in zip(rows, details)}
    assert len(rows) == len(details) and len(starts) == 1, run.stdout

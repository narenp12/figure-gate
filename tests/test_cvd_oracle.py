"""`check_palette`'s dichromacy simulations against their sources.

Protan and deutan are checked against the matrices and Table II printed in
Vienot, Brettel & Mollon (1999). Tritan is checked against DaltonLens-Python.

`check_palette` carries the constants in `BRETTEL_TRITAN` so the file stays
stdlib-only. This differential is what stands behind them: DaltonLens computes
the same projection from first principles, and the two have to agree.

daltonlens is a dev-group dependency and is never imported by anything under
`skill/scripts/`.
"""

import importlib.util
import random
from pathlib import Path

import pytest

import check_palette as cp

HAVE = importlib.util.find_spec("daltonlens") is not None

needs_daltonlens = pytest.mark.skipif(
    not HAVE, reason="daltonlens is a dev-only oracle")

# daltonlens works in float32. Measured over the sample below, the gap is
# 4.7e-8 in linear RGB (3.2e-6 dE); the ceiling sits above float32 noise.
LINEAR_TOL = 1e-6


@needs_daltonlens
def test_tritan_matches_daltonlens_brettel_1997():
    import numpy as np
    from daltonlens import simulate

    rng = random.Random(0)
    colours = [tuple(rng.random() for _ in range(3)) for _ in range(4000)]
    # Both half-planes and the neutral axis, named so a regression in either
    # projection cannot hide in the random sample.
    colours += [(1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0),
                (1.0, 1.0, 1.0), (0.5, 0.5, 0.5), (0.0, 0.0, 0.0)]

    image = np.array(colours, dtype=np.float32).reshape(-1, 1, 3)
    want = simulate.Simulator_Brettel1997()._simulate_dichromacy_linear_rgb(
        image, simulate.Deficiency.TRITAN)
    want = np.clip(want.reshape(-1, 3), 0.0, 1.0)

    got = np.array([cp.simulate(c, "tritan") for c in colours])
    worst = float(np.abs(got - want).max())
    assert worst < LINEAR_TOL, (
        f"Brettel tritan drifted from daltonlens by {worst:.3e} in linear RGB")


def test_tritan_uses_both_half_planes():
    """A sample that only ever lands on one plane would pass the oracle with
    the other plane's row wrong."""
    t = cp.BRETTEL_TRITAN
    sides = set()
    for c in [(1.0, 0.0, 0.0), (0.0, 0.0, 1.0)]:
        lms = [sum(t["lms_from_rgb"][i][j] * c[j] for j in range(3))
               for i in range(3)]
        sides.add(sum(n * v for n, v in zip(t["separation"], lms)) >= 0)
    assert sides == {True, False}


def test_tritan_leaves_white_alone():
    assert cp.simulate((1.0, 1.0, 1.0), "tritan") == pytest.approx(
        (1.0, 1.0, 1.0), abs=1e-6)


# Vienot, Brettel & Mollon (1999): equation 4 (RGB to LMS), equation 5 (the
# projections) and equation 6 (LMS to RGB), as printed.
VIENOT_LMS_FROM_RGB = ((17.8824, 43.5161, 4.11935),
                       (3.45565, 27.1554, 3.86714),
                       (0.0299566, 0.184309, 1.46709))
VIENOT_PROJECTION = {
    "protan": ((0.0, 2.02344, -2.52581), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "deutan": ((1.0, 0.0, 0.0), (0.494207, 0.0, 1.24827), (0.0, 0.0, 1.0)),
}
VIENOT_RGB_FROM_LMS = ((0.080944, -0.130504, 0.116721),
                       (-0.0102485, 0.0540194, -0.113615),
                       (-0.000365294, -0.00412163, 0.693513))
# Equation 2, the gamut compression `simulate` leaves out: (scale, offset).
VIENOT_COMPRESSION = {"protan": (0.992052, 0.003974),
                      "deutan": (0.957237, 0.0213814)}
# Table II, the block J = 255, K = 0: I against (Ip and Jp, Kp), (Id and Jd, Kd).
VIENOT_TABLE_II = {
    255: ((255, 21), (253, 44)), 204: ((249, 17), (239, 52)),
    153: ((246, 12), (229, 56)), 102: ((243, 8), (222, 59)),
    51: ((242, 4), (218, 60)), 0: ((241, 0), (217, 61)),
}


def _matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)]
            for i in range(3)]


@pytest.mark.parametrize("kind", ["protan", "deutan"])
def test_the_vienot_matrices_are_the_papers_own_product(kind):
    want = _matmul(VIENOT_RGB_FROM_LMS,
                   _matmul(VIENOT_PROJECTION[kind], VIENOT_LMS_FROM_RGB))
    for got_row, want_row in zip(cp.CVD[kind], want):
        assert got_row == pytest.approx(want_row, abs=3e-5)


@pytest.mark.parametrize("column, kind", [(0, "protan"), (1, "deutan")])
def test_simulate_reproduces_vienot_table_ii(column, kind):
    """The paper's route: a 2.2 power law, equation 2, then the projection."""
    scale, offset = VIENOT_COMPRESSION[kind]
    for i, row in VIENOT_TABLE_II.items():
        rgb = [scale * (v / 255) ** 2.2 + offset for v in (i, 255, 0)]
        r, g, b = (round(255 * v ** (1 / 2.2)) for v in cp.simulate(rgb, kind))
        assert (r, b) == row[column] and r == g, (i, (r, g, b))


def test_leaving_out_the_vienot_compression_is_the_lenient_choice():
    """The counts in `check_palette`'s comment above `CVD`."""
    import math
    from itertools import combinations

    rng = random.Random(1)
    slots = []
    while len(slots) < 500:
        h = f"#{rng.randrange(1 << 24):06x}"
        if all(r[1] is not False for r in cp.check([h], "#ffffff", True)[1][:2]):
            slots.append(cp.hex_to_linear(h))

    def compress(rgb, kind):
        scale, offset = VIENOT_COMPRESSION[kind]
        return tuple(scale * v + offset for v in rgb)

    def views(rgb, step_2):
        ucs = [cp.linear_to_cam02ucs(cp.simulate(
            compress(rgb, k) if step_2 else rgb, k)) for k in cp.CVD]
        return ucs + [cp.linear_to_cam02ucs(cp.simulate_anomalous(rgb, k, s))
                      for k in cp.CVD for s in (*cp.ANOMALOUS_SEVERITIES, 1.0)]

    def clears(step_2):
        seen = [views(c, step_2) for c in slots]
        return [all(math.dist(p, q) >= cp.CVD_TARGET for p, q in zip(a, b))
                for a, b in combinations(seen, 2)]

    now, compressed = clears(False), clears(True)
    lost = sum(a and not b for a, b in zip(now, compressed))
    source = " ".join(Path(cp.__file__).read_text(encoding="utf-8")
                      .replace("\n#", " ").split())
    assert (f"of {len(now)} pairs of hues this file would accept as series "
            f"slots, {sum(now)} clear CVD_TARGET and {lost} of those would "
            "miss it") in source, (len(now), sum(now), lost)

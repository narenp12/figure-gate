"""Self-contained palette validator. No dependencies beyond the standard library.

Checks a set of hex colors against the gates a figure palette has to clear:
lightness band, chroma floor, colorblind separation, normal-vision separation,
and contrast against the surface.

    python check_palette.py "#E69F00,#56B4E9"
    python check_palette.py "#E69F00,#56B4E9,#009E73" --pairs all
    python check_palette.py "#471365,#2c718e,#44bf70" --ordinal
    python check_palette.py "#E69F00,#56B4E9" --surface "#f4f1ea"
    python check_palette.py "#0072B2,#52514e" --ink "#52514e"

Separations are CAM02-UCS dE. Adjacent mode checks consecutive pairs only,
which is what lines, bars and stacked marks need. `--pairs all` checks every
pair, which is what scatter, bubble and small multiples need.

Ink/neutral hexes passed with `--ink` are exempt from the lightness-band and
chroma-floor checks (an ink token is not a series hue, so the chroma rule should
not apply). They are still counted for CVD/normal separation and contrast against
the surface, mirroring `check_figure`'s own `INK_TOKENS` intent.
"""

from __future__ import annotations

import argparse
import functools
import itertools
import math
from collections.abc import Collection, Sequence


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
    "VERDICT_PASS", "VERDICT_FAIL", "VERDICT_ADVISORIES",
    "hex_to_linear", "linear_to_oklab", "linear_to_cam02ucs",
    "relative_luminance", "contrast", "CVD", "BRETTEL_TRITAN", "simulate",
    "MACHADO",
    "ANOMALOUS_SEVERITIES", "simulate_anomalous", "delta_e", "oklab_distance",
    "CMAP_SAMPLES", "CMAP_QUALITATIVE_N", "CMAP_SPAN_MIN",
    "CMAP_BACKTRAVEL_MAX", "CMAP_WRAP_DE_MAX", "CMAP_CENTER_CHROMA_MAX",
    "NOT_CONFIGURABLE",
    "cmap_back_travel", "cmap_kind",
    "cmap_back_travel_rgb", "cmap_kind_rgb", "CHROMA_MIN", "CVD_TARGET",
    "NORMAL_FLOOR", "CONTRAST_MIN", "ORDINAL_DL_MIN",
    "ORDINAL_LIGHT_END_CONTRAST_MIN", "ORDINAL_STEP_RATIO_MAX",
    "pair_separation", "check", "AUDIT_SCHEMA", "check_json", "main",
]

# The last line both CLIs print, a copy of `check_figure`'s: this file imports
# nothing outside the standard library. `tests/test_verdict_line.py` holds the
# two copies equal.
VERDICT_PASS = "ALL CHECKS PASS"
VERDICT_FAIL = "FIX THE MARKED CHECKS"
VERDICT_ADVISORIES = " (with advisories - act on the WARN rows)"

# --- color conversion -------------------------------------------------------


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear(h: str) -> tuple[float, float, float]:
    """A `#rrggbb` string as linear-light RGB, each channel in 0..1.

    Linear light, not the 0..255 the hex digits carry: every distance and
    luminance below is defined on it, and averaging or mixing gamma-encoded
    values is the usual source of a wrong answer that looks plausible.

    Args:
        h: A `#rrggbb` string. The leading `#` is optional.

    Returns:
        `(r, g, b)`, each channel linear-light in 0..1.
    """
    h = h.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"expected 6-digit hex, got {h!r}")
    r, g, b = (_srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4))
    return r, g, b


def linear_to_oklab(rgb: Sequence[float]) -> tuple[float, float, float]:
    """Linear-light RGB as OKLab `(L, a, b)`.

    OKLab rather than CIELAB because its lightness tracks perceived lightness
    across hues, which is what every gate here asks about. `l, m, s` below are
    the cone responses the published matrix names, not a lint slip.

    Args:
        rgb: Linear-light `(r, g, b)`, each channel in 0..1.

    Returns:
        `(L, a, b)` in OKLab. `L` is 0..1.
    """
    r, g, b = rgb
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = (math.copysign(abs(v) ** (1 / 3), v) for v in (l, m, s))
    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


# --- CIECAM02 / CAM02-UCS ---------------------------------------------------
#
# Every *distance* below is measured here rather than in OKLab, and the reason
# is narrow: OKLab has no published unit. Its authors fitted it for hue
# uniformity and never calibrated its metric against discrimination data, so a
# distance of 8 in it is a number with no referent - you cannot look up what a
# reader does at 8, and you cannot cite anyone who measured it. CAM02-UCS was
# fitted by Luo, Cui & Li (2006) to small and large colour-difference data so
# that its Euclidean distance predicts perceived difference, which is the
# property a threshold needs.
#
# The error this replaces was not a rounding error. Until 0.8.0 the separation
# gates measured OKLab distance BETWEEN COLOUR-BLIND SIMULATIONS, which compounds
# two problems: an uncalibrated metric, applied to coordinates it was never
# fitted for. Measured against colorspacious (CAM02-UCS + Machado) over 79 800
# pairs this validator would accept as series slots, the old metric agreed on
# ranking (Spearman 0.964, ROC AUC 0.988) but its operating point did not
# transfer: at the shipped `CVD_TARGET = 8.0` its specificity was 0.786, and the
# per-pair ratio between the two spaces ran from 1.16 to 2.02. A ratio with that
# spread is why the floors below are re-derived from the literature rather than
# rescaled from their old values - no single factor converts them.
#
# OKLab stays for the two rows that ask about a *coordinate* rather than a
# distance: the lightness band and the chroma floor. Those are design choices
# about where in the space a series hue should sit, and they claim no calibration.
# Two thresholds do gate on an OKLab lightness *difference*, `ORDINAL_DL_MIN` and
# `CMAP_SPAN_MIN`; each states its CIELAB L* equivalent where it is defined.
#
# The sRGB viewing environment, matching CIE 159:2004's worked conditions and
# colorspacious's `CIECAM02Space.sRGB`: D65 at 100 cd/m^2, a 20% surround, and
# an adapting field of L_A = 64/pi/5. `tests/test_colour_space_oracle.py` holds
# this implementation to colorspacious to 1e-9 on identical XYZ.
_XYZ_W = (95.047, 100.0, 108.883)
_Y_B = 20.0
_L_A = 64.0 / math.pi / 5.0
_SURROUND_F, _SURROUND_C, _SURROUND_NC = 1.0, 0.69, 1.0

# Linear-light sRGB to XYZ, Y in 0..100. IEC 61966-2-1's published matrix.
_M_XYZ = ((0.4124564, 0.3575761, 0.1804375),
          (0.2126729, 0.7151522, 0.0721750),
          (0.0193339, 0.1191920, 0.9503041))
# CAT02 chromatic adaptation transform and its inverse, and the Hunt-Pointer-
# Estevez matrix, all as published in CIE 159:2004.
_M_CAT02 = ((0.7328, 0.4296, -0.1624),
            (-0.7036, 1.6975, 0.0061),
            (0.0030, 0.0136, 0.9834))
_M_CAT02_INV = ((1.096123820835514, -0.278869000218287, 0.182745179382773),
                (0.454369041975359, 0.473533154307412, 0.072097803717229),
                (-0.009627608738429, -0.005698031216113, 1.015325639954543))
_M_HPE = ((0.38971, 0.68898, -0.07868),
          (-0.22981, 1.18340, 0.04641),
          (0.0, 0.0, 1.0))


def _mul3(m: Sequence[Sequence[float]],
          v: Sequence[float]) -> tuple[float, float, float]:
    a, b, c = (sum(row[j] * v[j] for j in range(3)) for row in m)
    return a, b, c


def _post_adapt(rgb: Sequence[float], f_l: float) -> tuple[float, float, float]:
    """CIECAM02's nonlinear response compression, odd-symmetric about zero.

    No sRGB colour leaves an HPE channel negative. The sign handling keeps an
    out-of-gamut input from a domain error, since a negative has no real 0.42
    power.
    """
    out = []
    for x in rgb:
        t = (f_l * abs(x) / 100.0) ** 0.42
        out.append(math.copysign(400.0 * t / (t + 27.13), x) + 0.1)
    return out[0], out[1], out[2]


def _viewing_conditions() -> tuple[tuple[float, float, float],
                                   float, float, float, float, float, float]:
    """CIECAM02's viewing-condition terms for the sRGB environment above.

    Names follow CIE 159:2004. Computed once, into the `_D_RGB` ... `_A_W`
    module constants below.

    Returns:
        `(d_rgb, f_l, n, z, n_bb, n_cb, a_w)`: the per-channel CAT02
        adaptation gains, the luminance-level adaptation factor F_L, the
        background ratio Y_b / Y_w, the exponent base z, the brightness and
        chromatic induction factors N_bb and N_cb (equal by definition), and
        the achromatic response A_w of the white point.
    """
    d = _SURROUND_F * (1 - (1 / 3.6) * math.exp((-_L_A - 42) / 92))
    d = min(1.0, max(0.0, d))
    rgb_w = _mul3(_M_CAT02, _XYZ_W)
    dr, dg, db = (d * _XYZ_W[1] / w + 1 - d for w in rgb_w)
    d_rgb = (dr, dg, db)
    k = 1.0 / (5 * _L_A + 1)
    f_l = (0.2 * k ** 4 * (5 * _L_A)
           + 0.1 * (1 - k ** 4) ** 2 * (5 * _L_A) ** (1 / 3))
    n = _Y_B / _XYZ_W[1]
    z = 1.48 + math.sqrt(n)
    n_bb = n_cb = 0.725 * (1 / n) ** 0.2
    rgb_wc = tuple(dr * w for dr, w in zip(d_rgb, rgb_w))
    rgb_aw = _post_adapt(_mul3(_M_HPE, _mul3(_M_CAT02_INV, rgb_wc)), f_l)
    a_w = (2 * rgb_aw[0] + rgb_aw[1] + rgb_aw[2] / 20 - 0.305) * n_bb
    return d_rgb, f_l, n, z, n_bb, n_cb, a_w


_D_RGB, _F_L, _N, _Z, _N_BB, _N_CB, _A_W = _viewing_conditions()


def linear_to_cam02ucs(rgb: Sequence[float]) -> tuple[float, float, float]:
    """Linear-light RGB as CAM02-UCS `(J', a', b')`.

    The space `delta_e` measures in. Euclidean distance here is a perceived
    colour difference in the units Luo, Cui & Li (2006) fitted, which is what
    lets the floors in this file cite a measurement instead of a preference.

    Args:
        rgb: Linear-light `(r, g, b)`, each channel in 0..1.

    Returns:
        `(J', a', b')` in CAM02-UCS. `J'` runs 0..100 for in-gamut colours.
    """
    xyz = tuple(100.0 * v for v in _mul3(_M_XYZ, rgb))
    rgb_c = tuple(dr * v for dr, v in zip(_D_RGB, _mul3(_M_CAT02, xyz)))
    return _cam02ucs_from_post_adapted(
        _post_adapt(_mul3(_M_HPE, _mul3(_M_CAT02_INV, rgb_c)), _F_L))


def _cam02ucs_from_post_adapted(
        rgb_a: Sequence[float]) -> tuple[float, float, float]:
    """CIECAM02's appearance correlates and the UCS compression, given the
    post-adaptation cone responses.

    Split out from `linear_to_cam02ucs` so the appearance model can be measured
    against colorspacious on identical XYZ, with this file's sRGB matrix out of
    the comparison. The two disagree by ~0.015 dE end to end purely because
    colorspacious derives its primaries at full precision, and a differential
    that cannot separate that from a real arithmetic error is a differential
    that will one day be silenced for the wrong reason. See
    `tests/test_colour_space_oracle.py`.
    """
    a = rgb_a[0] - 12 * rgb_a[1] / 11 + rgb_a[2] / 11
    b = (rgb_a[0] + rgb_a[1] - 2 * rgb_a[2]) / 9
    h = math.atan2(b, a)
    e_t = 0.25 * (math.cos(h + 2.0) + 3.8)

    achromatic = (2 * rgb_a[0] + rgb_a[1] + rgb_a[2] / 20 - 0.305) * _N_BB
    j = 100.0 * (achromatic / _A_W) ** (_SURROUND_C * _Z)

    denom = rgb_a[0] + rgb_a[1] + 21 * rgb_a[2] / 20
    t = (50000.0 / 13.0 * _SURROUND_NC * _N_CB * e_t * math.hypot(a, b) / denom
         if denom else 0.0)
    chroma = t ** 0.9 * math.sqrt(j / 100.0) * (1.64 - 0.29 ** _N) ** 0.73
    colourfulness = chroma * _F_L ** 0.25

    # The UCS compression, from Luo & Li (2013), equation 2.6 and table 2.2:
    # K_L = 1, c1 = 0.007 for J' and c2 = 0.0228 for M'.
    j_p = 1.7 * j / (1 + 0.007 * j)
    m_p = math.log(1 + 0.0228 * colourfulness) / 0.0228
    return j_p, m_p * math.cos(h), m_p * math.sin(h)


def relative_luminance(rgb: Sequence[float]) -> float:
    """WCAG relative luminance of linear-light RGB.

    The WCAG coefficients, and deliberately not OKLab's `L`: the contrast
    ratios this project cites are defined against this number, so computing
    them from a perceptual lightness would report figures no standard backs.

    Args:
        rgb: Linear-light `(r, g, b)`, each channel in 0..1.

    Returns:
        Relative luminance in 0..1, by the WCAG coefficients.
    """
    r, g, b = rgb
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(hex_a: str, hex_b: str) -> float:
    """WCAG contrast ratio between two hex colours, from 1.0 to 21.0.

    The floors it is compared against: 4.5 for text, 3.0 for a hue against the
    surface it sits on.

    Args:
        hex_a: A `#rrggbb` string.
        hex_b: The colour to measure it against.

    Returns:
        The ratio, 1.0 (identical) to 21.0 (black on white).
    """
    la, lb = relative_luminance(hex_to_linear(hex_a)), relative_luminance(hex_to_linear(hex_b))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# --- colorblind simulation (Vienot, Brettel & Mollon 1999, on linear RGB) ----
#
# Each matrix is the product of the paper's equations 4, 5 and 6.
# `tests/test_cvd_oracle.py` rebuilds both from the published matrices and
# checks them against the paper's Table II.
#
# The paper's step 2 is left out. It compresses the palette before projecting,
# "to produce reduced colours that are included in the colour gamut of the
# monitor"; `simulate` clips instead. The compression lowers most distances, so
# this gate is the more lenient: of 124750 pairs of hues this file would accept
# as series slots, 99626 clear CVD_TARGET and 958 of those would miss it with
# step 2 in place.
CVD = {
    "protan": ((0.11238, 0.88762, 0.0),
               (0.11238, 0.88762, 0.0),
               (0.00401, -0.00401, 1.0)),
    "deutan": ((0.29275, 0.70725, 0.0),
               (0.29275, 0.70725, 0.0),
               (-0.02234, 0.02234, 1.0)),
}

# --- tritanopia (Brettel, Vienot & Mollon 1997, on linear RGB) --------------
#
# Vienot 1999 covers protanopia and deuteranopia only. Tritanopia needs Brettel
# 1997's two half-planes, anchored at 485 and 660 nm. Values are DaltonLens-
# Python 0.1.5's `Simulator_Brettel1997` defaults: Smith & Pokorny 1975 LMS,
# sRGB white as the neutral axis. `tests/test_cvd_oracle.py` checks them
# against that package.
BRETTEL_TRITAN: dict[str, tuple] = {
    "lms_from_rgb": ((1.7885955810e-01, 4.3997116990e-01, 3.5965767024e-02),
                     (3.3803935020e-02, 2.7515242401e-01, 3.6206345976e-02),
                     (3.1087464000e-04, 1.9166073600e-03, 1.5280889928e-02)),
    "rgb_from_lms": ((8.0053285960e+00, -1.2881954499e+01, 1.1680649429e+01),
                     (-9.7821149060e-01, 5.2694490342e+00, -1.0183004327e+01),
                     (-4.0168230106e-02, -3.9885058156e-01, 6.6480787974e+01)),
    # The S row of each half-plane's projection, and the normal that picks one.
    "plane1": (-0.0021311449, 0.0547679048, 0.0),
    "plane2": (-0.0619548325, 0.1682573994, 0.0),
    "separation": (0.345162705, -0.654796495, 0.0),
}


def _brettel_tritan(rgb: Sequence[float]) -> tuple[float, float, float]:
    t = BRETTEL_TRITAN
    lms = [sum(t["lms_from_rgb"][i][j] * rgb[j] for j in range(3))
           for i in range(3)]
    side = sum(n * c for n, c in zip(t["separation"], lms))
    row = t["plane1"] if side >= 0 else t["plane2"]
    lms[2] = sum(h * c for h, c in zip(row, lms))
    r, g, b = (max(0.0, min(1.0, sum(t["rgb_from_lms"][i][j] * lms[j]
                                     for j in range(3))))
               for i in range(3))
    return r, g, b


def simulate(rgb: Sequence[float], kind: str) -> tuple[float, float, float]:
    """Linear-light RGB as a `"protan"`, `"deutan"` or `"tritan"` viewer sees it.

    Protan and deutan use Vienot, Brettel & Mollon (1999); tritan uses Brettel,
    Vienot & Mollon (1997). Both run on linear light. Protan and deutan are
    what the gates decide on; tritan distances are printed and never gated.

    Args:
        rgb: Linear-light `(r, g, b)`, each channel in 0..1.
        kind: `"protan"`, `"deutan"` or `"tritan"`.

    Returns:
        Linear-light `(r, g, b)` as that viewer sees it.
    """
    if kind == "tritan":
        return _brettel_tritan(rgb)
    m = CVD[kind]
    r, g, b = (max(0.0, min(1.0, sum(m[i][j] * rgb[j] for j in range(3))))
               for i in range(3))
    return r, g, b


# --- anomalous trichromacy (Machado, Oliveira & Fernandes 2009) --------------
#
# The matrices above model dichromacy: a cone class absent. Most colour vision
# deficiency is not that. Anomalous trichromacy - a cone whose peak sensitivity
# is shifted rather than missing - is the more common form, and simulating only
# the endpoint would be sound if the endpoint were the worst case. It is not,
# though by less than first measured. Measured over 244650 pairs of hues this
# file would accept as series slots, 0.13% clear CVD_TARGET under both dichromacy models
# and miss it at some lower severity, and dichromacy overstates separation
# by up to 10.7 dE. Against Vienot alone the share is 1.35%: nine tenths of that
# is the two models disagreeing at 1.0, not anomalous trichromacy.
#
# Published as Table 1 of Machado, Oliveira & Fernandes (2009), at severities in
# tenths. Keyed by tenths so the lookup is an integer: severity 0.0 is the
# identity and needs no matrix.
#
# Protan and deutan only. The repository already reports tritan without gating
# it, and DaltonLens 0.1.5's `Simulator_Machado2009` notes that the model "does
# not work well for tritanopia", so a tritan severity table here would rest on
# a model DaltonLens flags as unsound for it.
#
# Applied on linear light, like `simulate`. The published table does not state a
# transfer function, and the domain was settled by measurement rather than by
# assumption. Machado scales severity 1.0 to match Brettel, Vienot & Mollon
# (1997); this file's protan and deutan are the same authors' 1999 model, not
# the 1997 one. On 4000 random hues the severity-1.0 matrices
# reproduce it to a mean dE of 2.84 (protan) and 2.44 (deutan) when applied to
# linear light, against 3.89 and 4.97 when applied to gamma-encoded sRGB.
MACHADO = {
    "protan": {
        1: (( 0.856167,  0.182038, -0.038205),
            ( 0.029342,  0.955115,  0.015544),
            (-0.002880, -0.001563,  1.004443)),
        2: (( 0.734766,  0.334872, -0.069637),
            ( 0.051840,  0.919198,  0.028963),
            (-0.004928, -0.004209,  1.009137)),
        3: (( 0.630323,  0.465641, -0.095964),
            ( 0.069181,  0.890046,  0.040773),
            (-0.006308, -0.007724,  1.014032)),
        4: (( 0.539009,  0.579343, -0.118352),
            ( 0.082546,  0.866121,  0.051332),
            (-0.007136, -0.011959,  1.019095)),
        5: (( 0.458064,  0.679578, -0.137642),
            ( 0.092785,  0.846313,  0.060902),
            (-0.007494, -0.016807,  1.024301)),
        6: (( 0.385450,  0.769005, -0.154455),
            ( 0.100526,  0.829802,  0.069673),
            (-0.007442, -0.022190,  1.029632)),
        7: (( 0.319627,  0.849633, -0.169261),
            ( 0.106241,  0.815969,  0.077790),
            (-0.007025, -0.028051,  1.035076)),
        8: (( 0.259411,  0.923008, -0.182420),
            ( 0.110296,  0.804340,  0.085364),
            (-0.006276, -0.034346,  1.040622)),
        9: (( 0.203876,  0.990338, -0.194214),
            ( 0.112975,  0.794542,  0.092483),
            (-0.005222, -0.041043,  1.046265)),
        10: (( 0.152286,  1.052583, -0.204868),
             ( 0.114503,  0.786281,  0.099216),
             (-0.003882, -0.048116,  1.051998)),
    },
    "deutan": {
        1: (( 0.866435,  0.177704, -0.044139),
            ( 0.049567,  0.939063,  0.011370),
            (-0.003453,  0.007233,  0.996220)),
        2: (( 0.760729,  0.319078, -0.079807),
            ( 0.090568,  0.889315,  0.020117),
            (-0.006027,  0.013325,  0.992702)),
        3: (( 0.675425,  0.433850, -0.109275),
            ( 0.125303,  0.847755,  0.026942),
            (-0.007950,  0.018572,  0.989378)),
        4: (( 0.605511,  0.528560, -0.134071),
            ( 0.155318,  0.812366,  0.032316),
            (-0.009376,  0.023176,  0.986200)),
        5: (( 0.547494,  0.607765, -0.155259),
            ( 0.181692,  0.781742,  0.036566),
            (-0.010410,  0.027275,  0.983136)),
        6: (( 0.498864,  0.674741, -0.173604),
            ( 0.205199,  0.754872,  0.039929),
            (-0.011131,  0.030969,  0.980162)),
        7: (( 0.457771,  0.731899, -0.189670),
            ( 0.226409,  0.731012,  0.042579),
            (-0.011595,  0.034333,  0.977261)),
        8: (( 0.422823,  0.781057, -0.203881),
            ( 0.245752,  0.709602,  0.044646),
            (-0.011843,  0.037423,  0.974421)),
        9: (( 0.392952,  0.823610, -0.216562),
            ( 0.263559,  0.690210,  0.046232),
            (-0.011910,  0.040281,  0.971630)),
        10: (( 0.367322,  0.860646, -0.227968),
             ( 0.280085,  0.672501,  0.047413),
             (-0.011820,  0.042940,  0.968881)),
    },
}


# The anomalous severities the gates sweep. 1.0 is dichromacy, not anomalous, so
# it is not listed; `check` reads it under both models, `simulate` and
# `simulate_anomalous(..., 1.0)`.
ANOMALOUS_SEVERITIES = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


def simulate_anomalous(rgb: Sequence[float], kind: str,
                       severity: float) -> tuple[float, float, float]:
    """Linear-light RGB as an anomalous trichromat of this severity sees it.

    `kind` is `"protan"` or `"deutan"`. `severity` runs 0.0 (normal vision) to
    1.0 (dichromacy) and is read at the nearest tenth, which is where Machado,
    Oliveira & Fernandes publish the table. No interpolation between two
    published matrices, because that is a modelling claim the paper does not
    make and this file would then be asserting.

    `simulate` is the dichromacy model `check` reports as severity 1.0; this
    function at 1.0 is the second one, reported as "1.0, Machado". Below 1.0
    is anomalous trichromacy.

    Args:
        rgb: Linear-light `(r, g, b)`, each channel in 0..1.
        kind: `"protan"` or `"deutan"`.
        severity: 0.0 (normal vision) to 1.0 (dichromacy), read at the
            nearest tenth.

    Returns:
        Linear-light `(r, g, b)` as that viewer sees it.
    """
    if kind not in MACHADO:
        raise ValueError(f"severity is modelled for protan and deutan only, "
                         f"not {kind!r} - see the note above MACHADO")
    if not 0.0 <= severity <= 1.0:
        raise ValueError(f"severity runs 0.0 to 1.0, got {severity!r}")
    # Half up. `round` is half-to-even and read 0.05, 0.25, 0.45, 0.65 and 0.85
    # a tenth low.
    tenths = math.floor(severity * 10 + 0.5)
    if tenths == 0:
        r, g, b = (max(0.0, min(1.0, c)) for c in rgb)
        return r, g, b
    m = MACHADO[kind][tenths]
    r, g, b = (max(0.0, min(1.0, sum(m[i][j] * rgb[j] for j in range(3))))
               for i in range(3))
    return r, g, b


def delta_e(rgb_a: Sequence[float], rgb_b: Sequence[float]) -> float:
    """CAM02-UCS colour difference between two linear-light colours.

    Euclidean distance in CAM02-UCS, which is the space's intended use: Luo,
    Cui & Li (2006) fitted it so that this distance predicts perceived
    difference, so the number carries a unit somebody measured. `CVD_TARGET`
    and `NORMAL_FLOOR` are quoted in it.

    Not a CIELAB dE*ab and not a CIEDE2000. Over the gamut this file gates as
    series slots, one CAM02-UCS unit is a median 1.99 CIELAB dE*ab, but the
    ratio runs 1.72-2.24 across the interquartile range, so the two are not
    interconvertible at a fixed rate and a threshold quoted in one does not
    transfer to the other.

    Before 0.8.0 this returned OKLab distance x100. See the CIECAM02 section
    above for why that number could not support a threshold.

    Args:
        rgb_a: Linear-light `(r, g, b)`.
        rgb_b: The colour to measure it against.

    Returns:
        CAM02-UCS euclidean distance.
    """
    a, b = linear_to_cam02ucs(rgb_a), linear_to_cam02ucs(rgb_b)
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def oklab_distance(rgb_a: Sequence[float], rgb_b: Sequence[float]) -> float:
    """OKLab distance between two linear-light colours, x100.

    What `delta_e` measured before 0.8.0, kept because the lightness rows still
    reason in OKLab and because a caller comparing against a number this project
    published earlier needs the old scale to do it.

    It is not a colour difference in any calibrated sense: OKLab was fitted for
    hue uniformity, not for discrimination, so distances in it have no published
    referent. Gate on `delta_e`.

    Args:
        rgb_a: Linear-light `(r, g, b)`.
        rgb_b: The colour to measure it against.

    Returns:
        OKLab euclidean distance, x100.
    """
    a, b = linear_to_oklab(rgb_a), linear_to_oklab(rgb_b)
    return 100 * math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


# --- colormap kind ----------------------------------------------------------

CMAP_SAMPLES = 256          # points `check_figure` samples a colormap at
CMAP_QUALITATIVE_N = 40     # fewer entries than this is a category list, not a ramp
CMAP_SPAN_MIN = 0.02        # OKLab lightness span below which a ramp is flat, ~2.4 L*
CMAP_BACKTRAVEL_MAX = 0.02  # backward lightness travel, as a fraction of the span
# A ramp is cyclic when its two ends are the same colour. 1.0 CAM02-UCS is about
# 2 CIELAB over the slot gamut (see the bridge at `CVD_TARGET`): twice the
# theoretical 2-degree JND Stone et al. give, a third of their practical
# ND(50,2) of 6. It is not a JND.
#
# Measured over the 18 maps in matplotlib's registry that reach this branch:
# twilight wraps at 0.000 and twilight_shifted at 0.376, and the nearest
# diverging map, BrBG, wraps at 27.963. Any value between 0.4 and 27 sorts the
# registry the same way, so the number is a placement, not a fit.
CMAP_WRAP_DE_MAX = 1.0
# The most OKLab chroma a colour may have and still be the neutral centre of a
# diverging map cut to unequal arms. Placed in a gap measured on matplotlib
# 3.11.1: its named diverging maps peak at 0.082 (Spectral, RdYlGn), and the
# whole maps that turn once away from the middle, which are not diverging, start
# at 0.141 (ocean), then jet, cool and spring at 0.215 to 0.281.
CMAP_CENTER_CHROMA_MAX = 0.10

# Uppercase numbers here that are not thresholds, and the reason each is not.
# `check_figure.load_config` reads this through the sibling import and refuses a
# configuration file that names one; this module reads no TOML itself, because
# `tomllib` arrived in 3.11 and CI holds this file to 3.8. Its own copy rather
# than a list in `check_figure`, because these files are vendored one at a time
# and a contract between two of them cannot live in an import either may lack.
NOT_CONFIGURABLE = {
    "CMAP_SAMPLES":
        "the sample count a colormap is read at, not a boundary any verdict "
        "falls on",
}


def _back_travel(ls: Sequence[float]) -> float:
    steps = [b - a for a, b in zip(ls, ls[1:])]
    if not steps:
        return 0.0
    span = max(ls) - min(ls)
    if span <= 0:
        return 0.0
    # Direction is net travel, not a majority vote over the steps. A vote counts
    # plateau steps against ascending, and 8-bit sRGB rounding makes plateaus the
    # majority whenever the lightness span is narrow relative to the sample count:
    # viridis windowed to t in [0.00, 0.38], the window the style guide asks for,
    # is 158 plateaus out of 255 steps. Voting reads that ramp as descending and
    # scores every genuine rise as back travel, 1.00 against a 0.02 threshold.
    sign = 1 if ls[-1] >= ls[0] else -1
    return sum(abs(s) for s in steps if s * sign < 0) / span


def cmap_back_travel(samples: Sequence[str]) -> float:
    """How much of a ramp's lightness runs backwards, as a fraction of its span.

    0.0 is monotone. `CMAP_BACKTRAVEL_MAX = 0.02` is where a ramp stops
    counting as ordered, because lightness that reverses makes two different
    values render at the same lightness.

    Args:
        samples: Hex strings sampled along the ramp, in ramp order.

    Returns:
        Backward lightness travel as a fraction of the ramp's span. 0.0 is
        monotone.
    """
    return _back_travel([linear_to_oklab(hex_to_linear(h))[0] for h in samples])


def cmap_kind(samples: Sequence[str]) -> str:
    """Classify hex samples as `qualitative`, `sequential`, `diverging`,
    `cyclic` or `misc`.

    `misc` is the failure: the lightness span is flat, or the lightness turns
    more than once, or it turns once away from the middle at a saturated
    colour. A colormap in that state encodes nothing the reader can order.

    A diverging map cut to unequal arms (`RdBu` from 0.3 to 1.0) turns away
    from the middle at its neutral centre, and is read as diverging.

    Fewer than `CMAP_QUALITATIVE_N = 40` samples is read as a set of category
    colours rather than a ramp, and gated on separation instead.

    Args:
        samples: Hex strings sampled along the colormap, in order.

    Returns:
        One of `"qualitative"`, `"sequential"`, `"diverging"`, `"cyclic"` or
        `"misc"`.
    """
    return _kind([hex_to_linear(h) for h in samples])


def _kind(linear: Sequence[tuple[float, float, float]]) -> str:
    """`cmap_kind` on linear-light samples."""
    if len(linear) < CMAP_QUALITATIVE_N:
        return "qualitative"

    labs = [linear_to_oklab(rgb) for rgb in linear]
    ls = [lab[0] for lab in labs]

    if max(ls) - min(ls) < CMAP_SPAN_MIN:
        return "misc"

    if _back_travel(ls) < CMAP_BACKTRAVEL_MAX:
        return "sequential"

    # The middle sample first, then the lightest and the darkest: a diverging
    # map cut to unequal arms turns there instead.
    turns = [len(ls) // 2]
    turns += [i for i in (ls.index(max(ls)), ls.index(min(ls)))
              if math.hypot(labs[i][1], labs[i][2]) < CMAP_CENTER_CHROMA_MAX]
    if any(_back_travel(ls[:i + 1]) < CMAP_BACKTRAVEL_MAX
           and _back_travel(ls[i:]) < CMAP_BACKTRAVEL_MAX for i in turns):
        wrap = delta_e(linear[0], linear[-1])
        return "cyclic" if wrap < CMAP_WRAP_DE_MAX else "diverging"

    return "misc"


def _lightness_rgb(rgb: tuple[float, float, float]) -> float:
    return linear_to_oklab(tuple(_srgb_to_linear(float(c)) for c in rgb))[0]


def cmap_back_travel_rgb(samples: Sequence[tuple[float, float, float]]) -> float:
    """`cmap_back_travel` on float sRGB, without the 8-bit round trip.

    The hex API rounds every channel to 1/255 before lightness is computed. On
    a smooth ramp those roundings are oscillations of about 0.001 OKLab that
    accumulate into the measure: `winter` reads 0.0343 through hex against
    0.0139 in float, which straddles the 0.02 floor and made a sequential map
    classify `misc`. Maps that genuinely reverse are unaffected, because their
    reversals are orders of magnitude larger than the rounding.

    Args:
        samples: `(r, g, b)` floats in 0..1, in ramp order.

    Returns:
        Backward lightness travel as a fraction of the ramp's span.
    """
    return _back_travel([_lightness_rgb(s) for s in samples])


def cmap_kind_rgb(samples: Sequence[tuple[float, float, float]]) -> str:
    """`cmap_kind` on float sRGB. See `cmap_back_travel_rgb` for why."""
    return _kind([(_srgb_to_linear(float(r)), _srgb_to_linear(float(g)),
                   _srgb_to_linear(float(b))) for r, g, b in samples])


# --- gates ------------------------------------------------------------------

# OKLab coordinates, not distances: where in the space a series hue should sit.
# These make no calibration claim and did not move when the metric did.
L_MIN, L_MAX = 0.43, 0.77
CHROMA_MIN = 0.10

# --- separation floors, in CAM02-UCS -----------------------------------------
#
# Both derive from one published measurement and one conversion measured here,
# and neither is a rescaling of the OKLab number it replaced. It could not be:
# the ratio between the two spaces runs 1.16 to 2.02 depending on the pair, so
# converting the old floors would have moved every verdict by an unknown amount
# in an unknown direction. They are re-derived from the anchor instead.
#
# The anchor is Stone, Szafir & Setlur (2014), who measured the colour
# difference half of observers notice as a function of target size, C + K/s with
# s the visual angle in degrees, fitted from 0.333 to 6 degrees, one fit per
# axis of L*, a* and b*. At 0.333 degrees, the smallest size their fit covers
# and the closest thing in the literature to a hairline, the mean of the three
# fits in their Table 3 is 10.4 CIELAB.
#
# Their number is in CIELAB and the gate measures in CAM02-UCS, so it needs a
# bridge, and the bridge is population-dependent: one CAM02-UCS unit is a median
# 1.99 CIELAB over the gamut this file accepts as series slots and 1.85 over the
# whole sRGB cube, which moves the floors by 7.6%. The slot gamut is the right
# one and not by preference - the lightness band and the chroma floor reject
# everything else before the separation rows are reached, so the cube contains
# pairs this gate cannot be handed. `tests/test_palette.py` measures over the
# slot gamut for that reason and says so.
#
# The multiples are the one judgement here, and they are a judgement rather than
# a measurement. 10.4 CIELAB is where half of observers NOTICE A DIFFERENCE. A
# figure asks for more than that: the reader is not detecting that two marks
# differ side by side, they are identifying which series a mark belongs to,
# across a page, from memory of a legend, at whatever size it was printed. 2x
# for a simulated view and 4x in full colour is where this project puts that
# margin. The style guide described the pre-0.8.0 floors as landing at the same
# multiples, but it computed them through a CIELAB ratio measured over the whole
# cube against a metric that had no calibration, so that agreement is a
# coincidence and is not evidence for these numbers.
#
# The six shipped slots clear both floors on all 15 pairs. The published set's
# other 13 include black or yellow, which the lightness and chroma rows reject;
# one misses `NORMAL_FLOOR`, orange #E69F00 against yellow #F0E442 at 20.75. Stone et al.'s per-axis model fails
# two more; the style guide gives the numbers.
#
# `--ordinal` does not use these. Adjacent steps of a ramp are compared for
# lightness order, not for identification.
CVD_TARGET = 10.5         # 2x Stone et al.; below this, secondary encoding is mandatory
NORMAL_FLOOR = 21.0       # 4x Stone et al.; hard floor, no secondary encoding excuses it
CONTRAST_MIN = 3.0        # for marks; text on a fill needs 4.5 (3.0 if large)

# The three ordinal rows. `--ordinal` swaps the categorical gates for these.
#
# `ORDINAL_DL_MIN` is an OKLab lightness gap, and OKLab has no published unit.
# Along ten sequential maps one OKLab L is a median 118 CIELAB L* (p5 94, p95
# 130), so the floor is about 7.1 L*. Stone et al.'s lightness fit (their Table
# 3: C 5.079, K 0.751) puts ND(50) at 7.33 L* for a 0.333-degree target and
# 5.45 at two degrees. Adjacent steps clear the half-of-observers line on a
# two-degree patch and sit just under it on a hairline.
ORDINAL_DL_MIN = 0.06     # OKLab lightness between adjacent steps
ORDINAL_LIGHT_END_CONTRAST_MIN = 2.0   # lightest step against the surface
ORDINAL_STEP_RATIO_MAX = 2.0           # largest lightness step / smallest


def _separation_numbers(lin_a: Sequence[float], lin_b: Sequence[float]
                        ) -> tuple[float, str, str, float, float]:
    """`(cvd, kind, severity, tritan, normal)` for one pair of linear RGBs.

    `cvd` is the smallest dE over protan and deutan, each swept over severity
    and read at dichromacy under both models; `kind` and `severity` say where
    it was found, protan first on a tie. `check` gates the rows on these, and
    `check_figure` reads them per pair through `pair_separation`."""
    va = _cvd_views(tuple(lin_a), ANOMALOUS_SEVERITIES)
    vb = _cvd_views(tuple(lin_b), ANOMALOUS_SEVERITIES)
    worst, kind_at, at_at = float("inf"), "", ""
    for kind in ("protan", "deutan"):
        d, at = min((_ucs_distance(a, b), at)
                    for (a, at), (b, _) in zip(va[kind], vb[kind]))
        if d < worst:
            worst, kind_at, at_at = d, kind, at
    return (worst, kind_at, at_at, _ucs_distance(va["tritan"], vb["tritan"]),
            _ucs_distance(va["normal"], vb["normal"]))


def _ucs_distance(a: Sequence[float], b: Sequence[float]) -> float:
    """`delta_e` on two colours already in CAM02-UCS."""
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


@functools.lru_cache(maxsize=4096)
def _cvd_views(lin: tuple[float, ...],
               severities: tuple[float, ...]) -> dict[str, Sequence]:
    """One colour in CAM02-UCS as each simulated viewer sees it, so a colour
    in many pairs is simulated once. `delta_e` between two views is the
    distance between them. `severities` is `ANOMALOUS_SEVERITIES`, passed so
    the cache cannot outlive a change to it."""
    out: dict[str, Sequence] = {
        "tritan": linear_to_cam02ucs(simulate(lin, "tritan")),
        "normal": linear_to_cam02ucs(lin)}
    for kind in ("protan", "deutan"):
        views = [(simulate(lin, kind), "1.0")]
        views += [(simulate_anomalous(lin, kind, s), f"{s:.1f}")
                  for s in severities]
        views.append((simulate_anomalous(lin, kind, 1.0), "1.0, Machado"))
        out[kind] = [(linear_to_cam02ucs(v), at) for v, at in views]
    return out


def pair_separation(color_a: str, color_b: str) -> dict[str, float | str]:
    """The numbers behind `check`'s two separation rows, for one pair.

    Args:
        color_a: A hex string.
        color_b: A hex string.

    Returns:
        `{"cvd", "cvd_kind", "cvd_severity", "tritan", "normal"}`. `cvd` is
        the CAM02-UCS dE the CVD row gates against `CVD_TARGET`, at the
        deficiency and severity named; `normal` is the dE the normal-vision
        row gates against `NORMAL_FLOOR`; `tritan` is reported, not gated.
    """
    cvd, kind, at, tritan, normal = _separation_numbers(
        hex_to_linear(color_a), hex_to_linear(color_b))
    return {"cvd": cvd, "cvd_kind": kind, "cvd_severity": at,
            "tritan": tritan, "normal": normal}


def _shown(x: float, limit: float, places: int = 1) -> str:
    """`x` rounded for print, and down where rounding up would print a value
    under `limit` as `limit`."""
    s = f"{x:.{places}f}"
    if x < limit <= float(s):
        s = f"{math.floor(x * 10 ** places) / 10 ** places:.{places}f}"
    return s


def _cvd_detail(a: str, b: str, d: float, kind: str, at: str,
                tritan: float, fix: bool = True) -> str:
    """The CVD row's detail. `check_figure` passes `fix=False` and writes its
    own [FIX]."""
    return (f"worst {a} vs {b} dE {_shown(d, CVD_TARGET)} ({kind} at severity {at}) - "
            f"tritan {tritan:.1f}"
            + ("" if d >= CVD_TARGET or not fix
               else "  [FIX] move one of the pair. A direct label, a gap or a "
                    "texture also separates them, but this row reads hex codes "
                    "and cannot see one"))


def _normal_detail(a: str, b: str, d: float) -> str:
    """The normal-vision row's detail."""
    return (f"worst {a} vs {b} dE {_shown(d, NORMAL_FLOOR)}"
            + ("" if d >= NORMAL_FLOOR else
               "  [FIX] move one of the pair further away in lightness "
               "or hue"
               f"  [WHY] below {NORMAL_FLOOR}, hard to tell apart in "
               "full color"))


def check(colors: Sequence[str], surface: str = "#ffffff",
          all_pairs: bool = False, ordinal: bool = False,
          ink: Collection[str] = frozenset(),
          ) -> tuple[bool, list[tuple[str, bool | str, str]]]:
    """Gate a palette. Returns `(ok, rows)`.

    `check_figure.audit` returns the same shape.

    `rows` are `(name, status, detail)`, one per gate. `status` is True,
    False, or the string "warn" for the advisory contrast row, and only a
    hard False sets `ok` to False.

    `colors` are hex strings. `surface` is the page they are drawn on and sets
    what the contrast row measures against. `all_pairs` gates every pair rather
    than adjacent ones, which is what a scatter needs and a line chart does
    not. `ordinal` swaps the categorical separation rows for the ramp rows:
    monotone lightness, even steps, a light end that still holds contrast.
    `ink` names colours to treat as furniture rather than data.

    Args:
        colors: Hex strings, the palette to gate.
        surface: The page colour they are drawn on.
        all_pairs: Gate every pair rather than adjacent ones.
        ordinal: Swap the categorical rows for the ramp rows.
        ink: Colours to treat as furniture rather than data.

    Returns:
        `(ok, rows)`. `rows` are `(name, status, detail)`, one per gate;
        `status` is True, False or "warn", and `ok` is False only when a
        row is a hard False.

    Raises:
        ValueError: `colors` is empty.
    """
    if len(colors) == 0:
        raise ValueError("no colors to check")
    lin = [hex_to_linear(c) for c in colors]
    lab = [linear_to_oklab(v) for v in lin]
    rows: list[tuple[str, bool | str, str]] = []
    ok = True

    if ordinal:
        ls = [v[0] for v in lab]
        mono = all(x > y for x, y in zip(ls, ls[1:])) or all(x < y for x, y in zip(ls, ls[1:]))
        rows.append(("Lightness monotone", mono, "steps read light->dark" if mono
                     else "steps are not monotone in lightness  [FIX] order the "
                     "steps by lightness, or pick a ramp whose lightness runs "
                     "one way"))
        gaps = [abs(x - y) for x, y in zip(ls, ls[1:])]
        gap_ok = all(g >= ORDINAL_DL_MIN for g in gaps)
        rows.append(("Adjacent dL", gap_ok,
                     (f"min gap {_shown(min(gaps), ORDINAL_DL_MIN, 3)} (floor {ORDINAL_DL_MIN})"
                      + ("" if gap_ok else "  [FIX] spread the steps further "
                         "apart in lightness, or use fewer steps"))
                     if gaps else "single step"))
        light_end = max(colors, key=lambda c: linear_to_oklab(hex_to_linear(c))[0])
        cr = contrast(light_end, surface)
        end_ok = cr >= ORDINAL_LIGHT_END_CONTRAST_MIN
        rows.append(("Light-end contrast", end_ok,
                     f"{light_end} at "
                     f"{_shown(cr, ORDINAL_LIGHT_END_CONTRAST_MIN, 2)}:1 "
                     "vs surface"
                     + ("" if end_ok else "  [FIX] darken the lightest step to "
                        f"{ORDINAL_LIGHT_END_CONTRAST_MIN}:1 against the "
                        "surface")))
        # Step uniformity replaced an earlier "Single hue" gate (hue spread <= 20
        # degrees). That gate was a proxy for the property actually wanted, and it
        # rejected perceptually uniform multi-hue ramps such as viridis while
        # accepting a single-hue ramp with wildly uneven steps. What makes a ramp
        # readable is monotone lightness in even increments, which the three rows
        # above plus this one measure directly. The rainbow failure mode the old
        # gate was aimed at (jet) is caught by "Lightness monotone".
        ratio = max(gaps) / min(gaps) if gaps and min(gaps) > 0 else float("inf")
        even = not gaps or ratio <= ORDINAL_STEP_RATIO_MAX
        # Up where it fails, so a ratio over the maximum never prints as it.
        shown = ratio if even or math.isinf(ratio) else math.ceil(ratio * 100) / 100
        rows.append(("Step uniformity", even,
                     (f"largest/smallest dL {shown:.2f}"
                      + ("" if even else "  [FIX] space the steps evenly in "
                         "lightness"))
                     if gaps else "single step"))
        return all(r[1] for r in rows), rows

    # Hex is case-insensitive and its `#` optional, as `hex_to_linear` reads
    # it, so `#52514E`, `#52514e` and `52514e` are one ink.
    def key(c: str) -> str:
        return c.strip().lower().lstrip("#")
    ink_set = {key(c) for c in ink}
    band = [c for c, v in zip(colors, lab)
            if key(c) not in ink_set and not (L_MIN <= v[0] <= L_MAX)]
    n_exempt_band = sum(1 for c in colors if key(c) in ink_set and
                        not (L_MIN <= linear_to_oklab(hex_to_linear(c))[0] <= L_MAX))
    rows.append(("Lightness band", not band,
                 f"all {len(colors)} inside L {L_MIN}-{L_MAX}" if not band
                 else f"outside: {band}"
                 + (f" ({n_exempt_band} ink tokens exempted)" if n_exempt_band else "")
                 + ("" if not band else f"  [FIX] lighten or darken each into "
                    f"L {L_MIN}-{L_MAX}, or pass it as ink= if it is text or "
                    "rules")))

    chroma = [c for c, v in zip(colors, lab)
              if key(c) not in ink_set and math.hypot(v[1], v[2]) < CHROMA_MIN]
    n_exempt_chroma = sum(1 for c in colors if key(c) in ink_set and
                          math.hypot(*linear_to_oklab(hex_to_linear(c))[1:]) < CHROMA_MIN)
    rows.append(("Chroma floor", not chroma,
                 f"all {len(colors)} >= {CHROMA_MIN}" if not chroma
                 else f"too gray: {chroma}"
                 + (f" ({n_exempt_chroma} ink tokens exempted)" if n_exempt_chroma else "")
                 + ("" if not chroma else f"  [FIX] raise each to chroma "
                    f"{CHROMA_MIN}, or pass it as ink= if it is meant to be "
                    "neutral")))

    pairs = (list(itertools.combinations(range(len(colors)), 2)) if all_pairs
             else [(i, i + 1) for i in range(len(colors) - 1)])
    label = "all-pairs" if all_pairs else "adjacent"

    # Gate on protanopia and deuteranopia (~8% of males between them). Tritan is
    # reported but not gated: a gate at CVD_TARGET fails Okabe-Ito's own orange
    # against reddish purple, and no other floor has been measured.
    #
    # Swept over severity, not read at the endpoint: dichromacy is not the worst
    # case. Dichromacy is read under both models, Vienot's and Machado's own
    # severity 1.0, so the sweep has one model from end to end and the worst
    # case covers the disagreement between the two. MACHADO's comment has the
    # measurement.
    numbers = {(i, j): _separation_numbers(lin[i], lin[j]) for i, j in pairs}
    worst_cvd, worst_cvd_at = float("inf"), None
    for (i, j), (d, kind, at, _, _) in numbers.items():
        if d < worst_cvd:
            worst_cvd, worst_cvd_at = d, (colors[i], colors[j], kind, at)
    worst_tri = min((n[3] for n in numbers.values()), default=float("nan"))
    if worst_cvd_at:
        a, b, kind, at = worst_cvd_at
        rows.append((f"CVD separation ({label})", worst_cvd >= CVD_TARGET,
                     _cvd_detail(a, b, worst_cvd, kind, at, worst_tri)))

    worst_n, worst_n_at = float("inf"), None
    for (i, j), n in numbers.items():
        if n[4] < worst_n:
            worst_n, worst_n_at = n[4], (colors[i], colors[j])
    if worst_n_at:
        a, b = worst_n_at
        rows.append((f"Normal-vision floor ({label})", worst_n >= NORMAL_FLOOR,
                     _normal_detail(a, b, worst_n)))

    # Advisory, not a gate: a sub-3:1 hue is legal, it just obligates a visible
    # direct label. Reporting it as FAIL while the run still passes reads as a
    # contradiction, so it carries its own status.
    low = [(c, float(_shown(contrast(c, surface), CONTRAST_MIN, 2)))
           for c in colors if contrast(c, surface) < CONTRAST_MIN]
    rows.append(("Contrast vs surface", "warn" if low else True,
                 f"all >= {CONTRAST_MIN}:1" if not low
                 else f"under {CONTRAST_MIN}:1: {low}  [FIX] give each a "
                 "visible direct label. This row reads hex codes, so it "
                 "warns either way"))

    ok = all(r[1] is True for r in rows if r[1] != "warn")
    return ok, rows


# The one wire format both checkers emit, and the same string
# `check_figure.AUDIT_SCHEMA` carries. Written out rather than imported: this file
# is vendored on its own and must import nothing outside the standard library, so
# a shared constant would be a dependency the vendoring claim does not allow.
# `tests/test_palette.py::test_the_two_checkers_agree_on_the_schema` is what keeps
# the two copies equal.
AUDIT_SCHEMA = "figure-gate/audit/1"

# `status` is True, False or "warn" in the tuples, and a JSON consumer should not
# have to know that a bool and a string share a field.
_STATUS_JSON = {True: "pass", False: "fail", "warn": "warn"}


def check_json(colors: Sequence[str], surface: str = "#ffffff",
               all_pairs: bool = False, ordinal: bool = False,
               ink: Collection[str] = frozenset()) -> str:
    """`check()`, as a JSON document. Returns the text, and prints nothing.

    What `--json` prints, and what to call from a build that has to decide
    something rather than show someone a table. The arguments are `check`'s, and
    the verdict is the object `check` computed: this function serialises, it does
    not re-gate.

    The document carries the inputs as well as the rows. A palette verdict is a
    verdict about a palette *on a surface*, gated as categorical or as a ramp,
    and one that records only `ok` cannot be read a month later: the same eight
    hexes pass on white and fail on a tinted page, and both answers are true.

    `status` is `"pass"`, `"fail"` or `"warn"`, not the tuple API's
    `True`/`False`/`"warn"`, and `schema` is the one
    `check_figure.audit_json` emits, so a CI step collecting both reads `ok` and
    `rows` out of either without asking which checker wrote it.

    Args:
        colors: Hex strings, the palette to gate.
        surface: The page colour they are drawn on.
        all_pairs: Gate every pair rather than adjacent ones.
        ordinal: Swap the categorical rows for the ramp rows.
        ink: Colours to treat as furniture rather than data.

    Returns:
        A JSON object as text, with `schema`, `tool`, `ok`, `inputs` and `rows`.
    """
    import json

    ok, rows = check(colors, surface, all_pairs, ordinal, ink)
    return json.dumps({
        "schema": AUDIT_SCHEMA,
        "tool": "check_palette",
        "ok": ok,
        "inputs": {
            "colors": list(colors),
            "surface": surface,
            "pairs": "all" if all_pairs else "adjacent",
            "ordinal": ordinal,
            # Sorted, not insertion-ordered: `ink` is a set in the signature, so
            # the order a caller happened to pass is not information, and an
            # unsorted dump makes two identical runs produce two different files.
            "ink": sorted(ink),
        },
        "rows": [{"name": name, "status": _STATUS_JSON[status],
                  "detail": detail} for name, status, detail in rows],
    }, indent=2)


def main() -> None:
    ap = argparse.ArgumentParser(description="Validate a figure palette.")
    ap.add_argument("colors", help="comma-separated hex colors")
    # White, because that is what `figure.mplstyle` renders and what the page
    # under it is. An earlier default of #fcfcfb described a surface no figure
    # in this project ever had, so every contrast number in the guide was
    # computed against a background that did not exist. Override it when the
    # document's page really is tinted.
    ap.add_argument("--surface", default="#ffffff", help="background the marks sit on")
    ap.add_argument("--pairs", choices=["adjacent", "all"], default="adjacent")
    ap.add_argument("--ordinal", action="store_true", help="ordered one-hue ramp")
    ap.add_argument(
        "--ink", default="",
        help="comma-separated ink/neutral hexes (exempt from chroma and lightness rules)")
    # Exit code unchanged: a build that already branches on `$?` keeps working,
    # and a build that wants the rows gets them on stdout instead of a table
    # nobody should be parsing. The table is for a person; this is for a machine,
    # and printing both would make stdout neither.
    ap.add_argument("--json", action="store_true",
                    help="print the verdict as JSON instead of a table")
    a = ap.parse_args()

    colors = [c.strip() for c in a.colors.split(",") if c.strip()]
    if not colors:
        ap.error("no colors given")
    ink_set = frozenset(c.strip() for c in a.ink.split(",") if c.strip())

    if a.json:
        import json

        # One gating run, and the exit code read back out of the document that
        # gets printed. Calling `check` a second time for the bool would make the
        # code and the document two answers that are only usually the same.
        document = check_json(colors, a.surface, a.pairs == "all", a.ordinal,
                              ink_set)
        print(document)
        raise SystemExit(0 if json.loads(document)["ok"] else 1)

    ok, rows = check(colors, a.surface, a.pairs == "all", a.ordinal, ink_set)

    kind = "ordinal ramp" if a.ordinal else "categorical"
    print(f"\nPalette ({kind}, surface {a.surface}): {len(colors)} slots")
    warned = False
    width = max(len(name) for name, _, _ in rows)
    for name, status, detail in rows:
        tag = "WARN" if status == "warn" else ("PASS" if status else "FAIL")
        warned = warned or status == "warn"
        print(f"  [{tag}] {name:<{width}} {detail}")
    verdict = VERDICT_PASS if ok else VERDICT_FAIL
    if ok and warned:
        verdict += VERDICT_ADVISORIES
    print(f"\n  -> {verdict}\n")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()

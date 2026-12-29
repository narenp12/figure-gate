---
title: "Gallery"
description: "Twenty-four audited figures covering the forms that are hard to check, and the defects that writing them found."
---

# Gallery

`python examples/gallery.py` builds these twenty-four figures and audits each
one.
The script exits non-zero if any figure fails, so they are regression tests with
pictures attached rather than decoration.

They exist because `demo.py`, one panel and three curves, is easy for a gate to
pass, so passing it says little about the gate.
These are the compositions where a check has somewhere to hide. Writing them
exposed defects of two kinds: in the checks themselves, and in figures no check
flagged. Both are listed at the end of this page, except the six rows the
callout and secondary-axis figures exposed, which
[the 0.9.0 changelog](changelog.md) lists.

Every alt text here is the string the figure itself carries, passed to
`describe(fig, ...)` before the audit runs, so the alt-text gate reads it.

---

## Shared scales

<figure markdown="span">
  ![Validation loss against training epoch on four datasets, SGD against Adam. Adam falls faster on all four and reaches a lower floor on CIFAR-10 and SVHN; on CIFAR-100 and Tiny-ImageNet the two converge to the same floor and only the speed differs.](images/gallery-small-multiples.png){ width=2160 height=1500 }
  <figcaption>Four panels on one scale, panel letters, per-panel color. The axis-redundancy gate exists for this shape: tick labels and axis titles repeated down a shared column are ink spent saying nothing.</figcaption>
</figure>

## A filled field

<figure markdown="span">
  ![Rosenbrock function on a log scale as a filled viridis field with isolines, and a 6000-step gradient descent path from (-1.75, 2.15). The path drops into the curved valley within two steps and then crawls along it, ending at (0.93, 0.86), still short of the optimum at (1, 1).](images/gallery-field.png){ loading=lazy width=1920 height=1320 }
  <figcaption>A field, isolines, and a colorbar in one panel. This figure broke four checks on its own, more than any other in the set.</figcaption>
</figure>

## No axes at all

<figure markdown="span">
  ![A four-stage active learning loop: a candidate pool feeds a surrogate model, an acquisition function ranks its predictions, and the top candidates go to the wet lab. Measured labels return from the wet lab to retrain the surrogate.](images/gallery-schematic.png){ loading=lazy width=2160 height=780 }
  <figcaption>Boxes and arrows with <code>ax.axis("off")</code>. A figure with no data and no visible tick labels is the case most gates were not written against.</figcaption>
</figure>

## Three statistical forms

<figure markdown="span">
  ![Three panels. (a) Binding fraction for 14 controls and 14 treated samples, every point shown: the treated group is bimodal, which a box plot would hide. (b) Twelve paired before-and-after measurements as a slope graph: all twelve rise. (c) A reliability diagram, 200 cases per bin with 95% intervals: observed frequency is below the predicted probability in every bin, so the model over-predicts.](images/gallery-forms.png){ loading=lazy width=2280 height=870 }
  <figcaption>The three forms <a href="choosing-a-form/">choosing a form</a> argues for. Panel (a) is the case no script can decide: a box plot here clears every mechanical gate and still hides both the n of 14 and the bimodality, which are the finding.</figcaption>
</figure>

## Log-log, with a slope triangle

<figure markdown="span">
  ![Maximum global error against step size for forward Euler, Heun and RK4 on log-log axes, over step sizes from 1e-3.2 to 1e-0.6. Each method is a straight line of slope 1, 2 and 4 respectively; a slope triangle marks slope 2 for reference. RK4 flattens at the smallest step sizes, where double-precision round-off dominates truncation.](images/gallery-convergence.png){ loading=lazy width=1620 height=1260 }
  <figcaption>RK4's flat left end is deliberate: a convergence plot that descends forever is a plot of the model, not of the computation. The direct labels sit at the left end, where a log-log fan separates the curves by three decades.</figcaption>
</figure>

## Density as the finding

<figure markdown="span">
  ![Orbit diagram of the logistic map for r from 2.5 to 4. A single fixed point splits at r = 3, doubles repeatedly at an accelerating rate, and dissolves into a dense chaotic band at r about 3.57, with windows of periodic behaviour inside it; the widest is a period-3 window near r = 3.83.](images/gallery-orbit.png){ loading=lazy width=2040 height=1200 }
  <figcaption>One mark, one opacity, one hue. 168,000 points that are a single object seen at density, not a series, which is why the ink-coverage row is advisory rather than a failure.</figcaption>
</figure>

## Three encodings

<figure markdown="span">
  ![Three complex-plane images, each on a colormap matched to what it encodes, and each with the key that kind of encoding takes. (a) Mandelbrot escape time in viridis, a sequential ramp, read against a colorbar running 0 to 60 iterations; the set's interior is a neutral keyed separately as 'did not escape', because that is a separate class and not a small value. (b) Newton basins for z^3 - 1 in three separated hues with a legend naming the three roots, because a basin is a category, nothing orders them, and a colorbar would be a ruler along nothing. (c) The phase of (z^2 - 1)/(z^2 + i/2) in twilight, a cyclic map, on a colorbar ticked at -pi, 0 and pi whose two ends are the same colour because they are the same angle.](images/gallery-encoding.png){ loading=lazy width=2370 height=930 }
  <figcaption>The figure the colormap gate exists for. Escape time is a quantity and takes a sequential ramp; a Newton basin is a category and takes separated hues; a phase is an angle, so its colormap has to close the loop or a false seam appears where it wraps. Each panel takes the key its kind implies: a colorbar is a ruler, so the two continuous panels get one and the categorical panel gets a legend.</figcaption>
</figure>

## A band around each curve

<figure markdown="span">
  ![Mean held-out RMSE against training set size for a Gaussian process and a random forest, each drawn as a line inside a shaded 95% confidence interval for the mean over ten training draws. The random forest is lower at 25 training points; the curves cross at 40 and the Gaussian process is lower from there on, ending at 0.10 against 0.22 at 1600.](images/gallery-uncertainty.png){ loading=lazy width=1380 height=900 }
  <figcaption>The bands are 95% confidence intervals for the mean over ten training draws. A confidence band lies on top of the curve it belongs to, so the label-attribution gate has to tell a band from a rival series. This is also the one figure here audited for a place rather than for its canvas: <code>venue="neurips", placed_frac=0.75</code> measures the type and stroke floors at the 0.90x it prints at.</figcaption>
</figure>

## Counts, and a second unit for them

<figure markdown="span">
  ![Counts of 812 deposited structures by resolution bin, as bars from a zero baseline. The distribution peaks at 268 structures in the 2.0 to 2.4 angstrom bin and falls away on both sides; the right-hand axis relabels the same bars as a share of the 812.](images/gallery-counts.png){ loading=lazy width=1560 height=960 }
  <figcaption>The only bar chart on Cartesian axes in the corpus. Counts from zero is the one comparison <a href="choosing-a-form/">choosing a form</a> sends to a bar rather than to a dot plot. The right-hand axis is a pure relabel of the same bars, which is the case <code>check_dual_axis</code> exists to permit: <code>secondary_yaxis</code> derives its ticks from the left scale, so the two cannot drift apart the way a <code>twinx</code> with hand-set limits silently can.</figcaption>
</figure>

## A signed field

<figure markdown="span">
  ![Observed minus fitted yield across a grid of flow rate against temperature, as a diverging red-blue field centred on zero with solid isolines. The residual is not noise: it alternates in a checkerboard of positive and negative cells across both factors, so the fitted model is missing an interaction term.](images/gallery-residual.png){ loading=lazy width=1680 height=1200 }
  <figcaption>A residual has a meaningful zero and two directions away from it, which is what a diverging scale is for. The isolines are drawn solid on purpose: <code>contour.negative_linestyle</code> defaults to dashed, so a monochrome contour over signed data ships its negative half dashed with nobody having chosen it, and dashing here means unobserved, projected, or a threshold.</figcaption>
</figure>

## Marks, then bins

<figure markdown="span">
  ![Two panels of log activity against log expression on one pair of scales. (a) 110 cells as a scatter, the two genotypes in two hues, with mark area carrying cell mass, keyed at 0.5 and 2.0 nanograms. (b) the same measurement on 40000 cells, where the marks would merge, drawn as a hexbin whose color is the count per bin.](images/gallery-density.png){ loading=lazy width=2160 height=960 }
  <figcaption>Panel (a) varies mark area to carry a third variable. Panel (b) is the answer the overplotting row's own message gives at 40000 points. The shared window is set rather than inherited: limits driven by the large panel's tails squeezed the 110 marks of (a) into a corner until the overplotting row fired at 73%.</figcaption>
</figure>

## A callout that points

<figure markdown="span">
  ![A damped oscillation in millivolts against time in seconds. The amplitude decays from 1.0 at time zero, each swing smaller than the last, and a leader line marks the first trough at about 1.5 seconds, where the signal reaches -0.63.](images/gallery-callout.png){ loading=lazy width=1260 height=840 }
  <figcaption>The leader is the point of the figure. Three rows read one box per string, and on an annotation that box spanned the arrow too, so a one-character callout measured 285 points wide and two labels at opposite corners were reported as overlapping. No corpus figure drew a leader line, which is why three rows could misfire on one for as long as they did.</figcaption>
</figure>

## Two scales for one quantity

<figure markdown="span">
  ![Load in pounds rising linearly with length in inches, from 3 pounds at one inch to 25 pounds at twelve. A second axis across the top carries the same lengths in millimetres, 25 to 305, so the figure can be read in either unit.](images/gallery-secondary-scale.png){ loading=lazy width=1260 height=840 }
  <figcaption>A second axis carrying the same quantity in another unit is not a dual axis: there is still one data scale, and the top axis is a unit conversion of the bottom one. A secondary axis is a child axes and never reaches <code>fig.axes</code>, so ticks the locator placed outside its own view were read as clipped text rather than as ghosts.</figcaption>
</figure>

## A survival curve

<figure markdown="span">
  ![Surviving fraction against months since randomisation, as two Kaplan-Meier staircases over 24 months. Both arms start at 1.0 and step down only at an observed event; the treated arm stays above the control after the first week, and short vertical ticks on each curve mark the times where follow-up ended without an event. Counts under the axis give the number still at risk every 5 months, from 90 in each arm.](images/gallery-survival.png){ loading=lazy width=1380 height=1050 }
  <figcaption>The first staircase in the corpus. <code>ax.step</code> keeps the points it was handed and draws risers between them, so the drawstyle has to be expanded before any geometry is harvested; read raw, the label and banking rows measure the diagonal chord of each riser instead of the two segments drawn.</figcaption>
</figure>

## A spike raster

<figure markdown="span">
  ![Spike times against trial, one row per trial, over 18 trials from -0.5 to 1.0 seconds around stimulus onset. Two vertical rules mark the stimulus window. Spikes are sparse and evenly spread outside it and pile up inside it, so the response is locked to the stimulus rather than to the trial.](images/gallery-raster.png){ loading=lazy width=1380 height=900 }
  <figcaption><code>eventplot</code> draws an <code>EventCollection</code>, which reports one linewidth where every other collection reports a sequence. The line-weight gate called <code>list()</code> on it and raised TypeError, which <code>_rows</code> turns into a hard fail: a legal figure failing on a defect in the checker.</figcaption>
</figure>

## A direction, on the projection it belongs on

<figure markdown="span">
  ![Counts of wind direction in 16 bins of 22.5 degrees, drawn as bars from the centre on a compass rose reading up to 80 per bin. The distribution is bimodal: a dominant lobe covering northeast through east, and a smaller one from the south-southwest, with almost nothing from the north, the northwest or the southeast.](images/gallery-rose.png){ loading=lazy width=1140 height=1140 }
  <figcaption>The first polar axes here, and the readability gate carries a clause written for one: a polar radial label sits on the data by construction, so it is set aside rather than reported at 2.0:1. That clause was argued from eight figures, none of which were in this corpus.</figcaption>
</figure>

## Predicted against observed

<figure markdown="span">
  ![Predicted against observed solubility for 84 compounds, both axes from 0 to 10 milligrams per millilitre, with a 1:1 line. The marks scatter evenly about the line across the whole range rather than fanning out or bending away from it, so the error is roughly constant and the model is not biased at either end.](images/gallery-parity.png){ loading=lazy width=1140 height=1080 }
  <figcaption>Every other scatter here varies its mark area, so the overplotting gate had only ever taken the mixed-radius path. Equal marks are the point of a parity plot: each mark is one case and nothing about it is ranked, so varying the area would encode a variable that does not exist.</figcaption>
</figure>

## Boundaries named along themselves

<figure markdown="span">
  ![Two onset boundaries on a log-log plane of Rayleigh number from 1000 to 10000000 against aspect ratio from 0.5 to 8. Both are straight on these axes and rise together at the same slope, so they never meet; each is named by a label set along it, steady onset on the lower and oscillatory onset on the upper.](images/gallery-phase.png){ loading=lazy width=1320 height=960 }
  <figcaption>Every string in the first thirteen figures sits at 0 or 90 degrees, so the oriented-box path three gates share had never run. On one 45-degree string, four fifths of the block an axis-aligned box samples belongs to the label only through that box, and strokes 30 pixels from any glyph were reported as ink under it.</figcaption>
</figure>

## A field with its own significance

<figure markdown="span">
  ![Temperature trend in kelvin per decade across longitude -30 to 30 and latitude -20 to 20, as a diverging red-blue field centred on zero. A cooling lobe fills the western half and a warming lobe of the same size the eastern half, with weaker lobes of the opposite sign at the corners. Cells where the trend is smaller than twice its standard error, each judged alone, are drawn faded, so the two strong lobes stand out from a background that is not being claimed.](images/gallery-trendmap.png){ loading=lazy width=1560 height=1020 }
  <figcaption>matplotlib has taken a per-artist alpha array since 3.4, and <code>float()</code> raises on one. The contrast-stack row reads the array rather than the scalar for exactly this figure, counting a ramp across one artist as a single alpha decision; counted per cell it reports sixteen levels of haze and fails a figure that made one choice.</figcaption>
</figure>

## An inset that carries its own data

<figure markdown="span">
  ![Infrared absorbance against wavenumber from 1000 to 1100 inverse centimetres, for four temperatures from 100 to 400 kelvin, drawn in samples of a single purple-to-green ramp and labelled on the curves where they are furthest apart. A broad band centred near 1064 grows with temperature, while a narrow doublet on its short-wavenumber flank broadens and loses height as it broadens. An inset over the upper left, joined to the region it magnifies, holds wavenumbers 1038 to 1052: the doublet is two resolved lines at the coldest temperature and a single merged peak by 300 kelvin. The lower panel, on the same wavenumber scale, is each spectrum minus the coldest; it is positive across the band and dips below zero at the two line centres, which is what broadening at constant line strength looks like.](images/gallery-broadening.png){ loading=lazy width=1920 height=1440 }
  <figcaption>Ten rows were taught to look inside <code>ax.inset_axes</code> and the corpus had no figure with one carrying data, so the sweep that shipped the fix had nothing it could move. This is that figure. The inset holds four curves of its own, they are sampled off an ordered ramp rather than taken from the categorical cycle, and the two panels are stacked on one x scale: the three things measured at two, two and one panel of twenty when the fixes went in.</figcaption>
</figure>

## Curves crossing under a legend

<figure markdown="span">
  ![ROC curves for four classifiers, true positive rate against false positive rate, with the chance diagonal dashed. The curves cross: the SVM has the highest true positive rate up to a false positive rate of about 0.33 and the random forest beyond it. Areas under the curve, 0.81 to 0.88, are given in the legend.](images/gallery-classifiers.png){ loading=lazy width=1020 height=990 }
  <figcaption>A legend asks the reader to match every curve to every swatch, so the series-colour row compares every pair in a panel that has one, not only the neighbours in draw order. ROC curves all run from (0, 0) to (1, 1), so these four also touch pairwise. The four hues include both pairs where Stone et al.'s size model and CAM02-UCS disagree.</figcaption>
</figure>

## One legend for three panels

<figure markdown="span">
  ![Relative abundance of three bacterial phyla in control and asthma samples at three body sites, as grouped bars. Proteobacteria rise with asthma in both airway sites, to 0.55 in the lower airway, while Firmicutes fall at every site.](images/gallery-abundance.png){ loading=lazy width=1920 height=780 }
  <figcaption>A figure legend keys every panel, so each panel is held to the all-pairs rule though none has a legend of its own. Bars never meet as strokes, so without the key the first and third phylum would never be compared.</figcaption>
</figure>

## A pair hue alone cannot carry

<figure markdown="span">
  ![Response against dose on a log axis for two agonists, measured points with fitted Hill curves. Agonist A, circles and a solid curve, reaches half its maximum near 0.4 µM; agonist B, squares and a dashed curve, near 5.9 µM.](images/gallery-dose-response.png){ loading=lazy width=1080 height=840 }
  <figcaption>Red against green fails CVD separation, at dE 5.2 under deuteranopia. Marker shape and dash carry the pair instead, on the panel and in the key, and the row passes it as carried by a second channel. The normal-vision floor is not excused, and the pair clears it.</figcaption>
</figure>

## A reference line across a series

<figure markdown="span">
  ![Possessions per game by season, 2005 to 2025, with a segmented linear fit either side of a rule change in 2018. Pace rises about half a possession a season before the change, jumps to near 100 after it, and then drifts down.](images/gallery-interrupted.png){ loading=lazy width=1320 height=840 }
  <figcaption>No legend, so the series-colour row compares lines that touch and each line with its nearest of another hue. The rule-change line is drawn third and crosses the observed series, drawn first, so the two are compared whatever the order. <code>axvline</code> draws in a blended transform, and read through <code>transData</code> the line would sit at data y 0 to 1, below this panel.</figcaption>
</figure>

---

## Why figures eight to eleven exist

The first seven figures were audited against every gate, and the detail strings
showed which rows had never measured anything. Five had not. No figure drew a
confidence band, a bar, a diverging colormap, a signed contour set, or a
`scatter`, so those rows returned a passing detail seven times over without once
running the code that decides.

A row that passes by having seen nothing looks exactly like a row that passed.
That is the blind spot [how the checkers decide](design.md#what-a-passing-run-does-not-mean)
names, and this page had been an example of it.

## Why figures fourteen to nineteen exist

The same question, asked mechanically rather than by eye. Run under coverage,
the thirteen figures above never reached a rotated label's oriented box, a
`LineCollection`'s widths, a step drawstyle, a polar axes, a per-point alpha
array, or the equal-radii path in the overplotting gate: 281 statements of
`check_figure.py` that no figure here could speak for.

Each of the six is a form a reader would recognise before it is a branch. A
figure drawn to reach a line of code is not
evidence about anything. They took the 281 down to 239, and two of them found
defects in the checker on the way in. `main` also audits the sheet's own
palette with `check_palette`, which no figure exercises: that took the second
module from 74% to 82% on the same measurement.

## Why figures twenty-one to twenty-four exist

The series-colour row decides which pairs to compare before it compares any,
and the corpus barely reached that decision. Before these four, 12 of the 16
panels that gate two or more hues compared one pair, orange against sky blue. No figure had a
figure legend, a coloured reference line or a pair that a second channel had to
carry, and the sheet's last three hues were never drawn.

Each of the four reaches one of those. Against the commit before the
invariance round, two verdicts move: the red-green pair fails without its
second channel, and the rule-change line is read at data y 0 to 1. The two
legend figures, whose legends gate a pair draw order skipped, move only their
Series color detail. Against the one before its code-review fixes, one verdict
moves.

## The nine defects in the checks

1. The readability gate reported a schematic's invisible tick labels.
2. `check_ink` called every colorbar a saturated panel.
3. The line-weight gate measured a colorbar's own dividers as hairline strokes.
4. A path and its start marker in one hue read as a wrapped color cycle.
5. Testing a label's backdrop against its dominant color failed every annotation
   ever placed on a heatmap.
6. `check_label_attribution` passed labels in the right margin that sat 29px
   from their own curve and 35px from a neighbour's. A label outside the data is
   not resolved by proximity to anything.
7. `_encloses` tested a band's outline through the affine part of the transform
   only, so on a log axis a confidence band stopped being its own curve's band
   and became its rival.
8. `check_line_weight` raised TypeError on an `EventCollection`, which reports
   one linewidth where every other collection reports a sequence.
9. `check_label_attribution` counted a curve's own censoring ticks as a rival
   series. A companion mark drawn along its curve, in its curve's colour, sits
   0px away by construction, so no placement of the label could clear it.

## The four defects no check caught

- The schematic's feedback arrow ran off the bottom of the canvas.
- The convergence plot's slope triangle sat in the only corner its direct labels
  could use.
- The survival curves stopped at the last event, leaving their tail censoring
  ticks floating with no line beneath them.
- The regime diagram's boundary labels were rotated by the slope in the data
  rather than the slope on the page. On log axes those are different numbers,
  and both strings came out flat beside a rising curve.

All four were obvious in the PNG and invisible to every check. They are why the
procedure has a step that says to render the figure and look at it.

## The self-test, and the demo

`python skill/scripts/check_figure.py` with no arguments builds a deliberately
broken figure and audits it, so the self-test shows the gates can fail rather
than only that they can pass. The demo below is the figure that passes.

<figure markdown="span">
  ![Validation loss against training epoch for three optimisers over 12 epochs. All three fall; the Bayesian run reaches 0.12 by epoch 6 and 0.02 by epoch 12, while the baseline is still at 0.25 at epoch 12.](images/demo.png){ loading=lazy width=2160 height=1200 }
  <figcaption><code>python examples/demo.py</code>, with every decision commented against the failure it avoids.</figcaption>
</figure>

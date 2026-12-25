# Choosing a form

Form is the decision you make before any other rule applies. A figure in the
wrong form cannot be rescued by palette, type, or composition. Those only make a
wrong reading legible.

`check_figure.py` gates the mechanical subset of this page: pie, 3D, and a bar
chart on a truncated baseline. Those three are wrong regardless of the data, so
a script can decide them. Everything else here needs the data in front of you,
which is why it is prose.

The lineage is statistical graphics rather than general information design:
Cleveland and McGill's perceptual experiments, Tukey's box plot, and the layered
grammar `ggplot2` derives from Wilkinson's. Each rule below names the perceptual
or inferential result it rests on, so you can argue with it on those terms.

---

## The ordering everything else follows

Cleveland and McGill (1984) hypothesized how accurately people read the same
quantity encoded different ways, and tested part of it: position against length,
and position against angle. Their ordering, most accurate first, is six
ranks and not seven:

1. Position along a common scale
2. Position along identical, non-aligned scales
3. Length, direction, angle
4. Area
5. Volume, curvature
6. Shading, color saturation

Color **hue** is not ranked there. Lists that append it are extending the paper
rather than quoting it. This guide gives hue no magnitude job at all. Hue
carries identity, which is a different question from how accurately a magnitude
can be read off it.

Almost every rule below is a corollary of one instruction: **move the reader's
judgement up the list.** A stacked bar loses because its upper segments are read
as lengths. A pie loses because angle and area both rank below position.

The list does not rank a dot plot over a bar. The paper takes bars on one
baseline, grouped bars included, to be read mainly by position along a common
scale. A dot plot is still the safer form where zero is not meaningful, because
its axis can start anywhere.

Color saturation sits at the bottom, and hue is off the list. Color identifies
series, and `check_palette.py` exists because that channel has to survive a
reader who sees it differently.

---

## The table

| The data | Form | Not |
|---|---|---|
| One distribution, n < ~30 | strip / jittered dot, points shown | box plot |
| One distribution, large n | box or violin, with n stated | a bare mean |
| Comparison across categories | dot plot on a common scale | bar with a cut baseline |
| Counts from zero | bar, baseline at zero | dot plot with a floating axis |
| Paired before/after | slope graph, or difference with its CI | two bars side by side |
| More than ~3 series × groups | small multiples | grouped bars |
| Parts of a whole, 2 parts | one number in the caption | pie |
| Parts of a whole, many parts | small multiples of proportions | stacked bar, pie |
| Data and a fitted model | data as marks, model as one line | both as lines |
| Predicted probabilities and outcomes | reliability diagram with counts per bin | a curve with no counts |
| Two continuous variables, large n | hexbin or 2-D density | smaller markers |
| Ordered steps of one quantity | lightness ramp (viridis) | several hues |
| A second unit for the same values | axis relabel with no data of its own | twin axis with data |

---

## Distributions: show the points while you can

**At n below about 30, draw every observation** as a strip or jittered dot plot.
A box plot draws the median, the quartiles, whiskers and outliers, and
multimodality is invisible in it (Wickham & Stryjewski, 2011). At n = 8 it hides
the two things a reader needs: how many observations there are, and whether they
are bimodal. Two groups with identical quartiles and completely different shapes
draw the same box. In teaching material this matters more, not less, because
readers take the summary as the data.

The 30 is a working threshold, not a published result: above it the summary
starts earning its ink, and once points overlap, a violin or a box beats the
cloud.

**State n either way**, in the axis label or the caption. A distribution figure
without n is not interpretable.

**Never draw a bar with an error bar for a distribution.** The "dynamite
plunger" plot puts a mean on a length encoding and a spread on a whisker, so the
eye reads the bar's area as the quantity and the actual variation as decoration.
It is also ambiguous by construction: nothing on the figure says whether the
whisker is an SD, an SE, or a CI. Draw the points, or draw a dot with an
interval.

## Baselines: bars need zero, and no axis range is neutral

**A bar encodes its value as length, so its baseline must be zero.** Cut the
axis and every ratio on the chart is misstated. Bars at 101 and 108 drawn from a
baseline of 100 draw one bar eight times the length of the other, for values
7% apart. It is one of the three form errors `check_figure.py` fails. The rule
rests on that arithmetic, not on a measured difference between readers of bars
and readers of lines.

**When the baseline is not meaningful, change the form.** A Cleveland dot plot
encodes the value as position, so a cut axis draws no false ratio and the axis
can start where the data lives. Put categories on the vertical axis and sort
them by value rather than alphabetically. Sorting is free, and it turns "find
the biggest" from a scan into a glance.

**A dot plot still does not make the range neutral.** Correll, Bertini &
Franconeri (2019, Experiment One) found that a higher axis start raised how
severe readers rated a difference, and found no effect of bar versus line on
that rating (39 participants analysed). A null at that size does not show the
two forms are equivalent. The authors reject reading their result as "every
axis needs zero": the range sets how large a difference looks, so choose it for
the size of effect that matters in the domain.

A log axis has the same constraint as a cut bar baseline: it cannot contain
zero, so it cannot carry a bar. Use points, and say in the caption that the
scale is multiplicative.

**A linter that flags every cut axis disagrees with this on purpose.** Misviz's
rule-based linter calls a chart truncated when one of its vertical axes starts
above zero, whatever the mark (Tonglet et al. 2026, Appendix L). A line chart
with a cut axis fails there and passes `check_figure.py`, which fails only bars.

**A bar that carries its own offset has no baseline to cut.** A Gantt bar's
length is a duration and its position is a start date; a waterfall segment's
length is a delta and its base is the running total. Neither length is measured
from the axis edge, so moving that edge misstates nothing and `check_figure.py`
does not judge them. The obligation has not gone away, it has moved: the reader
is comparing lengths that share no origin, which is rank 3 with the alignment
that rank 2 would have given taken away, and the fix for that is the form rather
than the axis.

## Paired data: draw the pairing

**Two bars side by side throw away the pairing.** If each subject was measured
twice, the estimand is the per-subject difference, and a reader cannot recover
it from two group means.

Use a slope graph instead: one line per subject, before on the left, after on
the right, on one common scale. That puts every pair on the page and makes the
exceptions visible.

**Better still, plot the differences themselves** with their interval. When the
comparison is the point, make the comparison the thing on the axis.

## Small multiples over grouped bars

Beyond about three series in three groups, a grouped bar chart asks the reader
to compare bars that stand apart. They share a scale, but Cleveland and McGill
found that errors grew as the gap between the two bars went from 0 to 2.8 to
5.6cm.

Faceting, also called trellising or conditioning (Wickham, 2010), splits the
data into panels on identical scales and puts the bars being compared next to
each other. Comparisons between panels are rank 2, so facet on the variable the
reader compares least.

Panels share their axis furniture: one tick column, one axis label.
`check_figure.py` gates that separately as Axis redundancy.

### Consistency checklist for a small-multiple family

Every panel in a multi-panel figure was chosen for a reason the reader declares,
and the same reason constrains how much the panels may differ. No script decides
any of these:

- **Keep the same context surface, or differ deliberately.** A filled-terrain
  backdrop in one panel and white space in another reads as two different kinds
  of figure, not two instances of the same thing. If the surface must differ,
  say so once and keep the colormap identical.
- **Put shared reference points in the same place.** If panel A draws a dashed
  circle at the optimum, panel B draws it at the same data coordinate, not
  wherever the panel's limits happen to centre. The exception is a figure whose
  point is that the second panel has no optimum, where the missing circle is the
  distinctive absence.
- **Keep emphasis and scale comparable.** One panel at 10x the other's zoom
  asserts that panel matters more. If it does, make the difference explicit and
  let the scale bars say so. If it does not, keep the limits comparable.
- **Use a consistent marker grammar.** A circle is an observation, a triangle is
  a prediction, a cross is an extremum, and the mapping holds across every panel
  that shares that kind of mark.
- **Check each panel's distinctive mark is present.** If three panels
  carry a credible band, the fourth carries one too, or the caption says why it
  cannot. A missing band beside three that have one reads as an oversight rather
  than as a statement about the model. Draw it, label the panel "not
  applicable", or name the omission in the caption.

## Stacked bars have one honest series

Only the bottom band of a stacked bar sits on a common baseline. Every band
above it starts at a shifted, category-dependent origin. Comparing the third
series across categories is therefore a length judgement with a moving zero,
which is the hardest reading on the chart and usually the one the figure was
drawn to support.

Stack only when the **total** is the quantity of interest and the parts are
context. Otherwise use one panel per series, or one line per series.

## Model and data in one panel

**Draw the data as marks and the model as a single line.** Drawing both as lines
makes a fitted curve indistinguishable from an observed one, and the fit is the
claim being argued. Drawing only the model is worse. Anscombe's quartet is four
datasets with the same mean, standard deviation and correlation and very
different plots, and Matejka and Fitzmaurice (2017) generate more of them.

Name the fit in the caption: OLS, loess with its span, a GAM with its basis. A
smoother is a claim about functional form, and an unnamed one cannot be
reproduced or argued with.

## Uncertainty: say which kind, and put it on the estimand

Name every interval on a figure in the caption, because these are five different
objects and the drawing is identical:

- **SD** describes the spread of the observations. It does not shrink with n.
- **SE** describes the precision of the estimate. It shrinks as `1/sqrt(n)`.
- **CI** is an interval procedure with a stated coverage. Give the level.
- **Credible interval** holds the parameter with a stated posterior probability,
  given the model and the prior. Give the level, and say whether it is
  equal-tailed or highest-density.
- **Prediction interval** covers a new observation, not the mean. It does not
  shrink to zero with n. For the mean of a normal sample it is `sqrt(n + 1)`
  times as wide as the CI at the same level: 5.1 times at n = 25.

**Overlapping confidence intervals are not a significance test.**
For independent estimates, non-overlapping 95% intervals do imply a difference
significant at 0.05, but the converse fails (Schenker & Gentleman, 2001). Two
95% intervals can overlap substantially while the difference is significant,
because the standard error of a difference is `sqrt(se_a^2 + se_b^2)`, not `se_a
+ se_b`.

If the comparison between two groups is the figure's job, plot the
**difference** and its interval. That is one reading of position on a common
scale, instead of a comparison the reader has been quietly asked to do wrong.

## Calibration: show how many cases each point rests on

A reliability diagram plots observed event frequency against predicted
probability. A calibrated model lies on the diagonal, up to sampling noise.

- **Say which probability is on x.** For the probability of one event, a curve
  below the diagonal everywhere is over-prediction. Overconfidence is a curve
  above the diagonal at low probabilities and below it at high ones. When x is
  the confidence in the predicted class, below the diagonal is overconfidence.
- **Plot each bin at its mean prediction, not its midpoint.** In a calibrated
  model the expected frequency in a bin equals the mean prediction there. If the
  cases crowd one side of the bin, the midpoint moves the point off the
  diagonal.
- **Give the count per bin, and an interval on each point.** A histogram of the
  predictions under the panel shows the counts. A confidence interval goes round
  the point. A consistency band is computed as if the model were calibrated, and
  goes round the diagonal. Say which one is drawn.
- **State the binning rule.** On one set of rain forecasts, 9, 10 and 11
  equal-width bins gave "drastically distinct" diagrams (Dimitriadis et al.,
  2020). Their CORP diagram sets the bins by isotonic regression instead.

## Overplotting

At large n, marks stop being individually visible and the figure reports
density rather than observations. Shrinking the marker does not fix it. It
trades one unreadable picture for a fainter one.

Use a hexbin or a 2-D density estimate, and say which one you used.
Transparency within the three-alpha-level budget makes density visible, but it
does not clear the Overplotting row, which reads mark positions and sizes, not
alpha. If the individual points matter, the sample is too large for a scatter,
and the figure needs to change question.

## Encode only what exists

A line through unordered categories asserts a sequence the data does not have. A
smooth through five points asserts a function. An area fill under a curve
asserts that the integral means something.

Each of those is a claim, and each is easy to make by accident, because the
plotting call is one keyword away.

The corollary is the categorical-versus-ordinal decision, which is in the style
guide: a numbered cycle is ordinal and takes a lightness ramp, not four
unrelated hues.

## Time series and aspect ratio

When the reader's job is to judge **rates of change**, the aspect ratio is a
data choice rather than a layout choice. Cleveland's banking to 45 degrees, which
chooses the height-to-width ratio so the typical line segment sits near 45
degrees, is a starting point and not an optimum: a wider experiment found that
errors in comparing slopes "are not minimized around 45°" in general (Talbot,
Gerth & Hanrahan, 2012). A cycle that is obvious in one aspect ratio disappears
in another.

**The failure is a resolution failure.** Take a saw wave whose decay limbs
alternate between two rates, one exactly twice the other. At 2.4 x 5.2 inches the
two limbs land 1.6 degrees apart on the page, and the alternation cannot be seen
at all. At 6.4 x 1.9 they land 10.6 degrees apart, and it is the first thing you
see. Same data, same axes, same limits: a 2:1 difference in rate, rendered as a
difference no reader can resolve.

`check_figure.py` gates this as an advisory row. It finds the aspect Talbot,
Gerth and Hanrahan (2011) recommend: the one that minimises the arc length of
the panel's strokes in display space while the panel keeps its area. A single
straight line is banked to 45 degrees by it. The row warns when that aspect is
more than a factor of `BANKING_SLOPE_MAX = 10.0` from the panel's own, which
for one straight line is a stroke past 84 degrees or under 6. The row is
deliberately loose: the right aspect depends on what the reader's job is, and a
script cannot know that. What it can say is that a panel is far from banked.

Arc length replaced Cleveland's median absolute slope. The median depends on
how the curve was sampled: one curve, y = sqrt(x) with 40 points spaced three
ways, needed its aspect changed 1.9x, 0.949x or 2.51x by the median and
1.37x to 1.38x by arc length. Talbot et al. name this as a defect of three of
the four earlier criteria, the median slope among them.

The gate skips what banking does not apply to:

- A fixed aspect, such as `set_aspect("equal")` on a map or a phase portrait,
  where the ratio is a statement about the data.
- A line whose x does not run one way.
- Any stroke under `BANKING_MIN_POINTS = 8` vertices, which is furniture rather
  than a rate.
- A line whose rise on the page is under its own stroke width, after Heer and
  Agrawala's "slopeless lines": it draws as a reference level the aspect cannot
  bank, float noise and all.

Nothing else is culled. A converged training run is mostly a flat tail, and
the median slope needed a cull to read it as banked; arc length needs none.

## The forms with no research-figure use

- **Pie and donut.** Angle and area rank third and fourth of the six, for a job
  a sorted dot plot does at rank one. Two categories do not need a figure.
- **3D bars and surfaces.** Perspective makes identical values
  plot at different sizes, and near marks occlude far ones. A third variable
  belongs in a facet, a color scale, or a contour.
- **Radar and spider.** Area scales as the square of the values, the shape
  depends on the arbitrary order of the axes, and the axes rarely share units.
- **Dual y axes.** Both scales are set by the author, so the crossing point of
  the two curves is an artifact of the limits chosen. `check_figure.py` gates
  this. The exception is a bare unit relabel that carries no data of its own.

---

## References

- Cleveland, W. S. & McGill, R. (1984). Graphical perception: theory,
  experimentation, and application to the development of graphical methods.
  *JASA* 79(387), 531-554. doi:10.1080/01621459.1984.10478080. The perceptual
  ordering above.
- Cleveland, W. S., McGill, M. E. & McGill, R. (1988). The shape parameter of a
  two-variable graph. *JASA* 83(402), 289-300.
  doi:10.1080/01621459.1988.10478598. The median-absolute-slope criterion and
  the experiments behind banking to 45°, as reported by Heer & Agrawala.
- Correll, M., Bertini, E. & Franconeri, S. (2019). Truncating the y-axis:
  threat or menace? arXiv:1907.02035v2. doi:10.48550/arXiv.1907.02035. Axis
  truncation and perceived effect size in bars and lines.
- Dimitriadis, T., Gneiting, T. & Jordan, A. I. (2020). Evaluating
  probabilistic classifiers: reliability diagrams and score decompositions
  revisited. arXiv:2008.03033v1. doi:10.48550/arXiv.2008.03033. How the choice
  of bins changes a reliability diagram, and consistency against confidence
  bands.
- Heer, J. & Agrawala, M. (2006). Multi-scale banking to 45 degrees. *IEEE
  Transactions on Visualization and Computer Graphics* 12(5), 701-708.
  doi:10.1109/TVCG.2006.163. The "slopeless lines" the gate drops, and the
  survey of banking criteria.
- Talbot, J., Gerth, J. & Hanrahan, P. (2011). Arc length-based aspect ratio
  selection. *IEEE Transactions on Visualization and Computer Graphics* 17(12),
  2276-2282. doi:10.1109/TVCG.2011.167. The criterion the gate banks by.
- Talbot, J., Gerth, J. & Hanrahan, P. (2012). An empirical model of slope ratio
  comparisons. *IEEE Transactions on Visualization and Computer Graphics*
  18(12), 2613-2620. doi:10.1109/TVCG.2012.196. Slope-comparison errors are not,
  in general, lowest near 45°.
- Tonglet, J., Zimny, J., Tuytelaars, T. & Gurevych, I. (2026). Is this chart
  lying to me? Automating the detection of misleading visualizations. *ACL
  2026*. arXiv:2508.21675v3. doi:10.48550/arXiv.2508.21675. The Misviz linter
  rules, in Appendix L of the arXiv version.
- Wickham, H. & Stryjewski, L. (2011). 40 years of boxplots.
  vita.had.co.nz/papers/boxplots.pdf. Tukey's definition of the box plot, and
  what it hides.
- Wickham, H. (2010). A layered grammar of graphics. *Journal of Computational
  and Graphical Statistics* 19(1), 3-28. doi:10.1198/jcgs.2009.07098. How
  `ggplot2`'s grammar differs from Wilkinson's, and faceting.
- Matejka, J. & Fitzmaurice, G. (2017). Same stats, different graphs:
  generating datasets with varied appearance and identical statistics through
  simulated annealing. *CHI '17*, 1290-1294. doi:10.1145/3025453.3025912.
  Anscombe's quartet, and a method for making more.
- Schenker, N. & Gentleman, J. F. (2001). On judging the significance of
  differences by examining the overlap between confidence intervals. *The
  American Statistician* 55(3), 182-186. doi:10.1198/000313001317097960. The
  overlapping-intervals result.

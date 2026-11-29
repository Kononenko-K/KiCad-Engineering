# Fast path, DC copper and signal-integrity estimates

These read-only tools support engineering decisions with reduced models and an
optional local full-wave coupon. Run them on a verified external copy. Keep the board hash, input
scenario and numerical settings with every result. Do not convert a conditional
model result into a claim of protocol compliance or manufacturing readiness.

## Runtime and dependencies

For `signal_path.py`, a corner inside a wide pad can create several genuine
centreline contacts. Select a reference explicitly with
`model.pad_reference_points["U1.1"] = {"xy_mm": [x, y], "layer": "F.Cu"}`.
The point must already be a graph node inside the pad on that copper layer.
This selects the measurement endpoint without deleting edges, hiding branches,
or assigning a fabricated landing length. Reports retain the contact count and
whether selection was explicit. It is still a centreline model, not a pad-field
or package-delay solution.

- `signal_path.py` and `power_sheet.py`: KiCad Python, `pcbnew`, `wx`, NumPy.
- `si_channel.py`: ordinary Python with NumPy. No SciPy or plotting library.
- Heatmaps and waveforms are standalone SVG; numerical arrays are compressed
  NPZ. JSON contains the assumptions and results.
- The DC solver has an explicit time/iteration budget, a default 120,000-cell
  mesh limit, and residual checks. SI limits FFT size to 2^21 samples. Refusal
  to converge is an error, not a plausible-looking approximate answer.
- Small local pours and scalar channels are intended to finish in seconds.
  Geometry extraction can dominate runtime on a large board; crop only when
  the omitted paths and insulating crop boundary are physically justified.

## Measure a physical signal path

```sh
"$KICAD_PYTHON" "$SKILL_DIR/scripts/signal_path.py" \
  --board "$BOARD" --net '/DATA_P' --source U1.1 --sink U2.2 \
  --model path-delay.json --output "$WORK/data-path.json"
```

Start with `templates/path-delay.json`, replacing its illustrative parameters.
Omit `--model` for geometric length only. `layers` uses canonical names such as
`F.Cu` and `In2.Cu`, explicit `z_mm` copper-centre depths, and `ps_per_mm`.
`via_ps_per_mm` estimates propagation along the used barrel. A simple starting
estimate for a uniform medium is `sqrt(effective_Dk)/0.299792458` ps/mm; outer
layers need an effective permittivity rather than the bulk material Dk.
`package_delay_ps` must contain both physical endpoint names before total delay
is reported. Missing data remain `null`, rather than silently becoming zero.

The extractor splits straight segments at centreline intersections and T
junctions. A tree path excludes off-path branches; branches/stubs are reported.
A loop or parallel route is ambiguous: no shortest-path length is substituted.
Native contacts that cannot be represented by the centreline graph, multiple
contacts within one pad, arcs, and zone-routed nets are refused. For a rounded
serpentine, [measure the generated copper](tuning-patterns.md#check-the-saved-copper);
do not substitute endpoint chords or use that window sum as a pin-to-pin path. Series parts
require separately defined channel sections; component delay is not inferred.

Lengths are track centrelines between the reported pad contact points. Check
`pad_references`: a contact is not necessarily the pad centre. Used via-barrel
distance is separate from planar length; unused barrel length is a geometric
stub inventory, not its capacitance/inductance. `tuning_ready` means the path is
unambiguous, branch-free and has the requested delay inputs. It does **not**
establish a timing target: controller constraints, mode, source edge, package
models and a justified tolerance are still needed. Measure both members of a
pair, and each member's actual path, before specifying compensation.

## DC sheet heatmaps

For interlayer bypasses and shared via feeds, use the separate
[multilayer PDN workflow](multilayer-pdn.md). The original `power_sheet.py`
below remains a single-layer tool.

```sh
"$KICAD_PYTHON" "$SKILL_DIR/scripts/power_sheet.py" \
  --board "$BOARD" --net VRAIL --layer In2.Cu \
  --config power-sheet.json --output "$WORK/power"
```

Use `templates/power-sheet.json` as a schema example. Required physical inputs:
finished copper thickness, source voltage, contact locations/radii, and load
currents. The default resistivity is bulk copper at approximately 20 °C;
substitute a justified value for the intended temperature/process. Positive
loads draw current from the sheet. One voltage-source contact is supported;
loads may occupy multiple contact disks.

Native filled polygons, tracks, pads and via annuli are rasterized on the
selected layer, including filled-zone holes and via drills. Adjacent occupied
cells form a resistor grid with `R = rho / thickness` per square. Additional
samples along each grid edge reject sampled gaps. A preconditioned conjugate
gradient solve gives potential; signed face currents are averaged per axis and
their vector magnitude gives sampled density in A/mm². Maximum adjacent face
density is also retained in the NPZ. Copper loss, KCL and the source/load/Joule
energy balance are reported.
Unloaded floating cells are excluded; an unfed load is an error.

This first version is a **single-layer sheet model**. It does not model via
barrels, interlayer sharing, return-net impedance, connector resistance,
component losses, temperature feedback, or ampacity. Contact disks impose ideal
voltage or distributed current; their size affects local current crowding.
Drilled pads need a separate barrel/contact model and are currently refused.
`bounds_mm`, if supplied, creates insulating cut boundaries, not connections to
the rest of the board.

Run at pitch `h` and `h/2`. Compare terminal voltage, total loss and hotspot
location, not just the maximum cell value. Narrow necks/gaps below the grid
pitch can disappear, and corner/contact peak density can rise under refinement.
Those peaks are mesh-dependent, not evidence of a physically resolved singularity.
A 1-A normalized run is useful for resistance/current-sharing diagnostics:
voltage drop and density scale with current; loss scales with current squared.
Label it as normalized, not as an assumed operating load.

## Conditional SI channel

```sh
python3 "$SKILL_DIR/scripts/si_channel.py" \
  --config channel.json --output "$WORK/channel"
```

`templates/si-channel.json` is a synthetic matched-channel example. Supply one
consistent scalar mode (`single_ended` or `differential`), Thevenin open-circuit
low/high voltages, source resistance, receiver resistance (`null` for open),
receiver capacitance, bit rate, and source 10–90% rise time. Differential values
refer to the differential port; do not mix them with per-conductor values.

The model cascades ABCD matrices for:

- `line`: `z0_ohm`, `delay_ps`, optional total `r_ohm` and `g_s`;
- `series`: `r_ohm`, `l_nh`;
- `shunt`: `g_s`, `c_pf`.

For each line, total `L = Z0 * delay`, `C = delay / Z0`. Explicit R/G add
frequency-independent loss. The frequency response is converted to a step and
seeded random-NRZ response using an FFT. Two equal causal source poles reproduce
the requested 10–90% rise time. Outputs include receiver excursions, input
reflection at two frequencies, a conditional eye plot and sampled vertical
opening. The nominal sum of line delays sets initial eye alignment; the report
also records the best sampled phase. A numerical late-impulse-energy check
rejects excessive FFT wraparound/discretization.

On its own this CLI does not extract a PCB's impedance or device behavior.
Use the geometry pipeline below to supply supported sections. It does
not implement IBIS, nonlinear clamps, supply bounce, mode conversion, crosstalk,
automatic material fitting, protocol encoding, jitter, noise,
equalization, CDR, BER or an eye mask. A clean synthetic eye cannot establish
that a hardware eye is open. Conversely, a passive linear overshoot estimate
can exceed rail voltages because no clamp is modelled. Compare assumptions
(driver resistance, edge rate, load and parasitics) and time steps before using
the result to prioritize layout changes. Small pre-ringing can be an FFT
bandwidth artifact; report it rather than interpreting it as a device effect.

## Verification and extension

```sh
python3 "$SKILL_DIR/scripts/test_quick_models.py"
"$KICAD_PYTHON" "$SKILL_DIR/scripts/test_native_paths.py"
```

Analytical fixtures cover sheet resistance, power balance, mesh refinement,
floating loads, matched/open transmission lines, RC response, DC loss,
reflection amplitude and time-step refinement. Native fixtures exercise a
mid-segment branch, a parallel route and interlayer barrel/package delay.

Useful next steps are explicit multilayer sheet/barrel coupling, independently
validated pad/via discontinuity models, frequency-dependent RLGC or measured
S-parameters, and driver/receiver IBIS support. A small MoM implementation is
not an automatic improvement: geometry meshing, return conductors, material
loss, passivity, bandwidth and validation would need their own workflow.

## Geometry-backed quasi-static SI pipeline

`si_geometry.py` bridges native paths to the scalar channel. It reads the PCB,
preserves repeated dielectric sublayers in the native stackup, and samples the
ordered first conductor against the second conductor's actual segments. Width,
edge gap, layer, copper thickness and dielectric depths/Dk define each section.
Gaps are quantized to 0.1 micrometre for section caching; original sampled gaps
remain in the report. Source/sink order must describe the same physical channel
direction for both conductors. The mapping is an explicit input, not inferred
from a net suffix.

```sh
"$KICAD_PYTHON" "$SKILL_DIR/scripts/si_geometry.py" \
  --board "$BOARD" --config si-geometry.json \
  --output "$WORK/extracted" --cache "$WORK/section-cache"
python3 "$SKILL_DIR/scripts/si_geometry_sensitivity.py" \
  --input "$WORK/extracted" --output "$WORK/refined" \
  --cache "$WORK/section-cache"
python3 "$SKILL_DIR/scripts/si_channel.py" \
  --config "$WORK/refined/channel.json" --output "$WORK/waveforms"
```

Start with `templates/si-geometry.json`. Replace both physical-pin mappings,
reference net, electrical inputs and explicit fallback assumptions. Extraction
writes `geometry.json`, `coverage.svg` and `channel.json`. The coverage map is
physical XY geometry colored by model support, not an electromagnetic heatmap.
The sensitivity CLI writes `sensitivity.json` and a channel with refined
cross-sections. It probes width/gap +/-10%, Dk +/-5%, lateral domain size,
time resolution, source impedance/edge rate, and 70/110-ohm fallback scenarios.
These probes are **not fabrication tolerance bounds or confidence intervals**.

### Supported section physics

The implementation supports **equal-width, parallel rectangular internal
traces between their immediately adjacent ground planes**, plus top-layer
microstrip with an explicitly supplied rectangular soldermask profile. `si_cross_section.py`
solves electrostatic Laplace equations on a conformal nonuniform Cartesian
finite-volume grid. Conductor edges and dielectric interfaces are grid nodes.
Both planes and distant lateral boundaries are at zero potential; conductors
are driven at +0.5/-0.5 V. Energy yields differential capacitance per length
`C = 2U / Vdiff^2`. A second vacuum solve gives `Cv`, followed by:

- `L = 1 / (c^2 Cv)`;
- `Zdiff = 1 / (c sqrt(C Cv))`;
- `delay/length = sqrt(C/Cv) / c`.

This is a balanced odd-mode quasi-TEM reduction, not full-wave or arbitrary
multiconductor modal extraction. The unspecified resin beside the etched
copper is approximated by the mean Dk above/below that copper layer; the chosen
value is recorded. Electrostatic residuals, node counts, runtime and cache keys
are retained. Each solve has a time/iteration budget and a 180,000-node limit.
Cache keys include the complete section, mesh, domain and solver version.

Compare pitch `h` and `h/2`, and lateral margins of four and six plane spacings.
Width/gap sensitivity must have physically correct trends. Independent tests
include parallel-plate energy, homogeneous velocity, thin-strip conformal-map
impedance, mesh/domain convergence and repeated native dielectric sublayers:

```sh
python3 "$SKILL_DIR/scripts/test_si_geometry.py"
"$KICAD_PYTHON" "$SKILL_DIR/scripts/test_native_si_geometry.py"
```

### Coverage and unresolved discontinuities

At each supported sample the extractor screens a transverse window extending
three plane spacings beyond the pair. Native ground fills must cover it on
both references. Other copper, including pair copper outside the two selected
segments, is screened using native shapes/fills. Pad/via/bend neighborhoods,
unequal widths, unsupported outer layers, unmatched or excessive gaps, sampled reference
holes and nearby copper are flagged. Negative native fixtures verify that a
plane split and an added crossing conductor reduce modeled coverage.

The screen uses samples, so it cannot prove the absence of sub-sample holes or
verify the AC connection of a ground island. Halve longitudinal sampling and
review `coverage.svg` and the flagged coordinates. Report reason lengths can
overlap; their sum is not the total fallback length. Cross-sections impose ideal
planes only where the sampled support screen passes.

Unsupported portions use **explicitly configured fallback lines**, never an
unlabelled ideal continuation. `geometry_modeled_planar_fraction` excludes
barrels. The ordered channel uses the first conductor's path length; the second
provides spacing and a separate skew inventory. Skew-to-common-mode conversion
is not simulated. Used/unused via barrel lengths and diameters are reported,
but via impedance/delay remain assumptions; there is no extracted pad/antipad
capacitance, return inductance or stub resonance. Source/receiver and packages
also remain scenario inputs.

Without `losses`, extracted lines use DC resistance (`2 rho l / wt`). With
`losses`, the following causal model replaces line R/G; do not add DC twice.

### Causal material and conductor losses

`si_losses.py` uses a bounded log-uniform Debye spectrum, calibrated to supplied
Dk/Df at an **explicit reference frequency**. Native stackup Df alone does not
specify that frequency. Supply `sigma_s_m`, `reference_hz`,
`relaxation_low_hz` and `relaxation_high_hz` under `losses`; see the illustrative
template. Each material's electrostatic energy fraction weights its complex
permittivity. Fields are frozen at the reference geometry/Dk; this is a low-loss
perturbation, not a frequency-by-frequency modal solve. The implied high-frequency
permittivity must remain at least one.

The vacuum solve yields surface factors `integral |K/I|^2 ds`, in 1/m, for both
signals and ideal reference planes. Signals use an effective finite slab:
`Zmetal = Rdc * x*coth(x)`, with `x = sqrt(s*mu*sigma)*K/(sigma*Rdc)`.
This has the correct signal DC resistance and extracted HF skin limit, and is
exact for a wide symmetric slab. For other shapes, crossover/internal inductance
are approximations. Return planes use the HF half-space impedance; their DC
spreading resistance is not extracted. There is no roughness, plating resistance,
proximity-field redistribution with frequency, or all-frequency MQS solution.

Check signal-current normalization and energy participation. Refine **surface
factors and resulting loss separately from impedance**: edge-current crowding
converges more slowly than capacitance. Small Z changes cannot establish loss
accuracy. Compare DC-only, skin-only, dielectric-only and combined cases:

```sh
python3 "$SKILL_DIR/scripts/si_loss_sensitivity.py" \
  --config "$WORK/extracted/channel.json" --output "$WORK/loss-comparison"
python3 "$SKILL_DIR/scripts/test_si_losses.py"
```

`conductor_model` accepts `surface` (default) or `dc`; `dielectric_model` accepts
`debye` (default) or `constant_lossless`. "Dielectric-only" retains signal DC
resistance. Fallback sections are identical across these comparisons and do not
inherit extracted losses. Transfer plots are voltage gain relative to DC gain,
not necessarily matched-port insertion loss. Source rise time, impedance and
receiver load still determine conditional step/eye results.

### Explicit soldermask profile

`soldermask` supplies `epsilon_r`, `loss_tangent`, `over_substrate_mm`,
`over_trace_mm`, and `side_mm`. The model uses a uniform base coat plus rectangles
around the traces, including air above. The profile is an assumption or measured
input, not a prediction of the fabrication meniscus. Only `F.Cu` is supported.
Check pitch, lateral extent and air height independently; remote zero-potential
walls are numerical boundaries, not physical shields. Record material energy
participation and artificial-boundary current factors. Other geometry screens
still apply: enabling mask does not automatically make every outer trace supported.

### Experimental cached four-port via coupon

`si_via.py export` runs under KiCad Python; `solve` runs under a separate Python
environment with openEMS/CSXCAD. Keep build products and all run data outside the
project. The template is illustrative and must be adapted to the native stack:

Build instructions and observed installation/runtime pitfalls:
[openems-setup.md](openems-setup.md).

```sh
"$KICAD_PYTHON" "$SKILL_DIR/scripts/si_via.py" export \
  --board "$BOARD" --geometry "$WORK/extracted/geometry.json" \
  --settings via-coupon.json --output "$WORK/via-coupon.json"
"$OPENEMS_PYTHON" "$SKILL_DIR/scripts/si_via.py" solve \
  --coupon "$WORK/via-coupon.json" --output "$WORK/via-cache" --mesh-mm 0.05
python3 "$SKILL_DIR/scripts/test_si_via.py"
```

Export selects the first via in each ordered path, requiring matching layer
transitions. Inspect this selection. It retains native dielectric slabs, local
rasterized GND fills, via/pad positions and diameters. It omits other copper and
replaces original signal escapes with straight +X launches. GND-plane connectivity
and omitted copper must be reviewed. Copper is PEC, barrels are solid exterior-field
approximations, plating is declared, and material Dk is real. Etched copper-layer
space uses an assumed resin Dk. This is a lossless-material coupon, not a model of
the complete original transition.

Model version 5 uses native copper thickness for planes, traces and via-pad
disks, and exports flashed-pad layers. Ports touch the facing metal surfaces,
not copper centre planes. `si_via_mesh.py` fixes port edges/measurement centres,
resolves trace edges with the 1/3-in, 2/3-out rule and grades the grid outward.
`--mesh-mm` is now the requested **local** XY pitch. `z_mesh_mm`, `far_mesh_mm`,
air extent, native interfaces and the grid-node budget are separate settings.
Inspect the returned actual minimum cells, adjacent size ratios and node counts.
Raster resolution and curved-barrel staircasing still need independent checks.

`max_time_s` bounds physical simulation duration; `timesteps` is an additional
ceiling. Refinement must preserve sufficient physical time. Optional
`excitation_center_hz` and `excitation_bandwidth_hz` control the Gaussian pulse;
defaults are both half `fmax_hz`. Test source-spectrum invariance when changing
them. An energy criterion adequate at the excitation peak can truncate weakly
excited frequencies; verify the incident spectrum and raw time histories.
If a longer run still disagrees only where the source spectrum is weak, repeat
with a shifted broad pulse that strongly excites that band. Report band-specific
complex-S differences and source magnitudes; do not call a source-invariance
failure mesh error, or assume that longer simulation alone must resolve it.

Ports are input conductor 1,2 then output conductor 1,2, all at the supplied real
`port_ohm`. Mixed-mode order is d_in,d_out,c_in,c_out; differential/common references
are respectively twice/half the single-ended reference. Output includes NPZ,
Touchstone S4P, geometry XML and diagnostics. Launches and lumped-port discontinuities
are included; there is no de-embedding. Port length is independent of mesh pitch.
Absolute run paths and cwd restoration are required because openEMS can change cwd.

The cache includes the complete coupon, mesh and solver versions. A cache hit
means only reuse of the same calculation, not validation. `validated_for_channel_use`
remains false. Before channel integration, compare finer meshes, longer runs,
boundary/crop size, reference raster and port definitions. Check reciprocity,
largest S singular value, incident spectrum, field-energy decay and port time tails
over the intended bandwidth. Port-voltage tail is not a substitute for global
field-energy decay. Do not hide passivity errors by clipping singular values.
Keep unsuccessful experiments and state the actual usable bandwidth. A causal
passive interpolation/fit and a consistent launch reference-plane strategy are
separate requirements before cascading the network with 2D sections.

### Reference coupons, full wave matrices and passive reduced models

Set `coupon_kind` to `through_from` or `through_to` to create a uniform straight
pair on the input or output layer. These references use solid native-thickness
GND planes, omit vias and holes, and place opposite-facing ports at both ends.
They are explicit idealized calibration fixtures, not another extraction of
the original reference fill. Compare their differential network against the
lossless 2D section at the actual distance between port measurement centres.

The initial `network.npz`/S4P uses the conventional one-driven-port ratios.
Finite lumped-port measurement can produce nonzero incident waves at nominally
terminated ports. Reprocess all four runs rather than assuming those waves vanish:

```sh
"$OPENEMS_PYTHON" "$SKILL_DIR/scripts/si_via_network.py" \
  --directory "$WORK/via-cache/EXACT_SIMULATION_KEY"
```

This reads raw U/I with their timestamps and forms matrices A (incident) and B
(outgoing), one excitation per column. Solving **B = S A** produces
`network_wave_matrix.npz`, `network_wave_matrix.s4p` and a separate report.
Check excitation conditioning and the change from simple ratios. This algebra
can reduce artificial passivity/reciprocity errors; it neither clips S nor fixes
incorrect probe positions or physical geometry. The original results are retained.

The module also provides equal-real-reference chain conversions and `fit_lc`:

- Symmetric reference fixture: series L/2, shunt C, series L/2 on each end of
  the independently computed uniform line (`F * line * F`).
- Local scalar transition: either a three-element T or a five-element
  L-C-L-C-L ladder. Nonnegative fitted elements define a passive causal network.
  A small fit residual and nonnegative elements are both required; negative
  fits are retained as rejected diagnostics, not silently clipped to zero.

If an unconstrained fixture fit returns a small negative C, a separately fitted
series-only fixture (`series_fixture=True`) can test whether the simpler passive
model is sufficient. It fixes C=0 before fitting L and recomputes the residual;
retain the rejected LC result. This is model selection, not passivity clipping.

Use separate fixture fits for different layers. Removing test fixtures and
uniform launches is conditional on those reference assumptions; symmetric
two-sided through data do not uniquely identify arbitrary asymmetric error boxes.
Report the chosen near-transition reference planes and retain the corresponding
launch lengths in the local model. Do not count those lengths twice when trying
a channel substitution. A differential block of a four-port network assumes
the common-mode ports are terminated at their reference impedances.

**Fit acceptance is not coupon approval.** Compare adjacent meshes, Z-direction
resolution, raster, crop/boundary, source/time and fixture variants in the target
band. Keep exploratory substitutions in separate scenario files and identify the
particular physical transition; another via with different returns is not the
same cached model. Passive analytic extrapolation outside the fit band remains
unvalidated. After replacing line delays with lumped elements, compare actual
frequency-dependent group delay; the old sum of line-only nominal delays is
not an equivalent timing metric.

### Native escapes and local copper

`si_via_native.py` exports an explicit native transition using a matching base
coupon for the selected via pair and stack. Run it with KiCad Python:

```sh
"$KICAD_PYTHON" "$SKILL_DIR/scripts/si_via_native.py" \
  --board "$BOARD" --base-coupon "$WORK/base-coupon.json" \
  --settings "$WORK/native-settings.json" --output "$WORK/native-coupon.json"
"$OPENEMS_PYTHON" "$SKILL_DIR/scripts/si_via.py" solve \
  --coupon "$WORK/native-coupon.json" --output "$WORK/native-cache" --mesh-mm 0.025
```

Settings extend the base coupon and require four `native_ports`, in input
conductor 1,2 then output conductor 1,2 order. Each specifies `layer`,
`reference_layer`, zero-based `conductor`, local `center_xy_mm`, and `width_mm`.
Coordinates are relative to the base coupon origin. The current implementation
uses horizontal, +X-facing terminal cuts and the existing `port_length_mm`.
Derive these cuts from the actual native conductors; they are not automatic
port-placement suggestions. Port rectangles must lie on signal and filled GND
copper and span the full conductor width. Sampling checks are necessary, not a
proof that the local field is a uniform propagating mode.

The exporter retains native track/pad polygons with `polygon_error_mm` bounded
inside approximation, flashed via pads, all local through-via barrels, and
filled copper on every layer/net at `plane_pitch_mm`. It clips copied native
zone polygons before sampling to avoid testing every point against full-board
geometry. It does not modify or refill the board. Non-SMD pads and vias crossing
the crop boundary are refused until their barrel/void/clipping model is defined.

Signal copper is cut at each port's outer face. A port centred in a component
pad therefore retains a specified part of that pad; its package connection and
the rest of the pad are outside this local network. If there is too little
uniform trace between a bend and a pad, do not pretend that a port in that short
interval is an isolated transmission-line reference. A pad-centred cut with a
declared finite-width fixture is an alternative modeling assumption to test.

Native coupons use explicit polygons and local fills rather than the base
coupon's artificial straight launches. The authoritative retained-conductor
inventory is `native_model.inventory`; legacy omission fields inherited from a
base export describe that older simplified model. Adjacent non-signal conductors
are cropped PEC structures, not automatically grounded or matched loads. Local
power/neighbor copper is not a substitute for external circuits, decoupling,
package models or larger-domain boundary checks.

Build fresh through references at the **new** port widths and pair spacings.
Do not reuse fixtures for narrower traces or directly compare raw S at different
reference planes. A native pad-to-inner-line model may contain the entire top
escape and part of the coupled internal trunk; remove those exact path lengths
when constructing an exploratory channel, rather than subtracting the near-launch
length used by an older idealized coupon. Preserve the full four-port result when
the native fanout is asymmetric, even if a scalar differential fit is also made.

Native copper crop and computational domain are distinct. Optional
`domain_radius_mm` adds a conductor-free lateral margin outside `radius_mm`;
dielectric slabs continue across it. Verify every conductor is outside the PML
cells using actual mesh coordinates, and record changed edge conditions. This
margin can diagnose copper/absorber instabilities but does not establish that a
finite plane patch accurately represents the full board. Both copper-extent and
boundary sensitivity remain required.

For controlled crop comparisons, `settings.mesh_axes_mm` can supply explicit
`x`, `y`, `z` arrays in millimetres. The arrays are part of the cache identity.
They must be finite, strictly increasing, match the declared domain/air bounds,
and preserve all port X edges/centres, port Y centres and stack interfaces.
The solver reports their hash, minimum cells and adjacent size ratios. Supplying
arrays bypasses automatic sizing; inspect conductor resolution independently.
Use exactly the same arrays and domain for the small/large copper crops, with
the same raster phase, source, duration and ports. Compare the changed-domain
small-crop control to the earlier result separately. A larger domain generated
with the automatic mesher can otherwise move central grid lines and confound
crop sensitivity with discretization error.

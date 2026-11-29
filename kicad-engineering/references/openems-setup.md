# Building and operating openEMS for local PCB coupons

Use local 3D models when pad/antipad geometry, barrel stubs, return vias or mode
conversion matter. Solve a small transition, retain the complete configuration,
and reuse its network only within a validated geometry/environment and bandwidth.
Installation success, numerical convergence and physical model validity are
separate checks. See [quick-analysis.md](quick-analysis.md) for the coupon workflow.

## Environment and source provenance

The headless CPU build described here was exercised on native Apple Silicon
macOS with Homebrew Python 3.11.14, CMake 4.3.2, Boost 1.90.0 and HDF5 2.1.1.
These are a tested combination, not minimum required versions or a claim of
validation on Intel macOS/Linux/Windows.

Reference source revisions:

| Repository | Revision |
|---|---|
| openEMS-Project | `e4cd01508b0ba40a4fbc2b4278e3ef3c43184095` |
| openEMS submodule | `fc002359254cda9dfbb5c503cc5933306083eb57` |
| CSXCAD submodule | `fdff4b551580952009c7243a29693e139d1da108` |

Reported Python versions were `openEMS 0.37.0.post1.dev1+gfc0023592` and
`CSXCAD 0.7.0.post1.dev1+gfdff4b551`. Record all submodules, not only the Python
version string. Updating the solver invalidates numerical comparison/cache assumptions.

Primary references:

- <https://docs.openems.de/en/latest/install/clone-build-install.html>
- <https://docs.openems.de/en/latest/install/package.html>
- <https://github.com/thliebig/openEMS-Project>

## 1. Choose isolated external directories

Keep sources, installation, venv, logs and FDTD results outside the PCB project
and outside this skill. Use absolute paths. Do not install the extensions into
KiCad's bundled Python: its native modules and interpreter ABI are separate.

Example shell variables; replace the paths before running:

```sh
WORK=/absolute/path/to/external-em-work
SRC="$WORK/openEMS-Project"
PREFIX="$WORK/openems-install"
mkdir -p "$WORK"
```

Run build commands in `$SRC`. In a tool harness, set the tool's working directory
explicitly. If the harness requires an approved temporary location, pass its
existing writable directory through `TMPDIR`; the build creates temporary files
and cleans its own build directory on success. Keep the permanent install prefix
stable: the venv and dynamic-library paths are not assumed relocatable.

## 2. Check native dependencies

```sh
xcode-select -p
uname -m
brew --prefix
brew list --formula --versions cmake boost hdf5 python@3.11
```

The headless C++ core needs a working compiler/SDK, CMake, Boost, HDF5, zlib,
TinyXML and fparser. The superproject builds fparser and CSXCAD; the tested macOS
script builds TinyXML itself. If the core Homebrew dependencies are absent:

```sh
brew install cmake boost hdf5 python@3.11
```

Git is also required. Qt/AppCSXCAD, Octave and the GUI visualization stack are
not required for this headless Python coupon workflow. Do not mix arm64 Python
with x86_64 libraries. Prefer a consistent native toolchain.

### Package-manager traps

- `brew info openems` can report **no available formula**. Old documentation
  suggests a `thliebig/openems` tap; the current installation documentation
  reports that macOS formula as broken. Check the current upstream instructions
  rather than assuming an old tap command still works. The source build below
  was successful without that formula.
- An unrestricted `brew list --versions` can fail while loading an unrelated
  untrusted cask tap. Query the required **formulae** explicitly, as above;
  changing trust for an unrelated cask is unnecessary.
- TinyXML **2** is not an API-compatible replacement for TinyXML 2.6.2.
  Homebrew has disabled the old TinyXML package. On Darwin, the tested
  `update_openEMS.sh` automatically downloads/builds it with upstream-maintained
  patches. This requires access to SourceForge and GitHub/gist hosts.
  `scripts/build_tinyxml.sh` verifies SHA256 for the archive and patches and
  retains downloads under the source tree. For restricted networks, prefetch
  using its `--download` option or supply the exact verified files; do not bypass
  hash checks or replace TinyXML with TinyXML2.

## 3. Fetch the superproject and submodules

```sh
git clone --recurse-submodules https://github.com/thliebig/openEMS-Project.git "$SRC"
```

For the reference revision, run in `$SRC`:

```sh
git checkout e4cd01508b0ba40a4fbc2b4278e3ef3c43184095
git submodule update --init --recursive
git rev-parse HEAD > "$WORK/superproject-revision.txt"
git submodule status --recursive > "$WORK/submodule-revisions.txt"
```

A shallow recursive clone also worked for the then-current revision, but a
different pinned commit may require fetching additional history. Missing
submodules are not fixed by installing Python packages from PyPI.

## 4. Select Python deliberately and build

The tested build script chooses `python3` from `PATH`. On Apple Silicon,
Homebrew's versioned Python supplies unversioned commands in `libexec/bin`.
Putting only `/opt/homebrew/bin` first can select a different Python than intended.

```sh
BREW_PREFIX="$(brew --prefix)"
PYTHON_PREFIX="$(brew --prefix python@3.11)"
BUILD_PATH="$PYTHON_PREFIX/libexec/bin:$BREW_PREFIX/bin:/usr/bin:/bin:/usr/sbin:/sbin"
env PATH="$BUILD_PATH" python3 --version
```

Run the following from `$SRC`. The tested recipe used four compilation workers:

```sh
env PATH="$BUILD_PATH" ./update_openEMS.sh \
  --disable-GUI --skip-dep-check --python --njobs=4 \
  "$PREFIX" > "$WORK/build-driver.log" 2>&1
```

`--skip-dep-check` skips the package-manager preflight, **not** CMake's required
library checks. Use it only after confirming dependencies. It is useful when
the C++ libraries already exist and Python build/runtime dependencies will be
installed into the isolated venv rather than Homebrew's global Python packages.
The tested build succeeded directly; do not describe compiler warnings as failed
builds that required source patches.

`--python` builds both CSXCAD and openEMS bindings. With no active venv, the
default `auto` mode creates `$PREFIX/venv`. With an active venv, `auto` may reuse
that environment. To guarantee isolation when another venv is active, consult
`./update_openEMS.sh --help` and pass the supported explicit settings:
`--python-venv-mode=venv --python-venv-dir="$PREFIX/venv"`.
The default network-enabled Python build resolves Cython/setuptools and other
build dependencies in pip build environments, then installs runtime packages.
Record `pip freeze`; a pinned C++ revision alone does not pin Python dependencies.

### Logs and build diagnostics

- `build-driver.log` mainly reports progress. The detailed log is the
  `build_YYYYMMDD_HHMMSS.log` path printed by the driver inside `$SRC`.
  Preserve both, including the process exit status.
- The exercised build emitted CMake policy/developer warnings, legacy fparser
  C++ warnings, deprecated `sprintf` warnings and setuptools metadata warnings;
  it nevertheless completed. Examine the first actual failing command if the
  exit status is nonzero; do not broadly suppress warnings to hide a failure.
- The tested upstream CMake files already handled CMake 4. Do not blindly
  apply historical CMake-version edits to newer sources.
- Pip may build CSXCAD again inside openEMS's isolated build environment; repeated
  CSXCAD compilation in the log alone does not imply a broken installation.
- A successfully built C++ executable does not prove that the Python extension
  exists or loads its dynamic libraries. Verify the exact interpreter next.

## 5. Verify imports and exercise the solver

```sh
OPENEMS_PYTHON="$PREFIX/venv/bin/python"
"$OPENEMS_PYTHON" - <<'PY'
import sys, platform, openEMS, CSXCAD, numpy
from CSXCAD import ContinuousStructure
from openEMS import openEMS as Solver
print(sys.executable, platform.machine())
print(openEMS.__version__, CSXCAD.__version__, numpy.__version__)
print(openEMS.__file__, CSXCAD.__file__)
structure = ContinuousStructure()
solver = Solver(NrTS=100)
solver.SetCSX(structure)
print('Imports and native object construction succeeded')
PY
"$OPENEMS_PYTHON" -m pip freeze > "$WORK/python-packages.txt"
```

If imports fail, check the interpreter and module paths before changing loader
variables. On macOS, `otool -L` on the installed extension/library and `file` on
the binaries help diagnose missing dependencies or mixed architectures. The
tested installation did not require a global `DYLD_LIBRARY_PATH` change.

Then export a small coupon with **KiCad Python** and solve it with
**`$OPENEMS_PYTHON`**, following `quick-analysis.md`. Import checks do not exercise
FDTD, ports or postprocessing. Keep the native runtime banner: it reports the
actual openEMS/CSXCAD/HDF5/Boost versions loaded by the solver. Prefer a small
headless run before attempting a fine 3D mesh.

For a frozen-code batch, snapshot the complete local import dependency closure,
including modules imported only for export helpers. Preflight imports using the
same isolated module path that every child process will use; a successful run
against the live source directory does not test the snapshot. Record hashes of
all frozen modules. If CAD work continues concurrently, preserve and verify a
separate immutable CAD/library snapshot; subsequent runs must validate against
that snapshot rather than a newly edited project. State explicitly which board
geometry the coupon represents.

## 6. Runtime and postprocessing traps

### Prefix windows and staggered probe times

Voltage and current probes may use Yee-staggered time axes. Retain each probe's
own timestamps in its DFT. A full-window reconstruction must include the last
sample of both probes: clipping both to the final voltage timestamp can silently
drop one current sample. Derive the complete cutoff from the latest timestamp
across all U/I files and verify that the raw full-window DFT reproduces the
stored wave-matrix extraction before interpreting prefix sensitivity.

### Run changes the process working directory

`FDTD.Run()` can change cwd. A simulation can finish and write all port files,
then `CalcPort()` fail with `FileNotFoundError` because a relative run path is
now interpreted from inside the run directory. Resolve **all** work/cache paths
before calling the solver, and restore cwd even when it raises:

```python
previous = Path.cwd()
run = (output.resolve() / key / 'port1').resolve()
try:
    fdtd.Run(str(run), numThreads=4, verbose=0)
finally:
    os.chdir(previous)
port.CalcPort(str(run), frequency, ref_impedance=reference_ohm)
```

`si_via.py` implements this pattern. The example assumes `Path` and `os` are
imported. Existing `port_ut_*`/`port_it_*` files demonstrate that FDTD ran, not
that the path passed to postprocessing is correct. Reuse raw results only when
the geometry, excitation, mesh, solver version and complete run are verified.

### Exit status is not an energy-convergence verdict

The solver can return normally after reaching `NrTS` before `EndCriteria`.
An observed residual plateau around −45…−48 dB did not satisfy a −50 dB target.
Keep this warning and compare a longer run; do not merely relax the criterion
to label the calculation converged. Record incident-spectrum support, global
field-energy decay, port-voltage tails, reciprocity and passivity independently.
Very small port tails do not prove that all energy in the domain decayed.

Check the energy estimator in the exact solver revision before assigning
physical units. The SSE `CalcFastEnergy()` implementation can sum squared
line voltages and currents with vacuum constants, without local material or
cell-volume weights. Such an estimator is not an integral in joules; raw
values are especially unsuitable for comparisons across spatial meshes.
Its printed dB may use a sampled peak whose sampling cadence becomes
wall-clock dependent unless exact end-criteria evaluation is requested.
For timestep/source controls, retain raw probe amplitudes and incident-wave
spectra: unchanged source settings need not produce identical numerical
amplitudes. Compare normalized wave ratios and distinguish amplitude-normalized
decay diagnostics from physical energy. Localizing a plateau requires field
snapshots at fixed physical times with appropriate material/volume weights.

A divergent run may print infinite field energy and then report that the
end criterion was reached with a NaN decibel value. A normal process exit and
finite S ratios are insufficient: growing incident and outgoing probes can
divide to apparently finite S. Inspect raw voltage/current amplitudes and the
energy log before fitting or caching a reusable network. `si_via.py` rejects
nonfinite probes and a gross amplitude runaway for its unit-voltage excitation,
and checks cached voltage probes too. That guard is not a general physical
voltage-limit test or an energy-convergence certificate.

When native copper reaches an absorbing boundary, distinguish timestep stability
from boundary geometry. `time_step_method=1` selects the conservative CFL method;
`time_step_factor` can reduce its step while retaining the same physical duration.
If that does not resolve growth, add a conductor-free lateral margin using
`domain_radius_mm` while retaining the declared native copper crop, then compare
boundary formulations. Material slabs extend through this margin; it is not an
extension of the cropped copper. Inspect the actual inner PML grid lines: no
ports, barrels or cropped conductor edges should enter the absorber for such a
test. Air spacing sufficient for MUR may contain fewer than eight free cells for
Z-PML. Mixed six-face boundary lists allow changing only the padded lateral faces.

`diagnostic_excited_ports=[1]` runs a partial-excitation check and writes
`diagnostic_report.json` without a network. This can identify divergence before
paying for four runs. It is not a four-port extraction, and it must not be passed
to the normal wave-matrix postprocessor or channel model.

Conversely, reaching the requested energy threshold does not guarantee accuracy
at every output frequency. Narrowing the Gaussian bandwidth can make low-frequency
incident waves orders of magnitude weaker than the spectral peak. An early stop
based on peak energy may then corrupt those S-parameters even though the process
reports success. Compare a sufficiently long fixed-duration run or tighter
criterion and verify source-spectrum invariance in the intended band. Keep the
failed case as evidence; do not accept an apparently better decay plot alone.

After sequential runs, the log's numeric formatting can print the timestep as
`0.00 s`. This is not evidence of a zero timestep; use sufficient-precision
probe timestamps and solver setup data when interpreting runtime diagnostics.

### Four ports, reference planes and mesh

- Excite each port in a separate run; retain the other matched terminations.
  Fix physical port dimensions while refining the grid. Deriving port length
  from grid pitch changes the test fixture along with numerical resolution.
- Record conductor order and real port impedance. Equal-reference power-wave
  mixed-mode conversion is not an arbitrary voltage-only sign convention.
- Touchstone four-port matrices use row order. Do not apply the special two-port
  `S11,S21,S12,S22` ordering to an S4P file. Test with an asymmetric matrix, since
  reciprocal data can conceal a transpose error.
- A finer uniform grid multiplies both memory and runtime; the smaller timestep
  also shortens the physical duration for a fixed `NrTS`. Compare physical time
  and decay, not only the step count. Limit workers deliberately and benchmark.
- Ports/launches, cropped planes, rasterized holes, thin metal and staircased
  barrels need their own sensitivity checks. A nearly passive reciprocal
  network can still represent an inaccurate geometry.
- Replacing MUR with PML is not automatically an accuracy improvement. Check
  how finite planes terminate, the distance from ports to absorbing cells and
  the altered effective domain. In an exercised coupon, this substitution
  increased the largest S singular-value excess despite good reciprocity.
  Keep raw results rather than forcing passivity to conceal the sensitivity.
- Use a cache identity containing full geometry/material/port/boundary/excitation
  settings, mesh, exporter/model version and native solver versions. A cache hit
  establishes identical inputs, not an approved physical model.

Do not cascade a coupon into the fast channel until launch reference planes,
usable bandwidth and causal/passive interpolation or fitting are established.

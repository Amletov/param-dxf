# AGENTS.md

This file provides guidance for coding agents working in this repository.

## Development tools

Run commands from the repository root using the project's `.venv`. The project supports Python 3.10+
and uses setuptools with sources under `src/param_dxf/`. For a new environment, use
`.venv/bin/python -m pip install -e ".[dev]"`. Include the `render` extra for visual checks:
`scripts/render_akp.py` renders АКП DWG via ODA; `scripts/render.py` renders reference DXF.

### Quality checks

- Lint: `.venv/bin/ruff check src tests scripts`
- Formatting: `.venv/bin/ruff format --check src tests scripts`
- Type checking: `.venv/bin/pyright --pythonpath .venv/bin/python`
- Tests: `.venv/bin/python -m pytest -q`

### Workflow

- Run targeted tests during implementation and the full test suite before completing code changes.
- Run other relevant quality checks before completing code changes.
- Do not introduce new lint or type errors.
- Do not fix unrelated existing issues or reformat unrelated files.
- Report failed or skipped checks. Distinguish existing failures from new ones when verified.

### Versioning and Windows builds

- For user-facing changes, bump `__version__` in `src/param_dxf/__init__.py` once per release
  before building. Use `MAJOR.MINOR.PATCH`: increment PATCH for fixes and small
  compatibility changes, MINOR for substantial backward-compatible features, and
  MAJOR for breaking changes. Reset the lower components when incrementing MINOR
  or MAJOR. Honor a version explicitly requested by the user. Documentation-only
  and test-only changes do not need a version bump.
- For substantial changes to the desktop app, DXF export, or Windows packaging
  and its dependencies, run the GitHub Actions **Build Windows** workflow after
  local checks. This includes changes that affect how exported drawings are used
  in production, such as the ArtCAM label mode.
- The workflow builds the remote `main` branch. Make sure the intended commit
  (including the version bump) is on `origin/main` before dispatching. To use the
  self-hosted `param-dxf-win10` runner, run
  `gh workflow run build-windows.yml --ref main -f runner=laptop`. If it is
  unavailable, use `runner=github` unless the user specifically requires the
  self-hosted runner. See [GUI.md](GUI.md#сборка-zip) for the manual workflow.
- Check that the run uses the intended commit and uploads
  `ParamDXF-<version>-windows-x64.zip` inside the `ParamDXF-windows-x64` artifact.
  Report the run link and outcome, including any failures or skipped checks.

### Documentation and context

- Use Context7 for library API, configuration, and version-specific questions. Retrieve only relevant documentation.
- Do not inspect the contents of `.venv`, caches, or generated output unless needed for the current task.
- Avoid unnecessary MCP calls and prefer concise tool output.

## Project status

Parsing, geometry for `otkos`, `cassette_3`, `cassette_4`, `akp`, and `akp_top`, and shared DWG
output are implemented and wired together end-to-end. `otkos` uses an 8-column signature
(`А1,В1,В2,L1,L2,L3,К,J`) from a technologist-supplied real DXF sample, replacing the old two-column
(`А`,`Н`) signature — 296.xlsx (the old sample) no longer matches any registered type and is intentionally
not used as an example for now. This signature itself went through one revision (SPEC §4.3.1): the
technologist's original 8 columns were `А1,А2,В1,В2,L1,L2,L3,С`, but `А2`/`С` turned out to be
non-geometric (a duplicate of `В2` and a checksum of `L2-L1`) and were dropped, while `К`/`J` (a corner
relief and a far-end insert extent, previously a single fixed constant) were confirmed to vary per order
and added as real per-row inputs. `otkos`'s geometry — including that far-end insert, once thought to be a
one-off drafting anomaly and now confirmed a real, parametrized part feature — matches the reference DXF
exactly (0.0 mm on every vertex); it is exact geometry (not the cassette types' approximation) and gets no
`_approx` filename suffix. `L2 != L3` has no confirmed geometry (no second sample exists to derive one) and
is rejected as a row-level error rather than guessed at. **Read `SPEC.md` before implementing anything** —
it is the authoritative design doc, produced through a detailed interview with the user and inspection of
the sample files, and takes precedence over the summary below if the two ever disagree.

### CLI and output

`param-dxf <input.xlsx> [-o OUTPUT_DIR] [--with-labels] [--multiply-qty] [--gap MM]`
accepts a workbook with exactly one worksheet and exports one DWG 2018 via
ODA File Converter (SPEC §6–§8, §12). All accepted parts are placed left to
right in row order, with a 10 mm gap by default and no nesting or rotation.
The file is named `<workbook>[_approx].dwg`; only cassettes have the `_approx`
suffix and mandatory warning text. `--multiply-qty` adds copies to the same
DWG for откос and cassettes, not АКП. For откос the CLI also writes
`<workbook>_with_area.xlsx` when the area column is present.

### Module layout (`src/param_dxf/`)

- `types_registry.py`, `models.py`, `parser.py`: recognize types by normalized
  dimension headers, enforce the one-worksheet rule, apply column-specific
  inheritance and `изготовлено` filtering, and diagnose row/sheet errors (§2–§3, §8).
- `profiles.py`, `akp.py`, `bend_allowance.py`: build the per-type flat patterns.
  Cassette dimensions approximate a flat pattern without bend allowance (§4–§5).
- `geometry.py`: bounds, `row_offsets` for translation-only placement, contour
  and bend transforms, label positioning, and shoelace area.
- `profile_writer.py`, `dwg_writer.py`: populate one modelspace with the
  appropriate layers and labels (§6), then publish via ODA without replacing
  previous output on failure. `naming.py` handles filenames and transliteration.
- `cli.py`, `report.py`, `area_writeback.py`: coordinate conversion, report the
  actual output, and write откос area per input row without modifying the source.

`tests/test_cli.py` and `tests/test_akp.py` cover consolidated exports and
run real DWG round trips when ODA is available. The parser and geometry golden
tests use `tests/fixtures/`; `296.xlsx` is a negative test, not an откос example.
Folder batching, nesting, and bend-allowance calculation are out of scope
(SPEC §11).

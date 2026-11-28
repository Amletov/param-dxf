# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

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

- **Language/tooling**: Python 3.10+, packaged with `setuptools` (`pyproject.toml`), source under
  `src/param_dxf/`. A local virtualenv lives in `.venv/`. Install with `pip install -e ".[dev]"` (add the
  `render` extra for `scripts/render.py`'s matplotlib dependency).
- **Run tests**: `pytest` (or `python -m pytest`) from the repo root; config is in `pyproject.toml`
  (`testpaths = ["tests"]`).
- **Visual QA**: `scripts/render_akp.py` renders АКП DWG. `scripts/render.py` renders reference DXF.
  Both require the `render` extra.
- **CLI**: `param-dxf <input.xlsx> [-o OUTPUT_DIR] [--with-labels] [--multiply-qty] [--gap MM]`.
  Exports one DWG 2018 via ODA File Converter for a single-worksheet workbook (SPEC §6–§8, §12).
  It places the parts side by side with a 10 mm gap by default and no nesting. Cassette drawings get
  `_approx`; `--multiply-qty` adds copies to the same DWG for cassettes and откос. For откос, the CLI also
  writes `<input>_with_area.xlsx` when the area column is present. See SPEC §8 for warnings and exit codes.
- **Implemented** (module layout under `src/param_dxf/`):
  - `types_registry.py` — product-type signature registry; each type's
    dimension columns carry their own `inheritable` flag (plus an `unconfirmed` flag for values not yet
    backed by real data/user sign-off — still set for `otkos`'s six non-`К`/`J` columns, only one sample row
    exists; `К`/`J` are `inheritable=True` with no `unconfirmed` flag, confirmed by the technologist);
    homoglyph-normalized header matching (Cyrillic/Latin look-alikes) for signature detection.
  - `models.py` — the normalized output shape: `Part`, `SheetMeta`, `SheetResult`, `WorkbookResult`.
  - `parser.py` — XLSX → list of `Part`s: header-row/type detection, column-wise value inheritance,
    raw-cell end-of-data detection, the one-worksheet rule, and SPEC §8 row/sheet-level errors (including
    `otkos`'s `L2 != L3` rejection, SPEC §4.3.1). No geometry or CAD output.
  - `bend_allowance.py` — the SPEC §5/§10.1 extension point (`BendAllowanceMethod` protocol, interface
    only); `NoBendAllowance` (always 0 reduction) is wired in everywhere for v1.
  - `geometry.py` — type-agnostic `Profile` (contour + bend lines); `mirror_profile` (SPEC §6 `Лев/Прав`),
    `row_offsets`/`translate_profile` (SPEC §12 placement without rotation);
    `polygon_area` (shoelace, `otkos`'s area writeback);
    `polygon_centroid`/`point_in_polygon`/`label_anchor`/`bounding_box` (SPEC §6/§7/§12: where to center a
    text label on a possibly-concave contour, and the part's footprint).
  - `profiles.py` — per-type profile builders: `cassette_3`/`cassette_4` sum outer face dimensions
    directly into an L×W rectangle with N−1 bend lines (SPEC §4.2/§4.4's confirmed v1 simplification).
    `otkos` builds a stepped ("Г"-shaped) contour with a far-end insert from a technologist DXF sample —
    `К`/`J` are read straight from the row (SPEC §4.3.1), not a config constant, since both are confirmed
    to vary per order — see SPEC §4.3/§4.3.1 for the formula.
  - `akp.py` — left, right and top profiles with cuts, grooves, holes and marking positions (§4.5).
  - `profile_writer.py` — draws откос and cassettes on `CUT`/`BEND`/`TEXT`, with the cassette approximation
    marker and optional labels. `dwg_writer.py` builds the shared R2018 document, draws АКП on its own layers,
    and atomically publishes via ODA File Converter.
  - `naming.py` — workbook-based DWG filenames (§7) and transliteration for откос and cassette labels.
  - `area_writeback.py` — writes `otkos`'s computed area into an output copy of the workbook's "Площадь
    изделия" column (mm² → m², rounded to 3dp); never touches the input file. Keyed by row, so unaffected
    by `--multiply-qty`.
  - `report.py` — formats row, sheet, workbook and export diagnostics and reports the actual DWG written.
  - `cli.py` — runs parsing, profile building, side-by-side placement, one DWG write and area writeback.
  - Tests: `tests/test_types_registry.py`, `tests/test_parser_rules.py`, `tests/test_parser_golden.py`
    (frozen parser output for `tests/fixtures/*.xlsx`, reviewed and confirmed by the user — see its
    docstring; `otkos_stepped.xlsx` is the new technologist sample, `296.xlsx` is kept only to prove it's
    correctly unrecognized now), `tests/test_bend_allowance.py`, `tests/test_geometry.py`,
    `tests/test_profiles.py` (synthetic profile cases, including `otkos`), `tests/test_geometry_golden.py`
    (frozen contour/bend-line table for all 23 rows of `298.xlsx`/`299.xlsx`, reviewed and confirmed by the
    user — see its docstring; `otkos` geometry is tested elsewhere, not here), `tests/test_profile_writer.py`,
    `tests/test_akp.py`, `tests/test_cli.py` (including area writeback), and `tests/test_cli_error_levels.py`.
- **Not implemented**: the bend-allowance deduction method itself (SPEC §5/§10.1 — the one remaining open
  architectural question), folder/multi-xlsx batch processing or nesting (SPEC §11), and `otkos` geometry
  for `L2 != L3` (SPEC §4.3.1 — deliberately rejected as a row-level error).

## Purpose

`param-dxf` converts an XLSX order workbook into one DWG cutting/bend
drawing for standard sheet-metal parts (`input xlsx/*.xlsx`, with reference technical drawings in
`input xlsx/*.png`).

## Key confirmed decisions (see SPEC.md for full detail)

- **Product type detection**: by the *set* of recognized dimension columns found in the header row (e.g.
  `А1`+`В1`+`В2`+`L1`+`L2`+`L3`+`К`+`J` → `otkos`; `А`+`Б`+`В`+`L` → `cassette_3`; `Г`+`А`+`Б`+`В`+`L` →
  `cassette_4`), not by sheet name. A workbook contains exactly one worksheet (SPEC §2).
- **Value inheritance**: a blank cell repeats the nearest non-blank cell above it in the same column, top to
  bottom, regardless of the `№` grouping. `Кол-во` blank = 1. End of data = first row that is fully blank in
  the raw (pre-inheritance) cells (SPEC §3).
- **v1 geometry mode**: every product type is treated as an already-flat pattern — table values are
  substituted directly into a per-type profile template, with **no bend-allowance calculation** in v1. This
  is known-accurate for `otkos` and a deliberate simplification for `cassette_3`/`cassette_4` (their `А`/`Б`/
  `В`/`Г` are confirmed to be *outer dimensions of the finished bent section, 90° angles* — i.e. technically
  not a flat pattern — until a bend-allowance method is chosen) (SPEC §4).
- **Bend allowance**: material/thickness and bend radius are config values per product type / tooling config
  (not read from the sheet, not derived from `Цвет`). The actual deduction **method** (K-factor, bend
  deduction table, etc.) is intentionally left unchosen — build only the extension point, no default
  implementation, until decided (SPEC §5, the one remaining open architectural question).
- **DWG output**: `<workbook>[_approx].dwg`, millimetres, preserving each type's layers and marking rules
  (SPEC §6–§7). `Лев/Прав` mirrors the geometry as before. Identical rows stay separate in the drawing.
- **Placement and quantity** (SPEC §12): one row of parts, no nesting or rotation; `--gap` defaults to
  10 mm. The default is one part per accepted row, with opt-in copies for откос and cassettes.
- **Error handling**: missing required dimension → skip row with a warning; non-numeric value in a dimension
  cell → treat as a corrupted file, abort the whole sheet; zero/negative dimension value → always an error,
  even in optional columns; unrecognized column signature → no export; `otkos` rows with `L2 != L3` →
  skip row with a warning, no confirmed geometry for that case
  (SPEC §8, §4.3.1).
- **v1 scope**: single xlsx file per run (no folder/batch mode), no parsing geometry out of the embedded
  PNGs, no nesting or packing optimization — see SPEC §11 for
  the full out-of-scope list.

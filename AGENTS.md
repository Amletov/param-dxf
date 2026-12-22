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

**Read [SPEC.md](SPEC.md) before implementing anything.** It defines the
supported right, left and top АКП variants and the workflow for adding new
parts from reference XLSX and DWG pairs.

- `types_registry.py`, `models.py`, `parser.py`: match normalized dimension
  headers, validate the single worksheet, and filter `изготовлено` rows.
- `akp.py`, `geometry.py`: build and validate the flat patterns, and calculate
  placement offsets without rotating the parts.
- `conversion.py`, `dwg_writer.py`, `report.py`: prepare one document shared by
  CLI and GUI, publish the DWG or DXF, and report the result.
- `gui.py`, `preview.py`, `label_strokes.py`: desktop preview and ArtCAM
  stroke labels.

`tests/test_akp.py` compares all three variants with measured reference geometry
and runs real DWG round trips when ODA File Converter is available.

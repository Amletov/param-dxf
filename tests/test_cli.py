"""Workbook-level DWG export and CLI options."""

from pathlib import Path

import openpyxl
import pytest

from param_dxf import dwg_writer
from param_dxf.cli import build_parser, main


def test_cli_defaults():
    args = build_parser().parse_args(["order.xlsx"])
    assert args.output_dir == Path(".")
    assert args.gap == 10.0
    assert not args.with_labels
    assert not args.multiply_qty


@pytest.mark.parametrize("flag", ["--nest", "--sheet-width", "--sheet-length"])
def test_nesting_flags_were_removed(flag, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["order.xlsx", flag])
    assert exc.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize("gap", ["-1", "nan", "inf"])
def test_invalid_gap_is_rejected(gap, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["order.xlsx", f"--gap={gap}"])
    assert exc.value.code == 2
    assert "--gap must be a finite non-negative number" in capsys.readouterr().err


def test_legacy_flags_do_not_change_akp_export(tmp_path, akp_workbook, captured_dwgs):
    book = openpyxl.load_workbook(akp_workbook)
    sheet = book.worksheets[0]
    sheet.cell(row=2, column=9, value="Кол-во")
    sheet.cell(row=3, column=9, value=5)
    book.save(akp_workbook)
    book.close()
    original = akp_workbook.read_bytes()

    ordinary = tmp_path / "ordinary"
    compatible = tmp_path / "compatible"
    assert main([str(akp_workbook), "-o", str(ordinary)]) == 0
    assert (
        main(
            [
                str(akp_workbook),
                "-o",
                str(compatible),
                "--with-labels",
                "--multiply-qty",
            ]
        )
        == 0
    )
    for folder in (ordinary, compatible):
        target = folder / "akp_r.dwg"
        assert list(folder.iterdir()) == [target]
        space = captured_dwgs[target].modelspace()
        assert len(space.query('LWPOLYLINE[layer=="crop"]')) == 1
        (label,) = space.query('MTEXT[layer=="text"]')
        assert label.plain_text() == "Л2/1.9"
    assert akp_workbook.read_bytes() == original


@pytest.mark.parametrize(
    ("name", "headers", "sizes"),
    [
        ("296", ["А", "Н"], [100, 50]),
        ("298", ["А", "Б", "В", "L"], [300, 40, 50, 1000]),
        ("299", ["Г", "А", "Б", "В", "L"], [100, 300, 40, 50, 1000]),
        (
            "otkos_stepped",
            ["А1", "В1", "В2", "L1", "L2", "L3", "К", "J"],
            [165, 205, 330, 1675, 2000, 2000, 40, 30],
        ),
    ],
)
def test_unsupported_workbooks_write_nothing(tmp_path, capsys, name, headers, sizes):
    book = openpyxl.Workbook()
    sheet = book.worksheets[0]
    sheet.append(headers)
    sheet.append(sizes)
    source = tmp_path / f"{name}.xlsx"
    book.save(source)
    book.close()

    output = tmp_path / "output"
    assert main([str(source), "-o", str(output)]) == 1
    assert "SHEET SKIPPED" in capsys.readouterr().out
    assert not output.exists()


def test_missing_oda_is_reported_without_dxf_fallback(
    tmp_path, capsys, monkeypatch, akp_workbook
):
    monkeypatch.setattr(dwg_writer, "configure_oda", lambda: False)
    output = tmp_path / "output"
    assert main([str(akp_workbook), "-o", str(output)]) == 1
    report = capsys.readouterr().out
    assert "DWG EXPORT ERROR: akp_r.dwg: ODA File Converter not found" in report
    assert "Total: 0 DWG file(s) generated, 0 part instance(s) written" in report
    assert not list(output.iterdir())


def test_invalid_output_directory_is_a_reported_export_error(
    tmp_path, capsys, akp_workbook
):
    output = tmp_path / "not-a-directory"
    output.touch()
    assert main([str(akp_workbook), "-o", str(output)]) == 1
    report = capsys.readouterr().out
    assert "DWG EXPORT ERROR: akp_r.dwg:" in report
    assert "Total: 0 DWG file(s) generated" in report

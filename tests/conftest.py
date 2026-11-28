from pathlib import Path

import pytest
from ezdxf.document import Drawing
from openpyxl import Workbook


@pytest.fixture
def local_reference():
    def resolve(name: str) -> Path:
        path = Path(__file__).parent / "fixtures" / name
        if not path.is_file():
            pytest.skip(f"local CAD or workbook reference not installed: {name}")
        return path

    return resolve


@pytest.fixture
def akp_workbook(tmp_path: Path) -> Path:
    path = tmp_path / "akp_r.xlsx"
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.append(["Узел 5", "правый"])
    sheet.append(["маркировка", "A", "B", "C", "D", "E", "F", "высота окна"])
    sheet.append(["Л2/1,9", 2002.5, 1655, 302, 233, 230, 317.5, 1635])
    book.save(path)
    book.close()
    return path


@pytest.fixture
def captured_dwgs(monkeypatch: pytest.MonkeyPatch) -> dict[Path, Drawing]:
    """Capture the document just before the external DWG conversion."""
    written: dict[Path, Drawing] = {}

    def capture(doc: Drawing, target: Path) -> None:
        assert target not in written, "the same output was exported more than once"
        written[target] = doc
        target.touch()

    monkeypatch.setattr("param_dxf.conversion.write_dwg", capture)
    return written

import sys
from pathlib import Path
from zipfile import ZipFile

from scripts import build_gui


def test_windows_build_archives_exe_and_dependencies(tmp_path, monkeypatch):
    dist = tmp_path / "каталог сборки"
    name = f"{build_gui.APP_NAME}-{build_gui.__version__}"
    monkeypatch.setattr(build_gui, "_ROOT", tmp_path)
    monkeypatch.setattr(build_gui.platform, "system", lambda: "Windows")
    monkeypatch.setattr(build_gui.platform, "machine", lambda: "AMD64")
    monkeypatch.setattr(sys, "argv", ["build_gui.py", "--dist-dir", str(dist)])
    calls = []

    def run(command, *, cwd, check):
        assert cwd == tmp_path and check
        assert command[:3] == [sys.executable, "-m", "PyInstaller"]
        assert command[command.index("--distpath") + 1] == str(dist)
        assert Path(command[-1]) == tmp_path / "scripts" / "param-dxf.spec"
        calls.append(command)
        bundle = dist / name
        (bundle / "_internal").mkdir(parents=True)
        (bundle / f"{name}.exe").write_bytes(b"exe")
        (bundle / "_internal" / "runtime.dll").write_bytes(b"runtime")

    monkeypatch.setattr(build_gui.subprocess, "run", run)
    assert build_gui.main() == 0
    assert len(calls) == 1
    with ZipFile(dist / f"{name}-windows-x64.zip") as archive:
        assert {item.filename for item in archive.infolist() if not item.is_dir()} == {
            f"{name}/{name}.exe",
            f"{name}/_internal/runtime.dll",
        }
        assert archive.read(f"{name}/_internal/runtime.dll") == b"runtime"

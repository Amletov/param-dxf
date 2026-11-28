"""Build a native desktop bundle on the current operating system."""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from param_dxf import APP_NAME, __version__

_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist-dir", type=Path, default=_ROOT / "dist")
    args = parser.parse_args()
    system = platform.system()
    if system not in {"Windows", "Darwin"}:
        parser.error("build on macOS or Windows")

    windows = system == "Windows"
    if windows and (
        platform.machine().upper() not in {"AMD64", "X86_64"} or sys.maxsize <= 2**32
    ):
        parser.error("build Windows x64 with an x64 Python interpreter")

    dist = args.dist_dir.resolve()
    name = f"{APP_NAME}-{__version__}"
    bundle = dist / name
    output = dist / (f"{name}-windows-x64.zip" if windows else f"{name}.app")
    if bundle.exists() or output.exists():
        parser.error("build destination already exists; choose a fresh --dist-dir")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--distpath",
            str(dist),
            "--workpath",
            str(_ROOT / "build" / "gui"),
            str(_ROOT / "scripts" / "param-dxf.spec"),
        ],
        cwd=_ROOT,
        check=True,
    )
    if windows:
        exe = bundle / f"{name}.exe"
        if not exe.is_file() or not (bundle / "_internal").is_dir():
            raise FileNotFoundError(f"Incomplete Windows bundle: {bundle}")
        with TemporaryDirectory(dir=dist) as staging:
            archive = shutil.make_archive(
                str(Path(staging) / output.stem),
                "zip",
                root_dir=dist,
                base_dir=bundle.name,
            )
            Path(archive).replace(output)
        print(f"Archive: {output}")
    else:
        if not output.is_dir():
            raise FileNotFoundError(f"PyInstaller did not produce {output}")
        print(f"Bundle: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

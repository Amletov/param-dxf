# PyInstaller executes this file and supplies the spec globals.
import sys
from pathlib import Path

from param_dxf import APP_NAME, __version__

src = Path(SPECPATH).parent / "src"
package = src / "param_dxf"
name = f"{APP_NAME}-{__version__}"
display_name = f"{APP_NAME} {__version__}"

version_resource = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    major, minor, patch = map(int, __version__.split("."))
    version = (major, minor, patch, 0)
    version_resource = VSVersionInfo(
        ffi=FixedFileInfo(filevers=version, prodvers=version),
        kids=[
            StringFileInfo(
                [
                    StringTable(
                        "040904B0",
                        [
                            StringStruct("FileDescription", display_name),
                            StringStruct("FileVersion", __version__),
                            StringStruct("ProductName", display_name),
                            StringStruct("ProductVersion", __version__),
                            StringStruct("OriginalFilename", f"{name}.exe"),
                        ],
                    )
                ]
            ),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )

analysis = Analysis(
    [str(package / "gui.py")],
    pathex=[str(src)],
    datas=[(str(package / "_fonts"), "param_dxf/_fonts")],
)
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name=name,
    console=False,
    version=version_resource,
)
bundle = COLLECT(exe, analysis.binaries, analysis.datas, name=name)

if sys.platform == "darwin":
    app = BUNDLE(
        bundle,
        name=f"{name}.app",
        bundle_identifier="org.param-dxf.ParamDXF",
        version=__version__,
        info_plist={
            "CFBundleName": display_name,
            "CFBundleDisplayName": display_name,
            "CFBundleVersion": __version__,
        },
    )

"""Create DWG-ready documents and publish them via ODA File Converter."""

from __future__ import annotations

import logging
import re
import subprocess
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from ezdxf import options  # pyright: ignore[reportPrivateImportUsage]  # documented ezdxf API
from ezdxf import units
from ezdxf.addons import odafc
from ezdxf.document import Drawing
from ezdxf.filemanagement import new
from ezdxf.layouts.layout import Modelspace

from param_dxf.akp import COUNTERSINK_RADIUS, HOLE_RADIUS, AkpPattern
from param_dxf.geometry import Point, bounding_box

_MAC_ODA = Path("/Applications/ODAFileConverter.app/Contents/MacOS/ODAFileConverter")
_DWG_VERSION = "R2018"
_MARKING_HEIGHT_MM = 30.0
_LAYERS = {"crop": 1, "dast": 6, "hole": 3, "potay": 5, "text": 7}
_LOG = logging.getLogger(__name__)
_TXT_LABEL = re.compile(r"[ -~А-Яа-я]+")
_ISO_LABEL = re.compile(r"[ -~А-Яа-яЁё]+")
STROKE_FONTS = {"LabelTXT": "txt.shx", "LabelISO": "GENISO.SHX"}


def label_style(text: str) -> str:
    """Use TXT for workshop labels and preserve characters outside its alphabet."""
    if _TXT_LABEL.fullmatch(text):
        return "LabelTXT"
    if _ISO_LABEL.fullmatch(text):
        return "LabelISO"
    return "LabelUnicode"


def configure_oda() -> bool:
    """Respect ezdxf's configured converter or PATH, then try the macOS app."""
    if not odafc.is_installed() and sys.platform == "darwin" and _MAC_ODA.is_file():
        options.set("odafc-addon", "unix_exec_path", str(_MAC_ODA))
    return odafc.is_installed()


def build_akp_document(pattern: AkpPattern, marking: str) -> Drawing:
    return build_akp_drawing([(pattern, marking)])


def new_drawing(points: Iterable[Point]) -> Drawing:
    """Create an R2018 document in millimetres framed around the cut contours."""
    doc = new(_DWG_VERSION, units=units.MM)
    doc.header["$MEASUREMENT"] = 1
    for style, font in STROKE_FONTS.items():
        doc.styles.add(style, font=font)
    doc.styles.add("LabelUnicode", font="arial.ttf")
    xmin, ymin, xmax, ymax = bounding_box(list(points))
    doc.set_modelspace_vport(
        height=max(xmax - xmin, ymax - ymin) * 1.12,
        center=((xmin + xmax) / 2, (ymin + ymax) / 2),
    )
    return doc


def build_akp_drawing(items: Sequence[tuple[AkpPattern, str]]) -> Drawing:
    """Draw one or more already positioned АКП parts in a shared modelspace."""
    doc = new_drawing(point for pattern, _ in items for point in pattern.contour)
    space = doc.modelspace()
    for layer, color in _LAYERS.items():
        doc.layers.add(layer, color=color)
    for pattern, marking in items:
        _draw_akp(space, pattern, marking)
    return doc


def _draw_akp(space: Modelspace, pattern: AkpPattern, marking: str) -> None:
    space.add_lwpolyline(
        pattern.contour, format="xy", close=True, dxfattribs={"layer": "crop"}
    )
    for path in pattern.grooves:
        attrs = {"layer": "dast"}
        if len(path) == 2:
            space.add_line(*path, dxfattribs=attrs)
        else:
            space.add_lwpolyline(path, format="xy", dxfattribs=attrs)
    for center in pattern.holes:
        space.add_circle(center, HOLE_RADIUS, dxfattribs={"layer": "hole"})
    for center in pattern.countersinks:
        space.add_circle(center, COUNTERSINK_RADIUS, dxfattribs={"layer": "potay"})
    label = re.sub(r"(?<=\d),(?=\d)", ".", " ".join(marking.split()))
    style = label_style(label)
    label = label.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")
    space.add_mtext(
        label,
        dxfattribs={
            "layer": "text",
            "style": style,
            "insert": pattern.marking_origin,
            "text_direction": (*pattern.marking_direction, 0),
            "char_height": _MARKING_HEIGHT_MM,
            "attachment_point": 1,
        },
    )


def write_dwg(doc: Drawing, output: Path) -> None:
    if not configure_oda():
        _LOG.warning("ODA not found")
        raise OSError(
            "ODA File Converter not found; install it or configure ezdxf's odafc-addon"
        )
    start = perf_counter()
    _LOG.info("ODA found; invoking converter")
    # Never remove or replace a previous output until the converter succeeds.
    with TemporaryDirectory(prefix=".param-dxf-", dir=output.parent) as staging:
        # The converter need not handle the production filename's Cyrillic mark.
        staged = Path(staging) / "drawing.dwg"
        try:
            odafc.export_dwg(doc, staged, version=_DWG_VERSION)
        except (odafc.ODAFCError, subprocess.SubprocessError) as exc:
            _LOG.warning("ODA invocation failed (%s)", type(exc).__name__)
            raise OSError(f"ODA File Converter failed: {exc}") from exc
        if not staged.is_file():
            raise OSError("ODA File Converter did not produce a DWG R2018 file")
        with staged.open("rb") as stream:
            if stream.read(6) != b"AC1032":
                raise OSError("ODA File Converter did not produce a DWG R2018 file")
        staged.replace(output)
    _LOG.info("ODA export verified in %.2fs", perf_counter() - start)

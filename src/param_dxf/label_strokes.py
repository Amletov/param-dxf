"""Convert generated CAD labels to single-stroke polylines for ArtCAM."""

from functools import cache
from pathlib import Path

from ezdxf.addons.drawing.frontend import Frontend
from ezdxf.addons.drawing.properties import RenderContext
from ezdxf.addons.drawing.recorder import PathRecord, Recorder
from ezdxf.document import Drawing
from ezdxf.entities.mtext import MText
from ezdxf.entities.text import Text
from ezdxf.fonts import fonts
from ezdxf.fonts.font_face import FontFace

_CURVE_TOLERANCE_MM = 0.02


class UnsupportedStrokeGlyphs(ValueError):
    """The bundled stroke font cannot draw one or more label characters."""


@cache
def stroke_font_face() -> FontFace:
    fonts.font_manager.scan_folder(Path(__file__).with_name("_fonts"))
    return fonts.find_font_face("lc_opengost-ar.lff")


def convert_labels_to_strokes(document: Drawing) -> None:
    modelspace = document.modelspace()
    labels = [
        entity
        for entity in modelspace.query("TEXT MTEXT")
        if isinstance(entity, (Text, MText))
    ]
    if not labels:
        return

    face = stroke_font_face()
    font = fonts.font_manager.get_lff_glyph_cache(face.filename).font
    for label in labels:
        text = (
            label.plain_text(fast=False)
            if isinstance(label, MText)
            else label.plain_text()
        )
        if any(ord(char) > 32 and font.get(ord(char)) is None for char in text):
            raise UnsupportedStrokeGlyphs

    recorder = Recorder()
    context = RenderContext(document)
    for label in labels:
        context.fonts[label.dxf.style.casefold()] = face
    # Let the same renderer as the preview apply TEXT alignment and MTEXT rotation.
    Frontend(context, recorder).draw_entities(labels)
    rendered = set()
    for record, properties in recorder.player().recordings():
        if not isinstance(record, PathRecord):
            raise ValueError("Expected a stroke path when rendering a label")
        for stroke in record.path.sub_paths():
            points = list(stroke.flattening(_CURVE_TOLERANCE_MM))
            if len(points) < 2:
                continue
            closed = points[0] == points[-1]
            modelspace.add_lwpolyline(
                points[:-1] if closed else points,
                close=closed,
                dxfattribs={"layer": properties.layer},
            )
            rendered.add(properties.handle)

    if any(label.dxf.handle not in rendered for label in labels):
        raise ValueError("A label produced no stroke geometry")
    for label in labels:
        modelspace.delete_entity(label)

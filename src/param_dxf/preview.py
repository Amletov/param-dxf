"""Render the actual export modelspace as a portable, zoomable preview."""

import logging
from time import perf_counter

from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration
from ezdxf.addons.drawing.frontend import Frontend
from ezdxf.addons.drawing.properties import Properties, RenderContext
from ezdxf.addons.drawing.recorder import Player, Recorder
from ezdxf.document import Drawing
from ezdxf.entities.dxfgfx import DXFGraphic

from param_dxf.dwg_writer import STROKE_FONTS
from param_dxf.label_strokes import stroke_font_face

BACKGROUND = "#17212b"
LAYER_COLORS = {
    "cut": "#e4edf6",
    "crop": "#e4edf6",
    "bend": "#ffbd66",
    "dast": "#ffbd66",
    "hole": "#75d6ff",
    "potay": "#f39fd0",
    "text": "#a7ecc5",
}
_LOG = logging.getLogger(__name__)


def _preview_color(entity: DXFGraphic, properties: Properties) -> None:
    properties.color = LAYER_COLORS.get(entity.dxf.layer.casefold(), "#e4edf6")


def render_preview(document: Drawing) -> Player:
    start = perf_counter()
    _LOG.info("Rendering vector preview")
    backend = Recorder()
    config = Configuration(
        background_policy=BackgroundPolicy.CUSTOM,
        custom_bg_color=BACKGROUND,
        min_lineweight=0.35,
    )
    context = RenderContext(document)
    for style, filename in STROKE_FONTS.items():
        if (
            document.styles.has_entry(style)
            and document.styles.get(style).dxf.font.casefold() == filename.casefold()
        ):
            context.fonts[style.casefold()] = stroke_font_face()
    frontend = Frontend(context, backend, config)
    frontend.push_property_override_function(_preview_color)
    frontend.draw_layout(document.modelspace())
    player = backend.player()
    _LOG.info(
        "Preview rendered in %.2fs (%d primitives)",
        perf_counter() - start,
        len(player.records),
    )
    return player

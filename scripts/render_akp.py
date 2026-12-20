#!/usr/bin/env python3
"""Render an АКП DWG: a layout overview and, for one part, end details."""

from __future__ import annotations

import argparse
from pathlib import Path

from ezdxf import units
from ezdxf.addons import odafc
from ezdxf.document import Drawing
from ezdxf.layouts import Modelspace
from ezdxf.path import make_path
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Polygon

from param_dxf.dwg_writer import configure_oda

_CUT = "#15243a"
_GROOVE = "#9333a5"
_HOLE = "#00845d"
_POTAY = "#0065c2"
_LEGEND = [
    Line2D([], [], color=_CUT, label="Рез · crop"),
    Line2D([], [], color=_GROOVE, linestyle="--", label="Фрезеровка / гиб · dast"),
    Line2D([], [], color=_HOLE, marker="o", linestyle="", label="Отверстия · hole"),
    Line2D(
        [], [], color=_POTAY, marker="o", mfc="white", linestyle="", label="Потай Ø10"
    ),
]


def _draw(
    ax: Axes, space: Modelspace, contours: list[list[tuple[float, float]]]
) -> None:
    ax.set_aspect("equal", adjustable="box")
    ax.set_axisbelow(True)
    ax.grid(color="#e5ebf3", linewidth=0.7)
    ax.set_xlabel("X, мм")
    ax.set_ylabel("Y, мм")
    ax.tick_params(colors="#536377")
    for spine in ax.spines.values():
        spine.set_color("#acbacc")
    for contour in contours:
        ax.add_patch(
            Polygon(
                contour, facecolor="#f1f6fd", edgecolor=_CUT, linewidth=1.5, zorder=2
            )
        )
    for groove in space.query('LWPOLYLINE LINE[layer=="dast"]'):
        points = (
            list(groove.get_points("xy"))
            if groove.dxftype() == "LWPOLYLINE"
            else [groove.dxf.start, groove.dxf.end]
        )
        ax.plot(
            [p[0] for p in points],
            [p[1] for p in points],
            "--",
            color=_GROOVE,
            linewidth=1.1,
            zorder=3,
        )
    for layer, color, zorder in (("potay", _POTAY, 4), ("hole", _HOLE, 5)):
        for hole in space.query(f'CIRCLE[layer=="{layer}"]'):
            ax.add_patch(
                Circle(
                    hole.dxf.center.xy,
                    hole.dxf.radius,
                    facecolor="none" if layer == "potay" else "white",
                    edgecolor=color,
                    linewidth=1,
                    zorder=zorder,
                )
            )
    for label in space.query('MTEXT[layer=="text"]'):
        ax.text(
            label.dxf.insert.x,
            label.dxf.insert.y,
            label.plain_text(),
            rotation=label.get_rotation(),
            va="bottom",
            ha="left",
            color=_CUT,
            fontsize=9 * label.dxf.char_height / 30,
            clip_on=True,
        )


def render(dwg: Path) -> tuple[Path, ...]:
    if not configure_oda():
        raise OSError("ODA File Converter is required to render the DWG")
    return render_document(odafc.readfile(dwg), dwg)


def render_document(doc: Drawing, dwg: Path) -> tuple[Path, ...]:
    if doc.units != units.MM:
        raise ValueError("expected a generated DWG in millimetres")
    space = doc.modelspace()
    contours = [
        [(point.x, point.y) for point in make_path(outline).flattening(0.02)]
        for outline in space.query('LWPOLYLINE[layer=="crop"]')
    ]
    if not contours:
        raise ValueError("expected at least one crop contour")
    xs, ys = zip(*(point for contour in contours for point in contour))
    xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
    width, height = xmax - xmin, ymax - ymin
    legend = _LEGEND if space.query('CIRCLE[layer=="potay"]') else _LEGEND[:3]
    single_part = len(contours) == 1
    if single_part:
        mark = next(iter(space.query('MTEXT[layer=="text"]'))).plain_text()
        header = f"АКП · {mark}"
        title = "Развёртка целиком"
    else:
        header = "АКП · общий чертёж"
        title = f"Деталей: {len(contours)}"

    overview = dwg.with_name(f"{dwg.stem}_overview.png")
    if single_part:
        size = (7, 11) if height >= width else (12, 7)
    elif width > 2 * height:
        size = (16, 5)
    else:
        size = (10, min(19, max(11, 7 * (height / width) ** 0.5)))
    fig = Figure(figsize=size, dpi=180)
    FigureCanvasAgg(fig)
    fig.suptitle(f"{header}\n{title}", fontsize=16, y=0.97)
    ax = fig.add_subplot()
    _draw(ax, space, contours)
    ax.set_xlim(xmin - 45, xmax + 45)
    ax.set_ylim(ymin - 55, ymax + 55)
    fig.subplots_adjust(top=0.89, bottom=0.13)
    fig.legend(handles=legend, loc="lower center", ncols=2, bbox_to_anchor=(0.5, 0.042))
    fig.savefig(overview, facecolor="white")
    if not single_part:
        return (overview,)

    details = dwg.with_name(f"{dwg.stem}_details.png")
    fig = Figure(figsize=(13, 6.8), dpi=180)
    FigureCanvasAgg(fig)
    fig.suptitle(f"{header} · торцы крупным планом", fontsize=16, y=0.965)
    first, second = fig.subplots(1, 2)
    if width > height:
        span = min(450, width / 2)
        views = (
            (first, "Левый торец", (xmin - 35, xmin + span), (ymin - 26, ymax + 26)),
            (second, "Правый торец", (xmax - span, xmax + 35), (ymin - 26, ymax + 26)),
        )
    else:
        span = min(470, height / 2)
        limits_x = (xmin - 26, xmax + 26)
        views = (
            (first, "Верхний торец", limits_x, (ymax - span, ymax + 35)),
            (second, "Нижний торец", limits_x, (ymin - 35, ymin + min(280, span))),
        )
    for ax, title, limits_x, limits_y in views:
        _draw(ax, space, contours)
        ax.set_title(title, fontsize=12)
        ax.set_xlim(*limits_x)
        ax.set_ylim(*limits_y)
    fig.subplots_adjust(left=0.08, right=0.98, bottom=0.17, top=0.88, wspace=0.20)
    fig.legend(
        handles=legend,
        loc="lower center",
        ncols=len(legend),
        bbox_to_anchor=(0.5, 0.035),
    )
    fig.savefig(details, facecolor="white")
    return overview, details


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dwg", type=Path)
    for image in render(parser.parse_args().dwg):
        print(f"Wrote {image}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Render a DXF file to a PNG image, so generated geometry can be checked by eye.

Usage:
    python scripts/render.py path/to/drawing.dxf [path/to/output.png] [--dpi 200]

Requires the "render" extra: pip install -e ".[render]"
"""

from __future__ import annotations

import argparse
from pathlib import Path

import ezdxf
import matplotlib.pyplot as plt
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend


def render(dxf_path: Path, png_path: Path, dpi: int = 200) -> None:
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    fig = plt.figure()
    ax = fig.add_axes((0, 0, 1, 1))
    # Hide ticks/spines without ax.set_axis_off(): that call also disables the
    # axes background patch, which drops ezdxf's dark viewport fill and leaves
    # its light-on-dark line colors invisible against the blank white figure.
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)
    context = RenderContext(doc)
    backend = MatplotlibBackend(ax)
    Frontend(context, backend).draw_layout(msp, finalize=True)
    fig.savefig(png_path, dpi=dpi)
    plt.close(fig)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dxf", type=Path, help="Input DXF file")
    parser.add_argument(
        "png",
        type=Path,
        nargs="?",
        default=None,
        help="Output PNG path (default: input path with .png extension)",
    )
    parser.add_argument("--dpi", type=int, default=200, help="Output resolution (default: 200)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    png_path = args.png or args.dxf.with_suffix(".png")
    render(args.dxf, png_path, args.dpi)
    print(f"Wrote {png_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

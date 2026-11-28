#!/usr/bin/env python3
"""One-off DXF comparison tool — NOT part of the converter.

Compares a reference DXF (e.g. a technologist-supplied sample) against a
candidate DXF (e.g. our generated output) and prints what differs:
bounding box, vertex count, perimeter, bend lines (count + coordinates),
layers, entity-type counts. Alignment is a pure translation to a reference
corner (each file's own CUT-layer bounding-box min corner) — no rotation or
mirroring is attempted, so a genuinely mirrored/rotated pair will show up as
a large mismatch, which is itself useful information.

Usage:
    python scripts/compare_dxf.py reference.dxf candidate.dxf \\
        [--tolerance MM] \\
        [--ref-cut-layer NAME] [--ref-bend-layer NAME] \\
        [--cand-cut-layer NAME] [--cand-bend-layer NAME] \\
        [--plot overlay.png]

Defaults assume comparing the technologist's exampledtf.dxf (layers
`crop`/`dust`) against our own output (layers `CUT`/`BEND`).

`--plot` needs the `render` extra (matplotlib) — same as scripts/render.py.
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from pathlib import Path

import ezdxf

Point = tuple[float, float]


def entity_segments(entity) -> list[tuple[Point, Point]]:
    """(start, end) pairs for one LINE/POLYLINE/LWPOLYLINE entity."""
    kind = entity.dxftype()
    if kind == "LINE":
        s, e = entity.dxf.start, entity.dxf.end
        return [((s.x, s.y), (e.x, e.y))]
    if kind == "POLYLINE":
        pts = [(v.dxf.location.x, v.dxf.location.y) for v in entity.vertices]
        segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        if entity.is_closed and len(pts) > 1:
            segs.append((pts[-1], pts[0]))
        return segs
    if kind == "LWPOLYLINE":
        pts = [(p[0], p[1]) for p in entity.get_points()]
        segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        if entity.closed and len(pts) > 1:
            segs.append((pts[-1], pts[0]))
        return segs
    return []


def layer_segments(doc, layer: str) -> list[tuple[Point, Point]]:
    segments: list[tuple[Point, Point]] = []
    for entity in doc.modelspace().query(f'*[layer=="{layer}"]'):
        segments.extend(entity_segments(entity))
    return segments


def segment_vertices(segments: list[tuple[Point, Point]]) -> list[Point]:
    """Deduplicated vertex list from a set of segments, order-preserving."""
    seen: list[Point] = []
    for p1, p2 in segments:
        for p in (p1, p2):
            if not any(math.isclose(p[0], q[0]) and math.isclose(p[1], q[1]) for q in seen):
                seen.append(p)
    return seen


def perimeter(segments: list[tuple[Point, Point]]) -> float:
    return sum(math.dist(p1, p2) for p1, p2 in segments)


def bounding_box(points: list[Point]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def translate(points: list[Point], dx: float, dy: float) -> list[Point]:
    return [(x + dx, y + dy) for x, y in points]


def translate_segments(
    segments: list[tuple[Point, Point]], dx: float, dy: float
) -> list[tuple[Point, Point]]:
    return [((p1[0] + dx, p1[1] + dy), (p2[0] + dx, p2[1] + dy)) for p1, p2 in segments]


@dataclass
class FileGeometry:
    label: str
    cut_segments: list[tuple[Point, Point]]
    bend_segments: list[tuple[Point, Point]]
    layers: set[str]
    entity_counts: dict[str, int]

    @property
    def cut_vertices(self) -> list[Point]:
        return segment_vertices(self.cut_segments)


def swap_xy_segments(segments: list[tuple[Point, Point]]) -> list[tuple[Point, Point]]:
    return [((p1[1], p1[0]), (p2[1], p2[0])) for p1, p2 in segments]


def load_geometry(
    path: Path, cut_layer: str, bend_layer: str, label: str, transpose: bool = False
) -> FileGeometry:
    doc = ezdxf.readfile(path)
    layers = {layer.dxf.name for layer in doc.layers}
    entity_counts: dict[str, int] = {}
    for entity in doc.modelspace():
        entity_counts[entity.dxftype()] = entity_counts.get(entity.dxftype(), 0) + 1

    cut_segments = layer_segments(doc, cut_layer)
    bend_segments = layer_segments(doc, bend_layer)

    if transpose:
        cut_segments = swap_xy_segments(cut_segments)
        bend_segments = swap_xy_segments(bend_segments)

    # Align to this file's own CUT bounding-box min corner (SPEC.md-agnostic:
    # a pure translation, no rotation/mirroring — see module docstring).
    anchor_x, anchor_y, _, _ = bounding_box(segment_vertices(cut_segments))
    cut_segments = translate_segments(cut_segments, -anchor_x, -anchor_y)
    bend_segments = translate_segments(bend_segments, -anchor_x, -anchor_y)

    return FileGeometry(label, cut_segments, bend_segments, layers, entity_counts)


def nearest(point: Point, candidates: list[Point]) -> tuple[Point, float]:
    best = min(candidates, key=lambda c: math.dist(point, c))
    return best, math.dist(point, best)


def fmt_pt(p: Point) -> str:
    return f"({p[0]:.1f}, {p[1]:.1f})"


def compare(ref: FileGeometry, cand: FileGeometry, tolerance: float) -> None:
    def flag(diff: float) -> str:
        return "  " if diff <= tolerance else "  <-- MISMATCH"

    print(f"=== {ref.label}  vs  {cand.label}  (tolerance {tolerance} mm) ===\n")

    print("-- Layers --")
    print(f"  {ref.label}: {sorted(ref.layers)}")
    print(f"  {cand.label}: {sorted(cand.layers)}")
    only_ref = ref.layers - cand.layers
    only_cand = cand.layers - ref.layers
    if only_ref:
        print(f"  only in {ref.label}: {sorted(only_ref)}")
    if only_cand:
        print(f"  only in {cand.label}: {sorted(only_cand)}")

    print("\n-- Entity types (whole file) --")
    types = sorted(set(ref.entity_counts) | set(cand.entity_counts))
    for t in types:
        r, c = ref.entity_counts.get(t, 0), cand.entity_counts.get(t, 0)
        marker = "" if r == c else "  <-- MISMATCH"
        print(f"  {t:12s} {ref.label}={r:<4d} {cand.label}={c:<4d}{marker}")

    print("\n-- CUT: bounding box (after corner alignment) --")
    rx0, ry0, rx1, ry1 = bounding_box(ref.cut_vertices)
    cx0, cy0, cx1, cy1 = bounding_box(cand.cut_vertices)
    rw, rh = rx1 - rx0, ry1 - ry0
    cw, ch = cx1 - cx0, cy1 - cy0
    print(f"  {ref.label}: {rw:.1f} x {rh:.1f} mm")
    print(f"  {cand.label}: {cw:.1f} x {ch:.1f} mm")
    print(f"  diff: {abs(rw - cw):.1f} x {abs(rh - ch):.1f} mm{flag(max(abs(rw - cw), abs(rh - ch)))}")

    print("\n-- CUT: vertex count --")
    print(f"  {ref.label}: {len(ref.cut_vertices)}   {cand.label}: {len(cand.cut_vertices)}")

    print("\n-- CUT: perimeter --")
    rp, cp = perimeter(ref.cut_segments), perimeter(cand.cut_segments)
    print(f"  {ref.label}: {rp:.1f} mm   {cand.label}: {cp:.1f} mm   diff: {abs(rp - cp):.1f} mm{flag(abs(rp - cp))}")

    print(f"\n-- CUT: every {cand.label} vertex vs nearest {ref.label} vertex --")
    for v in cand.cut_vertices:
        nb, d = nearest(v, ref.cut_vertices)
        print(f"  {fmt_pt(v):18s} -> nearest ref {fmt_pt(nb):18s}  dist={d:6.1f}{flag(d)}")

    print(f"\n-- CUT: {ref.label} vertices with no {cand.label} match within tolerance --")
    unmatched = [v for v in ref.cut_vertices if nearest(v, cand.cut_vertices)[1] > tolerance]
    if not unmatched:
        print("  (none)")
    for v in unmatched:
        _, d = nearest(v, cand.cut_vertices)
        print(f"  {fmt_pt(v):18s}  nearest {cand.label} is {d:.1f} mm away")

    print(f"\n-- BEND: segment count --")
    print(f"  {ref.label}: {len(ref.bend_segments)}   {cand.label}: {len(cand.bend_segments)}")

    print(f"\n-- BEND: every {cand.label} segment vs nearest {ref.label} segment (by endpoints) --")
    ref_bend_pts = [p for seg in ref.bend_segments for p in seg]
    for p1, p2 in cand.bend_segments:
        n1, d1 = nearest(p1, ref_bend_pts) if ref_bend_pts else ((0, 0), math.inf)
        n2, d2 = nearest(p2, ref_bend_pts) if ref_bend_pts else ((0, 0), math.inf)
        print(
            f"  {fmt_pt(p1)}-{fmt_pt(p2)}  -> nearest ref endpoints "
            f"{fmt_pt(n1)} (d={d1:.1f}), {fmt_pt(n2)} (d={d2:.1f}){flag(max(d1, d2))}"
        )

    print(f"\n-- BEND: {ref.label} segments (for reference, incl. any not matched above) --")
    for p1, p2 in ref.bend_segments:
        length = math.dist(p1, p2)
        print(f"  {fmt_pt(p1)} -> {fmt_pt(p2)}   length={length:.1f}")


def cluster_points(points: list[Point], gap: float) -> list[list[Point]]:
    """Group points where each is within `gap` of some other point in its
    cluster (single-link clustering) — e.g. a real, localized anomaly forms
    one tight cluster, separate from an unrelated stray point elsewhere on
    the same long part."""
    clusters: list[list[Point]] = []
    for p in points:
        touching = [c for c in clusters if any(math.dist(p, q) <= gap for q in c)]
        if not touching:
            clusters.append([p])
            continue
        merged = [p]
        for c in touching:
            merged.extend(c)
            clusters.remove(c)
        clusters.append(merged)
    return clusters


def plot_overlay(ref: FileGeometry, cand: FileGeometry, tolerance: float, out_path: Path) -> None:
    """Full-shape overview plus one zoomed panel per cluster of reference
    vertices the candidate doesn't reach — reference in red, candidate in
    blue. The overview alone hides a small local divergence (e.g. a corner
    anomaly) on a long, narrow part, so the zoomed panels are what actually
    show it. Needs the `render` extra (matplotlib)."""
    import matplotlib.pyplot as plt

    unmatched = [v for v in ref.cut_vertices if nearest(v, cand.cut_vertices)[1] > tolerance]
    clusters = cluster_points(unmatched, gap=100.0)
    n_panels = 1 + len(clusters)
    fig, axes = plt.subplots(1, n_panels, figsize=(8 * n_panels, 7))
    axes = [axes] if n_panels == 1 else list(axes)
    ax_overview = axes[0]

    def draw(ax, geo: FileGeometry, color: str, cut_style: str, bend_style: str) -> None:
        for i, (p1, p2) in enumerate(geo.cut_segments):
            ax.plot(
                [p1[0], p2[0]], [p1[1], p2[1]], color=color, linestyle=cut_style,
                linewidth=1.8, label=f"{geo.label} CUT" if i == 0 else None,
            )
        for i, (p1, p2) in enumerate(geo.bend_segments):
            ax.plot(
                [p1[0], p2[0]], [p1[1], p2[1]], color=color, linestyle=bend_style,
                linewidth=1.3, label=f"{geo.label} BEND" if i == 0 else None,
            )

    for ax in axes:
        draw(ax, ref, "red", "-", "--")
        draw(ax, cand, "blue", ":", "-.")
        if unmatched:
            xs, ys = zip(*unmatched)
            ax.scatter(xs, ys, color="red", s=70, zorder=5, marker="o", facecolors="none",
                       linewidths=1.8, label="ref-only vertex (>tolerance)" if ax is ax_overview else None)
        ax.set_aspect("equal")
        ax.grid(True, linestyle=":", alpha=0.4)

    ax_overview.set_title(f"{ref.label} (red) vs {cand.label} (blue) — full shape")
    ax_overview.legend(loc="lower center", fontsize=7, ncol=2)

    pad = 60.0
    for ax, cluster in zip(axes[1:], clusters):
        xs = [x for x, _ in cluster]
        ys = [y for _, y in cluster]
        ax.set_xlim(min(xs) - pad, max(xs) + pad)
        ax.set_ylim(min(ys) - pad, max(ys) + pad)
        ax.set_title(f"Zoom: {len(cluster)} ref-only vertex/vertices near {fmt_pt(cluster[0])}")

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--tolerance", type=float, default=1.0, help="mm, default 1.0")
    parser.add_argument("--ref-cut-layer", default="crop")
    parser.add_argument("--ref-bend-layer", default="dust")
    parser.add_argument("--cand-cut-layer", default="CUT")
    parser.add_argument("--cand-bend-layer", default="BEND")
    parser.add_argument(
        "--transpose-candidate",
        action="store_true",
        help="Swap x/y on the candidate before comparing — use when the two "
        "files were built with a different length/width axis convention "
        "(check the raw, non-transposed run's bounding-box diff first).",
    )
    parser.add_argument("--transpose-reference", action="store_true")
    parser.add_argument("--plot", type=Path, help="Save a corner-aligned overlay PNG here (needs matplotlib)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ref = load_geometry(
        args.reference, args.ref_cut_layer, args.ref_bend_layer, "REF", args.transpose_reference
    )
    cand = load_geometry(
        args.candidate, args.cand_cut_layer, args.cand_bend_layer, "CAND", args.transpose_candidate
    )
    compare(ref, cand, args.tolerance)
    if args.plot:
        plot_overlay(ref, cand, args.tolerance, args.plot)
        print(f"\nWrote {args.plot}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

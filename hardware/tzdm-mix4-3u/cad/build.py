#!/usr/bin/env python3
"""Write every generated file from layout.py (KiCad's python + trimesh).

    /usr/bin/python3 hardware/tzdm-mix4-3u/cad/build.py [--renders DIR]

--renders also writes KiCad pictures to DIR. They are for looking at and are not committed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
CAD = Path(__file__).resolve().parent
sys.path[:0] = [str(CAD), str(CAD.parents[1] / 'shared/gen'), str(CAD.parents[1] / 'shared/panel')]
import pcbnew  # noqa: E402

import board_tools as T  # noqa: E402
import exports as X  # noqa: E402
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import panel_art as A  # noqa: E402
from panel import PANEL as FACE  # noqa: E402

PCB, PANEL = CAD / f'{L.VARIANT}.kicad_pcb', CAD / f'{L.VARIANT}-panel.kicad_pcb'
LAYERS = {L.F: pcbnew.F_Cu, L.B: pcbnew.B_Cu}


def draw_board():
    board = T.new_board(L.BOARD_T, L.VARIANT, L.REVISION)
    T.place_parts(board, L.VARIANT, L.positions())
    (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
    T.outline(board, x0, y0, x1, y1)
    tracks, vias = L.copper()
    for net, layer, width, points in tracks:
        T.track(board, net, points, LAYERS[layer], width)
    for net, x, y in vias:
        T.via(board, net, x, y)
    T.gnd_pour(board, x0 + L.POUR_INSET, y0 + L.POUR_INSET, x1 - L.POUR_INSET, y1 - L.POUR_INSET)
    silk(board)
    return board


# Names of the panel parts, each beside or behind its part: (text, x, y, angle)
LABELS = [
    ('IN 1', 5.98, 102.3, 0),
    ('IN 2', 15.72, 102, 0),
    ('IN 3', 25.32, 102.15, 0),
    ('IN 4', 34.8, 102.12, 90),
    ('OUT', 44.48, 102.3, 0),
    ('CV 1', 6.15, 88.35, 90),
    ('CV 2', 15.6, 88.5, 0),
    ('CV 3', 25.35, 88.35, 0),
    ('CV 4', 34.65, 88.2, 0),
    ('MASTER CV', 46.35, 88.42, 90),
    ('LEVEL 1', 9, 25.35, 90),
    ('LEVEL 2', 16.2, 32.25, 90),
    ('LEVEL 3', 25.35, 36.9, 0),
    ('LEVEL 4', 35.4, 32.25, 90),
    ('MASTER LEVEL', 40.2, 29.2, 90),
    ('CV depth 1', 6.2, 54.72, 0),
    ('CV depth 2', 17.42, 74, 90),
    ('CV depth 3', 26.75, 56.88, 0),
    ('CV depth 4', 34.85, 75.32, 0),
    ('MASTER CV depth', 43.18, 54.78, 0),
    ('tzdm-mix4-3u r1', 27.48, 54.3, 0),
]
# Test points are existing pads. A short line leads from the name to its pad: (x, y, angle, line start, line end)
TEST_POINTS = {
    'VCC': (25.58, 91, 0, (23.75, 91.56), (23.43, 91.64)),
    'VEE': (45.3, 19.1, 0, (46.74, 19.95), (46.80, 20.27)),
    '+5V': (10.88, 86.5, 0, (12.41, 85.64), (12.41, 85.26)),
    '-5V': (43.48, 34.5, 0, (41.55, 35.01), (41.23, 35.04)),
    'GND': (39.42, 19.6, 0, (37.50, 19.43), (37.19, 19.43)),
    'VC1': (30.05, 29, 0, (28.24, 29.09), (27.91, 29.09)),
    'VC2': (19.35, 21.8, 0, (20.87, 20.96), (21.19, 19.72)),
    'VC3': (36.25, 47.6, 0, (35.34, 46.74), (35.34, 46.36)),
    'VC4': (48.9, 40.85, 90, (48.04, 40.17), (47.69, 40.17)),
    'VC5': (34.75, 28.2, 0, (36.10, 27.35), (36.10, 26.98)),
    'SUM': (28.52, 85.7, 0, (30.28, 86.52), (30.43, 86.85)),
}


def silk(board):
    rear = pcbnew.B_SilkS
    for text, x, y, angle in LABELS:
        T.text(board, text, x, y, angle=angle)
    for name, (x, y, angle, start, end) in TEST_POINTS.items():
        T.text(board, name, x, y, angle=angle)
        T.line(board, rear, start, end)
    (lamp, (x, y, _)), = L.LAMP.items()
    T.text(board, 'K', x - 3.2, y, layer=pcbnew.F_SilkS)
    for chip in ('U1', 'U2', 'U3'):         # under the body: read before the chip is soldered by hand
        x, y, turn = L.PARTS[chip]
        T.text(board, f'{chip} SSI2164', x, y, angle=(turn + 90) % 180)
    x, y = 25.25, 15.2
    T.text(board, 'PANEL', x, y + 2.1)
    T.text(board, 'TOP', x, y + 3.6)
    for wing in (-0.7, 0.7):
        T.line(board, rear, (x, y), (x + wing, y + 0.9))
    # The pin 1 ring of the header stands between RED and STRIPE.
    x, y = L.HEADER_X, L.HEADER_Y
    T.text(board, '-12 V', x + 1.75, y - 5.34)
    T.text(board, 'RED', x - 3.05, y - 5.34)
    T.text(board, 'STRIPE', x - 8.1, y - 5.34)
    T.text(board, '+12 V', x + 7.7, y - 5.34)


def draw_panel():
    if faults := A.check(FACE):
        raise SystemExit('FAIL panel print: ' + '; '.join(faults))
    panel = T.new_board(L.PANEL_T, f'{L.VARIANT} panel', L.REVISION)
    T.outline(panel, 0, 0, L.PANEL_W, L.PANEL_H)
    for part in FACE.parts:
        if part.window:
            A.window_on(panel, part)
        else:
            T.npth(panel, f'B{part.ref}', part.x, part.y, part.bore, part.ref)
    A.screws_on(panel, FACE)
    A.print_on(panel, FACE)
    return panel


# The bodies of the depth pots stand one above the other in neighbouring columns; test/fit.py measures the gap between them.
DEPTH = [r for r in L.POTS if T.spec.placed()[r]['footprint'] == T.spec.SMALL_FP]
STAGGERED_POTS = (f'(rule "courtyards of the depth pots: replaced by the check of their bodies" (condition "{" || ".join(f"A.Reference == {r!r}" for r in DEPTH)}")'
                  ' (constraint courtyard_clearance) (severity ignore))\n')


def write(board, path: Path = PCB) -> None:
    T.save(board, path, T.INTERLOCKED_JACKS + STAGGERED_POTS)


def build() -> None:
    write(draw_board())
    T.panel_project(PANEL.with_suffix('.kicad_pro'))
    T.save(draw_panel(), PANEL, None)


def export() -> None:
    drawings, fab = CAD / 'drawings', CAD / 'fab'
    drawings.mkdir(exist_ok=True)
    fab.mkdir(exist_ok=True)
    X.gerbers(PCB, fab / 'gerber')
    X.gerbers(PANEL, fab / 'panel-gerber')
    X.bom(PCB, fab / f'{L.VARIANT}-bom.csv')
    X.placement(PCB, fab / f'{L.VARIANT}-placement.csv')
    X.check_placement(PCB, fab / f'{L.VARIANT}-bom.csv', fab / f'{L.VARIANT}-placement.csv')
    X.assembly_drawing(PCB, drawings / f'{L.VARIANT}-assembly.svg', L.VARIANT,
                       ['Rear parts are seen from the back. U1, U2 and U3 are soldered by hand.'])
    X.layer_svg(PCB, drawings / 'board-front-copper.svg', 'F.Cu,Edge.Cuts')
    X.layer_svg(PCB, drawings / 'board-rear-copper.svg', 'B.Cu,Edge.Cuts', mirror=True)
    (drawings / 'panel-front.svg').write_text(A.svg(FACE))
    G.write_glb(PCB, A.meshes(FACE, L.BOARD_T + G.FRONT_Z), CAD / f'assembly/{L.VARIANT}-assembly.glb', X.parts(PCB), L.BOARD_T, L.PANEL_T,
                nuts=A.nut_colours(FACE))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--renders', type=Path)
    a = ap.parse_args()
    build()
    export()
    if a.renders:
        a.renders.mkdir(parents=True, exist_ok=True)
        for pcb, name in ((PCB, 'board'), (PANEL, 'panel')):
            for side, view in (('top', 'front'), ('bottom', 'rear')):
                X.render(pcb, a.renders / f'{name}-{view}.png', side, 900, 1900)


if __name__ == '__main__':
    main()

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


# Rear marks: (text, x, y, angle). M is the master row. A test point is an existing pad: its name stands beside a pad of that net.
MARKS = [
    ('-12 V', 23.4, 108.8, 0),
    ('RED STRIPE', 14.5, 108.8, 0),
    ('+12 V', 29.8, 108.8, 0),
    ('1', 13.88, 33.61, 0),
    ('1', 13.88, 71.61, 0),
    ('K', 34.83, 103.55, 0),
    ('VC1', 22.23, 40.65, 0),
    ('VC2', 7.5, 31.68, 90),
    ('VC3', 22.23, 78.65, 0),
    ('VC4', 7.5, 69.67, 90),
    ('VC5', 22.78, 99.9, 90),
    ('SUM', 17.77, 103.15, 0),
    ('GND', 8.2, 108.03, 0),
    ('VCC', 37.92, 110.55, 0),
    ('VEE', 8.78, 47.75, 0),
    ('+5V', 45.38, 88.05, 0),
    ('-5V', 40.1, 84.97, 0),
    ('U1', 6.8, 39.45, 0),
    ('U2', 6.8, 77.45, 0),
    ('U3', 6.7, 95.15, 0),
    ('CV 4', 20.9, 74.15, 0),
    ('CV 2', 20.9, 36.15, 0),
    ('J5 OUT', 4.7, 96.47, 0),
    ('<M CV', 5.2, 93.5, 0),
    ('RV10 M\nCV depth', 43.3, 95.5, 0),
    ('M LEVEL', 32.9, 97, 0),
    ('CLIP', 37.9, 109.15, 0),
    ('J1 IN 1', 5.5, 17.55, 0),
    ('J2 IN 2', 3.5, 32.15, 90),
    ('J3 IN 3', 5.5, 55.55, 0),
    ('J4 IN 4', 3.5, 70.15, 90),
    ('J6 CV 1', 17.1, 17.55, 0),
    ('J8 CV 3', 17.1, 55.55, 0),
    ('RV1 LEVEL 1', 33.3, 20.55, 0),
    ('RV2 LEVEL 2', 29.7, 40.75, 0),
    ('RV3 LEVEL 3', 33.3, 58.55, 0),
    ('RV4 LEVEL 4', 29.7, 78.75, 0),
    ('RV6 CV depth 1', 43.3, 21.95, 0),
    ('RV7 CV depth 2', 43.3, 39.55, 0),
    ('RV8 CV depth 3', 43.3, 59.95, 0),
    ('RV9 CV depth 4', 43.3, 77.55, 0),
]


def silk(board):
    rear = pcbnew.B_SilkS
    for value, x, y, angle in MARKS:
        T.text(board, value, x, y, angle=angle)
    (lamp, (x, y, _)), = L.LAMP.items()
    T.text(board, 'K', x - 3.2, y, layer=pcbnew.F_SilkS)
    for chip in ('U1', 'U2', 'U3'):         # under the body: read before the chip is soldered by hand
        x, y, turn = L.PARTS[chip]
        T.text(board, f'{chip} SSI2164', x, y, angle=90)
    T.text(board, f'{L.VARIANT} {L.REVISION}', 36.5, 45.4, size=1.2, thickness=0.18, angle=0)
    x, y = 23.4, 13
    T.text(board, 'UP', x, y, size=1.2, thickness=0.18)
    for wing in (-0.7, 0.7):
        T.line(board, rear, (x, y - 2.4), (x + wing, y - 1.4))


def draw_panel():
    if faults := A.check(FACE):
        raise SystemExit('FAIL panel print: ' + '; '.join(faults))
    panel = T.new_board(L.PANEL_T, f'{L.VARIANT} panel', L.REVISION)
    T.outline(panel, 0, 0, L.PANEL_W, L.PANEL_H)
    for ref, (x, y, _) in L.JACKS.items():
        T.npth(panel, f'B{ref}', x, y, L.JACK_BORE_D, ref)
    for ref, (x, y, _) in L.POTS.items():
        T.npth(panel, f'B{ref}', x, y, L.POT_BORE_D, ref)
    for ref, (x, y, _) in L.LAMP.items():
        T.npth(panel, f'B{ref}', x, y, L.LAMP_BORE_D, ref)
    for ref, (x, y) in L.FIX.items():
        A.slot_on(panel, ref, x, y, L.FIX_L, L.FIX_D)
    A.print_on(panel, FACE)
    return panel


def write(board, path: Path = PCB) -> None:
    T.save(board, path, T.INTERLOCKED_JACKS)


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

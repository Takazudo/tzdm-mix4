#!/usr/bin/env python3
"""Phase margins and coupling with the stray capacitance of the finished board (KiCad's python + numpy, ngspice 42).

    /usr/bin/python3 hardware/tzdm-mix4-3u/test/stray.py [--check]

Without --check it reads the copper, runs the phase margin gates of shared/sim/run.py again and writes stray.json. --check
needs no simulator: it confirms that the record belongs to the present copper and circuit.

The estimates lean to the high side. To ground: 0.1 pF per mm of track (a 0.25 mm track with ground 0.2 mm away on both
sides and on the other face has about 0.08) and 0.5 pF for every pad and via, on top of the capacitance that the gates
already allow for the chips. All channels run as one: every net gets the largest value of its four or five copies.
Into the audio sum node: 0.04 pF per mm beside a 0.25 mm gap, less in proportion to a wider gap, without the shielding of
the ground copper in between; 0.02 pF where tracks cross on opposite faces.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / 'shared/gen'), str(HERE.parents[1] / 'shared/sim')]
import fit as F  # noqa: E402
import run as S  # noqa: E402
import spec  # noqa: E402

RECORD = HERE / 'stray.json'
TRACK, PAD = 0.1, 0.5               # pF per mm, pF per pad or via
BESIDE, GAP, CROSSING, REACH = 0.04, 0.25, 0.02, 3.0  # pF per mm at this gap in mm; pF; mm
LIMIT = 45.0
STEP = 5.0                          # V at a CV jack
SUPPLIES = {spec.GND, 'VCC', 'VEE', spec.P5V, spec.N5V}


def strays() -> dict[str, float]:
    """{net without its sheet: pF to ground} of every signal net."""
    import pcbnew
    board = pcbnew.LoadBoard(str(F.CAD / f'{F.L.VARIANT}.kicad_pcb'))
    out: dict[str, float] = {}
    items = [(t.GetNetname(), PAD if t.GetClass() == 'PCB_VIA' else TRACK * t.GetLength() / 1e6) for t in board.GetTracks()]
    items += [(p.GetNetname(), PAD) for f in board.GetFootprints() for p in f.Pads()]
    for net, farad in items:
        if net in S.NETS.values() and net not in SUPPLIES:
            out[spec.plain(net)] = out.get(spec.plain(net), 0.0) + farad
    return {n: round(v, 2) for n, v in sorted(out.items())}


def coupling(d: dict) -> dict[str, float]:
    """{net: pF} from the CV jacks and the control pins of the cells into the audio sum node."""
    copper: dict[str, list] = {}
    for p in d['parts'].values():
        for name, net in p['nets'].items():
            side = [F.L.F, F.L.B] if p['footprint'] in spec.THROUGH_FP else [F.L.B if p['rear'] else F.L.F]
            copper.setdefault(net.split('/')[-1], []).append((F.pad(p, name), side))
    steps = []
    for a, b, width, layer in d['tracks']['MIX']:
        long = math.dist(a, b)
        count = max(1, math.ceil(long / 0.25))
        at = lambda k: (a[0] + (b[0] - a[0]) * k / count, a[1] + (b[1] - a[1]) * k / count)
        steps += [((at(k), at(k + 1), width, layer), long / count) for k in range(count)]
    out = {}
    for net in (f'{kind}{n}' for kind in ('CV', 'VC') for n in spec.ROWS):
        farad = 0.0
        for s, long in steps:
            gaps = [F._segment_gap(s, t) for t in d['tracks'][net] if t[3] == s[3]]
            dot = ('circle', (s[0][0] + s[1][0]) / 2, (s[0][1] + s[1][1]) / 2, s[2])
            near = min(gaps + [F.G.clearance(dot, shape) for shape, sides in copper[net] if s[3] in sides], default=math.inf)
            if near < REACH:
                farad += BESIDE * long * GAP / max(near, GAP)
        farad += CROSSING * sum(F._segment_gap(s, t) < 0 for s in d['tracks']['MIX'] for t in d['tracks'][net] if s[3] != t[3])
        out[net] = round(farad, 3)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    found, into = strays(), coupling(F.read())
    if a.check:
        record = json.loads(RECORD.read_text())
        if record['circuit_sha256'] != S.circuit_digest() or record['stray_pF'] != found or record['into_the_audio_sum_pF'] != into:
            print('FAIL stray.json belongs to another circuit or other tracks; run test/stray.py')
            return 1
        margins = record['phase_margin']
    else:
        same = lambda net: re.sub(r'(?<=[A-Z])[1-5](?=$|_)', '1', net)
        most: dict[str, float] = {}
        for net, pf in found.items():
            most[same(net)] = max(most.get(same(net), 0.0), pf)
        load = {(n.lower(), '0'): pf * 1e-12 for n, pf in most.items()}
        cell, mix = load.pop(('s1', '0')), {**load, ('mix', '0'): load['mix', '0'] + 20e-12, ('mout', '0'): load['mout', '0'] + 10e-12}
        S.LIBRARY[:] = [S.models()]
        with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
            run = lambda f, items: list(pool.map(f, items))
            servo = S.servo_margins(run, (5e-12 + cell, 60e-12 + cell), load)
            signal = S.signal_margins(run, mix)
            travel = (0.0, 0.5, 1.0)
            own = {k: v for k, v in load.items() if k[0] in ('cv1', 'cvd1', 'cvd1_fb', 'cvd1_p', 'depth1_w')}  # the other nodes float in this sheet
            depth = run(lambda w: S.margin('cvd1', 'depth', knobs={S.DEPTH[1]: w}, strays=own), travel)
        low = min(servo, key=servo.get)
        margins = {f'servo, lowest of {len(servo)} cases': round(servo[low], 1), **{f'{name}, without tracks' if name.startswith('CV depth') else name: v for name, v in signal.items()},
                   **{f'CV depth, knob at {w:.0%}': round(v, 1) for w, v in zip(travel, depth)}}
        RECORD.write_text(json.dumps(dict(circuit_sha256=S.circuit_digest(), stray_pF=found, into_the_audio_sum_pF=into, phase_margin=margins), indent=1) + '\n')
    worst, loud = min(margins, key=margins.get), max(into, key=into.get)
    jack = max((n for n in into if n.startswith('CV')), key=into.get)
    ok = margins[worst] >= LIMIT
    # A fast edge puts its charge on the feedback capacitor; the feedback resistor takes it away again.
    held = S.value(S.PLACED['C11']['value'])
    print(f'{"PASS" if ok else "FAIL"} phase margin with the stray capacitance of the tracks: {margins[worst]:.1f} degrees at the worst amplifier ({worst}), limit {LIMIT:g}')
    print(f'REPORT a {STEP:g} V edge on {jack} puts at most {STEP * into[jack] * 1e-12 / held * 1e3:.1f} mV on the mix for about {S.R["R11"] * held * 1e6:.1f} us; '
          f'largest coupling into the audio sum node: {into[loud]:.2f} pF from {loud}')
    return not ok


if __name__ == '__main__':
    raise SystemExit(main())

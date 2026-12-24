#!/usr/bin/env python3
"""Simulate the mixer and write results.json.

    python3 hardware/shared/sim/run.py            # fetch the model if needed, run every gate, write results.json
    python3 hardware/shared/sim/run.py --check    # offline: the recorded results belong to the current circuit

Decks are built from gen/spec.py. TI does not allow its models to be redistributed: they stay in the git-ignored cache and only
the URL and hash are recorded here. No maker's model of the 2164 was used: each cell is a behavioural model written from the data
sheet figures below. Both chips are simulated, because the board accepts both. Needs ngspice 42 and numpy.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import itertools
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent / 'gen')]
import spec  # noqa: E402

if '--check' not in sys.argv:  # the offline check runs in CI without numpy
    import numpy as np

RESULTS = HERE / 'results.json'
CACHE = ROOT / '.circuit-cache/models'
OPAMP = {'part': 'OPA4197IPWR and OPA2197IDR (the model covers OPAx197)', 'title': 'TI OPAx197 PSpice Model (Rev. D), Final 1.3',
         'url': 'https://www.ti.com/lit/zip/SBOMA34',
         'sha256': '9e55fcaa23d54cee025dda3fa9872b11c41c531f82e0802c2b93d51e943666e5',
         'file': 'OPAx197.LIB', 'file_sha256': 'fc5b020e63346e511bd808bf41c856b0150b000bcf8a41fe00eeececb1f422a5'}
# The op amp model's noise generators have zero DC, AC and transient output but stall ngspice's operating point search.
NOISE = re.compile(r'(?s)\.SUBCKT VNSE_OPAx197 1 2 PARAMS: FLW=0\.1 GLF=0\.1352 RNV=35\.8\n.*?\.ENDS  VNSE_OPAx197')
NOISELESS = '.SUBCKT VNSE_OPAx197 1 2 PARAMS: FLW=0.1 GLF=0.1352 RNV=35.8\nVNOISELESS 1 2 0\n.ENDS  VNSE_OPAx197'

# 2164 cell from the data sheets: SSI2164 Rev. 3.4 (February 2023) and CoolAudio V2164M/D.
#   gain        10^(-VC / 0.66 V): -33 mV/dB, unity at 0 V, both chips. A floor of -100 dB is the maximum attenuation.
#   rc          resistance of a control pin to GND: 10 k (SSI2164, 9 to 11 k), 5 k (V2164, typical)
#   db          gain at 0 V: the SSI2164 lists +0.30 dB typical, the V2164 lists nothing
#   offset      output current without a signal: the SSI2164 lists +/-150 nA and the V2164 +/-50 nA, both as typical
#   bandwidth   500 kHz. The makers measured it with 10 pF across the current-to-voltage resistor, which alone gives 530 kHz at
#               30 k, so a pole of 500 kHz inside the cell is a cautious reading.
#   noise       -93 dBu (SSI) and -94 dBu (V2164) with 30 k in and out, 20 Hz to 20 kHz, taken as a current at the output
CHIPS = {'SSI2164': {'rc': 10e3, 'db': 0.30, 'offset': 150e-9, 'noise_dbu': -93}, 'V2164': {'rc': 5e3, 'db': 0.0, 'offset': 50e-9, 'noise_dbu': -94}}
MATCH_DB = 0.07                    # channel-to-channel gain matching at unity gain, typical; no limit is printed
BANDWIDTH = 500e3

# OPA4197 data sheet: 10 MHz, 120 dB, 20 V/us, output to 0.2 V from the rails, 65 mA, 1.6 pF differential and 6.4 pF common-mode input capacitance.
MODELS = '''.subckt SIMPLE p n vp vm o
CD p n 1.6p
CP p 0 6.4p
CN n 0 6.4p
G1 0 x value={limit(1e-3*(v(p)-v(n))*62.83, 1.99e-2, -1.99e-2)}
R1 x 0 15.9Meg
C1 x 0 1n
D1 x hi DCL
D2 lo x DCL
BH hi 0 V=v(vp)-0.9
BL lo 0 V=v(vm)+0.9
.model DCL D (IS=1e-14 N=1)
B2 y 0 V=v(x)
R2 y o 50
.ends
.subckt CELL iin vc iout PARAMS: rc=10k db=0 ios=0 bw=500k
VIN iin 0 0
RC vc 0 {rc}
CC vc 0 5p
BG g 0 V=i(VIN)*1e4*(pwr(10, min(max({0.033*db}-v(vc), -6), 2)/0.66)+1e-5)
RG g h 1k
CG h 0 {1/(6283.2*bw)}
BO iout 0 I=-v(h)*1e-4-{ios}
CO iout 0 5p
.ends'''
FUSE_R = 4.5                       # 1206L016 R1max, one hour after reflow or a trip
REG_A = 6e-3                       # UA78L05 bias current maximum; the load of +5 V is simulated
END = {'10k': 0.002, '100k': 0.01}  # end resistance as a share of the value: 20 ohm for the slider, 1 % for the small pot


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def value(text: str) -> float:
    number, unit = re.match(r'([\d.]+)([pnukM]?)', text).groups()
    return float(number) * {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'k': 1e3, 'M': 1e6, '': 1}[unit]


def circuit_digest() -> str:
    """Hash of everything the results are built from: values, nets, models and these scripts."""
    parts = {r: p['value'] for r, p in spec.placed().items()}
    nets = sorted((r, p, n or '') for (r, p), n in spec.nets().items())
    return sha(json.dumps([parts, nets, *(sha((HERE / f).read_bytes()) for f in ('diodes.lib', 'run.py'))]).encode())


def fetch(model: dict) -> bytes:
    path = CACHE / model['sha256'][:16]
    stored = path.exists()
    if stored:
        data = path.read_bytes()
    else:
        request = urllib.request.Request(model['url'], headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(request, timeout=60).read()
    if sha(data) != model['sha256']:
        raise SystemExit(f'{model["part"]}: the file differs from the recorded hash; review the new revision')
    if not stored:
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return data


def models() -> Path:
    text = zipfile.ZipFile(io.BytesIO(fetch(OPAMP))).read(OPAMP['file'])
    if sha(text) != OPAMP['file_sha256']:
        raise SystemExit('the TI op amp model file differs from the recorded hash')
    patched, count = NOISE.subn(NOISELESS, text.decode('latin-1').replace('\r\n', '\n'))
    if count != 1:
        raise SystemExit('the noise generator patch does not apply')
    out = CACHE / 'opamp.lib'
    out.write_text(patched, encoding='latin-1')
    return out


LIBRARY: list[Path] = []
PLACED, NETS = spec.placed(), spec.nets()


def node(net: str | None) -> str:
    return '0' if net == spec.GND else {spec.P5V: 'p5v', spec.N5V: 'n5v'}.get(net) or (spec.plain(net).lower() if net else 'nc')


def at(ref: str, pin: str) -> str:
    return node(NETS[ref, pin]) if NETS[ref, pin] else f'nc_{ref}_{pin}'.lower()


KNOBS = {name: ref for ref, (name, *_) in spec.POTS.items()}
JACK = {name: ref for ref, (name, _) in spec.JACKS.items()}
CHANNELS, MASTER = spec.ROWS[:4], spec.MASTER
LEVEL = {n: 'MASTER LEVEL' if n == MASTER else f'LEVEL {n}' for n in spec.ROWS}
DEPTH = {n: 'MASTER CV depth' if n == MASTER else f'CV depth {n}' for n in spec.ROWS}
CV = {n: 'MASTER CV' if n == MASTER else f'CV {n}' for n in spec.ROWS}
CLOSED = {**{LEVEL[n]: 0.0 for n in CHANNELS}, LEVEL[MASTER]: 1.0, **{d: 0.5 for d in DEPTH.values()}}
OPEN = CLOSED | {k: 1.0 for k in LEVEL.values()}
CELL_OF = {(chip, cell): (n, role) for n, (chip, *cells, _, _) in spec.SECTIONS.items() for role, cell in zip(('reference', 'audio'), cells)}
SHEETS = {s: {(p.ref, p.unit) for name, p in spec.parts(spec.BOARD) if name == s} for s in {name for name, _ in spec.parts(spec.BOARD)}}
# The CV depth stage alone, into the summing node held at 0 V.
SHEETS['depth'] = {(p.ref, p.unit) for name, p in spec.parts(spec.BOARD) if name == 'channel1'
                   and {spec.plain(net or '') for net in p.pins.values()} & {'CV1', 'CVD1', 'CVD1_FB', 'CVD1_P', 'DEPTH1_W'}}
# The lamps with the sliders they stand in, on given voltages of the CV depth outputs and the output amplifier.
SHEETS['lamps'] |= {(ref, 1) for ref in spec.LAMPS}
LAMP_FEEDS = {**{f'cvd{n}': 'DC 0' for n in CHANNELS}, 'drive': 'DC 2'}
SECTIONS = {'OPA4197IPWR': spec.QUAD, 'OPA2197IDR': spec.DUAL}


def deck(control: str, knobs=None, sources=None, bus=12.0, celsius=25.0, chip='SSI2164', cells=None, offsets=None, cable=0.0, load=100e3, loop=None, tweaks=None,
         strays=None, noisy=False, exact=(), end=None, bandwidth=BANDWIDTH, comparator=0.0, sheet=None, feeds=None) -> str:
    """knobs: travel 0 to 1 by name; sources: SPICE source text by input jack name; cells: {(row, 'reference' or 'audio'): (dB, A)}, gain at 0 V
    and output offset current, default the listed gain and no offset; offsets: {op amp output node: V}; loop: output node of the amplifier that
    gets the loop gain sources; tweaks: {reference: value}; strays: {(net, net): F}; exact: output nodes of the op amps that use the TI model;
    end: end resistance as a share of the value, default END; feeds: {node: source} for the lamps sheet; comparator: its input offset; sheet: only the parts of this sheet, on ideal supplies, because the TI model
    finds no operating point in the whole circuit."""
    knobs, sources, tweaks = OPEN | (knobs or {}), {spec.JACKS[r][0]: 'DC 0' for r in spec.INPUTS} | (sources or {}), tweaks or {}
    data = CHIPS[chip]
    ohms = lambda ref: tweaks.get(ref, value(PLACED[ref]['value']))
    # Gear: trapezoidal integration collapses on the op amp model's 1 F internal nodes (found in tzdm-ao).
    lines = ['* tzdm-mix4', f'.include "{LIBRARY[0]}"', f'.include "{HERE / "diodes.lib"}"', MODELS,
             f'.options method=gear abstol=1e-12 reltol=1e-4 temp={celsius:g}', f'VBUSP pos_raw 0 DC {bus:g}', f'VBUSM neg_raw 0 DC {-bus:g}']
    if sheet:
        rail = bus - 0.4
        lines += [f'V_{name} {name} 0 DC {volt:g}' for name, volt in (('vcc', rail), ('vee', -rail), ('p5v', 5), *((('n5v', -5),) if loop != 'n5v' else ()))]
        lines += ['VS1 s1 0 DC 0'] if sheet == 'depth' else []
        lines += [f'VF_{name} {name} 0 {source}' for name, source in (LAMP_FEEDS | (feeds or {})).items()] if sheet == 'lamps' else []
    for ref, p in PLACED.items():
        if sheet and ref not in {r for r, _ in SHEETS[sheet]}:
            continue
        kind, one, two = p['MPN'], at(ref, '1') if (ref, '1') in NETS else '', at(ref, '2') if (ref, '2') in NETS else ''
        if ref in spec.JACKS:
            name = spec.JACKS[ref][0]
            if name in sources:
                lines.append(f'VJ{ref} {at(ref, "T")} 0 {sources[name]}')
            else:
                lines += [f'RL{ref} {at(ref, "T")} 0 {load:g}', *([f'CL{ref} {at(ref, "T")} 0 {cable:g}'] if cable else [])]
        elif ref[:2] == 'RV':
            travel, total = knobs[spec.POTS[ref][0]], ohms(ref)
            stop = max(END[p['value'].split()[0]] if end is None else end, 1e-6)
            travel = 1 - travel if ref in spec.TURNED else travel
            lines += [f'R{ref}A {one} {two} {total * max(travel, stop):g}', f'R{ref}B {two} {at(ref, "3")} {total * max(1 - travel, stop):g}']
            if ref in spec.LAMPS and sheet in (None, 'lamps'):
                lines.append(f'D{ref} {at(ref, "L")} {at(ref, "E")} D_SLIDER')
        elif ref == 'P1':
            continue
        elif ref[0] in 'RC':
            lines.append(f'{ref} {one} {two} {ohms(ref):g}')
        elif ref[0] == 'F':
            lines.append(f'R{ref} {one} {two} {FUSE_R}')
        elif kind == 'SS14-E3/61T':
            lines.append(f'D{ref} {two} {one} D_SS14_TYP')
        elif kind == '1N4148W-7-F':
            lines += [f'D{ref} {two} {one} D_1N4148W_MAXVF', f'BLEAK{ref} {one} {two} I=25n*exp(0.05526*(temper-25))*max(v({one},{two}), 0)/20']
        elif kind == 'BAV99,215':
            lines += [f'D{ref}A {one} {at(ref, "3")} D_BAV99_TYP', f'D{ref}B {at(ref, "3")} {two} D_BAV99_TYP']
        elif kind == '204-10SURD/S530-A3':
            lines.append(f'D{ref} {two} {one} D_LAMP')
        elif kind == 'UA78L05ACDR':
            lines += [f'VREG p5v_x 0 DC {5 if bus else 0}', f'RREG p5v_x {one} 0.1', f'BREG {at(ref, "8")} 0 I={REG_A if bus else 0:g}-i(VREG)']
        elif kind == 'LM393BIPWR':
            for n, pins in spec.DUAL.items():
                o, i, q = (at(ref, x) for x in pins)
                lines += [f'VIO{n} cm{n} {i} DC {comparator:g}', f'SC{n} {o} vee cm{n} {q} S_LM393']
        elif kind in SECTIONS:
            for unit, pins in SECTIONS[kind].items():
                if sheet and (ref, unit) not in SHEETS[sheet]:
                    continue
                o, i, q = (at(ref, x) for x in pins)
                own, plus, tag = f'{o}_amp' if loop == o else o, f'{o}_plus', f'{ref}{unit}'
                # 5.5 nV/rtHz of input noise as the thermal noise of a resistor
                lines += [f'VOS{tag} {plus} {q} DC {(offsets or {}).get(o, 0):g}', *([f'RN{tag} {plus} {plus}n 1.84k'] if noisy else []),
                          f'X{tag} {plus}{"n" if noisy else ""} {i} vcc vee {own} {"OPAx197" if o in exact else "SIMPLE"}']
                if loop == o:
                    lines += [f'VINJ {own} {o} DC 0 AC 1', f'IINJ 0 {o} DC 0 AC 0']
        elif kind == 'SSI2164S-TU':
            for cell, pins in spec.VCA.items():
                if sheet and (ref, cell) not in SHEETS[sheet]:
                    continue
                a, c, o = (at(ref, x) for x in pins)
                role = CELL_OF.get((ref, cell))
                if not role:                # an unused cell: every pin is on GND
                    assert {a, c, o} == {'0'}, (ref, cell)
                    continue
                db, ios = (cells or {}).get(role, (data['db'], 0.0))
                lines.append(f'X{ref}{cell} {a} {c} {o} CELL PARAMS: rc={data["rc"]:g} db={db:g} ios={ios:g} bw={bandwidth:g}')
                if noisy and role[1] == 'audio':
                    amps = 0.7746 * 10 ** (data['noise_dbu'] / 20) / 30e3 / math.sqrt(20e3 - 20)       # A/rtHz
                    lines += [f'RNC{ref}{cell} nc{ref}{cell} 0 1k', f'GNC{ref}{cell} 0 {o} nc{ref}{cell} 0 {amps / 4.07e-9:g}']
        else:
            raise SystemExit(f'no model for {ref} {kind}')
    lines += [f'CSTRAY{n} {a} {b} {farad:g}' for n, ((a, b), farad) in enumerate((strays or {}).items())]
    return '\n'.join([*lines, '.control', 'set numdgt=10', control, '.endc', '.end']) + '\n'


def spice(text: str, seconds: float = 120) -> list:
    """Rows of numbers of every out* file that the deck wrote with wrdata."""
    with tempfile.TemporaryDirectory() as d:
        # optran: the last resort of the operating point search. Its default of 10 us ends before the op amps have settled.
        (Path(d) / '.spiceinit').write_text('set ngbehavior=psa\nset num_threads=1\nset noaskquit\noptran 1 1 1 1u 5m 0\n')
        (Path(d) / 'deck.cir').write_text(text)
        r = subprocess.run(['ngspice', '-b', 'deck.cir'], cwd=d, capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL, env=dict(os.environ, HOME=d))
        files = sorted(Path(d).glob('out*'))
        if not files or re.search(r'(?m)^Error|Timestep too small|aborted', r.stdout + r.stderr):
            raise RuntimeError('ngspice failed:\n' + (r.stdout + r.stderr)[-2500:])
        return [np.loadtxt(f, ndmin=2) for f in files]


# --- measurements -------------------------------------------------------------------------------------------------------------------

R = {r: value(p['value']) for r, p in PLACED.items() if r[0] == 'R' and r[1] != 'V'}
_find = lambda a, b: next(r for r in R if {at(r, '1'), at(r, '2')} == {a, b})
LEVEL_R, DEAD_R, REF_R = _find('level1', 's1'), _find('s1', 'n5v'), _find('n5v', 'ref1')
AUDIO = {n: _find('sum' if n == MASTER else f'in{n}', f'audio{n}') for n in spec.ROWS}
RF = {n: _find('out', 'mout') if n == MASTER else _find('sum', 'mix') for n in spec.ROWS}
MIN_BUS, MAX_BUS = 11.4, 12.6
VOS = 100e-6                       # OPA4197 and OPA2197 input offset, limit at 25 C


def law(volts):
    """Intended gain of one amplifier for the sum of its control voltages: LEVEL wiper plus CV depth output."""
    return (volts / R[LEVEL_R] - 5 / R[DEAD_R]) * R[RF[1]] / 5 * R[REF_R] / R[AUDIO[1]]


def sweep(what: str, jack: str, low: float, high: float, step: float, **kw):
    d = spice(deck(f'dc VJ{JACK[jack]} {low:g} {high:g} {step:g}\nwrdata out {what}', **kw))[0]
    return d[:, 0], d[:, 1::2]


def point(what: str, **kw):
    """Node voltages and currents with every source at its DC value."""
    return spice(deck(f'op\nwrdata out {what}', **kw))[0][0, 1::2]


def tran(what: str, step: float, stop: float, **kw):
    d = spice(deck(f'tran {step:g} {stop:g} 0 {step:g}\nwrdata out {what}', **kw))[0]
    return d[:, 0], d[:, 1::2]


def setup(n: int, level=0.0, depth=0.5, others=None) -> dict:
    """Knobs that open only the path through amplifier n: one channel, or the master with channel 1 open."""
    base = CLOSED | ({LEVEL[1]: 1.0} if n == MASTER else {})
    return base | {LEVEL[n]: level, DEPTH[n]: depth} | (others or {})


def stage(n: int) -> tuple[str, str]:
    """Input and output node of an amplifier; the output is inverted against the input."""
    return ('sum', 'out') if n == MASTER else (f'in{n}', 'sum')


def margin(out: str, sheet: str, **kw) -> float:
    """Phase margin in degrees of the loop around one op amp, by Middlebrook's double injection at its output."""
    control = (f'ac dec 100 1k 100meg\nlet tv=-v({out}_amp)/v({out})\nwrdata out1 tv\nalter vinj ac=0\nalter iinj ac=1\n'
               'ac dec 100 1k 100meg\nlet ti=-i(vinj)/(i(vinj)+1)\nwrdata out2 ti')
    # The TI model misses some operating points. Another bus voltage or CV of a few tenths of a volt finds one and leaves the loop as it is.
    # Around a lamp the voltages of the simple model are the start.
    hint = ''
    if sheet == 'lamps':
        nets = [f'{lamp_}_{x}' for lamp_ in ('level1', 'master') for x in 'le']
        volts = point(' '.join(f'v({n})' for n in nets), sheet=sheet, **{k: v for k, v in kw.items() if k != 'strays'})
        hint = '.nodeset ' + ' '.join(f'v({n})={v:.6g}' for n, v in [*zip(nets, volts), (f'{out}_amp', volts[nets.index(out)])]) + '\n'
    for shift, start in itertools.product((0, 0.1, 0.3, -0.2, 0.5, -0.4, 1.0), (hint, '') if hint else ('',)):
        nudged = {'bus': 12 + shift / 2} | ({'sources': {'CV 1': f'DC {shift}'}} if sheet == 'depth' else {})
        moved = {'feeds': {k: f'DC {float(v.split()[1]) + shift / 10:g}' for k, v in kw['feeds'].items()}} if hint else {}
        try:
            text = deck(control, loop=out, exact={out}, sheet=sheet, **nudged | kw | moved)
            if hint:            # the second operating point search of one run does not start from the hint, so each injection gets its own run
                text = text.replace('.control', f'{start}.control', 1)
                one, two = control.split('\nalter vinj ac=0\nalter iinj ac=1\n')
                a = spice(text.replace(control, one), 12)[0]
                b = spice(re.sub(r'(?m)^(IINJ .* AC) 0$', r'\1 1', re.sub(r'(?m)^(VINJ .* AC) 1$', r'\1 0', text.replace(control, two))), 12)[0]
            else:
                a, b = spice(text, 12)
            break
        except (RuntimeError, subprocess.TimeoutExpired):
            continue
    else:
        raise RuntimeError(f'loop at {out} with {kw}: no operating point')
    tv, ti = a[:, 1] + 1j * a[:, 2], b[:, 1] + 1j * b[:, 2]
    loop = (tv * ti - 1) / (tv + ti + 2)
    phase = np.degrees(np.unwrap(np.angle(loop)))
    phase -= 360 * round(phase[0] / 360)
    below = np.where(np.abs(loop) < 1)[0]
    if not len(below) or not below[0]:
        raise RuntimeError(f'{out}: no crossover')
    return float(phase[below[0]] + 180)


# --- gates --------------------------------------------------------------------------------------------------------------------------

GATES: list = []


def gate(limit: str):
    def add(function):
        GATES.append((function.__name__, limit, function))
        return function
    return add


@gate('gain follows LEVEL + depth x CV within 0.5 % of full scale between 0.02 and 0.98, nominal parts, all five amplifiers; the tolerance is reported')
def gain_law(run):
    def error(chip, n, level, depth, tweaks=None, cells=None, vref=None):
        source, out = stage(n)
        # LEVEL holds the middle for depth to the left, so that both signs of depth cross the range.
        x, y = sweep(f'v({source}) v({out}) v(level{n}) v(cvd{n})', CV[n], -5, 5, 0.1, chip=chip, knobs=setup(n, level, depth), sources={'IN 1' if n == MASTER else f'IN {n}': 'DC 1'},
                     tweaks=tweaks, cells=cells)
        want, have = law(y[:, 2] + y[:, 3]), -y[:, 1] / y[:, 0]
        inside = (want > 0.02) & (want < 0.98)
        return float(np.abs(have - want)[inside].max())
    nominal = run(lambda c: error(*c), list(itertools.product(CHIPS, spec.ROWS, (0.0, 0.6), (0.0, 1.0)))[1:])
    # Tolerances: control resistor, dead zone, both 0.1 % resistors of the cells, feedback, the two cells' match; the errors add in the worst corner.
    def corner(chip):
        db = CHIPS[chip]['db']
        parts = [{LEVEL_R: 1.01, _find('cvd1', 's1'): 1.01}, {DEAD_R: 1.01}, {REF_R: 1.001}, {AUDIO[1]: 1.001}, {RF[1]: 1.001}]
        shifts = [error(chip, 1, 0.0, 1.0, tweaks={r: R[r] * f for r, f in t.items()}) for t in parts]
        shifts.append(error(chip, 1, 0.0, 1.0, cells={(1, 'audio'): (db + MATCH_DB, 0.0)}))
        return sum(shifts)
    worst = run(corner, CHIPS)
    # +5 V and -5 V move together, so the gain set by LEVEL stays and the gain set by a CV moves by the tolerance of the regulator.
    return max(nominal) <= 0.005, {'largest error, % of full scale': round(100 * max(nominal), 3),
                                   'worst case of resistors and matching, % of full scale': {c: round(100 * w, 2) for c, w in zip(CHIPS, worst)},
                                   '+5 V tolerance': 'LEVEL is ratiometric; the scale of a CV follows the regulator, +/-4 % at 25 C'}


@gate('0.97 to 1.03 per amplifier at full LEVEL and far above the limit, over tolerances and track end resistance')
def limit_one(run):
    def one(c):
        chip, n, side, cv = c
        source, out = stage(n)
        db, near = CHIPS[chip]['db'], 1 + side * 0.001
        # The reference side is set against reaching the limit; audio side and feedback move the gain itself.
        tweaks = {_find(f'level{n}', f's{n}'): R[LEVEL_R] * 1.01, _find(f's{n}', 'n5v'): R[DEAD_R] * 0.99, _find('n5v', f'ref{n}'): R[REF_R] * 0.999,
                  AUDIO[n]: R[AUDIO[n]] / near, RF[n]: R[RF[n]] * near}
        v = dict(zip('abc', point(f'v({source}) v({out}) v(vc{n})', chip=chip, knobs=setup(n, 1.0, 1.0), tweaks=tweaks,
                                  cells={(n, 'audio'): (db + side * MATCH_DB, 0.0), (n, 'reference'): (db + MATCH_DB, 0.0)},
                                  sources={'IN 1' if n == MASTER else f'IN {n}': 'DC 1', CV[n]: f'DC {cv}'})))
        return -v['b'] / v['a'], v['c']
    cases = list(itertools.product(CHIPS, (1, MASTER), (-1, 1), (0, 10)))
    rows = dict(zip(cases, run(one, cases)))
    found = {chip: [round(min(g for c, (g, _) in rows.items() if c[0] == chip), 4), round(max(g for c, (g, _) in rows.items() if c[0] == chip), 4)] for chip in CHIPS}
    path = {chip: round(float(point('v(out)', chip=chip, knobs=OPEN | {LEVEL[n]: 0.0 for n in (2, 3, 4)}, sources={'IN 1': 'DC 1'})[0]), 4) for chip in CHIPS}
    return all(0.97 <= g <= 1.03 for g, _ in rows.values()), {'per amplifier, lowest and highest': found, 'IN to OUT with everything open, nominal parts': path,
                                                              'control voltage at the limit, mV': round(1e3 * max(abs(v) for _, v in rows.values()), 2)}


@gate('80 dB or more below full with LEVEL at zero (20 ohm left at the end of the track, depth centred) and with a CV that pulls below zero')
def silence(run):
    def one(c):
        chip, n, level, depth, cv, corner = c
        source, out = stage(n)
        tweaks = {_find(f'level{n}', f's{n}'): R[LEVEL_R] * 0.99, _find(f's{n}', 'n5v'): R[DEAD_R] * 1.01} if corner else {}
        d = spice(deck(f'ac lin 1 1000 1000\nwrdata out v({source}) v({out})', chip=chip, tweaks=tweaks, knobs=setup(n, level, depth), bus=MIN_BUS,
                       sources={'IN 1' if n == MASTER else f'IN {n}': 'DC 0 AC 1', CV[n]: f'DC {cv}'}))[0][0]
        return 20 * math.log10(abs(d[4] + 1j * d[5]) / abs(d[1] + 1j * d[2]))
    cases = [(chip, n, *c) for chip in CHIPS for n in (1, MASTER) for c in ((0.0, 0.5, 0, False), (0.0, 0.5, 0, True), (0.0, 1.0, -5, False), (0.5, 0.0, 10, False))]
    rows = dict(zip(cases, run(one, cases)))
    pick = lambda f: round(max(v for c, v in rows.items() if f(c)), 1)
    return max(rows.values()) <= -80, {'LEVEL at zero, dB': pick(lambda c: c[4] == 0), 'CV below zero, dB': pick(lambda c: c[4] != 0),
                                       'note': 'the model has a floor of -100 dB, the listed maximum attenuation; stray coupling is not in it'}


@gate('5 V of CV covers the full range at both ends of the depth pot; 0.01 or less of gain at its electrical centre')
def depth(run):
    def one(c):
        chip, n, level, travel = c
        source, out = stage(n)
        _, y = sweep(f'v({source}) v({out})', CV[n], 0, 5, 5, chip=chip, knobs=setup(n, level, travel), sources={'IN 1' if n == MASTER else f'IN {n}': 'DC 1'})
        return [float(g) for g in -y[:, 1] / y[:, 0]]
    cases = [(chip, n, *c) for chip in CHIPS for n in (1, MASTER) for c in ((0.0, 1.0), (1.0, 0.0), (0.5, 0.5))]
    rows = dict(zip(cases, run(one, cases)))
    up, down = ([r for c, r in rows.items() if c[3] == t] for t in (1.0, 0.0))
    centre = max(abs(r[1] - r[0]) for c, r in rows.items() if c[3] == 0.5)
    fine = min(r[1] for r in up) >= 0.97 and max(r[0] for r in up) <= 1e-4 and min(r[0] for r in down) >= 0.97 and max(r[1] for r in down) <= 1e-4
    return fine and centre <= 0.01, {'depth right, gain at 0 and 5 V': [round(max(r[0] for r in up), 5), round(min(r[1] for r in up), 3)],
                                     'depth left, LEVEL full, gain at 0 and 5 V': [round(min(r[0] for r in down), 3), round(max(r[1] for r in down), 5)],
                                     'change at the centre': round(centre, 5), 'change at the centre with 1 % resistors, by calculation': round(0.01 * 5 / 4.64, 4)}


def servo_margins(run, strays=(5e-12, 60e-12), extra=None) -> dict:
    """Lowest phase margin of the servo by stray capacitance at the summing node."""
    gains = {g: (g * 5 * R[AUDIO[1]] / R[REF_R] / R[RF[1]] + 5 / R[DEAD_R]) * R[LEVEL_R] for g in (0.002, 0.01, 0.1, 0.5, 0.9, 0.99)}
    cases = [(chip, bw, farad, g) for chip in CHIPS for bw in (BANDWIDTH, BANDWIDTH / 2) for farad in strays for g in gains]
    found = run(lambda c: margin('servo1', 'channel1', chip=c[0], bandwidth=c[1], strays={('s1', '0'): c[2]} | (extra or {}), knobs=setup(1, 0.0, 1.0),
                                 sources={'CV 1': f'DC {gains[c[3]] - 5 * END["10k"]:g}'}), cases)
    return dict(zip(cases, found))


@gate('45 degrees or more around the servo: 5 to 60 pF at the summing node, gain 0.002 to 0.99, both chips, cell bandwidth 500 and 250 kHz')
def servo_loop(run):
    found = servo_margins(run)
    low = min(found, key=found.get)
    return min(found.values()) >= 45, {'lowest, degrees': round(found[low], 1), 'at': f'{low[0]}, {low[1] / 1e3:g} kHz, {low[2] * 1e12:g} pF, gain {low[3]}',
                                       'highest, degrees': round(max(found.values()), 1), 'cases': len(found)}


def signal_margins(run, strays=None) -> dict:
    lamp_net = lambda net: re.search(r'_[lem]$', net)

    def around(out, sheet):         # a node without a part in the sheet must not get a capacitor
        given = strays or {}
        if sheet == 'lamps':
            own = {k: v for k, v in given.items() if k[0] in (out, f'{out[:-2]}_e', f'{out[:-2]}_m')}
            return own | {(f'{out[:-2]}_e', '0'): 10e-12 + own.get((f'{out[:-2]}_e', '0'), 0)}
        return {k: v for k, v in given.items() if not lamp_net(k[0])} if sheet == 'mix' else None
    cases = {'sum': ('sum', 'mix', {}), **{f'CV depth, knob at {w:.0%}': ('cvd1', 'depth', {'knobs': {DEPTH[1]: w}}) for w in (0.0, 0.5, 1.0)}, '-5 V reference': ('n5v', 'mix', {})}
    cases |= {f'output, {c * 1e9:g} nF': ('drive', 'mix', {'cable': c}) for c in (0, 1e-10, 1e-9, 1e-8)}
    cases |= {'output into 1 k': ('drive', 'mix', {'load': 1e3})}
    cases |= {f'{name} lamp, {state}': (f'{key}_l', 'lamps', {'feeds': {feed: f'DC {volt}'}, 'knobs': {'LEVEL 1': 0.0}})
              for name, key, feed in (('LEVEL', 'level1', 'cvd1'), ('MASTER', 'master', 'drive')) for state, volt in (('lit', 3), ('dark', -3))}
    return dict(zip(cases, run(lambda c: round(margin(c[0], c[1], strays=around(c[0], c[1]), **c[2]), 1), cases.values())))


@gate('45 degrees or more around the sum, output (0 to 10 nF), CV depth, -5 V and lamp amplifiers; the amplifier under test uses the TI model')
def signal_loops(run):
    found = signal_margins(run, {('mix', '0'): 20e-12, ('mout', '0'): 10e-12})
    return min(found.values()) >= 45, found


@gate('CV steps over the whole range, also from far below and above it, settle to 90 % within 100 us; the step 0 to 0.5 V is reported; gain never above 1.1, no oscillation')
def steps(run):
    def one(c):
        chip, n, (a, b) = c
        source, out = stage(n)
        t, y = tran(f'v({source}) v({out})', 0.5e-6, 6e-3, chip=chip, knobs=setup(n, 0.0, 1.0),
                    sources={'IN 1' if n == MASTER else f'IN {n}': 'DC 1', CV[n]: f'PULSE({a} {b} 2m 1u 1u 1 2)'})
        g = -y[:, 1] / y[:, 0]
        before, after = g[np.searchsorted(t, 1.9e-3)], g[-1]
        share = (g - before) / (after - before)
        settled = lambda level: float(t[np.where((t > 2e-3) & (np.abs(1 - share) > 1 - level))[0][-1]] - 2e-3) if (np.abs(1 - share[t > 2e-3]) > 1 - level).any() else 0.0
        late = share[t > 3e-3]
        return {'t90': settled(0.9), 't99': settled(0.99), 'peak': float(g.max()), 'low': float(g.min()), 'ripple': float(np.ptp(late))}
    kinds = ((0, 5), (5, 0), (-5, 10), (10, -5))
    cases = [(chip, n, k) for chip in CHIPS for n in (1, MASTER) for k in (*kinds, (0, 0.5))]
    rows = dict(zip(cases, run(one, cases)))
    fine = max(r['t90'] for c, r in rows.items() if c[2] in kinds) <= 100e-6 and max(r['peak'] for r in rows.values()) <= 1.1 and max(r['ripple'] for r in rows.values()) < 0.005
    found = {f'{a:g} to {b:g} V, 90 % and 99 %, us': [round(1e6 * max(r[k] for c, r in rows.items() if c[2] == (a, b)), 1) for k in ('t90', 't99')] for a, b in (*kinds, (0, 0.5))}
    return fine, found | {'highest gain': round(max(r['peak'] for r in rows.values()), 3), 'lowest gain': round(min(r['low'] for r in rows.values()), 3)}


@gate('a ramp of 0 to 5 V in 10 ms from silence is followed within 1 ms; the jump at the start is reported')
def ramp(run):
    def one(chip):
        t, y = tran('v(in1) v(sum) v(level1) v(cvd1)', 1e-6, 14e-3, chip=chip, knobs=setup(1, 0.0, 1.0), sources={'IN 1': 'DC 1', 'CV 1': 'PWL(0 0 2m 0 12m 5)'})
        have, want = -y[:, 1], np.clip(law(y[:, 2] + y[:, 3]), 0, None)
        starts = t[np.argmax(want > 1e-3)]
        behind = np.abs(have - want) > 0.005
        inside = (t > starts) & (want < 0.97)
        joined = float(t[np.where(behind & inside)[0][-1]] - starts) if (behind & inside).any() else 0.0
        jump = float(np.max(have[(t > starts) & (t < starts + 2e-3)][20:] - have[(t > starts) & (t < starts + 2e-3)][:-20]))     # over 20 us
        return joined, jump
    rows = dict(zip(CHIPS, run(one, CHIPS)))
    return max(j for j, _ in rows.values()) <= 1e-3, {chip: {'follows after, ms': round(1e3 * j, 2), 'largest jump of gain within 20 us': round(k, 4)} for chip, (j, k) in rows.items()}


@gate('40 mV or less at OUT, inputs grounded, everything open, with every offset at its listed value in the worst direction')
def dc_offset(run):
    def one(c):
        chip, sign = c
        amps = CHIPS[chip]['offset']
        # The channels add in SUM and are inverted once more than the master's own offset, so the master gets the other sign.
        cells = {(n, 'audio'): (CHIPS[chip]['db'], sign * amps * (-1 if n == MASTER else 1)) for n in spec.ROWS}
        return abs(float(point('v(out)', chip=chip, cells=cells, offsets={'sum': -sign * VOS, 'drive': sign * VOS}, knobs=OPEN)[0]))
    rows = {chip: max(run(one, [(chip, 1), (chip, -1)])) for chip in CHIPS}
    single = {chip: math.sqrt(5) * CHIPS[chip]['offset'] * R[RF[1]] for chip in CHIPS}
    rf = R[RF[1]]
    return max(rows.values()) <= 0.04, {
        'worst direction, mV': {c: round(1e3 * v, 1) for c, v in rows.items()}, 'random sum of the five cells, mV': {c: round(1e3 * v, 1) for c, v in single.items()},
        'change for a full CV step, per channel, mV': {'SSI2164, typical (-60 dB of 0.775 V)': round(0.775 * rf / 30e3, 2), 'V2164, typical': round(1.5 * rf / 30e3, 1), 'V2164, limit': round(8.5 * rf / 30e3, 1)},
        'note': 'neither maker prints a limit for the output offset current: 150 nA and 50 nA are listed as typical'}


@gate('within 1 dB of 1 kHz at 20 kHz, IN to OUT with everything open')
def response(run):
    def one(c):
        d = spice(deck('ac lin 1 1000 1000\nwrdata out1 vdb(out)\nac lin 1 20000 20000\nwrdata out2 vdb(out)', chip=c[0], bandwidth=c[1], sources={'IN 1': 'DC 0 AC 1'}))
        return float(d[1][0, 1] - d[0][0, 1])
    cases = [(chip, bw) for chip in CHIPS for bw in (BANDWIDTH, BANDWIDTH / 2)]
    rows = run(one, cases)
    return max(map(abs, rows)) <= 1, {'at 20 kHz, dB': round(rows[0], 2), 'cell bandwidth halved, dB': round(min(rows), 2)}


@gate('150 uV RMS or less at OUT with everything open, 20 Hz to 20 kHz, inputs grounded; all LEVEL at zero is reported')
def noise(run):
    def one(c):
        d = spice(deck('noise v(out) VJJ1 dec 20 20 20k 1\nsetplot noise1\nwrdata out onoise_spectrum', chip=c[0], knobs=c[1], sources={'IN 1': 'DC 0 AC 1'}, noisy=True))[0]
        return float(np.sqrt(np.trapezoid(d[:, 1] ** 2, d[:, 0])))
    rows = dict(zip(CHIPS, run(one, [(chip, OPEN) for chip in CHIPS])))
    shut = dict(zip(CHIPS, run(one, [(chip, CLOSED) for chip in CHIPS])))
    all_shut = dict(zip(CHIPS, run(one, [(chip, CLOSED | {LEVEL[MASTER]: 0.0}) for chip in CHIPS])))
    return max(rows.values()) <= 150e-6, {'everything open, uV': {c: round(1e6 * v, 1) for c, v in rows.items()}, 'channels at zero, master open, uV': {c: round(1e6 * v, 1) for c, v in shut.items()},
                                          'all LEVEL at zero, uV': {c: round(1e6 * v, 1) for c, v in all_shut.items()},
                                          'note': 'a closed cell is counted with its noise at unity gain, because the makers list no other value; that is cautious'}


@gate('the clip lamp lights when SUM is between 85 and 95 % of the op amp supply, both polarities, 11.4 to 12.6 V bus')
def lamp(run):
    pairs = {name: (_find(top, node_), _find(node_, '0')) for name, top, node_ in (('sense', 'sum', 'clip'), ('high', 'vcc', 'clip_hi'), ('low', 'vee', 'clip_lo'))}

    def one(c):
        bus, sign, corner = c
        a, b = pairs['sense']
        u, d = pairs['high' if sign > 0 else 'low']
        tweaks = {a: R[a] * (1 + 0.01 * corner), b: R[b] * (1 - 0.01 * corner), u: R[u] * (1 - 0.01 * corner), d: R[d] * (1 + 0.01 * corner)}
        offset = -sign * corner * (2.5e-3 + 25e-9 * 50e3)
        x, y = sweep('v(sum) v(lamp_k) v(vcc) v(vee) v(lamp_a)', 'IN 1', 0, -sign * 7, -sign * 0.005, bus=bus, tweaks=tweaks, comparator=offset,
                     knobs=CLOSED | {LEVEL[1]: 1.0, LEVEL[2]: 1.0}, sources={'IN 2': f'DC {-sign * 5.5}'})
        lit = np.where(y[:, 1] < y[:, 3] + 2)[0]
        i = lit[0]
        assert i > 0 and len(lit) == len(x) - i, 'the lamp must be dark at first and stay lit'
        return y[i, 0] / (y[i, 2] if sign > 0 else y[i, 3]), (y[-1, 2] - y[-1, 4]) / R[_find('vcc', 'lamp_a')]
    cases = list(itertools.product((MIN_BUS, 12.0, MAX_BUS), (1, -1), (-1, 0, 1)))
    rows = run(one, cases)
    share = [s for s, _ in rows]
    return 0.85 <= min(share) and max(share) <= 0.95, {'share of the supply, nominal, %': round(100 * share[7], 1), 'with tolerances, %': [round(100 * min(share), 1), round(100 * max(share), 1)],
                                                       'lamp current, mA': [round(1e3 * min(c for _, c in rows), 2), round(1e3 * max(c for _, c in rows), 2)]}


@gate('slider lamps: LEVEL 0.8 to 1.5 mA fully up, 0.05 mA or less at zero and with a negative CV there, 0.4 mA or more from a CV of 5 V alone; MASTER 0.4 mA or more '
      'on average for a sine of 5 V peak at OUT, dark in silence; 10 mA or less at every extreme')
def slider_lamps(run):
    ohm = {n: R[_find('master_e' if n == MASTER else f'level{n}_e', '0')] for n in spec.ROWS}

    def level(c):
        n, travel, cv = c
        return 1e3 * float(point(f'v(level{n}_e)', knobs={LEVEL[n]: travel, DEPTH[n]: 1.0}, sources={CV[n]: f'DC {cv}'})[0]) / ohm[n]
    states = ((1.0, 0), (0.5, 0), (0.0, 0), (0.0, -5), (0.0, 5), (1.0, 12))
    cases = [(n, *c) for n in CHANNELS for c in states]
    rows = dict(zip(cases, run(level, cases)))
    pick = lambda c: [rows[n, *c] for n in CHANNELS]

    def master(volt):
        t, y = tran('v(master_e) v(out)', 1e-5, 10e-3, knobs=setup(1, 1.0), sources={'IN 1': f'SIN(0 {volt} 500)'})
        half = t >= 4e-3                # whole periods; the time steps of ngspice are not equal
        return 1e3 * float(np.trapezoid(np.maximum(y[half, 0], 0), t[half]) / (t[-1] - t[half][0])) / ohm[MASTER], 1e3 * float(y[:, 0].max()) / ohm[MASTER]
    loud, quiet, over = run(master, (5, 0, 12))
    fine = 0.8 <= min(pick((1.0, 0))) and max(pick((1.0, 0))) <= 1.5 and max(pick((0.0, 0)) + pick((0.0, -5))) <= 0.05 and min(pick((0.0, 5))) >= 0.4
    return fine and loud[0] >= 0.4 and quiet[1] <= 0.05 and max(*rows.values(), over[1]) <= 10, {
        'LEVEL, up, middle, down, mA': [round(max(pick(c)), 3) for c in states[:3]], 'LEVEL down with a CV of -5 and 5 V, mA': [round(max(pick(c)), 3) for c in states[3:5]],
        'LEVEL up with a CV of 12 V, mA': round(max(pick(states[5])), 2), 'MASTER, mean for 5 V peak at OUT, mA': round(loud[0], 2), 'MASTER, peak at the limit of the output, mA': round(over[1], 2)}


@gate('OUT shorted and 12 V on every input, module on and off: every part inside its ratings')
def faults(run):
    out_r = _find('drive', 'out')
    drive = abs(float(point('v(drive)', load=1e-3, bus=MAX_BUS, sources={'IN 1': 'DC 12', 'IN 2': 'DC 12'})[0]))
    amps = drive / R[out_r]
    found = {'OUT short, mA': round(1e3 * amps, 1), 'output resistor, mW': round(1e3 * amps * drive)}

    def one(c):
        chip, bus, volt, travel = c
        rows = [f'v(cvd{n}_p)' for n in spec.ROWS] + [f'v(cvd{n}_fb)' for n in spec.ROWS] + [f'v(vc{n})' for n in spec.ROWS] + [f'v(s{n})' for n in spec.ROWS]
        knobs = {k: travel for k in (*LEVEL.values(), *DEPTH.values())}
        v = np.array(point(' '.join(rows), chip=chip, bus=bus, knobs=knobs, sources={spec.JACKS[r][0]: f'DC {volt}' for r in spec.INPUTS}, end=0))
        return float(np.abs(v[10:15]).max()), float(v[10:15].min()), float(np.abs(v[15:]).max())
    rows = run(one, list(itertools.product(CHIPS, (MAX_BUS, 0.0), (-12, 12), (0.0, 1.0))))
    # With the module off the op amp and cell inputs can be held near GND by their protection diodes, so the resistors alone set the current.
    into_opamp = 12 / R[_find('depth1_w', 'cvd1_p')]
    into_cell = 12 / (R[AUDIO[1]] * 0.999)
    found |= {'control pin, highest and lowest V': [round(max(r[0] for r in rows), 2), round(min(r[1] for r in rows), 4)], 'cell output, largest V': round(max(r[2] for r in rows), 2),
              'into an op amp input, module off, mA': round(1e3 * into_opamp, 2), 'into a cell input, mA': round(1e3 * into_cell, 2)}
    # Ratings: 65 mA short circuit and 10 mA input current of the op amp, 0.25 W of the resistor, control pin inside the supplies, 1 mA cell input.
    return (amps < 65e-3 and amps * drive < 0.25 and into_opamp < 10e-3 and into_cell < 1e-3 and max(r[0] for r in rows) < 9.5 and max(r[2] for r in rows) < 0.75), found


@gate('70 mA or less per rail by data sheet maxima, below the 120 mA hold current of the fuse at 50 C')
def supply_current(run):
    count = lambda mpn: sum(p['MPN'] == mpn for p in PLACED.values())
    quiet = 8.0 * count('SSI2164S-TU') + 1.5 * (4 * count('OPA4197IPWR') + 2 * count('OPA2197IDR'))
    five = -float(point('i(vreg)', knobs=OPEN | {d: 1.0 for d in DEPTH.values()})[0]) * 1e3
    lit = (MAX_BUS * 2 - 3) / R[_find('vcc', 'lamp_a')] * 1e3
    # Four channels fully up and a sine of 5 V peak at OUT: 1.1 mA in each LEVEL lamp, 0.7 mA on average in MASTER.
    sliders = 1e3 * (len(CHANNELS) * 2.5 / R[_find('level1_e', '0')] + 5 / math.pi / R[_find('master_e', '0')])
    plus, minus = quiet + 0.8 + 6.0 + five + lit + sliders, quiet + 0.8 + lit + 10 * 0.12 + 1.1
    drop = lambda ma: ma * 1e-3 * FUSE_R + 0.35
    return max(plus, minus) <= 70, {'+12 V, mA': round(plus, 1), '-12 V, mA': round(minus, 1), 'load of +5 V, mA': round(five, 2), 'of the +12 V current, slider lamps, mA': round(sliders, 1),
                                    'fuse and Schottky at the highest fuse resistance, V': round(drop(max(plus, minus)), 2),
                                    'note': 'without signal and load current; OUT shorted adds up to 12 mA to one rail'}


def build(only: list[str]) -> dict:
    LIBRARY[:] = [models()]
    with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        def run(function, items):
            return list(pool.map(function, items))
        out = {}
        for name, limit, function in GATES:
            if only and name not in only:
                continue
            start = time.monotonic()
            ok, found = function(run)
            out[name] = {'limit': limit, 'status': 'PASS' if ok else 'FAIL', 'found': found}
            print(f'{out[name]["status"]} {name}: {json.dumps(found)} ({time.monotonic() - start:.0f} s)', flush=True)
    return {'circuit_sha256': circuit_digest(),
            'models': [{k: OPAMP[k] for k in ('part', 'title', 'url', 'sha256')},
                       {'part': 'SSI2164 and V2164', 'title': 'Behavioural cell written from the data sheets in sim/run.py; not a maker\'s model'}],
            'conditions': 'Digital simulation; nothing was measured. The op amps are a simple 10 MHz model except in the phase margin gates, where the amplifier '
                          'under test uses the TI model. The diodes are fits to the data sheets.', 'gates': out}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('gates', nargs='*', help='run only these gates and do not write results.json')
    options = parser.parse_args()
    if options.check:
        found = json.loads(RESULTS.read_text())
        failed = [k for k, v in found['gates'].items() if v['status'] != 'PASS']
        if found['circuit_sha256'] != circuit_digest() or failed:
            print(f'FAIL: failed gates {failed}, or the results belong to another circuit; run sim/run.py')
            return 1
        print(f'PASS: {len(found["gates"])} recorded gates belong to this circuit')
        return 0
    found = build(options.gates)
    if not options.gates:
        RESULTS.write_text(json.dumps(found, indent=1) + '\n')
    return any(g['status'] != 'PASS' for g in found['gates'].values())


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python3
"""Schematic gate, from KiCad's own ERC and netlist exports.

    python3 verify.py [--mutate]

check_nets() traces the circuit from the jacks and the header with the data sheet pin numbers below, without reading the
specification: it also runs on the pad nets of a board file. Every net it passes must hold exactly the listed terminals. The
netlist is then compared with the specification, and every part with the component inventory. --mutate breaks a copy once per
rule and requires the matching finding.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec  # noqa: E402

REPO = HERE.parents[2]
KICAD = '10.0.9'
INVENTORY = REPO / '.claude/skills/component-spec-audit/references/inventory.json'
FIELDS = ('MPN', 'Manufacturer', 'LCSC')
KINDS = {line[3]: kind for kind, line in spec.LINES.items()}

# Data sheet pins. Two-pin resistors, capacitors and fuses have no polarity and need no entry.
PINS = {
    'power': {**dict.fromkeys(('1', '2'), 'neg'), **dict.fromkeys('345678', 'gnd'), **dict.fromkeys(('9', '10'), 'pos')},  # Doepfer A-100 10-pin bus
    'opamp': {'1': 'out1', '2': 'in1-', '3': 'in1+', '7': 'out2', '6': 'in2-', '5': 'in2+', '8': 'out3', '9': 'in3-', '10': 'in3+',
              '14': 'out4', '13': 'in4-', '12': 'in4+', '4': 'v+', '11': 'v-'},                                            # OPA4197 PW, TI SBOS737
    'dual': {'1': 'out1', '2': 'in1-', '3': 'in1+', '7': 'out2', '6': 'in2-', '5': 'in2+', '8': 'v+', '4': 'v-'},          # OPA2197 D, TI SBOS737
    'comparator': {'1': 'out1', '2': 'in1-', '3': 'in1+', '7': 'out2', '6': 'in2-', '5': 'in2+', '8': 'v+', '4': 'v-'},    # LM393B PW, TI SLCS005
    'vca': {'2': 'in1', '3': 'vc1', '4': 'out1', '7': 'in2', '6': 'vc2', '5': 'out2', '10': 'in3', '11': 'vc3', '12': 'out3',
            '15': 'in4', '14': 'vc4', '13': 'out4', '16': 'v+', '9': 'v-', '8': 'gnd', '1': 'mode'},                       # SSI2164 Rev. 3.4; V2164M/D is equal
    'regulator': {'1': 'out', '2': 'gnd', '3': 'gnd', '6': 'gnd', '7': 'gnd', '8': 'in', '4': 'nc', '5': 'nc'},            # UA78L05 D, TI SLVS010X
    'diodes': {'1': 'a', '2': 'k', '3': 'mid'},                                                                            # BAV99: anode 1, cathode 2, 3 common
    'diode': {'1': 'k', '2': 'a'},                                                                                         # SOD-123 footprint: pad 1 is the cathode band
    'schottky': {'1': 'k', '2': 'a'},                                                                                      # D_SMA footprint: pad 1 is the cathode band
    'lamp': {'1': 'k', '2': 'a'},                                                                                          # Everlight drawing, square pad 1 is the cathode
    'small100k': {'1': 'ccw', '2': 'wiper', '3': 'cw', '4': 'tab', '5': 'tab'},                                            # RV09AF drawing
    'slider': {'1': 'low', '2': 'wiper', '3': 'high', 'L': 'free', 'E': 'lamp-k', 'B': 'lamp-a'},                          # PTL, page 4, Circuit: B (+), E (-), L dummy
    'jack': {'T': 'tip', 'TN': 'switch', 'S': 'sleeve'},
}
SECTIONS = '1234'


def kicad(*args) -> str:
    r = subprocess.run(['kicad-cli', *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f'kicad-cli {" ".join(map(str, args))} failed: {r.stdout}{r.stderr}')
    return r.stdout.strip()


def read_netlist(path: Path):
    """({net name: set of (ref, pin)}, {ref: (MPN, manufacturer, LCSC code, footprint)})."""
    root = ET.parse(path).getroot()
    nets = {n.get('name'): {(x.get('ref'), x.get('pin')) for x in n.iter('node')} for n in root.iter('net')}
    parts = {c.get('ref'): (*(c.findtext(f'fields/field[@name="{f}"]') or '' for f in FIELDS), c.findtext('footprint').split(':')[-1])
             for c in root.iter('comp')}
    return nets, parts


class Trace:
    """Follows nets through parts, and collects findings instead of stopping.

    A terminal is written kind.pin, such as pot.cw, or only the kind for a part without polarity. Op amp and 2164 terminals
    leave out the section, because any section may do any job."""

    def __init__(self, nets, kinds):
        self.nets, self.kinds, self.errors, self.sum_node = nets, kinds, [], None
        self.at = {node: name for name, nodes in nets.items() for node in nodes}

    def need(self, ok, message):
        if not ok:
            self.errors.append(message)
        return ok

    def terminal(self, node):
        ref, pin = node
        kind = self.kinds.get(ref, '?')
        return f'{kind}.{re.sub("[1-4]", "", PINS[kind].get(pin, pin))}' if kind in PINS else kind

    def pin(self, ref, name):
        """The net of a named pin."""
        return next((self.at.get((ref, p)) for p, n in PINS[self.kinds[ref]].items() if n == name), None)

    def holds(self, net, want, label):
        """The net has exactly these terminals, written as '2*kind.pin kind'."""
        expected = []
        for item in want.split():
            count, _, name = item.rpartition('*')
            expected += [name] * int(count or 1)
        have = sorted(map(self.terminal, self.nets.get(net, ())))
        self.need(have == sorted(expected), f'{label}: {net} holds {", ".join(have)}, expected {", ".join(sorted(expected))}')

    def across(self, net, kind, label):
        """Far net of the only unpolarized part of a kind on a net."""
        found = sorted({r for r, _ in self.nets.get(net, ()) if self.kinds.get(r) == kind})
        if not self.need(len(found) == 1, f'{label}: expected one {kind} on {net}, found {found}'):
            return None
        a, b = (self.at.get((found[0], p)) for p in '12')
        return b if a == net else a

    def between(self, a, b, kind, label):
        """At least one part of a kind joins two nets."""
        self.need(any(self.kinds.get(r) == kind and {self.at.get((r, '1')), self.at.get((r, '2'))} == {a, b} for r, _ in self.nets.get(a, ())),
                  f'{label}: no {kind} between {a} and {b}')

    def owner(self, net, terminal, label):
        """(reference, section) of the only such terminal on a net."""
        found = [(r, PINS[self.kinds[r]][p]) for r, p in self.nets.get(net, ()) if self.terminal((r, p)) == terminal]
        if not self.need(len(found) == 1, f'{label}: expected one {terminal} on {net}, found {len(found)}'):
            return None, ''
        ref, name = found[0]
        return ref, ''.join(c for c in name if c in SECTIONS)

    def amp(self, net, side, label, kind='opamp'):
        """(output net, net of the other input) of the amplifier that has one input on a net."""
        ref, n = self.owner(net, f'{kind}.in{side}', label)
        return (self.pin(ref, f'out{n}'), self.pin(ref, f'in{n}{"+" if side == "-" else "-"}')) if ref else (None, None)

    def loose(self, node):
        net = self.at.get(node)
        return net is None or (len(self.nets[net]) == 1 and net.startswith('unconnected-'))


def _power(t: Trace) -> None:
    gnd, vcc, vee, p5 = spec.GND, spec.VCC, spec.VEE, spec.P5V
    header = next((r for r, k in t.kinds.items() if k == 'power'), None)
    rail = {name: {t.at.get((header, p)) for p, n in PINS['power'].items() if n == name} for name in ('neg', 'gnd', 'pos')}
    t.need(rail['gnd'] == {gnd}, f'power header: ground pins are on {rail["gnd"]}')
    for name, supply, first, second in (('pos', vcc, 'a', 'k'), ('neg', vee, 'k', 'a')):
        label = f'{"+12" if name == "pos" else "-12"} V entry'
        if not t.need(len(rail[name]) == 1, f'{label}: header pins are on {rail[name]}'):
            continue
        raw = next(iter(rail[name]))
        t.holds(raw, f'2*power.{name} schottky.{first}', label)
        middle = t.pin(t.owner(raw, f'schottky.{first}', label)[0] or header, second)
        t.holds(middle, f'schottky.{second} fuse', label)
        t.need(t.across(middle, 'fuse', label) == supply, f'{label}: the fuse does not feed {supply}')
        t.between(supply, gnd, '10u', f'{label}, bulk')
        near = sum(1 for r in {r for r, _ in t.nets.get(supply, ())} if t.kinds[r] == '100n' and {t.at.get((r, p)) for p in '12'} == {supply, gnd})
        t.need(near == 9, f'{supply} has {near} decoupling capacitors, needs 9')
    chips = lambda pin: f'4*opamp.{pin} 3*vca.{pin} dual.{pin} comparator.{pin}'
    t.holds(vcc, f'fuse 10u 9*100n {chips("v+")} 100R 12.1k 8.2k', 'VCC')
    t.holds(vee, f'fuse 10u 9*100n {chips("v-")} 12.1k schottky.a', 'VEE')      # the last one is the clamp for a missing -12 V
    clamp, _ = t.owner(vee, 'schottky.a', 'VEE clamp')
    t.need(clamp and t.pin(clamp, 'k') == gnd, 'VEE clamp: its cathode is not on GND')
    feed = t.across(vcc, '100R', '+5 V supply')
    t.holds(feed, '100R 1u regulator.in', '+5 V supply, regulator input')
    t.between(feed, gnd, '1u', '+5 V supply, regulator input')
    t.between(p5, gnd, '10u', '+5 V supply, output')
    t.holds(p5, 'regulator.out 10u 3*slider.high 2*slider.low 51k', '+5 V loads')
    for ref, kind in t.kinds.items():
        if kind == 'regulator':
            t.need(all(t.at.get((ref, p)) == gnd for p in '2367') and all(t.loose((ref, p)) for p in '45'), f'{ref}: ground or unused pins are wrong')


def _depth(t: Trace, n: int, cv: str, knob: dict) -> str | None:
    """CV depth: (2 w - 1) times the CV. Returns its output net."""
    label = f'CV depth {n}'
    t.holds(cv, 'jack.tip 100k small100k.cw', f'CV {n}')
    t.need((knob['ccw'], knob['cw']) == (spec.GND, cv), f'{label} pot: clockwise is not the CV of its row')
    sense = t.across(cv, '100k', label)
    t.holds(sense, '2*100k 22p opamp.in-', label)
    depth, plus = t.amp(sense, '-', label)
    t.between(sense, depth, '100k', f'{label} feedback')
    t.between(sense, depth, '22p', f'{label} feedback')
    t.holds(plus, '10k opamp.in+', label)
    t.holds(knob['wiper'], '10k small100k.wiper', label)
    t.between(plus, knob['wiper'], '10k', label)
    t.holds(depth, 'opamp.out 100k 22p 46.4k' + ('' if n == spec.MASTER else ' 100k'), label)     # the second 100k feeds the lamp
    return depth


def _cell_input(t: Trace, chip: str, cell: str, label: str) -> str | None:
    """Checks the RC network of a cell and returns the net behind its input resistor."""
    pin = t.pin(chip, f'in{cell}')
    t.holds(pin, '51k 499R vca.in', f'{label} input')
    middle = t.across(pin, '499R', f'{label} RC network')
    t.holds(middle, '499R 560p', f'{label} RC network')
    t.between(middle, spec.GND, '560p', f'{label} RC network')
    return t.across(pin, '51k', f'{label} input')


def _amplifier(t: Trace, n: int, tip: dict, pot: dict, total: str | None) -> tuple[set, str | None, str | None]:
    """The linear 2164 amplifier of row n. Returns its cells, the net of its audio output and the output of its CV depth."""
    master = n == spec.MASTER
    cv, level, knob = ('MASTER CV', 'MASTER LEVEL', 'MASTER CV depth') if master else (f'CV {n}', f'LEVEL {n}', f'CV depth {n}')
    depth = _depth(t, n, tip[cv], pot[knob])
    t.need((pot[level]['low'], pot[level]['high']) == (spec.GND, spec.P5V), f'{level} slider: up is not +5 V')
    t.holds(pot[level]['wiper'], 'slider.wiper 46.4k' + ('' if master else ' 100k'), level)
    node = t.across(pot[level]['wiper'], '46.4k', level)
    label = f'summing node {n}'
    t.holds(node, '2*46.4k 1.5M 100p vca.out opamp.in- diodes.mid', label)
    t.between(depth, node, '46.4k', f'CV depth {n} to its summing node')
    t.between(node, spec.N5V, '1.5M', f'dead zone {n}')
    pair, _ = t.owner(node, 'diodes.mid', f'clamp {n}')
    t.need(pair and t.at.get((pair, '1')) == t.at.get((pair, '2')) == spec.GND, f'clamp {n}: not one diode each way to GND')
    drive, plus = t.amp(node, '-', f'servo {n}')
    t.need(plus == spec.GND, f'servo {n}: the non-inverting input is on {plus}')
    t.between(drive, node, '100p', f'servo {n}')
    t.holds(drive, 'opamp.out 100p diode.a', f'servo {n}')                      # anode at the op amp: it can only push the control voltage up
    diode, _ = t.owner(drive, 'diode.a', f'servo diode {n}')
    behind = t.pin(diode, 'k') if diode else None
    t.holds(behind, 'diode.k 4.7k', f'servo diode {n}')
    control = t.across(behind, '4.7k', f'control net {n}')
    t.holds(control, '4.7k 2*vca.vc', f'control net {n}')
    cells = {(r, PINS['vca'][p][2:]) for r, p in t.nets.get(control, ()) if t.kinds.get(r) == 'vca'}
    t.need(len({r for r, _ in cells}) == 1, f'amplifier {n}: its two cells are not in one chip: {sorted(cells)}')
    reference = t.owner(node, 'vca.out', f'reference cell {n}')
    if not t.need(reference in cells and len(cells) == 2, f'amplifier {n}: the cell on its summing node has another control net'):
        return cells, None, depth
    t.need(_cell_input(t, *reference, f'reference cell {n}') == spec.N5V, f'reference cell {n}: not fed from -5 V')
    audio, = cells - {reference}
    source = _cell_input(t, *audio, f'audio cell {n}')
    t.need(source == (total if master else tip[f'IN {n}']), f'audio cell {n}: fed from {source}')
    if not master:
        t.holds(tip[f'IN {n}'], 'jack.tip 51k', f'IN {n}')
    return cells, t.pin(audio[0], f'out{audio[1]}'), depth


def _sum(t: Trace) -> str | None:
    """The sum amplifier, found from the only node with four cell outputs. Returns its output net."""
    found = [net for net, nodes in t.nets.items() if net != spec.GND and sum(t.terminal(x) == 'vca.out' for x in nodes) > 1]
    t.sum_node = found[0] if len(found) == 1 else None
    if not t.need(t.sum_node, f'audio summing node: found {found}'):
        return None
    t.holds(t.sum_node, '4*vca.out opamp.in- 50k 47p', 'audio summing node')
    total, plus = t.amp(t.sum_node, '-', 'sum amplifier')
    t.need(plus == spec.GND, f'sum amplifier: the non-inverting input is on {plus}')
    t.between(t.sum_node, total, '50k', 'sum amplifier feedback')
    t.between(t.sum_node, total, '47p', 'sum amplifier feedback')
    t.holds(total, 'opamp.out 50k 47p 51k 100k', 'SUM')
    return total


def _output(t: Trace, node: str | None, out: str) -> str | None:
    """Returns the output net of the amplifier, before the protection resistor."""
    t.holds(node, 'vca.out opamp.in- 50k 47p', 'output amplifier')
    drive, plus = t.amp(node, '-', 'output amplifier')
    t.need(plus == spec.GND, f'output amplifier: the non-inverting input is on {plus}')
    t.holds(drive, 'opamp.out 47p 1k-out dual.in+', 'output amplifier')
    t.between(node, drive, '47p', 'output amplifier')
    t.holds(out, 'jack.tip 1k-out 50k', 'OUT')
    t.between(drive, out, '1k-out', 'OUT')
    t.between(node, out, '50k', 'output feedback, from the jack side')
    return drive


def _slider_lamps(t: Trace, pot: dict, depth: dict, drive: str | None) -> None:
    """The slider's lamp in the feedback of an amplifier, its current set by 2.2k, one diode the other way round."""
    sources = {'MASTER LEVEL': (drive, 'dual')}
    for n in spec.ROWS[:4]:
        level, label = f'LEVEL {n}', f'LEVEL {n} lamp'
        half = t.across(pot[level]['wiper'], '100k', label)
        t.holds(half, '2*100k opamp.in+', label), t.between(half, depth[n], '100k', f'{label}, CV')
        sources[level] = half, 'opamp'
    for name, (source, kind) in sources.items():
        label, low, high = f'{name} lamp', pot[name]['lamp-k'], pot[name]['lamp-a']
        t.holds(low, f'slider.lamp-k {kind}.in- 2.2k diodes.a', label), t.between(low, spec.GND, '2.2k', label)
        t.holds(high, f'slider.lamp-a {kind}.out diodes.mid', label)
        t.need(t.amp(low, '-', label, kind) == (high, source), f'{label}: its amplifier does not follow the right voltage')
        back, _ = t.owner(high, 'diodes.mid', label)
        t.need(back and t.at.get((back, '1')) == low and t.loose((back, '2')), f'{label}: the diode does not run against the lamp')


def _lamp(t: Trace, total: str | None) -> None:
    sense = t.across(total, '100k', 'clip lamp, sensing SUM')
    t.holds(sense, '2*100k comparator.in+ comparator.in-', 'clip lamp divider')
    t.between(sense, spec.GND, '100k', 'clip lamp divider')
    outputs = set()
    for side, other, supply in (('-', '+', spec.VCC), ('+', '-', spec.VEE)):
        label = f'clip threshold at {supply}'
        output, threshold = t.amp(sense, side, label, 'comparator')
        t.holds(threshold, f'12.1k 10k comparator.in{other}', label)
        t.between(threshold, supply, '12.1k', label)
        t.between(threshold, spec.GND, '10k', label)
        outputs.add(output)
    lamp = next((r for r, k in t.kinds.items() if k == 'lamp'), None)
    t.need(outputs == {t.pin(lamp, 'k')}, f'clip lamp: the comparators do not both pull its cathode: {outputs}')
    t.holds(t.pin(lamp, 'k'), 'lamp.k 2*comparator.out', 'clip lamp cathode')
    t.holds(t.pin(lamp, 'a'), 'lamp.a 8.2k', 'clip lamp anode')
    t.between(t.pin(lamp, 'a'), spec.VCC, '8.2k', 'clip lamp anode')


def _reference(t: Trace) -> None:
    t.holds(spec.N5V, 'dual.out 6*51k 5*1.5M 22p', '-5 V loads')
    dual, n = t.owner(spec.N5V, 'dual.out', '-5 V reference')
    if dual:
        node = t.pin(dual, f'in{n}-')
        t.need(t.pin(dual, f'in{n}+') == spec.GND, '-5 V reference: the non-inverting input is not on GND')
        t.holds(node, '2*51k 22p dual.in-', '-5 V reference')
        t.between(node, spec.P5V, '51k', '-5 V reference')
        t.between(node, spec.N5V, '51k', '-5 V reference')


def check_nets(board: str, nets: dict[str, set], kinds: dict[str, str] | None = None) -> list[str]:
    """Findings of the circuit rules on {net name: {(ref, pin)}}, from a schematic or from board pads."""
    kinds = kinds or {ref: KINDS[p['MPN']] for ref, p in spec.placed(board).items()}
    t = Trace(nets, kinds)
    gnd = spec.GND
    _power(t)

    tip = {}
    for ref, (name, _) in spec.JACKS.items():
        tip[name] = t.at.get((ref, 'T'))
        t.need(t.at.get((ref, 'S')) == gnd, f'{name} jack: sleeve is on {t.at.get((ref, "S"))}')
        if name == 'OUT':
            t.need(t.loose((ref, 'TN')), f'OUT jack: switch contact is on {t.at.get((ref, "TN"))}')
        else:
            t.need(t.at.get((ref, 'TN')) == gnd, f'{name} jack: switch contact is on {t.at.get((ref, "TN"))}, not GND')
    pot = {}
    for ref, (name, *_) in spec.POTS.items():
        if kinds.get(ref) == 'slider':
            pot[name] = {n: t.pin(ref, n) for n in ('low', 'wiper', 'high', 'lamp-a', 'lamp-k')}
            if ref in ('RV2', 'RV4'):       # upside down on the board, so terminal 1 is the upper end
                pot[name].update(low=pot[name]['high'], high=pot[name]['low'])
            t.need(t.loose((ref, 'L')), f'{name} slider: the dummy pin L is connected')
        else:
            pot[name] = {n: t.pin(ref, n) for n in ('ccw', 'wiper', 'cw')}
            t.need(all(t.at.get((ref, p)) == gnd for p in '45'), f'{name} pot: a mounting tab is not on GND')

    mix, used, depth, drive = set(), set(), {}, None
    total = _sum(t)
    for n in spec.ROWS:
        cell = _amplifier(t, n, tip, pot, total)
        used |= cell[0]
        depth[n] = cell[2]
        if n == spec.MASTER:
            drive = _output(t, cell[1], tip['OUT'])
        else:
            mix.add(cell[1])
    t.need(len(mix) == 1 and mix == {t.sum_node}, f'the audio cells of the channels do not share the summing node: {mix}')

    # Unused cells, and the pins that all cells of a chip share
    chips = [r for r, k in kinds.items() if k == 'vca']
    idle = [(r, n) for r in chips for n in SECTIONS if (r, n) not in used]
    t.need(len(idle) == 2 and all(t.pin(r, f'{name}{n}') == gnd for r, n in idle for name in ('in', 'vc', 'out')), f'unused 2164 cells {idle}: a pin is not on GND')
    for r in chips:
        t.need(t.pin(r, 'gnd') == gnd, f'{r}: the ground pin is on {t.pin(r, "gnd")}')
        t.need(t.loose((r, '1')), f'{r}: MODE is connected, class AB needs it open')
    _lamp(t, total)
    _slider_lamps(t, pot, depth, drive)
    _reference(t)
    return [f'{board}: {e}' for e in t.errors]


def inventory(board: str) -> dict[str, tuple]:
    out = {}
    for line in json.loads(INVENTORY.read_text())['lines']:
        out |= {p['refdes']: (line['mpn'], line['manufacturer'], line['lcsc']) for p in line['placements'] if p['board'] == board and not p['dnp']}
    return out


def check(root: Path, board: str, erc=True) -> list[str]:
    sch = root / spec.FOLDER[board] / 'cad' / f'{board}.kicad_sch'
    errors = []
    with tempfile.TemporaryDirectory() as d:
        if erc:
            kicad('sch', 'erc', '--severity-all', '--format', 'json', '-o', f'{d}/erc.json', sch)
            report = json.loads(Path(f'{d}/erc.json').read_text())
            errors += [f'{board}: ERC {v["type"]}: {v["description"]}' for s in report['sheets'] for v in s['violations']]
        kicad('sch', 'export', 'netlist', '--format', 'kicadxml', '-o', f'{d}/net.xml', sch)
        nets, parts = read_netlist(Path(f'{d}/net.xml'))
    unknown = {r: p[0] for r, p in parts.items() if p[0] not in KINDS}
    if unknown:
        return errors + [f'{board}: unknown parts {unknown}']
    errors += check_nets(board, nets, {r: KINDS[p[0]] for r, p in parts.items()})
    at = {node: name for name, nodes in nets.items() for node in nodes}
    for pin, want in spec.nets(board).items():
        have = at.pop(pin, None)
        if have != want and not (want is None and (have or '').startswith('unconnected-')):
            errors.append(f'{board}: {pin} is on {have}, the specification says {want}')
    errors += [f'{board}: unexpected pin {pin}' for pin in at]
    if (want := {r: (p['MPN'], p['Manufacturer'], p['LCSC'], p['footprint']) for r, p in spec.placed(board).items()}) != parts:
        errors.append(f'{board}: parts differ from the specification: {sorted(set(parts.items()) ^ set(want.items()))}')
    if (listed := inventory(board)) != (have := {r: p[:3] for r, p in parts.items()}):
        errors.append(f'{board}: parts differ from the inventory: {sorted(set(have.items()) ^ set(listed.items()))}')
    return errors


def netlist(board: str) -> dict[str, set]:
    out: dict[str, set] = {}
    for pin, net in spec.nets(board).items():
        out.setdefault(net or f'unconnected-({pin[0]}-{pin[1]})', set()).add(pin)
    return out


def move(*steps):
    """Mutation: put pins on other nets. Pins are written U1.3; a target is a pin or a net name."""
    def change(nets):
        for pin, target in steps:
            node, goal = tuple(pin.split('.')), tuple(target.split('.'))
            net = next(k for k, v in nets.items() if goal in v or k == target)
            for nodes in nets.values():
                nodes.discard(node)
            nets[net].add(node)
    return change


def swap(a, b):
    """Mutation: exchange two pins."""
    def change(nets):
        one, two = tuple(a.split('.')), tuple(b.split('.'))
        x, y = (next(k for k, v in nets.items() if n in v) for n in (one, two))
        nets[x].remove(one), nets[y].remove(two), nets[x].add(two), nets[y].add(one)
    return change


# rule: (expected finding, change to the netlist)
MUTATIONS = {
    'a reversed Schottky on +12 V': (r'\+12 V entry', swap('D1.1', 'D1.2')),
    'a reversed Schottky on -12 V': (r'-12 V entry', swap('D2.1', 'D2.2')),
    'a reversed clamp on VEE': (r'VEE', swap('D3.1', 'D3.2')),
    'a header turned round': (r'power header|V entry: header pins', move(('P1.1', 'D1.2'), ('P1.9', 'D2.1'))),
    'a header ground pin on a rail': (r'power header: ground pins', move(('P1.3', 'P1.1'))),
    'swapped op amp supplies': (r'VCC holds', swap('U5.4', 'U5.11')),
    'swapped 2164 supplies': (r'VCC holds', swap('U2.16', 'U2.9')),
    'swapped comparator supplies': (r'VCC holds', swap('U8.8', 'U8.4')),
    'a missing decoupling capacitor': (r'VEE has 8 decoupling', move(('C14.2', 'GND'))),
    'swapped regulator pins': (r'\+5 V supply', swap('U9.1', 'U9.8')),
    'a regulator ground pin off ground': (r'U9: ground', move(('U9.6', 'U9.8'))),
    'a 2164 ground pin off ground': (r'U1: the ground pin', move(('U1.8', 'VEE'))),
    'a connected MODE pin': (r'U3: MODE', move(('U3.1', 'VCC'))),
    'a reversed LEVEL slider': (r'LEVEL 2 slider: up', swap('RV2.1', 'RV2.3')),
    'a reversed CV depth pot': (r'CV depth 3 pot: clockwise', swap('RV8.1', 'RV8.3')),
    'a wiper swapped with an end': (r'LEVEL 4', swap('RV4.2', 'RV4.3')),
    'the CV jacks of two rows swapped': (r'CV depth 1 pot|CV 1:', swap('J6.T', 'J7.T')),
    'the inputs of two rows swapped': (r'audio cell 3: fed from', swap('J3.T', 'J4.T')),
    'the LEVEL sliders of two rows swapped': (r'to its summing node', swap('RV1.2', 'RV2.2')),
    'swapped CV depth amplifier inputs': (r'CV depth 1: .*opamp\.in\+', swap('U4.2', 'U4.3')),
    'swapped servo inputs': (r'summing node 1', swap('U4.6', 'U4.5')),
    'a reversed servo diode': (r'servo 1|servo diode 1', swap('D101.1', 'D101.2')),
    'a servo without its capacitor': (r'summing node 2', move(('C203.1', 'GND'), ('C203.2', 'GND'))),
    'both clamp diodes the same way': (r'clamp 4', move(('D402.1', 'D402.3'))),
    'a clamp diode off ground': (r'clamp 1: not one diode', move(('D102.2', 'VEE'))),
    'a clamp with a wrong common pin': (r'summing node 3', swap('D302.1', 'D302.3')),
    'no dead zone': (r'dead zone 5', move(('R506.2', 'GND'))),
    'a reference cell fed from +5 V': (r'reference cell 1: not fed from -5 V', move(('R107.1', '+5V'))),
    'an audio cell fed from the reference': (r'audio cell 1: fed from', move(('R110.1', '-5V'))),
    'the cells of an amplifier in two chips': (r'not in one chip', lambda n: (swap('U1.3', 'U2.3')(n), swap('U1.4', 'U2.4')(n), swap('U1.2', 'U2.2')(n))),
    'the cells of an amplifier on two control nets': (r'another control net', swap('U1.3', 'U1.14')),
    'reference and audio outputs swapped': (r'summing node|reference cell', swap('U1.4', 'U1.5')),
    'a cell without its RC network': (r'audio cell 4 (input|RC)', move(('R411.2', 'GND'))),
    'an RC network off ground': (r'audio cell 2 RC', move(('C204.2', 'VCC'))),
    'a channel missing from the sum': (r'audio summing node', move(('U2.5', 'GND'))),
    'the master cell on the sum': (r'audio summing node', move(('U3.5', 'U1.5'))),
    'swapped inputs of the sum amplifier': (r'audio summing node|sum amplifier', swap('U6.9', 'U6.10')),
    'the lamp on OUT instead of SUM': (r'SUM: |clip lamp', move(('R14.1', 'J5.T'))),
    'output feedback before the 1k': (r'output amplifier|output feedback', move(('R13.1', 'R12.1'))),
    'output compensation at the jack': (r'output amplifier', move(('C12.1', 'J5.T'))),
    'an unused cell left open': (r'unused 2164 cells', move(('U3.10', 'NOWHERE'))),
    'a lamp the wrong way round': (r'LEVEL 2 lamp', swap('RV2.B', 'RV2.E')),
    'exchanged lamps': (r'lamp', lambda n: (swap('RV3.B', 'RV4.B')(n), swap('RV3.E', 'RV4.E')(n))),
    'a diode in the direction of the lamp': (r'LEVEL 3 lamp', swap('D603.1', 'D603.3')),
    'a lamp without its current resistor': (r'LEVEL 1 lamp', move(('R603.1', 'GND'))),
    'swapped inputs of a lamp driver': (r'LEVEL 2 lamp', swap('U10.5', 'U10.6')),
    'a LEVEL lamp that ignores its CV': (r'LEVEL 4 lamp|CV depth 4', move(('R611.1', 'GND'))),
    'the MASTER lamp at the jack': (r'MASTER LEVEL lamp|output amplifier', move(('U7.5', 'J5.T'))),
    'the dummy pin L of a slider on ground': (r'dummy pin L', move(('RV5.L', 'GND'))),
    'a lamp on the dummy pin L': (r'dummy pin L', swap('RV5.B', 'RV5.L')),
    'an extra load on -5 V': (r'-5 V loads', move(('R15.2', '-5V'))),
    'swapped inputs of the -5 V reference': (r'-5 V reference', swap('U7.2', 'U7.3')),
    'a reversed lamp': (r'clip lamp', swap('D11.1', 'D11.2')),
    'swapped clip thresholds': (r'clip threshold', swap('U8.3', 'U8.6')),
    'an input switch contact left open': (r'IN 1 jack: switch contact', move(('J1.TN', 'NOWHERE'))),
    'a CV switch contact on its tip': (r'MASTER CV jack: switch contact', move(('J10.TN', 'J10.T'))),
    'a connected OUT switch contact': (r'OUT jack: switch contact', move(('J5.TN', 'GND'))),
    'a sleeve off ground': (r'CV 3 jack: sleeve', move(('J8.S', 'J8.T'))),
}


def mutate() -> int:
    clean = netlist(spec.BOARD) | {'NOWHERE': set()}
    if found := check_nets(spec.BOARD, clean):
        print('FAIL the clean netlist has findings', found)
        return 1
    failed = 0
    for label, (pattern, change) in MUTATIONS.items():
        nets = {k: set(v) for k, v in clean.items()}
        change(nets)
        errors = check_nets(spec.BOARD, nets)
        found = [e for e in errors if re.search(pattern, e)]
        failed += not found
        print(f'PASS rejects {label}: {found[0][:170]}' if found else f'FAIL accepts {label}: {errors}')
    # The same rules on edited schematic files, to prove that the KiCad export path reaches them.
    files = {
        'a schematic with an open net': (r'summing node 2', 'channel2', '(label "S2"', '(label "OPEN"'),
        'a schematic with another resistor': (r'differ from the inventory', 'mix', '"RC1206FR-071KL"', '"RC0603FR-0710KL"'),
    }
    for label, (pattern, sheet, old, new) in files.items():
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(REPO / 'hardware', Path(d) / 'hardware', ignore=shutil.ignore_patterns('fab', 'assembly', 'drawings', '*.glb'))
            path = Path(d) / spec.FOLDER[spec.BOARD] / f'cad/{sheet}.kicad_sch'
            text = path.read_text()
            assert old in text, (sheet, old)
            path.write_text(text.replace(old, new, 1))
            found = [e for e in check(Path(d), spec.BOARD, erc=False) if re.search(pattern, e)]
        failed += not found
        print(f'PASS rejects {label}: {found[0][:170]}' if found else f'FAIL accepts {label}')
    return int(failed > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--mutate', action='store_true')
    options = parser.parse_args()
    if (version := kicad('version')) != KICAD:
        raise SystemExit(f'requires KiCad {KICAD}, found {version}')
    errors = [e for board in spec.BOARDS for e in check(REPO, board)]
    for e in errors:
        print('FAIL', e)
    if errors:
        return 1
    print('PASS schematics: ERC empty, circuit rules, specification and inventory agree')
    return mutate() if options.mutate else 0


if __name__ == '__main__':
    raise SystemExit(main())

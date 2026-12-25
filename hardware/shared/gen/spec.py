"""The circuit: the only maintained electrical source.

amplifier() is the linear 2164 amplifier: one function, used for the four channels and the master, each on its own sheet, so that
another module can copy it. Every pin of every part is listed; None is a deliberate no-connect. Orderable identities live here
once; the evidence for them is in the component owner bundles.
"""
from __future__ import annotations

from core import Part, Sheet

LIB = 'tzdm-mix4'
BOARD = 'tzdm-mix4-3u'
FOLDER = {BOARD: f'hardware/{BOARD}'}
GND, VCC, VEE, P5V, N5V = 'GND', 'VCC', 'VEE', '+5V', '-5V'

R0603, R1206, C0603, C1206 = 'R_0603_1608Metric', 'R_1206_3216Metric', 'C_0603_1608Metric', 'C_1206_3216Metric'
JACK_FP, LAMP_FP = 'Jack_3.5mm_HOAUC_PJ301CM', 'LED0402-Kingbright-Red'
SMALL_FP = 'Potentiometer_Alpha_RV09AF-40'                  # the small potentiometer: its knurled shaft is the knob
SLIDER_FP = 'Slider_Bourns_PTL30'
POT_FPS = (SMALL_FP,)
POWER_FP = 'IDC-Header_2x05_XUNPU_Vertical'

# Parts that stand on the front of the board. Everything else stands on the rear.
FRONT_FP = {JACK_FP, SLIDER_FP, *POT_FPS, LAMP_FP}
THROUGH_FP = FRONT_FP - {LAMP_FP} | {POWER_FP}


def _r(value, mpn, lcsc, fp=R0603):
    return ('R', value, fp, mpn, 'YAGEO', lcsc)


# kind: (symbol, value, footprint, MPN, manufacturer, LCSC code; empty = none adopted)
LINES = {
    'jack': ('PJ301CM', 'PJ301CM', JACK_FP, 'HYCW-PJ301CM-146B', 'HOAUC', 'C56407603'),
    'slider': ('PTL30', '10k linear, red lamp', SLIDER_FP, 'PTL30-10R0-103B2', 'Bourns', 'C17590043'),
    'small100k': ('RV09AF', '100k linear, centre click', SMALL_FP, 'RV09AF-40-25K-B100K-0C85', 'Alpha', ''),
    'lamp': ('LED', 'red 0402', LAMP_FP, 'APG1005SEC/E-T', 'Kingbright', 'C5360599'),
    'power': ('Conn_02x05_Odd_Even', 'IDC2.54-01-05PZS', POWER_FP, 'IDC2.54-01-05PZS', 'XUNPU', 'C7501626'),
    'vca': ('SSI2164', 'SSI2164', 'SOIC-16_3.9x9.9mm_P1.27mm', 'SSI2164S-TU', 'Sound Semiconductor', ''),
    'opamp': ('OPA4197IPWR', 'OPA4197IPWR', 'TSSOP-14_4.4x5mm_P0.65mm', 'OPA4197IPWR', 'Texas Instruments', 'C2057327'),
    'dual': ('OPA2197IDR', 'OPA2197IDR', 'SOIC-8_3.9x4.9mm_P1.27mm', 'OPA2197IDR', 'Texas Instruments', 'C139363'),
    'comparator': ('LM393BIPWR', 'LM393BIPWR', 'TSSOP-8_4.4x3mm_P0.65mm', 'LM393BIPWR', 'Texas Instruments', 'C2869777'),
    'regulator': ('UA78L05ACDR', 'UA78L05ACDR', 'SOIC-8_3.9x4.9mm_P1.27mm', 'UA78L05ACDR', 'Texas Instruments', 'C87360'),
    'diode': ('1N4148W', '1N4148W', 'SOD-123', '1N4148W-7-F', 'Diodes Incorporated', 'C83528'),
    'diodes': ('BAV99', 'BAV99,215', 'SOT-23', 'BAV99,215', 'Nexperia', 'C2500'),
    'schottky': ('D_Schottky', 'SS14', 'D_SMA', 'SS14-E3/61T', 'Vishay', 'C47460'),
    'fuse': ('Polyfuse', '160mA 30V PTC', R1206, '1206L016WR', 'Littelfuse', 'C151161'),
    '100R': _r('100 1%', 'RC0603FR-07100RL', 'C105588'), '499R': _r('499 1%', 'RC0603FR-07499RL', 'C137714'),
    '2.2k': _r('2.2k 1%', 'RC0603FR-072K2L', 'C114662'), '4.7k': _r('4.7k 1%', 'RC0603FR-074K7L', 'C99782'), '8.2k': _r('8.2k 1%', 'RC0603FR-078K2L', 'C114637'),
    '10k': _r('10k 1%', 'RC0603FR-0710KL', 'C98220'), '12.1k': _r('12.1k 1%', 'RC0603FR-0712K1L', 'C123417'),
    '46.4k': _r('46.4k 1%', 'RC0603FR-0746K4L', 'C165747'), '50k': _r('50k 0.1%', 'RT0603BRD0750KL', 'C861451'),
    '51k': _r('51k 0.1%', 'RT0603BRD0751KL', 'C861458'), '100k': _r('100k 1%', 'RC0603FR-07100KL', 'C14675'),
    '1.5M': _r('1.5M 1%', 'RC0603FR-071M5L', 'C137773'),
    '1k-out': _r('1k 1% 0.25W', 'RC1206FR-071KL', 'C131398', R1206),
    '22p': ('C', '22p 50V C0G', C0603, 'CC0603JRNPO9BN220', 'YAGEO', 'C105620'),
    '47p': ('C', '47p 50V C0G', C0603, 'CC0603JRNPO9BN470', 'YAGEO', 'C105622'),
    '100p': ('C', '100p 50V C0G', C0603, 'CC0603JRNPO9BN101', 'YAGEO', 'C14665'),
    '560p': ('C', '560p 50V C0G', C0603, 'CC0603JRNPO9BN561', 'YAGEO', 'C107054'),
    '100n': ('C', '100n 50V X7R', C0603, 'CC0603KRX7R9BB104', 'YAGEO', 'C14663'),
    '1u': ('C', '1u 50V X5R', C0603, 'CL10A105KB8NNNC', 'Samsung Electro-Mechanics', 'C15849'),
    '10u': ('C', '10u 50V X5R', C1206, 'CL31A106KBHNNNE', 'Samsung Electro-Mechanics', 'C13585'),
}

ROWS = (1, 2, 3, 4, 5)             # channels 1 to 4 and the master
MASTER = 5
# Panel: reference: (name, net of the tip); inputs have their switch contact on GND, so an unpatched input reads 0 V.
JACKS = {**{f'J{n}': (f'IN {n}', f'IN{n}') for n in ROWS[:4]}, 'J5': ('OUT', 'OUT'),
         **{f'J{n + 5}': ('MASTER CV' if n == MASTER else f'CV {n}', f'CV{n}') for n in ROWS}}
INPUTS = tuple(j for j in JACKS if j != 'J5')
# reference: (name, kind, counter-clockwise or lower end, wiper, clockwise or upper end)
POTS = {**{f'RV{n}': ('MASTER LEVEL' if n == MASTER else f'LEVEL {n}', 'slider', GND, f'LEVEL{n}', P5V) for n in ROWS},
        **{f'RV{n + 5}': ('MASTER CV depth' if n == MASTER else f'CV depth {n}', 'small100k', GND, f'DEPTH{n}_W', f'CV{n}') for n in ROWS}}
# These sliders stand upside down on the board, with terminal 1 at the top and terminal 3 at the bottom. The four terminals of one end
# leave no way for tracks between five sliders side by side.
TURNED = ('RV2', 'RV4')
# Lamp in the lever of a slider: (anode, cathode). Bourns PTL data sheet, page 4, Circuit: B is plus, E is minus, L is a dummy terminal.
LAMPS = {f'RV{n}': tuple(f'{"MASTER" if n == MASTER else f"LEVEL{n}"}_{pin}' for pin in 'BE') for n in ROWS}

# OPA4197 TSSOP-14 sections: (output, inverting, non-inverting); section 5 is the supply pair 4 and 11.
QUAD = {1: ('1', '2', '3'), 2: ('7', '6', '5'), 3: ('8', '9', '10'), 4: ('14', '13', '12')}
# OPA2197 SOIC-8 and LM393 TSSOP-8 sections, in the same order; section 3 is the supply pair 8 and 4.
DUAL = {1: ('1', '2', '3'), 2: ('7', '6', '5')}
# 2164 cells: (current input, control, current output); section 5 is V+ 16, V- 9, GND 8, MODE 1.
VCA = {1: ('2', '3', '4'), 2: ('7', '6', '5'), 3: ('10', '11', '12'), 4: ('15', '14', '13')}

# Which parts of the chips each amplifier uses: chip, reference cell, audio cell, CV depth op amp, servo op amp.
# Reference and audio cell are always neighbours in one chip, because the gain is their match.
SECTIONS = {1: ('U1', 1, 2, ('U4', 1), ('U4', 2)), 2: ('U1', 4, 3, ('U4', 4), ('U4', 3)),
            3: ('U2', 1, 2, ('U5', 1), ('U5', 2)), 4: ('U2', 4, 3, ('U5', 4), ('U5', 3)),
            5: ('U3', 1, 2, ('U6', 1), ('U6', 2))}
UNUSED_CELLS = (('U3', 3), ('U3', 4))
SUM_AMP, OUT_AMP, N5V_AMP = ('U6', 3), ('U6', 4), ('U7', 1)
LAMP_AMPS = {1: ('U10', 1), 2: ('U10', 2), 3: ('U10', 3), 4: ('U10', 4), MASTER: ('U7', 2)}


class _Builder:
    """Collects the parts of one sheet on a grid and numbers resistors, capacitors and diodes from a base."""

    def __init__(self, base: int):
        self.base, self.count, self.parts, self.spot = base, {}, [], 0

    def _place(self):
        column, row = self.spot % 10, self.spot // 10
        self.spot += 1
        return round(38.1 + 55.88 * column, 4), round(43.18 + 50.8 * row, 4)

    def add(self, kind, pins, role, ref=None, unit=1):
        symbol, value, fp, mpn, maker, lcsc = LINES[kind]
        if ref is None:
            prefix = {'R': 'R', 'C': 'C', 'Polyfuse': 'F'}.get(symbol, 'D')
            self.count[prefix] = self.count.get(prefix, 0) + 1
            ref = f'{prefix}{self.base + self.count[prefix]}'
        if not isinstance(pins, dict):
            pins = {str(n): net for n, net in enumerate(pins, 1)}
        self.parts.append(Part(symbol, ref, *self._place(), pins, value, f'{LIB}:{fp}', {'MPN': mpn, 'Manufacturer': maker, 'LCSC': lcsc, 'Role': role}, unit))
        return ref

    def amp(self, section, out, minus, plus, role):
        ref, unit = section
        kind, pins = ('dual', DUAL) if ref == 'U7' else ('opamp', QUAD)
        self.add(kind, dict(zip(pins[unit], (out, minus, plus))), role, ref, unit)

    def cell(self, chip, unit, current_in, control, current_out, role):
        self.add('vca', dict(zip(VCA[unit], (current_in, control, current_out))), role, chip, unit)

    def supply(self, kind, ref, unit, pins, more=None):
        """Supply pins of a chip with a 100 nF capacitor at each."""
        self.add(kind, dict(zip(pins, (VCC, VEE))) | (more or {}), 'supply pins', ref, unit)
        self.add('100n', (VCC, GND), f'{ref} VCC decoupling')
        self.add('100n', (GND, VEE), f'{ref} VEE decoupling')

    def panel(self, *refs):
        for ref in refs:
            if ref in JACKS:
                name, net = JACKS[ref]
                self.add('jack', {'T': net, 'S': GND, 'TN': GND if ref in INPUTS else None}, name, ref)
            else:
                name, kind, low, wiper, high = POTS[ref]
                rest = {'B': LAMPS[ref][0], 'E': LAMPS[ref][1], 'L': None} if ref in LAMPS else {'4': GND, '5': GND}
                one, three = (high, low) if ref in TURNED else (low, high)
                self.add(kind, {'1': one, '2': wiper, '3': three, **rest}, name, ref)

    def lamp(self, section, slider, source):
        """Current through the lamp of a slider: the voltage of source over 2.2k. The diode carries the current while source is negative, so
        the lamp stays dark, sees no reverse voltage, and the amplifier keeps its loop closed. Taken from tzdm-fold."""
        anode, cathode = LAMPS[slider]
        name = POTS[slider][0]
        self.amp(section, anode, cathode, source, f'{name} lamp driver')
        self.add('2.2k', (cathode, GND), f'{name} lamp current')
        self.add('diodes', (cathode, None, anode), f'{name} lamp: carries the current of negative voltages; second diode unused')

    def flags(self, *nets):
        for net in nets:
            self.parts.append(Part('PWR_FLAG', f'#FLG{self.base + len(self.parts)}', *self._place(), {'1': net}, 'PWR_FLAG', flag=True))

    def sheet(self, name, title):
        return Sheet(name, title, tuple(self.parts))


# --- the linear 2164 amplifier ------------------------------------------------------------------------------------------------------

def cell_input(b: _Builder, source: str, pin: str, role: str) -> None:
    """Input resistor of a cell, and the RC network that its data sheet asks for at every used input."""
    b.add('51k', (source, pin), f'{role} input')
    b.add('499R', (pin, f'{pin}_Z'), f'{role} stability')
    b.add('560p', (f'{pin}_Z', GND), f'{role} stability')


def cv_depth(b: _Builder, amp, cv: str, wiper: str, out: str) -> None:
    """out = (2 w - 1) times cv, where w is the travel of the 100 k pot between cv and GND."""
    b.add('100k', (cv, f'{out}_FB'), 'CV depth input')
    b.add('100k', (out, f'{out}_FB'), 'CV depth feedback')
    b.add('22p', (out, f'{out}_FB'), 'CV depth compensation')
    b.add('10k', (wiper, f'{out}_P'), 'CV depth input protection')
    b.amp(amp, out, f'{out}_FB', f'{out}_P', 'CV depth')


def amplifier(b: _Builder, chip: str, cells: tuple[int, int], servo, control: tuple[str, ...], source: str, out: str, key: str) -> None:
    """Gain = (sum of the control voltages / 46.4 k - 3.3 uA) / (5 V / 51 k), limited to 0 and 1, of a current into the node out.

    cells: (reference, audio) of one chip. The servo turns the reference cell until its current equals the current into S, and the
    same control voltage VC drives the audio cell. It can only push VC up: at 0 V both cells have unity gain, which is the limit."""
    node, vc, drive = f'S{key}', f'VC{key}', f'SERVO{key}'
    for net in control:
        b.add('46.4k', (net, node), 'control voltage to the summing node')
    b.add('1.5M', (node, N5V), 'dead zone: keeps zero silent')
    cell_input(b, N5V, f'REF{key}', 'reference cell')
    b.cell(chip, cells[0], f'REF{key}', vc, node, 'reference cell')
    b.amp(servo, drive, node, GND, 'servo, holds the summing node at 0 V')
    b.add('100p', (drive, node), 'servo compensation')
    b.add('diode', (f'{drive}_K', drive), 'servo pushes the control voltage up only')      # pin 1 is the cathode
    b.add('4.7k', (f'{drive}_K', vc), 'limits the control voltage')
    b.add('diodes', (GND, GND, node), 'clamp of the summing node, one diode each way to GND')
    cell_input(b, source, f'AUDIO{key}', 'audio cell')
    b.cell(chip, cells[1], f'AUDIO{key}', vc, out, 'audio cell')


# --- sheets -------------------------------------------------------------------------------------------------------------------------

def _amplifier(n: int) -> Sheet:
    """One row of the panel: CV depth, LEVEL and the amplifier. The master takes the sum and drives the output amplifier."""
    b = _Builder(100 * n)
    chip, reference, audio, depth, servo = SECTIONS[n]
    b.panel(*([] if n == MASTER else [f'J{n}']), f'J{n + 5}', f'RV{n}', f'RV{n + 5}')
    cv_depth(b, depth, f'CV{n}', f'DEPTH{n}_W', f'CVD{n}')
    amplifier(b, chip, (reference, audio), servo, (f'LEVEL{n}', f'CVD{n}'), 'SUM' if n == MASTER else f'IN{n}', 'MOUT' if n == MASTER else 'MIX', str(n))
    if n in (1, 3, 5):
        b.supply('vca', chip, 5, ('16', '9'), {'8': GND, '1': None})
        b.supply('opamp', depth[0], 5, ('4', '11'))
    return b.sheet('master' if n == MASTER else f'channel{n}', 'Master: CV depth and linear 2164 amplifier' if n == MASTER
                   else f'Channel {n}: CV depth and linear 2164 amplifier')


def _mix() -> Sheet:
    b = _Builder(10)
    b.amp(SUM_AMP, 'SUM', 'MIX', GND, 'sum of the four channels, inverted')
    b.add('50k', ('SUM', 'MIX'), 'sum feedback')
    b.add('47p', ('SUM', 'MIX'), 'sum compensation')
    b.amp(OUT_AMP, 'DRIVE', 'MOUT', GND, 'output amplifier, inverts back')
    b.add('1k-out', ('DRIVE', 'OUT'), 'output short protection')
    b.add('50k', ('OUT', 'MOUT'), 'output feedback from the jack')
    b.add('47p', ('DRIVE', 'MOUT'), 'output compensation')
    b.panel('J5')
    for chip, unit in UNUSED_CELLS:
        b.cell(chip, unit, GND, GND, GND, 'unused cell')
    b.add('100k', ('SUM', 'CLIP'), 'clip sense divider, before MASTER LEVEL')
    b.add('100k', ('CLIP', GND), 'clip sense divider')
    b.add('12.1k', (VCC, 'CLIP_HI'), 'upper clip threshold')
    b.add('10k', ('CLIP_HI', GND), 'upper clip threshold')
    b.add('12.1k', (VEE, 'CLIP_LO'), 'lower clip threshold')
    b.add('10k', ('CLIP_LO', GND), 'lower clip threshold')
    window = 'clip window comparator'
    b.add('comparator', dict(zip(DUAL[1], ('LAMP_K', 'CLIP', 'CLIP_HI'))), window, 'U8', 1)
    b.add('comparator', dict(zip(DUAL[2], ('LAMP_K', 'CLIP_LO', 'CLIP'))), window, 'U8', 2)
    b.add('8.2k', (VCC, 'LAMP_A'), 'clip lamp current, rail to rail')
    b.add('lamp', ('LAMP_K', 'LAMP_A'), 'CLIP lamp')
    b.supply('comparator', 'U8', 3, ('8', '4'))
    b.amp(N5V_AMP, N5V, 'N5V_FB', GND, '-5 V reference: +5 V inverted')
    b.add('51k', (P5V, 'N5V_FB'), '-5 V reference')
    b.add('51k', (N5V, 'N5V_FB'), '-5 V reference')
    b.add('22p', (N5V, 'N5V_FB'), '-5 V reference compensation')
    b.supply('dual', 'U7', 3, ('8', '4'))
    return b.sheet('mix', 'Sum, output, clip lamp and -5 V reference')


def _lamps() -> Sheet:
    b = _Builder(600)
    for n in ROWS[:4]:              # the mean of the slider and its CV: how far the channel is open
        b.add('100k', (f'LEVEL{n}', f'LEVEL{n}_M'), f'LEVEL {n} lamp: slider')
        b.add('100k', (f'CVD{n}', f'LEVEL{n}_M'), f'LEVEL {n} lamp: CV')
        b.lamp(LAMP_AMPS[n], f'RV{n}', f'LEVEL{n}_M')
    b.lamp(LAMP_AMPS[MASTER], f'RV{MASTER}', 'DRIVE')       # the positive half of the output
    b.supply('opamp', 'U10', 5, ('4', '11'))
    return b.sheet('lamps', 'Lamps in the sliders: opening of each channel and output level')


def _power() -> Sheet:
    b = _Builder(0)
    b.add('power', ('NEG_RAW',) * 2 + (GND,) * 6 + ('POS_RAW',) * 2, 'Eurorack 10-pin: 1-2 -12 V (red stripe), 3-8 GND, 9-10 +12 V', 'P1')
    b.add('schottky', ('POS_D', 'POS_RAW'), '+12 V reverse polarity')
    b.add('fuse', ('POS_D', VCC), '+12 V resettable fuse')
    b.add('10u', (VCC, GND), 'VCC bulk')
    b.add('schottky', ('NEG_RAW', 'NEG_D'), '-12 V reverse polarity')
    b.add('fuse', ('NEG_D', VEE), '-12 V resettable fuse')
    b.add('10u', (GND, VEE), 'VEE bulk')
    b.add('schottky', (GND, VEE), 'keeps VEE from going above GND when only +12 V is present: needed by the V2164')
    b.add('100R', (VCC, 'REG_IN'), '+5 V supply filter')
    b.add('1u', ('REG_IN', GND), 'regulator input')
    b.add('regulator', {'8': 'REG_IN', **{p: GND for p in '2367'}, '1': P5V, '4': None, '5': None}, '+5 V for the LEVEL sliders and the references', 'U9')
    b.add('10u', (P5V, GND), '+5 V bulk')
    b.flags(GND, VCC, VEE, 'REG_IN')
    return b.sheet('power', 'Power entry and +5 V')


BOARDS = {BOARD: ('tzdm-mix4-3u: four-input mixer with voltage control', (_power(), *map(_amplifier, ROWS), _mix(), _lamps()))}


def parts(board: str) -> list[tuple[str, Part]]:
    """(sheet name, part) of every real part; a multi-unit part appears once per unit."""
    return [(s.name, p) for s in BOARDS[board][1] for p in s.parts if not p.flag]


def global_nets(board: str) -> set[str]:
    """Nets that more than one sheet uses."""
    where: dict[str, set[str]] = {}
    for sheet, p in parts(board):
        for net in p.pins.values():
            where.setdefault(net, set()).add(sheet)
    return {net for net, sheets in where.items() if net and len(sheets) > 1}


def placed(board: str = BOARD) -> dict[str, dict]:
    """{reference: {kind fields}} of every real part, for boards, parts lists and checks."""
    out: dict[str, dict] = {}
    for _, p in parts(board):
        out.setdefault(p.ref, dict(value=p.value, footprint=p.footprint.split(':')[1], **p.attributes))
    return out


def nets(board: str = BOARD) -> dict[tuple[str, str], str | None]:
    """(reference, pin) to KiCad net name; None is unconnected."""
    shared = global_nets(board)
    return {(p.ref, pin): net if net is None or net in shared else f'/{sheet}/{net}' for sheet, p in parts(board) for pin, net in p.pins.items()}


def plain(net: str) -> str:
    """Net name without its sheet path. The specification never uses one name for two nets."""
    return net.rsplit('/', 1)[-1]

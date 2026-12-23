#!/usr/bin/env python3
"""Draw the two simulated curves of the architecture page into doc/public/simulation/ (ngspice 42 and numpy).

    python3 hardware/shared/sim/plots.py [--check]

Every picture names the circuit it was drawn from. --check runs offline and fails when that is no longer the present circuit.
"""
from __future__ import annotations

from pathlib import Path
import sys

import run as S

OUT = S.HERE.parents[2] / 'doc/public/simulation'
INK, MUTED, GRID, LINE = '#1f2328', '#59636e', '#d8dee4', '#2a78d6'
PICTURES = ('gain.svg', 'envelopes.svg')
SLOW = 'PULSE(0 {0} 2m 18m 18m 1u 60m)'         # a triangle: up in 18 ms, down in 18 ms
WAVES = [('CV of 0 to 5 V, depth right, LEVEL closed', 5, {'LEVEL 1': 0.0, 'CV depth 1': 1.0}), ('The same CV, depth left, LEVEL full', 5, {'LEVEL 1': 1.0, 'CV depth 1': 0.0}),
         ('The same CV, depth right, LEVEL at half', 5, {'LEVEL 1': 0.5, 'CV depth 1': 1.0}), ('CV of 0 to 10 V, depth right, LEVEL closed', 10, {'LEVEL 1': 0.0, 'CV depth 1': 1.0})]


def panel(x, y, left, top, width, height, title, x_ticks, y_ticks, x_label, y_label) -> str:
    """One chart: a single line on a light surface. x_ticks: {value: label}, y_ticks: values."""
    low, high = min(x_ticks), max(x_ticks)
    px = lambda v: left + (v - low) / (high - low) * width
    py = lambda v: top + (max(y_ticks) - v) / (max(y_ticks) - min(y_ticks)) * height
    text = lambda a, b, s, more='': f'<text x="{a:.1f}" y="{b:.1f}" {more}>{s}</text>'
    out = [text(left, top - 12, title, f'fill="{INK}" font-weight="600"')]
    for v in y_ticks:
        out += [f'<line x1="{left}" x2="{left + width}" y1="{py(v):.1f}" y2="{py(v):.1f}" stroke="{GRID if v else MUTED}"/>',
                text(left - 8, py(v) + 4, f'{v:g}', f'fill="{MUTED}" text-anchor="end"')]
    for v, label in x_ticks.items():
        out += [f'<line x1="{px(v):.1f}" x2="{px(v):.1f}" y1="{top}" y2="{top + height}" stroke="{GRID}"/>',
                text(px(v), top + height + 18, label, f'fill="{MUTED}" text-anchor="middle"')]
    out += [text(left + width / 2, top + height + 36, x_label, f'fill="{MUTED}" text-anchor="middle"') if x_label else '',
            text(left - 8, top - 12, y_label, f'fill="{MUTED}" text-anchor="end"')]
    points = ' '.join(f'{px(a):.1f},{py(b):.1f}' for a, b in zip(x, y))
    return '\n'.join([*filter(None, out), f'<polyline points="{points}" fill="none" stroke="{LINE}" stroke-width="2" stroke-linejoin="round"/>'])


def svg(name: str, width: int, height: int, title: str, body: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text('\n'.join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" font-family="system-ui, sans-serif" font-size="13">',
        f'<title>{title}</title>', f'<desc>Simulated, not measured. Circuit {S.circuit_digest()}</desc>',
        f'<rect width="{width}" height="{height}" rx="6" fill="#ffffff"/>', *body, '</svg>']) + '\n')


def main() -> int:
    if sys.argv[1:] == ['--check']:
        stale = [n for n in PICTURES if S.circuit_digest() not in (OUT / n).read_text()]
        print(f'FAIL drawn from another circuit: {stale}; run sim/plots.py' if stale else 'PASS: the simulated curves belong to this circuit')
        return bool(stale)
    S.LIBRARY[:] = [S.models()]
    volts, y = S.sweep('v(sum)', 'CV 1', -2, 8, 0.02, sources={'IN 1': 'DC 5'}, knobs=S.setup(1, 0.0, 1.0))
    svg('gain.svg', 640, 360, 'Gain of a channel against its CV, simulated', [
        panel(volts, -y[:, 0] / 5, 60, 50, 550, 250, 'LEVEL closed, CV depth fully right', {v: f'{v} V' for v in range(-2, 9, 2)}, (0, 0.5, 1), 'CV', 'Gain')])
    body = []
    for i, (title, peak, knobs) in enumerate(WAVES):
        t, y = S.tran('v(out)', 2e-5, 40e-3, sources={'IN 1': 'SIN(0 5 500)', 'CV 1': SLOW.format(peak)}, knobs=S.setup(1) | knobs)
        body.append(panel(t[::2] * 1e3, y[::2, 0], 60 + 320 * (i % 2), 46 + 210 * (i // 2), 240, 140, title, {0: '0', 20: '20', 40: '40 ms'}, (-5, 0, 5), '', 'V'))
    svg('envelopes.svg', 640, 430, 'OUT for a sine of 500 Hz and 5 V peak at IN 1 and a triangle at CV 1, simulated', body)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

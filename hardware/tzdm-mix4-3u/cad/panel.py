"""Names and signal path printed on the panel. The positions come from layout.py; panel_art.py draws the rest."""
from __future__ import annotations

import layout as L
import panel_art as A

NAMES = {'J5': 'OUT', 'J10': 'MASTER CV', 'RV5': 'MASTER'} | {f'RV{n}': 'CV DEPTH' for n in range(6, 11)}
for n in range(1, 5):
    NAMES |= {f'J{n}': f'IN {n}', f'J{n + 5}': f'CV {n}', f'RV{n}': 'LEVEL'}
SMALL = {'J10': 1.9, 'RV5': 2.1} | {f'RV{n}': 2.1 for n in range(6, 11)}
LEFT, RIGHT = L.SIGNAL_X + 3.9, L.LEVEL_X - 7.4     # the signal passes below the CV jack of its row
PANEL = A.Panel(
    'mix4', L.PANEL_W, L.PANEL_H,
    [A.Part(r, 'out' if r == 'J5' else 'in', x, y, NAMES[r], L.JACK_BORE_D, size=SMALL.get(r)) for r, (x, y, _) in L.JACKS.items()]
    + [A.Part(r, 'trimmer' if L.spec.POTS[r][1].startswith('small') else 'knob', x, y, NAMES[r], L.POT_BORE_D, bipolar=x == L.DEPTH_X, size=SMALL.get(r)) for r, (x, y, _) in L.POTS.items()]
    + [A.Part('D11', 'lamp', *L.LAMP['D11'][:2], 'CLIP', L.LAMP_BORE_D, red=True, dy=3.7)],
    [[f'J{n}', (LEFT, y + 6.9), (RIGHT, y + 6.9), f'RV{n}'] for n, y in enumerate(L.ROWS[:4], 1)] + [[f'RV{n}', f'RV{n + 1}'] for n in range(1, 5)]
    + [['RV5', (RIGHT, L.ROWS[4] + 6.9), (LEFT, L.ROWS[4] + 6.9), 'J5']])

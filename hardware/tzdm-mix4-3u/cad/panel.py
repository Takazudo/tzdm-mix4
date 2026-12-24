"""Names and signal path printed on the panel. The positions come from layout.py; panel_art.py draws the rest."""
from __future__ import annotations

import layout as L
import panel_art as A

NAMES = {'J5': 'OUT', 'J10': 'M CV', 'RV5': 'MASTER'} | {f'RV{n}': 'DEPTH' for n in range(6, 11)}
for n in range(1, 5):
    NAMES |= {f'J{n}': f'IN {n}', f'J{n + 5}': f'CV {n}', f'RV{n}': f'LEVEL {n}'}


def _control(ref, x, y):
    if L.spec.placed()[ref]['footprint'] == L.spec.SLIDER_FP:
        return A.Part(ref, 'window', x, y, NAMES[ref], window=(*L.SLIDER_SLOT, L.SLIDER_SLOT[0] / 2), dy=L.SLIDER_SLOT[1] / 2 + 2.1, size=1.75)
    return A.Part(ref, 'trimmer', x, y, NAMES[ref], L.POT_BORE_D, bipolar=True, size=1.9)


PANEL = A.Panel(
    'mix4', L.PANEL_W, L.PANEL_H,
    [A.Part(r, 'out' if r == 'J5' else 'in', x, y, NAMES[r], L.JACK_BORE_D, size=2.1 if 'CV' in NAMES[r] else 2.2) for r, (x, y, _) in L.JACKS.items()]
    + [_control(r, x, y) for r, (x, y, _) in L.POTS.items()]
    + [A.Part('D11', 'lamp', *L.LAMP['D11'][:2], 'CLIP', L.LAMP_BORE_D, red=True, dx=-5.2, dy=0)],
    [[f'RV{n}', f'RV{n + 5}', f'J{n + 5}', f'J{n}'] for n in range(1, 6)])

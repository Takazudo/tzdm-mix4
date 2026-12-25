#!/usr/bin/env python3
"""Project symbol, footprint and 3D model library.

    python3 library.py --sources DIR           # rebuild from checkouts of the source repositories, DIR/tzdm-fold and so on
    python3 library.py --check                 # offline: committed files match the receipt and the generated files
    python3 library.py --check --sources DIR   # also rebuild from the checkouts and compare

All footprints, package models and most symbols are copies from other tzdm repositories with only the library name changed: pads
and drills are untouched. The symbols of the 2164 and the 1N4148W are drawn here from their data sheets.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model_geometry  # noqa: E402
import spec  # noqa: E402
from core import block  # noqa: E402

LIBDIR = HERE.parent / 'lib'
FOLDER = 'hardware/shared/lib'
SOURCES = {'tzdm-central': '70f7b1be24107650977f50a60f91b6d41b603843',
           'tzdm-fold': '08468df1ee8063594f6f6f1f387c84a9983dadca', 'tzdm-mix5': 'aa8e61a5211c5c0986691e627845dd5e6c908db0',
           'tzdm-ab': '608f6f6dd80a25a8b897f624e5c0edb27dfff2c1', 'tzdm-ao': 'ba6106f16a77505a587bb8daa672a2745f8407d5',
           'tzdm-ar': '4aa363bd57974b4f38a6c7af1dca574870dfb565',
           'tzdm-scopes': '726d8d6a9d676d1aa53a7fc83476d1d98c22b80e'}
SYM, RECEIPT = f'{spec.LIB}.kicad_sym', 'library-receipts.json'
SYMBOLS = {'PJ301CM': 'tzdm-central',
           **dict.fromkeys(('OPA4197IPWR', 'D_Schottky', 'Conn_02x05_Odd_Even', 'Polyfuse', 'R', 'C', 'PWR_FLAG', 'UA78L05ACDR', 'BAV99'),
                           'tzdm-fold'), 'LED': 'tzdm-mix5', 'LM393BIPWR': 'tzdm-mix5', 'OPA2197IDR': 'tzdm-ab', 'RV09AF': 'tzdm-scopes', 'PTL30': 'tzdm-ar'}
FOOTPRINTS = sorted({fp for _, _, fp, *_ in spec.LINES.values()})
MESHES = [fp for fp in FOOTPRINTS if fp not in spec.THROUGH_FP | {spec.LAMP_FP}]
WRLS = ('IC_SOIC-16_3.9x9.9', 'IC_SOIC-8_3.9x4.9', 'IC_SOT-23', 'IC_TSSOP-14_4.4x5.0', 'D_SOD-123')
# Files that do not come from tzdm-fold.
ORIGIN = {spec.JACK_FP: 'tzdm-central', 'SOD-123': 'tzdm-ao', 'D_SOD-123': 'tzdm-ao', 'TSSOP-8_4.4x3mm_P0.65mm': 'tzdm-mix5', spec.LAMP_FP: 'tzdm-ao',
          spec.SLIDER_FP: 'tzdm-ar', spec.SMALL_FP: 'tzdm-scopes'}
AO_MESH = 'hardware/shared/models/kicad-packages/SOD-123.glb'       # tzdm-ao keeps its package models in another folder

_FONT = '(effects (font (size 1.27 1.27)){})'


def _pin(number, name, kind, x, y, angle):
    return (f'(pin {kind} line (at {x:g} {y:g} {angle}) (length 2.54) (name "{name}" {_FONT.format("")}) (number "{number}" {_FONT.format("")}))')


def _line(*points, fill='none'):
    return f'(polyline (pts {" ".join(f"(xy {x:g} {y:g})" for x, y in points)}) (stroke (width 0.254) (type default)) (fill (type {fill})))'


def _symbol(name: str, reference: str, description: str, units: dict[int, tuple[list[str], list[tuple]]], names: bool = True) -> str:
    """units: {unit: (graphics, pins as (number, name, electrical type, x, y, angle))}."""
    hide = _FONT.format(' (hide yes)')
    bodies = '\n    '.join(f'(symbol "{name}_{unit}_1"\n      ' + '\n      '.join([*graphics, *(_pin(*p) for p in pins)]) + '\n    )'
                           for unit, (graphics, pins) in units.items())
    return f'''(symbol "{name}"
    (pin_names (offset 1.016){"" if names else " (hide yes)"})
    (exclude_from_sim no) (in_bom yes) (on_board yes)
    (property "Reference" "{reference}" (at 0 2.54 0) {_FONT.format('')})
    (property "Value" "{name}" (at 0 -2.54 0) {_FONT.format('')})
    (property "Footprint" "" (at 0 0 0) {hide})
    (property "Datasheet" "" (at 0 0 0) {hide})
    (property "Description" "{description}" (at 0 0 0) {hide})
    {bodies}
  )'''


def own_symbols() -> list[str]:
    box = lambda x, y: f'(rectangle (start {-x:g} {y:g}) (end {x:g} {-y:g}) (stroke (width 0.254) (type default)) (fill (type background)))'
    # Sound Semiconductor SSI2164 Rev. 3.4, pin connections; the same as the V2164. In the order of spec.VCA.
    # The output is a current and outputs may be joined, so it is passive for the electrical rules check.
    cell = lambda pins: ([box(7.62, 5.08)], [(pins[0], 'IIN', 'passive', -10.16, 0, 0), (pins[1], 'VC', 'passive', 0, 7.62, 270),
                                             (pins[2], 'IOUT', 'passive', 10.16, 0, 180)])
    vca = _symbol('SSI2164', 'U', 'Quad voltage controlled amplifier, current in and current out, SOIC-16', {
        **{unit: cell(pins) for unit, pins in spec.VCA.items()},
        5: ([box(5.08, 5.08)], [('16', 'V+', 'power_in', 0, 7.62, 270), ('9', 'V-', 'power_in', 0, -7.62, 90),
                                ('8', 'GND', 'power_in', -7.62, 0, 0), ('1', 'MODE', 'passive', 7.62, 0, 180)])})
    # Diodes Incorporated DS30086, SOD-123: pin 1 is the cathode band.
    diode = _symbol('1N4148W', 'D', 'Switching diode, SOD-123, pin 1 cathode', {1: (
        [_line((-2.54, 0), (2.54, 0)), _line((1.27, 1.27), (-1.27, 0), (1.27, -1.27), (1.27, 1.27)), _line((-1.27, 1.27), (-1.27, -1.27))],
        [('1', 'K', 'passive', -5.08, 0, 0), ('2', 'A', 'passive', 5.08, 0, 180)])}, names=False)
    return [vca, diode]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def footprint_file(fp: str) -> str:
    return f'{spec.LIB}.pretty/{fp}.kicad_mod'


def shape_file(fp: str) -> str:
    return f'{spec.LIB}.3dshapes/{fp}.wrl'


def show(sources: Path, repo: str, path: str) -> bytes:
    return subprocess.run(['git', '-C', str(sources / repo), 'show', f'{SOURCES[repo]}:{path}'], check=True, capture_output=True).stdout


def copied(sources: Path, name: str) -> tuple[bytes, dict]:
    """(bytes, receipt) of one library file, taken from its source repository."""
    repo = ORIGIN.get(Path(name).stem, 'tzdm-fold')
    if repo == 'tzdm-central':
        path = f'catalog/footprints/{Path(name).name}'
    else:
        path = AO_MESH if repo == 'tzdm-ao' and name.endswith('.glb') else f'{FOLDER}/{name.replace(spec.LIB, repo)}'
    raw = show(sources, repo, path)
    data = raw.replace(repo.encode(), spec.LIB.encode()) if name.endswith('.kicad_mod') else raw
    return data, {'repository': repo, 'from': path, 'source_sha256': sha(raw), 'change': 'none' if raw == data else 'library name only'}


def symbol_library(repo: str) -> str:
    return 'catalog/symbols/PJ301CM.kicad_sym' if repo == 'tzdm-central' else f'{FOLDER}/{repo}.kicad_sym'


def build(sources: Path) -> dict[str, bytes]:
    texts = {repo: show(sources, repo, symbol_library(repo)).decode() for repo in sorted(set(SYMBOLS.values()))}
    symbols = [block(texts[repo], f'(symbol "{name}"').replace(repo, spec.LIB) for name, repo in SYMBOLS.items()] + own_symbols()
    out = {SYM: ('(kicad_symbol_lib\n  (version 20241209)\n  (generator "tzdm_mix4_library")\n  (generator_version "10.0")\n  '
                 + '\n  '.join(symbols) + '\n)\n').encode()}
    origin = {SYM: {'from': 'symbols of the source repositories and symbols drawn by hardware/shared/gen/library.py',
                    'source_sha256': {f'{r}: {symbol_library(r)}': sha(t.encode()) for r, t in texts.items()}}}
    for name in [*map(footprint_file, FOOTPRINTS), *map(shape_file, WRLS), *(f'packages/{fp}.glb' for fp in MESHES)]:
        out[name], origin[name] = copied(sources, name)
    for fp in model_geometry.KIND:
        out[shape_file(fp)] = model_geometry.wrl(fp).encode()
        origin[shape_file(fp)] = {'generated_by': 'hardware/shared/gen/model_geometry.py'}
    receipt = {'sources': {repo: {'repository': f'https://github.com/Takazudo/{repo}', 'commit': commit} for repo, commit in SOURCES.items()},
               'files': {k: {'sha256': sha(v)} | origin[k] for k, v in sorted(out.items())}}
    return out | {RECEIPT: (json.dumps(receipt, indent=2) + '\n').encode()}


def check() -> list[str]:
    receipt = json.loads((LIBDIR / RECEIPT).read_text())
    problems = [f'{k}: differs from the receipt' for k, v in receipt['files'].items() if sha((LIBDIR / k).read_bytes()) != v['sha256']]
    present = {str(p.relative_to(LIBDIR)) for p in LIBDIR.rglob('*') if p.is_file()}
    problems += [f'{k}: not in the receipt' for k in sorted(present - set(receipt['files']) - {RECEIPT})]
    problems += [f'{shape_file(fp)}: differs from model_geometry.py' for fp in model_geometry.KIND
                 if (LIBDIR / shape_file(fp)).read_bytes() != model_geometry.wrl(fp).encode()]
    library = (LIBDIR / SYM).read_text()
    return problems + [f'{SYM}: a symbol differs from library.py' for symbol in own_symbols() if symbol not in library]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sources', type=Path, metavar='DIR')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if not a.check and not a.sources:
        ap.error('--sources DIR is required to rebuild')
    if not a.check:                 # the part shapes read their footprints
        for name in map(footprint_file, model_geometry.KIND):
            (LIBDIR / name).parent.mkdir(parents=True, exist_ok=True)
            (LIBDIR / name).write_bytes(copied(a.sources, name)[0])
    files = build(a.sources) if a.sources else {}
    if a.check:
        problems = check() + [f'{k}: differs from a rebuild' for k, v in files.items() if (LIBDIR / k).read_bytes() != v]
        for p in problems:
            print('FAIL', p)
        if not problems:
            print('PASS library matches its receipt' + (' and a rebuild from its sources' if files else ''))
        return 1 if problems else 0
    for k, v in files.items():
        (LIBDIR / k).parent.mkdir(parents=True, exist_ok=True)
        (LIBDIR / k).write_bytes(v)
    print(f'{len(files)} files written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

# tzdm-mix4-3u

Four-input mixer with voltage control for Eurorack 3U, 10HP. J1 to J4 are the inputs, J6 to J9 their CV inputs, J10 MASTER CV and J5 OUT. RV1 to RV4 are the LEVEL sliders with a lamp in the lever, RV6 to RV9 the small CV depth pots with a click in the middle, RV5 and RV10 the same for the master. D11 is the CLIP lamp. The power header is shrouded. Digital work on physical hold.

- `cad/layout.py` is the only source of the board and panel geometry, including every track and via. After a change, run `/usr/bin/python3 cad/build.py` (KiCad 10.0.9, trimesh), `python3 cad/width_study.py` and `/usr/bin/python3 test/stray.py` (ngspice 42, about 3 minutes), then commit every file they write. `cad/build.py --renders DIR` also writes pictures to look at.
- `cad/panel.py` holds the names on the panel and the signal path of its lines. Positions come from `layout.py`, the look from `hardware/shared/panel/`.
- The schematics and `cad/tzdm-mix4-3u.kicad_pro` come from `hardware/shared/gen/`.
- `cad/fab/` holds Gerbers, drill files, the parts list and the placement file for review only. `cad/assembly/` holds the 3D model.
- `test/check.sh` (needs KiCad) covers the rebuild, design rules, nets and copper isolation, and checks that the phase margin record belongs to the present tracks. `test/offline.sh` (Python standard library) covers the mechanical fit and the placement limits. Both include failing mutations. `python3 test/fit.py --report` prints every value.

## Rules for the layout

- RV2 and RV4 stand upside down, `TURNED` in `gen/spec.py`. Turned the same way, the pin rows of five sliders would close the board from side to side for tracks.
- Channels 1 and 2 share one 2164 and one op amp, and so do channels 3 and 4.
- `S1` to `S5` are the servo inputs. Their parts stand within 10 mm of the op amp. Tracks are up to 45 mm long; `test/stray.py` proves the phase margin with them.
- `MIX` is the audio sum node. It joins two chips. Keep it on ground copper and away from `VC1` to `VC5` and the CV jacks.
- U1, U2 and U3 are soldered by hand: leave room at their pins.
- Keep small parts 2.5 mm or more away from the pads of the sliders, for wave soldering.
- The CLIP circuit, the regulator and the power entry stay at the header end.

See the [board page](../../doc/src/content/docs/project/tzdm-mix4-3u/index.mdx) for results and holds, and [shared hardware](../shared/README.md) for the board tools.

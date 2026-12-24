# tzdm-mix4

**Look at [tzdm-central](https://github.com/Takazudo/tzdm-central#readme) first.** It has the index of all tzdm modules, the shared parts and circuits, the common dimensions and rules, and the combined holds. This repository holds only what belongs to tzdm-mix4.

Four-input mixer with voltage control for Takazudo Modular (tzdm): Eurorack 3U, 10HP, one board. Each channel has a level slider with a lamp in the lever, a CV input and a CV depth pot, and so does the master.

The circuit, board and panel are designed and pass their simulated and digital checks. Nothing is ordered, built or measured.

- [Documentation site with 3D viewer](https://tzdm-mix4.zudolab.dev/) ([source](doc/src/content/docs/project/index.mdx), [deployment](circuit/WORKFLOW.md#deployment))
- [Board files and checks](hardware/tzdm-mix4-3u/README.md)
- [Shared hardware and tools](hardware/shared/README.md), with the linear 2164 amplifier that other modules can copy
- [Workflow](circuit/WORKFLOW.md)

```sh
pnpm install
pnpm dev                       # documentation site
bash verification/validate.sh  # offline checks
bash verification/kicad.sh     # KiCad 10.0.9 checks
python3 hardware/shared/sim/run.py  # simulation: ngspice 42 and numpy, downloads one model
node verification/browser.mjs  # page screenshots, after pnpm build; needs Playwright
```

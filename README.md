# tzdm-mix4

Four-input mixer with voltage control for Takazudo Modular (tzdm): Eurorack 3U, 10HP, one board. Each channel has a level knob, a CV input and a CV depth knob, and so does the master.

The circuit is designed and passes its simulated and digital checks. The board is not laid out yet. Nothing is ordered, built or measured.

- [Documentation source](doc/src/content/docs/project/index.mdx). The site is not published yet ([deployment](circuit/WORKFLOW.md#deployment)).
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

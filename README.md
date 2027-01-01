# MOCVD Studio

An educational desktop workstation for exploring simplified MOCVD growth,
wafer uniformity, batch loading, material composition, and estimated die yield.
The interface is organized into Overview, Wafer Analysis, Materials & Chemistry,
Process Parameters, and Yield & Production workspaces.

## Screenshots

### Overview

![MOCVD Studio overview](docs/images/mocvd-studio-overview.png)

### Wafer analysis

![MOCVD Studio wafer analysis](docs/images/mocvd-studio-wafer-analysis.png)

### Process parameters

![MOCVD Studio process parameters](docs/images/mocvd-studio-process-parameters.png)

## Run

From this directory:

```powershell
python -m pip install numpy matplotlib
python mocvd_simulator.py
```

## Build a Windows executable

Install PyInstaller and build a standalone, windowed executable:

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name MOCVD-Simulator mocvd_simulator.py
```

The executable is created at `dist\MOCVD-Simulator.exe`.
Build output is excluded from Git; use a GitHub Release to distribute the executable.

Run the model tests with:

```powershell
python -m unittest discover -s tests
```

## Included controls

- Material presets: GaN, AlGaN, InGaN, GaAs, and AlGaAs.
- Substrate choices compatible with each preset.
- Standard nominal wafer diameters: 50, 75, 100, 150, and 200 mm.
- Batch size from 1 to 50 wafers. This is a generic educational input range,
  not a claim that one carrier supports every size/count combination.
- Planetary or showerhead reactor, carrier gas, temperature, pressure, flow,
  V/III ratio, growth duration, rotation, and ramp rate.
- Alloy precursor shares (Al for AlGaN/AlGaAs; In for InGaN), dopant setting,
  temperature/flow nonuniformity, wafer-to-wafer spread, defect density, die
  area, tolerance, and edge exclusion.
- Wafer map, batch thickness chart, material estimate, yield breakdown,
  configuration JSON save, and PDF report export.
- Individually inspectable simulated wafer maps, themed dropdowns and larger
  interactive sliders, responsive overview charts that fill available space,
  collapsible parameter groups, light/dark themes, interactive chart tooltips,
  and chart detail windows.

## Model interpretation

Results are **educational estimates, not measured data or production predictions**.
The wafer map combines the modeled within-wafer spatial field with the seeded
wafer-to-wafer offset; it is simulated rather than measured.
Each run models one active epitaxial layer; multilayer recipe sequencing is not
implemented in this first version.
The model uses preset reference growth rates, a bounded Arrhenius temperature
response, simplified flow/pressure/V:III factors, an illustrative radial wafer
map, seeded wafer-to-wafer variation, and preset alloy incorporation weights.
Estimated die yield combines a Poisson defect pass fraction with a thickness
tolerance pass fraction. Reactor architecture changes the illustrative spatial
flow pattern; it is not a CFD model.

The model does not resolve detailed precursor chemistry, gas-phase reactions,
boundary-layer transport, real carrier geometry/capacity, crystal defects,
device fabrication, or experimentally calibrated reactor-specific recipes.
Validate against material-specific literature and experimental measurements
before using results for engineering decisions.

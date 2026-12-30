# MOCVD Process Simulator

A Python desktop application for exploring a simplified MOCVD process model. It includes an interactive Tkinter dashboard and a separate advanced simulator.

## Dashboard preview

![MOCVD Process Simulator dashboard](docs/images/mocvd-process-simulator-dashboard.png)

The screenshot shows a completed 60-minute example run. All displayed values are simulated or calculated by the model, not experimental measurements.

## Features

- Configure temperature, total gas flow, TMGa and TMAl fractions, and run duration with validated numeric inputs and sliders.
- Review film thickness, derived growth rate, chamber temperature, and chamber pressure charts.
- Inspect process inputs, model assumptions, limitations, and run activity.
- Save configurations as JSON and export a PDF report.
- Run the separate advanced simulator for additional precursor and wafer-temperature visualizations.

## Run from source

Install the Python dependencies:

```powershell
python -m pip install numpy scipy matplotlib
```

Launch the interactive dashboard:

```powershell
python mocvd_gui_interactive.py
```

The advanced simulator can be started with:

```powershell
python mocvd_simulator_advanced.py
```

## Build the Windows executable

Install PyInstaller, then run the included build script:

```powershell
python -m pip install pyinstaller
.\build_exe.bat
```

The executable is written to `dist\MOCVD-Simulator.exe`. Build output and the executable are intentionally excluded from Git; use GitHub Releases if you want to distribute a built binary.

## Model notes

- Results are modeled outputs, not experimental measurements.
- The interactive model records gas flow in the configuration and report, but the current ODE calculation does not use it.
- The AsH3 fraction is calculated as the remainder after TMGa and TMAl.
- The interactive growth-rate chart is derived from the simulated film-thickness series.
- The model uses simplified kinetics and temperature/pressure responses; it is not validated for production process prediction.
- See the application’s Process Details panel for assumptions and limitations.

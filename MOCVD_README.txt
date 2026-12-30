MOCVD Reactor Simulation Suite
==============================

This package contains an advanced MOCVD model and an interactive GUI simulator.

================================================================================
1. ADVANCED SIMULATOR: mocvd_simulator_advanced.py
================================================================================

Usage:
    python mocvd_simulator_advanced.py

Features:
    - MULTIPLE PRECURSORS: TMGa (Ga), TMAl (Al), AsH3 (As)
    - 3D WAFER TEMPERATURE MAPPING: Gaussian profile with edge cooling
    - Individual growth kinetics for each precursor
    - 9-panel comprehensive visualization:
      * Chamber temperature & pressure
      * Individual precursor thickness tracking
      * Total film thickness
      * Growth rate vs temperature (per precursor)
      * Film composition (stacked area chart)
      * 3D wafer temperature map
      * Temperature contour map
      * Deposition efficiency (pie chart)
    - Outputs: mocvd_advanced_results.png

Output Example:
    Final Temperature:    349.8 C
    Final Pressure:       37.50 Torr

    Deposited Layers:
      TMGa (Ga):          87.738 um
      TMAl (Al):          3.762 um
      AsH3 (As):          185.811 um
      Total Film:         277.311 um

    Average Growth Rate:  4.6219 um/min

Physics Modeled:
    - Arrhenius kinetics: k = A * exp(-Ea/RT)
    - Gaussian temperature profile across wafer
    - Edge cooling effects
    - Individual activation energies:
      * TMGa: Ea = 75 kJ/mol
      * TMAl: Ea = 85 kJ/mol  (harder to decompose)
      * AsH3: Ea = 70 kJ/mol  (easier to decompose)

Best for: Research, detailed analysis, understanding precursor contributions


================================================================================
2. INTERACTIVE GUI: mocvd_gui_interactive.py
================================================================================

Usage:
    python mocvd_gui_interactive.py

Features:
    - Responsive light dashboard with collapsible process-input sidebar
    - Direct numeric inputs paired with sliders and range validation
    - TMGa/TMAl/AsH3 composition visualization
    - Summary cards clearly labeled as simulated outputs
    - Overview plus separate thickness, growth-rate, temperature, and pressure charts
    - Chart pan/zoom toolbar and point inspection on hover
    - Process details with model assumptions, limitations, and timestamped activity
    - REAL-TIME INPUT ADJUSTMENT:
      * Temperature setpoint: 300-800 C
      * Total gas flow: 10-500 sccm
      * TMGa fraction: 1-20 %
      * TMAl fraction: 1-15 %
      * Simulation duration: 10-120 minutes
    - Background-threaded simulation with clear run-state feedback
    - Save configuration as JSON
    - PDF export

Interface Layout:
    [Top navigation: project, status, save, settings, help]
    [Left: process inputs and run controls] [Workspace: KPIs and chart tabs]
    [Process details tab: inputs, outputs, assumptions, activity log]

Workflow:
    1. Adjust parameters with a slider or numeric input
    2. Click "RUN SIMULATION"
    3. Monitor the run state in the top navigation
    4. Inspect the overview or an individual chart; use the toolbar to zoom/pan
    5. Review input values, outputs, assumptions, and limitations in Process details
    6. Export a PDF report

PDF report:
    - Page 1: inputs, modeled outputs, and scientific limitations
    - Page 2: overview of the four modeled process trends

Scientific clarity:
    - All outputs are simulated, not experimentally measured.
    - Gas flow is recorded in the configuration and report but is not used by
      the current ODE calculation.
    - Growth rate is derived from the simulated total film-thickness series.

Best for: Rapid exploration, parameter optimization, teaching MOCVD


================================================================================
PHYSICS PARAMETERS (Tunable in GUI)
================================================================================

Parameter               Default    Min    Max    Units
Temperature Setpoint   623        300    800    C
Gas Flow Rate          100        10     500    sccm
TMGa Fraction          5          1      20     %
TMAl Fraction          3          1      15     %
Simulation Time        60         10     120    min

Precursor Activation Energies (Fixed):
    TMGa: 75 kJ/mol
    TMAl: 85 kJ/mol
    AsH3: 70 kJ/mol


================================================================================
EXAMPLE SCENARIOS
================================================================================

1. HIGH-TEMPERATURE GaAs GROWTH:
   Temperature: 700 C
   Flow: 100 sccm
   TMGa: 5%, TMAl: 1%
   Result: Fast growth, improved uniformity

2. LOW-TEMPERATURE AlGaAs:
   Temperature: 550 C
   Flow: 80 sccm
   TMGa: 3%, TMAl: 8%
   Result: Al-rich, slower growth

3. PRECURSOR-LIMITED GROWTH:
   Temperature: 400 C (too cold)
   Flow: 100 sccm
   TMGa: 2%
   Result: Minimal deposition


================================================================================
CUSTOMIZATION GUIDE
================================================================================

Editing mocvd_simulator_advanced.py:

1. Change precursor properties (line ~30):
   self.precursors = {
       'TMGa': {'fraction': 0.05, 'Ea': 75000, 'A': 1e10, 'density': 5300},
       ...
   }

2. Modify temperature profile (line ~72):
   def temperature_profile(self, T_center, wafer_pos_x, wafer_pos_y):
       # Change sigma for broader/narrower gaussian

3. Adjust chamber size (line ~24):
   self.chamber_volume = 0.01  # m^3

4. Change wafer diameter (line ~25):
   self.wafer_size = 50  # mm


================================================================================
PHYSICS VALIDATION
================================================================================

Typical MOCVD Values (Literature):
    Growth rate at 650 C: 0.5-2 um/hr = 0.008-0.033 um/min
    Chamber pressure: 10-100 Torr
    Temperature uniformity: ±5-10 C
    Precursor efficiency: 60-90%

Model Outputs:
    Final pressure: 37.5 Torr
    Temperature variation: Gaussian (realistic)
    Efficiency: 100% (simplified)


================================================================================
TROUBLESHOOTING
================================================================================

GUI doesn't open:
    - Install tkinter: pip install tk
    - On Linux: apt-get install python3-tk

Simulation too slow:
    - Reduce number of time points
    - Shorten simulation duration

Plots look wrong:
    - Check Python version (3.7+)
    - Update matplotlib: pip install --upgrade matplotlib

Unicode errors on Windows:
    - Fixed in latest version
    - Ensure UTF-8 encoding in terminal


================================================================================
REQUIREMENTS
================================================================================

Python 3.7+

Core Dependencies:
    - numpy
    - scipy
    - matplotlib

GUI Requirements (for mocvd_gui_interactive.py):
    - tkinter (usually included with Python)

Installation:
    pip install numpy scipy matplotlib


================================================================================
WINDOWS EXECUTABLE
================================================================================

The GUI can be packaged as a standalone Windows executable. Python is only
needed to build it; users can run the resulting EXE without installing Python.

Build prerequisites:
    python -m pip install numpy scipy matplotlib pyinstaller

Build command (from this folder):
    build_exe.bat

Output:
    dist\MOCVD-Simulator.exe


================================================================================
FILE SUMMARY
================================================================================

mocvd_simulator_advanced.py
    - Entry point: if __name__ == "__main__"
    - Class: AdvancedMOCVDReactor
    - Main methods: run_simulation(), plot_advanced_results(), generate_wafer_map()
    - Includes 3D plotting utilities
    - ~350 lines

mocvd_gui_interactive.py
    - Entry point: if __name__ == "__main__"
    - Class: InteractiveMOCVDGUI
    - Main methods: setup_ui(), run_simulation(), solve_odes(), plot_results()
    - Uses threading for responsive UI
    - ~450 lines


================================================================================
NEXT STEPS
================================================================================

1. Explore the advanced simulator for 3D visualization
2. Use the GUI for parameter sensitivity studies
3. Customize physics models for your specific reactor
4. Compare model predictions with experimental data
5. Optimize precursor flow ratios for target composition


For questions or improvements, modify the source code directly!

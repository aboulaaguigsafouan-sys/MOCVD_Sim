"""Interactive MOCVD process simulator and scientific results dashboard."""

import json
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure
from scipy.integrate import odeint


COLORS = {
    "background": "#F5F7FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "text": "#172033",
    "muted": "#64748B",
    "accent": "#2563EB",
    "accent_hover": "#1D4ED8",
    "success": "#16A34A",
    "warning": "#B45309",
    "warning_bg": "#FFFBEB",
    "error": "#DC2626",
    "border": "#E2E8F0",
    "grid": "#E9EEF5",
    "blue": "#2563EB",
    "violet": "#7C3AED",
    "teal": "#0F766E",
    "amber": "#D97706",
}


class Tooltip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.window = None
        self.job = None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def schedule(self, event=None):
        self.job = self.widget.after(450, self.show)

    def show(self):
        if self.window is not None or not self.widget.winfo_exists():
            return
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.wm_geometry(f"+{x}+{y}")
        tk.Label(
            self.window,
            text=self.text,
            justify=tk.LEFT,
            wraplength=320,
            bg="#172033",
            fg="#FFFFFF",
            padx=10,
            pady=7,
            font=("Segoe UI", 9),
        ).pack()

    def hide(self, event=None):
        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.window is not None:
            self.window.destroy()
            self.window = None


class InteractiveMOCVDGUI:
    DEFAULTS = {
        "temperature_c": 623,
        "flow_sccm": 100,
        "tmga_percent": 5,
        "tmal_percent": 3,
        "duration_min": 60,
    }

    PARAMETER_SPECS = {
        "temperature_c": ("Temperature setpoint", "°C", 300, 800),
        "flow_sccm": ("Total gas flow", "sccm", 10, 500),
        "tmga_percent": ("TMGa fraction", "%", 1, 20),
        "tmal_percent": ("TMAl fraction", "%", 1, 15),
        "duration_min": ("Run duration", "min", 10, 120),
    }

    def __init__(self, root):
        self.root = root
        self.root.title("MOCVD Process Simulator")
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        self.root.geometry(
            f"{min(1460, max(900, screen_width - 60))}x"
            f"{min(880, max(660, screen_height - 100))}"
        )
        self.root.minsize(min(900, screen_width - 40), min(660, screen_height - 60))
        self.root.configure(bg=COLORS["background"])

        self.simulation_running = False
        self.closing = False
        self.current_results = None
        self.current_parameters = None
        self.parameter_vars = {}
        self.scale_vars = {}
        self.parameter_entries = {}
        self.parameter_scales = {}
        self.validated_values = dict(self.DEFAULTS)
        self._syncing_parameters = set()
        self.chart_figures = {}
        self.chart_axes = {}
        self.chart_canvases = {}
        self.chart_annotations = {}
        self.chart_toolbars = {}
        self.chart_mode_buttons = {}
        self.active_chart_modes = {}
        self.sidebar_visible = True

        self.setup_styles()
        self.setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def setup_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("App.TFrame", background=COLORS["background"])
        style.configure("Surface.TFrame", background=COLORS["surface"])
        style.configure("Workspace.TFrame", background=COLORS["surface"])
        style.configure(
            "TLabel",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "Muted.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["muted"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "PageTitle.TLabel",
            background=COLORS["background"],
            foreground=COLORS["text"],
            font=("Segoe UI", 19, "bold"),
        )
        style.configure(
            "Section.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "SmallCaps.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["muted"],
            font=("Segoe UI", 8, "bold"),
        )
        style.configure(
            "TButton",
            font=("Segoe UI", 9),
            padding=(11, 7),
            background=COLORS["surface"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
        )
        style.map(
            "TButton",
            background=[("active", "#EFF4FA"), ("disabled", "#F1F5F9")],
            foreground=[("disabled", "#94A3B8")],
        )
        style.configure(
            "Accent.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(13, 9),
            background=COLORS["accent"],
            foreground="#FFFFFF",
            bordercolor=COLORS["accent"],
        )
        style.map(
            "Accent.TButton",
            background=[
                ("active", COLORS["accent_hover"]),
                ("disabled", "#94A3B8"),
            ],
            foreground=[("disabled", "#FFFFFF")],
        )
        style.configure(
            "Selected.TButton",
            font=("Segoe UI", 9, "bold"),
            padding=(8, 5),
            background="#E8F0FF",
            foreground=COLORS["accent"],
            bordercolor="#C7D7FE",
        )
        style.configure(
            "TEntry",
            padding=(7, 5),
            fieldbackground="#FFFFFF",
            bordercolor=COLORS["border"],
            foreground=COLORS["text"],
        )
        style.configure(
            "Invalid.TEntry",
            padding=(7, 5),
            fieldbackground="#FEF2F2",
            bordercolor=COLORS["error"],
            foreground=COLORS["error"],
        )
        style.configure(
            "TNotebook",
            background=COLORS["surface"],
            borderwidth=0,
            tabmargins=(0, 0, 0, 0),
        )
        style.configure(
            "TNotebook.Tab",
            padding=(13, 9),
            background=COLORS["surface_alt"],
            foreground=COLORS["muted"],
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", COLORS["surface"])],
            foreground=[("selected", COLORS["accent"])],
        )
        style.configure(
            "Horizontal.TScale",
            background=COLORS["surface"],
            troughcolor="#DCE6F2",
            sliderthickness=16,
        )
        style.configure(
            "Horizontal.TProgressbar",
            background=COLORS["accent"],
            troughcolor="#E7EDF5",
            bordercolor="#E7EDF5",
            thickness=8,
        )

    def setup_ui(self):
        self.build_header()

        self.content = ttk.Frame(self.root, style="App.TFrame", padding=(18, 0, 18, 16))
        self.content.pack(fill=tk.BOTH, expand=True)
        self.content.grid_columnconfigure(1, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.sidebar = ttk.Frame(
            self.content,
            style="Surface.TFrame",
            padding=(18, 16),
            width=330,
        )
        self.sidebar.grid(row=0, column=0, sticky="nsw", padx=(0, 14))
        self.sidebar.grid_propagate(False)
        self.build_sidebar()

        self.workspace = ttk.Frame(self.content, style="App.TFrame")
        self.workspace.grid(row=0, column=1, sticky="nsew")
        self.workspace.grid_columnconfigure(0, weight=1)
        self.workspace.grid_rowconfigure(2, weight=1)
        self.build_workspace()

        self.update_composition()
        self.render_empty_charts()
        self.update_details()
        self.append_activity("Application ready. Configure inputs and run a simulation.")

    def build_header(self):
        header = tk.Frame(
            self.root,
            bg=COLORS["surface"],
            padx=18,
            pady=12,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        header.pack(fill=tk.X, padx=18, pady=(14, 12))
        header.grid_columnconfigure(0, weight=1)

        brand = tk.Frame(header, bg=COLORS["surface"])
        brand.grid(row=0, column=0, rowspan=2, sticky="w")
        tk.Label(
            brand,
            text="MOCVD Process Simulator",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 14, "bold"),
        ).pack(anchor="w")
        tk.Label(
            brand,
            text="SCIENTIFIC PROCESS SIMULATOR",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", pady=(1, 0))

        project = tk.Frame(header, bg=COLORS["surface"])
        project.grid(row=0, column=1, rowspan=2, sticky="w", padx=(30, 18))
        tk.Label(
            project,
            text="CURRENT SIMULATION",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w")
        tk.Label(
            project,
            text="Untitled simulation",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(2, 0))

        self.status_chip = tk.Label(
            header,
            text="● READY",
            bg="#ECFDF3",
            fg=COLORS["success"],
            padx=10,
            pady=6,
            font=("Segoe UI", 8, "bold"),
        )
        self.status_chip.grid(row=0, column=2, rowspan=2, padx=(0, 12))
        ttk.Button(header, text="Save config", command=self.save_configuration).grid(
            row=0, column=3, rowspan=2, padx=3,
        )
        ttk.Button(header, text="Settings", command=self.show_settings).grid(
            row=0, column=4, rowspan=2, padx=3,
        )
        ttk.Button(header, text="Help", command=self.show_help).grid(
            row=0, column=5, rowspan=2, padx=3,
        )

        self.more_button = ttk.Menubutton(header, text="More")
        self.more_button.grid(row=0, column=6, rowspan=2, padx=(3, 0))
        menu = tk.Menu(self.more_button, tearoff=False)
        menu.add_command(label="About MOCVD Process Simulator", command=self.show_about)
        menu.add_separator()
        menu.add_command(label="Exit", command=self.close)
        self.more_button["menu"] = menu

    def build_sidebar(self):
        heading = ttk.Frame(self.sidebar, style="Surface.TFrame")
        heading.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(heading, text="Process configuration", style="Section.TLabel").pack(
            side=tk.LEFT,
        )
        ttk.Button(
            heading,
            text="Reset defaults",
            command=self.reset_defaults,
        ).pack(side=tk.RIGHT)

        ttk.Label(
            self.sidebar,
            text="Inputs are applied to the next simulation run.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(0, 13))
        ttk.Separator(self.sidebar).pack(fill=tk.X, pady=(0, 12))

        self.add_parameter_section(
            "Temperature",
            "Thermal setpoint used by the chamber model.",
            ("temperature_c",),
        )
        self.add_parameter_section(
            "Gas flow",
            "Flow is recorded in the report; it is not used by the current model.",
            ("flow_sccm",),
        )
        composition_section = ttk.Frame(self.sidebar, style="Surface.TFrame")
        composition_section.pack(fill=tk.X, pady=(0, 12))
        ttk.Label(
            composition_section,
            text="Precursor composition",
            style="Section.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            composition_section,
            text="AsH₃ is calculated as the remaining fraction.",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 7))
        self.add_parameter_control(composition_section, "tmga_percent")
        self.add_parameter_control(composition_section, "tmal_percent")
        self.composition_canvas = tk.Canvas(
            composition_section,
            height=28,
            bg=COLORS["surface"],
            highlightthickness=0,
        )
        self.composition_canvas.pack(fill=tk.X, pady=(6, 3))
        self.composition_canvas.bind("<Configure>", lambda event: self.update_composition())
        self.composition_summary = ttk.Label(
            composition_section,
            text="TMGa 5%  •  TMAl 3%  •  AsH₃ 92%",
            style="Muted.TLabel",
        )
        self.composition_summary.pack(anchor="w")
        Tooltip(
            self.composition_canvas,
            "Composition shares are derived from the two user inputs and the AsH₃ remainder.",
        )

        self.add_parameter_section(
            "Simulation settings",
            "Duration of the modeled process.",
            ("duration_min",),
        )

        self.validation_var = tk.StringVar(value="Inputs are within their configured ranges.")
        self.validation_label = tk.Label(
            self.sidebar,
            textvariable=self.validation_var,
            bg=COLORS["surface"],
            fg=COLORS["success"],
            font=("Segoe UI", 8),
            anchor="w",
            justify=tk.LEFT,
            wraplength=285,
        )
        self.validation_label.pack(fill=tk.X, pady=(0, 10))

        ttk.Separator(self.sidebar).pack(fill=tk.X, pady=(2, 12))
        ttk.Label(self.sidebar, text="Simulation control", style="Section.TLabel").pack(
            anchor="w", pady=(0, 8),
        )
        self.run_button = ttk.Button(
            self.sidebar,
            text="Run simulation",
            style="Accent.TButton",
            command=self.run_simulation,
        )
        self.run_button.pack(fill=tk.X, pady=(0, 7))

        secondary_actions = ttk.Frame(self.sidebar, style="Surface.TFrame")
        secondary_actions.pack(fill=tk.X)
        self.reset_run_button = ttk.Button(
            secondary_actions,
            text="Reset run",
            command=self.reset_simulation,
        )
        self.reset_run_button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.export_button = ttk.Button(
            secondary_actions,
            text="Export PDF",
            command=self.export_pdf_report,
            state=tk.DISABLED,
        )
        self.export_button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))


    def add_parameter_section(self, title, description, keys):
        section = ttk.Frame(self.sidebar, style="Surface.TFrame")
        section.pack(fill=tk.X, pady=(0, 12))
        ttk.Label(section, text=title, style="Section.TLabel").pack(anchor="w")
        ttk.Label(section, text=description, style="Muted.TLabel", wraplength=285).pack(
            anchor="w", pady=(2, 5),
        )
        for key in keys:
            self.add_parameter_control(section, key)

    def add_parameter_control(self, parent, key):
        title, unit, minimum, maximum = self.PARAMETER_SPECS[key]
        initial = self.DEFAULTS[key]
        row = ttk.Frame(parent, style="Surface.TFrame")
        row.pack(fill=tk.X, pady=(3, 6))
        row.grid_columnconfigure(0, weight=1)

        label = ttk.Label(row, text=title)
        label.grid(row=0, column=0, sticky="w")
        value_var = tk.StringVar(value=str(initial))
        entry = ttk.Entry(
            row,
            textvariable=value_var,
            width=8,
            justify=tk.RIGHT,
            validate="key",
            validatecommand=(self.root.register(self.allow_integer_entry), "%P"),
        )
        entry.grid(row=0, column=1, sticky="e", padx=(5, 4))
        ttk.Label(row, text=unit, style="Muted.TLabel").grid(row=0, column=2)

        scale_var = tk.DoubleVar(value=initial)
        scale = ttk.Scale(
            row,
            from_=minimum,
            to=maximum,
            variable=scale_var,
            command=lambda raw, parameter=key: self.on_scale_change(parameter, raw),
        )
        scale.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(5, 0))
        range_row = ttk.Frame(row, style="Surface.TFrame")
        range_row.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(1, 0))
        ttk.Label(range_row, text=f"{minimum} {unit}", style="Muted.TLabel").pack(
            side=tk.LEFT,
        )
        ttk.Label(range_row, text=f"{maximum} {unit}", style="Muted.TLabel").pack(
            side=tk.RIGHT,
        )

        self.parameter_vars[key] = value_var
        self.scale_vars[key] = scale_var
        self.parameter_entries[key] = entry
        self.parameter_scales[key] = scale
        value_var.trace_add(
            "write",
            lambda *args, parameter=key: self.on_parameter_text(parameter),
        )
        entry.bind(
            "<FocusOut>",
            lambda event, parameter=key: self.commit_parameter(parameter),
        )
        entry.bind(
            "<Return>",
            lambda event, parameter=key: self.commit_parameter(parameter),
        )
        help_text = self.parameter_help(key, unit, minimum, maximum)
        Tooltip(label, help_text)
        Tooltip(entry, help_text)

    @staticmethod
    def allow_integer_entry(value):
        return value == "" or (value.isdigit() and len(value) <= 3)

    def parameter_help(self, key, unit, minimum, maximum):
        explanations = {
            "temperature_c": (
                "Temperature setpoint used by the chamber temperature model. "
                "The allowed range is 300–800 °C."
            ),
            "flow_sccm": (
                "Total gas flow is saved with the run but is not consumed by "
                "the current ODE calculation."
            ),
            "tmga_percent": (
                "TMGa precursor fraction used by the simplified growth-rate "
                "calculation."
            ),
            "tmal_percent": (
                "TMAl precursor fraction used by the simplified growth-rate "
                "calculation."
            ),
            "duration_min": (
                "Modeled run duration. The solver samples this interval at "
                "150 time points."
            ),
        }
        return (
            f"{explanations[key]} Range: {minimum}–{maximum} {unit}. "
            "Values are model inputs, not measured process data."
        )

    def on_parameter_text(self, key):
        if key in self._syncing_parameters:
            return
        raw = self.parameter_vars[key].get().strip()
        if not raw:
            return
        try:
            value = int(raw)
        except ValueError:
            self.set_validation_message("Enter a whole number for each parameter.", error=True)
            return

        _, unit, minimum, maximum = self.PARAMETER_SPECS[key]
        if not minimum <= value <= maximum:
            self.parameter_entries[key].configure(style="Invalid.TEntry")
            self.set_validation_message(
                f"{self.PARAMETER_SPECS[key][0]} must be between {minimum} and "
                f"{maximum} {unit}.",
                error=True,
            )
            return

        self.validated_values[key] = value
        self._syncing_parameters.add(key)
        try:
            self.scale_vars[key].set(value)
        finally:
            self._syncing_parameters.discard(key)
        self.parameter_entries[key].configure(style="TEntry")
        self.set_validation_message("Inputs are within their configured ranges.")
        self.update_composition()
        if hasattr(self, "detail_vars"):
            self.update_details()

    def on_scale_change(self, key, raw_value):
        if key in self._syncing_parameters:
            return
        value = int(round(float(raw_value)))
        self._syncing_parameters.add(key)
        try:
            self.parameter_vars[key].set(str(value))
            self.scale_vars[key].set(value)
        finally:
            self._syncing_parameters.discard(key)
        self.validated_values[key] = value
        self.parameter_entries[key].configure(style="TEntry")
        self.set_validation_message("Inputs are within their configured ranges.")
        self.update_composition()
        if hasattr(self, "detail_vars"):
            self.update_details()

    def commit_parameter(self, key):
        raw = self.parameter_vars[key].get().strip()
        _, unit, minimum, maximum = self.PARAMETER_SPECS[key]
        try:
            value = int(raw)
        except ValueError:
            value = None
        if value is None or not minimum <= value <= maximum:
            previous = self.validated_values[key]
            self.set_parameter_value(key, previous)
            self.set_validation_message(
                f"Invalid {self.PARAMETER_SPECS[key][0].lower()}; restored "
                f"{previous} {unit} (range {minimum}–{maximum}).",
                error=True,
            )
            self.append_activity(
                f"Invalid {self.PARAMETER_SPECS[key][0].lower()} was rejected; "
                f"restored {previous} {unit}."
            )
            return "break"
        self.set_parameter_value(key, value)
        return None

    def set_parameter_value(self, key, value):
        self._syncing_parameters.add(key)
        try:
            self.parameter_vars[key].set(str(value))
            self.scale_vars[key].set(value)
        finally:
            self._syncing_parameters.discard(key)
        self.validated_values[key] = value
        self.parameter_entries[key].configure(style="TEntry")
        self.update_composition()
        if hasattr(self, "detail_vars"):
            self.update_details()

    def set_validation_message(self, message, error=False):
        self.validation_var.set(message)
        self.validation_label.configure(
            fg=COLORS["error"] if error else COLORS["success"],
        )

    def update_composition(self, event=None):
        if not hasattr(self, "composition_canvas"):
            return
        tmga = self.validated_values["tmga_percent"]
        tmal = self.validated_values["tmal_percent"]
        ash3 = 100 - tmga - tmal
        self.composition_summary.configure(
            text=f"TMGa {tmga}%  •  TMAl {tmal}%  •  AsH₃ {ash3}%"
        )
        canvas = self.composition_canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 240)
        height = max(canvas.winfo_height(), 28)
        x = 0
        segments = (
            (tmga, COLORS["blue"]),
            (tmal, COLORS["violet"]),
            (ash3, "#CBD5E1"),
        )
        for percent, color in segments:
            segment_width = width * percent / 100
            canvas.create_rectangle(
                x, 3, x + segment_width, height - 3,
                fill=color, outline="",
            )
            if segment_width > 42:
                foreground = "#334155" if color == "#CBD5E1" else "#FFFFFF"
                canvas.create_text(
                    x + segment_width / 2,
                    height / 2,
                    text=f"{percent}%",
                    fill=foreground,
                    font=("Segoe UI", 8, "bold"),
                )
            x += segment_width

    def build_workspace(self):
        title_row = ttk.Frame(self.workspace, style="App.TFrame")
        title_row.grid(row=0, column=0, sticky="ew", pady=(1, 13))
        title_row.grid_columnconfigure(0, weight=1)
        title_block = ttk.Frame(title_row, style="App.TFrame")
        title_block.grid(row=0, column=0, sticky="w")
        ttk.Label(
            title_block,
            text="Simulation workspace",
            style="PageTitle.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            title_block,
            text="Configure a run, inspect model outputs, and review assumptions.",
            background=COLORS["background"],
            foreground=COLORS["muted"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(3, 0))
        self.sidebar_toggle_button = ttk.Button(
            title_row,
            text="Hide inputs",
            command=self.toggle_sidebar,
        )
        self.sidebar_toggle_button.grid(row=0, column=1, sticky="e", padx=(10, 0))

        self.build_kpis()

        self.notebook = ttk.Notebook(self.workspace)
        self.notebook.grid(row=2, column=0, sticky="nsew")
        chart_page = ttk.Frame(
            self.notebook,
            style="Workspace.TFrame",
            padding=4,
        )
        self.notebook.add(chart_page, text="Process charts")
        self.chart_notebook = ttk.Notebook(chart_page)
        self.chart_notebook.pack(fill=tk.BOTH, expand=True)
        self.create_chart_tabs()
        self.build_details_tab()

    def build_kpis(self):
        row = ttk.Frame(self.workspace, style="App.TFrame")
        row.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        for column in range(4):
            row.grid_columnconfigure(column, weight=1, uniform="kpi")

        definitions = (
            ("temperature", "CHAMBER TEMPERATURE", "°C", COLORS["blue"],
             "Modeled final value"),
            ("pressure", "CHAMBER PRESSURE", "Torr", COLORS["teal"],
             "Modeled final value"),
            ("thickness", "TOTAL FILM THICKNESS", "µm", COLORS["violet"],
             "Sum of modeled precursor thickness"),
            ("growth", "AVERAGE GROWTH RATE", "µm/min", COLORS["amber"],
             "Total thickness ÷ run duration"),
        )
        self.metric_values = {}
        self.metric_details = {}
        for column, (key, title, unit, accent, detail) in enumerate(definitions):
            card = tk.Frame(
                row,
                bg=COLORS["surface"],
                padx=13,
                pady=11,
                highlightthickness=1,
                highlightbackground=COLORS["border"],
            )
            card.grid(
                row=0,
                column=column,
                sticky="nsew",
                padx=(0 if column == 0 else 6, 6 if column < 3 else 0),
            )
            tk.Frame(card, bg=accent, width=3).grid(
                row=0, column=0, rowspan=3, sticky="ns", padx=(0, 11),
            )
            card.grid_columnconfigure(1, weight=1)
            text_block = tk.Frame(card, bg=COLORS["surface"])
            text_block.grid(row=0, column=1, sticky="nsew")
            icon = {
                "temperature": "T",
                "pressure": "P",
                "thickness": "µ",
                "growth": "Δ",
            }[key]
            tk.Label(
                card,
                text=icon,
                bg="#EFF4FF",
                fg=accent,
                font=("Segoe UI", 10, "bold"),
                width=3,
                height=1,
            ).grid(row=0, column=2, sticky="ne", padx=(5, 0))
            tk.Label(
                text_block,
                text=title,
                bg=COLORS["surface"],
                fg=COLORS["muted"],
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w")
            value_row = tk.Frame(text_block, bg=COLORS["surface"])
            value_row.pack(anchor="w", pady=(5, 1))
            value_var = tk.StringVar(value="—")
            tk.Label(
                value_row,
                textvariable=value_var,
                bg=COLORS["surface"],
                fg=COLORS["text"],
                font=("Segoe UI", 21, "bold"),
            ).pack(side=tk.LEFT)
            tk.Label(
                value_row,
                text=unit,
                bg=COLORS["surface"],
                fg=COLORS["muted"],
                font=("Segoe UI", 9),
            ).pack(side=tk.LEFT, padx=(5, 0), pady=(8, 0))
            detail_var = tk.StringVar(value="Waiting for simulation")
            tk.Label(
                text_block,
                textvariable=detail_var,
                bg=COLORS["surface"],
                fg=COLORS["muted"],
                font=("Segoe UI", 8),
                wraplength=220,
                justify=tk.LEFT,
            ).pack(anchor="w")
            self.metric_values[key] = value_var
            self.metric_details[key] = detail_var

    def create_chart_tabs(self):
        tabs = (
            ("overview", "Overview"),
            ("thickness", "Film thickness"),
            ("growth", "Growth rate"),
            ("temperature", "Temperature"),
            ("pressure", "Pressure"),
        )
        for key, title in tabs:
            page = ttk.Frame(
                self.chart_notebook,
                style="Workspace.TFrame",
                padding=(10, 9, 10, 8),
            )
            self.chart_notebook.add(page, text=title)
            chart_header = ttk.Frame(page, style="Workspace.TFrame")
            chart_header.pack(fill=tk.X, pady=(0, 4))
            description = {
                "overview": "Modeled process trends · 150 solver samples",
                "thickness": "Precursor and total film thickness over modeled time",
                "growth": "Rate derived from the modeled total thickness series",
                "temperature": "Chamber temperature with the user setpoint reference",
                "pressure": "Chamber pressure returned by the process model",
            }[key]
            ttk.Label(
                chart_header,
                text=description,
                style="Muted.TLabel",
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)
            figure = Figure(
                figsize=(10, 6) if key == "overview" else (10, 5.7),
                dpi=100,
                facecolor=COLORS["surface"],
            )
            canvas = FigureCanvasTkAgg(figure, master=page)
            toolbar = NavigationToolbar2Tk(canvas, page, pack_toolbar=False)
            toolbar.update()
            controls = ttk.Frame(chart_header, style="Workspace.TFrame")
            controls.pack(side=tk.RIGHT, padx=(8, 0))
            home_button = ttk.Button(
                controls,
                text="Home",
                command=lambda chart_key=key: self.reset_chart_view(chart_key),
            )
            home_button.pack(side=tk.LEFT, padx=2)
            pan_button = ttk.Button(
                controls,
                text="Pan",
                command=lambda chart_key=key: self.toggle_chart_mode(chart_key, "pan"),
            )
            pan_button.pack(side=tk.LEFT, padx=2)
            zoom_button = ttk.Button(
                controls,
                text="Zoom",
                command=lambda chart_key=key: self.toggle_chart_mode(chart_key, "zoom"),
            )
            zoom_button.pack(side=tk.LEFT, padx=2)
            ttk.Button(
                controls,
                text="Save image",
                command=toolbar.save_figure,
            ).pack(side=tk.LEFT, padx=2)
            self.chart_toolbars[key] = toolbar
            self.chart_mode_buttons[key] = {
                "pan": pan_button,
                "zoom": zoom_button,
            }
            canvas.get_tk_widget().configure(
                bg=COLORS["surface"],
                highlightthickness=0,
            )
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            canvas.mpl_connect(
                "motion_notify_event",
                lambda event, chart_key=key: self.on_chart_hover(chart_key, event),
            )
            self.chart_figures[key] = figure
            self.chart_canvases[key] = canvas

    def toggle_chart_mode(self, key, mode):
        toolbar = self.chart_toolbars[key]
        current = self.active_chart_modes.get(key)
        if current == mode:
            getattr(toolbar, mode)()
            self.active_chart_modes.pop(key, None)
            selected = None
        else:
            if current is not None:
                getattr(toolbar, current)()
            getattr(toolbar, mode)()
            self.active_chart_modes[key] = mode
            selected = mode
        for button_mode, button in self.chart_mode_buttons[key].items():
            button.configure(
                style="Selected.TButton" if button_mode == selected else "TButton",
            )

    def reset_chart_view(self, key):
        active = self.active_chart_modes.pop(key, None)
        if active is not None:
            getattr(self.chart_toolbars[key], active)()
        for button in self.chart_mode_buttons[key].values():
            button.configure(style="TButton")
        self.chart_toolbars[key].home()

    def render_empty_charts(self):
        for key, figure in self.chart_figures.items():
            figure.clear()
            if key == "overview":
                axes = [
                    figure.add_subplot(2, 2, position)
                    for position in range(1, 5)
                ]
                for axis in axes:
                    axis.set_axis_off()
                figure.text(
                    0.5,
                    0.54,
                    "Waiting for simulation",
                    ha="center",
                    va="center",
                    color=COLORS["text"],
                    fontsize=15,
                    fontweight="bold",
                )
                figure.text(
                    0.5,
                    0.46,
                    "Configure process inputs and run the model to populate charts.",
                    ha="center",
                    va="center",
                    color=COLORS["muted"],
                    fontsize=10,
                )
                self.chart_axes[key] = {
                    "thickness": axes[0],
                    "growth": axes[1],
                    "temperature": axes[2],
                    "pressure": axes[3],
                }
            else:
                axis = figure.add_subplot(111)
                axis.set_axis_off()
                axis.text(
                    0.5,
                    0.55,
                    "Waiting for simulation data",
                    ha="center",
                    va="center",
                    color=COLORS["text"],
                    fontsize=14,
                    fontweight="bold",
                    transform=axis.transAxes,
                )
                axis.text(
                    0.5,
                    0.46,
                    "Run a simulation to inspect this process trend.",
                    ha="center",
                    va="center",
                    color=COLORS["muted"],
                    fontsize=10,
                    transform=axis.transAxes,
                )
                self.chart_axes[key] = {key: axis}
            self.chart_annotations[key] = {}
            self.adjust_chart_layout(self.chart_figures[key], key)
            self.chart_canvases[key].draw_idle()

    @staticmethod
    def adjust_chart_layout(figure, key):
        if key == "overview":
            figure.subplots_adjust(
                left=0.08,
                right=0.98,
                bottom=0.12,
                top=0.92,
                wspace=0.3,
                hspace=0.42,
            )
        else:
            figure.subplots_adjust(left=0.1, right=0.98, bottom=0.13, top=0.9)

    def build_details_tab(self):
        page = ttk.Frame(
            self.notebook,
            style="Workspace.TFrame",
            padding=(14, 12),
        )
        self.notebook.add(page, text="Process details")
        page.grid_columnconfigure(0, weight=1)
        page.grid_columnconfigure(1, weight=1)
        page.grid_rowconfigure(2, weight=1)

        input_card = self.create_details_card(page, "Input parameters", 0, 0)
        result_card = self.create_details_card(page, "Calculated outputs", 0, 1)
        self.detail_vars = {}
        input_names = (
            ("temperature", "Temperature setpoint"),
            ("flow", "Total gas flow"),
            ("tmga", "TMGa fraction"),
            ("tmal", "TMAl fraction"),
            ("ash3", "AsH₃ remainder"),
            ("duration", "Run duration"),
            ("validation", "Input validation"),
        )
        for key, label in input_names:
            self.add_detail_row(input_card, key, label)
        for key, label in (
            ("run_state", "Run state"),
            ("final_temperature", "Final chamber temperature"),
            ("final_pressure", "Final chamber pressure"),
            ("total_thickness", "Total modeled thickness"),
            ("average_rate", "Average modeled growth rate"),
            ("samples", "Solver samples"),
        ):
            self.add_detail_row(result_card, key, label)

        info_card = self.create_details_card(page, "Assumptions and limitations", 1, 0)
        info_card.grid_configure(columnspan=2, pady=(12, 12))
        assumptions = (
            "MODEL NOTES\n"
            "• Values shown in this application are simulated, not experimentally measured.\n"
            "• The model uses a simplified ODE system with fixed activation energies and rate constants.\n"
            "• Chamber pressure follows a simplified target-pressure response.\n"
            "• TMGa, TMAl, and AsH₃ fractions are used in the modeled growth terms.\n\n"
            "LIMITATIONS\n"
            "• Total gas flow is recorded as an input but is not used by the current calculation.\n"
            "• The model is not validated for production process prediction; treat results as illustrative."
        )
        tk.Label(
            info_card,
            text=assumptions,
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            anchor="w",
            wraplength=800,
        ).pack(fill=tk.X, anchor="w")

        activity_card = self.create_details_card(page, "Simulation activity", 2, 0)
        activity_card.grid_configure(columnspan=2)
        activity_row = ttk.Frame(activity_card, style="Surface.TFrame")
        activity_row.pack(fill=tk.BOTH, expand=True)
        self.activity_text = tk.Text(
            activity_row,
            height=7,
            wrap=tk.WORD,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            font=("Segoe UI", 9),
            padx=8,
            pady=6,
        )
        activity_scroll = ttk.Scrollbar(
            activity_row,
            orient=tk.VERTICAL,
            command=self.activity_text.yview,
        )
        self.activity_text.configure(yscrollcommand=activity_scroll.set)
        self.activity_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        activity_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.activity_text.configure(state=tk.DISABLED)

    def create_details_card(self, parent, title, row, column):
        card = tk.Frame(
            parent,
            bg=COLORS["surface"],
            padx=13,
            pady=11,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        card.grid(
            row=row,
            column=column,
            sticky="nsew",
            padx=(0 if column == 0 else 6, 6 if column == 0 else 0),
        )
        tk.Label(
            card,
            text=title,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 8))
        return card

    def add_detail_row(self, parent, key, title):
        row = tk.Frame(parent, bg=COLORS["surface"])
        row.pack(fill=tk.X, pady=3)
        tk.Label(
            row,
            text=title,
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(side=tk.LEFT)
        value = tk.StringVar(value="Waiting for simulation")
        tk.Label(
            row,
            textvariable=value,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 9, "bold"),
            anchor="e",
        ).pack(side=tk.RIGHT)
        self.detail_vars[key] = value

    def capture_parameters(self):
        parameters = {}
        for key, (_, unit, minimum, maximum) in self.PARAMETER_SPECS.items():
            raw = self.parameter_vars[key].get().strip()
            try:
                value = int(raw)
            except ValueError:
                self.set_validation_message(
                    f"Enter a whole number for {self.PARAMETER_SPECS[key][0].lower()}.",
                    error=True,
                )
                self.parameter_entries[key].focus_set()
                return None
            if not minimum <= value <= maximum:
                self.set_validation_message(
                    f"{self.PARAMETER_SPECS[key][0]} must be between "
                    f"{minimum} and {maximum} {unit}.",
                    error=True,
                )
                self.parameter_entries[key].focus_set()
                return None
            parameters[key] = value
        return {
            "temperature_c": parameters["temperature_c"],
            "flow_sccm": parameters["flow_sccm"],
            "tmga_fraction": parameters["tmga_percent"] / 100.0,
            "tmal_fraction": parameters["tmal_percent"] / 100.0,
            "duration_min": parameters["duration_min"],
        }

    def reset_defaults(self):
        for key, value in self.DEFAULTS.items():
            self.set_parameter_value(key, value)
        self.set_validation_message("Default inputs restored.")
        self.append_activity("Process inputs reset to application defaults.")

    def reset_simulation(self):
        if self.simulation_running:
            return
        self.current_results = None
        self.current_parameters = None
        self.update_metric_cards(None)
        self.render_empty_charts()
        self.export_button.configure(state=tk.DISABLED)
        self.set_status("READY")
        self.update_details()
        self.append_activity("Previous simulation results cleared.")

    def toggle_sidebar(self):
        if self.sidebar_visible:
            self.sidebar.grid_remove()
            self.sidebar_toggle_button.configure(text="Show inputs")
            self.sidebar_visible = False
        else:
            self.sidebar.grid()
            self.sidebar_toggle_button.configure(text="Hide inputs")
            self.sidebar_visible = True

    def run_simulation(self):
        if self.simulation_running:
            return
        parameters = self.capture_parameters()
        if parameters is None:
            self.append_activity("Run blocked: one or more inputs failed validation.")
            return

        self.simulation_running = True
        self.current_results = None
        self.current_parameters = None
        self.update_metric_cards(None)
        self.render_empty_charts()
        self.run_button.configure(state=tk.DISABLED)
        self.reset_run_button.configure(state=tk.DISABLED)
        self.export_button.configure(state=tk.DISABLED)
        self.set_status("RUNNING")
        self.update_details()
        self.append_activity(
            "Simulation started with "
            f"{parameters['temperature_c']} °C, {parameters['flow_sccm']} sccm, "
            f"TMGa {parameters['tmga_fraction']:.0%}, "
            f"TMAl {parameters['tmal_fraction']:.0%}, "
            f"{parameters['duration_min']} min."
        )
        thread = threading.Thread(target=self.simulate, args=(parameters,), daemon=True)
        thread.start()

    def set_status(self, status):
        styles = {
            "READY": ("#ECFDF3", COLORS["success"]),
            "RUNNING": ("#EFF6FF", COLORS["accent"]),
            "COMPLETE": ("#ECFDF3", COLORS["success"]),
            "ERROR": ("#FEF2F2", COLORS["error"]),
        }
        background, foreground = styles[status]
        self.status_chip.configure(
            text=f"● {status}",
            bg=background,
            fg=foreground,
        )

    def simulate(self, parameters):
        try:
            t, solution = self.solve_odes(
                parameters["temperature_c"] + 273.15,
                parameters["flow_sccm"],
                parameters["tmga_fraction"],
                parameters["tmal_fraction"],
                parameters["duration_min"] * 60,
            )
            results = {
                "t": t,
                "T": solution[:, 0] - 273.15,
                "P": solution[:, 1] / 133.322,
                "thick_tmga": solution[:, 2] * 1e6,
                "thick_tmal": solution[:, 3] * 1e6,
                "thick_ash3": solution[:, 4] * 1e6,
            }
        except Exception as error:
            if self.closing:
                return
            try:
                self.root.after(0, self.handle_simulation_error, str(error))
            except tk.TclError:
                return
            return
        if self.closing:
            return
        try:
            self.root.after(0, self.handle_simulation_complete, results, parameters)
        except tk.TclError:
            return

    def handle_simulation_complete(self, results, parameters):
        self.current_results = results
        self.current_parameters = parameters
        self.simulation_running = False
        self.plot_results()
        self.update_metric_cards(results)
        self.run_button.configure(state=tk.NORMAL)
        self.reset_run_button.configure(state=tk.NORMAL)
        self.export_button.configure(state=tk.NORMAL)
        self.set_status("COMPLETE")
        self.update_details()
        self.append_activity(
            "Simulation completed. Outputs are modeled values, not measurements."
        )

    def handle_simulation_error(self, error):
        self.simulation_running = False
        self.run_button.configure(state=tk.NORMAL)
        self.reset_run_button.configure(state=tk.NORMAL)
        self.set_status("ERROR")
        self.update_details()
        self.append_activity(f"Simulation failed: {error}")
        messagebox.showerror("Simulation failed", error, parent=self.root)

    def update_metric_cards(self, results):
        if results is None:
            for key in self.metric_values:
                self.metric_values[key].set("—")
                self.metric_details[key].set("Waiting for simulation")
            return

        total = (
            results["thick_tmga"][-1]
            + results["thick_tmal"][-1]
            + results["thick_ash3"][-1]
        )
        duration_min = results["t"][-1] / 60
        average_rate = total / duration_min if duration_min else 0.0
        self.metric_values["temperature"].set(f"{results['T'][-1]:.1f}")
        self.metric_details["temperature"].set(
            f"Simulated final value · setpoint {self.current_parameters['temperature_c']} °C"
        )
        self.metric_values["pressure"].set(f"{results['P'][-1]:.2f}")
        self.metric_details["pressure"].set("Simulated final chamber pressure")
        self.metric_values["thickness"].set(f"{total:.3f}")
        self.metric_details["thickness"].set("Sum of modeled precursor thickness")
        self.metric_values["growth"].set(f"{average_rate:.4f}")
        self.metric_details["growth"].set("Average over the modeled run duration")

    def on_chart_hover(self, key, event):
        axes = self.chart_axes.get(key, {})
        for axis in axes.values():
            annotation = self.chart_annotations.get(key, {}).get(axis)
            if annotation is None:
                continue
            annotation.set_visible(False)
            if event.inaxes is not axis or event.xdata is None:
                continue
            for line in axis.lines:
                if line.get_label() == "Setpoint":
                    continue
                contains, details = line.contains(event)
                indices = details.get("ind", [])
                if contains and len(indices):
                    index = int(indices[0])
                    x_values = np.asarray(line.get_xdata())
                    y_values = np.asarray(line.get_ydata())
                    annotation.xy = (x_values[index], y_values[index])
                    annotation.set_text(
                        f"{line.get_label()}\n"
                        f"{x_values[index]:.2f}, {y_values[index]:.4g}"
                    )
                    annotation.set_visible(True)
                    break
        self.chart_canvases[key].draw_idle()

    def plot_results(self):
        if self.current_results is None:
            self.render_empty_charts()
            return
        results = self.current_results
        t_min = results["t"] / 60
        total = (
            results["thick_tmga"]
            + results["thick_tmal"]
            + results["thick_ash3"]
        )
        growth = np.gradient(total, t_min)
        setpoint = self.current_parameters["temperature_c"]

        for key, figure in self.chart_figures.items():
            figure.clear()
            if key == "overview":
                axes_list = [
                    figure.add_subplot(2, 2, index)
                    for index in range(1, 5)
                ]
                axes = dict(zip(
                    ("thickness", "growth", "temperature", "pressure"),
                    axes_list,
                ))
            else:
                axes = {key: figure.add_subplot(111)}

            for chart_name, axis in axes.items():
                self.draw_chart(
                    axis,
                    chart_name,
                    t_min,
                    total,
                    growth,
                    setpoint,
                    results,
                )
            self.chart_axes[key] = axes
            self.chart_annotations[key] = {}
            for axis in axes.values():
                annotation = axis.annotate(
                    "",
                    xy=(0, 0),
                    xytext=(12, 12),
                    textcoords="offset points",
                    bbox={
                        "boxstyle": "round,pad=0.35",
                        "fc": "#FFFFFF",
                        "ec": COLORS["border"],
                        "alpha": 0.98,
                    },
                    arrowprops={"arrowstyle": "->", "color": COLORS["muted"]},
                )
                annotation.set_visible(False)
                self.chart_annotations[key][axis] = annotation
            self.adjust_chart_layout(figure, key)
            self.chart_canvases[key].draw_idle()

    def draw_chart(self, axis, key, t_min, total, growth, setpoint, results):
        axis.set_facecolor(COLORS["surface"])
        axis.grid(True, color=COLORS["grid"], linewidth=0.8)
        axis.tick_params(colors=COLORS["muted"], labelsize=8)
        for spine in axis.spines.values():
            spine.set_color(COLORS["border"])

        axis.set_xlabel("Time (min)", color=COLORS["muted"], fontsize=9)
        if key == "thickness":
            axis.plot(
                t_min, total, color=COLORS["blue"], linewidth=2.2,
                label="Total film",
            )
            axis.plot(
                t_min, results["thick_tmga"], color=COLORS["teal"],
                linewidth=1.6, label="TMGa",
            )
            axis.plot(
                t_min, results["thick_tmal"], color=COLORS["violet"],
                linewidth=1.6, label="TMAl",
            )
            axis.plot(
                t_min, results["thick_ash3"], color=COLORS["amber"],
                linewidth=1.6, label="AsH₃",
            )
            axis.set_title("Film thickness evolution", color=COLORS["text"],
                           fontsize=11, fontweight="bold", loc="left")
            axis.set_ylabel("Thickness (µm)", color=COLORS["muted"], fontsize=9)
        elif key == "growth":
            axis.plot(
                t_min, growth, color=COLORS["violet"], linewidth=2.2,
                label="Derived total growth rate",
            )
            axis.set_title("Growth rate", color=COLORS["text"],
                           fontsize=11, fontweight="bold", loc="left")
            axis.set_ylabel("Growth rate (µm/min)", color=COLORS["muted"], fontsize=9)
        elif key == "temperature":
            axis.plot(
                t_min, results["T"], color=COLORS["blue"], linewidth=2.2,
                label="Modeled chamber temperature",
            )
            axis.axhline(
                setpoint,
                color=COLORS["amber"],
                linewidth=1.4,
                linestyle="--",
                label="Setpoint",
            )
            axis.set_title("Chamber temperature", color=COLORS["text"],
                           fontsize=11, fontweight="bold", loc="left")
            axis.set_ylabel("Temperature (°C)", color=COLORS["muted"], fontsize=9)
        else:
            axis.plot(
                t_min, results["P"], color=COLORS["teal"], linewidth=2.2,
                label="Modeled chamber pressure",
            )
            axis.set_title("Chamber pressure", color=COLORS["text"],
                           fontsize=11, fontweight="bold", loc="left")
            axis.set_ylabel("Pressure (Torr)", color=COLORS["muted"], fontsize=9)
        axis.legend(
            frameon=False,
            fontsize=8,
            labelcolor=COLORS["muted"],
            loc="best",
        )

    def update_details(self):
        if not hasattr(self, "detail_vars"):
            return
        values = self.validated_values
        as_percent = 100 - values["tmga_percent"] - values["tmal_percent"]
        self.detail_vars["temperature"].set(f"{values['temperature_c']} °C")
        self.detail_vars["flow"].set(f"{values['flow_sccm']} sccm · recorded only")
        self.detail_vars["tmga"].set(f"{values['tmga_percent']}%")
        self.detail_vars["tmal"].set(f"{values['tmal_percent']}%")
        self.detail_vars["ash3"].set(f"{as_percent}% · calculated remainder")
        self.detail_vars["duration"].set(f"{values['duration_min']} min")
        self.detail_vars["validation"].set(self.validation_var.get())
        state = "Running" if self.simulation_running else (
            "Complete" if self.current_results is not None else "Waiting"
        )
        self.detail_vars["run_state"].set(state)

        if self.current_results is None:
            for key in (
                "final_temperature",
                "final_pressure",
                "total_thickness",
                "average_rate",
                "samples",
            ):
                self.detail_vars[key].set("Waiting for simulation")
            return

        results = self.current_results
        total = (
            results["thick_tmga"][-1]
            + results["thick_tmal"][-1]
            + results["thick_ash3"][-1]
        )
        duration = results["t"][-1] / 60
        self.detail_vars["final_temperature"].set(f"{results['T'][-1]:.3f} °C")
        self.detail_vars["final_pressure"].set(f"{results['P'][-1]:.4f} Torr")
        self.detail_vars["total_thickness"].set(f"{total:.6f} µm")
        self.detail_vars["average_rate"].set(
            f"{total / duration:.6f} µm/min" if duration else "Not available"
        )
        self.detail_vars["samples"].set(f"{len(results['t'])} time points")

    def append_activity(self, message):
        if not hasattr(self, "activity_text"):
            return
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.activity_text.configure(state=tk.NORMAL)
        self.activity_text.insert(tk.END, f"{timestamp}  {message}\n")
        lines = int(self.activity_text.index("end-1c").split(".")[0])
        if lines > 201:
            self.activity_text.delete("1.0", f"{lines - 200}.0")
        self.activity_text.see(tk.END)
        self.activity_text.configure(state=tk.DISABLED)

    def save_configuration(self):
        parameters = self.capture_parameters()
        if parameters is None:
            self.append_activity("Configuration save blocked by invalid input.")
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save simulation configuration",
            defaultextension=".json",
            filetypes=(("JSON configuration", "*.json"),),
            initialfile="mocvd_configuration.json",
        )
        if not path:
            return
        payload = {
            "application": "MOCVD Process Simulator",
            "saved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "parameters": parameters,
            "model_note": (
                "Gas flow is recorded but not used by the current calculation."
            ),
        }
        try:
            with open(path, "w", encoding="utf-8") as configuration:
                json.dump(payload, configuration, indent=2)
        except OSError as error:
            messagebox.showerror(
                "Configuration could not be saved",
                str(error),
                parent=self.root,
            )
            return
        self.append_activity(f"Configuration saved to {path}.")
        messagebox.showinfo(
            "Configuration saved",
            f"Saved input configuration to:\n{path}",
            parent=self.root,
        )

    def show_settings(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Settings")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.configure(bg=COLORS["surface"])
        body = ttk.Frame(dialog, style="Surface.TFrame", padding=20)
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text="Application settings", style="Section.TLabel").pack(
            anchor="w",
        )
        ttk.Label(
            body,
            text=(
                "Scientific values use the model's native units and are shown "
                "as simulated outputs, not experimental measurements. Gas flow "
                "is recorded but is not used by the current model."
            ),
            style="Muted.TLabel",
            wraplength=390,
            justify=tk.LEFT,
        ).pack(anchor="w", pady=(8, 16))
        ttk.Button(body, text="Close", command=dialog.destroy).pack(anchor="e")
        dialog.update_idletasks()
        dialog.geometry(f"+{self.root.winfo_rootx() + 180}+{self.root.winfo_rooty() + 150}")

    def show_help(self):
        messagebox.showinfo(
            "Quick guide",
            "1. Set the process inputs in the left panel.\n"
            "2. Check the displayed ranges and precursor composition.\n"
            "3. Run the simulation and inspect the chart tabs.\n"
            "4. Review Process details for inputs, assumptions, and limitations.\n"
            "5. Export the PDF report when results are available.\n\n"
            "Gas flow is recorded but is not used by the current model.",
            parent=self.root,
        )

    def show_about(self):
        messagebox.showinfo(
            "About MOCVD Process Simulator",
            "MOCVD Process Simulator\n"
            "Interactive simplified process model and reporting interface.\n\n"
            "All displayed process values are simulated, not measured.",
            parent=self.root,
        )

    def close(self):
        self.closing = True
        self.root.destroy()

    def select_pdf_report_path(self):
        if self.current_results is None or self.current_parameters is None:
            messagebox.showwarning(
                "No simulation results",
                "Run a simulation before exporting a report.",
                parent=self.root,
            )
            return None
        initial_name = f"MOCVD_Simulation_{datetime.now():%Y%m%d_%H%M%S}.pdf"
        return filedialog.asksaveasfilename(
            parent=self.root,
            title="Save MOCVD simulation report",
            defaultextension=".pdf",
            filetypes=(("PDF files", "*.pdf"),),
            initialfile=initial_name,
        )

    def export_pdf_report(self):
        path = self.select_pdf_report_path()
        if not path:
            return
        if not self.save_pdf_report(path):
            return
        self.append_activity(f"PDF report exported to {path}.")
        messagebox.showinfo(
            "PDF report saved",
            f"Report saved to:\n{path}",
            parent=self.root,
        )

    def save_pdf_report(self, path):
        try:
            self.write_pdf_report(path)
        except (OSError, ValueError, RuntimeError) as error:
            messagebox.showerror("PDF export failed", str(error), parent=self.root)
            return False
        return True

    def write_pdf_report(self, path):
        results = self.current_results
        parameters = self.current_parameters
        if results is None or parameters is None:
            raise ValueError("No completed simulation is available to export.")

        total = (
            results["thick_tmga"][-1]
            + results["thick_tmal"][-1]
            + results["thick_ash3"][-1]
        )
        duration_min = results["t"][-1] / 60
        as_fraction = 1 - parameters["tmga_fraction"] - parameters["tmal_fraction"]
        report_figure = Figure(
            figsize=(8.27, 11.69),
            dpi=150,
            facecolor=COLORS["surface"],
        )
        report_axis = report_figure.add_subplot(111)
        report_axis.axis("off")
        report_axis.text(
            0.06, 0.95, "MOCVD Simulation Report",
            fontsize=20, fontweight="bold", color=COLORS["text"], va="top",
        )
        report_axis.text(
            0.06, 0.91, f"Generated: {datetime.now():%Y-%m-%d %H:%M:%S}",
            fontsize=9, color=COLORS["muted"], va="top",
        )
        report_axis.text(
            0.06, 0.84, "Input parameters",
            fontsize=13, fontweight="bold", color=COLORS["text"], va="top",
        )
        report_axis.text(
            0.08, 0.80,
            f"Temperature setpoint: {parameters['temperature_c']} °C\n"
            f"Total gas flow: {parameters['flow_sccm']} sccm (recorded only; unused by model)\n"
            f"TMGa fraction: {parameters['tmga_fraction']:.1%}\n"
            f"TMAl fraction: {parameters['tmal_fraction']:.1%}\n"
            f"AsH₃ remainder: {as_fraction:.1%}\n"
            f"Simulation duration: {parameters['duration_min']} min",
            fontsize=10, color=COLORS["text"], linespacing=1.7, va="top",
        )
        report_axis.text(
            0.06, 0.61, "Modeled outputs",
            fontsize=13, fontweight="bold", color=COLORS["text"], va="top",
        )
        report_axis.text(
            0.08, 0.57,
            f"Final chamber temperature: {results['T'][-1]:.4f} °C\n"
            f"Final chamber pressure: {results['P'][-1]:.4f} Torr\n"
            f"TMGa modeled thickness: {results['thick_tmga'][-1]:.6f} µm\n"
            f"TMAl modeled thickness: {results['thick_tmal'][-1]:.6f} µm\n"
            f"AsH₃ modeled thickness: {results['thick_ash3'][-1]:.6f} µm\n"
            f"Total modeled thickness: {total:.6f} µm\n"
            f"Average modeled growth rate: {total / duration_min:.6f} µm/min",
            fontsize=10, color=COLORS["text"], linespacing=1.7, va="top",
        )
        report_axis.text(
            0.06, 0.30,
            "Scientific interpretation: all outputs are simulated, not experimentally "
            "measured. This is a simplified, unvalidated ODE model. Gas flow is recorded "
            "but is not used in the current calculation. Treat results as illustrative, "
            "not as production process predictions.",
            fontsize=9, color=COLORS["muted"], wrap=True, va="top",
        )

        with PdfPages(path) as pdf:
            metadata = pdf.infodict()
            metadata["Title"] = "MOCVD Simulation Report"
            metadata["Subject"] = "Input parameters, modeled results, and process charts"
            pdf.savefig(report_figure)
            pdf.savefig(self.chart_figures["overview"])

    def solve_odes(self, T_setpoint, total_flow, tmga_frac, tmal_frac, t_end):
        """Solve the simplified reactor ODE model."""
        t = np.linspace(0, t_end, 150)
        state0 = [298, 101325, 0, 0, 0]

        def derivatives(state, time_value):
            T, P, thick_tmga, thick_tmal, thick_ash3 = state
            Ea_tmga, Ea_tmal, Ea_ash3 = 75000, 85000, 70000
            A_tmga, A_tmal, A_ash3 = 1e10, 5e9, 2e10
            R = 8.314

            tau_T = 100
            dT_dt = (T_setpoint - T) / tau_T if T < T_setpoint else -0.5

            P_target = 5000
            tau_P = 200
            dP_dt = (P_target - P) / tau_P

            if T < 450:
                growth_tmga = growth_tmal = growth_ash3 = 0.01
            else:
                k_tmga = A_tmga * np.exp(-Ea_tmga / (R * T))
                k_tmal = A_tmal * np.exp(-Ea_tmal / (R * T))
                k_ash3 = A_ash3 * np.exp(-Ea_ash3 / (R * T))

                growth_tmga = k_tmga * P / 101325 * tmga_frac * 100
                growth_tmal = k_tmal * P / 101325 * tmal_frac * 100
                growth_ash3 = k_ash3 * P / 101325 * (1 - tmga_frac - tmal_frac) * 100

                if T > 723:
                    growth_tmga = min(growth_tmga, 100)
                    growth_tmal = min(growth_tmal, 100)
                    growth_ash3 = min(growth_ash3, 100)

            dthick_tmga = growth_tmga * 1e-9 / 60
            dthick_tmal = growth_tmal * 1e-9 / 60
            dthick_ash3 = growth_ash3 * 1e-9 / 60
            return [dT_dt, dP_dt, dthick_tmga, dthick_tmal, dthick_ash3]

        solution = odeint(derivatives, state0, t)
        return t, solution


if __name__ == "__main__":
    root = tk.Tk()
    app = InteractiveMOCVDGUI(root)
    root.mainloop()

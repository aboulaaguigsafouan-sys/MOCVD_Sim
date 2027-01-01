"""Interactive, educational MOCVD batch simulator."""

from dataclasses import asdict
import json
import queue
import threading
from datetime import datetime
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

import numpy as np
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.patches import Circle

from mocvd_model import MATERIALS, MOCVDParameters, simulate, validate_parameters


COLORS = {
    "background": "#F5F6F8",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "text": "#172033",
    "muted": "#7A8495",
    "accent": "#3478F6",
    "success": "#16A34A",
    "warning": "#B45309",
    "error": "#DC2626",
    "border": "#E8EBF0",
    "grid": "#EDF0F4",
    "blue": "#3478F6",
    "teal": "#159C89",
    "violet": "#8255E8",
    "amber": "#E99A35",
}
LIGHT_COLORS = dict(COLORS)

DARK_COLORS = {
    "background": "#0F131A",
    "surface": "#171D27",
    "surface_alt": "#1D2531",
    "text": "#E8ECF2",
    "muted": "#9AA6B8",
    "accent": "#78A9FF",
    "success": "#4ADE80",
    "warning": "#FBBF24",
    "error": "#F87171",
    "border": "#2B3544",
    "grid": "#293342",
    "blue": "#78A9FF",
    "teal": "#4CC9B0",
    "violet": "#B49AFF",
    "amber": "#F6B96B",
}

SLIDER_HELP = {
    "temperature_c": "Wafer growth setpoint. Each material preset has a nominal starting point.",
    "pressure_torr": "Reactor pressure setpoint. The model uses a simplified pressure response.",
    "total_flow_slm": "Total carrier/process flow used by the simplified transport response.",
    "v_iii_ratio": "Group-V to group-III molar feed ratio.",
    "duration_min": "Modeled precursor exposure time for this single layer.",
    "rotation_rpm": "Carrier rotation speed; represented by a simplified mixing factor.",
    "al_feed_percent": "Al precursor share of the group-III feed for AlGaN or AlGaAs.",
    "in_feed_percent": "In precursor share of the group-III feed for InGaN.",
    "doping_log10_cm3": "Log10 target concentration. The reported incorporation is approximate.",
    "center_to_edge_delta_t_c": "Assumed center-to-edge wafer temperature difference.",
    "flow_edge_drop_percent": "Assumed radial reduction in precursor delivery toward the wafer edge.",
    "wafer_to_wafer_sigma_percent": "Standard deviation applied to wafer means in a batch.",
    "defect_density_cm2": "Assumed defect density used in the Poisson die-yield estimate.",
    "die_area_mm2": "Device footprint used to estimate gross die and defect-limited yield.",
    "thickness_tolerance_percent": "Allowed thickness deviation for the heuristic yield calculation.",
    "edge_exclusion_mm": "Non-usable rim removed from die-count and wafer-map estimates.",
    "ramp_rate_c_min": "Linear wafer-temperature ramp used at the start of the modeled exposure.",
}

MATERIAL_SUBSTRATES = {
    name: preset.substrates for name, preset in MATERIALS.items()
}

SLIDERS = {
    "temperature_c": ("Growth temperature", 400, 1250, 1, "°C"),
    "pressure_torr": ("Chamber pressure", 10, 760, 1, "Torr"),
    "total_flow_slm": ("Total carrier / process flow", 1, 100, 0.5, "slm"),
    "v_iii_ratio": ("V/III molar ratio", 1, 10000, 25, ""),
    "duration_min": ("Growth duration", 1, 240, 1, "min"),
    "rotation_rpm": ("Carrier rotation", 0, 120, 1, "rpm"),
    "al_feed_percent": ("Al precursor share", 0, 100, 1, "%"),
    "in_feed_percent": ("In precursor share", 0, 100, 1, "%"),
    "doping_log10_cm3": ("Dopant target log10", 14, 21, 0.1, "log₁₀(cm⁻³)"),
    "center_to_edge_delta_t_c": ("Center-to-edge ΔT", 0, 40, 0.5, "°C"),
    "flow_edge_drop_percent": ("Radial flow drop", 0, 30, 0.5, "%"),
    "wafer_to_wafer_sigma_percent": ("Wafer-to-wafer σ", 0, 10, 0.1, "%"),
    "defect_density_cm2": ("Defect density", 0, 100, 0.1, "cm⁻²"),
    "die_area_mm2": ("Device die area", 0.1, 100, 0.1, "mm²"),
    "thickness_tolerance_percent": ("Thickness tolerance", 0.1, 50, 0.1, "%"),
    "edge_exclusion_mm": ("Wafer edge exclusion", 0, 20, 0.5, "mm"),
    "ramp_rate_c_min": ("Temperature ramp rate", 1, 250, 1, "°C/min"),
}

NUMERIC_DEFAULTS = asdict(MOCVDParameters())


class Tooltip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.window = None
        self.after_id = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _schedule(self, event=None):
        self.after_id = self.widget.after(500, self._show)

    def _show(self):
        if self.window is not None or not self.widget.winfo_exists():
            return
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.wm_geometry(f"+{x}+{y}")
        tk.Label(
            self.window,
            text=self.text,
            justify=tk.LEFT,
            wraplength=300,
            bg="#172033",
            fg="#FFFFFF",
            padx=10,
            pady=7,
            font=("Segoe UI", 9),
        ).pack()

    def _hide(self, event=None):
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
            self.after_id = None
        if self.window is not None:
            self.window.destroy()
            self.window = None


class ModernDropdown(ttk.Combobox):
    def __init__(self, parent, variable, values, width=220):
        self.values = tuple(values)
        super().__init__(
            parent,
            textvariable=variable,
            values=self.values,
            width=max(10, width // 8),
            height=8,
            state="readonly",
            style="Studio.TCombobox",
        )

    def configure(self, cnf=None, **kwargs):
        if "values" in kwargs:
            self.values = tuple(kwargs["values"])
        if "state" in kwargs:
            if kwargs["state"] == tk.NORMAL:
                kwargs["state"] = "readonly"
        super().configure(cnf, **kwargs)


class ModernSlider(tk.Canvas):
    def __init__(self, parent, variable, minimum, maximum, step, command):
        super().__init__(
            parent,
            height=32,
            bg=COLORS["surface"],
            highlightthickness=0,
            cursor="hand2",
            takefocus=True,
        )
        self.variable = variable
        self.minimum = float(minimum)
        self.maximum = float(maximum)
        self.step = float(step)
        self.command = command
        self.enabled = True
        self.hovered = False
        self.variable.trace_add("write", self._value_changed)
        self.bind("<Configure>", self._draw)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_pointer)
        self.bind("<B1-Motion>", self._on_pointer)
        self.bind("<Left>", lambda event: self._adjust(-1))
        self.bind("<Right>", lambda event: self._adjust(1))
        self.bind("<FocusIn>", self._draw)
        self.bind("<FocusOut>", self._draw)
        self._draw()

    def configure(self, cnf=None, **kwargs):
        state = kwargs.pop("state", None)
        if state is not None:
            self.enabled = state != tk.DISABLED
            self.configure(cursor="hand2" if self.enabled else "arrow")
            self._draw()
        if cnf is None and not kwargs:
            return super().configure()
        return super().configure(cnf, **kwargs)

    config = configure

    def _value_changed(self, *args):
        self._draw()

    def _normalized(self):
        try:
            value = float(self.variable.get())
        except (ValueError, tk.TclError):
            value = self.minimum
        return min(1.0, max(0.0, (value - self.minimum) / (self.maximum - self.minimum)))

    def _draw(self, event=None):
        self.delete("all")
        width = max(self.winfo_width(), 100)
        left, right, y = 10, width - 10, max(self.winfo_height() / 2, 16)
        position = left + self._normalized() * (right - left)
        track_width = 7 if self.hovered else 6
        active_color = COLORS["accent"] if self.enabled else COLORS["muted"]
        self.create_line(
            left, y, right, y, fill=COLORS["border"], width=track_width,
            capstyle=tk.ROUND,
        )
        self.create_line(
            left, y, position, y, fill=active_color, width=track_width,
            capstyle=tk.ROUND,
        )
        self.create_oval(
            position - 9,
            y - 9,
            position + 9,
            y + 9,
            fill=COLORS["surface"],
            outline=COLORS["accent"] if self.enabled else COLORS["muted"],
            width=3 if self.focus_get() is self or self.hovered else 2,
        )

    def _on_enter(self, event=None):
        self.hovered = True
        self._draw()

    def _on_leave(self, event=None):
        self.hovered = False
        self._draw()

    def _set_from_x(self, x):
        if not self.enabled:
            return
        left, right = 10.0, max(self.winfo_width() - 10.0, 11.0)
        fraction = min(1.0, max(0.0, (x - left) / (right - left)))
        raw_value = self.minimum + fraction * (self.maximum - self.minimum)
        value = round(raw_value / self.step) * self.step
        value = min(self.maximum, max(self.minimum, value))
        self.variable.set(value)
        self.command(str(value))

    def _on_pointer(self, event):
        self.focus_set()
        self._set_from_x(event.x)

    def _adjust(self, direction):
        if not self.enabled:
            return
        value = float(self.variable.get()) + direction * self.step
        value = min(self.maximum, max(self.minimum, value))
        self.variable.set(value)
        self.command(str(value))


class MOCVDSimulatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("MOCVD Studio 2.0")
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        window_width = min(1700, max(900, screen_width - 40))
        window_height = min(1000, max(360, screen_height - 160))
        root.geometry(
            f"{window_width}x{window_height}"
        )
        root.minsize(
            min(900, screen_width - 20),
            min(460, max(360, screen_height - 160)),
        )
        root.configure(bg=COLORS["background"])

        self.input_vars = {}
        self.input_scales = {}
        self.input_scale_widgets = {}
        self.input_entries = {}
        self.input_combos = {}
        self.results = None
        self.parameters = None
        self.running = False
        self.closing = False
        self.simulation_queue = queue.Queue()
        self.simulation_poll_after_id = None
        self.chart_figures = {}
        self.chart_canvases = {}
        self.wafer_map_resize_connection = None
        self.logo_canvas = None
        self.input_group_contents = {}
        self.input_group_descriptions = {}
        self.input_group_buttons = {}
        self.group_states = {}
        self.theme_name = "light"
        self.status = "READY"
        self.status_animation = 0
        self.status_after_id = None
        self.sidebar_visible = True
        self.last_run_at = None
        self.current_page = "overview"
        self.hover_connections = []
        self.details_text = None
        self.details_content = (
            "Run a simulation to see inputs, modeled outputs, and assumptions."
        )
        self.details_window = None

        self._setup_styles()
        self._build_layout()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._set_status("READY")

    def _setup_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=COLORS["background"])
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
            font=("Segoe UI", 8),
        )
        style.configure(
            "Section.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "PageTitle.TLabel",
            background=COLORS["background"],
            foreground=COLORS["text"],
            font=("Segoe UI", 17, "bold"),
        )
        style.configure(
            "TButton",
            padding=(10, 7),
            background=COLORS["surface"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            font=("Segoe UI", 9),
        )
        style.map(
            "TButton",
            background=[("active", COLORS["surface_alt"]), ("disabled", COLORS["surface_alt"])],
            foreground=[("disabled", COLORS["muted"])],
        )
        style.configure(
            "Accent.TButton",
            padding=(12, 10),
            background=COLORS["accent"],
            foreground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
            focusthickness=0,
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#1D4ED8"), ("disabled", "#94A3B8")],
        )
        style.configure(
            "TEntry",
            padding=(7, 5),
            fieldbackground=COLORS["surface"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            insertcolor=COLORS["accent"],
        )
        style.map(
            "TEntry",
            bordercolor=[("focus", COLORS["accent"])],
            fieldbackground=[("disabled", COLORS["surface_alt"])],
        )
        style.configure(
            "TScale",
            background=COLORS["surface"],
            troughcolor=COLORS["surface_alt"],
            sliderthickness=13,
        )
        style.configure(
            "TScrollbar",
            background=COLORS["surface_alt"],
            troughcolor=COLORS["surface"],
            bordercolor=COLORS["surface"],
            arrowcolor=COLORS["muted"],
        )
        style.configure(
            "TNotebook",
            background=COLORS["surface"],
            bordercolor=COLORS["border"],
            tabmargins=(0, 0, 0, 0),
        )
        style.configure(
            "TNotebook.Tab",
            padding=(15, 9),
            background=COLORS["surface_alt"],
            foreground=COLORS["muted"],
            font=("Segoe UI", 9),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", COLORS["surface"])],
            foreground=[("selected", COLORS["accent"])],
            expand=[("selected", (0, 0, 0, 1))],
        )
        style.configure(
            "Studio.TCombobox",
            padding=(10, 8),
            arrowsize=16,
            fieldbackground=COLORS["surface"],
            background=COLORS["surface"],
            foreground=COLORS["text"],
            arrowcolor=COLORS["accent"],
            bordercolor=COLORS["border"],
        )
        style.map(
            "Studio.TCombobox",
            fieldbackground=[
                ("readonly", COLORS["surface"]),
                ("disabled", COLORS["surface_alt"]),
            ],
            foreground=[("disabled", COLORS["muted"])],
            arrowcolor=[
                ("active", COLORS["blue"]),
                ("disabled", COLORS["muted"]),
            ],
            bordercolor=[("focus", COLORS["accent"])],
        )

    def _build_layout(self):
        self.body = tk.Frame(self.root, bg=COLORS["background"])
        self.body.pack(fill=tk.BOTH, expand=True)
        self.sidebar = tk.Frame(
            self.body,
            bg=COLORS["surface"],
            width=232,
            highlightthickness=0,
            highlightbackground=COLORS["border"],
        )
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y)
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        self.workspace = tk.Frame(self.body, bg=COLORS["background"])
        self.workspace.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._build_topbar()
        self._build_workspace()
        self.root.bind("<Configure>", self._on_root_resize, add="+")
        self.root.bind_all("<MouseWheel>", self._on_mousewheel, add="+")
        self._on_root_resize()

    def _build_sidebar(self):
        brand = tk.Frame(self.sidebar, bg=COLORS["surface"])
        brand.pack(fill=tk.X, padx=18, pady=(22, 30))
        mark = tk.Canvas(
            brand, width=38, height=38, bg=COLORS["surface"], highlightthickness=0,
        )
        mark.pack(side=tk.LEFT, padx=(0, 10))
        mark.create_oval(2, 2, 36, 36, fill="#EEF3FF", outline="")
        mark.create_line(10, 27, 19, 10, 28, 27, fill=COLORS["accent"], width=2.5)
        self.logo_canvas = mark
        brand_text = tk.Frame(brand, bg=COLORS["surface"])
        brand_text.pack(side=tk.LEFT)
        tk.Label(
            brand_text,
            text="MOCVD\nSTUDIO 2.0",
            justify=tk.LEFT,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")
        tk.Label(
            brand_text,
            text="GROWTH WORKSTATION",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 7, "bold"),
        ).pack(anchor="w", pady=(3, 0))
        tk.Label(
            self.sidebar,
            text="WORKSPACE",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=22, pady=(0, 8))
        self.navigation_buttons = {}
        nav_items = (
            ("overview", "Overview", "◉"),
            ("wafer", "Wafer Analysis", "◌"),
            ("materials", "Materials & Chemistry", "◇"),
            ("process", "Process Parameters", "☷"),
            ("yield", "Yield & Production", "▤"),
        )
        self.navigation_labels = {}
        for key, title, icon in nav_items:
            button = tk.Button(
                self.sidebar,
                text=f"{icon}   {title}",
                anchor="w",
                relief=tk.FLAT,
                bd=0,
                padx=13,
                pady=10,
                bg=COLORS["surface"],
                fg=COLORS["muted"],
                activebackground=COLORS["surface_alt"],
                activeforeground=COLORS["text"],
                font=("Segoe UI", 9),
                cursor="hand2",
                command=lambda page=key: self._show_page(page),
            )
            button.pack(fill=tk.X, padx=10, pady=2)
            self.navigation_buttons[key] = button
            self.navigation_labels[key] = (title, icon)
        spacer = tk.Frame(self.sidebar, bg=COLORS["surface"])
        spacer.pack(fill=tk.BOTH, expand=True)
        tk.Frame(self.sidebar, bg=COLORS["border"], height=1).pack(fill=tk.X, padx=16)
        note = tk.Label(
            self.sidebar,
            text="EDUCATIONAL MODEL\nOutputs are estimates, not process recipes.",
            justify=tk.LEFT,
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 8),
            wraplength=190,
        )
        note.pack(anchor="w", padx=20, pady=14)
        self.sidebar_theme_button = tk.Button(
            self.sidebar,
            text="☾   Appearance",
            anchor="w",
            relief=tk.FLAT,
            bd=0,
            padx=13,
            pady=9,
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            activebackground=COLORS["surface_alt"],
            font=("Segoe UI", 9),
            cursor="hand2",
            command=self.toggle_theme,
        )
        self.sidebar_theme_button.pack(fill=tk.X, padx=10, pady=(0, 12))
        self.theme_button = self.sidebar_theme_button

    def _build_topbar(self):
        self.topbar = tk.Frame(
            self.workspace,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        self.topbar.pack(fill=tk.X)
        self.topbar_content = tk.Frame(self.topbar, bg=COLORS["surface"])
        self.topbar_content.pack(fill=tk.X, padx=14, pady=12)
        self.topbar_content.grid_columnconfigure(0, weight=1)
        heading = tk.Frame(self.topbar_content, bg=COLORS["surface"])
        heading.grid(row=0, column=0, sticky="ew", padx=(0, 18))
        self.sidebar_button = self._make_button(
            heading, "☰", self.toggle_sidebar, "quiet",
        )
        self.sidebar_button.pack(side=tk.LEFT, padx=(0, 14))
        title_block = tk.Frame(heading, bg=COLORS["surface"])
        title_block.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.page_title = tk.Label(
            title_block,
            text="Simulation Overview",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 19, "bold"),
        )
        self.page_title.pack(anchor="w")
        self.page_description = tk.Label(
            title_block,
            text="Explore modeled growth behavior, uniformity, and batch performance.",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
            wraplength=600,
        )
        self.page_description.pack(anchor="w", pady=(3, 0))
        self.header_actions = tk.Frame(self.topbar_content, bg=COLORS["surface"])
        self.header_actions.grid(row=0, column=1, sticky="e")
        actions = self.header_actions
        self.status_label = tk.Label(
            actions,
            text="● READY",
            bg=COLORS["surface_alt"],
            fg=COLORS["success"],
            padx=10,
            pady=6,
            font=("Segoe UI", 8, "bold"),
        )
        self.status_label.pack(side=tk.LEFT, padx=(0, 7))
        self.last_run_label = tk.Label(
            actions,
            text="",
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 8),
        )
        self.last_run_label.pack(side=tk.LEFT, padx=(0, 10))
        self.save_button = self._make_button(
            actions, "Save config", self.save_configuration, "quiet",
        )
        self.save_button.pack(side=tk.LEFT, padx=3)
        self.export_button = self._make_button(
            actions, "Export report", self.export_pdf, "secondary",
        )
        self.export_button.configure(state=tk.DISABLED)
        self.export_button.pack(side=tk.LEFT, padx=3)
        self.run_button = self._make_button(
            actions, "▶  Run Simulation", self.run_simulation, "primary",
        )
        self.run_button.pack(side=tk.LEFT, padx=(6, 0))
        self._topbar_compact = None

    def _on_root_resize(self, event=None):
        if event is not None and event.widget is not self.root:
            return
        compact = self.root.winfo_width() < 1160
        if compact != self._topbar_compact:
            self._topbar_compact = compact
            if compact:
                self.header_actions.grid(
                    row=1, column=0, columnspan=2, sticky="e", pady=(8, 0),
                )
            else:
                self.header_actions.grid(row=0, column=1, sticky="e", pady=0)
        self._layout_overview_charts()

    def _make_button(self, parent, text, command, style):
        colors = {
            "primary": (COLORS["accent"], "#FFFFFF", COLORS["accent"]),
            "secondary": (COLORS["surface"], COLORS["text"], COLORS["border"]),
            "quiet": (COLORS["surface"], COLORS["muted"], COLORS["surface"]),
        }
        background, foreground, border = colors[style]
        button = tk.Button(
            parent,
            text=text,
            command=command,
            relief=tk.FLAT,
            bd=0,
            padx=13 if style == "primary" else 10,
            pady=8,
            bg=background,
            fg=foreground,
            activebackground=COLORS["surface_alt"] if style != "primary" else COLORS["blue"],
            activeforeground=foreground,
            font=("Segoe UI", 9, "bold" if style == "primary" else "normal"),
            cursor="hand2",
            highlightthickness=1 if style == "secondary" else 0,
            highlightbackground=border,
            highlightcolor=COLORS["accent"],
        )
        return button

    def _on_mousewheel(self, event):
        for canvas_name in ("overview_canvas", "input_canvas"):
            canvas = getattr(self, canvas_name, None)
            if canvas is None or not canvas.winfo_exists():
                continue
            x0, y0 = canvas.winfo_rootx(), canvas.winfo_rooty()
            x1, y1 = x0 + canvas.winfo_width(), y0 + canvas.winfo_height()
            if x0 <= event.x_root <= x1 and y0 <= event.y_root <= y1:
                canvas.yview_scroll(int(-event.delta / 120), "units")
                return

    def _add_group(self, title, description):
        group = tk.Frame(
            self.input_panel,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        group.grid(
            row=self.group_counter // 2,
            column=self.group_counter % 2,
            sticky="nsew",
            padx=8,
            pady=8,
        )
        self.group_counter += 1
        heading = tk.Frame(group, bg=COLORS["surface"])
        heading.pack(fill=tk.X, padx=15, pady=(14, 4))
        icon = {
            "Material & Wafer": "01",
            "Reactor Configuration": "02",
            "Thermal Conditions": "03",
            "Gas Flow & Chemistry": "04",
            "Alloy Composition & Doping": "05",
            "Uniformity & Yield": "06",
        }.get(title, "•")
        badge = tk.Label(
            heading,
            text=icon,
            bg=COLORS["surface_alt"],
            fg=COLORS["accent"],
            font=("Segoe UI", 10, "bold"),
            padx=7,
            pady=5,
        )
        badge.pack(side=tk.LEFT, padx=(0, 9))
        tk.Label(
            heading,
            text=title,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(
            side=tk.LEFT, anchor="w", fill=tk.X, expand=True,
        )
        toggle = tk.Button(
            heading,
            text="⌃",
            width=3,
            relief=tk.FLAT,
            bd=0,
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            activebackground=COLORS["surface_alt"],
            cursor="hand2",
            command=lambda group_title=title: self._toggle_group(group_title),
        )
        toggle.pack(side=tk.RIGHT)
        description_label = tk.Label(
            group,
            text=description,
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 8),
            wraplength=390,
            justify=tk.LEFT,
        )
        description_label.pack(anchor="w", padx=16, pady=(0, 9))
        content = tk.Frame(group, bg=COLORS["surface"])
        content.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 12))
        self.input_group_contents[title] = content
        self.input_group_descriptions[title] = description_label
        self.input_group_buttons[title] = toggle
        self.group_states[title] = True
        self.current_group_content = content

    def _toggle_group(self, title):
        content = self.input_group_contents[title]
        description = self.input_group_descriptions[title]
        if self.group_states[title]:
            content.pack_forget()
            description.pack_forget()
            self.input_group_buttons[title].configure(text="⌄")
            self.group_states[title] = False
        else:
            description.pack(anchor="w", padx=16, pady=(0, 9))
            content.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 12))
            self.input_group_buttons[title].configure(text="⌃")
            self.group_states[title] = True

    def _add_dropdown(self, key, title, options, initial):
        row = tk.Frame(self.current_group_content, bg=COLORS["surface"])
        row.pack(fill=tk.X, pady=(2, 8))
        label = tk.Label(
            row,
            text=title,
            bg=COLORS["surface"],
            fg=COLORS["muted"],
            font=("Segoe UI", 8),
        )
        label.pack(anchor="w", pady=(0, 4))
        variable = tk.StringVar(value=initial)
        combo = ModernDropdown(row, variable, options)
        combo.pack(fill=tk.X)
        self.input_vars[key] = variable
        self.input_combos[key] = combo
        Tooltip(label, f"Choose the {title.lower()} used by this run.")
        if key == "material":
            combo.bind("<<ComboboxSelected>>", self._on_material_change)

    def _add_slider(self, key, minimum=None, maximum=None, step=None, unit=None):
        if key in SLIDERS:
            title, minimum, maximum, step, unit = SLIDERS[key]
        else:
            title = "Reproducible random seed"
        row = tk.Frame(self.current_group_content, bg=COLORS["surface"])
        row.pack(fill=tk.X, pady=(2, 9))
        top = tk.Frame(row, bg=COLORS["surface"])
        top.pack(fill=tk.X)
        label = tk.Label(
            top, text=title, bg=COLORS["surface"], fg=COLORS["text"],
            font=("Segoe UI", 8, "bold"), anchor="w",
        )
        label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        Tooltip(label, SLIDER_HELP.get(key, "Value used to reproduce the same modeled wafer-to-wafer spread."))
        initial = NUMERIC_DEFAULTS[key] if key in NUMERIC_DEFAULTS else 42
        variable = tk.StringVar(value=self._format_value(initial))
        scale_var = tk.DoubleVar(value=float(initial))
        value_block = tk.Frame(
            top,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        value_block.pack(side=tk.RIGHT)
        entry = ttk.Entry(value_block, textvariable=variable, width=9, justify=tk.RIGHT)
        entry.pack(side=tk.LEFT, padx=(7, 2), pady=2)
        if unit:
            tk.Label(
                value_block,
                text=unit,
                bg=COLORS["surface"],
                fg=COLORS["muted"],
                font=("Segoe UI", 8),
            ).pack(side=tk.LEFT, padx=(0, 7))
        scale = ModernSlider(
            row,
            scale_var,
            minimum,
            maximum,
            step,
            lambda raw, name=key, increment=step: self._on_scale(name, raw, increment),
        )
        scale.pack(fill=tk.X, pady=(5, 0))
        entry.bind(
            "<FocusOut>",
            lambda event, name=key: self._commit_entry(name),
        )
        entry.bind("<Return>", lambda event, name=key: self._commit_entry(name))
        self.input_vars[key] = variable
        self.input_scales[key] = scale_var
        self.input_scale_widgets[key] = scale
        self.input_entries[key] = entry

    @staticmethod
    def _format_value(value):
        if isinstance(value, float) and not value.is_integer():
            return f"{value:.2f}".rstrip("0").rstrip(".")
        return str(int(value)) if isinstance(value, (int, float)) else str(value)

    def _on_scale(self, key, raw, step):
        value = round(float(raw) / step) * step
        self.input_vars[key].set(self._format_value(value))
        self.input_scales[key].set(value)

    def _commit_entry(self, key):
        minimum, maximum, step, _ = SLIDERS.get(
            key, ("", 0, 99999, 1, ""),
        )[1:]
        try:
            value = float(self.input_vars[key].get())
        except ValueError:
            self._set_status("ERROR")
            default = NUMERIC_DEFAULTS.get(key, 42)
            self.input_vars[key].set(self._format_value(default))
            self.input_scales[key].set(float(default))
            return "break"
        if not minimum <= value <= maximum:
            self._set_status("ERROR")
            messagebox.showerror(
                "Input out of range",
                f"Enter a value between {minimum} and {maximum}.",
                parent=self.root,
            )
            value = min(max(value, minimum), maximum)
        value = round(value / step) * step
        self.input_vars[key].set(self._format_value(value))
        self.input_scales[key].set(value)
        return None

    def _on_material_change(self, event=None):
        material = self.input_vars["material"].get()
        substrates = MATERIAL_SUBSTRATES[material]
        substrate_box = self._find_combobox_for("substrate")
        substrate_box.configure(values=substrates)
        if self.input_vars["substrate"].get() not in substrates:
            self.input_vars["substrate"].set(substrates[0])

        feed_descriptions = {
            "GaN": "Select AlGaN/AlGaAs for Al feed, or InGaN for In feed.",
            "AlGaN": "Al feed is enabled; In feed is only available for InGaN.",
            "InGaN": "In feed is enabled; Al feed is only available for AlGaN/AlGaAs.",
            "GaAs": "Select AlGaAs for Al feed, or InGaN for In feed.",
            "AlGaAs": "Al feed is enabled; In feed is only available for InGaN.",
        }
        self.input_group_descriptions["Alloy Composition & Doping"].configure(
            text=feed_descriptions[material],
        )
        al_enabled = material in ("AlGaN", "AlGaAs")
        in_enabled = material == "InGaN"
        if not al_enabled:
            self.input_vars["al_feed_percent"].set("0")
            self.input_scales["al_feed_percent"].set(0)
        if not in_enabled:
            self.input_vars["in_feed_percent"].set("0")
            self.input_scales["in_feed_percent"].set(0)
        self.input_entries["al_feed_percent"].configure(
            state=tk.NORMAL if al_enabled else tk.DISABLED,
        )
        self.input_entries["in_feed_percent"].configure(
            state=tk.NORMAL if in_enabled else tk.DISABLED,
        )
        self.input_scale_widgets["al_feed_percent"].configure(
            state=tk.NORMAL if al_enabled else tk.DISABLED,
        )
        self.input_scale_widgets["in_feed_percent"].configure(
            state=tk.NORMAL if in_enabled else tk.DISABLED,
        )
        self.input_scales["al_feed_percent"].set(
            float(self.input_vars["al_feed_percent"].get())
        )
        self.input_scales["in_feed_percent"].set(
            float(self.input_vars["in_feed_percent"].get())
        )
        temp_defaults = {"GaN": 1050, "AlGaN": 1050, "InGaN": 780, "GaAs": 650, "AlGaAs": 680}
        self.input_vars["temperature_c"].set(str(temp_defaults[material]))
        self.input_scales["temperature_c"].set(temp_defaults[material])

    def _find_combobox_for(self, key):
        return self.input_combos[key]

    def _build_workspace(self):
        self.page_host = tk.Frame(self.workspace, bg=COLORS["background"])
        self.page_host.pack(fill=tk.BOTH, expand=True)
        self.page_frames = {
            key: tk.Frame(self.page_host, bg=COLORS["background"])
            for key in ("overview", "wafer", "materials", "process", "yield")
        }
        self.chart_figures = {}
        self.chart_canvases = {}
        self._build_overview_tab(self.page_frames["overview"])
        self._build_wafer_page(self.page_frames["wafer"])
        self._build_materials_page(self.page_frames["materials"])
        self._build_process_page(self.page_frames["process"])
        self._build_yield_page(self.page_frames["yield"])
        self._show_page("overview")

    def _show_page(self, page):
        metadata = {
            "overview": (
                "Simulation Overview",
                "Explore modeled growth behavior, uniformity, and batch performance.",
            ),
            "wafer": (
                "Wafer Analysis",
                "Inspect the modeled thickness field and wafer-to-wafer variation.",
            ),
            "materials": (
                "Materials & Chemistry",
                "Review preset material properties and estimated solid composition.",
            ),
            "process": (
                "Process Parameters",
                "Configure the material, reactor, thermal, chemistry, and yield assumptions.",
            ),
            "yield": (
                "Yield & Production",
                "Review heuristic yield factors and estimated batch output.",
            ),
        }
        for frame in self.page_frames.values():
            frame.pack_forget()
        self.page_frames[page].pack(fill=tk.BOTH, expand=True)
        self.current_page = page
        self.page_title.configure(text=metadata[page][0])
        self.page_description.configure(text=metadata[page][1])
        for key, button in self.navigation_buttons.items():
            selected = key == page
            button.configure(
                bg=COLORS["surface_alt"] if selected else COLORS["surface"],
                fg=COLORS["accent"] if selected else COLORS["muted"],
                font=("Segoe UI", 9, "bold" if selected else "normal"),
            )

    def _build_overview_tab(self, frame):
        frame.pack_propagate(False)
        scroll_host = tk.Frame(frame, bg=COLORS["background"])
        scroll_host.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)
        self.overview_canvas = tk.Canvas(
            scroll_host,
            bg=COLORS["background"],
            highlightthickness=0,
        )
        self.overview_scrollbar = ttk.Scrollbar(
            scroll_host, orient=tk.VERTICAL, command=self.overview_canvas.yview,
        )
        self.overview_canvas.configure(yscrollcommand=self.overview_scrollbar.set)
        self.overview_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.overview_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        content = tk.Frame(self.overview_canvas, bg=COLORS["background"])
        self.overview_window = self.overview_canvas.create_window(
            (0, 0), window=content, anchor="nw",
        )
        self.overview_content = content
        content.bind("<Configure>", self._update_overview_scrollregion)
        self.overview_canvas.bind(
            "<Configure>", self._resize_overview_content,
        )
        self.kpi_frame = tk.Frame(content, bg=COLORS["background"])
        self.kpi_frame.pack(fill=tk.X, pady=(0, 8))
        for column in range(4):
            self.kpi_frame.grid_columnconfigure(column, weight=1, uniform="kpi")
        self.kpi_vars = {}
        cards = (
            ("thickness", "MEAN FILM THICKNESS", "µm", COLORS["violet"], "↗"),
            ("growth", "MEAN GROWTH RATE", "µm/h", COLORS["blue"], "●"),
            ("yield", "ESTIMATED YIELD", "%", COLORS["teal"], "✓"),
            ("good_die", "ESTIMATED GOOD DIE", "dies", COLORS["amber"], "◇"),
        )
        self.kpi_cards = {}
        for index, (key, label, unit, accent, icon) in enumerate(cards):
            card = tk.Frame(
                self.kpi_frame,
                bg=COLORS["surface"],
                padx=17,
                pady=6,
                highlightthickness=0,
            )
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 10 if index < 3 else 0))
            self.kpi_cards[key] = card
            heading = tk.Frame(card, bg=COLORS["surface"])
            heading.pack(fill=tk.X)
            tk.Label(
                heading, text=label, bg=COLORS["surface"], fg=COLORS["muted"],
                font=("Segoe UI", 8, "bold"),
            ).pack(side=tk.LEFT, anchor="w")
            tk.Label(
                heading, text=icon, bg=COLORS["surface"], fg=accent,
                font=("Segoe UI", 12, "bold"),
            ).pack(side=tk.RIGHT)
            var = tk.StringVar(value="—")
            self.kpi_vars[key] = var
            tk.Label(
                card, textvariable=var, bg=COLORS["surface"], fg=COLORS["text"],
                font=("Segoe UI", 21, "bold"),
            ).pack(anchor="w", pady=(8, 0))
            tk.Label(
                card, text=unit, bg=COLORS["surface"], fg=accent,
                font=("Segoe UI", 8),
            ).pack(anchor="w")

        chart_grid = tk.Frame(content, bg=COLORS["background"])
        chart_grid.pack(fill=tk.BOTH, expand=True)
        self.overview_chart_grid = chart_grid
        self.overview_chart_cards = {}
        chart_specs = (
            ("growth", "Accumulated Film Thickness", "Modeled film growth through the exposure."),
            ("thermal", "Wafer Temperature Profile", "Ramp and modeled wafer setpoint."),
            ("pressure", "Chamber Pressure", "Pressure response during process start-up."),
            ("wafer_line", "Wafer-to-Wafer Thickness", "Individual wafer means and batch average."),
        )
        for key, title, subtitle in chart_specs:
            card = self._build_chart_card(chart_grid, key, title, subtitle)
            self.overview_chart_cards[key] = card
        self._overview_compact = None
        self._layout_overview_charts()
        self.overview_canvas.bind(
            "<Configure>", self._update_overview_scrollbar, add="+",
        )

    def _layout_overview_charts(self):
        if not hasattr(self, "overview_chart_grid"):
            return
        compact = self.root.winfo_width() < 1080
        if compact == self._overview_compact:
            return
        self._overview_compact = compact
        for column in range(4):
            active = not compact or column < 2
            self.kpi_frame.grid_columnconfigure(
                column,
                weight=1 if active else 0,
                uniform="kpi" if active else "",
                minsize=0,
            )
        for index, (key, card) in enumerate(self.kpi_cards.items()):
            columns = 2 if compact else 4
            card.grid(
                row=index // columns,
                column=index % columns,
                sticky="nsew",
                padx=(0, 8 if index % columns < columns - 1 else 0),
                pady=(0, 6 if compact and index < 2 else 0),
            )
        self.overview_chart_grid.grid_columnconfigure(
            0, weight=1, uniform="overview" if not compact else "",
        )
        self.overview_chart_grid.grid_columnconfigure(
            1, weight=1 if not compact else 0,
            uniform="overview" if not compact else "",
            minsize=0,
        )
        for row in range(4):
            active_row = compact or row < 2
            self.overview_chart_grid.grid_rowconfigure(
                row, weight=1 if not compact and row < 2 else 0,
                uniform="overview" if active_row and not compact else "",
            )
        for index, (key, card) in enumerate(self.overview_chart_cards.items()):
            columns = 1 if compact else 2
            card.grid(
                row=index // columns,
                column=index % columns,
                sticky="nsew",
                padx=6,
                pady=6,
            )
        self.overview_canvas.yview_moveto(0)

    def _update_overview_scrollbar(self, event=None):
        bounds = self.overview_canvas.bbox("all")
        if bounds is None:
            return
        needs_scroll = bounds[3] > self.overview_canvas.winfo_height() + 2
        if needs_scroll and not self.overview_scrollbar.winfo_manager():
            self.overview_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        elif not needs_scroll and self.overview_scrollbar.winfo_manager():
            self.overview_scrollbar.pack_forget()

    def _resize_overview_content(self, event=None):
        canvas_width = self.overview_canvas.winfo_width()
        canvas_height = self.overview_canvas.winfo_height()
        content_height = self.overview_content.winfo_reqheight()
        height = max(canvas_height, content_height)
        bounds = self.overview_canvas.bbox(self.overview_window)
        if (
            bounds is not None
            and bounds[2] - bounds[0] == canvas_width
            and bounds[3] - bounds[1] == height
        ):
            return
        self.overview_canvas.itemconfigure(
            self.overview_window, width=canvas_width, height=height,
        )

    def _update_overview_scrollregion(self, event=None):
        self._resize_overview_content()
        bounds = self.overview_canvas.bbox("all")
        if bounds is not None:
            self.overview_canvas.configure(scrollregion=bounds)
        self._update_overview_scrollbar()

    def _build_chart_card(self, parent, key, title, subtitle):
        card = tk.Frame(
            parent,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
        )
        heading = tk.Frame(card, bg=COLORS["surface"])
        heading.pack(fill=tk.X, padx=15, pady=(12, 0))
        title_block = tk.Frame(heading, bg=COLORS["surface"])
        title_block.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(
            title_block, text=title, bg=COLORS["surface"], fg=COLORS["text"],
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_block, text=subtitle, bg=COLORS["surface"], fg=COLORS["muted"],
            font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(2, 0))
        self._make_button(
            heading, "Expand ↗", lambda chart_key=key: self._open_chart_detail(chart_key),
            "quiet",
        ).pack(side=tk.RIGHT, padx=(8, 0))
        figure_height = {
            "wafer_map": 4.2,
            "composition": 2.4,
            "yield": 2.4,
        }.get(key, 1.0)
        figure = Figure(figsize=(5.4, figure_height), dpi=90, facecolor=COLORS["surface"])
        canvas = FigureCanvasTkAgg(figure, master=card)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 7))
        self.chart_figures[key] = figure
        self.chart_canvases[key] = canvas
        self._draw_empty(figure, key, canvas)
        return card

    def _build_wafer_page(self, frame):
        content = tk.Frame(frame, bg=COLORS["background"])
        content.pack(fill=tk.BOTH, expand=True, padx=24, pady=20)
        header = tk.Frame(content, bg=COLORS["background"])
        header.pack(fill=tk.X, pady=(0, 14))
        tk.Label(
            header,
            text="Modeled spatial thickness",
            bg=COLORS["background"],
            fg=COLORS["text"],
            font=("Segoe UI", 12, "bold"),
        ).pack(side=tk.LEFT)
        self.wafer_select_var = tk.StringVar(value="Wafer 1")
        self.wafer_selector = ModernDropdown(
            header, self.wafer_select_var, tuple(f"Wafer {i}" for i in range(1, 51)),
            width=170,
        )
        self.wafer_selector.pack(side=tk.RIGHT)
        self.wafer_selector.bind("<<ComboboxSelected>>", self._on_wafer_selected)
        self.wafer_stats = {}
        stats = tk.Frame(content, bg=COLORS["background"])
        stats.pack(fill=tk.X, pady=(0, 14))
        for index, (key, label) in enumerate((
            ("mean", "WAFER MEAN"),
            ("uniformity", "WITHIN-WAFER σ"),
            ("offset", "BATCH OFFSET"),
            ("range", "CENTER–EDGE SPAN"),
        )):
            card = tk.Frame(stats, bg=COLORS["surface"], padx=15, pady=12)
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 8))
            stats.grid_columnconfigure(index, weight=1, uniform="wafer_stats")
            tk.Label(
                card, text=label, bg=COLORS["surface"], fg=COLORS["muted"],
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w")
            value = tk.StringVar(value="—")
            self.wafer_stats[key] = value
            tk.Label(
                card, textvariable=value, bg=COLORS["surface"], fg=COLORS["text"],
                font=("Segoe UI", 17, "bold"),
            ).pack(anchor="w", pady=(5, 0))
        map_card = self._build_chart_card(
            content,
            "wafer_map",
            "Wafer Thickness Map",
            "Illustrative simulated field with selected wafer-to-wafer offset applied; not measured data.",
        )
        map_card.pack(fill=tk.BOTH, expand=True)

    def _build_materials_page(self, frame):
        content = tk.Frame(frame, bg=COLORS["background"])
        content.pack(fill=tk.BOTH, expand=True, padx=24, pady=20)
        self.material_summary = tk.Frame(content, bg=COLORS["background"])
        self.material_summary.pack(fill=tk.X, pady=(0, 16))
        facts = (
            ("family", "MATERIAL FAMILY"),
            ("substrate", "SUBSTRATE"),
            ("source", "GROUP-V SOURCE"),
            ("growth", "REFERENCE GROWTH RATE"),
        )
        self.material_fact_vars = {}
        for index, (key, label) in enumerate(facts):
            card = tk.Frame(self.material_summary, bg=COLORS["surface"], padx=16, pady=15)
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 9))
            self.material_summary.grid_columnconfigure(index, weight=1, uniform="material_facts")
            tk.Label(
                card, text=label, bg=COLORS["surface"], fg=COLORS["muted"],
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w")
            value = tk.StringVar(value="—")
            self.material_fact_vars[key] = value
            tk.Label(
                card, textvariable=value, bg=COLORS["surface"], fg=COLORS["text"],
                font=("Segoe UI", 14, "bold"),
            ).pack(anchor="w", pady=(7, 0))
        self.material_chemistry_var = tk.StringVar(
            value="Run a simulation to inspect configured alloy feeds and dopant assumptions.",
        )
        tk.Label(
            content,
            textvariable=self.material_chemistry_var,
            bg=COLORS["background"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            anchor="w",
            wraplength=900,
        ).pack(fill=tk.X, pady=(0, 14))
        composition_card = self._build_chart_card(
            content,
            "composition",
            "Estimated Solid Composition",
            "Preset incorporation efficiencies applied to the configured group-III feeds.",
        )
        composition_card.pack(fill=tk.BOTH, expand=True)

    def _build_process_page(self, frame):
        header = tk.Frame(frame, bg=COLORS["background"])
        header.pack(fill=tk.X, padx=24, pady=(16, 8))
        tk.Label(
            header,
            text="Configure a single-layer educational process model.",
            bg=COLORS["background"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT)
        self._make_button(
            header, "Reset to defaults", self.reset_inputs, "quiet",
        ).pack(side=tk.RIGHT)
        scroll_host = tk.Frame(frame, bg=COLORS["background"])
        scroll_host.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 14))
        self.input_canvas = tk.Canvas(
            scroll_host,
            bg=COLORS["background"],
            highlightthickness=0,
        )
        scrollbar = ttk.Scrollbar(scroll_host, orient=tk.VERTICAL, command=self.input_canvas.yview)
        self.input_canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.input_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.input_panel = tk.Frame(self.input_canvas, bg=COLORS["background"])
        self.input_window = self.input_canvas.create_window(
            (0, 0), window=self.input_panel, anchor="nw",
        )
        self.input_panel.bind(
            "<Configure>",
            lambda event: self.input_canvas.configure(
                scrollregion=self.input_canvas.bbox("all")
            ),
        )
        self.input_canvas.bind(
            "<Configure>",
            lambda event: self.input_canvas.itemconfigure(
                self.input_window, width=event.width,
            ),
        )
        self.input_panel.grid_columnconfigure(0, weight=1, uniform="process_groups")
        self.input_panel.grid_columnconfigure(1, weight=1, uniform="process_groups")
        self.group_counter = 0

        self._add_group("Material & Wafer", "Select the epitaxial material, substrate, and standard batch geometry.")
        self._add_dropdown("material", "Material system", tuple(MATERIALS), "GaN")
        self._add_dropdown("substrate", "Substrate", MATERIAL_SUBSTRATES["GaN"], "Si")
        self._add_dropdown(
            "wafer_diameter_mm",
            "Wafer diameter",
            ("50 mm (2 in)", "75 mm (3 in)", "100 mm (4 in)", "150 mm (6 in)", "200 mm (8 in)"),
            "150 mm (6 in)",
        )
        self._add_dropdown(
            "wafer_count", "Wafers in batch", tuple(str(n) for n in range(1, 51)), "8",
        )

        self._add_group("Reactor Configuration", "Choose the modeled reactor architecture, carrier gas, and rotation.")
        self._add_dropdown("reactor", "Reactor architecture", ("Planetary", "Showerhead"), "Planetary")
        self._add_dropdown("carrier_gas", "Carrier gas", ("H2", "N2"), "H2")
        self._add_slider("rotation_rpm")

        self._add_group("Thermal Conditions", "Set wafer temperature and the modeled heating ramp.")
        self._add_slider("temperature_c")
        self._add_slider("ramp_rate_c_min")

        self._add_group("Gas Flow & Chemistry", "Configure chamber pressure, total flow, V/III ratio, and exposure time.")
        for key in ("pressure_torr", "total_flow_slm", "v_iii_ratio", "duration_min"):
            self._add_slider(key)

        self._add_group("Alloy Composition & Doping", "Feed shares and doping are simplified incorporation inputs.")
        self._add_slider("al_feed_percent")
        self._add_slider("in_feed_percent")
        self._add_dropdown("dopant", "Dopant", ("None", "Si", "Mg", "C"), "None")
        self._add_slider("doping_log10_cm3")

        self._add_group("Uniformity & Yield", "Set spatial variation, defect assumptions, die geometry, and reproducibility.")
        for key in (
            "center_to_edge_delta_t_c", "flow_edge_drop_percent",
            "wafer_to_wafer_sigma_percent", "defect_density_cm2", "die_area_mm2",
            "thickness_tolerance_percent", "edge_exclusion_mm",
        ):
            self._add_slider(key)
        self._add_slider("random_seed", minimum=0, maximum=99999, step=1, unit="")
        self._on_material_change()

    def _build_yield_page(self, frame):
        content = tk.Frame(frame, bg=COLORS["background"])
        content.pack(fill=tk.BOTH, expand=True, padx=24, pady=20)
        self.production_metrics = {}
        metric_row = tk.Frame(content, bg=COLORS["background"])
        metric_row.pack(fill=tk.X, pady=(0, 15))
        for index, (key, title, accent) in enumerate((
            ("gross", "GROSS DIE / WAFER", COLORS["blue"]),
            ("good", "GOOD DIE / WAFER", COLORS["teal"]),
            ("batch", "GOOD DIE / BATCH", COLORS["amber"]),
            ("yield", "ESTIMATED YIELD", COLORS["violet"]),
        )):
            card = tk.Frame(metric_row, bg=COLORS["surface"], padx=15, pady=14)
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 9))
            metric_row.grid_columnconfigure(index, weight=1, uniform="production")
            tk.Label(
                card, text=title, bg=COLORS["surface"], fg=COLORS["muted"],
                font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w")
            value = tk.StringVar(value="—")
            self.production_metrics[key] = value
            tk.Label(
                card, textvariable=value, bg=COLORS["surface"], fg=accent,
                font=("Segoe UI", 20, "bold"),
            ).pack(anchor="w", pady=(7, 0))
        self.yield_detail_vars = {}
        detail = tk.Frame(content, bg=COLORS["surface"], padx=18, pady=14)
        detail.pack(fill=tk.X, pady=(0, 14))
        detail_header = tk.Frame(detail, bg=COLORS["surface"])
        detail_header.pack(fill=tk.X)
        tk.Label(
            detail_header, text="HEURISTIC YIELD FACTORS", bg=COLORS["surface"],
            fg=COLORS["muted"], font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.LEFT)
        self._make_button(
            detail_header, "View simulation details",
            self.show_simulation_details, "quiet",
        ).pack(side=tk.RIGHT)
        factors = tk.Frame(detail, bg=COLORS["surface"])
        factors.pack(fill=tk.X, pady=(6, 0))
        for index, (key, title) in enumerate((
            ("defect", "Defect-limited pass"),
            ("thickness", "Thickness-tolerance pass"),
            ("sigma", "Batch thickness σ"),
        )):
            value = tk.StringVar(value="—")
            self.yield_detail_vars[key] = value
            tk.Label(
                factors, text=title, bg=COLORS["surface"], fg=COLORS["muted"],
                font=("Segoe UI", 8),
            ).grid(row=0, column=index, sticky="w", padx=(0, 40))
            tk.Label(
                factors, textvariable=value, bg=COLORS["surface"], fg=COLORS["text"],
                font=("Segoe UI", 13, "bold"),
            ).grid(row=1, column=index, sticky="w", padx=(0, 40), pady=(4, 0))
        chart = self._build_chart_card(
            content,
            "yield",
            "Yield Estimate Breakdown",
            "Poisson defect pass × thickness-tolerance pass; educational heuristic.",
        )
        chart.pack(fill=tk.BOTH, expand=True, pady=(0, 14))

    def _draw_empty(self, figure, key, canvas):
        figure.clear()
        axis = figure.add_subplot(111)
        axis.axis("off")
        axis.text(
            0.5, 0.5, "Run a simulation to populate this analysis",
            ha="center", va="center", color=COLORS["muted"], fontsize=10,
        )
        canvas.draw_idle()

    def _set_status(self, status):
        if self.status_after_id is not None:
            self.root.after_cancel(self.status_after_id)
            self.status_after_id = None
        self.status = status
        style = {
            "READY": (COLORS["surface_alt"], COLORS["success"]),
            "RUNNING": (COLORS["surface_alt"], COLORS["accent"]),
            "COMPLETE": (COLORS["surface_alt"], COLORS["success"]),
            "ERROR": (COLORS["surface_alt"], COLORS["error"]),
        }
        background, foreground = style[status]
        self.status_label.configure(
            text=f"● {status}", bg=background, fg=foreground,
        )
        if self.last_run_at is not None:
            self.last_run_label.configure(
                text=f"Last run · {self.last_run_at:%H:%M}",
            )
        if status == "RUNNING":
            self.status_animation = 0
            self._animate_status()

    def _animate_status(self):
        if self.status != "RUNNING" or self.closing:
            return
        dots = "." * (self.status_animation % 4)
        self.status_label.configure(text=f"● RUNNING{dots}")
        self.status_animation += 1
        self.status_after_id = self.root.after(350, self._animate_status)

    def toggle_sidebar(self):
        if self.sidebar_visible:
            self.sidebar.pack_forget()
            self.sidebar_button.configure(text="☰")
            self.sidebar_visible = False
        else:
            self.sidebar.pack(side=tk.LEFT, fill=tk.Y, before=self.workspace)
            self.sidebar_button.configure(text="☰")
            self.sidebar_visible = True

    def toggle_theme(self):
        old_colors = dict(COLORS)
        new_colors = DARK_COLORS if self.theme_name == "light" else LIGHT_COLORS
        mapping = {old_colors[key]: new_colors[key] for key in old_colors}
        mapping.update({
            "#FFFFFF": new_colors["surface"],
            "#EAF1FF": new_colors["surface_alt"],
            "#EEF3FF": new_colors["surface_alt"],
        })
        COLORS.update(new_colors)
        self.theme_name = "dark" if self.theme_name == "light" else "light"
        self._recolor_widgets(self.root, mapping)
        self._setup_styles()
        if self.logo_canvas is not None:
            self.logo_canvas.itemconfigure(1, fill=COLORS["surface_alt"])
            self.logo_canvas.itemconfigure(2, fill=COLORS["accent"])
        self.theme_button.configure(
            text="☀   Appearance" if self.theme_name == "dark" else "☾   Appearance",
        )
        if self.logo_canvas is not None:
            self.logo_canvas.itemconfigure(1, fill=COLORS["surface_alt"])
            self.logo_canvas.itemconfigure(2, fill=COLORS["accent"])
        for slider in self.input_scale_widgets.values():
            slider._draw()
        self._set_status(self.status)
        for key, figure in self.chart_figures.items():
            figure.set_facecolor(COLORS["surface"])
            if self.results is None:
                self._draw_empty(figure, key, self.chart_canvases[key])
        if self.results is not None and self.parameters is not None:
            self._plot_results(self.parameters, self.results)

    def _recolor_widgets(self, widget, mapping):
        for option in (
            "background", "bg", "foreground", "fg", "insertbackground",
            "activebackground", "activeforeground", "highlightbackground",
            "highlightcolor",
        ):
            try:
                value = widget.cget(option)
            except tk.TclError:
                continue
            color = str(value)
            if color in mapping:
                try:
                    widget.configure(**{option: mapping[color]})
                except tk.TclError:
                    pass
        for child in widget.winfo_children():
            self._recolor_widgets(child, mapping)

    def _capture_parameters(self):
        def number(key):
            try:
                return float(self.input_vars[key].get())
            except ValueError as error:
                raise ValueError(f"{key.replace('_', ' ').title()} must be numeric.") from error

        diameter = int(self.input_vars["wafer_diameter_mm"].get().split()[0])
        params = MOCVDParameters(
            material=self.input_vars["material"].get(),
            substrate=self.input_vars["substrate"].get(),
            reactor=self.input_vars["reactor"].get(),
            wafer_diameter_mm=diameter,
            wafer_count=int(self.input_vars["wafer_count"].get()),
            carrier_gas=self.input_vars["carrier_gas"].get(),
            temperature_c=number("temperature_c"),
            pressure_torr=number("pressure_torr"),
            total_flow_slm=number("total_flow_slm"),
            v_iii_ratio=number("v_iii_ratio"),
            duration_min=number("duration_min"),
            rotation_rpm=number("rotation_rpm"),
            al_feed_percent=number("al_feed_percent"),
            in_feed_percent=number("in_feed_percent"),
            dopant=self.input_vars["dopant"].get(),
            doping_log10_cm3=number("doping_log10_cm3"),
            center_to_edge_delta_t_c=number("center_to_edge_delta_t_c"),
            flow_edge_drop_percent=number("flow_edge_drop_percent"),
            wafer_to_wafer_sigma_percent=number("wafer_to_wafer_sigma_percent"),
            defect_density_cm2=number("defect_density_cm2"),
            die_area_mm2=number("die_area_mm2"),
            thickness_tolerance_percent=number("thickness_tolerance_percent"),
            edge_exclusion_mm=number("edge_exclusion_mm"),
            ramp_rate_c_min=number("ramp_rate_c_min"),
            random_seed=self._read_seed(),
        )
        validate_parameters(params)
        return params

    def _read_seed(self):
        value = float(self.input_vars["random_seed"].get())
        if not value.is_integer():
            raise ValueError("Reproducible random seed must be a whole number.")
        return int(value)

    def run_simulation(self):
        if self.running:
            return
        try:
            params = self._capture_parameters()
        except (ValueError, TypeError) as error:
            self._set_status("ERROR")
            messagebox.showerror("Check process inputs", str(error), parent=self.root)
            return
        self.parameters = params
        self.results = None
        self.running = True
        self.run_button.configure(state=tk.DISABLED)
        self.export_button.configure(state=tk.DISABLED)
        self._set_status("RUNNING")
        worker = threading.Thread(target=self._simulate_worker, args=(params,), daemon=True)
        worker.start()
        self.simulation_poll_after_id = self.root.after(
            25, self._poll_simulation_worker,
        )

    def _simulate_worker(self, params):
        try:
            results = simulate(params)
        except Exception as error:
            self.simulation_queue.put((params, None, str(error)))
            return
        self.simulation_queue.put((params, results, None))

    def _poll_simulation_worker(self):
        self.simulation_poll_after_id = None
        if self.closing:
            return
        try:
            params, results, error = self.simulation_queue.get_nowait()
        except queue.Empty:
            self.simulation_poll_after_id = self.root.after(
                25, self._poll_simulation_worker,
            )
            return
        if error is not None:
            self._simulation_failed(error)
        else:
            self._simulation_complete(params, results)

    def _simulation_failed(self, error):
        self.running = False
        self.run_button.configure(state=tk.NORMAL)
        self._set_status("ERROR")
        messagebox.showerror("Simulation failed", error, parent=self.root)

    def _simulation_complete(self, params, results):
        self.running = False
        self.parameters = params
        self.results = results
        self.last_run_at = datetime.now().astimezone()
        self.run_button.configure(state=tk.NORMAL)
        self.export_button.configure(state=tk.NORMAL)
        self._set_status("COMPLETE")
        self._update_kpis(results)
        self._plot_results(params, results)
        self._update_details(params, results)

    def _update_kpis(self, results):
        self.kpi_vars["thickness"].set(f"{results['batch_mean_thickness_um']:.3f}")
        self.kpi_vars["growth"].set(
            f"{results['batch_mean_thickness_um'] / self.parameters.duration_min * 60:.3f}"
        )
        self.kpi_vars["yield"].set(f"{results['estimated_yield_percent']:.2f}")
        self.kpi_vars["good_die"].set(f"{results['estimated_good_die_batch']:,}")
        self.production_metrics["gross"].set(f"{results['gross_die_per_wafer']:,}")
        self.production_metrics["good"].set(f"{results['estimated_good_die_per_wafer']:,}")
        self.production_metrics["batch"].set(f"{results['estimated_good_die_batch']:,}")
        self.production_metrics["yield"].set(f"{results['estimated_yield_percent']:.2f}%")
        self.yield_detail_vars["defect"].set(f"{results['defect_pass_percent']:.2f}%")
        self.yield_detail_vars["thickness"].set(f"{results['thickness_pass_percent']:.2f}%")
        self.yield_detail_vars["sigma"].set(f"{results['batch_sigma_percent']:.3f}%")
        preset = MATERIALS[self.parameters.material]
        self.material_fact_vars["family"].set(preset.family)
        self.material_fact_vars["substrate"].set(self.parameters.substrate)
        self.material_fact_vars["source"].set(preset.group_v_source)
        self.material_fact_vars["growth"].set(f"{preset.reference_growth_um_h:g} µm/h")
        dopant_text = (
            "None"
            if self.parameters.dopant == "None"
            else (
                f"{self.parameters.dopant} at approximately "
                f"{results['dopant_concentration_cm3']:.3e} cm⁻³"
            )
        )
        self.material_chemistry_var.set(
            f"Al feed: {self.parameters.al_feed_percent:g}%   ·   "
            f"In feed: {self.parameters.in_feed_percent:g}%   ·   "
            f"Dopant: {dopant_text}"
        )
        wafer_options = tuple(f"Wafer {i}" for i in range(1, self.parameters.wafer_count + 1))
        current_wafer = self.wafer_select_var.get()
        self.wafer_selector.configure(values=wafer_options)
        self.wafer_select_var.set(
            current_wafer if current_wafer in wafer_options else "Wafer 1",
        )
        self._update_wafer_analysis(draw=False)

    def _style_axis(self, axis):
        axis.set_facecolor(COLORS["surface"])
        axis.set_axisbelow(True)
        axis.grid(axis="y", color=COLORS["grid"], linewidth=0.8)
        axis.tick_params(colors=COLORS["muted"], labelsize=8, length=0, pad=5)
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.spines["left"].set_color(COLORS["border"])
        axis.spines["bottom"].set_color(COLORS["border"])
        axis.xaxis.label.set_color(COLORS["muted"])
        axis.yaxis.label.set_color(COLORS["muted"])

    def _plot_results(self, params, results):
        self._disconnect_chart_hover()
        for key, figure in self.chart_figures.items():
            self._draw_chart(key, figure)
            figure.tight_layout(pad=1.35)
            if key == "wafer_map":
                self._center_wafer_map_axes(figure)
            self.chart_canvases[key].draw_idle()
        self._update_wafer_analysis(draw=False)

    def _draw_chart(self, key, figure):
        figure.clear()
        figure.set_facecolor(COLORS["surface"])
        axis = figure.add_subplot(111)
        axis.set_facecolor(COLORS["surface"])
        if self.results is None or self.parameters is None:
            axis.axis("off")
            axis.text(
                0.5, 0.5, "Run a simulation to populate this analysis",
                ha="center", va="center", color=COLORS["muted"], fontsize=10,
            )
            return

        params = self.parameters
        results = self.results
        if key == "growth":
            time_min = results["time_min"]
            rate = results["growth_rate_um_h"]
            thickness = np.concatenate((
                [0.0],
                np.cumsum((rate[:-1] + rate[1:]) / 2.0 * np.diff(time_min) / 60.0),
            ))
            line, = axis.plot(
                time_min, thickness, color=COLORS["violet"], linewidth=2.4,
                solid_capstyle="round",
            )
            axis.scatter(
                [time_min[-1]], [thickness[-1]], color=COLORS["violet"],
                s=26, zorder=3,
            )
            axis.axhline(
                thickness[-1], color=COLORS["violet"], linestyle=(0, (3, 3)),
                linewidth=0.9, alpha=0.45,
            )
            axis.annotate(
                f"Centerline · {thickness[-1]:.3f} µm",
                xy=(time_min[-1], thickness[-1]),
                xytext=(-8, 11),
                textcoords="offset points",
                ha="right",
                color=COLORS["violet"],
                fontsize=8,
            )
            axis.set_xlabel("Time (min)")
            axis.set_ylabel("Thickness (µm)")
            self._add_chart_hover(axis, line, "min", "µm")
        elif key == "thermal":
            line, = axis.plot(
                results["time_min"], results["temperature_c"],
                color=COLORS["amber"], linewidth=2.4, solid_capstyle="round",
            )
            axis.axhline(
                params.temperature_c, color=COLORS["muted"],
                linestyle=(0, (3, 3)), linewidth=1,
            )
            ramp_end = min(results["ramp_duration_min"], params.duration_min)
            axis.axvspan(0, ramp_end, color=COLORS["amber"], alpha=0.07, linewidth=0)
            if ramp_end < params.duration_min:
                axis.axvspan(
                    ramp_end, params.duration_min, color=COLORS["success"],
                    alpha=0.035, linewidth=0,
                )
            axis.axvline(
                ramp_end, color=COLORS["amber"], linestyle=(0, (2, 3)),
                linewidth=0.9, alpha=0.65,
            )
            axis.text(
                0.02, 0.93, "Ramp", transform=axis.transAxes,
                color=COLORS["amber"], fontsize=7, va="top",
            )
            if ramp_end < params.duration_min:
                axis.text(
                    0.72, 0.93, "Setpoint", transform=axis.transAxes,
                    color=COLORS["success"], fontsize=7, va="top",
                )
            axis.set_xlabel("Time (min)")
            axis.set_ylabel("Temperature (°C)")
            self._add_chart_hover(axis, line, "min", "°C")
        elif key == "pressure":
            line, = axis.plot(
                results["time_min"], results["pressure_torr"],
                color=COLORS["teal"], linewidth=2.4, solid_capstyle="round",
            )
            axis.axhline(
                params.pressure_torr, color=COLORS["muted"],
                linestyle=(0, (3, 3)), linewidth=1,
            )
            axis.set_xlabel("Time (min)")
            axis.set_ylabel("Pressure (Torr)")
            self._add_chart_hover(axis, line, "min", "Torr")
        elif key == "wafer_line":
            wafer_index = np.arange(1, params.wafer_count + 1)
            line, = axis.plot(
                wafer_index, results["wafer_mean_thickness_um"],
                color=COLORS["blue"], marker="o", markersize=4,
                linewidth=1.8, solid_capstyle="round",
            )
            axis.axhline(
                results["batch_mean_thickness_um"], color=COLORS["muted"],
                linestyle=(0, (3, 3)), linewidth=1,
            )
            axis.fill_between(
                wafer_index,
                results["batch_mean_thickness_um"],
                results["wafer_mean_thickness_um"],
                color=COLORS["blue"],
                alpha=0.10,
            )
            axis.set_xlabel("Wafer index")
            axis.set_ylabel("Mean thickness (µm)")
            axis.set_xticks(wafer_index)
            self._add_chart_hover(axis, line, "wafer", "µm")
        elif key == "wafer_map":
            self._draw_wafer_map(axis, params, results)
        elif key == "composition":
            elements = list(results["composition_percent"])
            values = list(results["composition_percent"].values())
            palette = {"Ga": COLORS["blue"], "Al": COLORS["violet"], "In": COLORS["teal"]}
            bars = axis.barh(
                elements,
                values,
                color=[palette[element] for element in elements],
                height=0.48,
            )
            axis.set_xlim(0, 100)
            axis.set_xlabel("Estimated solid composition (%)")
            axis.set_ylabel("")
            for bar, value in zip(bars, values):
                axis.text(
                    value + 1.2, bar.get_y() + bar.get_height() / 2,
                    f"{value:.2f}%", va="center", color=COLORS["text"], fontsize=9,
                )
            axis.grid(axis="x", color=COLORS["grid"], linewidth=0.8)
            axis.grid(axis="y", visible=False)
        elif key == "yield":
            labels = ("Defect pass", "Thickness pass", "Combined")
            values = (
                results["defect_pass_percent"],
                results["thickness_pass_percent"],
                results["estimated_yield_percent"],
            )
            bars = axis.bar(
                labels, values,
                color=(COLORS["amber"], COLORS["violet"], COLORS["teal"]),
                width=0.52,
            )
            axis.set_ylim(0, 105)
            axis.set_ylabel("Estimated passing fraction (%)")
            for bar, value in zip(bars, values):
                axis.text(
                    bar.get_x() + bar.get_width() / 2, value + 2,
                    f"{value:.1f}%", ha="center", color=COLORS["text"], fontsize=8,
                )
            axis.grid(axis="x", visible=False)
        self._style_axis(axis)
        if key == "wafer_map":
            axis.grid(False)
        if key in ("composition", "yield"):
            axis.spines["left"].set_visible(False)
        if key == "wafer_line" and params.wafer_count <= 16:
            axis.set_xticks(np.arange(1, params.wafer_count + 1))

    def _draw_wafer_map(self, axis, params, results):
        selected = self._selected_wafer_index(params.wafer_count)
        offset = float(results["wafer_offsets_percent"][selected])
        wafer_map = results["within_wafer_map_um"] * (1.0 + offset / 100.0)
        radius = params.wafer_diameter_mm / 2.0
        image = axis.imshow(
            wafer_map,
            origin="lower",
            extent=(-radius, radius, -radius, radius),
            cmap="viridis",
            interpolation="nearest",
        )
        axis.add_patch(Circle((0, 0), radius, fill=False, edgecolor=COLORS["text"], linewidth=0.8))
        axis.set_aspect("equal")
        axis.set_xlabel("x (mm)")
        axis.set_ylabel("y (mm)")
        axis.set_xlim(-radius, radius)
        axis.set_ylim(-radius, radius)
        axis.tick_params(labelsize=7)
        colorbar = axis.figure.colorbar(image, ax=axis, fraction=0.046, pad=0.04)
        colorbar.set_label("Thickness (µm)", color=COLORS["muted"], fontsize=8)
        colorbar.ax.tick_params(colors=COLORS["muted"], labelsize=7)

    def _center_wafer_map_axes(self, figure):
        if len(figure.axes) < 2:
            return
        axis, colorbar_axis = figure.axes[:2]
        parent = axis.get_position(original=True)
        map_position = axis.get_position()
        colorbar_position = colorbar_axis.get_position()
        map_width = map_position.height * figure.get_figheight() / figure.get_figwidth()
        gap = 0.04 * parent.width
        available_width = parent.width - map_width
        if available_width <= 0:
            return
        map_center = 0.5 - (gap + colorbar_position.width) / 2
        anchor_x = (map_center - parent.x0 - map_width / 2) / available_width
        anchor_x = min(1.0, max(0.0, anchor_x))
        axis.set_anchor((anchor_x, 0.5))
        map_left = parent.x0 + anchor_x * available_width
        colorbar_axis.set_position((
            map_left + map_width + gap,
            map_position.y0,
            colorbar_position.width,
            map_position.height,
        ))
        if (
            self.wafer_map_resize_connection is None
            and figure is self.chart_figures.get("wafer_map")
        ):
            self.wafer_map_resize_connection = figure.canvas.mpl_connect(
                "resize_event", self._on_wafer_map_resize,
            )

    def _on_wafer_map_resize(self, event):
        self._center_wafer_map_axes(event.canvas.figure)

    def _add_chart_hover(self, axis, line, x_unit, y_unit):
        annotation = axis.annotate(
            "",
            xy=(0, 0),
            xytext=(12, 12),
            textcoords="offset points",
            bbox={
                "boxstyle": "round,pad=0.45",
                "fc": COLORS["surface"],
                "ec": COLORS["border"],
                "alpha": 0.96,
            },
            color=COLORS["text"],
            fontsize=8,
        )
        annotation.set_visible(False)
        canvas = axis.figure.canvas

        def on_move(event):
            if event.inaxes != axis or event.xdata is None:
                if annotation.get_visible():
                    annotation.set_visible(False)
                    canvas.draw_idle()
                return
            contains, details = line.contains(event)
            indices = details.get("ind")
            if not contains or indices is None or len(indices) == 0:
                return
            index = indices[0]
            x_value = line.get_xdata()[index]
            y_value = line.get_ydata()[index]
            annotation.xy = (x_value, y_value)
            annotation.set_text(f"{x_value:g} {x_unit}\n{y_value:.4g} {y_unit}")
            annotation.set_visible(True)
            canvas.draw_idle()

        connection = canvas.mpl_connect("motion_notify_event", on_move)
        self.hover_connections.append((canvas, connection))

    def _disconnect_chart_hover(self):
        for canvas, connection in self.hover_connections:
            canvas.mpl_disconnect(connection)
        self.hover_connections.clear()

    def _disconnect_canvas_hover(self, canvas):
        remaining = []
        for connected_canvas, connection in self.hover_connections:
            if connected_canvas is canvas:
                connected_canvas.mpl_disconnect(connection)
            else:
                remaining.append((connected_canvas, connection))
        self.hover_connections = remaining

    def _selected_wafer_index(self, count):
        try:
            index = int(self.wafer_select_var.get().split()[-1]) - 1
        except (ValueError, AttributeError):
            index = 0
        return min(max(index, 0), count - 1)

    def _on_wafer_selected(self, event=None):
        self._update_wafer_analysis()

    def _update_wafer_analysis(self, draw=True):
        if self.results is None or self.parameters is None:
            return
        params, results = self.parameters, self.results
        selected = self._selected_wafer_index(params.wafer_count)
        offset = float(results["wafer_offsets_percent"][selected])
        wafer_map = results["within_wafer_map_um"] * (1.0 + offset / 100.0)
        center = wafer_map[wafer_map.shape[0] // 2, wafer_map.shape[1] // 2]
        radius_mm = params.wafer_diameter_mm / 2.0
        radial_distance = np.sqrt(results["map_x_mm"] ** 2 + results["map_y_mm"] ** 2)
        edge_values = wafer_map[
            (radial_distance >= radius_mm * 0.8) & np.isfinite(wafer_map)
        ]
        edge_mean = float(np.mean(edge_values)) if edge_values.size else float(center)
        mean = float(np.nanmean(wafer_map))
        self.wafer_stats["mean"].set(f"{mean:.4f} µm")
        self.wafer_stats["uniformity"].set(f"{results['within_wafer_sigma_percent']:.3f}%")
        self.wafer_stats["offset"].set(f"{offset:+.2f}%")
        self.wafer_stats["range"].set(f"{edge_mean - float(center):+.4f} µm")
        if draw:
            self._draw_chart("wafer_map", self.chart_figures["wafer_map"])
            self.chart_figures["wafer_map"].tight_layout(pad=1.3)
            self._center_wafer_map_axes(self.chart_figures["wafer_map"])
            self.chart_canvases["wafer_map"].draw_idle()

    def _open_chart_detail(self, key):
        window = tk.Toplevel(self.root)
        window.title("MOCVD Studio · Chart detail")
        window.geometry("1100x760")
        window.configure(bg=COLORS["background"])
        header = tk.Frame(window, bg=COLORS["surface"], padx=20, pady=14)
        header.pack(fill=tk.X)
        title = {
            "growth": "Accumulated Film Thickness",
            "thermal": "Wafer Temperature Profile",
            "pressure": "Chamber Pressure",
            "wafer_line": "Wafer-to-Wafer Thickness",
            "wafer_map": "Wafer Thickness Map",
            "composition": "Estimated Solid Composition",
            "yield": "Yield Estimate Breakdown",
        }[key]
        tk.Label(
            header, text=title, bg=COLORS["surface"], fg=COLORS["text"],
            font=("Segoe UI", 14, "bold"),
        ).pack(side=tk.LEFT)
        self._make_button(header, "Close", window.destroy, "quiet").pack(side=tk.RIGHT)
        figure = Figure(figsize=(10.5, 6.5), dpi=100, facecolor=COLORS["surface"])
        canvas = FigureCanvasTkAgg(figure, master=window)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=20, pady=18)
        self._draw_chart(key, figure)
        figure.tight_layout(pad=2)
        if key == "wafer_map":
            self._center_wafer_map_axes(figure)
        canvas.draw_idle()

        def cleanup(event):
            if event.widget is window:
                self._disconnect_canvas_hover(canvas)

        window.bind("<Destroy>", cleanup, add="+")

    def _set_details(self, text):
        self.details_content = text
        if self.details_text is None or not self.details_text.winfo_exists():
            return
        self.details_text.configure(state=tk.NORMAL)
        self.details_text.delete("1.0", tk.END)
        self.details_text.insert("1.0", text)
        self.details_text.configure(state=tk.DISABLED)

    def show_simulation_details(self):
        if self.details_window is not None and self.details_window.winfo_exists():
            self.details_window.lift()
            return
        window = tk.Toplevel(self.root)
        self.details_window = window
        window.title("MOCVD Studio · Simulation Details")
        window.geometry("760x700")
        window.configure(bg=COLORS["background"])
        header = tk.Frame(window, bg=COLORS["surface"], padx=20, pady=14)
        header.pack(fill=tk.X)
        tk.Label(
            header,
            text="Simulation details & model scope",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=("Segoe UI", 13, "bold"),
        ).pack(side=tk.LEFT)
        self._make_button(header, "Close", window.destroy, "quiet").pack(side=tk.RIGHT)
        body = tk.Frame(window, bg=COLORS["background"], padx=16, pady=16)
        body.pack(fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(body, orient=tk.VERTICAL)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.details_text = tk.Text(
            body,
            wrap=tk.WORD,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            relief=tk.FLAT,
            font=("Segoe UI", 9),
            padx=14,
            pady=14,
            yscrollcommand=scrollbar.set,
        )
        self.details_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.configure(command=self.details_text.yview)
        self._set_details(self.details_content)

        def cleanup(event):
            if event.widget is window:
                self.details_text = None
                self.details_window = None

        window.bind("<Destroy>", cleanup, add="+")

    def _update_details(self, params, results):
        material = MATERIALS[params.material]
        composition = ", ".join(
            f"{element} {percent:.2f}%"
            for element, percent in results["composition_percent"].items()
        )
        dopant = (
            "None"
            if params.dopant == "None"
            else f"{params.dopant}; estimated {results['dopant_concentration_cm3']:.3e} cm⁻³"
        )
        text = (
            "SIMULATION INPUTS\n"
            f"Material system: {params.material} ({material.family})\n"
            f"Substrate: {params.substrate} · wafer diameter: {params.wafer_diameter_mm} mm\n"
            f"Batch: {params.wafer_count} wafers · {params.reactor} reactor · {params.carrier_gas} carrier\n"
            f"Temperature: {params.temperature_c:g} °C · pressure: {params.pressure_torr:g} Torr\n"
            f"Total flow: {params.total_flow_slm:g} slm · V/III ratio: {params.v_iii_ratio:g}\n"
            f"Growth duration: {params.duration_min:g} min · rotation: {params.rotation_rpm:g} rpm\n"
            f"Al feed: {params.al_feed_percent:g}% · In feed: {params.in_feed_percent:g}%\n"
            f"Estimated solid composition: {composition}\n"
            f"Dopant setting: {dopant}\n\n"
            "MODELED OUTPUTS\n"
            f"Mean batch thickness: {results['batch_mean_thickness_um']:.4f} µm\n"
            f"Mean growth rate: {results['batch_mean_thickness_um'] / params.duration_min * 60:.4f} µm/h\n"
            f"Within-wafer map σ: {results['within_wafer_sigma_percent']:.3f}%\n"
            f"Batch thickness σ: {results['batch_sigma_percent']:.3f}%\n"
            f"Estimated gross die per wafer: {results['gross_die_per_wafer']:,}\n"
            f"Estimated good die per wafer: {results['estimated_good_die_per_wafer']:,}\n"
            f"Estimated good die per batch: {results['estimated_good_die_batch']:,}\n"
            f"Estimated die yield: {results['estimated_yield_percent']:.2f}%\n"
            f"Seed: {params.random_seed} (reproducible wafer-to-wafer variation)\n\n"
            "MODEL SCOPE AND LIMITATIONS\n"
            "This is an educational, unvalidated model—not a production recipe or a "
            "predictive reactor twin. Temperature kinetics, flow response, source "
            "incorporation, spatial patterns, and the reactor-architecture effect are "
            "simplified proxies. The reported alloy composition is estimated from "
            "feed shares with preset incorporation weights. Yield is a heuristic "
            "Poisson-defect × thickness-tolerance estimate; it does not model device "
            "fabrication, electrical testing, or actual fab yield. Batch capacity "
            "1–50 is a user-selected abstract range, not a carrier compatibility claim. "
            "Verify all inputs and outputs against material-specific literature and "
            "experimental data before scientific or engineering use."
        )
        self._set_details(text)

    def reset_inputs(self):
        defaults = MOCVDParameters()
        self.input_vars["material"].set(defaults.material)
        self.input_vars["substrate"].set(defaults.substrate)
        self.input_vars["reactor"].set(defaults.reactor)
        self.input_vars["wafer_diameter_mm"].set("150 mm (6 in)")
        self.input_vars["wafer_count"].set(str(defaults.wafer_count))
        self.input_vars["carrier_gas"].set(defaults.carrier_gas)
        self.input_vars["dopant"].set(defaults.dopant)
        for key in SLIDERS:
            self.input_vars[key].set(self._format_value(getattr(defaults, key)))
            self.input_scales[key].set(float(getattr(defaults, key)))
        self.input_vars["random_seed"].set(str(defaults.random_seed))
        self.input_scales["random_seed"].set(defaults.random_seed)
        self._on_material_change()
        self._set_status("READY")

    def save_configuration(self):
        try:
            params = self._capture_parameters()
        except (ValueError, TypeError) as error:
            messagebox.showerror("Cannot save configuration", str(error), parent=self.root)
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save MOCVD configuration",
            defaultextension=".json",
            filetypes=(("JSON files", "*.json"),),
            initialfile="mocvd_configuration.json",
        )
        if not path:
            return
        payload = {
            "application": "MOCVD Studio",
            "saved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "parameters": asdict(params),
            "model_notice": "Educational, unvalidated model; not production prediction.",
        }
        try:
            with open(path, "w", encoding="utf-8") as output:
                json.dump(payload, output, indent=2)
        except OSError as error:
            messagebox.showerror("Configuration save failed", str(error), parent=self.root)
            return
        messagebox.showinfo("Configuration saved", f"Saved configuration to:\n{path}", parent=self.root)

    def export_pdf(self):
        if self.results is None or self.parameters is None:
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export simulation report",
            defaultextension=".pdf",
            filetypes=(("PDF files", "*.pdf"),),
            initialfile=f"MOCVD_Simulation_{datetime.now():%Y%m%d_%H%M%S}.pdf",
        )
        if not path:
            return
        try:
            with PdfPages(path) as pdf:
                report = Figure(figsize=(8.27, 11.69), facecolor=COLORS["surface"])
                axis = report.add_subplot(111)
                axis.axis("off")
                params = self.parameters
                result = self.results
                lines = (
                    "MOCVD Simulation Report",
                    f"Generated: {datetime.now():%Y-%m-%d %H:%M}",
                    "",
                    f"Material: {params.material} on {params.substrate}",
                    f"Reactor: {params.reactor} · {params.wafer_count} × {params.wafer_diameter_mm} mm wafers",
                    f"Temperature: {params.temperature_c:g} °C · Pressure: {params.pressure_torr:g} Torr",
                    f"Flow: {params.total_flow_slm:g} slm · V/III: {params.v_iii_ratio:g}",
                    f"Duration: {params.duration_min:g} min · Rotation: {params.rotation_rpm:g} rpm",
                    f"Mean thickness: {result['batch_mean_thickness_um']:.4f} µm",
                    f"Mean growth rate: {result['batch_mean_thickness_um'] / params.duration_min * 60:.4f} µm/h",
                    f"Estimated yield: {result['estimated_yield_percent']:.2f}%",
                    f"Gross dies/wafer: {result['gross_die_per_wafer']:,}",
                    f"Estimated good dies/batch: {result['estimated_good_die_batch']:,}",
                    "",
                    "All results are educational estimates from a simplified, unvalidated model.",
                    "Yield is a heuristic based on defect density and thickness tolerance; it is not measured fab yield.",
                )
                axis.text(0.08, 0.94, "\n".join(lines), va="top", fontsize=12, linespacing=1.7)
                pdf.savefig(report)
                for key in (
                    "growth", "thermal", "pressure", "wafer_line",
                    "wafer_map", "composition", "yield",
                ):
                    pdf.savefig(self.chart_figures[key])
        except (OSError, ValueError, RuntimeError) as error:
            messagebox.showerror("PDF export failed", str(error), parent=self.root)
            return
        messagebox.showinfo("Report exported", f"Saved report to:\n{path}", parent=self.root)

    def show_help(self):
        messagebox.showinfo(
            "Quick guide",
            "Choose a material system, substrate, standard wafer diameter, and batch size. "
            "Adjust process and yield inputs, then run the simulation. Review the wafer "
            "map, batch distribution, material estimate, and yield factors. All outputs "
            "are simulated estimates, not measured data.",
            parent=self.root,
        )

    def show_model_notes(self):
        messagebox.showinfo(
            "Model scope",
            "This release is an educational model. It uses simplified temperature and "
            "flow responses, preset material growth rates, estimated alloy incorporation, "
            "a radial wafer map, seeded wafer variation, and a Poisson defect-yield "
            "estimate. It is not calibrated to AIXTRON tools or any production process.",
            parent=self.root,
        )

    def close(self):
        self.closing = True
        if self.status_after_id is not None:
            self.root.after_cancel(self.status_after_id)
            self.status_after_id = None
        if self.simulation_poll_after_id is not None:
            self.root.after_cancel(self.simulation_poll_after_id)
            self.simulation_poll_after_id = None
        self.root.destroy()


def main():
    root = tk.Tk()
    MOCVDSimulatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

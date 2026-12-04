"""
Species.py - Ephraim Air Quality & Solar Radiation Multi-Species Desktop GUI
Developed for Dr. Ryan Thalman's Research Group (Snow College).

Features:
- Multi-dataset ingestion (2025 Ephraim instruments: CO, PM2.5, O3, NO/NO2/NOx,
  Snow College Weather Station; raw TECO 48i/49i .dat; TOA5 .dat/.csv; .xlsx)
- Species dropdowns (S1–S6) identifying species, units, and instrument source
- 1-Week sliding window navigation (Prev/Next week, week number, event presets,
  start date entry, and continuous scrubber slider)
- Pandas resampling & averaging (Raw, 5-min, 15-min, 1-hour, 8-hour, Daily)
- Timestamped CSV export (Active Window or Entire Campaign, Selected or All columns)
- Poster-aligned analytical tabs: Diel Profiles (quantile/seasonal/weekday-weekend),
  Wind & Pollution Roses, Wildfire Dual-Axis, and NAAQS Regulatory Summary
"""

import datetime as dt
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

import data_loader


FALLBACK_COLORS = ["#2563eb", "#d97706", "#7c3aed", "#0d9488", "#dc2626", "#059669", "#475569"]
SEASON_COLORS = {"Fall": "#2563eb", "Spring": "#f97316", "Summer": "#16a34a", "Winter": "#dc2626"}


class AirQualityGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Ephraim Air Quality & Meteorology GUI — Thalman Research Group (Snow College)")
        self.geometry("1380x880")
        self.minsize(1050, 700)

        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except Exception:
            pass

        # Data state
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.data_dir = os.path.join(self.base_dir, "data")
        self.loaded_files = []
        self.combined_df = None
        self.units_dict = {}
        self.available_columns = []
        self.label_to_col = {}
        self.col_to_label = {}
        self.species_coverage = {}
        self.active_campaign = "2025"

        # Navigation state
        self.min_date = None
        self.max_date = None
        self.current_start_date = None
        self.window_duration_days = 7
        self._updating_slider = False

        self._build_menu()
        self._build_layout()
        self.load_campaign("2025")

    def _build_menu(self):
        menubar = tk.Menu(self)
        filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label="Load 2025 Ephraim Campaign", command=lambda: self.load_campaign("2025"))
        filemenu.add_command(label="Load 2025 Raw TECO + Weather", command=lambda: self.load_campaign("2025_raw"))
        filemenu.add_command(label="Load Summer 2026 Campaign", command=lambda: self.load_campaign("2026"))
        filemenu.add_separator()
        filemenu.add_command(label="Open Custom Data Files...", command=self.load_custom_files)
        filemenu.add_command(label="Export Averaged CSV...", command=self.export_csv)
        filemenu.add_separator()
        filemenu.add_command(label="Exit", command=self.quit)
        menubar.add_cascade(label="File", menu=filemenu)

        helpmenu = tk.Menu(menubar, tearoff=0)
        helpmenu.add_command(label="About", command=self._show_about)
        menubar.add_cascade(label="Help", menu=helpmenu)
        self.config(menu=menubar)

    def _build_layout(self):
        main_pane = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        sidebar_frame = ttk.Frame(main_pane, width=355, padding=4)
        main_pane.add(sidebar_frame, weight=0)

        right_frame = ttk.Frame(main_pane, padding=4)
        main_pane.add(right_frame, weight=1)

        self._build_sidebar(sidebar_frame)
        self._build_tabs(right_frame)

    def _build_sidebar(self, parent):
        canvas = tk.Canvas(parent, borderwidth=0, highlightthickness=0, width=340)
        scrollbar = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=canvas.yview)
        scroll_content = ttk.Frame(canvas, padding=2)

        scroll_content.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=scroll_content, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # 1. Datasets & Campaigns
        ds_frame = ttk.LabelFrame(scroll_content, text="1. Datasets & Ingestion", padding=6)
        ds_frame.pack(fill=tk.X, pady=4)

        camp_row = ttk.Frame(ds_frame)
        camp_row.pack(fill=tk.X, pady=2)
        ttk.Button(camp_row, text="2025 Ephraim", command=lambda: self.load_campaign("2025")).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=1
        )
        ttk.Button(camp_row, text="2025 Raw", command=lambda: self.load_campaign("2025_raw")).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=1
        )
        ttk.Button(camp_row, text="Summer '26", command=lambda: self.load_campaign("2026")).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=1
        )

        ttk.Button(ds_frame, text="Open Custom Files (.csv / .dat / .xlsx)...", command=self.load_custom_files).pack(
            fill=tk.X, pady=3
        )
        self.lbl_data_status = ttk.Label(
            ds_frame, text="No data loaded.", foreground="#64748b", wraplength=315, font=("Segoe UI", 8)
        )
        self.lbl_data_status.pack(fill=tk.X, pady=2)

        # 2. Species Dropdowns (S1–S6)
        sp_frame = ttk.LabelFrame(scroll_content, text="2. Species Identification (S1–S6)", padding=6)
        sp_frame.pack(fill=tk.X, pady=4)

        cnt_row = ttk.Frame(sp_frame)
        cnt_row.pack(fill=tk.X, pady=2)
        ttk.Label(cnt_row, text="Stacked Subplots:").pack(side=tk.LEFT)
        self.var_subplot_count = tk.IntVar(value=4)
        cb_cnt = ttk.Combobox(cnt_row, textvariable=self.var_subplot_count, values=[1, 2, 3, 4, 5, 6], width=5, state="readonly")
        cb_cnt.pack(side=tk.RIGHT)
        cb_cnt.bind("<<ComboboxSelected>>", lambda e: self._on_subplot_count_changed())

        self.species_vars = []
        self.species_combos = []
        self.species_rows = []
        for i in range(6):
            row = ttk.Frame(sp_frame)
            row.pack(fill=tk.X, pady=2)
            ttk.Label(row, text=f"S{i+1}:", width=4, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
            var = tk.StringVar(value="")
            cb = ttk.Combobox(row, textvariable=var, width=32, state="readonly")
            cb.pack(side=tk.LEFT, fill=tk.X, expand=True)
            cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_active_tab())
            self.species_vars.append(var)
            self.species_combos.append(cb)
            self.species_rows.append(row)
        self._update_slot_visibility()

        # 3. 1-Week Scanning & Navigation
        nav_frame = ttk.LabelFrame(scroll_content, text="3. 1-Week Scanning & Navigation", padding=6)
        nav_frame.pack(fill=tk.X, pady=4)

        span_row = ttk.Frame(nav_frame)
        span_row.pack(fill=tk.X, pady=2)
        ttk.Label(span_row, text="Window Span:").pack(side=tk.LEFT)
        self.var_window_span = tk.StringVar(value="1 Week")
        span_cb = ttk.Combobox(
            span_row,
            textvariable=self.var_window_span,
            values=["1 Day", "3 Days", "1 Week", "2 Weeks", "1 Month (30d)", "Campaign Total"],
            width=15,
            state="readonly",
        )
        span_cb.pack(side=tk.RIGHT)
        span_cb.bind("<<ComboboxSelected>>", self._on_window_span_change)

        preset_row = ttk.Frame(nav_frame)
        preset_row.pack(fill=tk.X, pady=2)
        ttk.Label(preset_row, text="2025 Events:").pack(side=tk.LEFT)
        self.var_event_preset = tk.StringVar(value="")
        self.cb_event_preset = ttk.Combobox(
            preset_row,
            textvariable=self.var_event_preset,
            values=[p["label"] for p in data_loader.NOTABLE_2025_WEEKS],
            width=26,
            state="readonly",
        )
        self.cb_event_preset.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(4, 0))
        self.cb_event_preset.bind("<<ComboboxSelected>>", self._on_event_preset_selected)

        date_row = ttk.Frame(nav_frame)
        date_row.pack(fill=tk.X, pady=3)
        ttk.Label(date_row, text="Start Date:").pack(side=tk.LEFT)
        self.var_start_date = tk.StringVar(value="")
        ent_date = ttk.Entry(date_row, textvariable=self.var_start_date, width=13)
        ent_date.pack(side=tk.LEFT, padx=4)
        ent_date.bind("<Return>", lambda e: self._on_date_entered())
        ttk.Button(date_row, text="Go", width=4, command=self._on_date_entered).pack(side=tk.LEFT)

        btn_row = ttk.Frame(nav_frame)
        btn_row.pack(fill=tk.X, pady=3)
        ttk.Button(btn_row, text="|< Start", width=7, command=self.first_window).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        ttk.Button(btn_row, text="< Prev Wk", width=9, command=self.prev_week).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        ttk.Button(btn_row, text="Next Wk >", width=9, command=self.next_week).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)
        ttk.Button(btn_row, text="End >|", width=7, command=self.last_window).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)

        self.var_slider = tk.DoubleVar(value=0.0)
        self.slider = ttk.Scale(nav_frame, variable=self.var_slider, from_=0.0, to=100.0, orient=tk.HORIZONTAL, command=self._on_slider_moved)
        self.slider.pack(fill=tk.X, pady=3)

        self.lbl_window_info = ttk.Label(nav_frame, text="Window: --", font=("Segoe UI", 8, "bold"), foreground="#1e293b", wraplength=315)
        self.lbl_window_info.pack(fill=tk.X, pady=1)

        # 4. Averaging & Resampling
        avg_frame = ttk.LabelFrame(scroll_content, text="4. Averaging & Resampling (Pandas)", padding=6)
        avg_frame.pack(fill=tk.X, pady=4)

        avg_row = ttk.Frame(avg_frame)
        avg_row.pack(fill=tk.X, pady=2)
        ttk.Label(avg_row, text="Average Interval:").pack(side=tk.LEFT)
        self.var_avg_interval = tk.StringVar(value="1-Hour")
        cb_avg = ttk.Combobox(
            avg_row,
            textvariable=self.var_avg_interval,
            values=["Raw", "5-Minute", "15-Minute", "1-Hour", "8-Hour", "Daily"],
            width=12,
            state="readonly",
        )
        cb_avg.pack(side=tk.RIGHT)
        cb_avg.bind("<<ComboboxSelected>>", lambda e: self.refresh_active_tab())

        self.var_overlay_raw = tk.BooleanVar(value=False)
        ttk.Checkbutton(avg_frame, text="Overlay raw points on resampled plots", variable=self.var_overlay_raw, command=self.refresh_active_tab).pack(
            anchor="w", pady=2
        )

        # 5. Export with Timestamps
        exp_frame = ttk.LabelFrame(scroll_content, text="5. Save Timestamped CSV", padding=6)
        exp_frame.pack(fill=tk.X, pady=4)

        scope_row = ttk.Frame(exp_frame)
        scope_row.pack(fill=tk.X, pady=2)
        ttk.Label(scope_row, text="Export Scope:").pack(side=tk.LEFT)
        self.var_export_scope = tk.StringVar(value="Active Window")
        ttk.Combobox(scope_row, textvariable=self.var_export_scope, values=["Active Window", "Entire Campaign"], width=15, state="readonly").pack(side=tk.RIGHT)

        col_row = ttk.Frame(exp_frame)
        col_row.pack(fill=tk.X, pady=2)
        ttk.Label(col_row, text="Columns:").pack(side=tk.LEFT)
        self.var_export_cols = tk.StringVar(value="Selected Species")
        ttk.Combobox(col_row, textvariable=self.var_export_cols, values=["Selected Species", "All Loaded Columns"], width=15, state="readonly").pack(side=tk.RIGHT)

        ttk.Button(exp_frame, text="Save Averaged CSV with Timestamps...", command=self.export_csv).pack(fill=tk.X, pady=4)

    def _build_tabs(self, parent):
        self.notebook = ttk.Notebook(parent)
        self.notebook.pack(fill=tk.BOTH, expand=True)
        self.notebook.bind("<<NotebookTabChanged>>", lambda e: self.refresh_active_tab())

        # Tab 1: 1-Week Time Series
        tab_ts = ttk.Frame(self.notebook)
        self.notebook.add(tab_ts, text="1. 1-Week Time Series")
        self.fig_ts = plt.Figure(figsize=(9, 6.5), dpi=100)
        self.fig_ts.patch.set_facecolor("#ffffff")
        self.canvas_ts = FigureCanvasTkAgg(self.fig_ts, master=tab_ts)
        self.canvas_ts.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        NavigationToolbar2Tk(self.canvas_ts, tab_ts).pack(side=tk.BOTTOM, fill=tk.X)

        # Tab 2: Diel Profiles (pq3-pq5)
        tab_diel = ttk.Frame(self.notebook)
        self.notebook.add(tab_diel, text="2. Diel Profiles (Hourly / Seasonal / Wkday)")
        diel_ctrl = ttk.Frame(tab_diel, padding=4)
        diel_ctrl.pack(fill=tk.X)
        ttk.Label(diel_ctrl, text="Species for Diel Analysis:").pack(side=tk.LEFT)
        self.var_diel_species = tk.StringVar(value="")
        self.cb_diel_species = ttk.Combobox(diel_ctrl, textvariable=self.var_diel_species, width=38, state="readonly")
        self.cb_diel_species.pack(side=tk.LEFT, padx=6)
        self.cb_diel_species.bind("<<ComboboxSelected>>", lambda e: self.refresh_active_tab())
        ttk.Button(diel_ctrl, text="Export Diel Stats CSV...", command=self.export_diel_csv).pack(side=tk.RIGHT)

        self.fig_diel = plt.Figure(figsize=(9, 6), dpi=100)
        self.fig_diel.patch.set_facecolor("#ffffff")
        self.canvas_diel = FigureCanvasTkAgg(self.fig_diel, master=tab_diel)
        self.canvas_diel.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        NavigationToolbar2Tk(self.canvas_diel, tab_diel).pack(side=tk.BOTTOM, fill=tk.X)

        # Tab 3: Wind Rose & Pollution Rose (pq2-pq3)
        tab_rose = ttk.Frame(self.notebook)
        self.notebook.add(tab_rose, text="3. Wind & Pollution Rose")
        rose_ctrl = ttk.Frame(tab_rose, padding=4)
        rose_ctrl.pack(fill=tk.X)
        ttk.Label(rose_ctrl, text="Rose Variable:").pack(side=tk.LEFT)
        self.var_rose_col = tk.StringVar(value="")
        self.cb_rose_col = ttk.Combobox(rose_ctrl, textvariable=self.var_rose_col, width=38, state="readonly")
        self.cb_rose_col.pack(side=tk.LEFT, padx=6)
        self.cb_rose_col.bind("<<ComboboxSelected>>", lambda e: self.refresh_active_tab())

        ttk.Label(rose_ctrl, text="Range:").pack(side=tk.LEFT, padx=(10, 4))
        self.var_rose_scope = tk.StringVar(value="Entire Campaign")
        cb_rscope = ttk.Combobox(rose_ctrl, textvariable=self.var_rose_scope, values=["Entire Campaign", "Active Window"], width=15, state="readonly")
        cb_rscope.pack(side=tk.LEFT)
        cb_rscope.bind("<<ComboboxSelected>>", lambda e: self.refresh_active_tab())

        self.fig_rose = plt.Figure(figsize=(8, 6), dpi=100)
        self.fig_rose.patch.set_facecolor("#ffffff")
        self.canvas_rose = FigureCanvasTkAgg(self.fig_rose, master=tab_rose)
        self.canvas_rose.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        NavigationToolbar2Tk(self.canvas_rose, tab_rose).pack(side=tk.BOTTOM, fill=tk.X)

        # Tab 4: Wildfire Dual-Axis & NAAQS / Instruments (pq1, pq6)
        tab_naaqs = ttk.Frame(self.notebook)
        self.notebook.add(tab_naaqs, text="4. Wildfire Dual-Axis & NAAQS")

        wf_ctrl = ttk.Frame(tab_naaqs, padding=4)
        wf_ctrl.pack(fill=tk.X)
        ttk.Label(wf_ctrl, text="Left Y:").pack(side=tk.LEFT)
        self.var_dual_left = tk.StringVar(value="")
        self.cb_dual_left = ttk.Combobox(wf_ctrl, textvariable=self.var_dual_left, width=28, state="readonly")
        self.cb_dual_left.pack(side=tk.LEFT, padx=4)
        self.cb_dual_left.bind("<<ComboboxSelected>>", lambda e: self.refresh_active_tab())

        ttk.Label(wf_ctrl, text="Right Y:").pack(side=tk.LEFT, padx=(8, 0))
        self.var_dual_right = tk.StringVar(value="")
        self.cb_dual_right = ttk.Combobox(wf_ctrl, textvariable=self.var_dual_right, width=28, state="readonly")
        self.cb_dual_right.pack(side=tk.LEFT, padx=4)
        self.cb_dual_right.bind("<<ComboboxSelected>>", lambda e: self.refresh_active_tab())

        ttk.Button(wf_ctrl, text="Jump to Jul 27–Aug 03 Wildfire", command=lambda: self._jump_to_date_str("2025-07-27")).pack(side=tk.RIGHT)

        self.fig_dual = plt.Figure(figsize=(9, 3.6), dpi=100)
        self.fig_dual.patch.set_facecolor("#ffffff")
        self.canvas_dual = FigureCanvasTkAgg(self.fig_dual, master=tab_naaqs)
        self.canvas_dual.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        bottom_tables = ttk.PanedWindow(tab_naaqs, orient=tk.HORIZONTAL)
        bottom_tables.pack(fill=tk.BOTH, expand=False, pady=4)

        naaqs_box = ttk.LabelFrame(bottom_tables, text="NAAQS Benchmark Summary (Computed via Pandas)", padding=4)
        bottom_tables.add(naaqs_box, weight=1)
        self.tree_naaqs = ttk.Treeview(naaqs_box, columns=("species", "naaqs", "measured", "status", "notes"), show="headings", height=6)
        for col_id, title, w in [
            ("species", "Metric", 160),
            ("naaqs", "NAAQS", 85),
            ("measured", "Measured", 120),
            ("status", "Assessment", 115),
            ("notes", "Coverage", 120),
        ]:
            self.tree_naaqs.heading(col_id, text=title)
            self.tree_naaqs.column(col_id, width=w, anchor="w")
        self.tree_naaqs.pack(fill=tk.BOTH, expand=True)

        inst_box = ttk.LabelFrame(bottom_tables, text="Ephraim Station Instrumentation", padding=4)
        bottom_tables.add(inst_box, weight=1)
        self.tree_inst = ttk.Treeview(inst_box, columns=("species", "instrument", "units", "notes"), show="headings", height=6)
        for col_id, title, w in [
            ("species", "Species", 130),
            ("instrument", "Instrument", 135),
            ("units", "Units", 85),
            ("notes", "Notes", 200),
        ]:
            self.tree_inst.heading(col_id, text=title)
            self.tree_inst.column(col_id, width=w, anchor="w")
        for row in data_loader.STATION_INSTRUMENTS:
            self.tree_inst.insert("", tk.END, values=(row["species"], row["instrument"], row["units"], row["notes"]))
        self.tree_inst.pack(fill=tk.BOTH, expand=True)

    def load_campaign(self, campaign: str):
        files = data_loader.get_campaign_files(self.data_dir, campaign)
        if not files:
            messagebox.showwarning("Dataset Missing", f"No data files found for campaign '{campaign}' in {self.data_dir}")
            return
        self.active_campaign = campaign
        self.load_specific_files(files)

    def load_custom_files(self):
        files = filedialog.askopenfilenames(
            title="Select Instrument Data Files (.csv, .dat, .txt, .xlsx)",
            filetypes=[
                ("Atmospheric Data Files", "*.csv *.dat *.txt *.xlsx *.xls"),
                ("CSV Files", "*.csv"),
                ("TOA5 / TECO .dat Files", "*.dat"),
                ("Excel Files", "*.xlsx *.xls"),
                ("All Files", "*.*"),
            ],
        )
        if files:
            self.active_campaign = "custom"
            self.load_specific_files(list(files))

    def load_specific_files(self, filepaths):
        loaded_tuples = []
        for fp in filepaths:
            try:
                loaded_tuples.append(data_loader.load_dataset(fp))
            except Exception as e:
                messagebox.showerror("File Load Error", f"Failed to load {os.path.basename(fp)}:\n{e}")
                return

        if not loaded_tuples:
            return

        self.loaded_files = loaded_tuples
        self.combined_df, self.units_dict = data_loader.merge_datasets(loaded_tuples)
        if self.combined_df is None or self.combined_df.empty:
            messagebox.showwarning("Empty Data", "Loaded files produced no timestamped data.")
            return

        self.min_date = self.combined_df["TIMESTAMP"].min()
        self.max_date = self.combined_df["TIMESTAMP"].max()
        self.current_start_date = self.min_date
        self.available_columns = data_loader.order_available_columns(self.combined_df)

        # Build column <-> descriptive dropdown label maps
        self.col_to_label = {
            c: data_loader.format_species_dropdown_label(c, self.units_dict)
            for c in self.available_columns
        }
        self.label_to_col = {v: k for k, v in self.col_to_label.items()}
        dropdown_labels = [self.col_to_label[c] for c in self.available_columns]

        # Precompute per-species date coverage for informative empty-window labels
        self.species_coverage = {}
        for c in self.available_columns:
            valid_ts = self.combined_df.loc[self.combined_df[c].notna(), "TIMESTAMP"]
            if not valid_ts.empty:
                self.species_coverage[c] = (valid_ts.min().strftime("%Y-%m-%d"), valid_ts.max().strftime("%Y-%m-%d"))

        for cb in self.species_combos:
            cb["values"] = dropdown_labels

        # Smart default selections prioritizing CO, PM2.5, O3, NOx, Solar, NO2
        defaults = ["CO_ppbv", "PM25_ugm3", "O3_ppbv", "NOx_ppbv", "SlrkW", "NO2_ppbv", "CO_ppm", "O3_ppb", "NOx_ppb"]
        assigned = []
        for i, var in enumerate(self.species_vars):
            chosen = None
            for d in defaults:
                if d in self.available_columns and d not in assigned:
                    chosen = d
                    break
            if not chosen and self.available_columns:
                chosen = self.available_columns[i % len(self.available_columns)]
            if chosen:
                assigned.append(chosen)
                var.set(self.col_to_label[chosen])

        # Populate secondary analysis dropdowns
        self.cb_diel_species["values"] = dropdown_labels
        diel_def = next((c for c in ("O3_ppbv", "PM25_ugm3", "CO_ppbv", "NOx_ppbv") if c in self.available_columns), self.available_columns[0])
        self.var_diel_species.set(self.col_to_label[diel_def])

        rose_cols = [c for c in self.available_columns if c not in ("WindDir", "RECORD")]
        rose_labels = [self.col_to_label[c] for c in rose_cols]
        self.cb_rose_col["values"] = rose_labels
        rose_def = next((c for c in ("AveWindSp", "CO_ppbv", "NO_ppbv", "PM25_ugm3") if c in rose_cols), rose_cols[0] if rose_cols else "")
        if rose_def:
            self.var_rose_col.set(self.col_to_label[rose_def])

        self.cb_dual_left["values"] = dropdown_labels
        self.cb_dual_right["values"] = dropdown_labels
        left_def = next((c for c in ("PM25_ugm3", "O3_ppbv") if c in self.available_columns), self.available_columns[0])
        right_def = next((c for c in ("SlrkW", "AirTF_Avg", "CO_ppbv") if c in self.available_columns), self.available_columns[-1])
        self.var_dual_left.set(self.col_to_label[left_def])
        self.var_dual_right.set(self.col_to_label[right_def])

        file_summary = ", ".join(t[2] for t in self.loaded_files)
        span_str = f"{self.min_date.strftime('%Y-%m-%d')} to {self.max_date.strftime('%Y-%m-%d')}"
        self.lbl_data_status.config(
            text=f"Loaded {len(self.loaded_files)} file(s): {file_summary}\nSpan: {span_str} ({len(self.combined_df):,} timestamps)",
            foreground="#15803d",
        )

        self._populate_naaqs_table()
        self._update_time_controls()
        self.refresh_active_tab()

    def _selected_col(self, label_str: str) -> str:
        return self.label_to_col.get(label_str, label_str)

    def _get_active_species_cols(self):
        n = self.var_subplot_count.get()
        cols = []
        for i in range(n):
            c = self._selected_col(self.species_vars[i].get())
            if c and c in self.combined_df.columns:
                cols.append(c)
        return cols

    def _update_slot_visibility(self):
        n = self.var_subplot_count.get()
        for idx, row in enumerate(self.species_rows):
            if idx < n:
                row.pack(fill=tk.X, pady=2)
            else:
                row.pack_forget()

    def _on_subplot_count_changed(self):
        self._update_slot_visibility()
        self.refresh_active_tab()

    def _on_window_span_change(self, event=None):
        span_map = {
            "1 Day": 1,
            "3 Days": 3,
            "1 Week": 7,
            "2 Weeks": 14,
            "1 Month (30d)": 30,
            "Campaign Total": 9999,
        }
        self.window_duration_days = span_map.get(self.var_window_span.get(), 7)
        self._update_time_controls()
        self.refresh_active_tab()

    def _on_event_preset_selected(self, event=None):
        chosen = self.var_event_preset.get()
        for preset in data_loader.NOTABLE_2025_WEEKS:
            if preset["label"] == chosen:
                self._jump_to_date_str(preset["start"])
                break

    def _jump_to_date_str(self, date_text: str):
        try:
            parsed = pd.to_datetime(date_text)
        except Exception:
            return
        if self.min_date is not None:
            parsed = max(self.min_date, parsed)
        if self.max_date is not None:
            parsed = min(self.max_date, parsed)
        self.current_start_date = parsed
        self._update_time_controls()
        self.refresh_active_tab()

    def _on_date_entered(self):
        text = self.var_start_date.get().strip()
        try:
            parsed = pd.to_datetime(text)
        except Exception:
            messagebox.showwarning("Invalid Date", "Please enter a valid date in YYYY-MM-DD format.")
            return
        self._jump_to_date_str(parsed.strftime("%Y-%m-%d"))

    def first_window(self):
        if self.min_date is not None:
            self.current_start_date = self.min_date
            self._update_time_controls()
            self.refresh_active_tab()

    def prev_week(self):
        if self.current_start_date is None or self.min_date is None:
            return
        step = pd.Timedelta(days=self.window_duration_days if self.window_duration_days < 9000 else 7)
        self.current_start_date = max(self.min_date, self.current_start_date - step)
        self._update_time_controls()
        self.refresh_active_tab()

    def next_week(self):
        if self.current_start_date is None or self.max_date is None:
            return
        step = pd.Timedelta(days=self.window_duration_days if self.window_duration_days < 9000 else 7)
        candidate = self.current_start_date + step
        if candidate < self.max_date:
            self.current_start_date = candidate
            self._update_time_controls()
            self.refresh_active_tab()

    def last_window(self):
        if self.max_date is not None and self.min_date is not None:
            step = pd.Timedelta(days=self.window_duration_days if self.window_duration_days < 9000 else 7)
            self.current_start_date = max(self.min_date, self.max_date - step)
            self._update_time_controls()
            self.refresh_active_tab()

    def _on_slider_moved(self, value):
        if self._updating_slider or self.min_date is None or self.max_date is None:
            return
        total_seconds = (self.max_date - self.min_date).total_seconds()
        if total_seconds <= 0:
            return
        offset = total_seconds * (float(value) / 100.0)
        self.current_start_date = self.min_date + pd.Timedelta(seconds=offset)
        self.var_start_date.set(self.current_start_date.strftime("%Y-%m-%d"))
        self._update_window_label()
        self.refresh_active_tab()

    def _update_time_controls(self):
        if self.current_start_date is None or self.min_date is None or self.max_date is None:
            return
        self.var_start_date.set(self.current_start_date.strftime("%Y-%m-%d"))
        total_seconds = (self.max_date - self.min_date).total_seconds()
        self._updating_slider = True
        try:
            pct = 0.0 if total_seconds <= 0 else max(0.0, min(100.0, ((self.current_start_date - self.min_date).total_seconds() / total_seconds) * 100.0))
            self.var_slider.set(pct)
        finally:
            self._updating_slider = False
        self._update_window_label()

    def _get_window_bounds(self):
        start_t = self.current_start_date
        if self.window_duration_days >= 9000:
            return self.min_date, self.max_date
        end_t = min(self.max_date, start_t + pd.Timedelta(days=self.window_duration_days))
        return start_t, end_t

    def _update_window_label(self):
        if self.current_start_date is None:
            return
        start_t, end_t = self._get_window_bounds()
        week_num = int(((start_t - self.min_date).total_seconds() // (7 * 86400)) + 1)
        total_weeks = max(1, int(np.ceil((self.max_date - self.min_date).total_seconds() / (7 * 86400))))
        self.lbl_window_info.config(
            text=f"Week {week_num}/{total_weeks}: {start_t.strftime('%Y-%m-%d %H:%M')} to {end_t.strftime('%Y-%m-%d %H:%M')}"
        )

    def _get_window_df(self):
        if self.combined_df is None or self.combined_df.empty:
            return pd.DataFrame()
        start_t, end_t = self._get_window_bounds()
        mask = (self.combined_df["TIMESTAMP"] >= start_t) & (self.combined_df["TIMESTAMP"] <= end_t)
        return self.combined_df.loc[mask]

    def refresh_active_tab(self):
        if not hasattr(self, "notebook"):
            return
        tab_idx = self.notebook.index(self.notebook.select())
        if tab_idx == 0:
            self._draw_time_series()
        elif tab_idx == 1:
            self._draw_diel_profiles()
        elif tab_idx == 2:
            self._draw_wind_rose()
        elif tab_idx == 3:
            self._draw_wildfire_dual()

    def _draw_time_series(self):
        self.fig_ts.clf()
        if self.combined_df is None or self.combined_df.empty:
            ax = self.fig_ts.add_subplot(111)
            ax.text(0.5, 0.5, "No Data Loaded", ha="center", va="center", fontsize=12, color="#64748b")
            ax.set_axis_off()
            self.canvas_ts.draw()
            return

        start_t, end_t = self._get_window_bounds()
        window_raw = self._get_window_df()
        active_species = self._get_active_species_cols()

        if window_raw.empty or not active_species:
            ax = self.fig_ts.add_subplot(111)
            ax.text(0.5, 0.5, f"No records in window {start_t} to {end_t}", ha="center", va="center", fontsize=11, color="#dc2626")
            ax.set_axis_off()
            self.canvas_ts.draw()
            return

        avg_mode = self.var_avg_interval.get()
        plot_df = data_loader.resample_dataset(window_raw, avg_mode) if avg_mode != "Raw" else window_raw

        axes = self.fig_ts.subplots(len(active_species), 1, sharex=True, squeeze=False).flatten()
        for idx, (ax, sp_col) in enumerate(zip(axes, active_species)):
            meta = data_loader.get_species_meta(sp_col, self.units_dict)
            color = meta.get("color", FALLBACK_COLORS[idx % len(FALLBACK_COLORS)])
            unit = meta.get("unit", "")
            unit_lbl = f" ({unit})" if unit else ""

            if avg_mode != "Raw" and self.var_overlay_raw.get() and sp_col in window_raw.columns:
                raw_ts, raw_vals = data_loader.extract_series_with_gaps(window_raw, sp_col, self.combined_df)
                if not raw_ts.empty:
                    ax.plot(raw_ts, raw_vals, color="#cbd5e1", alpha=0.7, linewidth=0.9, label="Raw")

            if avg_mode == "Raw":
                ts_vals, y_vals = data_loader.extract_series_with_gaps(plot_df, sp_col, self.combined_df)
            else:
                ts_vals, y_vals = plot_df["TIMESTAMP"], plot_df[sp_col]

            valid_y = y_vals.dropna()
            if not valid_y.empty:
                ax.plot(ts_vals, y_vals, color=color, linewidth=1.6, label=f"{meta['short']} [{avg_mode}]")
                stats_str = f"Mean: {valid_y.mean():.2f} | Min: {valid_y.min():.2f} | Max: {valid_y.max():.2f} (n={len(valid_y)})"
                ax.plot([], [], " ", label=stats_str)
                ax.legend(loc="upper right", fontsize=8, framealpha=0.88)
            else:
                cov = self.species_coverage.get(sp_col)
                cov_msg = f" (Available: {cov[0]} to {cov[1]})" if cov else ""
                ax.text(0.5, 0.5, f"No measurements for {sp_col} in this window{cov_msg}", transform=ax.transAxes, ha="center", va="center", fontsize=9, color="#64748b")

            ax.set_ylabel(f"{meta['short']}{unit_lbl}", fontsize=9, fontweight="bold", color=color)
            ax.grid(True, linestyle="--", alpha=0.35)
            ax.tick_params(labelsize=8)
            ax.set_xlim(start_t, end_t)

        bottom_ax = axes[-1]
        if self.window_duration_days <= 1:
            bottom_ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M\n%b %d"))
        elif self.window_duration_days <= 14:
            bottom_ax.xaxis.set_major_formatter(mdates.DateFormatter("%a %m/%d\n%H:%M"))
        else:
            bottom_ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d\n%Y"))

        self.fig_ts.suptitle(
            f"Ephraim Air Quality & Meteorology — {start_t.strftime('%b %d, %Y')} to {end_t.strftime('%b %d, %Y')} [{avg_mode}]",
            fontsize=11,
            fontweight="bold",
            y=0.99,
        )
        self.fig_ts.tight_layout(rect=[0, 0.01, 1, 0.96])
        self.canvas_ts.draw()

    def _draw_diel_profiles(self):
        self.fig_diel.clf()
        sp_col = self._selected_col(self.var_diel_species.get())
        diel = data_loader.compute_diel_profile(self.combined_df, sp_col)
        if diel is None or diel.empty:
            ax = self.fig_diel.add_subplot(111)
            ax.text(0.5, 0.5, f"No valid diel data for {sp_col}", ha="center", va="center", color="#64748b")
            ax.set_axis_off()
            self.canvas_diel.draw()
            return

        meta = data_loader.get_species_meta(sp_col, self.units_dict)
        unit_str = f" ({meta['unit']})" if meta.get("unit") else ""
        hours = diel["Hour"].to_numpy()

        gs = self.fig_diel.add_gridspec(2, 2, height_ratios=[1.15, 1.0], hspace=0.36, wspace=0.22)
        ax_box = self.fig_diel.add_subplot(gs[0, :])
        ax_seas = self.fig_diel.add_subplot(gs[1, 0])
        ax_wk = self.fig_diel.add_subplot(gs[1, 1])

        # 1. Hourly Quantile Box-Whisker Profile (matching pq4/pq5)
        ax_box.vlines(hours, diel["P5"], diel["P95"], color="#3b82f6", linewidth=1.4, alpha=0.8, label="5–95%")
        ax_box.bar(hours, diel["P75"] - diel["P25"], bottom=diel["P25"], width=0.58, color="#1d4ed8", alpha=0.85, label="25–75%")
        ax_box.plot(hours, diel["Median"], color="#0284c7", linewidth=1.8, label="Median")
        ax_box.scatter(hours, diel["Mean"], color="#f97316", s=26, zorder=5, label="Mean")
        ax_box.set_title(f"Diel Profile of {meta['label']} [{meta['instrument']}]", fontsize=10, fontweight="bold")
        ax_box.set_ylabel(f"{meta['short']}{unit_str}", fontsize=9)
        ax_box.set_xlabel("Hour of Day", fontsize=9)
        ax_box.set_xticks(hours)
        ax_box.grid(True, linestyle="--", alpha=0.35)
        ax_box.legend(loc="upper right", ncol=4, fontsize=8)

        # 2. Seasonal Diel Profile (matching pq3)
        for season_name, scolor in SEASON_COLORS.items():
            if season_name in diel.columns and diel[season_name].notna().any():
                ax_seas.plot(hours, diel[season_name], color=scolor, linewidth=1.8, label=season_name)
        ax_seas.set_title(f"Seasonal Diel Profile of {meta['short']}", fontsize=9.5, fontweight="bold")
        ax_seas.set_ylabel(f"{meta['short']}{unit_str}", fontsize=8.5)
        ax_seas.set_xlabel("Hour of Day", fontsize=8.5)
        ax_seas.set_xticks(range(0, 24, 2))
        ax_seas.grid(True, linestyle="--", alpha=0.35)
        ax_seas.legend(fontsize=8)

        # 3. Weekday vs. Weekend Diel Profile (matching pq3)
        if diel["Weekday"].notna().any():
            ax_wk.plot(hours, diel["Weekday"], color="#2563eb", linewidth=1.8, label="Weekday")
        if diel["Weekend"].notna().any():
            ax_wk.plot(hours, diel["Weekend"], color="#f97316", linewidth=1.8, label="Weekend")
        ax_wk.set_title(f"Weekday vs. Weekend Diel Profile of {meta['short']}", fontsize=9.5, fontweight="bold")
        ax_wk.set_ylabel(f"{meta['short']}{unit_str}", fontsize=8.5)
        ax_wk.set_xlabel("Hour of Day", fontsize=8.5)
        ax_wk.set_xticks(range(0, 24, 2))
        ax_wk.grid(True, linestyle="--", alpha=0.35)
        ax_wk.legend(fontsize=8)

        self.canvas_diel.draw()

    def _draw_wind_rose(self):
        self.fig_rose.clf()
        val_col = self._selected_col(self.var_rose_col.get())
        src_df = self._get_window_df() if self.var_rose_scope.get() == "Active Window" else self.combined_df
        rose = data_loader.compute_wind_rose(src_df, value_col=val_col, dir_col="WindDir", n_sectors=16)

        if rose is None:
            ax = self.fig_rose.add_subplot(111)
            ax.text(0.5, 0.5, "Wind direction (WindDir) and selected variable overlap is required.", ha="center", va="center", color="#64748b")
            ax.set_axis_off()
            self.canvas_rose.draw()
            return

        ax = self.fig_rose.add_subplot(111, projection="polar")
        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)

        theta = np.deg2rad(rose["angles"])
        width = np.deg2rad(rose["sector_width"]) * 0.85
        bottom = np.zeros(len(theta))

        for lbl, color in zip(rose["bin_labels"], rose["bin_colors"]):
            heights = np.array(rose["fractions"][lbl], dtype=float)
            ax.bar(theta, heights, width=width, bottom=bottom, color=color, edgecolor="#dc2626", linewidth=0.8, alpha=0.9, label=lbl)
            bottom += heights

        meta = data_loader.get_species_meta(val_col, self.units_dict)
        unit_str = f" ({meta['unit']})" if meta.get("unit") else ""
        ax.set_title(
            f"Ephraim {meta['short']} Wind Rose{unit_str} — {self.var_rose_scope.get()} (n={rose['total_samples']:,})",
            fontsize=11,
            fontweight="bold",
            pad=16,
        )
        ax.legend(title=f"{meta['short']}{unit_str}", loc="lower right", bbox_to_anchor=(1.28, 0.0), fontsize=8, title_fontsize=8.5)
        self.fig_rose.tight_layout()
        self.canvas_rose.draw()

    def _draw_wildfire_dual(self):
        self.fig_dual.clf()
        window_raw = self._get_window_df()
        left_col = self._selected_col(self.var_dual_left.get())
        right_col = self._selected_col(self.var_dual_right.get())
        avg_mode = self.var_avg_interval.get()
        plot_df = data_loader.resample_dataset(window_raw, avg_mode) if avg_mode != "Raw" else window_raw

        if plot_df.empty or left_col not in plot_df.columns:
            ax = self.fig_dual.add_subplot(111)
            ax.text(0.5, 0.5, "No overlapping data in active window.", ha="center", va="center", color="#64748b")
            ax.set_axis_off()
            self.canvas_dual.draw()
            return

        ax1 = self.fig_dual.add_subplot(111)
        m1 = data_loader.get_species_meta(left_col, self.units_dict)
        ts1, y1 = (
            data_loader.extract_series_with_gaps(plot_df, left_col, self.combined_df)
            if avg_mode == "Raw"
            else (plot_df["TIMESTAMP"], plot_df[left_col])
        )
        l1 = ax1.plot(ts1, y1, color=m1["color"], linewidth=1.7, label=f"{m1['short']} ({m1['unit']})")
        ax1.set_ylabel(f"{m1['short']} ({m1['unit']})", color=m1["color"], fontweight="bold", fontsize=9)
        ax1.tick_params(axis="y", labelcolor=m1["color"], labelsize=8)
        ax1.grid(True, linestyle="--", alpha=0.35)

        lines = l1
        if right_col and right_col in plot_df.columns and right_col != left_col:
            ax2 = ax1.twinx()
            m2 = data_loader.get_species_meta(right_col, self.units_dict)
            ts2, y2 = (
                data_loader.extract_series_with_gaps(plot_df, right_col, self.combined_df)
                if avg_mode == "Raw"
                else (plot_df["TIMESTAMP"], plot_df[right_col])
            )
            l2 = ax2.plot(ts2, y2, color=m2["color"], linewidth=1.4, linestyle="-", alpha=0.85, label=f"{m2['short']} ({m2['unit']})")
            ax2.set_ylabel(f"{m2['short']} ({m2['unit']})", color=m2["color"], fontweight="bold", fontsize=9)
            ax2.tick_params(axis="y", labelcolor=m2["color"], labelsize=8)
            lines = l1 + l2

        labels = [ln.get_label() for ln in lines]
        ax1.legend(lines, labels, loc="upper left", fontsize=8)
        start_t, end_t = self._get_window_bounds()
        ax1.set_title(
            f"Dual-Species Window Overlay: {start_t.strftime('%Y-%m-%d')} to {end_t.strftime('%Y-%m-%d')} [{avg_mode}]",
            fontsize=10,
            fontweight="bold",
        )
        ax1.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d\n%H:%M"))
        self.fig_dual.tight_layout()
        self.canvas_dual.draw()

    def _populate_naaqs_table(self):
        for item in self.tree_naaqs.get_children():
            self.tree_naaqs.delete(item)
        for row in data_loader.compute_naaqs_summary(self.combined_df):
            self.tree_naaqs.insert("", tk.END, values=(row["species"], row["naaqs"], row["measured"], row["status"], row["notes"]))

    def export_csv(self):
        if self.combined_df is None or self.combined_df.empty:
            messagebox.showwarning("No Data", "Load a dataset before exporting.")
            return

        avg_mode = self.var_avg_interval.get()
        use_window = self.var_export_scope.get() == "Active Window"
        src_df = self._get_window_df() if use_window else self.combined_df
        if src_df.empty:
            messagebox.showwarning("Empty Selection", "The active window has no records to export.")
            return

        selected_cols = self._get_active_species_cols() if self.var_export_cols.get() == "Selected Species" else None
        if selected_cols is not None:
            keep = ["TIMESTAMP"] + [c for c in selected_cols if c in src_df.columns]
            src_df = src_df[keep]

        export_df = data_loader.resample_dataset(src_df, avg_mode)
        start_tag = src_df["TIMESTAMP"].min().strftime("%Y%m%d")
        end_tag = src_df["TIMESTAMP"].max().strftime("%Y%m%d")
        gen_tag = dt.datetime.now().strftime("%H%M%S")
        interval_tag = avg_mode.replace("-", "").replace(" ", "")
        default_name = f"Ephraim_{interval_tag}_{start_tag}_to_{end_tag}_{gen_tag}.csv"

        out_path = filedialog.asksaveasfilename(
            title="Save Averaged CSV with Timestamps",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if out_path:
            try:
                data_loader.export_to_csv(export_df, out_path)
                messagebox.showinfo("Export Successful", f"Saved {len(export_df):,} rows with timestamps to:\n{out_path}")
            except Exception as e:
                messagebox.showerror("Export Failed", f"Failed to export CSV:\n{e}")

    def export_diel_csv(self):
        sp_col = self._selected_col(self.var_diel_species.get())
        diel = data_loader.compute_diel_profile(self.combined_df, sp_col)
        if diel is None or diel.empty:
            messagebox.showwarning("No Diel Data", "No diel statistics available for this species.")
            return
        out_path = filedialog.asksaveasfilename(
            title="Save Diel Profile Statistics CSV",
            defaultextension=".csv",
            initialfile=f"{sp_col}_diel_statistics.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if out_path:
            diel.to_csv(out_path, index=False)
            messagebox.showinfo("Export Successful", f"Saved 24-hour diel statistics to:\n{out_path}")

    def _show_about(self):
        messagebox.showinfo(
            "About Ephraim Air Quality GUI",
            "Ephraim Air Quality & Solar Radiation Analysis GUI\n"
            "Dr. Ryan Thalman Research Group — Snow College\n\n"
            "Includes 2025 gathered instrument datasets:\n"
            "• O3 (TECO 49i, ppbv)\n"
            "• CO (TECO 48i, ppbv)\n"
            "• NO / NO2 / NOx (Teledyne T400/NOx, ppbv)\n"
            "• PM2.5 (TECO Sharp 5030, ug/m^3)\n"
            "• Snow College Weather Station (15-min TOA5)\n\n"
            "Powered by Python, Pandas, Matplotlib, and Tkinter.",
        )


if __name__ == "__main__":
    app = AirQualityGUI()
    app.mainloop()

"""
data_loader.py - Multi-Instrument Atmospheric & Meteorological Data Engine
Developed for Dr. Ryan Thalman's Research Group at Snow College (Ephraim, UT).

Supports:
- 2025 Ephraim Campaign processed instrument CSVs (TECO 49i O3, TECO 48i CO,
  Teledyne NO/NO2/NOx, TECO Sharp 5030 PM2.5, Snow College Weather Station)
- Raw Thermo/TECO iSeries .dat files (48i, 49i) with thermal QC
- Campbell Scientific TOA5 (.dat / .csv) weather & solar radiometer files
- Standard station CSV/TXT files (including Igor Pro 1904-epoch timestamps)
- Multi-sheet Excel (.xlsx) workbooks
- Pandas merging, deduplication, gap-aware series slicing, resampling/averaging,
  diel statistics (hourly quantiles, seasonal, weekday/weekend), wind/pollution
  rose binning, NAAQS regulatory calculations, and timestamped CSV export.
"""

import csv
import os
import re
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


# Canonical renaming map so instrument columns map cleanly to unified species names
RAW_COLUMN_ALIASES: Dict[str, str] = {
    "O3_filtered1": "O3_ppbv",
    "CO_corrected1": "CO_ppbv",
    "CO_corrected": "CO_ppbv",
    "NO_ppbv_15min": "NO_ppbv",
    "NO2_ppbv_15min": "NO2_ppbv",
    "NOx_ppbv_15min": "NOx_ppbv",
    "PM_avg": "PM25_ugm3",
    "PM 2.5 (ug/m3)": "PM25_ugm3",
    "SolarRad_kw_m2": "SlrkW",
    "solar radiation": "SlrkW",
    "AvgTempF": "AirTF_Avg",
    "AvgWindmph": "AveWindSp",
    "WindDirDEg": "WindDir",
    "RH": "RH_Avg",
    "O3 (ppb)": "O3_ppb",
    "O3(ppb)": "O3_ppb",
    "CO (ppb)": "CO_ppb",
    "CO(ppb)": "CO_ppb",
    "NO(ppb)": "NO_ppb",
    "NOx(ppb)": "NOx_ppb",
    "PM2.5": "PM25_ugm3",
}

# Unified species metadata: display label, unit, instrument, and consistent color
SPECIES_CATALOG: Dict[str, Dict[str, str]] = {
    "CO_ppbv": {
        "label": "CO (Carbon Monoxide)",
        "short": "CO",
        "unit": "ppbv",
        "instrument": "TECO 48i",
        "color": "#dc2626",
    },
    "PM25_ugm3": {
        "label": "PM2.5 (Fine Particulate)",
        "short": "PM2.5",
        "unit": "ug/m^3",
        "instrument": "TECO Sharp 5030",
        "color": "#0d9488",
    },
    "O3_ppbv": {
        "label": "O3 (Ozone)",
        "short": "O3",
        "unit": "ppbv",
        "instrument": "TECO 49i",
        "color": "#0284c7",
    },
    "NOx_ppbv": {
        "label": "NOx (Nitrogen Oxides)",
        "short": "NOx",
        "unit": "ppbv",
        "instrument": "Teledyne T400 / NOx",
        "color": "#7c3aed",
    },
    "NO_ppbv": {
        "label": "NO (Nitric Oxide)",
        "short": "NO",
        "unit": "ppbv",
        "instrument": "Teledyne T400 / NOx",
        "color": "#9333ea",
    },
    "NO2_ppbv": {
        "label": "NO2 (Nitrogen Dioxide)",
        "short": "NO2",
        "unit": "ppbv",
        "instrument": "Teledyne T400 / NOx",
        "color": "#6b21a8",
    },
    "SlrkW": {
        "label": "Solar Radiation",
        "short": "Solar Rad",
        "unit": "kW/m^2",
        "instrument": "Snow College Wx",
        "color": "#d97706",
    },
    "AirTF_Avg": {
        "label": "Air Temperature",
        "short": "Temp",
        "unit": "Deg F",
        "instrument": "Snow College Wx",
        "color": "#e11d48",
    },
    "RH_Avg": {
        "label": "Relative Humidity",
        "short": "RH",
        "unit": "%",
        "instrument": "Snow College Wx",
        "color": "#2563eb",
    },
    "AveWindSp": {
        "label": "Wind Speed",
        "short": "Wind Speed",
        "unit": "mph",
        "instrument": "Snow College Wx",
        "color": "#475569",
    },
    "WindGust": {
        "label": "Wind Gust",
        "short": "Wind Gust",
        "unit": "mph",
        "instrument": "Snow College Wx",
        "color": "#64748b",
    },
    "WindDir": {
        "label": "Wind Direction",
        "short": "Wind Dir",
        "unit": "degrees",
        "instrument": "Snow College Wx",
        "color": "#334155",
    },
    "BP_inHg": {
        "label": "Barometric Pressure",
        "short": "Pressure",
        "unit": "inHg",
        "instrument": "Snow College Wx",
        "color": "#0f766e",
    },
    "Rain_Tot": {
        "label": "Rainfall",
        "short": "Rain",
        "unit": "inch",
        "instrument": "Snow College Wx",
        "color": "#0369a1",
    },
    # Summer 2026 & Raw TECO variants
    "CO_ppm": {
        "label": "CO (Carbon Monoxide)",
        "short": "CO",
        "unit": "ppm",
        "instrument": "EPMU1",
        "color": "#dc2626",
    },
    "CO_ppb": {
        "label": "CO (Carbon Monoxide)",
        "short": "CO",
        "unit": "ppbv",
        "instrument": "TECO 48i",
        "color": "#dc2626",
    },
    "CO_raw_ppbv": {
        "label": "CO Raw Signal (48i)",
        "short": "CO Raw",
        "unit": "ppbv",
        "instrument": "TECO 48i Raw",
        "color": "#ef4444",
    },
    "O3_ppb": {
        "label": "O3 (Ozone)",
        "short": "O3",
        "unit": "ppbv",
        "instrument": "EPMU1 / 49i",
        "color": "#0284c7",
    },
    "O3_raw_ppbv": {
        "label": "O3 Raw (49i)",
        "short": "O3 Raw",
        "unit": "ppbv",
        "instrument": "TECO 49i Raw",
        "color": "#0ea5e9",
    },
    "PM10_ugm3": {
        "label": "PM10 (Coarse Particulate)",
        "short": "PM10",
        "unit": "ug/m^3",
        "instrument": "EPMU1",
        "color": "#059669",
    },
    "NOx_ppb": {
        "label": "NOx (Nitrogen Oxides)",
        "short": "NOx",
        "unit": "ppbv",
        "instrument": "EPMU1",
        "color": "#7c3aed",
    },
    "NO_ppb": {
        "label": "NO (Nitric Oxide)",
        "short": "NO",
        "unit": "ppbv",
        "instrument": "EPMU1",
        "color": "#9333ea",
    },
    "NO2_ppb": {
        "label": "NO2 (Nitrogen Dioxide)",
        "short": "NO2",
        "unit": "ppbv",
        "instrument": "EPMU1",
        "color": "#6b21a8",
    },
}

DEFAULT_SPECIES_ORDER: List[str] = [
    "CO_ppbv",
    "PM25_ugm3",
    "O3_ppbv",
    "NOx_ppbv",
    "NO_ppbv",
    "NO2_ppbv",
    "SlrkW",
    "AirTF_Avg",
    "AveWindSp",
    "RH_Avg",
    "CO_ppm",
    "O3_ppb",
    "NOx_ppb",
    "CO_raw_ppbv",
    "O3_raw_ppbv",
]

INTERVAL_MAP: Dict[str, str] = {
    "Raw": "Raw",
    "raw": "Raw",
    "5-Minute": "5min",
    "5min": "5min",
    "15-Minute": "15min",
    "15min": "15min",
    "1-Hour": "1h",
    "1h": "1h",
    "8-Hour": "8h",
    "8h": "8h",
    "Daily": "1D",
    "1d": "1D",
    "1D": "1D",
}

NOTABLE_2025_WEEKS: List[Dict[str, str]] = [
    {"label": "Week 1: Winter Start (Jan 01 – Jan 08, 2025)", "start": "2025-01-01"},
    {"label": "Week 3: Winter Inversion (Jan 15 – Jan 22, 2025)", "start": "2025-01-15"},
    {"label": "Week 16: Spring O3 High (Apr 16 – Apr 23, 2025)", "start": "2025-04-16"},
    {"label": "Week 31: Monroe Canyon Wildfire (Jul 27 – Aug 03, 2025)", "start": "2025-07-27"},
    {"label": "Week 38: All 6 Species Active (Sep 14 – Sep 21, 2025)", "start": "2025-09-14"},
    {"label": "Week 52: Late-Dec High CO (Dec 24 – Dec 31, 2025)", "start": "2025-12-24"},
]

STATION_INSTRUMENTS: List[Dict[str, str]] = [
    {"species": "O3 (Ozone)", "instrument": "TECO 49i", "units": "ppbv", "notes": "UV photometric analyzer (filtered hourly)"},
    {"species": "NO / NO2 / NOx", "instrument": "Teledyne T400 / NOx", "units": "ppbv", "notes": "15-min averages (Jul 18 – Dec 31, 2025)"},
    {"species": "CO (Carbon Monoxide)", "instrument": "TECO 48i", "units": "ppbv", "notes": "Gas filter correlation (corrected hourly)"},
    {"species": "PM2.5", "instrument": "TECO Sharp 5030", "units": "ug/m^3", "notes": "Nephelometer + beta attenuation (15-min avg)"},
    {"species": "Dilution Calibrator", "instrument": "Teledyne 700e", "units": "—", "notes": "Multipoint zero/span calibration system"},
    {"species": "Meteorology & Solar", "instrument": "Snow College Weather Station", "units": "Deg F, mph, kW/m^2", "notes": "CR1000 TOA5 15-min weather & solar"},
]

SEASON_MONTHS = {
    12: "Winter", 1: "Winter", 2: "Winter",
    3: "Spring", 4: "Spring", 5: "Spring",
    6: "Summer", 7: "Summer", 8: "Summer",
    9: "Fall", 10: "Fall", 11: "Fall",
}


def get_species_meta(col_name: str, units_dict: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Return display label, unit, instrument, and color for a column."""
    if col_name in SPECIES_CATALOG:
        info = dict(SPECIES_CATALOG[col_name])
    else:
        unit_hint = (units_dict or {}).get(col_name, "")
        info = {
            "label": col_name,
            "short": col_name,
            "unit": unit_hint,
            "instrument": "Loaded Dataset",
            "color": "#2563eb",
        }
    if units_dict and col_name in units_dict and units_dict[col_name]:
        info["unit"] = units_dict[col_name]
    return info


def format_species_dropdown_label(col_name: str, units_dict: Optional[Dict[str, str]] = None) -> str:
    """Create an informative species identifier string for dropdown menus."""
    meta = get_species_meta(col_name, units_dict)
    unit = meta.get("unit", "")
    short = meta.get("label", col_name)
    inst = meta.get("instrument", "")
    parts = [f"{col_name}"]
    if short and short != col_name:
        parts.append(f"— {short}")
    if unit:
        parts.append(f"({unit})")
    if inst and inst != "Loaded Dataset":
        parts.append(f"[{inst}]")
    return " ".join(parts)


def detect_file_type(filepath: str) -> str:
    """Detect whether a file is Excel, Campbell Scientific TOA5, Thermo/TECO .dat, or CSV."""
    ext = os.path.splitext(filepath)[1].lower()
    if ext in (".xlsx", ".xls"):
        return "XLSX"
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            head_lines = [f.readline().strip() for _ in range(12)]
        if head_lines and (head_lines[0].startswith('"TOA5"') or head_lines[0].startswith("TOA5")):
            return "TOA5"
        if any(line.startswith(";;") for line in head_lines) and any(
            line.startswith("Time") for line in head_lines
        ):
            return "TECO_DAT"
    except Exception:
        pass
    return "CSV"


def _infer_unit_from_name(col_name: str) -> str:
    """Infer physical units from a column name when metadata is absent."""
    if col_name in SPECIES_CATALOG:
        return SPECIES_CATALOG[col_name]["unit"]
    lower_col = col_name.lower()
    m = re.search(r"[\(_]([a-zA-Z0-9/%^]+)[\)]?$", col_name)
    if m:
        token = m.group(1)
        if token.lower() in ("ppb", "ppbv", "ppm", "ugm3", "ug/m3", "mph", "deg", "inhg"):
            return token
    if "slr" in lower_col or "solar" in lower_col:
        return "kW/m^2"
    if "pm" in lower_col:
        return "ug/m^3"
    if "o3" in lower_col or re.search(r"\bno[2x]?\b", lower_col):
        return "ppbv"
    if "co_ppm" in lower_col:
        return "ppm"
    if "co" in lower_col:
        return "ppbv"
    if "temp" in lower_col or "airt" in lower_col:
        return "Deg F"
    if "rh" in lower_col:
        return "%"
    if "wind" in lower_col and "dir" not in lower_col:
        return "mph"
    if "dir" in lower_col:
        return "degrees"
    return ""


def _normalize_dataframe(df: pd.DataFrame, raw_units: Optional[Dict[str, str]] = None) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """Apply canonical species aliases, coerce numeric values, sort, and deduplicate timestamps."""
    out = df.copy()
    rename_map = {c: RAW_COLUMN_ALIASES[c] for c in out.columns if c in RAW_COLUMN_ALIASES}
    if rename_map:
        out = out.rename(columns=rename_map)

    units_dict: Dict[str, str] = {}
    if raw_units:
        for orig_col, unit_val in raw_units.items():
            target_col = RAW_COLUMN_ALIASES.get(orig_col, orig_col)
            if unit_val and unit_val not in ("TS", "RN"):
                units_dict[target_col] = unit_val

    for col in out.columns:
        if col == "TIMESTAMP":
            continue
        out[col] = pd.to_numeric(out[col], errors="coerce")
        if col not in units_dict:
            inferred = _infer_unit_from_name(col)
            if inferred:
                units_dict[col] = inferred

    out = out.dropna(subset=["TIMESTAMP"]).sort_values("TIMESTAMP")
    # Drop completely empty unnamed columns
    drop_empty = [c for c in out.columns if c != "TIMESTAMP" and str(c).startswith("Unnamed:") and out[c].isna().all()]
    if drop_empty:
        out = out.drop(columns=drop_empty)

    # Deduplicate overlapping timestamps (e.g. logger restarts or DST overlap)
    if out["TIMESTAMP"].duplicated().any():
        numeric_cols = [c for c in out.columns if c != "TIMESTAMP"]
        out = out.groupby("TIMESTAMP", as_index=False)[numeric_cols].mean()

    out = out.reset_index(drop=True)
    return out, units_dict


def _parse_timestamp_series(series: pd.Series) -> pd.Series:
    """Parse standard datetime strings or Igor Pro 1904-epoch seconds into naive Timestamps."""
    num_vals = pd.to_numeric(series, errors="coerce")
    if num_vals.notna().all() and len(num_vals) > 0 and num_vals.median() > 2_000_000_000:
        ts = pd.to_datetime(num_vals, unit="s", origin="1904-01-01", errors="coerce")
    else:
        ts = pd.to_datetime(series, errors="coerce")
    if getattr(ts.dt, "tz", None) is not None:
        ts = ts.dt.tz_localize(None)
    return ts


def load_toa5_file(filepath: str) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """Parse a Campbell Scientific TOA5 datalogger file (e.g. SnowWx_2025.csv, Thalman_*.dat)."""
    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        reader = csv.reader(f)
        _meta = next(reader)
        col_names = [c.strip() for c in next(reader)]
        units = [u.strip() for u in next(reader)]
        _proc = next(reader)

    raw_units = {col: u for col, u in zip(col_names, units) if u and u not in ("TS", "RN", "")}

    df = pd.read_csv(
        filepath,
        skiprows=4,
        names=col_names,
        encoding="utf-8",
        encoding_errors="ignore",
        na_values=["NAN", "NaN", "-9999", "INF", "-INF", ""],
    )

    ts_col = next(
        (c for c in df.columns if "timestamp" in c.lower() or c.lower() in ("ts", "date", "datetime")),
        df.columns[0],
    )
    df["TIMESTAMP"] = _parse_timestamp_series(df[ts_col])
    if ts_col != "TIMESTAMP":
        df = df.drop(columns=[ts_col])

    # Deprioritize / remove internal CR1000 RECORD counter if desired? Keep if present, handled gracefully
    return _normalize_dataframe(df, raw_units)


def load_teco_dat_file(filepath: str, max_internal_temp_c: float = 45.0) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """
    Parse raw Thermo/TECO iSeries instrument .dat files (48i CO, 49i O3).
    Applies the thermal stability filter (bncht/intt <= 45 C) when temperature columns are present.
    """
    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()

    header_idx = next((i for i, line in enumerate(lines) if line.startswith("Time")), -1)
    if header_idx == -1:
        raise ValueError(f"Could not find TECO 'Time Date ...' header in {filepath}")

    headers = lines[header_idx].split()
    rows = []
    for line in lines[header_idx + 1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith(";;"):
            continue
        parts = stripped.split()
        if len(parts) == len(headers):
            rows.append(parts)

    df = pd.DataFrame(rows, columns=headers)
    for col in df.columns:
        if col not in ("Time", "Date", "Flags"):
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df["TIMESTAMP"] = pd.to_datetime(df["Date"] + " " + df["Time"], format="%m-%d-%y %H:%M", errors="coerce")

    # Thermal QC consistent with Thalman Research Group 2025 processing scripts
    for temp_col in ("bncht", "intt"):
        if temp_col in df.columns:
            df = df[df[temp_col].isna() | (df[temp_col] <= max_internal_temp_c)]

    raw_units = {}
    rename_map = {}
    if "co" in df.columns:
        rename_map["co"] = "CO_raw_ppbv"
        raw_units["CO_raw_ppbv"] = "ppbv"
    if "o3" in df.columns:
        rename_map["o3"] = "O3_raw_ppbv"
        raw_units["O3_raw_ppbv"] = "ppbv"

    keep_cols = ["TIMESTAMP"] + [
        c for c in df.columns if c not in ("TIMESTAMP", "Time", "Date", "Flags")
    ]
    df = df[keep_cols].rename(columns=rename_map)
    return _normalize_dataframe(df, raw_units)


def _find_timestamp_column(columns: List[str]) -> Optional[str]:
    """Identify the timestamp column in standard CSV/Excel tables."""
    exact_candidates = (
        "timestamp",
        "datetime",
        "date_time",
        "date time",
        "wxdatetime",
        "datetimew1",
        "datetimeco1",
        "nox_start_15min",
        "pm_start_15min",
        "date",
        "time",
    )
    lower_map = {str(c).strip().lower(): c for c in columns}
    for cand in exact_candidates:
        if cand in lower_map:
            return lower_map[cand]
    for col in columns:
        low = str(col).strip().lower()
        if any(tok in low for tok in ("timestamp", "datetime", "start_15min", "date_time")):
            return col
    return None


def load_standard_csv(filepath: str) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """Parse standard air quality / weather CSV or TXT files."""
    df = pd.read_csv(
        filepath,
        encoding="utf-8",
        encoding_errors="ignore",
        na_values=["NAN", "NaN", "-9999", "null", "None", ""],
    )
    df.columns = [str(c).strip().strip('"') for c in df.columns]

    ts_col = _find_timestamp_column(list(df.columns))
    if ts_col is None:
        ts_col = df.columns[0]

    df["TIMESTAMP"] = _parse_timestamp_series(df[ts_col])
    if ts_col != "TIMESTAMP":
        df = df.drop(columns=[ts_col])

    return _normalize_dataframe(df)


def load_excel_file(filepath: str) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """Load non-empty sheets from an Excel (.xlsx) workbook and merge on timestamp."""
    xl = pd.ExcelFile(filepath)
    sheet_tuples = []
    for sheet in xl.sheet_names:
        sdf = xl.parse(sheet)
        if sdf.empty:
            continue
        sdf.columns = [str(c).strip() for c in sdf.columns]
        ts_col = _find_timestamp_column(list(sdf.columns)) or sdf.columns[0]
        sdf["TIMESTAMP"] = _parse_timestamp_series(sdf[ts_col])
        if sdf["TIMESTAMP"].notna().sum() == 0:
            continue
        if ts_col != "TIMESTAMP":
            sdf = sdf.drop(columns=[ts_col])
        for drop_col in ("Time", "Date", "Flags"):
            if drop_col in sdf.columns:
                sdf = sdf.drop(columns=[drop_col])
        norm_df, units = _normalize_dataframe(sdf)
        sheet_tuples.append((norm_df, units, f"{os.path.basename(filepath)}[{sheet}]"))

    if not sheet_tuples:
        raise ValueError(f"No valid timestamped data sheets found in {filepath}")
    merged, all_units = merge_datasets(sheet_tuples)
    return merged, all_units


def load_dataset(filepath: str) -> Tuple[pd.DataFrame, Dict[str, str], str]:
    """Load any supported file and return (dataframe, units_dict, filename)."""
    ftype = detect_file_type(filepath)
    readers = {
        "TOA5": load_toa5_file,
        "TECO_DAT": load_teco_dat_file,
        "XLSX": load_excel_file,
        "CSV": load_standard_csv,
    }
    df, units = readers[ftype](filepath)
    return df, units, os.path.basename(filepath)


def merge_datasets(dataset_tuples: List[Tuple[pd.DataFrame, Dict[str, str], str]]) -> Tuple[Optional[pd.DataFrame], Dict[str, str]]:
    """
    Merge multiple datasets (df, units, filename) into a single unified DataFrame.
    Uses outer join on TIMESTAMP and disambiguates overlapping column names.
    """
    if not dataset_tuples:
        return None, {}

    combined_df: Optional[pd.DataFrame] = None
    all_units: Dict[str, str] = {}

    for df, units, fname in dataset_tuples:
        if df is None or df.empty:
            continue
        all_units.update(units)
        clean_df = df.copy()
        if combined_df is None:
            combined_df = clean_df
            continue

        dup_cols = [c for c in clean_df.columns if c in combined_df.columns and c != "TIMESTAMP"]
        if dup_cols:
            prefix = os.path.splitext(fname)[0].split(".")[0]
            rename_map = {c: f"{prefix}_{c}" for c in dup_cols}
            clean_df = clean_df.rename(columns=rename_map)
            for old_c, new_c in rename_map.items():
                if old_c in all_units:
                    all_units[new_c] = all_units[old_c]

        combined_df = pd.merge(combined_df, clean_df, on="TIMESTAMP", how="outer")

    if combined_df is None:
        return None, {}

    combined_df = combined_df.sort_values("TIMESTAMP").reset_index(drop=True)
    return combined_df, all_units


def order_available_columns(df: pd.DataFrame) -> List[str]:
    """Order numeric columns with core air-quality species first, keeping RECORD last."""
    numeric_cols = [
        c for c in df.columns
        if c != "TIMESTAMP" and pd.api.types.is_numeric_dtype(df[c]) and not df[c].isna().all()
    ]
    priority_rank = {col: idx for idx, col in enumerate(DEFAULT_SPECIES_ORDER)}

    def sort_key(col: str):
        if col == "RECORD":
            return (2, 999, col)
        if col in priority_rank:
            return (0, priority_rank[col], col)
        return (1, 0, col.lower())

    return sorted(numeric_cols, key=sort_key)


def get_campaign_files(data_dir: str, campaign: str = "2025") -> List[str]:
    """Return ordered list of data files for '2025', '2025_raw', or '2026' campaigns."""
    if campaign == "2025":
        candidates = [
            os.path.join(data_dir, "2025", "EPH_2025_O3.csv"),
            os.path.join(data_dir, "2025", "EPH_CO_2025.csv"),
            os.path.join(data_dir, "2025", "EPH_NOx_ppbv.csv"),
            os.path.join(data_dir, "2025", "EPH_PM25_2025.csv"),
            os.path.join(data_dir, "2025", "SnowWx_2025.csv"),
        ]
    elif campaign == "2025_raw":
        candidates = [
            os.path.join(data_dir, "2025", "raw", "49i 012026 1309.dat"),
            os.path.join(data_dir, "2025", "raw", "48i 012626 0812.dat"),
            os.path.join(data_dir, "2025", "EPH_NOx_ppbv.csv"),
            os.path.join(data_dir, "2025", "EPH_PM25_2025.csv"),
            os.path.join(data_dir, "2025", "SnowWx_2025.csv"),
        ]
    else:
        candidates = [
            os.path.join(data_dir, "Thalman_260730_5min.dat"),
            os.path.join(data_dir, "EPMU1_Summer2026.csv"),
        ]
    return [p for p in candidates if os.path.exists(p)]


def resample_dataset(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    """Resample numeric columns to the requested interval ('Raw', '5min', '15min', '1h', '8h', '1D')."""
    if df is None or df.empty or interval in (None, "", "Raw", "raw"):
        return df

    freq = INTERVAL_MAP.get(interval, interval)
    if freq == "Raw":
        return df

    temp = df.set_index("TIMESTAMP")
    numeric_cols = temp.select_dtypes(include=[np.number])
    if numeric_cols.empty:
        return df[["TIMESTAMP"]].copy()
    resampled = numeric_cols.resample(freq).mean().reset_index()
    return resampled


def extract_series_with_gaps(
    df: pd.DataFrame,
    col: str,
    full_df_cadence_source: Optional[pd.DataFrame] = None,
) -> Tuple[pd.Series, pd.Series]:
    """
    Extract (timestamps, values) for Raw plotting across mixed-cadence outer-joined data.
    Drops NaNs introduced solely by other instruments' timestamps while inserting NaN breaks
    across genuine multi-interval outages so missing periods are never bridged linearly.
    """
    if df is None or df.empty or col not in df.columns:
        return pd.Series(dtype="datetime64[ns]"), pd.Series(dtype=float)

    valid = df.loc[df[col].notna(), ["TIMESTAMP", col]].sort_values("TIMESTAMP")
    if valid.empty:
        return pd.Series(dtype="datetime64[ns]"), pd.Series(dtype=float)

    # Estimate native cadence from the full column if provided
    ref = full_df_cadence_source if full_df_cadence_source is not None else df
    ref_valid_ts = ref.loc[ref[col].notna(), "TIMESTAMP"].sort_values() if col in ref.columns else valid["TIMESTAMP"]
    diffs = ref_valid_ts.diff().dropna()
    positive_diffs = diffs[diffs > pd.Timedelta(0)]
    native_step = positive_diffs.median() if not positive_diffs.empty else pd.Timedelta(hours=1)
    gap_threshold = max(native_step * 2.5, pd.Timedelta(minutes=30))

    ts_arr = valid["TIMESTAMP"].to_numpy()
    val_arr = valid[col].to_numpy(dtype=float)
    if len(ts_arr) < 2:
        return valid["TIMESTAMP"].reset_index(drop=True), valid[col].reset_index(drop=True)

    step_diffs = pd.Series(ts_arr).diff()
    gap_indices = np.where(step_diffs > gap_threshold)[0]
    if len(gap_indices) == 0:
        return valid["TIMESTAMP"].reset_index(drop=True), valid[col].reset_index(drop=True)

    out_ts: List[pd.Timestamp] = []
    out_val: List[float] = []
    gap_set = set(gap_indices.tolist())
    for i in range(len(ts_arr)):
        if i in gap_set:
            mid = pd.Timestamp(ts_arr[i - 1]) + (pd.Timestamp(ts_arr[i]) - pd.Timestamp(ts_arr[i - 1])) / 2
            out_ts.append(mid)
            out_val.append(np.nan)
        out_ts.append(pd.Timestamp(ts_arr[i]))
        out_val.append(float(val_arr[i]))

    return pd.Series(out_ts), pd.Series(out_val)


def compute_diel_profile(df: pd.DataFrame, col: str) -> Optional[pd.DataFrame]:
    """
    Compute hourly (0..23) diel statistics matching the poster profiles:
    Mean, Median, P5, P25, P75, P95, Count, Seasonal means (Winter/Spring/Summer/Fall),
    and Weekday vs. Weekend means.
    """
    if df is None or df.empty or col not in df.columns:
        return None

    sub = df.loc[df[col].notna(), ["TIMESTAMP", col]].copy()
    if sub.empty:
        return None

    sub["Hour"] = sub["TIMESTAMP"].dt.hour
    sub["Season"] = sub["TIMESTAMP"].dt.month.map(SEASON_MONTHS)
    sub["DayType"] = np.where(sub["TIMESTAMP"].dt.dayofweek < 5, "Weekday", "Weekend")

    grouped = sub.groupby("Hour")[col]
    stats = pd.DataFrame({
        "Hour": range(24),
        "Mean": grouped.mean().reindex(range(24)),
        "Median": grouped.median().reindex(range(24)),
        "P5": grouped.quantile(0.05).reindex(range(24)),
        "P25": grouped.quantile(0.25).reindex(range(24)),
        "P75": grouped.quantile(0.75).reindex(range(24)),
        "P95": grouped.quantile(0.95).reindex(range(24)),
        "Count": grouped.count().reindex(range(24), fill_value=0),
    }).reset_index(drop=True)

    seasonal = sub.pivot_table(index="Hour", columns="Season", values=col, aggfunc="mean")
    for season_name in ("Fall", "Spring", "Summer", "Winter"):
        stats[season_name] = (
            seasonal[season_name].reindex(range(24)).values
            if season_name in seasonal.columns
            else np.nan
        )

    day_type = sub.pivot_table(index="Hour", columns="DayType", values=col, aggfunc="mean")
    for dt_name in ("Weekday", "Weekend"):
        stats[dt_name] = (
            day_type[dt_name].reindex(range(24)).values
            if dt_name in day_type.columns
            else np.nan
        )

    return stats


def _get_rose_bins(col: str, series: pd.Series) -> Tuple[List[float], List[str], List[str]]:
    """Return bin edges, labels, and colors for Wind Speed or pollutant wind roses."""
    low = col.lower()
    if "wind" in low and "dir" not in low:
        edges = [0, 2, 4, 6, 8, 10, 12, 14, 16, float("inf")]
        labels = ["0 - 2", "2 - 4", "4 - 6", "6 - 8", "8 - 10", "10 - 12", "12 - 14", "14 - 16", "16+"]
        colors = ["#22d3ee", "#92400e", "#a78bfa", "#4ade80", "#991b1b", "#0284c7", "#fef08a", "#6b21a8", "#16a34a"]
        return edges, labels, colors
    if low in ("co_ppbv", "co_ppb"):
        edges = [-float("inf"), 200, 400, 600, 800, 1000, 1200, float("inf")]
        labels = ["< 200", "200 - 400", "400 - 600", "600 - 800", "800 - 1000", "1000 - 1200", "1200+"]
        colors = ["#ef4444", "#22c55e", "#2563eb", "#eab308", "#06b6d4", "#d946ef", "#1e293b"]
        return edges, labels, colors

    clean = series.dropna()
    if clean.empty:
        return [0, 1, float("inf")], ["0 - 1", "1+"], ["#0284c7", "#dc2626"]
    p95 = float(clean.quantile(0.95))
    lo = max(0.0, float(clean.quantile(0.05)))
    span = max(p95 - lo, 1e-6)
    step = span / 5.0
    # Round step nicely
    mag = 10 ** np.floor(np.log10(step)) if step > 0 else 1.0
    nice_step = max(mag * round(step / mag), mag * 0.5)
    edges = [-float("inf")] + [round(nice_step * i, 2) for i in range(1, 6)] + [float("inf")]
    labels = [f"< {edges[1]:g}"] + [f"{edges[i]:g} - {edges[i+1]:g}" for i in range(1, 5)] + [f"{edges[5]:g}+"]
    colors = ["#22c55e", "#3b82f6", "#eab308", "#f97316", "#ef4444", "#7c3aed"]
    return edges, labels, colors


def compute_wind_rose(
    df: pd.DataFrame,
    value_col: str = "AveWindSp",
    dir_col: str = "WindDir",
    n_sectors: int = 16,
) -> Optional[Dict]:
    """Compute directional frequency fractions binned by wind speed or pollutant concentration."""
    if df is None or df.empty or dir_col not in df.columns or value_col not in df.columns:
        return None

    sub = df[[dir_col, value_col]].dropna().copy()
    if sub.empty:
        return None

    sector_width = 360.0 / n_sectors
    angles = [i * sector_width for i in range(n_sectors)]
    compass_16 = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    sector_labels = compass_16 if n_sectors == 16 else [f"{int(a)}°" for a in angles]

    # Map direction degrees (0..360) to sector index centered at 0, 22.5, ...
    wrapped_dir = np.mod(sub[dir_col].to_numpy(dtype=float), 360.0)
    sector_idx = np.floor((wrapped_dir + sector_width / 2.0) / sector_width).astype(int) % n_sectors
    sub["_sector"] = sector_idx

    edges, bin_labels, bin_colors = _get_rose_bins(value_col, sub[value_col])
    sub["_bin"] = pd.cut(sub[value_col], bins=edges, labels=bin_labels, include_lowest=True, right=False)

    total = len(sub)
    counts = pd.crosstab(sub["_sector"], sub["_bin"]).reindex(index=range(n_sectors), columns=bin_labels, fill_value=0)
    fractions = (counts / float(total)).round(6)

    return {
        "angles": angles,
        "sector_width": sector_width,
        "sector_labels": sector_labels,
        "bin_labels": bin_labels,
        "bin_colors": bin_colors,
        "fractions": {lbl: fractions[lbl].tolist() for lbl in bin_labels},
        "total_samples": int(total),
    }


def compute_naaqs_summary(df: pd.DataFrame) -> List[Dict[str, str]]:
    """
    Compute NAAQS benchmark comparisons using pandas (matching the poster summary table):
    - O3: 4th-highest daily max 8-hr rolling mean (70 ppbv)
    - NO2: 98th percentile / peak daily max 1-hr (100 ppbv) & overall mean (53 ppbv)
    - PM2.5: Overall mean (9 ug/m^3) & 24-hr 98th percentile (35 ug/m^3)
    - CO: Max 8-hr rolling mean in ppm (9 ppm)
    """
    if df is None or df.empty:
        return []

    indexed = df.set_index("TIMESTAMP").sort_index()
    rows: List[Dict[str, str]] = []

    # 1. Ozone 8-hr 4th-highest daily max
    o3_col = next((c for c in ("O3_ppbv", "O3_ppb") if c in indexed.columns), None)
    if o3_col and indexed[o3_col].notna().any():
        o3_hr = indexed[o3_col].resample("1h").mean()
        o3_8h = o3_hr.rolling(8, min_periods=6).mean()
        daily_max = o3_8h.groupby(o3_8h.index.date).max().dropna().sort_values(ascending=False)
        val_4th = float(daily_max.iloc[3]) if len(daily_max) >= 4 else (float(daily_max.iloc[0]) if len(daily_max) > 0 else np.nan)
        rows.append({
            "species": "O3 (8-hr 4th Max)",
            "naaqs": "70 ppbv",
            "measured": f"{val_4th:.1f} ppbv" if pd.notna(val_4th) else "—",
            "status": "Below Standard" if pd.notna(val_4th) and val_4th <= 70 else ("Exceeds" if pd.notna(val_4th) else "N/A"),
            "notes": f"{len(daily_max)} valid days",
        })

    # 2. NO2 1-hr & Annual
    no2_col = next((c for c in ("NO2_ppbv", "NO2_ppb") if c in indexed.columns), None)
    if no2_col and indexed[no2_col].notna().any():
        no2_hr = indexed[no2_col].resample("1h").mean()
        no2_dmax = no2_hr.groupby(no2_hr.index.date).max().dropna()
        peak_1h = float(no2_dmax.max()) if not no2_dmax.empty else np.nan
        p98_1h = float(no2_dmax.quantile(0.98)) if not no2_dmax.empty else np.nan
        annual_mean = float(indexed[no2_col].dropna().mean())
        rows.append({
            "species": "NO2 (1-hr Peak / 98th)",
            "naaqs": "100 ppbv",
            "measured": f"{peak_1h:.1f} / {p98_1h:.1f} ppbv" if pd.notna(peak_1h) else "—",
            "status": "Below Standard" if pd.notna(peak_1h) and peak_1h <= 100 else "N/A",
            "notes": f"{len(no2_dmax)} valid days",
        })
        rows.append({
            "species": "NO2 (Period Mean)",
            "naaqs": "53 ppbv",
            "measured": f"{annual_mean:.1f} ppbv",
            "status": "Below Standard" if annual_mean <= 53 else "Exceeds",
            "notes": f"{int(indexed[no2_col].notna().sum()):,} samples",
        })

    # 3. PM2.5 Annual & 24-hr 98th
    if "PM25_ugm3" in indexed.columns and indexed["PM25_ugm3"].notna().any():
        pm_series = indexed["PM25_ugm3"].dropna()
        pm_mean = float(pm_series.mean())
        pm_hr = indexed["PM25_ugm3"].resample("1h").mean()
        daily_counts = pm_hr.groupby(pm_hr.index.date).count()
        daily_means = pm_hr.groupby(pm_hr.index.date).mean()
        valid_days = daily_means[daily_counts >= 18].dropna()
        pm_98 = float(valid_days.quantile(0.98)) if not valid_days.empty else np.nan
        rows.append({
            "species": "PM2.5 (Period Mean)",
            "naaqs": "9 ug/m^3",
            "measured": f"{pm_mean:.1f} ug/m^3",
            "status": "Above 9 ug/m^3*" if pm_mean > 9 else "Below Standard",
            "notes": f"{len(pm_series):,} samples",
        })
        rows.append({
            "species": "PM2.5 (24-hr 98th)",
            "naaqs": "35 ug/m^3",
            "measured": f"{pm_98:.1f} ug/m^3" if pd.notna(pm_98) else "—",
            "status": "Below Standard" if pd.notna(pm_98) and pm_98 <= 35 else ("Exceeds" if pd.notna(pm_98) else "N/A"),
            "notes": f"{len(valid_days)} valid days (>=75%)",
        })

    # 4. CO 8-hr Max (in ppm)
    co_col = next((c for c in ("CO_ppbv", "CO_ppb", "CO_ppm") if c in indexed.columns), None)
    if co_col and indexed[co_col].notna().any():
        co_hr = indexed[co_col].resample("1h").mean()
        if co_col != "CO_ppm":
            co_hr = co_hr / 1000.0
        co_8h = co_hr.rolling(8, min_periods=6).mean().dropna()
        co_max = float(co_8h.max()) if not co_8h.empty else np.nan
        rows.append({
            "species": "CO (8-hr Max)",
            "naaqs": "9 ppm",
            "measured": f"{co_max:.2f} ppm" if pd.notna(co_max) else "—",
            "status": "Below Standard" if pd.notna(co_max) and co_max <= 9 else ("Exceeds" if pd.notna(co_max) else "N/A"),
            "notes": f"{len(co_8h):,} rolling 8h windows",
        })

    return rows


def export_to_csv(
    df: pd.DataFrame,
    output_path: str,
    date_format: str = "%Y-%m-%d %H:%M:%S",
    columns: Optional[List[str]] = None,
) -> str:
    """Export processed/averaged dataset to CSV with standardized timestamps."""
    export_df = df.copy()
    if columns:
        keep = ["TIMESTAMP"] + [c for c in columns if c in export_df.columns and c != "TIMESTAMP"]
        export_df = export_df[keep]
    if "TIMESTAMP" in export_df.columns:
        export_df["TIMESTAMP"] = pd.to_datetime(export_df["TIMESTAMP"]).dt.strftime(date_format)
    export_df.to_csv(output_path, index=False)
    return output_path

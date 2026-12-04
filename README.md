# Ephraim Air Quality & Meteorology Analysis GUI (2025 Campaign)

Developed for **Dr. Ryan Thalman's Research Group** (Snow College — Ephraim, UT).

An integrated Python + `pandas` research dashboard and desktop GUI for analyzing 2025 multi-instrument air quality data (`O3`, `CO`, `NO`, `NO2`, `NOx`, `PM2.5`) aligned with Snow College Weather Station meteorology (`Temperature`, `RH`, `Wind Speed/Dir`, `Solar Radiation`, `BP`, `Rain`).

---

## Two Ways to Run

Both interfaces share the unified `pandas` data engine in `data_loader.py`:

### Option 1: Desktop Python GUI (Tkinter + Matplotlib)
```powershell
cd C:\Users\xxlaz\AC\Data-GUI
python Species.py
```

### Option 2: Interactive Web Dashboard (Python + Plotly.js)
```powershell
cd C:\Users\xxlaz\AC\Data-GUI
python web_app.py
```

### Deploying the Web Dashboard to Render
- **Environment:** Python (`3.11` pinned in `.python-version`)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `python web_app.py`
- **Health Check Path (optional):** `/health`

`web_app.py` automatically reads Render's `PORT` environment variable, binds to `0.0.0.0`, and disables opening a local browser window when `PORT` or `RENDER` is set.

---

## Core Requirements & Features

| Requirement / Goal | Implementation |
| :--- | :--- |
| **2025 Ephraim Gathered Instrument Data** | Auto-loads `data/2025/` datasets (`TECO 49i O3`, `TECO 48i CO`, `Teledyne NO/NO2/NOx`, `TECO Sharp 5030 PM2.5`, and `SnowWx_2025` CR1000 TOA5 meteorology), plus optional raw TECO `.dat` and Summer 2026 datasets. |
| **Multi-Format Ingestion (`pandas`)** | Automatically parses processed CSVs, Campbell Scientific `TOA5` `.dat`/`.csv`, raw Thermo/TECO `48i`/`49i` `.dat` logs (with thermal QC), Igor epoch `.txt`, and `.xlsx` workbooks. |
| **Species Dropdowns (`S1`–`S6`)** | Configure 1 to 6 time-synchronized stacked subplots; each dropdown identifies the species, physical units, and instrument source. |
| **1-Week Graphing & Week Scanning** | Navigate all 53 weeks of 2025 via `◀ Prev Week` / `Next Week ▶`, `|< Start` / `End >|`, direct Start Date entry, week scrubber slider, or 2025 event presets (e.g., **Jul 27–Aug 03 Monroe Canyon Wildfire**). |
| **Averaging & Timestamped CSV Export** | Resample via `pandas` (`Raw`, `5-Minute`, `15-Minute`, `1-Hour`, `8-Hour`, `Daily`) and export clean `%Y-%m-%d %H:%M:%S` CSV files for either the Active Window or Entire Campaign. |
| **Poster Analytical Views** | Built-in tabs for **Diel Profiles** (hourly `5–95%`, `25–75%`, median, mean, seasonal, weekday vs. weekend), **Wind & Pollution Roses**, **Wildfire Dual-Axis Overlay**, and live **NAAQS Benchmark Summary**. |

---

## Project Structure

```
C:\Users\xxlaz\AC\Data-GUI\
├── data_loader.py      # Multi-format parser, pandas merger, resampler, diel/rose/NAAQS engine
├── Species.py          # Desktop Python GUI (Tkinter + Matplotlib)
├── web_app.py          # Python standard-library HTTP backend + REST API
├── web/                # Interactive Plotly.js web frontend (index.html, style.css, app.js)
└── data/
    ├── 2025/           # 2025 Ephraim Air Quality datasets
    │   ├── EPH_2025_O3.csv      # TECO 49i O3 (ppbv, hourly, Jan–Dec 2025)
    │   ├── EPH_CO_2025.csv      # TECO 48i CO (ppbv, hourly, Jan–Dec 2025)
    │   ├── EPH_NOx_ppbv.csv     # Teledyne NO/NO2/NOx (ppbv, 15-min, Jul–Dec 2025)
    │   ├── EPH_PM25_2025.csv    # TECO Sharp 5030 PM2.5 (ug/m^3, 15-min, Jan–Dec 2025)
    │   ├── SnowWx_2025.csv      # Snow College Weather Station TOA5 (15-min, Jan–Dec 2025)
    │   └── raw/                 # Raw TECO 48i/49i .dat logs & EPH_Wx.csv
    └── ...                      # Summer 2026 campaign datasets
```

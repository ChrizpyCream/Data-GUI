"""
web_app.py - Ephraim Air Quality & Meteorology Web Dashboard Server
Developed for Dr. Ryan Thalman's Research Group — Snow College.

Combines:
- Python + Pandas Backend: 2025 Ephraim instrument ingestion, TOA5/TECO/CSV/XLSX
  parsing, time-alignment, resampling/averaging, diel/wind-rose/NAAQS analytics.
- Modern Web Frontend: HTML5, CSS3, JavaScript & Plotly.js interactive charts.

Zero external web framework dependencies (runs on Python's standard library).
"""

import datetime as dt
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import json
import os
import sys
import threading
import urllib.parse
import webbrowser

import numpy as np
import pandas as pd

import data_loader

PORT = 8050
DATA_MANAGER = None


def _parse_naive(ts_str):
    if not ts_str:
        return None
    clean = str(ts_str).replace("Z", "").split("+")[0].strip()
    t = pd.to_datetime(clean, errors="coerce")
    if pd.isna(t):
        return None
    if hasattr(t, "tzinfo") and t.tzinfo is not None:
        t = t.tz_localize(None)
    return t


def _clean_json_list(series):
    return [None if pd.isna(v) else round(float(v), 5) for v in series]


class DataManager:
    """Manages loaded datasets, synchronization, and analytics in memory."""

    def __init__(self, data_dir="data"):
        self.data_dir = data_dir
        self._lock = threading.RLock()
        self.loaded_files = []
        self.combined_df = None
        self.units_dict = {}
        self.min_date = None
        self.max_date = None
        self.available_columns = []
        self.active_campaign = "2025"

        self.load_campaign("2025")

    def load_campaign(self, campaign="2025"):
        targets = data_loader.get_campaign_files(self.data_dir, campaign)
        if not targets and campaign == "2025":
            targets = data_loader.get_campaign_files(self.data_dir, "2026")
            campaign = "2026"
        if not targets:
            return False
        with self._lock:
            self.active_campaign = campaign
            return self.load_files(targets)

    def auto_load_default_data(self):
        return self.load_campaign("2025")

    def load_files(self, filepaths):
        tuples = []
        for fp in filepaths:
            try:
                tuples.append(data_loader.load_dataset(fp))
            except Exception as e:
                print(f"[ERROR] Failed to load {fp}: {e}")

        if not tuples:
            return False

        combined_df, units_dict = data_loader.merge_datasets(tuples)
        if combined_df is None or combined_df.empty:
            return False

        with self._lock:
            self.loaded_files = tuples
            self.combined_df = combined_df
            self.units_dict = units_dict
            self.min_date = combined_df["TIMESTAMP"].min()
            self.max_date = combined_df["TIMESTAMP"].max()
            self.available_columns = data_loader.order_available_columns(combined_df)
        return True

    def get_status(self):
        if self.combined_df is None or self.combined_df.empty:
            return {
                "has_data": False,
                "campaign": self.active_campaign,
                "record_count": 0,
                "files": [],
                "columns": [],
                "units": {},
                "catalog": {},
                "notable_weeks": data_loader.NOTABLE_2025_WEEKS,
                "instruments": data_loader.STATION_INSTRUMENTS,
            }

        catalog = {}
        for col in self.available_columns:
            meta = data_loader.get_species_meta(col, self.units_dict)
            valid_ts = self.combined_df.loc[self.combined_df[col].notna(), "TIMESTAMP"]
            meta["coverage"] = (
                [valid_ts.min().strftime("%Y-%m-%d"), valid_ts.max().strftime("%Y-%m-%d")]
                if not valid_ts.empty
                else None
            )
            meta["dropdown_label"] = data_loader.format_species_dropdown_label(col, self.units_dict)
            catalog[col] = meta

        return {
            "has_data": True,
            "campaign": self.active_campaign,
            "record_count": int(len(self.combined_df)),
            "min_date": self.min_date.strftime("%Y-%m-%d %H:%M:%S"),
            "max_date": self.max_date.strftime("%Y-%m-%d %H:%M:%S"),
            "columns": self.available_columns,
            "units": self.units_dict,
            "catalog": catalog,
            "files": [t[2] for t in self.loaded_files],
            "notable_weeks": data_loader.NOTABLE_2025_WEEKS,
            "instruments": data_loader.STATION_INSTRUMENTS,
        }

    def _slice_window(self, start_iso, end_iso):
        start_t = _parse_naive(start_iso) or self.min_date
        end_t = _parse_naive(end_iso) or self.max_date
        mask = (self.combined_df["TIMESTAMP"] >= start_t) & (self.combined_df["TIMESTAMP"] <= end_t)
        return self.combined_df.loc[mask], start_t, end_t

    def query_window(self, start_iso, end_iso, interval, columns, include_raw=False):
        if self.combined_df is None or self.combined_df.empty:
            return {"series": {}, "raw_series": {}, "stats": {}, "row_count": 0}

        window_raw, _start_t, _end_t = self._slice_window(start_iso, end_iso)
        valid_cols = [c for c in columns if c in window_raw.columns]
        if window_raw.empty or not valid_cols:
            return {"series": {}, "raw_series": {}, "stats": {}, "row_count": 0}

        sub_raw = window_raw[["TIMESTAMP"] + valid_cols]
        norm_interval = data_loader.INTERVAL_MAP.get(interval, interval or "Raw")
        plot_df = data_loader.resample_dataset(sub_raw, norm_interval) if norm_interval != "Raw" else sub_raw

        series_out = {}
        raw_out = {}
        stats_out = {}

        for col in valid_cols:
            if norm_interval == "Raw":
                ts_s, val_s = data_loader.extract_series_with_gaps(plot_df, col, self.combined_df)
            else:
                ts_s, val_s = plot_df["TIMESTAMP"], plot_df[col]

            series_out[col] = {
                "x": ts_s.dt.strftime("%Y-%m-%d %H:%M:%S").tolist() if not ts_s.empty else [],
                "y": _clean_json_list(val_s),
            }

            clean_vals = val_s.dropna()
            if not clean_vals.empty:
                stats_out[col] = {
                    "mean": round(float(clean_vals.mean()), 3),
                    "min": round(float(clean_vals.min()), 3),
                    "max": round(float(clean_vals.max()), 3),
                    "count": int(len(clean_vals)),
                }

            if include_raw and norm_interval != "Raw":
                rts, rval = data_loader.extract_series_with_gaps(sub_raw, col, self.combined_df)
                if len(rts) > 2500:
                    step = len(rts) // 2000 + 1
                    rts = rts.iloc[::step]
                    rval = rval.iloc[::step]
                raw_out[col] = {
                    "x": rts.dt.strftime("%Y-%m-%d %H:%M:%S").tolist() if not rts.empty else [],
                    "y": _clean_json_list(rval),
                }

        return {
            "series": series_out,
            "raw_series": raw_out,
            "stats": stats_out,
            "row_count": int(len(plot_df)),
        }

    def query_diel(self, column):
        diel_df = data_loader.compute_diel_profile(self.combined_df, column)
        if diel_df is None or diel_df.empty:
            return {"has_data": False}
        result = {"has_data": True, "column": column, "hours": diel_df["Hour"].tolist()}
        for k in ("Mean", "Median", "P5", "P25", "P75", "P95", "Fall", "Spring", "Summer", "Winter", "Weekday", "Weekend"):
            result[k] = _clean_json_list(diel_df[k])
        result["Count"] = [int(v) for v in diel_df["Count"].tolist()]
        return result

    def query_wind_rose(self, column, scope="all", start_iso=None, end_iso=None):
        if self.combined_df is None or self.combined_df.empty:
            return {"has_data": False}
        if scope == "window":
            src_df, _, _ = self._slice_window(start_iso, end_iso)
        else:
            src_df = self.combined_df
        rose = data_loader.compute_wind_rose(src_df, value_col=column, dir_col="WindDir", n_sectors=16)
        if rose is None:
            return {"has_data": False}
        rose["has_data"] = True
        rose["column"] = column
        return rose

    def query_naaqs(self):
        return {"rows": data_loader.compute_naaqs_summary(self.combined_df)}


class DashboardRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        web_dir = os.path.join(base_dir, "web")
        super().__init__(*args, directory=web_dir, **kwargs)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/health":
            self._send_json({"status": "ok", "has_data": DATA_MANAGER.combined_df is not None})
            return

        if path == "/api/status":
            self._send_json(DATA_MANAGER.get_status())
            return

        if path == "/api/data":
            try:
                start_iso = query.get("start", [None])[0]
                end_iso = query.get("end", [None])[0]
                interval = query.get("interval", ["Raw"])[0]
                columns = [c for c in query.get("columns", [""])[0].split(",") if c]
                include_raw = query.get("include_raw", ["false"])[0].lower() == "true"
                self._send_json(DATA_MANAGER.query_window(start_iso, end_iso, interval, columns, include_raw))
            except Exception as e:
                print(f"[API ERROR] /api/data failed: {e}")
                self._send_json({"error": str(e), "series": {}, "raw_series": {}, "stats": {}})
            return

        if path == "/api/diel":
            col = query.get("column", [""])[0]
            self._send_json(DATA_MANAGER.query_diel(col))
            return

        if path == "/api/wind_rose":
            col = query.get("column", ["AveWindSp"])[0]
            scope = query.get("scope", ["all"])[0]
            start_iso = query.get("start", [None])[0]
            end_iso = query.get("end", [None])[0]
            self._send_json(DATA_MANAGER.query_wind_rose(col, scope, start_iso, end_iso))
            return

        if path == "/api/naaqs":
            self._send_json(DATA_MANAGER.query_naaqs())
            return

        if path == "/api/export_csv":
            if DATA_MANAGER.combined_df is None or DATA_MANAGER.combined_df.empty:
                self.send_error(400, "No data loaded")
                return
            interval = query.get("interval", ["Raw"])[0]
            scope = query.get("scope", ["all"])[0]
            start_iso = query.get("start", [None])[0]
            end_iso = query.get("end", [None])[0]
            cols_param = [c for c in query.get("columns", [""])[0].split(",") if c]

            src_df = DATA_MANAGER._slice_window(start_iso, end_iso)[0] if scope == "window" else DATA_MANAGER.combined_df
            if cols_param:
                keep = ["TIMESTAMP"] + [c for c in cols_param if c in src_df.columns and c != "TIMESTAMP"]
                src_df = src_df[keep]

            resampled = data_loader.resample_dataset(src_df, interval)
            csv_str = resampled.to_csv(index=False, date_format="%Y-%m-%d %H:%M:%S")

            s_tag = resampled["TIMESTAMP"].min().strftime("%Y%m%d") if not resampled.empty else "empty"
            e_tag = resampled["TIMESTAMP"].max().strftime("%Y%m%d") if not resampled.empty else "empty"
            now_tag = dt.datetime.now().strftime("%H%M%S")
            safe_int = data_loader.INTERVAL_MAP.get(interval, interval)
            filename = f"Ephraim_{safe_int}_{s_tag}_to_{e_tag}_{now_tag}.csv"

            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(csv_str.encode("utf-8"))
            return

        super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path in ("/api/load_campaign", "/api/load_sample"):
            campaign = query.get("name", ["2025"])[0]
            try:
                ok = DATA_MANAGER.load_campaign(campaign)
                self._send_json({"success": bool(ok), "campaign": DATA_MANAGER.active_campaign, "error": None if ok else f"Dataset '{campaign}' not found"})
            except Exception as e:
                self._send_json({"success": False, "error": str(e)})
            return

        if path == "/api/upload":
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length == 0:
                self._send_json({"success": False, "error": "Empty upload payload"})
                return

            body = self.rfile.read(content_length)
            content_type = self.headers.get("Content-Type", "")
            upload_dir = os.path.join(DATA_MANAGER.data_dir, "uploads")
            os.makedirs(upload_dir, exist_ok=True)
            saved_paths = []

            if "multipart/form-data" in content_type:
                raw_msg = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + body
                msg = BytesParser(policy=email_policy).parsebytes(raw_msg)
                for part in msg.iter_parts():
                    fname = part.get_filename()
                    if not fname:
                        continue
                    safe_name = os.path.basename(fname)
                    out_fp = os.path.join(upload_dir, safe_name)
                    payload = part.get_payload(decode=True)
                    with open(out_fp, "wb") as f:
                        f.write(payload)
                    saved_paths.append(out_fp)
            else:
                out_fp = os.path.join(upload_dir, "uploaded_data.csv")
                with open(out_fp, "wb") as f:
                    f.write(body)
                saved_paths.append(out_fp)

            if not saved_paths:
                self._send_json({"success": False, "error": "No valid files found in upload"})
                return

            DATA_MANAGER.active_campaign = "custom"
            success = DATA_MANAGER.load_files(saved_paths)
            self._send_json({"success": bool(success), "error": None if success else "Failed to parse uploaded files"})
            return

        self.send_error(404, "Endpoint not found")

    def _send_json(self, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def run_server(port=PORT, host=None, open_browser=None):
    global DATA_MANAGER
    base_dir = os.path.dirname(os.path.abspath(__file__))
    data_dir = os.path.join(base_dir, "data")
    DATA_MANAGER = DataManager(data_dir=data_dir)

    is_cloud = bool(os.environ.get("PORT") or os.environ.get("RENDER"))
    bind_host = host or os.environ.get("HOST") or ("0.0.0.0" if is_cloud else "localhost")
    if open_browser is None:
        open_browser = not is_cloud

    server = ThreadingHTTPServer((bind_host, port), DashboardRequestHandler)
    url = f"http://{bind_host}:{port}"

    print("=" * 72)
    print("  Thalman Research Group — Ephraim Air Quality & Meteorology Dashboard")
    print(f"  Campaign: {DATA_MANAGER.active_campaign} | Web GUI: {url}")
    print(f"  Loaded timestamps: {len(DATA_MANAGER.combined_df):,}" if DATA_MANAGER.combined_df is not None else "  No data loaded")
    print("  Press Ctrl+C to stop the server.")
    print("=" * 72)

    if open_browser:
        webbrowser.open(f"http://localhost:{port}")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping dashboard server...")
        server.server_close()


if __name__ == "__main__":
    custom_port = int(os.environ.get("PORT", PORT))
    if len(sys.argv) > 1:
        try:
            custom_port = int(sys.argv[1])
        except ValueError:
            pass
    run_server(port=custom_port)

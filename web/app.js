/**
 * app.js - Frontend orchestration for Thalman Research Group Ephraim Air Quality Dashboard
 * Powered by Plotly.js for interactive 1-week scanning, diel profiles, wind roses, and dual-axis views.
 */

const FALLBACK_PALETTE = ['#dc2626', '#0d9488', '#0284c7', '#7c3aed', '#d97706', '#6b21a8', '#475569'];
const SEASON_COLORS = { Fall: '#2563eb', Spring: '#f97316', Summer: '#16a34a', Winter: '#dc2626' };

class AirQualityDashboard {
  constructor() {
    this.status = null;
    this.currentStartDate = null;
    this.windowSpanDays = 7;
    this.activeTab = 'timeseries';

    this.initElements();
    this.bindEvents();
    this.fetchStatus();
  }

  initElements() {
    this.headerSubtitle = document.getElementById('header-subtitle');
    this.badgeDates = document.getElementById('val-campaign-dates');
    this.badgeWeek = document.getElementById('val-week-badge');
    this.badgeRecords = document.getElementById('val-record-count');
    this.loadedFilesContainer = document.getElementById('loaded-files-list');

    this.btnCamp2025 = document.getElementById('btn-camp-2025');
    this.btnCampRaw = document.getElementById('btn-camp-raw');
    this.btnCamp2026 = document.getElementById('btn-camp-2026');
    this.fileUpload = document.getElementById('file-upload');

    this.selectPlotCount = document.getElementById('select-plot-count');
    this.slotSelects = [1, 2, 3, 4, 5, 6].map(i => document.getElementById(`select-s${i}`));
    this.slotContainers = [1, 2, 3, 4, 5, 6].map(i => document.getElementById(`slot-s${i}`));

    this.selectWindowSpan = document.getElementById('select-window-span');
    this.selectNotableWeek = document.getElementById('select-notable-week');
    this.inputStartDate = document.getElementById('input-start-date');
    this.btnDateGo = document.getElementById('btn-date-go');
    this.btnNavFirst = document.getElementById('btn-nav-first');
    this.btnNavPrev = document.getElementById('btn-nav-prev');
    this.btnNavNext = document.getElementById('btn-nav-next');
    this.btnNavLast = document.getElementById('btn-nav-last');
    this.weekSlider = document.getElementById('week-slider');
    this.labelActiveWindow = document.getElementById('label-active-window');

    this.selectInterval = document.getElementById('select-interval');
    this.checkOverlayRaw = document.getElementById('check-overlay-raw');
    this.selectExportScope = document.getElementById('select-export-scope');
    this.selectExportCols = document.getElementById('select-export-cols');
    this.btnExportCsv = document.getElementById('btn-export-csv');

    this.tabButtons = document.querySelectorAll('.tab-btn');
    this.tabPanes = {
      timeseries: document.getElementById('tab-timeseries'),
      diel: document.getElementById('tab-diel'),
      windrose: document.getElementById('tab-windrose'),
      naaqs: document.getElementById('tab-naaqs'),
    };

    this.metricCardsContainer = document.getElementById('metric-cards-container');
    this.plotContainer = document.getElementById('plot-container');

    this.selectDielSpecies = document.getElementById('select-diel-species');
    this.dielBoxContainer = document.getElementById('diel-boxplot-container');
    this.dielSeasonContainer = document.getElementById('diel-seasonal-container');
    this.dielWkdayContainer = document.getElementById('diel-wkday-container');

    this.selectRoseCol = document.getElementById('select-rose-col');
    this.selectRoseScope = document.getElementById('select-rose-scope');
    this.windRoseContainer = document.getElementById('windrose-container');

    this.selectDualLeft = document.getElementById('select-dual-left');
    this.selectDualRight = document.getElementById('select-dual-right');
    this.btnJumpWildfire = document.getElementById('btn-jump-wildfire');
    this.dualPlotContainer = document.getElementById('dual-plot-container');
    this.naaqsTableBody = document.querySelector('#table-naaqs tbody');
    this.instTableBody = document.querySelector('#table-instruments tbody');
  }

  bindEvents() {
    this.btnCamp2025.addEventListener('click', () => this.switchCampaign('2025'));
    this.btnCampRaw.addEventListener('click', () => this.switchCampaign('2025_raw'));
    this.btnCamp2026.addEventListener('click', () => this.switchCampaign('2026'));
    this.fileUpload.addEventListener('change', e => this.uploadFiles(e.target.files));

    this.selectPlotCount.addEventListener('change', () => {
      this.updateSlotVisibility();
      this.refreshActiveTab();
    });
    this.slotSelects.forEach(sel => sel.addEventListener('change', () => this.refreshActiveTab()));

    this.selectWindowSpan.addEventListener('change', e => {
      this.windowSpanDays = parseFloat(e.target.value);
      this.refreshActiveTab();
    });

    this.selectNotableWeek.addEventListener('change', e => {
      if (e.target.value) {
        this.jumpToDateString(e.target.value);
      }
    });

    this.btnDateGo.addEventListener('click', () => this.jumpToDateString(this.inputStartDate.value));
    this.inputStartDate.addEventListener('keypress', e => {
      if (e.key === 'Enter') this.jumpToDateString(this.inputStartDate.value);
    });

    this.btnNavFirst.addEventListener('click', () => this.navigateFirst());
    this.btnNavPrev.addEventListener('click', () => this.navigatePrev());
    this.btnNavNext.addEventListener('click', () => this.navigateNext());
    this.btnNavLast.addEventListener('click', () => this.navigateLast());
    this.weekSlider.addEventListener('input', e => this.onSliderInput(e.target.value));

    this.selectInterval.addEventListener('change', () => this.refreshActiveTab());
    this.checkOverlayRaw.addEventListener('change', () => this.refreshActiveTab());
    this.btnExportCsv.addEventListener('click', () => this.exportCsv());

    this.tabButtons.forEach(btn => {
      btn.addEventListener('click', () => {
        this.tabButtons.forEach(b => b.classList.remove('active'));
        Object.values(this.tabPanes).forEach(p => p.classList.remove('active'));
        btn.classList.add('active');
        this.activeTab = btn.dataset.tab;
        this.tabPanes[this.activeTab].classList.add('active');
        this.refreshActiveTab();
      });
    });

    this.selectDielSpecies.addEventListener('change', () => this.refreshActiveTab());
    this.selectRoseCol.addEventListener('change', () => this.refreshActiveTab());
    this.selectRoseScope.addEventListener('change', () => this.refreshActiveTab());
    this.selectDualLeft.addEventListener('change', () => this.refreshActiveTab());
    this.selectDualRight.addEventListener('change', () => this.refreshActiveTab());
    this.btnJumpWildfire.addEventListener('click', () => this.jumpToDateString('2025-07-27'));

    window.addEventListener('resize', () => {
      [this.plotContainer, this.dielBoxContainer, this.dielSeasonContainer, this.dielWkdayContainer, this.windRoseContainer, this.dualPlotContainer].forEach(el => {
        if (el && el.data) Plotly.Plots.resize(el);
      });
    });
  }

  getMeta(col) {
    return (this.status && this.status.catalog && this.status.catalog[col]) || {
      label: col,
      short: col,
      unit: (this.status && this.status.units && this.status.units[col]) || '',
      instrument: '',
      color: '#2563eb',
    };
  }

  formatDateInput(d) {
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  formatDateTimeString(d) {
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  parseLocalIso(str) {
    if (!str) return new Date();
    const clean = str.replace(' ', 'T').split('.')[0];
    const [dStr, tStr = '00:00:00'] = clean.split('T');
    const [y, m, d] = dStr.split('-').map(Number);
    const [hh = 0, mm = 0, ss = 0] = tStr.split(':').map(Number);
    return new Date(y, m - 1, d, hh, mm, ss);
  }

  async fetchStatus() {
    try {
      const res = await fetch('/api/status');
      const data = await res.json();
      this.status = data;

      const campTitles = {
        '2025': '2025 Ephraim Campaign',
        '2025_raw': '2025 Raw TECO + Weather',
        '2026': 'Summer 2026 Campaign',
        'custom': 'Custom Loaded Dataset',
      };
      this.headerSubtitle.textContent = `Thalman Research Group • Snow College • ${campTitles[data.campaign] || data.campaign}`;
      this.updateCampaignButtons(data.campaign);

      if (!data.has_data) {
        this.badgeDates.textContent = 'No data loaded';
        this.badgeRecords.textContent = '0';
        return;
      }

      this.badgeDates.textContent = `${data.min_date.split(' ')[0]} to ${data.max_date.split(' ')[0]}`;
      this.badgeRecords.textContent = Number(data.record_count).toLocaleString();

      this.renderLoadedFiles(data.files);
      this.populateDropdowns(data.columns, data.notable_weeks || []);
      this.renderInstrumentTable(data.instruments || []);

      this.currentStartDate = this.parseLocalIso(data.min_date);
      this.inputStartDate.value = this.formatDateInput(this.currentStartDate);

      this.updateSlotVisibility();
      this.updateSlider();
      this.refreshActiveTab();
      this.fetchNaaqs();
    } catch (err) {
      console.error('Failed to fetch status:', err);
    }
  }

  updateCampaignButtons(campaign) {
    [
      [this.btnCamp2025, '2025'],
      [this.btnCampRaw, '2025_raw'],
      [this.btnCamp2026, '2026'],
    ].forEach(([btn, key]) => {
      btn.className = `btn btn-sm ${campaign === key ? 'btn-primary' : 'btn-secondary'}`;
    });
  }

  renderLoadedFiles(files) {
    this.loadedFilesContainer.innerHTML = '';
    files.forEach(f => {
      const tag = document.createElement('span');
      tag.className = 'file-tag';
      tag.textContent = f;
      this.loadedFilesContainer.appendChild(tag);
    });
  }

  populateDropdowns(columns, notableWeeks) {
    const fillSelect = (select, cols) => {
      select.innerHTML = '';
      cols.forEach(col => {
        const meta = this.getMeta(col);
        const opt = document.createElement('option');
        opt.value = col;
        opt.textContent = meta.dropdown_label || col;
        select.appendChild(opt);
      });
    };

    const defaults = ['CO_ppbv', 'PM25_ugm3', 'O3_ppbv', 'NOx_ppbv', 'SlrkW', 'NO2_ppbv', 'CO_ppm', 'O3_ppb', 'NOx_ppb'];
    const assigned = [];
    this.slotSelects.forEach((select, idx) => {
      fillSelect(select, columns);
      let matched = false;
      for (const d of defaults) {
        if (columns.includes(d) && !assigned.includes(d)) {
          select.value = d;
          assigned.push(d);
          matched = true;
          break;
        }
      }
      if (!matched && columns.length > 0) {
        select.value = columns[idx % columns.length];
      }
    });

    fillSelect(this.selectDielSpecies, columns);
    const dielPref = ['O3_ppbv', 'PM25_ugm3', 'CO_ppbv', 'NOx_ppbv', 'O3_ppb'].find(c => columns.includes(c));
    if (dielPref) this.selectDielSpecies.value = dielPref;

    const roseCols = columns.filter(c => c !== 'WindDir' && c !== 'RECORD');
    fillSelect(this.selectRoseCol, roseCols);
    const rosePref = ['AveWindSp', 'CO_ppbv', 'NO_ppbv', 'PM25_ugm3'].find(c => roseCols.includes(c));
    if (rosePref) this.selectRoseCol.value = rosePref;

    fillSelect(this.selectDualLeft, columns);
    fillSelect(this.selectDualRight, columns);
    const leftPref = ['PM25_ugm3', 'O3_ppbv'].find(c => columns.includes(c));
    const rightPref = ['SlrkW', 'AirTF_Avg', 'CO_ppbv'].find(c => columns.includes(c));
    if (leftPref) this.selectDualLeft.value = leftPref;
    if (rightPref) this.selectDualRight.value = rightPref;

    this.selectNotableWeek.innerHTML = '<option value="">Jump to notable week...</option>';
    notableWeeks.forEach(w => {
      const opt = document.createElement('option');
      opt.value = w.start;
      opt.textContent = w.label;
      this.selectNotableWeek.appendChild(opt);
    });
  }

  updateSlotVisibility() {
    const count = parseInt(this.selectPlotCount.value, 10) || 4;
    this.slotContainers.forEach((container, idx) => {
      container.style.display = idx < count ? 'flex' : 'none';
    });
  }

  async switchCampaign(name) {
    try {
      const res = await fetch(`/api/load_campaign?name=${encodeURIComponent(name)}`, { method: 'POST' });
      const data = await res.json();
      if (data.success) {
        await this.fetchStatus();
      } else {
        alert(data.error || 'Failed to switch campaign');
      }
    } catch (err) {
      alert('Failed to switch campaign: ' + err);
    }
  }

  async uploadFiles(fileList) {
    if (!fileList || fileList.length === 0) return;
    const formData = new FormData();
    for (let i = 0; i < fileList.length; i++) {
      formData.append('files', fileList[i]);
    }
    try {
      const res = await fetch('/api/upload', { method: 'POST', body: formData });
      const result = await res.json();
      if (result.success) {
        await this.fetchStatus();
      } else {
        alert('Upload error: ' + (result.error || 'Failed to parse files'));
      }
    } catch (err) {
      alert('Upload failed: ' + err);
    }
  }

  getActiveSpecies() {
    const count = parseInt(this.selectPlotCount.value, 10) || 4;
    const selected = [];
    for (let i = 0; i < count; i++) {
      const val = this.slotSelects[i].value;
      if (val && !selected.includes(val)) selected.push(val);
    }
    return selected;
  }

  jumpToDateString(dateStr) {
    if (!dateStr || !this.status || !this.status.has_data) return;
    const parts = dateStr.split('-').map(Number);
    if (parts.length !== 3) return;
    let target = new Date(parts[0], parts[1] - 1, parts[2], 0, 0, 0);
    const minD = this.parseLocalIso(this.status.min_date);
    const maxD = this.parseLocalIso(this.status.max_date);
    if (target < minD) target = minD;
    if (target > maxD) target = maxD;
    this.currentStartDate = target;
    this.inputStartDate.value = this.formatDateInput(this.currentStartDate);
    this.updateSlider();
    this.refreshActiveTab();
  }

  navigateFirst() {
    if (!this.status || !this.status.min_date) return;
    this.currentStartDate = this.parseLocalIso(this.status.min_date);
    this.inputStartDate.value = this.formatDateInput(this.currentStartDate);
    this.updateSlider();
    this.refreshActiveTab();
  }

  navigatePrev() {
    if (!this.currentStartDate || !this.status) return;
    const stepDays = this.windowSpanDays < 9000 ? this.windowSpanDays : 7;
    const minD = this.parseLocalIso(this.status.min_date);
    const candidate = new Date(this.currentStartDate.getTime() - stepDays * 86400000);
    this.currentStartDate = candidate < minD ? minD : candidate;
    this.inputStartDate.value = this.formatDateInput(this.currentStartDate);
    this.updateSlider();
    this.refreshActiveTab();
  }

  navigateNext() {
    if (!this.currentStartDate || !this.status) return;
    const stepDays = this.windowSpanDays < 9000 ? this.windowSpanDays : 7;
    const maxD = this.parseLocalIso(this.status.max_date);
    const candidate = new Date(this.currentStartDate.getTime() + stepDays * 86400000);
    if (candidate < maxD) {
      this.currentStartDate = candidate;
      this.inputStartDate.value = this.formatDateInput(this.currentStartDate);
      this.updateSlider();
      this.refreshActiveTab();
    }
  }

  navigateLast() {
    if (!this.status || !this.status.max_date) return;
    const stepDays = this.windowSpanDays < 9000 ? this.windowSpanDays : 7;
    const minD = this.parseLocalIso(this.status.min_date);
    const maxD = this.parseLocalIso(this.status.max_date);
    const target = new Date(maxD.getTime() - stepDays * 86400000);
    this.currentStartDate = target < minD ? minD : target;
    this.inputStartDate.value = this.formatDateInput(this.currentStartDate);
    this.updateSlider();
    this.refreshActiveTab();
  }

  onSliderInput(sliderVal) {
    if (!this.status || !this.status.min_date) return;
    const minT = this.parseLocalIso(this.status.min_date).getTime();
    const maxT = this.parseLocalIso(this.status.max_date).getTime();
    this.currentStartDate = new Date(minT + (maxT - minT) * (sliderVal / 100));
    this.inputStartDate.value = this.formatDateInput(this.currentStartDate);
    this.refreshActiveTab();
  }

  updateSlider() {
    if (!this.status || !this.status.min_date) return;
    const minT = this.parseLocalIso(this.status.min_date).getTime();
    const maxT = this.parseLocalIso(this.status.max_date).getTime();
    const currT = this.currentStartDate.getTime();
    const pct = maxT <= minT ? 0 : Math.max(0, Math.min(100, ((currT - minT) / (maxT - minT)) * 100));
    this.weekSlider.value = pct;
  }

  getWindowStrings() {
    const startT = this.windowSpanDays >= 9000 ? this.parseLocalIso(this.status.min_date) : this.currentStartDate;
    const maxD = this.parseLocalIso(this.status.max_date);
    const endT = this.windowSpanDays >= 9000
      ? maxD
      : new Date(Math.min(maxD.getTime(), startT.getTime() + this.windowSpanDays * 86400000));
    const startStr = this.formatDateTimeString(startT);
    const endStr = this.formatDateTimeString(endT);

    const minT = this.parseLocalIso(this.status.min_date).getTime();
    const weekNum = Math.floor((startT.getTime() - minT) / (7 * 86400000)) + 1;
    const totalWeeks = Math.max(1, Math.ceil((maxD.getTime() - minT) / (7 * 86400000)));
    this.badgeWeek.textContent = `${weekNum} / ${totalWeeks}`;
    this.labelActiveWindow.textContent = `Week ${weekNum}/${totalWeeks}: ${startStr.replace('T', ' ')} to ${endStr.replace('T', ' ')}`;
    return { startStr, endStr };
  }

  refreshActiveTab() {
    if (!this.status || !this.status.has_data || !this.currentStartDate) return;
    this.getWindowStrings();
    if (this.activeTab === 'timeseries') this.fetchAndPlotTimeSeries();
    else if (this.activeTab === 'diel') this.fetchAndPlotDiel();
    else if (this.activeTab === 'windrose') this.fetchAndPlotWindRose();
    else if (this.activeTab === 'naaqs') this.fetchAndPlotDual();
  }

  async fetchAndPlotTimeSeries() {
    const activeSpecies = this.getActiveSpecies();
    if (activeSpecies.length === 0) return;
    const { startStr, endStr } = this.getWindowStrings();
    const interval = this.selectInterval.value;

    const params = new URLSearchParams({
      start: startStr,
      end: endStr,
      interval,
      columns: activeSpecies.join(','),
      include_raw: this.checkOverlayRaw.checked ? 'true' : 'false',
    });

    try {
      const res = await fetch(`/api/data?${params.toString()}`);
      const payload = await res.json();
      if (payload.error) {
        this.plotContainer.innerHTML = `<div class="plot-placeholder"><p style="color:#dc2626">Server error: ${payload.error}</p></div>`;
        return;
      }
      this.renderTimeSeries(payload, activeSpecies, interval, startStr, endStr);
      this.renderMetricCards(payload.stats || {}, activeSpecies);
    } catch (err) {
      this.plotContainer.innerHTML = `<div class="plot-placeholder"><p style="color:#dc2626">Plot fetch failed: ${err.message}</p></div>`;
    }
  }

  renderMetricCards(stats, activeSpecies) {
    this.metricCardsContainer.innerHTML = '';
    activeSpecies.forEach((sp, idx) => {
      const meta = this.getMeta(sp);
      const color = meta.color || FALLBACK_PALETTE[idx % FALLBACK_PALETTE.length];
      const st = stats[sp];
      const card = document.createElement('div');
      card.className = 'metric-card';
      card.style.borderLeftColor = color;
      if (st) {
        card.innerHTML = `
          <div class="metric-header"><span>${meta.short} (${meta.instrument || sp})</span><span style="color:${color}">●</span></div>
          <div class="metric-main"><span class="metric-value">${st.mean.toFixed(2)}</span><span class="metric-unit">${meta.unit} (avg)</span></div>
          <div class="metric-stats"><span>Min: ${st.min.toFixed(2)}</span><span>Max: ${st.max.toFixed(2)}</span><span>n=${st.count}</span></div>`;
      } else {
        const cov = meta.coverage ? `${meta.coverage[0]} to ${meta.coverage[1]}` : 'N/A';
        card.innerHTML = `
          <div class="metric-header"><span>${meta.short}</span><span style="color:#94a3b8">○</span></div>
          <div class="metric-main"><span class="metric-value" style="font-size:0.95rem;color:#64748b">No Data in Window</span></div>
          <div class="metric-stats"><span>Available: ${cov}</span></div>`;
      }
      this.metricCardsContainer.appendChild(card);
    });
  }

  renderTimeSeries(payload, activeSpecies, interval, startStr, endStr) {
    const n = activeSpecies.length;
    const seriesMap = payload.series || {};
    const rawMap = payload.raw_series || {};
    const traces = [];
    const annotations = [];

    const spacing = 0.045;
    const rowHeight = (1 - spacing * (n - 1)) / n;

    const layout = {
      hovermode: 'x unified',
      hoverdistance: 80,
      spikedistance: 1000,
      margin: { l: 78, r: 22, t: 36, b: 42 },
      paper_bgcolor: '#ffffff',
      plot_bgcolor: '#fafafa',
      showlegend: true,
      legend: { orientation: 'h', yanchor: 'bottom', y: 1.02, xanchor: 'right', x: 1, font: { size: 10 } },
      annotations,
    };

    const startAxis = startStr.replace('T', ' ');
    const endAxis = endStr.replace('T', ' ');

    activeSpecies.forEach((sp, idx) => {
      const axisSuffix = idx === 0 ? '' : String(idx + 1);
      const yRef = `y${axisSuffix}`;
      const xRef = `x${axisSuffix}`;
      const meta = this.getMeta(sp);
      const color = meta.color || FALLBACK_PALETTE[idx % FALLBACK_PALETTE.length];
      const unitStr = meta.unit ? ` (${meta.unit})` : '';

      if (this.checkOverlayRaw.checked && interval !== 'Raw' && rawMap[sp] && rawMap[sp].x.length > 0) {
        traces.push({
          x: rawMap[sp].x,
          y: rawMap[sp].y,
          mode: 'lines',
          type: 'scatter',
          name: `${meta.short} Raw`,
          line: { color: '#cbd5e1', width: 1, dash: 'dot' },
          xaxis: xRef,
          yaxis: yRef,
          showlegend: false,
          hoverinfo: 'skip',
        });
      }

      const pt = seriesMap[sp] || { x: [], y: [] };
      const hasValid = pt.y.some(v => v !== null && v !== undefined);
      traces.push({
        x: pt.x,
        y: pt.y,
        mode: 'lines',
        type: 'scatter',
        name: `${meta.short}${unitStr}`,
        line: { color, width: 2 },
        xaxis: xRef,
        yaxis: yRef,
        hovertemplate: `<b>%{y:.2f}</b> ${meta.unit}<extra>${meta.short}</extra>`,
      });

      const yTop = 1 - idx * (rowHeight + spacing);
      const yBottom = yTop - rowHeight;
      if (!hasValid) {
        const cov = meta.coverage ? ` (Available: ${meta.coverage[0]} to ${meta.coverage[1]})` : '';
        annotations.push({
          xref: 'paper',
          yref: 'paper',
          x: 0.5,
          y: (yBottom + yTop) / 2,
          text: `No measurements for ${sp} in this window${cov}`,
          showarrow: false,
          font: { size: 11, color: '#64748b' },
        });
      }

      layout[`yaxis${axisSuffix}`] = {
        domain: [Math.max(0, yBottom), Math.min(1, yTop)],
        title: { text: `<b>${meta.short}</b><br><span style="font-size:10px">${unitStr}</span>`, font: { size: 11, color } },
        gridcolor: '#e2e8f0',
        tickfont: { size: 10 },
      };

      layout[`xaxis${axisSuffix}`] = {
        anchor: yRef,
        matches: 'x',
        range: [startAxis, endAxis],
        showticklabels: idx === n - 1,
        gridcolor: '#e2e8f0',
        showspikes: true,
        spikemode: 'across',
        spikethickness: 1,
        spikedash: 'dot',
        spikecolor: '#94a3b8',
        tickfont: { size: 10 },
      };
    });

    Plotly.react(this.plotContainer, traces, layout, { responsive: true, displaylogo: false });
  }

  async fetchAndPlotDiel() {
    const col = this.selectDielSpecies.value;
    if (!col) return;
    const res = await fetch(`/api/diel?column=${encodeURIComponent(col)}`);
    const d = await res.json();
    if (!d.has_data) return;

    const meta = this.getMeta(col);
    const unitStr = meta.unit ? ` (${meta.unit})` : '';
    const hours = d.hours;

    // Interleaved segments for 5-95% whiskers
    const wx = [], wy = [];
    hours.forEach((h, i) => {
      if (d.P5[i] !== null && d.P95[i] !== null) {
        wx.push(h, h, null);
        wy.push(d.P5[i], d.P95[i], null);
      }
    });

    const boxTraces = [
      { x: wx, y: wy, mode: 'lines', name: '5–95%', line: { color: '#3b82f6', width: 2 }, hoverinfo: 'skip' },
      {
        x: hours,
        y: hours.map((_, i) => (d.P75[i] !== null && d.P25[i] !== null ? d.P75[i] - d.P25[i] : null)),
        base: d.P25,
        type: 'bar',
        width: 0.52,
        name: '25–75%',
        marker: { color: '#1d4ed8', opacity: 0.85 },
        hovertemplate: 'Hour %{x}<br>25th: %{base:.2f}<br>75th: %{y:.2f} above base<extra></extra>',
      },
      { x: hours, y: d.Median, mode: 'lines', name: 'Median', line: { color: '#0284c7', width: 2.2 } },
      { x: hours, y: d.Mean, mode: 'markers', name: 'Mean', marker: { color: '#f97316', size: 8 } },
    ];

    Plotly.react(this.dielBoxContainer, boxTraces, {
      title: { text: `Diel Profile of ${meta.label} [${meta.instrument}]`, font: { size: 13 } },
      xaxis: { title: 'Hour of Day', dtick: 1, gridcolor: '#e2e8f0' },
      yaxis: { title: `${meta.short}${unitStr}`, gridcolor: '#e2e8f0' },
      margin: { l: 60, r: 20, t: 42, b: 40 },
      legend: { orientation: 'h', y: 1.08, x: 1, xanchor: 'right' },
      barmode: 'overlay',
    }, { responsive: true, displaylogo: false });

    const seasTraces = ['Fall', 'Spring', 'Summer', 'Winter']
      .filter(s => d[s] && d[s].some(v => v !== null))
      .map(s => ({ x: hours, y: d[s], mode: 'lines+markers', name: s, line: { color: SEASON_COLORS[s], width: 2 }, marker: { size: 4 } }));

    Plotly.react(this.dielSeasonContainer, seasTraces, {
      title: { text: `Seasonal Diel Profile of ${meta.short}`, font: { size: 12 } },
      xaxis: { title: 'Hour of Day', dtick: 2, gridcolor: '#e2e8f0' },
      yaxis: { title: `${meta.short}${unitStr}`, gridcolor: '#e2e8f0' },
      margin: { l: 55, r: 15, t: 40, b: 40 },
    }, { responsive: true, displaylogo: false });

    const wkTraces = [
      { x: hours, y: d.Weekday, mode: 'lines+markers', name: 'Weekday', line: { color: '#2563eb', width: 2.2 }, marker: { size: 4 } },
      { x: hours, y: d.Weekend, mode: 'lines+markers', name: 'Weekend', line: { color: '#f97316', width: 2.2 }, marker: { size: 4 } },
    ];
    Plotly.react(this.dielWkdayContainer, wkTraces, {
      title: { text: `Weekday vs. Weekend Diel Profile of ${meta.short}`, font: { size: 12 } },
      xaxis: { title: 'Hour of Day', dtick: 2, gridcolor: '#e2e8f0' },
      yaxis: { title: `${meta.short}${unitStr}`, gridcolor: '#e2e8f0' },
      margin: { l: 55, r: 15, t: 40, b: 40 },
    }, { responsive: true, displaylogo: false });
  }

  async fetchAndPlotWindRose() {
    const col = this.selectRoseCol.value;
    if (!col) return;
    const scope = this.selectRoseScope.value;
    const { startStr, endStr } = this.getWindowStrings();
    const params = new URLSearchParams({ column: col, scope, start: startStr, end: endStr });
    const res = await fetch(`/api/wind_rose?${params.toString()}`);
    const d = await res.json();
    if (!d.has_data) {
      Plotly.react(this.windRoseContainer, [], { title: 'WindDir & selected variable overlap required.' });
      return;
    }

    const meta = this.getMeta(col);
    const unitStr = meta.unit ? ` (${meta.unit})` : '';
    const traces = d.bin_labels.map((lbl, i) => ({
      type: 'barpolar',
      r: d.fractions[lbl],
      theta: d.sector_labels,
      name: lbl,
      marker: { color: d.bin_colors[i], line: { color: '#dc2626', width: 1 } },
    }));

    Plotly.react(this.windRoseContainer, traces, {
      title: `Ephraim ${meta.short} Wind Rose${unitStr} (n=${d.total_samples.toLocaleString()})`,
      barmode: 'stack',
      polar: {
        angularaxis: { direction: 'clockwise', rotation: 90, tickfont: { size: 11 } },
        radialaxis: { tickformat: '.2f', angle: 90, tickangle: 0 },
      },
      legend: { title: { text: `${meta.short}${unitStr}` } },
      margin: { l: 40, r: 40, t: 55, b: 40 },
    }, { responsive: true, displaylogo: false });
  }

  async fetchAndPlotDual() {
    const leftCol = this.selectDualLeft.value;
    const rightCol = this.selectDualRight.value;
    if (!leftCol) return;
    const { startStr, endStr } = this.getWindowStrings();
    const cols = rightCol && rightCol !== leftCol ? `${leftCol},${rightCol}` : leftCol;
    const params = new URLSearchParams({
      start: startStr,
      end: endStr,
      interval: this.selectInterval.value,
      columns: cols,
      include_raw: 'false',
    });

    const res = await fetch(`/api/data?${params.toString()}`);
    const payload = await res.json();
    const sMap = payload.series || {};
    const m1 = this.getMeta(leftCol);
    const traces = [];
    if (sMap[leftCol]) {
      traces.push({
        x: sMap[leftCol].x,
        y: sMap[leftCol].y,
        name: `${m1.short} (${m1.unit})`,
        type: 'scatter',
        mode: 'lines',
        line: { color: m1.color, width: 2.2 },
      });
    }
    const layout = {
      title: `Dual-Species Window Overlay: ${startStr.split('T')[0]} to ${endStr.split('T')[0]}`,
      hovermode: 'x unified',
      margin: { l: 65, r: 65, t: 45, b: 40 },
      yaxis: { title: `${m1.short} (${m1.unit})`, titlefont: { color: m1.color }, gridcolor: '#e2e8f0' },
      legend: { orientation: 'h', y: 1.08, x: 0 },
    };

    if (rightCol && rightCol !== leftCol && sMap[rightCol]) {
      const m2 = this.getMeta(rightCol);
      traces.push({
        x: sMap[rightCol].x,
        y: sMap[rightCol].y,
        name: `${m2.short} (${m2.unit})`,
        type: 'scatter',
        mode: 'lines',
        yaxis: 'y2',
        line: { color: m2.color, width: 1.8 },
      });
      layout.yaxis2 = {
        title: `${m2.short} (${m2.unit})`,
        titlefont: { color: m2.color },
        overlaying: 'y',
        side: 'right',
      };
    }

    Plotly.react(this.dualPlotContainer, traces, layout, { responsive: true, displaylogo: false });
  }

  async fetchNaaqs() {
    const res = await fetch('/api/naaqs');
    const d = await res.json();
    this.naaqsTableBody.innerHTML = '';
    (d.rows || []).forEach(r => {
      const tr = document.createElement('tr');
      tr.innerHTML = `<td><b>${r.species}</b></td><td>${r.naaqs}</td><td>${r.measured}</td><td>${r.status}</td><td>${r.notes}</td>`;
      this.naaqsTableBody.appendChild(tr);
    });
  }

  renderInstrumentTable(instruments) {
    this.instTableBody.innerHTML = '';
    instruments.forEach(r => {
      const tr = document.createElement('tr');
      tr.innerHTML = `<td><b>${r.species}</b></td><td>${r.instrument}</td><td>${r.units}</td><td>${r.notes}</td>`;
      this.instTableBody.appendChild(tr);
    });
  }

  exportCsv() {
    if (!this.status || !this.status.has_data) {
      alert('Please load data before exporting.');
      return;
    }
    const { startStr, endStr } = this.getWindowStrings();
    const interval = this.selectInterval.value;
    const scope = this.selectExportScope.value;
    const colsMode = this.selectExportCols.value;
    const params = new URLSearchParams({ interval, scope, start: startStr, end: endStr });
    if (colsMode === 'selected') {
      params.set('columns', this.getActiveSpecies().join(','));
    }
    window.open(`/api/export_csv?${params.toString()}`, '_blank');
  }
}

document.addEventListener('DOMContentLoaded', () => {
  window.dashboard = new AirQualityDashboard();
});

"""FastAPI web dashboard for Solarnet monitoring."""

import asyncio
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from corna_monitoring import config

logger = logging.getLogger(__name__)

# WebSocket connections
_ws_clients: set[WebSocket] = set()

# Latest data cache
_latest_data: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Solarnet Dashboard avviata")
    yield
    logger.info("Solarnet Dashboard arrestata")


app = FastAPI(title="Solarnet Dashboard", version="2.0", lifespan=lifespan)

# ── Helpers ───────────────────────────────────────────────────────────

def _get_db():
    db = config.get("storage.database", "solar_monitor.db")
    return sqlite3.connect(db)


def _query(sql: str, params: tuple = ()) -> list[dict]:
    conn = _get_db()
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ── REST Endpoints ────────────────────────────────────────────────────

@app.get("/api/live")
def get_live():
    """Latest readings for each device."""
    rows = _query("""
        SELECT device, power_ac, power_dc, temp_inv, status,
               yield_daily, expected_p, insulation, pv1_i, pv2_i,
               MAX(timestamp) as timestamp
        FROM power_logs
        WHERE timestamp > datetime('now', '-10 minutes')
        GROUP BY device
    """)
    result = {}
    for r in rows:
        dev = r.pop("device", "unknown")
        # PR calculation
        pac = r.get("power_ac") or 0
        exp = r.get("expected_p") or 0
        r["pr"] = round(pac / exp * 100, 1) if exp > 50 else 0
        result[dev] = r
    return {"timestamp": datetime.now().isoformat(), "devices": result}


@app.get("/api/history")
def get_history(days: int = 1, device: str | None = None):
    """Historical data for charting."""
    sql = """
        SELECT timestamp, device, power_ac, expected_p, yield_daily, temp_inv, insulation
        FROM power_logs
        WHERE timestamp > datetime('now', ? || ' days')
        AND device LIKE 'Inverter_%'
    """
    params = [f"-{days}"]
    if device:
        sql += " AND device = ?"
        params.append(device)
    sql += " ORDER BY timestamp"
    return _query(sql, tuple(params))


@app.get("/api/kpi")
def get_kpi(days: int = 7):
    """Key performance indicators."""
    rows = _query("""
        SELECT device,
               AVG(power_ac) as avg_power,
               MAX(power_ac) as peak_power,
               MAX(yield_daily) as max_yield,
               AVG(CASE WHEN expected_p > 50 THEN power_ac * 100.0 / expected_p END) as avg_pr,
               MIN(insulation) as min_insulation,
               COUNT(*) as data_points
        FROM power_logs
        WHERE timestamp > datetime('now', ? || ' days')
        AND device LIKE 'Inverter_%'
        GROUP BY device
    """, (f"-{days}",))
    for r in rows:
        for k in ("avg_power", "peak_power", "max_yield", "avg_pr", "min_insulation"):
            if r.get(k) is not None:
                r[k] = round(r[k], 2)
    return rows


@app.get("/api/alerts")
def get_alerts():
    """Recent anomalies."""
    alerts = []
    rows = _query("""
        SELECT timestamp, device, insulation, pv1_i, pv2_i
        FROM power_logs
        WHERE timestamp > datetime('now', '-24 hours')
        AND device LIKE 'Inverter_%'
        ORDER BY timestamp DESC
    """)
    thresh = config.thresholds()
    for r in rows:
        if r.get("insulation") is not None and r["insulation"] < thresh.get("insulation_min", 0.5):
            alerts.append({
                "time": r["timestamp"], "device": r["device"],
                "type": "insulation", "value": r["insulation"],
                "message": f"Isolamento basso: {r['insulation']} MΩ",
            })
        pv1 = r.get("pv1_i") or 0
        pv2 = r.get("pv2_i") or 0
        if pv1 > 0.5 and pv2 > 0.5:
            diff = abs(pv1 - pv2) / max(pv1, pv2)
            if diff > thresh.get("string_imbalance", 0.20):
                alerts.append({
                    "time": r["timestamp"], "device": r["device"],
                    "type": "string_imbalance", "value": round(diff * 100, 1),
                    "message": f"Squilibrio stringhe: {diff:.1%}",
                })

    # Deduplicate by device+type (keep most recent)
    seen = set()
    unique = []
    for a in alerts:
        key = (a["device"], a["type"])
        if key not in seen:
            seen.add(key)
            unique.append(a)
    return unique[:20]


@app.get("/api/weather")
def get_weather():
    """Latest weather data from DB."""
    rows = _query("""
        SELECT timestamp, power_ac as value, device
        FROM power_logs
        WHERE device LIKE 'Weather%' OR device LIKE 'CCI_%'
        AND timestamp > datetime('now', '-1 hour')
        ORDER BY timestamp DESC
        LIMIT 10
    """)
    return rows


# ── WebSocket ─────────────────────────────────────────────────────────

@app.websocket("/ws/telemetry")
async def ws_telemetry(ws: WebSocket):
    await ws.accept()
    _ws_clients.add(ws)
    logger.info("WebSocket client connesso (%d totali)", len(_ws_clients))
    try:
        while True:
            # Send latest data every 5 seconds
            live = get_live()
            await ws.send_json(live)
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        _ws_clients.discard(ws)
        logger.info("WebSocket client disconnesso")
    except Exception:
        _ws_clients.discard(ws)


# ── HTML Dashboard ────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def dashboard():
    """Serve the main dashboard page."""
    html_path = Path(__file__).parent / "templates" / "dashboard.html"
    if html_path.exists():
        return html_path.read_text(encoding="utf-8")
    return _inline_dashboard()


def _inline_dashboard() -> str:
    return """<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Solarnet Dashboard</title>
<script src="https://cdn.tailwindcss.com"></script>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<style>
  body { background: #0f172a; color: #e2e8f0; font-family: system-ui, sans-serif; }
  .card { background: #1e293b; border-radius: 12px; padding: 1.5rem; }
  .gauge { font-size: 2.5rem; font-weight: 700; }
  .status-ok { color: #22c55e; }
  .status-warn { color: #eab308; }
  .status-err { color: #ef4444; }
  .pulse { animation: pulse 2s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.5} }
</style>
</head>
<body class="p-4 md:p-8">

<header class="flex justify-between items-center mb-6">
  <h1 class="text-2xl font-bold">
    <span class="text-yellow-400">&#9728;</span> Solarnet Dashboard
  </h1>
  <div id="clock" class="text-sm text-gray-400"></div>
</header>

<div id="status-bar" class="mb-4 text-sm">
  <span id="conn-status" class="pulse text-yellow-400">Connessione...</span>
</div>

<!-- KPI Cards -->
<div class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
  <div class="card text-center">
    <div class="text-xs text-gray-400 uppercase">Potenza Totale</div>
    <div id="kpi-power" class="gauge status-ok">-- W</div>
  </div>
  <div class="card text-center">
    <div class="text-xs text-gray-400 uppercase">Yield Oggi</div>
    <div id="kpi-yield" class="gauge text-blue-400">-- kWh</div>
  </div>
  <div class="card text-center">
    <div class="text-xs text-gray-400 uppercase">PR Istantaneo</div>
    <div id="kpi-pr" class="gauge text-purple-400">-- %</div>
  </div>
  <div class="card text-center">
    <div class="text-xs text-gray-400 uppercase">Allarmi</div>
    <div id="kpi-alerts" class="gauge text-gray-400">0</div>
  </div>
</div>

<!-- Charts -->
<div class="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
  <div class="card">
    <h3 class="text-sm font-semibold mb-2 text-gray-300">Potenza AC (ultime 24h)</h3>
    <canvas id="chartPower" height="200"></canvas>
  </div>
  <div class="card">
    <h3 class="text-sm font-semibold mb-2 text-gray-300">Produzione Giornaliera</h3>
    <canvas id="chartYield" height="200"></canvas>
  </div>
</div>

<!-- Device Cards -->
<div id="device-cards" class="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6"></div>

<!-- Alerts Table -->
<div class="card">
  <h3 class="text-sm font-semibold mb-2 text-gray-300">Allarmi Recenti</h3>
  <div id="alerts-table" class="text-xs overflow-auto max-h-60">
    <table class="w-full"><thead><tr class="text-left text-gray-500">
      <th class="p-1">Ora</th><th class="p-1">Device</th><th class="p-1">Tipo</th><th class="p-1">Messaggio</th>
    </tr></thead><tbody id="alerts-body"></tbody></table>
  </div>
</div>

<script>
const WS_URL = `ws://${location.host}/ws/telemetry`;
let ws, powerChart, yieldChart;

// Clock
setInterval(() => {
  document.getElementById('clock').textContent = new Date().toLocaleString('it-IT');
}, 1000);

// Charts init
function initCharts() {
  const opts = {responsive:true, maintainAspectRatio:false, plugins:{legend:{labels:{color:'#94a3b8',font:{size:10}}}},
    scales:{x:{ticks:{color:'#64748b',maxTicksLimit:8},grid:{color:'#334155'}},y:{ticks:{color:'#64748b'},grid:{color:'#334155'}}}};

  powerChart = new Chart(document.getElementById('chartPower'), {
    type: 'line', data: {labels:[], datasets:[]}, options: {...opts, plugins:{...opts.plugins, title:{display:false}}}
  });
  yieldChart = new Chart(document.getElementById('chartYield'), {
    type: 'bar', data: {labels:[], datasets:[]}, options: opts
  });
}

// Fetch history and populate charts
async function loadHistory() {
  try {
    const res = await fetch('/api/history?days=1');
    const data = await res.json();
    const byDev = {};
    data.forEach(r => {
      if (!byDev[r.device]) byDev[r.device] = {ts:[], pac:[], exp:[]};
      byDev[r.device].ts.push(r.timestamp.substring(11,16));
      byDev[r.device].pac.push(r.power_ac||0);
      byDev[r.device].exp.push(r.expected_p||0);
    });
    const colors = ['#22c55e','#3b82f6','#eab308','#ef4444'];
    let i=0;
    powerChart.data.datasets = [];
    for (const [dev, d] of Object.entries(byDev)) {
      powerChart.data.labels = d.ts;
      powerChart.data.datasets.push({label:dev+' Reale',data:d.pac,borderColor:colors[i%4],borderWidth:1.5,pointRadius:0,fill:false});
      powerChart.data.datasets.push({label:dev+' Atteso',data:d.exp,borderColor:colors[i%4],borderWidth:1,borderDash:[4,4],pointRadius:0,fill:false});
      i++;
    }
    powerChart.update();
  } catch(e) { console.error('History error', e); }
}

// Load KPIs
async function loadKPI() {
  try {
    const res = await fetch('/api/kpi?days=1');
    const data = await res.json();
    let totalYield = 0;
    data.forEach(r => { totalYield += r.max_yield || 0; });
    document.getElementById('kpi-yield').textContent = totalYield.toFixed(1) + ' kWh';
  } catch(e) {}
}

// Load alerts
async function loadAlerts() {
  try {
    const res = await fetch('/api/alerts');
    const data = await res.json();
    document.getElementById('kpi-alerts').textContent = data.length;
    document.getElementById('kpi-alerts').className = 'gauge ' + (data.length > 0 ? 'status-err' : 'status-ok');
    const tbody = document.getElementById('alerts-body');
    tbody.innerHTML = data.map(a =>
      `<tr class="border-t border-gray-700"><td class="p-1">${a.time||''}</td><td class="p-1">${a.device}</td><td class="p-1 ${a.type==='insulation'?'text-red-400':'text-yellow-400'}">${a.type}</td><td class="p-1">${a.message}</td></tr>`
    ).join('');
  } catch(e) {}
}

// WebSocket
function connectWS() {
  ws = new WebSocket(WS_URL);
  ws.onopen = () => {
    document.getElementById('conn-status').textContent = 'Live';
    document.getElementById('conn-status').className = 'text-green-400';
  };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    updateLive(msg);
  };
  ws.onclose = () => {
    document.getElementById('conn-status').textContent = 'Disconnesso';
    document.getElementById('conn-status').className = 'pulse text-red-400';
    setTimeout(connectWS, 5000);
  };
}

function updateLive(msg) {
  const devs = msg.devices || {};
  let totalPower = 0, totalPR = 0, prCount = 0;
  const container = document.getElementById('device-cards');
  container.innerHTML = '';

  for (const [name, d] of Object.entries(devs)) {
    if (!name.startsWith('Inverter')) continue;
    const pac = d.power_ac || 0;
    totalPower += pac;
    if (d.pr > 0) { totalPR += d.pr; prCount++; }

    const statusClass = pac > 100 ? 'status-ok' : (pac > 0 ? 'status-warn' : 'status-err');
    container.innerHTML += `<div class="card">
      <div class="flex justify-between items-center mb-2">
        <span class="font-semibold text-sm">${name}</span>
        <span class="text-xs ${statusClass}">${pac > 0 ? 'ONLINE' : 'OFFLINE'}</span>
      </div>
      <div class="grid grid-cols-2 gap-2 text-xs">
        <div>AC: <b>${pac.toFixed(0)} W</b></div>
        <div>DC: <b>${(d.power_dc||0).toFixed(0)} W</b></div>
        <div>Temp: <b>${(d.temp_inv||0).toFixed(1)}°C</b></div>
        <div>ISO: <b class="${(d.insulation||1)<0.5?'text-red-400':''}">${(d.insulation||0).toFixed(2)} MΩ</b></div>
        <div>Yield: <b>${(d.yield_daily||0).toFixed(1)} kWh</b></div>
        <div>PR: <b>${(d.pr||0).toFixed(1)}%</b></div>
      </div>
    </div>`;
  }

  document.getElementById('kpi-power').textContent = totalPower.toFixed(0) + ' W';
  document.getElementById('kpi-power').className = 'gauge ' + (totalPower > 100 ? 'status-ok' : 'status-warn');
  if (prCount > 0) {
    document.getElementById('kpi-pr').textContent = (totalPR/prCount).toFixed(1) + ' %';
  }
}

// Init
initCharts();
loadHistory();
loadKPI();
loadAlerts();
connectWS();
setInterval(loadHistory, 60000);
setInterval(loadAlerts, 30000);
</script>
</body>
</html>"""


def start_dashboard(host: str = "0.0.0.0", port: int = 8080):
    """Convenience function to start the dashboard server."""
    import uvicorn
    from corna_monitoring.logger_setup import setup_logging
    setup_logging()
    logger.info("Avvio Dashboard su http://%s:%d", host, port)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    start_dashboard()

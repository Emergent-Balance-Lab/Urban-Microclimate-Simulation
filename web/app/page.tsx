"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import DataWorkbench from "./data-workbench";
import type { RealSceneProfile } from "./geo-import";

type Params = {
  airTemp: number;
  humidity: number;
  solar: number;
  rain: number;
  cloud: number;
  wind: number;
  windDir: number;
  vegetation: number;
  building: number;
  surfaceWater: number;
  albedo: number;
};

type Metrics = {
  air: number;
  surface: number;
  evap: number;
  water: number;
  runoff: number;
};

type HistoryPoint = Metrics & { t: number };
type ViewMode = "temperature" | "evaporation" | "water";

const DEFAULTS: Params = {
  airTemp: 29,
  humidity: 62,
  solar: 560,
  rain: 2.5,
  cloud: 38,
  wind: 1.8,
  windDir: 235,
  vegetation: 28,
  building: 42,
  surfaceWater: 0.35,
  albedo: 0.22,
};

const PRESETS: Record<string, Params> = {
  "午后街区": DEFAULTS,
  "强降雨脉冲": { ...DEFAULTS, airTemp: 27, humidity: 88, solar: 120, rain: 18, cloud: 92, wind: 3.2, surfaceWater: 1.4 },
  "高温少云": { ...DEFAULTS, airTemp: 34, humidity: 38, solar: 850, rain: 0, cloud: 8, wind: 0.8, surfaceWater: 0.05, albedo: 0.17 },
  "雨后蒸发": { ...DEFAULTS, airTemp: 28, humidity: 72, solar: 620, rain: 0, cloud: 32, wind: 2.4, surfaceWater: 2.2, vegetation: 38 },
};

const CONTROL_GROUPS = [
  {
    title: "大气强迫",
    controls: [
      ["airTemp", "背景气温", 18, 42, 0.5, "°C"],
      ["humidity", "相对湿度", 20, 100, 1, "%"],
      ["solar", "太阳辐射", 0, 1000, 10, "W/m²"],
      ["cloud", "云量", 0, 100, 1, "%"],
      ["rain", "降雨强度", 0, 30, 0.5, "mm/h"],
    ],
  },
  {
    title: "风场与地表",
    controls: [
      ["wind", "风速", 0, 8, 0.1, "m/s"],
      ["windDir", "风向", 0, 359, 1, "°"],
      ["vegetation", "植被覆盖", 0, 80, 1, "%"],
      ["building", "建筑密度", 0, 75, 1, "%"],
      ["surfaceWater", "初始积水", 0, 5, 0.05, "kg/m²"],
      ["albedo", "地表反照率", 0.08, 0.55, 0.01, ""],
    ],
  },
] as const;

function clamp(value: number, min: number, max: number) {
  return Math.max(min, Math.min(max, value));
}

function hash(x: number, y: number) {
  const v = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
  return v - Math.floor(v);
}

function derive(params: Params, phase: number, previous?: Metrics): Metrics {
  const daylight = 0.78 + 0.22 * Math.sin(phase * 0.055);
  const netSolar = params.solar * (1 - params.cloud / 132) * daylight;
  const shade = params.building * 0.027;
  const wetCooling = Math.sqrt(params.surfaceWater + params.rain * 0.08) * (1 + params.wind * 0.04);
  const greenCooling = params.vegetation * 0.025 * (0.55 + params.surfaceWater * 0.16);
  const targetSurface = params.airTemp + netSolar * 0.0081 * (1 - params.albedo) - shade - wetCooling - greenCooling;
  const targetAir = params.airTemp + (targetSurface - params.airTemp) * 0.18 + params.building * 0.005 - params.wind * 0.07;
  const vaporDeficit = clamp(1 - params.humidity / 100, 0, 1);
  const waterAvail = clamp(params.surfaceWater / 1.4 + params.vegetation / 120 + params.rain / 45, 0, 1.8);
  const evap = clamp((0.016 + netSolar / 2400) * vaporDeficit * (1 + params.wind * 0.13) * waterAvail, 0, 0.42);
  const water = clamp(params.surfaceWater + params.rain * 0.035 - evap * 0.18, 0, 5.8);
  const runoff = clamp((water - 3.4) * 0.28 + Math.max(0, params.rain - 16) * 0.018, 0, 1.8);
  const blend = 0.085;
  return {
    air: previous ? previous.air + (targetAir - previous.air) * blend : targetAir,
    surface: previous ? previous.surface + (targetSurface - previous.surface) * blend : targetSurface,
    evap,
    water,
    runoff,
  };
}

function tempColor(value: number) {
  const n = clamp((value - 22) / 17, 0, 1);
  const stops = [
    [26, 124, 171],
    [41, 197, 182],
    [244, 209, 96],
    [240, 116, 72],
    [177, 52, 82],
  ];
  const scaled = n * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(scaled));
  const f = scaled - i;
  const c = stops[i].map((v, k) => Math.round(v + (stops[i + 1][k] - v) * f));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

function fieldColor(mode: ViewMode, temperature: number, evap: number, water: number) {
  if (mode === "temperature") return tempColor(temperature);
  if (mode === "evaporation") {
    const n = clamp(evap / 0.34, 0, 1);
    return `rgb(${Math.round(38 + n * 73)},${Math.round(82 + n * 153)},${Math.round(112 + n * 96)})`;
  }
  const n = clamp(water / 4.5, 0, 1);
  return `rgb(${Math.round(39 - n * 16)},${Math.round(81 + n * 83)},${Math.round(102 + n * 125)})`;
}

function drawScene(canvas: HTMLCanvasElement, params: Params, metrics: Metrics, mode: ViewMode, phase: number, realScene: RealSceneProfile | null) {
  const rect = canvas.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const width = Math.max(320, rect.width);
  const height = Math.max(380, rect.height);
  if (canvas.width !== width * dpr || canvas.height !== height * dpr) {
    canvas.width = width * dpr;
    canvas.height = height * dpr;
  }
  const context = canvas.getContext("2d");
  if (!context) return;
  const ctx: CanvasRenderingContext2D = context;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const bg = ctx.createLinearGradient(0, 0, 0, height);
  bg.addColorStop(0, params.cloud > 75 ? "#243b48" : "#102c3b");
  bg.addColorStop(0.62, "#0a1f2c");
  bg.addColorStop(1, "#07151e");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, width, height);

  const glow = ctx.createRadialGradient(width * 0.7, height * 0.04, 8, width * 0.7, height * 0.04, width * 0.55);
  glow.addColorStop(0, `rgba(255,210,121,${0.23 * (1 - params.cloud / 120)})`);
  glow.addColorStop(1, "rgba(255,210,121,0)");
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);

  // Cloud deck, deliberately stylized to keep the field readable.
  const cloudAlpha = params.cloud / 100 * 0.52;
  for (let i = 0; i < 8; i++) {
    const x = ((i * 151 + phase * params.wind * 0.16) % (width + 220)) - 110;
    const y = 48 + (i % 3) * 24;
    ctx.fillStyle = `rgba(198,220,225,${cloudAlpha * (0.62 + (i % 2) * 0.24)})`;
    ctx.beginPath();
    ctx.ellipse(x, y, 76, 15, 0, 0, Math.PI * 2);
    ctx.ellipse(x + 42, y - 8, 52, 20, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  const cols = width < 720 ? 10 : 13;
  const rows = width < 720 ? 10 : 13;
  const realCells = realScene ? (cols === 10 ? realScene.cells10 : realScene.cells13) : null;
  const tileW = Math.min(width / 11.4, 52);
  const tileH = tileW * 0.5;
  const originX = width * 0.5;
  const originY = height * 0.26;
  const project = (x: number, y: number, z = 0) => ({
    x: originX + (x - y) * tileW * 0.5,
    y: originY + (x + y) * tileH * 0.5 - z,
  });

  function tilePath(x: number, y: number, z = 0) {
    const a = project(x, y, z);
    const b = project(x + 1, y, z);
    const c = project(x + 1, y + 1, z);
    const d = project(x, y + 1, z);
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.lineTo(c.x, c.y);
    ctx.lineTo(d.x, d.y);
    ctx.closePath();
  }

  const cells: Array<{ x: number; y: number; building: boolean; levels: number; vegetation: boolean; terrain: number; localTemp: number }> = [];
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      const r = hash(x + 3, y + 5);
      const realCell = realCells?.[y * cols + x];
      const building = realCell ? realCell.buildingLevels > 0 : r < params.building / 100 * 0.76 && !(x > cols * 0.36 && x < cols * 0.56 && y > rows * 0.35 && y < rows * 0.62);
      const levels = realCell ? realCell.buildingLevels : building ? 1 + Math.floor(hash(x + 41, y + 13) * 5) : 0;
      const vegetation = realCell ? realCell.vegetation : !building && hash(x + 2, y + 2) < params.vegetation / 100 * 0.72;
      const terrain = realCell?.elevation ?? 0;
      const localTemp = metrics.surface + (hash(x + 71, y + 11) - 0.5) * 2.4 - (building ? 0.6 : 0) - (vegetation ? 0.45 : 0) - terrain * 0.35;
      cells.push({ x, y, building, levels, vegetation, terrain, localTemp });
    }
  }

  for (const cell of cells.sort((a, b) => a.x + a.y - (b.x + b.y))) {
    const evapLocal = metrics.evap * (0.55 + hash(cell.x + 10, cell.y + 90) * 0.9) * (1 + params.vegetation / 130);
    const waterLocal = metrics.water * (0.72 + hash(cell.x + 88, cell.y + 8) * 0.5);
    const groundZ = cell.terrain * tileH * 0.72;
    tilePath(cell.x, cell.y, groundZ);
    ctx.fillStyle = fieldColor(mode, cell.localTemp, evapLocal, waterLocal);
    ctx.globalAlpha = cell.building ? 0.57 : 0.9;
    ctx.fill();
    ctx.strokeStyle = "rgba(199,230,230,.13)";
    ctx.lineWidth = 0.65;
    ctx.stroke();
    ctx.globalAlpha = 1;

    if (!cell.building && cell.vegetation) {
      const p = project(cell.x + 0.5, cell.y + 0.5, groundZ + 3);
      ctx.fillStyle = "rgba(71,183,134,.9)";
      ctx.beginPath();
      ctx.arc(p.x, p.y, 2.8 + tileW * 0.04, 0, Math.PI * 2);
      ctx.fill();
    }

    if (cell.building) {
      const z = groundZ + cell.levels * tileH * 0.76 + 7;
      const b = project(cell.x + 1, cell.y, groundZ);
      const c = project(cell.x + 1, cell.y + 1, groundZ);
      const d = project(cell.x, cell.y + 1, groundZ);
      const bt = project(cell.x + 1, cell.y, z);
      const ct = project(cell.x + 1, cell.y + 1, z);
      const dt = project(cell.x, cell.y + 1, z);
      ctx.fillStyle = "rgba(18,39,49,.92)";
      ctx.beginPath(); ctx.moveTo(b.x,b.y); ctx.lineTo(c.x,c.y); ctx.lineTo(ct.x,ct.y); ctx.lineTo(bt.x,bt.y); ctx.closePath(); ctx.fill();
      ctx.fillStyle = "rgba(25,54,65,.96)";
      ctx.beginPath(); ctx.moveTo(c.x,c.y); ctx.lineTo(d.x,d.y); ctx.lineTo(dt.x,dt.y); ctx.lineTo(ct.x,ct.y); ctx.closePath(); ctx.fill();
      tilePath(cell.x, cell.y, z);
      ctx.fillStyle = tempColor(cell.localTemp - 0.8);
      ctx.globalAlpha = 0.84;
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.strokeStyle = "rgba(197,225,222,.2)";
      ctx.stroke();
    }

    if (mode === "evaporation" && !cell.building && evapLocal > 0.025) {
      const p = project(cell.x + 0.5, cell.y + 0.5, groundZ + 7 + Math.sin(phase * 0.08 + cell.x) * 3);
      ctx.strokeStyle = `rgba(119,230,216,${clamp(evapLocal * 2.8, .08, .64)})`;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(p.x, p.y + 8);
      ctx.bezierCurveTo(p.x - 4, p.y + 2, p.x + 4, p.y - 3, p.x, p.y - 10);
      ctx.stroke();
    }
  }

  // Rain particles are tied directly to the rain slider.
  const drops = Math.round(params.rain * 4.2);
  const dir = (params.windDir * Math.PI) / 180;
  const slant = Math.sin(dir) * params.wind * 2.2;
  ctx.strokeStyle = `rgba(105,198,238,${0.28 + Math.min(params.rain / 40, .45)})`;
  ctx.lineWidth = params.rain > 12 ? 1.35 : 0.9;
  for (let i = 0; i < drops; i++) {
    const seed = hash(i + 9, 2);
    const x = (seed * width + phase * slant + i * 17) % (width + 40) - 20;
    const y = (hash(i, 17) * height + phase * (3.5 + params.rain * 0.09)) % (height * 0.86);
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x - slant * 0.8, y + 10 + params.rain * 0.18);
    ctx.stroke();
  }

  const compassX = width - 64;
  const compassY = 58;
  ctx.strokeStyle = "rgba(217,237,234,.68)";
  ctx.lineWidth = 1;
  ctx.beginPath(); ctx.arc(compassX, compassY, 25, 0, Math.PI * 2); ctx.stroke();
  const arrow = (params.windDir - 90) * Math.PI / 180;
  ctx.beginPath(); ctx.moveTo(compassX, compassY); ctx.lineTo(compassX + Math.cos(arrow) * 20, compassY + Math.sin(arrow) * 20); ctx.stroke();
  ctx.fillStyle = "rgba(224,241,239,.82)";
  ctx.font = "10px ui-monospace, monospace";
  ctx.textAlign = "center";
  ctx.fillText(`${Math.round(params.windDir)}°`, compassX, compassY + 39);

  ctx.fillStyle = "rgba(5,18,26,.78)";
  ctx.fillRect(18, height - 48, Math.min(370, width - 36), 29);
  ctx.fillStyle = "rgba(221,239,236,.8)";
  ctx.textAlign = "left";
  ctx.font = "11px ui-monospace, monospace";
  const fieldLabel = mode === "temperature" ? "FIELD · SURFACE TEMPERATURE" : mode === "evaporation" ? "FIELD · EVAPORATION POTENTIAL" : "FIELD · SURFACE WATER";
  ctx.fillText(`${fieldLabel}${realScene ? " · LOCAL GIS PREVIEW" : ""}`, 30, height - 29);
}

function drawChart(canvas: HTMLCanvasElement, history: HistoryPoint[]) {
  const rect = canvas.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const width = Math.max(260, rect.width);
  const height = Math.max(130, rect.height);
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const pad = { l: 30, r: 14, t: 16, b: 21 };
  ctx.strokeStyle = "rgba(183,211,209,.12)";
  ctx.lineWidth = 1;
  for (let i = 0; i < 4; i++) {
    const y = pad.t + (height - pad.t - pad.b) * i / 3;
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(width - pad.r, y); ctx.stroke();
  }
  if (history.length < 2) return;
  const temps = history.flatMap(p => [p.air, p.surface]);
  const min = Math.floor(Math.min(...temps) - 1);
  const max = Math.ceil(Math.max(...temps) + 1);
  const xAt = (i: number) => pad.l + i / Math.max(1, history.length - 1) * (width - pad.l - pad.r);
  const yAt = (v: number) => pad.t + (max - v) / Math.max(1, max - min) * (height - pad.t - pad.b);
  const line = (key: "air" | "surface", color: string) => {
    ctx.beginPath();
    history.forEach((p, i) => i ? ctx.lineTo(xAt(i), yAt(p[key])) : ctx.moveTo(xAt(i), yAt(p[key])));
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke();
  };
  line("surface", "#ef9d69");
  line("air", "#62d0c7");
  ctx.fillStyle = "rgba(198,221,218,.58)";
  ctx.font = "10px ui-monospace, monospace";
  ctx.fillText(`${max}°`, 3, pad.t + 3);
  ctx.fillText(`${min}°`, 3, height - pad.b);
}

function Slider({ id, label, min, max, step, unit, value, onChange }: { id: keyof Params; label: string; min: number; max: number; step: number; unit: string; value: number; onChange: (key: keyof Params, value: number) => void }) {
  const pct = ((value - min) / (max - min)) * 100;
  return (
    <label className="slider-row" htmlFor={id}>
      <span className="slider-label">{label}</span>
      <span className="slider-value">{Number(value.toFixed(step < 0.1 ? 2 : 1))}<small>{unit}</small></span>
      <input id={id} type="range" min={min} max={max} step={step} value={value} onChange={e => onChange(id, Number(e.target.value))} style={{ "--value": `${pct}%` } as React.CSSProperties} />
    </label>
  );
}

export default function Home() {
  const [params, setParams] = useState(DEFAULTS);
  const [metrics, setMetrics] = useState(() => derive(DEFAULTS, 0));
  const [history, setHistory] = useState<HistoryPoint[]>([]);
  const [running, setRunning] = useState(true);
  const [speed, setSpeed] = useState(1);
  const [mode, setMode] = useState<ViewMode>("temperature");
  const [elapsed, setElapsed] = useState(0);
  const [dataOpen, setDataOpen] = useState(false);
  const [realScene, setRealScene] = useState<RealSceneProfile | null>(null);
  const sceneRef = useRef<HTMLCanvasElement>(null);
  const chartRef = useRef<HTMLCanvasElement>(null);
  const stateRef = useRef({ params, metrics, running, speed, mode, elapsed, realScene });

  useEffect(() => { stateRef.current = { params, metrics, running, speed, mode, elapsed, realScene }; }, [params, metrics, running, speed, mode, elapsed, realScene]);

  const updateParam = useCallback((key: keyof Params, value: number) => {
    setParams(current => ({ ...current, [key]: value }));
  }, []);

  const reset = useCallback(() => {
    setParams(DEFAULTS);
    const m = derive(DEFAULTS, 0);
    setMetrics(m);
    setHistory([]);
    setElapsed(0);
    setRunning(true);
  }, []);

  const applyPreset = useCallback((value: string) => {
    const next = PRESETS[value];
    setParams(next);
    setMetrics(derive(next, 0));
    setHistory([]);
    setElapsed(0);
  }, []);

  const applyRealScene = useCallback((profile: RealSceneProfile, density: { building: number; vegetation: number }) => {
    setRealScene(profile);
    setParams(current => ({
      ...current,
      building: profile.loadedRoles.includes("buildings") ? clamp(density.building, 0, 75) : current.building,
      vegetation: profile.loadedRoles.includes("vegetation") ? clamp(density.vegetation, 0, 80) : current.vegetation,
    }));
    setHistory([]);
    setElapsed(0);
    setDataOpen(false);
  }, []);

  useEffect(() => {
    let frame = 0;
    let last = performance.now();
    let accumulator = 0;
    const animate = (now: number) => {
      const delta = Math.min(50, now - last);
      last = now;
      const s = stateRef.current;
      if (s.running) {
        accumulator += delta * s.speed;
        if (accumulator > 95) {
          const steps = Math.floor(accumulator / 95);
          accumulator %= 95;
          setElapsed(t => t + steps * 2);
          setMetrics(current => derive(s.params, s.elapsed + steps, current));
        }
      }
      if (sceneRef.current) drawScene(sceneRef.current, s.params, s.metrics, s.mode, s.elapsed + now * 0.03, s.realScene);
      frame = requestAnimationFrame(animate);
    };
    frame = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(frame);
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => {
      const s = stateRef.current;
      if (!s.running) return;
      setHistory(items => [...items.slice(-89), { ...s.metrics, t: s.elapsed }]);
    }, 450);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (chartRef.current) drawChart(chartRef.current, history);
  }, [history]);

  useEffect(() => {
    const redraw = () => {
      const s = stateRef.current;
      if (sceneRef.current) drawScene(sceneRef.current, s.params, s.metrics, s.mode, s.elapsed, s.realScene);
      if (chartRef.current) drawChart(chartRef.current, history);
    };
    window.addEventListener("resize", redraw);
    return () => window.removeEventListener("resize", redraw);
  }, [history]);

  const clock = useMemo(() => {
    const mins = Math.floor(elapsed / 60);
    return `${String(Math.floor(mins / 60)).padStart(2, "0")}:${String(mins % 60).padStart(2, "0")}:${String(elapsed % 60).padStart(2, "0")}`;
  }, [elapsed]);

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand-lockup">
          <div className="brand-mark" aria-hidden="true"><span /><span /><span /></div>
          <div>
            <p className="eyebrow">URBAN MICROCLIMATE LAB</p>
            <h1>城市微气候动态沙盘</h1>
          </div>
        </div>
        <div className="model-status">
          <span className="pulse" />
          <div><b>交互代理运行中</b><small>{realScene ? "LOCAL GIS GEOMETRY · SURROGATE PHYSICS" : "SYNTHETIC · 非城市预报"}</small></div>
        </div>
        <div className="header-actions">
          <button className={`ghost-btn data-btn ${realScene ? "has-data" : ""}`} onClick={() => setDataOpen(true)}>{realScene ? "更换真实图层" : "导入真实数据"}</button>
          <button className="ghost-btn" onClick={reset}>重置参数</button>
          <button className="primary-btn" onClick={() => setRunning(v => !v)}>{running ? "暂停模拟" : "继续模拟"}</button>
        </div>
      </header>

      <section className="workspace">
        <aside className="controls-panel panel">
          <div className="panel-heading">
            <div><span className="section-index">01</span><h2>影响因素</h2></div>
            <select aria-label="情景预设" onChange={e => applyPreset(e.target.value)} defaultValue="午后街区">
              {Object.keys(PRESETS).map(name => <option key={name}>{name}</option>)}
            </select>
          </div>
          {CONTROL_GROUPS.map(group => (
            <div className="control-group" key={group.title}>
              <h3>{group.title}</h3>
              {group.controls.map(([id, label, min, max, step, unit]) => (
                <Slider key={id} id={id} label={label} min={min} max={max} step={step} unit={unit} value={params[id]} onChange={updateParam} />
              ))}
            </div>
          ))}
          <div className="evidence-note">
            <span>i</span>
            <p>{realScene ? "当前三维几何来自本地导入和 AOI 框选，但温湿与蒸发仍由降阶代理计算。正式 Python 求解需另行提交并生成证据清单。" : "滑块驱动浏览器内确定性降阶代理，用于交互探索。正式 Python 求解需另行提交并生成证据清单。"}</p>
          </div>
        </aside>

        <section className="visual-stage panel">
          <div className="stage-toolbar">
            <div>
              <span className="section-index">02</span>
              <div><h2>实时三维场</h2><p>{realScene ? `${realScene.crs} · AOI ${realScene.aoi.map(value => value.toFixed(4)).join(", ")}` : "规则体素 · 12×12 交互视窗"}</p></div>
            </div>
            <div className="view-tabs" role="group" aria-label="场变量">
              {(["temperature", "evaporation", "water"] as ViewMode[]).map(item => (
                <button key={item} className={mode === item ? "active" : ""} onClick={() => setMode(item)}>
                  {item === "temperature" ? "温度" : item === "evaporation" ? "蒸发" : "积水"}
                </button>
              ))}
            </div>
          </div>
          <div className="canvas-wrap">
            <canvas ref={sceneRef} aria-label="动态城市微气候三维体素场" />
            {realScene && <div className="real-scene-badge"><b>LOCAL GIS</b><span>{realScene.loadedRoles.length}/3 图层 · {realScene.buildingCount} 建筑 · {realScene.vegetationCount} 植被要素</span></div>}
            <div className="sim-clock"><span>SIM TIME</span><b>{clock}</b><i>{speed}×</i></div>
            <div className="legend">
              <span>{mode === "temperature" ? "低温" : mode === "evaporation" ? "低通量" : "干燥"}</span>
              <i className={`gradient ${mode}`} />
              <span>{mode === "temperature" ? "高温" : mode === "evaporation" ? "高通量" : "积水"}</span>
            </div>
          </div>
          <div className="playback">
            <button className="round-btn" onClick={() => setRunning(v => !v)} aria-label={running ? "暂停" : "播放"}>{running ? "Ⅱ" : "▶"}</button>
            <div className="timeline"><span style={{ width: `${(elapsed % 600) / 6}%` }} /></div>
            <div className="speed-switch" role="group" aria-label="播放速度">
              {[0.5, 1, 2, 4].map(v => <button key={v} className={speed === v ? "active" : ""} onClick={() => setSpeed(v)}>{v}×</button>)}
            </div>
          </div>
        </section>

        <aside className="insights-panel">
          <section className="metrics-grid">
            <article className="metric-card hot"><span>空气温度</span><strong>{metrics.air.toFixed(1)}<small>°C</small></strong><em>{metrics.air > params.airTemp ? "↑" : "↓"} {(Math.abs(metrics.air - params.airTemp)).toFixed(1)}°</em></article>
            <article className="metric-card surface"><span>地表温度</span><strong>{metrics.surface.toFixed(1)}<small>°C</small></strong><em>净辐射响应</em></article>
            <article className="metric-card evap"><span>蒸发通量</span><strong>{metrics.evap.toFixed(3)}<small>kg/m²·h</small></strong><em>{params.surfaceWater > 1 ? "水分充足" : "水分受限"}</em></article>
            <article className="metric-card water"><span>地表积水</span><strong>{metrics.water.toFixed(2)}<small>kg/m²</small></strong><em>径流 {metrics.runoff.toFixed(2)}</em></article>
          </section>

          <section className="chart-card panel">
            <div className="panel-heading compact"><div><span className="section-index">03</span><h2>温度响应</h2></div><span className="live-label"><i /> LIVE</span></div>
            <div className="chart-legend"><span className="air-line">空气温度</span><span className="surface-line">地表温度</span></div>
            <canvas ref={chartRef} aria-label="空气温度与地表温度实时曲线" />
          </section>

          <section className="process-card panel">
            <div className="panel-heading compact"><div><span className="section-index">04</span><h2>耦合过程</h2></div></div>
            <div className="process-list">
              <div><i className="process-icon rain-icon">↘</i><span><b>降雨输入</b><small>{params.rain.toFixed(1)} mm/h</small></span><em>{params.rain > 10 ? "强" : params.rain > 0 ? "开启" : "关闭"}</em></div>
              <div><i className="process-icon heat-icon">☼</i><span><b>净辐射</b><small>{Math.round(params.solar * (1 - params.cloud / 132))} W/m²</small></span><em>{params.cloud > 70 ? "云层削弱" : "有效"}</em></div>
              <div><i className="process-icon wind-icon">→</i><span><b>风输运</b><small>{params.wind.toFixed(1)} m/s · {Math.round(params.windDir)}°</small></span><em>{params.wind > 4 ? "较强" : "平稳"}</em></div>
              <div><i className="process-icon evap-icon">↑</i><span><b>蒸发冷却</b><small>{(metrics.evap * 2.45).toFixed(2)} kW/m²*</small></span><em>{metrics.evap > .12 ? "活跃" : "受限"}</em></div>
            </div>
            <p className="footnote">* 交互代理的相对指标，不作为完整能量闭合结论。</p>
          </section>
        </aside>
      </section>

      <footer className="statusbar">
        <span><i className="ok-dot" />渲染帧实时更新</span>
        <span>模型版本 <b>WEB-SURROGATE 0.1</b></span>
        <span>空间模式 <b>{realScene ? "LOCAL GIS PREVIEW" : "SYNTHETIC VOXEL"}</b></span>
        <span className="status-warning">工程演示 ≠ 科学验证</span>
      </footer>
      <DataWorkbench open={dataOpen} onClose={() => setDataOpen(false)} onApply={applyRealScene} />
    </main>
  );
}

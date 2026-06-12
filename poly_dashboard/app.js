const $ = (id) => document.getElementById(id);
let config = null;
let lastSignal = null;
let lastChart = null;
let lastHistoryKey = '';

function fmt(n, digits = 2) { if (n === null || n === undefined || Number.isNaN(Number(n))) return '--'; return Number(n).toLocaleString('en-US', { maximumFractionDigits: digits, minimumFractionDigits: digits }); }
function fmt0(n) { return fmt(n, 0); }
function signed(n, digits = 2) { if (n === null || n === undefined) return '--'; const v = Number(n); return `${v >= 0 ? '+' : ''}${fmt(v, digits)}`; }
function clsByDirection(direction) { return direction === '上涨' ? 'up' : direction === '下跌' ? 'down' : 'neutral'; }
function timeLabel(ms) { return new Date(ms).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }); }

async function loadConfig() {
  const res = await fetch('/api/config', { cache: 'no-store' });
  config = await res.json();
  for (const id of ['openPolyTop', 'openPoly']) $(id).href = config.poly_url;
  $('dataSource').textContent = config.data_source;
}

function renderError(err) {
  $('statusPill').textContent = '错误';
  $('signalCard').className = 'signal card neutral';
  $('direction').textContent = '数据异常';
  $('action').textContent = err.message || String(err);
}

function renderHistory(items = []) {
  const key = JSON.stringify(items.slice(0, 30));
  if (key === lastHistoryKey) return;
  lastHistoryKey = key;
  const list = $('historyList');
  const empty = $('historyEmpty');
  list.innerHTML = '';
  if (!items.length) {
    empty.style.display = 'block';
    return;
  }
  empty.style.display = 'none';
  items.slice(0, 30).forEach((item, idx) => {
    const row = document.createElement('div');
    row.className = `history-row ${item.hit ? 'hit' : 'miss'}`;
    row.innerHTML = `
      <div class="history-main">
        <span class="history-idx">#${idx + 1}</span>
        <span class="history-time">${item.window_label}</span>
        <span class="history-badge ${item.predicted === '上涨' ? 'up' : 'down'}">预测 ${item.predicted}</span>
        <span class="history-badge ghost ${item.actual === '上涨' ? 'up' : 'down'}">实际 ${item.actual}</span>
        <span class="history-badge ${item.hit ? 'hit' : 'miss'}">${item.hit ? '命中' : '未中'}</span>
      </div>
      <div class="history-sub">
        <span>开 ${fmt(item.open)}</span>
        <span>收 ${fmt(item.close)}</span>
        <span>${signed(item.diff)} / ${signed(item.diff_bp)}bp</span>
        <span>评分 ${item.score >= 0 ? '+' : ''}${item.score}</span>
        <span>${item.confidence}</span>
      </div>
    `;
    list.appendChild(row);
  });
}

function renderSignal(data) {
  if (!data.ok) return renderError(data);
  lastSignal = data;
  const w = data.window, ind = data.indicators, flow = data.flow, lv = data.levels;
  $('signalCard').className = `signal card ${clsByDirection(data.direction)}`;
  $('statusPill').textContent = '结论已锁定';
  $('updatedAt').textContent = data.now;
  $('direction').textContent = data.direction;
  $('action').textContent = `下单建议：${data.action}`;
  $('score').textContent = signed(data.score, 0);
  $('liveScore').textContent = signed(data.live_score, 0);
  $('confidence').textContent = data.confidence;
  $('lockNote').textContent = `本窗口结论锁定于：${data.decision_locked_at || '--'}；窗口内只更新行情，不改变结论。`;

  $('windowLabel').textContent = w.label;
  $('openPrice').textContent = fmt(w.open);
  $('currentPrice').textContent = fmt(data.price);
  $('diff').textContent = `${signed(w.diff)} / ${signed(w.diff_bp)}bp`;
  $('diff').className = w.diff >= 0 ? 'pos' : 'neg';
  $('remain').textContent = `${Math.max(0, Math.round(w.remain_sec))}s`;
  const elapsed = Number(w.elapsed_sec || 0), remain = Number(w.remain_sec || 0);
  $('progressBar').style.width = `${Math.max(0, Math.min(100, elapsed / Math.max(1, elapsed + remain) * 100))}%`;

  $('chartCurrent').textContent = `$${fmt(data.price)}`;
  $('chartTarget').textContent = `$${fmt(w.open)}`;
  $('endedBtn').textContent = `Ended: ${w.display_ended || '--'}`;
  $('slotA').textContent = w.display_start || '--';
  $('slotB').textContent = w.display_end || '--';
  $('slotC').textContent = `${Math.max(0, Math.round(w.remain_sec))}s`;
  $('moreStart').textContent = w.display_start || '--';
  $('moreEnd').textContent = w.display_end || '--';
  $('moreLockedAt').textContent = data.decision_locked_at || '--';
  $('moreSource').textContent = data.data_sources?.chart || 'Binance';

  $('resistance').textContent = fmt(lv.resistance);
  $('support').textContent = fmt(lv.support);
  $('anchor').textContent = fmt(lv.open_anchor);

  const buy60 = Number(flow.buy_60 || 0), sell60 = Number(flow.sell_60 || 0);
  const buy180 = Number(flow.buy_180 || 0), sell180 = Number(flow.sell_180 || 0);
  const imb60 = (buy60 + sell60) ? (buy60 - sell60) / (buy60 + sell60) * 100 : 0;
  const imb180 = (buy180 + sell180) ? (buy180 - sell180) / (buy180 + sell180) * 100 : 0;
  $('indicators').textContent = [
    `1m: EMA9 ${fmt(ind.ema_1m_9)} / EMA21 ${fmt(ind.ema_1m_21)} | RSI ${fmt(ind.rsi_1m,1)} | MACD Hist ${fmt(ind.macd_hist_1m,2)}`,
    `5m: EMA9 ${fmt(ind.ema_5m_9)} / EMA21 ${fmt(ind.ema_5m_21)} / EMA50 ${fmt(ind.ema_5m_50)} | RSI ${fmt(ind.rsi_5m,1)} | MACD Hist ${fmt(ind.macd_hist_5m,2)}`,
    `60s主动成交: 买 ${fmt0(buy60)} / 卖 ${fmt0(sell60)} | imbalance ${signed(imb60,1)}% | trades ${flow.trades_60}`,
    `180s主动成交: 买 ${fmt0(buy180)} / 卖 ${fmt0(sell180)} | imbalance ${signed(imb180,1)}% | trades ${flow.trades_180}`,
    `本轮VWAP: ${fmt(flow.vwap_window)} | 10bp买盘 ${fmt0(flow.bid_notional_10bp)} / 卖盘 ${fmt0(flow.ask_notional_10bp)}`,
  ].join('\n');

  const logic = $('logicRules');
  if (!logic.dataset.loaded) {
    logic.innerHTML = '';
    (data.logic_rules || []).forEach((text) => { const li = document.createElement('li'); li.textContent = text; logic.appendChild(li); });
    logic.dataset.loaded = '1';
  }

  const list = $('reasons');
  list.innerHTML = '';
  data.reasons.slice(0, 8).forEach((r) => {
    const li = document.createElement('li');
    li.className = r.side || 'neutral';
    const label = r.side === 'bull' ? '多' : r.side === 'bear' ? '空' : '中性';
    li.textContent = `${r.points >= 0 ? '+' : ''}${r.points} ${label}：${r.text}`;
    list.appendChild(li);
  });

  renderHistory(data.history || []);
}

function drawChart(chart) {
  lastChart = chart;
  const canvas = $('priceChart');
  const wrap = canvas.parentElement;
  const dpr = window.devicePixelRatio || 1;
  const w = wrap.clientWidth, h = wrap.clientHeight;
  canvas.width = Math.floor(w * dpr); canvas.height = Math.floor(h * dpr);
  const ctx = canvas.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const pts = (chart.points || []).filter(p => Number.isFinite(p.p));
  if (pts.length < 2) { $('chartLoading').style.display = 'grid'; return; }
  $('chartLoading').style.display = 'none';
  const pad = { l: 44, r: 72, t: 20, b: 42 };
  const prices = pts.map(p => p.p).concat([chart.target, chart.current]);
  let min = Math.min(...prices), max = Math.max(...prices);
  const span = Math.max(1, max - min); min -= span * .18; max += span * .18;
  const tmin = pts[0].t, tmax = pts[pts.length - 1].t;
  const x = t => pad.l + (t - tmin) / Math.max(1, tmax - tmin) * (w - pad.l - pad.r);
  const y = p => pad.t + (max - p) / Math.max(1, max - min) * (h - pad.t - pad.b);
  ctx.fillStyle = '#0b1017'; ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = 'rgba(255,255,255,.055)'; ctx.lineWidth = 1;
  ctx.fillStyle = '#7f8da3'; ctx.font = '12px ui-monospace, monospace';
  for (let i = 0; i < 5; i++) {
    const py = pad.t + i * (h - pad.t - pad.b) / 4;
    ctx.beginPath(); ctx.moveTo(pad.l, py); ctx.lineTo(w - pad.r, py); ctx.stroke();
    const val = max - i * (max - min) / 4; ctx.fillText(`$${fmt(val, 0)}`, w - pad.r + 8, py + 4);
  }
  const targetY = y(chart.target);
  ctx.setLineDash([5, 5]); ctx.strokeStyle = 'rgba(230,230,230,.35)'; ctx.beginPath(); ctx.moveTo(pad.l, targetY); ctx.lineTo(w - pad.r, targetY); ctx.stroke(); ctx.setLineDash([]);
  const grad = ctx.createLinearGradient(0, pad.t, 0, h - pad.b); grad.addColorStop(0, 'rgba(213,137,37,.25)'); grad.addColorStop(1, 'rgba(213,137,37,0)');
  ctx.beginPath(); pts.forEach((p, i) => { if (i === 0) ctx.moveTo(x(p.t), y(p.p)); else ctx.lineTo(x(p.t), y(p.p)); }); ctx.lineTo(x(pts[pts.length - 1].t), h - pad.b); ctx.lineTo(x(pts[0].t), h - pad.b); ctx.closePath(); ctx.fillStyle = grad; ctx.fill();
  ctx.beginPath(); pts.forEach((p, i) => { if (i === 0) ctx.moveTo(x(p.t), y(p.p)); else ctx.lineTo(x(p.t), y(p.p)); }); ctx.strokeStyle = '#d58925'; ctx.lineWidth = 3; ctx.lineJoin = 'round'; ctx.lineCap = 'round'; ctx.stroke();
  const last = pts[pts.length - 1]; ctx.fillStyle = '#f5a63a'; ctx.beginPath(); ctx.arc(x(last.t), y(last.p), 4, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = 'rgba(117,139,165,.9)'; ctx.fillRect(w - pad.r + 4, targetY - 11, 60, 22); ctx.fillStyle = 'white'; ctx.font = '11px ui-sans-serif, system-ui'; ctx.fillText('Anchor', w - pad.r + 14, targetY + 4);
  ctx.fillStyle = '#69788d'; ctx.font = '12px ui-monospace, monospace';
  for (let i = 0; i < 4; i++) { const tx = tmin + i * (tmax - tmin) / 3; ctx.fillText(timeLabel(tx).replace(/:\d{2}$/, ''), x(tx) - 26, h - 16); }
}

function toggleMore() {
  const panel = $('morePanel');
  const btn = $('moreBtn');
  const hidden = panel.hasAttribute('hidden');
  if (hidden) {
    panel.removeAttribute('hidden');
    btn.textContent = 'More⌃';
  } else {
    panel.setAttribute('hidden', '');
    btn.textContent = 'More⌄';
  }
}

async function refreshSignal() {
  try {
    const res = await fetch('/api/signal', { cache: 'no-store' });
    renderSignal(await res.json());
  } catch (e) { renderError(e); }
}

async function refreshChart() {
  try {
    const res = await fetch('/api/chart', { cache: 'no-store' });
    const data = await res.json();
    if (data.ok) drawChart(data);
  } catch (e) { console.warn(e); }
}

window.addEventListener('resize', () => { if (lastChart) drawChart(lastChart); });
$('moreBtn')?.addEventListener('click', toggleMore);
(async function init() {
  await loadConfig();
  await refreshSignal();
  await refreshChart();
  setInterval(refreshSignal, 3000);
  setInterval(refreshChart, 3000);
})();

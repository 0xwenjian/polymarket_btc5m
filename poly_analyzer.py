#!/usr/bin/env python3
"""Poly BTC 5-minute up/down analyzer.

Returns a structured signal for whether the CURRENT 5m window is likely to
settle above or below its own opening price. Uses Binance BTCUSDT market data;
Chainlink stream page is exposed in the dashboard as reference because the web
page rate-limits/headless requests and does not provide a stable public API here.
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Tuple

BASE = "https://api.binance.com"
SYMBOL = "BTCUSDT"
TZ = dt.timezone(dt.timedelta(hours=8))
CACHE_FILE = Path(__file__).resolve().parent / "poly_signal_cache.json"
MAX_HISTORY = 30

LOGIC_RULES = [
    "目标：判断当前5分钟窗口收盘价是否高于本窗口开盘价，而不是判断泛趋势。",
    "窗口锚点：现价明显高于开盘加多分，明显低于开盘加空分；距离太近则降级为低置信。",
    "1m执行：现价相对1m EMA9/21、最近1m收盘重心、1m MACD柱连续变化决定短线触发方向。",
    "订单流：近60秒权重高于近180秒；主动买入/卖出失衡超过18%才计分。",
    "VWAP/盘口：现价高/低于本轮成交VWAP计1分；10bp内盘口金额只做低权重确认。",
    "5m背景：只作为1分级别的背景过滤，不允许压死当前窗口反抽/回落。",
    "锁定规则：每个5分钟窗口第一次生成结论后锁定，窗口结束前网页只更新价格/图表，不改结论。",
]


def _load_cache() -> Dict[str, Any]:
    try:
        return json.loads(CACHE_FILE.read_text())
    except Exception:
        return {}



def _save_cache(data: Dict[str, Any]) -> None:
    try:
        CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False))
    except Exception:
        pass



def _fmt_ts(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, TZ).strftime("%Y-%m-%d %H:%M:%S CST (+0800)")



def _archive_closed_window(cache: Dict[str, Any], prev5: List[Any], current_window_open_time: int) -> Dict[str, Any]:
    decision = cache.get("decision") if isinstance(cache, dict) else None
    history = cache.get("history") if isinstance(cache.get("history"), list) else []
    archived = cache.get("archived_windows") if isinstance(cache.get("archived_windows"), list) else []
    if not decision:
        cache["history"] = history[-MAX_HISTORY:]
        cache["archived_windows"] = archived[-200:]
        return cache

    prev_open_time = int(prev5[0])
    if int(decision.get("window_open_time", -1)) != prev_open_time:
        cache["history"] = history[-MAX_HISTORY:]
        cache["archived_windows"] = archived[-200:]
        return cache
    if prev_open_time == current_window_open_time:
        cache["history"] = history[-MAX_HISTORY:]
        cache["archived_windows"] = archived[-200:]
        return cache
    if prev_open_time in archived:
        cache["history"] = history[-MAX_HISTORY:]
        cache["archived_windows"] = archived[-200:]
        return cache

    open_price = float(prev5[1])
    close_price = float(prev5[4])
    actual = "上涨" if close_price >= open_price else "下跌"
    predicted = decision.get("direction", "--")
    history.insert(0, {
        "window_open_time": prev_open_time,
        "window_label": f"{dt.datetime.fromtimestamp(prev_open_time / 1000, TZ).strftime('%m-%d %H:%M')}",
        "start": dt.datetime.fromtimestamp(prev_open_time / 1000, TZ).strftime("%H:%M"),
        "end": dt.datetime.fromtimestamp(int(prev5[6]) / 1000, TZ).strftime("%H:%M"),
        "open": open_price,
        "close": close_price,
        "diff": close_price - open_price,
        "diff_bp": (close_price - open_price) / open_price * 10000 if open_price else 0.0,
        "predicted": predicted,
        "actual": actual,
        "hit": predicted == actual,
        "score": int(decision.get("score", 0)),
        "confidence": decision.get("confidence", "--"),
        "locked_at": decision.get("locked_at"),
        "closed_at": _fmt_ts(int(prev5[6])),
    })
    archived.append(prev_open_time)
    cache["history"] = history[:MAX_HISTORY]
    cache["archived_windows"] = archived[-200:]
    return cache



def get_history(limit: int = MAX_HISTORY) -> List[Dict[str, Any]]:
    cache = _load_cache()
    history = cache.get("history") if isinstance(cache.get("history"), list) else []
    return history[:limit]



def get_json(path: str, params: Dict[str, Any] | None = None, timeout: int = 8) -> Any:
    if params:
        path += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())



def ema(values: List[float], period: int) -> List[float]:
    k = 2 / (period + 1)
    prev = values[0]
    out = []
    for v in values:
        prev = v * k + prev * (1 - k)
        out.append(prev)
    return out



def rsi(values: List[float], period: int = 14) -> float:
    gains, losses = [], []
    for i in range(1, len(values)):
        d = values[i] - values[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    if len(gains) < period:
        return 50.0
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - 100 / (1 + rs)



def macd_hist_series(values: List[float]) -> List[float]:
    e12 = ema(values, 12)
    e26 = ema(values, 26)
    line = [a - b for a, b in zip(e12, e26)]
    signal = ema(line, 9)
    return [a - b for a, b in zip(line, signal)]



def agg_flow(start_ms: int, end_ms: int) -> Tuple[float, float, float | None, int]:
    trades = get_json(
        "/api/v3/aggTrades",
        {"symbol": SYMBOL, "startTime": int(start_ms), "endTime": int(end_ms), "limit": 1000},
    )
    buy = sell = 0.0
    vwap_num = qty_sum = 0.0
    for t in trades:
        price = float(t["p"])
        qty = float(t["q"])
        notional = price * qty
        if t.get("m"):
            sell += notional
        else:
            buy += notional
        vwap_num += notional
        qty_sum += qty
    return buy, sell, (vwap_num / qty_sum if qty_sum else None), len(trades)



def depth_notional(mid: float) -> Tuple[float, float]:
    depth = get_json("/api/v3/depth", {"symbol": SYMBOL, "limit": 100})
    band = mid * 0.001
    bid_notional = sum(float(p) * float(q) for p, q in depth["bids"] if mid - float(p) <= band)
    ask_notional = sum(float(p) * float(q) for p, q in depth["asks"] if float(p) - mid <= band)
    return bid_notional, ask_notional



def _add(score: int, reasons: List[Dict[str, Any]], side: str, points: int, text: str) -> int:
    signed = points if side == "bull" else -points
    reasons.append({"side": side, "points": signed, "text": text})
    return score + signed



def analyze() -> Dict[str, Any]:
    now = dt.datetime.now(TZ)
    now_ms = int(now.timestamp() * 1000)

    kl1 = get_json("/api/v3/klines", {"symbol": SYMBOL, "interval": "1m", "limit": 180})
    kl5 = get_json("/api/v3/klines", {"symbol": SYMBOL, "interval": "5m", "limit": 160})
    ticker = get_json("/api/v3/ticker/price", {"symbol": SYMBOL})

    price = float(ticker["price"])
    current5 = kl5[-1]
    prev5 = kl5[-2]
    win_open_time = int(current5[0])
    win_close_time = int(current5[6])
    win_open = float(current5[1])
    elapsed = max(0.0, (now_ms - win_open_time) / 1000)
    remain = max(0.0, (win_close_time - now_ms) / 1000)
    diff = price - win_open
    diff_bp = diff / win_open * 10000

    closed5_closes = [float(k[4]) for k in kl5[:-1]]
    c1 = [float(k[4]) for k in kl1]
    e1_9, e1_21 = ema(c1, 9)[-1], ema(c1, 21)[-1]
    e5_9, e5_21, e5_50 = ema(closed5_closes, 9)[-1], ema(closed5_closes, 21)[-1], ema(closed5_closes, 50)[-1]
    r1, r5 = rsi(c1), rsi(closed5_closes)
    h1 = macd_hist_series(c1)
    h5 = macd_hist_series(closed5_closes)

    buy60, sell60, vwap60, n60 = agg_flow(now_ms - 60_000, now_ms)
    buy180, sell180, vwap180, n180 = agg_flow(now_ms - 180_000, now_ms)
    buy_win, sell_win, vwap_win, nwin = agg_flow(win_open_time, now_ms)
    bid_notional, ask_notional = depth_notional(price)

    score = 0
    reasons: List[Dict[str, Any]] = []

    abs_bp = abs(diff_bp)
    if abs_bp >= 4:
        pts = 3 if elapsed >= 90 else 2
        score = _add(score, reasons, "bull" if diff > 0 else "bear", pts, f"现价距本轮开盘 {diff:+.2f} USDT（{diff_bp:+.2f}bp）")
    elif abs_bp >= 1.5:
        score = _add(score, reasons, "bull" if diff > 0 else "bear", 1, f"现价小幅{'高于' if diff > 0 else '低于'}本轮开盘 {abs(diff):.2f}")
    else:
        reasons.append({"side": "neutral", "points": 0, "text": f"现价贴近本轮开盘（{diff:+.2f}，{diff_bp:+.2f}bp）"})

    last3 = c1[-3:]
    last5 = c1[-5:]
    if price > e1_9 > e1_21:
        score = _add(score, reasons, "bull", 2, f"现价站上1m EMA9/21（{e1_9:.2f}/{e1_21:.2f}）")
    elif price < e1_9 < e1_21:
        score = _add(score, reasons, "bear", 2, f"现价跌破1m EMA9/21（{e1_9:.2f}/{e1_21:.2f}）")
    elif price > e1_9:
        score = _add(score, reasons, "bull", 1, f"现价在1m EMA9上方（{e1_9:.2f}）")
    elif price < e1_9:
        score = _add(score, reasons, "bear", 1, f"现价在1m EMA9下方（{e1_9:.2f}）")

    if last3[-1] > last3[0] and last5[-1] > min(last5[:-1]):
        score = _add(score, reasons, "bull", 1, "最近1m收盘重心上移")
    elif last3[-1] < last3[0] and last5[-1] < max(last5[:-1]):
        score = _add(score, reasons, "bear", 1, "最近1m收盘重心下移")

    if h1[-1] > h1[-2] > h1[-3]:
        score = _add(score, reasons, "bull", 1, f"1m MACD柱连续改善（{h1[-3]:.2f}->{h1[-1]:.2f}）")
    elif h1[-1] < h1[-2] < h1[-3]:
        score = _add(score, reasons, "bear", 1, f"1m MACD柱连续走弱（{h1[-3]:.2f}->{h1[-1]:.2f}）")

    def flow_vote(label: str, buy: float, sell: float, pts: int) -> None:
        nonlocal score
        total = buy + sell
        if total <= 0:
            return
        imb = (buy - sell) / total
        if imb > 0.18:
            score = _add(score, reasons, "bull", pts, f"{label}主动买入占优（买{buy:.0f}/卖{sell:.0f}，imb {imb:+.0%}）")
        elif imb < -0.18:
            score = _add(score, reasons, "bear", pts, f"{label}主动卖出占优（买{buy:.0f}/卖{sell:.0f}，imb {imb:+.0%}）")
        else:
            reasons.append({"side": "neutral", "points": 0, "text": f"{label}主动成交接近平衡（买{buy:.0f}/卖{sell:.0f}）"})

    flow_vote("近60秒", buy60, sell60, 2)
    flow_vote("近180秒", buy180, sell180, 1)

    if vwap_win:
        score = _add(score, reasons, "bull" if price > vwap_win else "bear", 1, f"现价{'高于' if price > vwap_win else '低于'}本轮成交VWAP {vwap_win:.2f}")

    if bid_notional > ask_notional * 1.35:
        score = _add(score, reasons, "bull", 1, f"10bp内买盘挂单金额强于卖盘（{bid_notional:.0f}/{ask_notional:.0f}）")
    elif ask_notional > bid_notional * 1.35:
        score = _add(score, reasons, "bear", 1, f"10bp内卖盘挂单金额强于买盘（{bid_notional:.0f}/{ask_notional:.0f}）")

    po, ph, pl, pc = map(float, [prev5[1], prev5[2], prev5[3], prev5[4]])
    rng = max(ph - pl, 1e-9)
    close_pos = (pc - pl) / rng
    if pc > po and close_pos > 0.62:
        score = _add(score, reasons, "bull", 1, "上一根5m阳线且收在区间上半部")
    elif pc < po and close_pos < 0.38:
        score = _add(score, reasons, "bear", 1, "上一根5m阴线且收在区间下半部")

    if e5_9 > e5_21 and h5[-1] > 0 and r5 > 50:
        score = _add(score, reasons, "bull", 1, f"5m背景偏多（RSI {r5:.1f}）")
    elif e5_9 < e5_21 and h5[-1] < 0 and r5 < 45:
        score = _add(score, reasons, "bear", 1, f"5m背景偏空（RSI {r5:.1f}）")

    direction = "上涨" if score >= 0 else "下跌"
    abs_score = abs(score)
    if abs_score >= 6 and abs_bp >= 2.5:
        confidence = "高"
        action = "可下"
    elif abs_score >= 3:
        confidence = "中"
        action = "小仓/谨慎"
    else:
        confidence = "低"
        action = "不下/等下一轮"

    if abs_bp < 1.2 or elapsed < 20:
        if confidence == "中":
            confidence = "低"
        action = "不下/等确认" if action != "可下" else "小仓/谨慎"

    live_score = score
    live_decision = {
        "window_open_time": win_open_time,
        "direction": direction,
        "action": action,
        "confidence": confidence,
        "score": score,
        "reasons": reasons,
        "locked_at": now.strftime("%Y-%m-%d %H:%M:%S CST (+0800)"),
    }

    cache = _load_cache()
    cache = _archive_closed_window(cache, prev5, win_open_time)
    cached = cache.get("decision") if isinstance(cache, dict) else None
    if not cached or cached.get("window_open_time") != win_open_time:
        cached = live_decision
        cache["decision"] = cached
        _save_cache(cache)

    direction = cached["direction"]
    action = cached["action"]
    confidence = cached["confidence"]
    score = int(cached["score"])
    locked_reasons = cached.get("reasons", reasons)

    resistance = max(float(k[2]) for k in kl1[-8:] + [current5])
    support = min(float(k[3]) for k in kl1[-8:] + [current5])

    win_open_dt = dt.datetime.fromtimestamp(win_open_time / 1000, TZ)
    win_close_dt = dt.datetime.fromtimestamp(win_close_time / 1000, TZ)
    return {
        "ok": True,
        "symbol": SYMBOL,
        "now": now.strftime("%Y-%m-%d %H:%M:%S CST (+0800)"),
        "timestamp_ms": now_ms,
        "direction": direction,
        "action": action,
        "confidence": confidence,
        "score": score,
        "live_score": live_score,
        "decision_locked": True,
        "decision_locked_at": cached.get("locked_at"),
        "price": price,
        "window": {
            "label": f"{win_open_dt.strftime('%H:%M:%S')}-{win_close_dt.strftime('%H:%M:%S')}",
            "open_time": win_open_dt.isoformat(),
            "close_time": win_close_dt.isoformat(),
            "open": win_open,
            "display_ended": win_open_dt.strftime("%H:%M"),
            "display_start": win_open_dt.strftime("%H:%M:%S"),
            "display_end": win_close_dt.strftime("%H:%M"),
            "elapsed_sec": elapsed,
            "remain_sec": remain,
            "diff": diff,
            "diff_bp": diff_bp,
        },
        "previous_5m": {"open": po, "high": ph, "low": pl, "close": pc},
        "indicators": {
            "ema_1m_9": e1_9,
            "ema_1m_21": e1_21,
            "rsi_1m": r1,
            "macd_hist_1m": h1[-1],
            "ema_5m_9": e5_9,
            "ema_5m_21": e5_21,
            "ema_5m_50": e5_50,
            "rsi_5m": r5,
            "macd_hist_5m": h5[-1],
        },
        "flow": {
            "buy_60": buy60,
            "sell_60": sell60,
            "vwap_60": vwap60,
            "trades_60": n60,
            "buy_180": buy180,
            "sell_180": sell180,
            "vwap_180": vwap180,
            "trades_180": n180,
            "buy_window": buy_win,
            "sell_window": sell_win,
            "vwap_window": vwap_win,
            "trades_window": nwin,
            "bid_notional_10bp": bid_notional,
            "ask_notional_10bp": ask_notional,
        },
        "levels": {"resistance": resistance, "support": support, "open_anchor": win_open},
        "reasons": locked_reasons,
        "live_reasons": reasons,
        "logic_rules": LOGIC_RULES,
        "history": get_history(),
        "data_sources": {
            "primary_price": "Binance Spot BTCUSDT ticker/klines/aggTrades/depth",
            "chart": "Binance aggTrades + 1m klines reconstructed locally",
            "oracle_status": "Chainlink Data Streams public webpage returns Vercel 429/security checkpoint in this environment; no stable public stream API configured",
        },
        "links": {
            "polymarket": "https://polymarket.com/zh/event/btc-updown-5m-1781248800",
            "chainlink": "https://data.chain.link/streams/btc-usd-cexprice-streams",
            "binance_api": "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT",
        },
    }



def format_text(data: Dict[str, Any]) -> str:
    w = data["window"]
    p5 = data["previous_5m"]
    ind = data["indicators"]
    flow = data["flow"]
    levels = data["levels"]
    reasons = " | ".join(
        (f"{r['points']:+d} {'多' if r['side']=='bull' else '空' if r['side']=='bear' else '中性'}：{r['text']}")
        for r in data["reasons"][:5]
    )
    lines = [
        f"结论：{data['direction']}",
        f"下单建议：{data['action']}；置信度：{data['confidence']}；评分：{data['score']:+d}",
        f"当前北京时间：{data['now']}",
        f"Poly窗口：{w['label']}；开盘 {w['open']:.2f}；现价 {data['price']:.2f}；差值 {w['diff']:+.2f}（{w['diff_bp']:+.2f}bp）；剩余 {w['remain_sec']:.0f}s",
        f"上一根5m：开 {p5['open']:.2f} / 高 {p5['high']:.2f} / 低 {p5['low']:.2f} / 收 {p5['close']:.2f}",
        f"1m执行：EMA9 {ind['ema_1m_9']:.2f} / EMA21 {ind['ema_1m_21']:.2f}；RSI {ind['rsi_1m']:.1f}；MACD Hist {ind['macd_hist_1m']:.2f}",
        f"5m背景：EMA9 {ind['ema_5m_9']:.2f} / EMA21 {ind['ema_5m_21']:.2f} / EMA50 {ind['ema_5m_50']:.2f}；RSI {ind['rsi_5m']:.1f}；MACD Hist {ind['macd_hist_5m']:.2f}",
        f"订单流：60s 买{flow['buy_60']:.0f}/卖{flow['sell_60']:.0f}；180s 买{flow['buy_180']:.0f}/卖{flow['sell_180']:.0f}；本轮VWAP {(flow['vwap_window'] or 0):.2f}；成交样本 {flow['trades_60']}/{flow['trades_180']}/{flow['trades_window']}",
        f"关键位：压力 {levels['resistance']:.2f}；支撑 {levels['support']:.2f}；开盘锚点 {levels['open_anchor']:.2f}",
        "主要依据：" + reasons,
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(format_text(analyze()))

#!/usr/bin/env python3
"""Local dashboard for BTC Poly 5m manual trading assistance."""
from __future__ import annotations

import datetime as dt
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
SCRIPT_DIR = ROOT.parent
sys.path.insert(0, str(SCRIPT_DIR))

from poly_analyzer import SYMBOL, TZ, analyze, get_history, get_json  # noqa: E402

POLY_URL = "https://polymarket.com/zh/event/btc-updown-5m-1781248800"


def chart_data():
    now = dt.datetime.now(TZ)
    now_ms = int(now.timestamp() * 1000)
    start_ms = now_ms - 10 * 60_000
    kl1 = get_json("/api/v3/klines", {"symbol": SYMBOL, "interval": "1m", "limit": 15})
    trades = get_json(
        "/api/v3/aggTrades",
        {"symbol": SYMBOL, "startTime": start_ms, "endTime": now_ms, "limit": 1000},
    )
    points = []
    for k in kl1:
        ts = int(k[6])
        if ts >= start_ms:
            points.append({"t": ts, "p": float(k[4]), "kind": "1m"})
    buckets = {}
    for t in trades:
        ts = int(t["T"])
        if ts < start_ms:
            continue
        bucket = ts // 5000 * 5000
        buckets[bucket] = float(t["p"])
    points.extend({"t": ts, "p": price, "kind": "trade"} for ts, price in buckets.items())
    points.sort(key=lambda x: x["t"])
    signal = analyze()
    return {
        "ok": True,
        "now": now.strftime("%Y-%m-%d %H:%M:%S CST (+0800)"),
        "points": points[-180:],
        "target": signal["window"]["open"],
        "current": signal["price"],
        "window": signal["window"],
        "direction": signal["direction"],
        "source": "Binance BTCUSDT 1m klines + aggTrades; local reconstruction of Poly-style price line",
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "PolyDashboard/0.3"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, status: int, body: bytes, content_type: str, cache: bool = False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        if not cache:
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._file(ROOT / "index.html", "text/html; charset=utf-8")
        if path == "/style.css":
            return self._file(ROOT / "style.css", "text/css; charset=utf-8", cache=True)
        if path == "/app.js":
            return self._file(ROOT / "app.js", "application/javascript; charset=utf-8", cache=True)
        if path == "/api/config":
            return self._json(200, {
                "poly_url": POLY_URL,
                "data_source": "Binance Spot BTCUSDT: ticker, 1m/5m klines, aggTrades, depth",
                "oracle_status": "Chainlink Data Streams page is protected by Vercel security/429 from this runtime; no stable public stream endpoint configured. Hidden from UI to avoid noise.",
            })
        if path == "/api/signal":
            try:
                return self._json(200, analyze())
            except Exception as e:
                return self._json(500, {"ok": False, "error": type(e).__name__, "message": str(e)})
        if path == "/api/chart":
            try:
                return self._json(200, chart_data())
            except Exception as e:
                return self._json(500, {"ok": False, "error": type(e).__name__, "message": str(e)})
        if path == "/api/history":
            try:
                return self._json(200, {"ok": True, "items": get_history()})
            except Exception as e:
                return self._json(500, {"ok": False, "error": type(e).__name__, "message": str(e)})
        if path == "/health":
            return self._json(200, {"ok": True})
        return self._json(404, {"ok": False, "error": "not_found"})

    def _file(self, p: Path, content_type: str, cache: bool = False):
        if not p.exists() or not p.is_file():
            return self._json(404, {"ok": False, "error": "file_not_found", "path": str(p)})
        self._send(200, p.read_bytes(), content_type, cache=cache)


def main():
    host = "0.0.0.0"
    port = 8787
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Poly dashboard running at http://{host}:{port}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()

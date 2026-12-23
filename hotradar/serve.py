from __future__ import annotations

import json
import re
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STATIC_WHITELIST = {
    "report.html",
    "report.md",
    "preview.json",
    "meta.json",
    "checksums.sha256",
}


def make_server(cfg):
    hits: dict[str, list[float]] = {}

    class Handler(BaseHTTPRequestHandler):
        server_version = "HotRadar/1.0"

        def log_message(self, fmt, *args):
            print("[api]", fmt % args)

        def _send(
            self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"
        ):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "X-API-Key, Content-Type")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, payload: dict):
            self._send(
                code, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            )

        def _authorized(self) -> bool:
            key = self.headers.get("X-API-Key", "")
            if not key:
                key = (parse_qs(urlparse(self.path).query).get("key") or [""])[0]
            return bool(key) and key in cfg.api_keys

        def _rate_ok(self) -> bool:
            ip = self.client_address[0]
            now = time.time()
            bucket = [t for t in hits.get(ip, []) if now - t < 60]
            bucket.append(now)
            hits[ip] = bucket
            return len(bucket) <= int(cfg.api["rate_limit_per_min"])

        def do_OPTIONS(self):
            self._send(HTTPStatus.NO_CONTENT, b"")

        def do_GET(self):
            if not self._rate_ok():
                return self._json(
                    HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate limited"}
                )
            path = urlparse(self.path).path.rstrip("/") or "/"

            if path == "/health":
                return self._json(200, {"ok": True, "product": cfg.product["name"]})
            if path == "/v1/meta":
                dates = (
                    sorted(
                        [
                            p.name
                            for p in cfg.output_dir.iterdir()
                            if p.is_dir() and DATE_RE.match(p.name)
                        ],
                        reverse=True,
                    )
                    if cfg.output_dir.exists()
                    else []
                )
                return self._json(
                    200,
                    {
                        "product": cfg.product,
                        "free_preview": cfg.api["free_preview"],
                        "tier": "full" if self._authorized() else "free_preview",
                        "available_dates": dates[:60],
                    },
                )

            if path.startswith("/v1/daily/"):
                date = path.rsplit("/", 1)[-1]
                if date == "latest":
                    date = self._latest_date()
                    if not date:
                        return self._json(404, {"error": "no data yet"})
                elif not DATE_RE.match(date):
                    return self._json(400, {"error": "bad date"})
                name = "dataset.json" if self._authorized() else "preview.json"
                file = cfg.output_dir / date / name
                if not file.exists():
                    return self._json(404, {"error": "not found", "date": date})
                return self._send(200, file.read_bytes())

            if path.startswith("/files/"):
                parts = path.split("/")[2:]
                if (
                    len(parts) == 2
                    and DATE_RE.match(parts[0])
                    and parts[1] in STATIC_WHITELIST
                ):
                    base = cfg.output_dir.resolve()
                    file = (base / parts[0] / parts[1]).resolve()
                    if base in file.parents and file.exists():
                        ctype = (
                            "text/html; charset=utf-8"
                            if file.suffix == ".html"
                            else "text/plain; charset=utf-8"
                        )
                        return self._send(200, file.read_bytes(), ctype)
                return self._json(404, {"error": "not found"})

            return self._json(404, {"error": "unknown route"})

        def _latest_date(self) -> str | None:
            """按生成时间取最新，而不是按日期字符串（避免补跑/预跑日期顶掉当日）。"""
            if not cfg.output_dir.exists():
                return None
            best: tuple[str, str] | None = None
            for p in cfg.output_dir.iterdir():
                if not (p.is_dir() and DATE_RE.match(p.name)):
                    continue
                meta = p / "meta.json"
                stamp = ""
                if meta.exists():
                    try:
                        stamp = json.loads(meta.read_text(encoding="utf-8")).get(
                            "generated_at", ""
                        )
                    except (json.JSONDecodeError, OSError):
                        stamp = ""
                stamp = stamp or str(
                    meta.stat().st_mtime if meta.exists() else p.stat().st_mtime
                )
                if best is None or stamp > best[0]:
                    best = (stamp, p.name)
            return best[1] if best else None

    return ThreadingHTTPServer((cfg.api["host"], int(cfg.api["port"])), Handler)


def serve(cfg) -> None:
    srv = make_server(cfg)
    host, port = srv.server_address[:2]
    print(
        f"HotRadar API on http://{host}:{port}  (free={cfg.api['free_preview']} 条, key 走 X-API-Key)"
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        srv.server_close()

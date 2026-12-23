from __future__ import annotations

import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.request

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


class FetchError(Exception):
    pass


def _curl_bin() -> str | None:
    return shutil.which("curl") or shutil.which("curl.exe")


def _via_urllib(url: str, headers: dict, timeout: int) -> bytes:
    req = urllib.request.Request(url, headers={**headers, "User-Agent": UA})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read()


def _via_curl(url: str, headers: dict, timeout: int, proxy: str) -> bytes:
    bin_path = _curl_bin()
    if not bin_path:
        return _via_urllib(url, headers, timeout)
    args = [
        bin_path,
        "-sS",
        "--fail",
        "--compressed",
        "--max-time",
        str(timeout),
        "-A",
        UA,
    ]
    # Windows 的 schannel 在部分机器上吊销列表离线会握手失败
    if sys.platform.startswith("win"):
        args.append("--ssl-no-revoke")
    for k, v in headers.items():
        args += ["-H", f"{k}: {v}"]
    if proxy:
        args += ["--proxy", proxy]
    args.append(url)
    proc = subprocess.run(args, capture_output=True, timeout=timeout + 10)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()[:300]
        raise FetchError(f"curl 退出码 {proc.returncode}: {err}")
    return proc.stdout


def http_get(
    url: str,
    headers: dict | None = None,
    timeout: int = 20,
    retries: int = 3,
    proxy: str = "",
    backoff: float = 1.5,
) -> bytes:
    """带重试的 GET。优先 curl（可绕过部分 TLS 指纹限制），失败回退 urllib。"""
    headers = headers or {}
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return _via_curl(url, headers, timeout, proxy)
        except (FetchError, socket.timeout, OSError) as exc:
            last = exc
            if attempt < retries:
                time.sleep(backoff * attempt)
    raise FetchError(f"抓取失败 {url}: {last}")


def get_json(url: str, **kwargs) -> dict:
    import json

    body = http_get(url, **kwargs)
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except json.JSONDecodeError as exc:
        raise FetchError(f"返回非 JSON: {url}: {exc}") from exc
    if not isinstance(data, (dict, list)):
        raise FetchError(f"返回结构异常: {url}")
    return data


def _post_via_curl(
    url: str, data: bytes, headers: dict, timeout: int, proxy: str
) -> bytes:
    bin_path = _curl_bin()
    args = [
        bin_path,
        "-sS",
        "--fail",
        "--compressed",
        "--max-time",
        str(timeout),
        "-A",
        UA,
        "-X",
        "POST",
        "--data-binary",
        "@-",
    ]
    if sys.platform.startswith("win"):
        args.append("--ssl-no-revoke")
    for k, v in headers.items():
        args += ["-H", f"{k}: {v}"]
    if proxy:
        args += ["--proxy", proxy]
    args.append(url)
    proc = subprocess.run(args, input=data, capture_output=True, timeout=timeout + 10)
    if proc.returncode != 0:
        raise FetchError(proc.stderr.decode("utf-8", "replace").strip()[:300])
    return proc.stdout


def post_json(
    url: str,
    payload: dict,
    headers: dict | None = None,
    timeout: int = 60,
    retries: int = 2,
    proxy: str = "",
    backoff: float = 2.0,
) -> dict:
    import json

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            raw = _post_via_curl(url, body, hdrs, timeout, proxy)
            return json.loads(raw.decode("utf-8", "replace"))
        except (FetchError, socket.timeout, OSError, json.JSONDecodeError) as exc:
            last = exc
            if attempt < retries:
                time.sleep(backoff * attempt)
    raise FetchError(f"POST 失败 {url}: {last}")

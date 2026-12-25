"""Universal local IP camera viewer server & go2rtc orchestrator (CamPC).

Supports TP-Link Tapo (tapo:// with two-way audio), TP-Link VIGI (vigi://),
dual-lens cameras (e.g. Tapo C246D via RTSP stream1/stream6), and any ONVIF/RTSP
IP camera brand (Hikvision, Dahua, Reolink, Imou, Amcrest, Axis, etc.).
"""

from __future__ import annotations

import atexit
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import mimetypes
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import onvif_ptz

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
BIN_EXE = BASE_DIR / "bin" / "go2rtc_windows_amd64.exe"
CONFIG_FILE = BASE_DIR / "cameras.json"
GO2RTC_YAML = BASE_DIR / "go2rtc.yaml"

HTTP_HOST = "127.0.0.1"
HTTP_PORT = 8090
GO2RTC_HOST = "127.0.0.1"
GO2RTC_PORT = 1984
WEBRTC_PORT = 8555

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_LOCK = threading.Lock()


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        default_cfg = {"tapo_cloud_password": "", "cameras": []}
        save_config(default_cfg)
        return default_cfg
    with CONFIG_FILE.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    data.setdefault("tapo_cloud_password", "")
    data.setdefault("cameras", [])
    return data


def save_config(data: dict) -> None:
    tmp = CONFIG_FILE.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    tmp.replace(CONFIG_FILE)


def sanitize_stream_id(raw: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw.strip().lower()).strip("_")
    return cleaned or fallback


def build_stream_uri(cam: dict, global_cloud_pw: str) -> str:
    ip = cam.get("ip", "").strip()
    auth_mode = cam.get("auth_mode", "sha256").lower()
    quality = "1" if str(cam.get("stream_quality", "0")) == "1" else "0"
    channel = "1" if str(cam.get("channel", "0")) == "1" else "0"
    cloud_pw = cam.get("cloud_password") or global_cloud_pw or ""
    rtsp_user = cam.get("rtsp_user", "").strip()
    rtsp_pw = cam.get("rtsp_password", "")
    custom_rtsp_url = cam.get("rtsp_url", "").strip()

    if auth_mode == "custom_rtsp":
        if custom_rtsp_url:
            if rtsp_user and rtsp_pw and "@" not in custom_rtsp_url:
                parsed = urllib.parse.urlsplit(custom_rtsp_url)
                if parsed.scheme and parsed.netloc:
                    u_enc = urllib.parse.quote(rtsp_user, safe="")
                    p_enc = urllib.parse.quote(rtsp_pw, safe="")
                    return urllib.parse.urlunsplit(
                        (parsed.scheme, f"{u_enc}:{p_enc}@{parsed.netloc}", parsed.path, parsed.query, parsed.fragment)
                    )
            return custom_rtsp_url
        # Fallback if user chose custom_rtsp without filling URL yet
        auth_mode = "rtsp"

    if auth_mode == "rtsp":
        # Tapo dual-lens cameras (e.g. C246D): lens 1 = stream1/stream2, lens 2 = stream6/stream7
        if channel == "1":
            stream_path = "stream7" if quality == "1" else "stream6"
        else:
            stream_path = "stream2" if quality == "1" else "stream1"
        user_enc = urllib.parse.quote(rtsp_user, safe="")
        pw_enc = urllib.parse.quote(rtsp_pw, safe="")
        return f"rtsp://{user_enc}:{pw_enc}@{ip}:554/{stream_path}"

    scheme = "vigi" if auth_mode == "vigi" else "tapo"
    query = f"channel=1&subtype={quality}" if channel == "1" else f"subtype={quality}"

    if auth_mode == "md5":
        digest = hashlib.md5(cloud_pw.encode("utf-8")).hexdigest().upper()
        return f"{scheme}://admin:{digest}@{ip}?{query}"

    if auth_mode == "plain":
        pw_enc = urllib.parse.quote(cloud_pw, safe="")
        return f"{scheme}://{pw_enc}@{ip}?{query}"

    # Default: sha256 (recommended for modern Tapo & VIGI firmware)
    digest = hashlib.sha256(cloud_pw.encode("utf-8")).hexdigest().upper()
    return f"{scheme}://admin:{digest}@{ip}?{query}"


def build_stream_sources(cam: dict, global_cloud_pw: str) -> list[str]:
    sources = [build_stream_uri(cam, global_cloud_pw)]
    auth_mode = cam.get("auth_mode", "sha256").lower()
    if auth_mode not in ("rtsp", "custom_rtsp") and cam.get("rtsp_user") and cam.get("rtsp_password"):
        rtsp_cam = dict(cam, auth_mode="rtsp")
        sources.append(build_stream_uri(rtsp_cam, global_cloud_pw))
    return sources


def write_go2rtc_yaml(config: dict) -> None:
    global_pw = config.get("tapo_cloud_password", "")
    lines = [
        "api:",
        f'  listen: "{GO2RTC_HOST}:{GO2RTC_PORT}"',
        '  origin: "*"',
        "",
        "webrtc:",
        f'  listen: ":{WEBRTC_PORT}"',
        "",
        "streams:",
    ]
    cameras = config.get("cameras", [])
    if not cameras:
        lines.append("  {}")
    else:
        for cam in cameras:
            cam_id = cam["id"]
            lines.append(f"  {cam_id}:")
            for uri in build_stream_sources(cam, global_pw):
                safe_uri = uri.replace('"', '\\"')
                lines.append(f'    - "{safe_uri}"')

    GO2RTC_YAML.write_text("\n".join(lines) + "\n", encoding="utf-8")


def go2rtc_delete_stream(stream_id: str) -> bool:
    if not GO2RTC.is_running():
        return False
    encoded = urllib.parse.quote(stream_id, safe="")
    url = f"http://{GO2RTC_HOST}:{GO2RTC_PORT}/api/streams?src={encoded}"
    try:
        req = urllib.request.Request(url, method="DELETE")
        with _NO_PROXY_OPENER.open(req, timeout=3.0):
            return True
    except Exception:
        return False


def go2rtc_set_stream(stream_id: str, sources: list[str]) -> bool:
    if not GO2RTC.is_running():
        return False
    go2rtc_delete_stream(stream_id)
    enc_name = urllib.parse.quote(stream_id, safe="")
    query_parts = [f"name={enc_name}"]
    for src in sources:
        query_parts.append(f"src={urllib.parse.quote(src, safe='')}")
    url = f"http://{GO2RTC_HOST}:{GO2RTC_PORT}/api/streams?" + "&".join(query_parts)
    try:
        req = urllib.request.Request(url, method="PUT")
        with _NO_PROXY_OPENER.open(req, timeout=3.0):
            return True
    except Exception:
        return False


class Go2RtcManager:
    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            self._stop_locked()
            if not BIN_EXE.exists():
                raise FileNotFoundError(f"No se encontró {BIN_EXE}")
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                ["taskkill", "/F", "/IM", BIN_EXE.name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )
            self._proc = subprocess.Popen(
                [str(BIN_EXE), "-c", str(GO2RTC_YAML)],
                cwd=str(BASE_DIR),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )

    def _stop_locked(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def restart(self) -> None:
        self.start()

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None


GO2RTC = Go2RtcManager()
atexit.register(GO2RTC.stop)


def get_local_ipv4() -> str | None:
    try:
        candidates = [
            info[4][0]
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
            if not info[4][0].startswith("127.")
        ]
    except OSError:
        candidates = []

    for prefix in ("192.168.", "10."):
        for ip in candidates:
            if ip.startswith(prefix):
                return ip

    for ip in candidates:
        if not ip.startswith("100."):
            return ip

    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return candidates[0] if candidates else None


def _probe_host(ip: str, timeout: float = 0.35) -> dict | None:
    ports_open = []
    for port in (2020, 8800, 554, 8000, 8899):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            if s.connect_ex((ip, port)) == 0:
                ports_open.append(port)
        except OSError:
            pass
        finally:
            s.close()
    if not ports_open:
        return None
    likely_tapo = 2020 in ports_open or 8800 in ports_open
    onvif_port = next((p for p in (2020, 8000, 8899) if p in ports_open), None)
    return {
        "ip": ip,
        "ports": ports_open,
        "likely_tapo": likely_tapo,
        "onvif_port": onvif_port,
        "has_rtsp": 554 in ports_open,
    }


def discover_cameras() -> dict:
    local_ip = get_local_ipv4()
    if not local_ip:
        return {"subnet": None, "devices": []}
    network = ipaddress.IPv4Network(f"{local_ip}/24", strict=False)
    hosts = [str(h) for h in network.hosts() if str(h) != local_ip]
    found = []
    with ThreadPoolExecutor(max_workers=64) as pool:
        futures = [pool.submit(_probe_host, ip) for ip in hosts]
        for fut in as_completed(futures):
            res = fut.result()
            if res:
                found.append(res)
    found.sort(key=lambda d: (not d["likely_tapo"], not d["has_rtsp"], tuple(int(p) for p in d["ip"].split("."))))
    return {"subnet": str(network), "devices": found}


def fetch_go2rtc_streams() -> dict:
    url = f"http://{GO2RTC_HOST}:{GO2RTC_PORT}/api/streams"
    try:
        with _NO_PROXY_OPENER.open(url, timeout=2.5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return {}


def _safe_int(val: object) -> int | None:
    try:
        num = int(val)  # type: ignore[arg-type]
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def mask_camera_for_client(cam: dict) -> dict:
    return {
        "id": cam["id"],
        "name": cam["name"],
        "ip": cam["ip"],
        "model": cam.get("model", ""),
        "onvif_port": _safe_int(cam.get("onvif_port")),
        "auth_mode": cam.get("auth_mode", "sha256"),
        "rtsp_url": cam.get("rtsp_url", ""),
        "has_cloud_password": bool(cam.get("cloud_password")),
        "rtsp_user": cam.get("rtsp_user", ""),
        "has_rtsp_password": bool(cam.get("rtsp_password")),
        "stream_quality": str(cam.get("stream_quality", "0")),
        "channel": "1" if str(cam.get("channel", "0")) == "1" else "0",
        "has_mic": bool(cam.get("has_mic", True)),
        "has_ptz": bool(cam.get("has_ptz", False)),
        "door_webhook_url": cam.get("door_webhook_url", ""),
    }


class TapoViewerHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def end_headers(self) -> None:
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()

    def log_message(self, format: str, *args) -> None:
        pass

    def _send_json(self, payload: object, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/status":
            cfg = load_config()
            self._send_json(
                {
                    "go2rtc_running": GO2RTC.is_running(),
                    "go2rtc_ws_base": f"ws://127.0.0.1:{GO2RTC_PORT}/api/ws",
                    "go2rtc_http_base": f"http://127.0.0.1:{GO2RTC_PORT}",
                    "has_global_cloud_password": bool(cfg.get("tapo_cloud_password")),
                    "streams": fetch_go2rtc_streams(),
                }
            )
            return

        if path == "/api/cameras":
            cfg = load_config()
            self._send_json(
                {
                    "has_global_cloud_password": bool(cfg.get("tapo_cloud_password")),
                    "cameras": [mask_camera_for_client(c) for c in cfg.get("cameras", [])],
                }
            )
            return

        if path == "/api/discover":
            self._send_json(discover_cameras())
            return

        if path == "/" or path == "":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"error": f"JSON inválido: {exc}"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/settings":
            with _LOCK:
                cfg = load_config()
                if "tapo_cloud_password" in body and body["tapo_cloud_password"] is not None:
                    cfg["tapo_cloud_password"] = str(body["tapo_cloud_password"])
                save_config(cfg)
                write_go2rtc_yaml(cfg)
                GO2RTC.restart()
            self._send_json({"ok": True})
            return

        if path == "/api/cameras/probe":
            ip = str(body.get("ip", "")).strip()
            user = str(body.get("rtsp_user", "")).strip()
            pw = str(body.get("rtsp_password", ""))
            cam_id = body.get("id")
            channel = "1" if str(body.get("channel", "0")) == "1" else "0"
            port = _safe_int(body.get("onvif_port"))

            if cam_id and not pw:
                cfg = load_config()
                existing = next((c for c in cfg["cameras"] if c["id"] == cam_id), None)
                if existing:
                    if not ip:
                        ip = existing.get("ip", "")
                    if not user:
                        user = existing.get("rtsp_user", "")
                    pw = existing.get("rtsp_password", "")
                    if not port:
                        port = _safe_int(existing.get("onvif_port"))

            if not ip:
                self._send_json({"error": "Ingresa la dirección IP de la cámara primero."}, HTTPStatus.BAD_REQUEST)
                return

            try:
                info = onvif_ptz.probe_onvif(ip=ip, username=user, password=pw, port=port)
                # Dual-lens Tapo C246D exposes PTZ on the whole device, but only Lens 2 moves
                model_str = str(info.get("model") or "").upper()
                if "C246D" in model_str:
                    info["has_ptz"] = (channel == "1")
                self._send_json(info)
            except Exception as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_GATEWAY)
            return

        if path == "/api/cameras":
            name = str(body.get("name", "")).strip()
            ip = str(body.get("ip", "")).strip()
            auth_mode = str(body.get("auth_mode", "sha256")).lower()
            rtsp_url = str(body.get("rtsp_url", "")).strip()

            if auth_mode == "custom_rtsp" and not ip and rtsp_url:
                parsed_rtsp = urllib.parse.urlsplit(rtsp_url)
                if parsed_rtsp.hostname:
                    ip = parsed_rtsp.hostname

            if not name or not ip:
                self._send_json(
                    {"error": "El nombre y la dirección IP son obligatorios."},
                    HTTPStatus.BAD_REQUEST,
                )
                return

            with _LOCK:
                cfg = load_config()
                cameras = cfg["cameras"]
                cam_id = body.get("id")
                existing = next((c for c in cameras if c["id"] == cam_id), None) if cam_id else None

                if existing is None:
                    base_id = sanitize_stream_id(name, f"cam_{len(cameras) + 1}")
                    unique_id = base_id
                    idx = 2
                    used_ids = {c["id"] for c in cameras}
                    while unique_id in used_ids:
                        unique_id = f"{base_id}_{idx}"
                        idx += 1
                    record = {
                        "id": unique_id,
                        "name": name,
                        "ip": ip,
                        "model": str(body.get("model", "")).strip(),
                        "onvif_port": _safe_int(body.get("onvif_port")),
                        "auth_mode": auth_mode,
                        "rtsp_url": rtsp_url,
                        "cloud_password": str(body.get("cloud_password") or ""),
                        "rtsp_user": str(body.get("rtsp_user") or "").strip(),
                        "rtsp_password": str(body.get("rtsp_password") or ""),
                        "stream_quality": str(body.get("stream_quality", "0")),
                        "channel": "1" if str(body.get("channel", "0")) == "1" else "0",
                        "has_mic": bool(body.get("has_mic", auth_mode not in ("rtsp", "custom_rtsp"))),
                        "has_ptz": bool(body.get("has_ptz", False)),
                        "door_webhook_url": str(body.get("door_webhook_url") or "").strip(),
                    }
                    cameras.append(record)
                else:
                    existing["name"] = name
                    existing["ip"] = ip
                    existing["model"] = str(body.get("model", existing.get("model", ""))).strip()
                    existing["onvif_port"] = _safe_int(body.get("onvif_port", existing.get("onvif_port")))
                    existing["auth_mode"] = auth_mode
                    existing["rtsp_url"] = rtsp_url
                    if body.get("cloud_password"):
                        existing["cloud_password"] = str(body["cloud_password"])
                    elif body.get("clear_cloud_password"):
                        existing["cloud_password"] = ""
                    existing["rtsp_user"] = str(body.get("rtsp_user", existing.get("rtsp_user", ""))).strip()
                    if body.get("rtsp_password"):
                        existing["rtsp_password"] = str(body["rtsp_password"])
                    existing["stream_quality"] = str(body.get("stream_quality", "0"))
                    existing["channel"] = "1" if str(body.get("channel", existing.get("channel", "0"))) == "1" else "0"
                    existing["has_mic"] = bool(body.get("has_mic", True))
                    existing["has_ptz"] = bool(body.get("has_ptz", False))
                    existing["door_webhook_url"] = str(body.get("door_webhook_url", "")).strip()
                    record = existing

                if body.get("global_cloud_password"):
                    cfg["tapo_cloud_password"] = str(body["global_cloud_password"])
                    global_changed = True
                else:
                    global_changed = False

                save_config(cfg)
                write_go2rtc_yaml(cfg)
                if global_changed:
                    GO2RTC.restart()
                else:
                    sources = build_stream_sources(record, cfg.get("tapo_cloud_password", ""))
                    if not go2rtc_set_stream(record["id"], sources):
                        GO2RTC.restart()

            self._send_json({"ok": True, "camera": mask_camera_for_client(record)})
            return

        if path == "/api/cameras/add-lens2":
            source_id = body.get("id")
            with _LOCK:
                cfg = load_config()
                cameras = cfg["cameras"]
                src_cam = next((c for c in cameras if c["id"] == source_id), None)
                if not src_cam:
                    self._send_json({"error": "Cámara no encontrada"}, HTTPStatus.NOT_FOUND)
                    return
                src_ip = src_cam.get("ip", "").strip()
                already = next(
                    (
                        c
                        for c in cameras
                        if c.get("ip", "").strip() == src_ip
                        and str(c.get("channel", "0")) == "1"
                    ),
                    None,
                )
                if already:
                    self._send_json(
                        {"error": f"Ya existe un Lente 2 configurado para {src_ip} ({already['name']})."},
                        HTTPStatus.CONFLICT,
                    )
                    return
                lens2_name = f"{src_cam['name']} (Lente 2)"
                base_id = sanitize_stream_id(f"{src_cam['id']}_lente2", f"cam_{len(cameras) + 1}_lente2")
                unique_id = base_id
                idx = 2
                used_ids = {c["id"] for c in cameras}
                while unique_id in used_ids:
                    unique_id = f"{base_id}_{idx}"
                    idx += 1
                record = {
                    "id": unique_id,
                    "name": lens2_name,
                    "ip": src_ip,
                    "model": src_cam.get("model", ""),
                    "onvif_port": _safe_int(src_cam.get("onvif_port")),
                    "auth_mode": src_cam.get("auth_mode", "sha256"),
                    "rtsp_url": "",
                    "cloud_password": src_cam.get("cloud_password", ""),
                    "rtsp_user": src_cam.get("rtsp_user", ""),
                    "rtsp_password": src_cam.get("rtsp_password", ""),
                    "stream_quality": str(src_cam.get("stream_quality", "0")),
                    "channel": "1",
                    "has_mic": bool(src_cam.get("has_mic", False)),
                    "has_ptz": True,
                    "door_webhook_url": "",
                }
                cameras.append(record)
                save_config(cfg)
                write_go2rtc_yaml(cfg)
                sources = build_stream_sources(record, cfg.get("tapo_cloud_password", ""))
                if not go2rtc_set_stream(record["id"], sources):
                    GO2RTC.restart()

            self._send_json({"ok": True, "camera": mask_camera_for_client(record)})
            return

        if path == "/api/cameras/reorder":
            order = body.get("order")
            if not isinstance(order, list):
                self._send_json({"error": "Lista 'order' inválida."}, HTTPStatus.BAD_REQUEST)
                return
            with _LOCK:
                cfg = load_config()
                cameras = cfg["cameras"]
                by_id = {c["id"]: c for c in cameras}
                reordered = []
                seen = set()
                for cid in order:
                    if cid in by_id and cid not in seen:
                        reordered.append(by_id[cid])
                        seen.add(cid)
                for cam in cameras:
                    if cam["id"] not in seen:
                        reordered.append(cam)
                cfg["cameras"] = reordered
                save_config(cfg)
            self._send_json({"ok": True, "order": [c["id"] for c in reordered]})
            return

        if path == "/api/ptz/move":
            cam = self._find_camera(body.get("id"))
            if not cam:
                return
            if not cam.get("rtsp_user") or not cam.get("rtsp_password"):
                self._send_json(
                    {
                        "error": (
                            "Para mover la cámara (PTZ) configura el usuario y contraseña "
                            "de 'Cuenta de cámara' en los ajustes de esta cámara."
                        )
                    },
                    HTTPStatus.BAD_REQUEST,
                )
                return
            try:
                res = onvif_ptz.continuous_move(
                    ip=cam["ip"],
                    username=cam["rtsp_user"],
                    password=cam["rtsp_password"],
                    x=float(body.get("x", 0.0)),
                    y=float(body.get("y", 0.0)),
                    port=_safe_int(cam.get("onvif_port")),
                )
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_GATEWAY)
            return

        if path == "/api/ptz/stop":
            cam = self._find_camera(body.get("id"))
            if not cam:
                return
            if not cam.get("rtsp_user") or not cam.get("rtsp_password"):
                self._send_json({"ok": False})
                return
            try:
                res = onvif_ptz.stop_move(
                    ip=cam["ip"],
                    username=cam["rtsp_user"],
                    password=cam["rtsp_password"],
                    port=_safe_int(cam.get("onvif_port")),
                )
                self._send_json(res)
            except Exception as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_GATEWAY)
            return

        if path == "/api/door":
            cam = self._find_camera(body.get("id"))
            if not cam:
                return
            url = cam.get("door_webhook_url", "").strip()
            if not url:
                self._send_json(
                    {"error": "Esta cámara no tiene configurada una URL de relé/cerradura."},
                    HTTPStatus.BAD_REQUEST,
                )
                return
            try:
                req = urllib.request.Request(url, method="GET")
                with _NO_PROXY_OPENER.open(req, timeout=5.0) as resp:
                    resp_text = resp.read().decode("utf-8", errors="replace")[:200]
                self._send_json({"ok": True, "response": resp_text})
            except Exception as exc:
                self._send_json({"error": f"No se pudo activar la puerta: {exc}"}, HTTPStatus.BAD_GATEWAY)
            return

        self._send_json({"error": "Ruta no encontrada"}, HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/cameras/"):
            cam_id = urllib.parse.unquote(parsed.path[len("/api/cameras/") :])
            with _LOCK:
                cfg = load_config()
                before = len(cfg["cameras"])
                cfg["cameras"] = [c for c in cfg["cameras"] if c["id"] != cam_id]
                if len(cfg["cameras"]) == before:
                    self._send_json({"error": "Cámara no encontrada"}, HTTPStatus.NOT_FOUND)
                    return
                save_config(cfg)
                write_go2rtc_yaml(cfg)
                if not go2rtc_delete_stream(cam_id):
                    GO2RTC.restart()
            self._send_json({"ok": True})
            return
        self._send_json({"error": "Ruta no encontrada"}, HTTPStatus.NOT_FOUND)

    def _find_camera(self, cam_id: object) -> dict | None:
        cfg = load_config()
        cam = next((c for c in cfg["cameras"] if c["id"] == cam_id), None)
        if not cam:
            self._send_json({"error": "Cámara no encontrada"}, HTTPStatus.NOT_FOUND)
            return None
        return cam


def main() -> None:
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("image/x-icon", ".ico")
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    cfg = load_config()
    write_go2rtc_yaml(cfg)
    GO2RTC.start()
    time.sleep(0.6)

    server = ThreadingHTTPServer((HTTP_HOST, HTTP_PORT), TapoViewerHandler)
    print(f"CamPC activo en http://localhost:{HTTP_PORT}")
    print("Presiona Ctrl+C para detener.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        GO2RTC.stop()


if __name__ == "__main__":
    sys.exit(main())

"""Universal lightweight ONVIF client for IP cameras (Tapo, VIGI, Hikvision, Dahua, Reolink, etc.).

Uses only the Python standard library (WS-Security UsernameToken PasswordDigest).
Supports automatic ONVIF port probing, device model detection, PTZ capability detection,
RTSP stream URI lookup, and continuous pan/tilt movement.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import os
import socket
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

COMMON_ONVIF_PORTS = (2020, 80, 8000, 8899, 8080, 5000)

_PROFILE_CACHE: dict[str, str] = {}
_PORT_CACHE: dict[str, int] = {}

SOAP_ENV = "http://www.w3.org/2003/05/soap-envelope"
WSSE_NS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
WSU_NS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
PASS_DIGEST_TYPE = (
    "http://docs.oasis-open.org/wss/2004/01/"
    "oasis-200401-wss-username-token-profile-1.0#PasswordDigest"
)
NONCE_ENC_TYPE = (
    "http://docs.oasis-open.org/wss/2004/01/"
    "oasis-200401-wss-soap-message-security-1.0#Base64Binary"
)


def _xml_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _find_text(root: ET.Element, target_local: str) -> str:
    for elem in root.iter():
        if _local_name(elem.tag) == target_local and elem.text:
            return elem.text.strip()
    return ""


def _build_wsse_header(username: str, password: str) -> str:
    nonce_raw = os.urandom(16)
    nonce_b64 = base64.b64encode(nonce_raw).decode("ascii")
    created = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    digest_input = nonce_raw + created.encode("utf-8") + password.encode("utf-8")
    digest_b64 = base64.b64encode(hashlib.sha1(digest_input).digest()).decode("ascii")

    return (
        f'<wsse:Security soap:mustUnderstand="1" '
        f'xmlns:wsse="{WSSE_NS}" xmlns:wsu="{WSU_NS}">'
        f"<wsse:UsernameToken>"
        f"<wsse:Username>{_xml_escape(username)}</wsse:Username>"
        f'<wsse:Password Type="{PASS_DIGEST_TYPE}">{digest_b64}</wsse:Password>'
        f'<wsse:Nonce EncodingType="{NONCE_ENC_TYPE}">{nonce_b64}</wsse:Nonce>'
        f"<wsu:Created>{created}</wsu:Created>"
        f"</wsse:UsernameToken>"
        f"</wsse:Security>"
    )


def _soap_post(
    ip: str,
    service_path: str,
    action: str,
    body_xml: str,
    username: str,
    password: str,
    port: int = 2020,
    timeout: float = 4.0,
) -> str:
    header_xml = _build_wsse_header(username, password) if username else ""
    header_block = f"<soap:Header>{header_xml}</soap:Header>" if header_xml else "<soap:Header/>"
    envelope = (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<soap:Envelope xmlns:soap="{SOAP_ENV}" '
        'xmlns:tds="http://www.onvif.org/ver10/device/wsdl" '
        'xmlns:trt="http://www.onvif.org/ver10/media/wsdl" '
        'xmlns:tptz="http://www.onvif.org/ver20/ptz/wsdl" '
        'xmlns:tt="http://www.onvif.org/ver10/schema">'
        f"{header_block}"
        f"<soap:Body>{body_xml}</soap:Body>"
        "</soap:Envelope>"
    ).encode("utf-8")

    url = f"http://{ip}:{port}{service_path}"
    req = urllib.request.Request(
        url,
        data=envelope,
        method="POST",
        headers={
            "Content-Type": f'application/soap+xml; charset=utf-8; action="{action}"',
            "Connection": "close",
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ONVIF HTTP {exc.code}: {err_body[:300]}") from exc


def _is_port_open(ip: str, port: int, timeout: float = 0.5) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        return sock.connect_ex((ip, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def detect_onvif_port(ip: str, preferred_port: int | None = None) -> int:
    if preferred_port and int(preferred_port) > 0:
        port = int(preferred_port)
        if _is_port_open(ip, port):
            _PORT_CACHE[ip] = port
            return port
    if ip in _PORT_CACHE and _is_port_open(ip, _PORT_CACHE[ip]):
        return _PORT_CACHE[ip]
    for port in COMMON_ONVIF_PORTS:
        if _is_port_open(ip, port):
            _PORT_CACHE[ip] = port
            return port
    return int(preferred_port) if preferred_port else 2020


def probe_onvif(
    ip: str,
    username: str,
    password: str,
    port: int | None = None,
) -> dict[str, object]:
    """Query an IP camera via ONVIF to detect manufacturer, model, PTZ support, and RTSP URI."""
    candidate_ports: list[int] = []
    if port and int(port) > 0:
        candidate_ports.append(int(port))
    for p in COMMON_ONVIF_PORTS:
        if p not in candidate_ports:
            candidate_ports.append(p)

    open_ports = [p for p in candidate_ports if _is_port_open(ip, p, timeout=0.45)]
    if not open_ports:
        raise RuntimeError(
            f"No hay puertos ONVIF abiertos en {ip} ({', '.join(str(p) for p in COMMON_ONVIF_PORTS)}). "
            "Verifica que la cámara esté en la misma red y con ONVIF / Cuenta de cámara habilitados."
        )

    last_err: Exception | None = None
    active_port: int | None = None
    profiles_xml = ""

    for p in open_ports:
        try:
            profiles_xml = _soap_post(
                ip=ip,
                service_path="/onvif/media_service",
                action="http://www.onvif.org/ver10/media/wsdl/GetProfiles",
                body_xml="<trt:GetProfiles/>",
                username=username,
                password=password,
                port=p,
                timeout=4.0,
            )
            active_port = p
            break
        except Exception as exc:
            last_err = exc
            # Some brands expose /onvif/Media instead of /onvif/media_service
            try:
                profiles_xml = _soap_post(
                    ip=ip,
                    service_path="/onvif/Media",
                    action="http://www.onvif.org/ver10/media/wsdl/GetProfiles",
                    body_xml="<trt:GetProfiles/>",
                    username=username,
                    password=password,
                    port=p,
                    timeout=4.0,
                )
                active_port = p
                break
            except Exception:
                continue

    if active_port is None:
        raise RuntimeError(
            f"Se encontraron puertos abiertos ({open_ports}), pero ONVIF rechazó la conexión: {last_err}"
        )

    _PORT_CACHE[ip] = active_port

    # Device information (manufacturer, model, firmware)
    manufacturer = ""
    model = ""
    firmware = ""
    for dev_path in ("/onvif/device_service", "/onvif/Device"):
        try:
            dev_xml = _soap_post(
                ip=ip,
                service_path=dev_path,
                action="http://www.onvif.org/ver10/device/wsdl/GetDeviceInformation",
                body_xml="<tds:GetDeviceInformation/>",
                username=username,
                password=password,
                port=active_port,
                timeout=3.5,
            )
            dev_root = ET.fromstring(dev_xml)
            manufacturer = _find_text(dev_root, "Manufacturer")
            model = _find_text(dev_root, "Model")
            firmware = _find_text(dev_root, "FirmwareVersion")
            break
        except Exception:
            continue

    # Parse media profiles and check for PTZConfiguration
    prof_root = ET.fromstring(profiles_xml)
    profiles: list[dict[str, object]] = []
    has_ptz = False
    first_token = ""

    for elem in prof_root.iter():
        if _local_name(elem.tag) == "Profiles" and "token" in elem.attrib:
            token = elem.attrib["token"]
            if not first_token:
                first_token = token
            profile_ptz = any(_local_name(sub.tag) == "PTZConfiguration" for sub in elem.iter())
            if profile_ptz:
                has_ptz = True
            profiles.append({"token": token, "has_ptz": profile_ptz})

    if first_token:
        _PROFILE_CACHE[f"{ip}:{active_port}"] = first_token
        _PROFILE_CACHE[ip] = first_token

    # Try fetching primary RTSP StreamUri
    stream_uri = ""
    if first_token:
        body_uri = (
            "<trt:GetStreamUri>"
            "<trt:StreamSetup>"
            "<tt:Stream>RTP-Unicast</tt:Stream>"
            "<tt:Transport><tt:Protocol>RTSP</tt:Protocol></tt:Transport>"
            "</trt:StreamSetup>"
            f"<trt:ProfileToken>{_xml_escape(first_token)}</trt:ProfileToken>"
            "</trt:GetStreamUri>"
        )
        for media_path in ("/onvif/media_service", "/onvif/Media"):
            try:
                uri_xml = _soap_post(
                    ip=ip,
                    service_path=media_path,
                    action="http://www.onvif.org/ver10/media/wsdl/GetStreamUri",
                    body_xml=body_uri,
                    username=username,
                    password=password,
                    port=active_port,
                    timeout=3.5,
                )
                stream_uri = _find_text(ET.fromstring(uri_xml), "Uri")
                if stream_uri:
                    break
            except Exception:
                continue

    return {
        "ok": True,
        "ip": ip,
        "onvif_port": active_port,
        "manufacturer": manufacturer,
        "model": model,
        "firmware": firmware,
        "has_ptz": has_ptz,
        "profiles_count": len(profiles),
        "primary_profile": first_token,
        "stream_uri": stream_uri,
    }


def get_profile_token(
    ip: str,
    username: str,
    password: str,
    port: int | None = None,
) -> tuple[str, int]:
    """Return and cache the primary ONVIF media profile token and port for a camera."""
    active_port = detect_onvif_port(ip, port)
    cache_key = f"{ip}:{active_port}"
    if cache_key in _PROFILE_CACHE:
        return _PROFILE_CACHE[cache_key], active_port

    xml_resp = _soap_post(
        ip=ip,
        service_path="/onvif/media_service",
        action="http://www.onvif.org/ver10/media/wsdl/GetProfiles",
        body_xml="<trt:GetProfiles/>",
        username=username,
        password=password,
        port=active_port,
    )
    root = ET.fromstring(xml_resp)
    for elem in root.iter():
        if _local_name(elem.tag) == "Profiles" and "token" in elem.attrib:
            token = elem.attrib["token"]
            _PROFILE_CACHE[cache_key] = token
            _PROFILE_CACHE[ip] = token
            return token, active_port

    _PROFILE_CACHE[cache_key] = "profile_1"
    return "profile_1", active_port


def continuous_move(
    ip: str,
    username: str,
    password: str,
    x: float,
    y: float,
    port: int | None = None,
) -> dict[str, object]:
    """Start continuous pan/tilt movement on an ONVIF PTZ camera."""
    token, active_port = get_profile_token(ip, username, password, port)
    x_clamped = max(-1.0, min(1.0, float(x)))
    y_clamped = max(-1.0, min(1.0, float(y)))
    body = (
        "<tptz:ContinuousMove>"
        f"<tptz:ProfileToken>{_xml_escape(token)}</tptz:ProfileToken>"
        "<tptz:Velocity>"
        f'<tt:PanTilt x="{x_clamped:.2f}" y="{y_clamped:.2f}" '
        'space="http://www.onvif.org/ver10/tptz/PanTiltSpaces/VelocitySpace"/>'
        "</tptz:Velocity>"
        "</tptz:ContinuousMove>"
    )
    _soap_post(
        ip=ip,
        service_path="/onvif/ptz_service",
        action="http://www.onvif.org/ver20/ptz/wsdl/ContinuousMove",
        body_xml=body,
        username=username,
        password=password,
        port=active_port,
    )
    return {"ok": True, "profile": token, "port": active_port, "x": x_clamped, "y": y_clamped}


def stop_move(
    ip: str,
    username: str,
    password: str,
    port: int | None = None,
) -> dict[str, object]:
    """Stop any active PTZ movement on an ONVIF PTZ camera."""
    token, active_port = get_profile_token(ip, username, password, port)
    body = (
        "<tptz:Stop>"
        f"<tptz:ProfileToken>{_xml_escape(token)}</tptz:ProfileToken>"
        "<tptz:PanTilt>true</tptz:PanTilt>"
        "<tptz:Zoom>true</tptz:Zoom>"
        "</tptz:Stop>"
    )
    _soap_post(
        ip=ip,
        service_path="/onvif/ptz_service",
        action="http://www.onvif.org/ver20/ptz/wsdl/Stop",
        body_xml=body,
        username=username,
        password=password,
        port=active_port,
    )
    return {"ok": True, "profile": token, "port": active_port}

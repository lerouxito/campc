"""Lightweight ONVIF Profile S PTZ client for TP-Link Tapo cameras (port 2020).

Uses only the Python standard library (WS-Security UsernameToken PasswordDigest).
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import os
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

_PROFILE_CACHE: dict[str, str] = {}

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


def _xml_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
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
    header_xml = _build_wsse_header(username, password)
    envelope = (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<soap:Envelope xmlns:soap="{SOAP_ENV}" '
        'xmlns:trt="http://www.onvif.org/ver10/media/wsdl" '
        'xmlns:tptz="http://www.onvif.org/ver20/ptz/wsdl" '
        'xmlns:tt="http://www.onvif.org/ver10/schema">'
        f"<soap:Header>{header_xml}</soap:Header>"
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
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ONVIF HTTP {exc.code}: {err_body[:300]}") from exc


def get_profile_token(ip: str, username: str, password: str) -> str:
    """Return and cache the primary ONVIF media profile token for a Tapo camera."""
    if ip in _PROFILE_CACHE:
        return _PROFILE_CACHE[ip]

    xml_resp = _soap_post(
        ip=ip,
        service_path="/onvif/media_service",
        action="http://www.onvif.org/ver10/media/wsdl/GetProfiles",
        body_xml="<trt:GetProfiles/>",
        username=username,
        password=password,
    )
    root = ET.fromstring(xml_resp)
    for elem in root.iter():
        if elem.tag.endswith("Profiles") and "token" in elem.attrib:
            token = elem.attrib["token"]
            _PROFILE_CACHE[ip] = token
            return token

    _PROFILE_CACHE[ip] = "profile_1"
    return "profile_1"


def continuous_move(
    ip: str, username: str, password: str, x: float, y: float
) -> dict[str, object]:
    """Start continuous pan/tilt movement on a Tapo camera."""
    token = get_profile_token(ip, username, password)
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
    )
    return {"ok": True, "profile": token, "x": x_clamped, "y": y_clamped}


def stop_move(ip: str, username: str, password: str) -> dict[str, object]:
    """Stop any active PTZ movement on a Tapo camera."""
    token = get_profile_token(ip, username, password)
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
    )
    return {"ok": True, "profile": token}

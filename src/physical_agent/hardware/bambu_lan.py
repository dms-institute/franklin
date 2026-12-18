"""Franklin Print <-> Bambu Lab printer over the local network (LAN mode).

Bambu printers expose MQTT over TLS on 8883 (user ``bblp``, password = the LAN
access code shown on the printer) and implicit FTPS on 990 for file upload.
This is a dependency-free client: a minimal MQTT 3.1.1 speaker and ftplib.

The printer certificate is signed by Bambu's private CA, so it is not checked
against system roots; instead the certificate CN must equal the printer serial,
which pins the connection to that one machine.

Printer credentials live in ``~/.config/franklin/printers.json`` (mode 600).
Nothing here starts a print unless ``start_print`` is called explicitly.
"""
from __future__ import annotations

import ftplib
import json
import os
import socket
import ssl
import struct
import time
from pathlib import Path
from typing import Any

CONFIG = Path(os.environ.get("FRANKLIN_PRINTERS", Path.home() / ".config/franklin/printers.json"))


# ------------------------------------------------------------------ config
def load_printers() -> dict[str, dict[str, Any]]:
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def save_printer(name: str, host: str, serial: str, access_code: str,
                 model: str = "P1S") -> None:
    data = load_printers()
    data[name] = {"host": host, "serial": serial, "access_code": access_code, "model": model}
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.touch(mode=0o600, exist_ok=True)
    os.chmod(CONFIG, 0o600)
    CONFIG.write_text(json.dumps(data, indent=2))


def printer(name: str | None = None) -> dict[str, Any]:
    data = load_printers()
    if not data:
        raise LookupError(f"no printers configured in {CONFIG}")
    return data[name] if name else next(iter(data.values()))


def discover(timeout: float = 6.0) -> list[dict[str, str]]:
    """Listen for Bambu SSDP NOTIFY broadcasts on UDP 2021."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", 2021))
    s.settimeout(0.5)
    found: dict[str, dict[str, str]] = {}
    end = time.time() + timeout
    while time.time() < end:
        try:
            data, addr = s.recvfrom(4096)
        except socket.timeout:
            continue
        hdr = dict(line.split(":", 1) for line in data.decode(errors="replace").splitlines() if ":" in line)
        serial = hdr.get("USN", "").strip()
        if serial:
            found[serial] = {"host": addr[0], "serial": serial,
                             "model": hdr.get("DevModel.bambu.com", "").strip(),
                             "name": hdr.get("DevName.bambu.com", "").strip()}
    s.close()
    return list(found.values())


# ------------------------------------------------------------------ TLS
def _tls(host: str, port: int, serial: str) -> ssl.SSLSocket:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    raw = socket.create_connection((host, port), timeout=10)
    sock = ctx.wrap_socket(raw)
    der = sock.getpeercert(binary_form=True)
    if der and serial.encode() not in der:
        sock.close()
        raise ssl.SSLError(f"printer certificate does not name serial {serial}")
    return sock


# ------------------------------------------------------------------ MQTT
def _enc_str(s: str) -> bytes:
    b = s.encode()
    return struct.pack(">H", len(b)) + b


def _enc_len(n: int) -> bytes:
    out = bytearray()
    while True:
        byte, n = n % 128, n // 128
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


class _MQTT:
    def __init__(self, cfg: dict[str, Any]):
        self.serial = cfg["serial"]
        self.sock = _tls(cfg["host"], 8883, self.serial)
        payload = _enc_str(f"franklin-{os.getpid()}") + _enc_str("bblp") + _enc_str(cfg["access_code"])
        var = _enc_str("MQTT") + bytes([4, 0xC2]) + struct.pack(">H", 60)
        self._send(0x10, var + payload)
        ptype, body = self._read()
        if ptype != 0x20 or body[1] != 0:
            code = body[1] if len(body) > 1 else "?"
            raise PermissionError(f"printer refused MQTT login (code {code}); check the access code")

    def _send(self, header: int, body: bytes) -> None:
        self.sock.sendall(bytes([header]) + _enc_len(len(body)) + body)

    def _recv(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("printer closed the connection")
            buf += chunk
        return buf

    def _read(self) -> tuple[int, bytes]:
        head = self._recv(1)[0]
        mult, length = 1, 0
        while True:
            b = self._recv(1)[0]
            length += (b & 0x7F) * mult
            mult *= 128
            if not b & 0x80:
                break
        return head & 0xF0, self._recv(length)

    def subscribe(self, topic: str) -> None:
        self._send(0x82, struct.pack(">H", 1) + _enc_str(topic) + b"\x00")

    def publish(self, topic: str, msg: dict[str, Any]) -> None:
        self._send(0x30, _enc_str(topic) + json.dumps(msg).encode())

    def messages(self, seconds: float):
        end = time.time() + seconds
        self.sock.settimeout(1.0)
        while time.time() < end:
            try:
                ptype, body = self._read()
            except socket.timeout:
                continue
            if ptype == 0x30:
                tlen = struct.unpack(">H", body[:2])[0]
                try:
                    yield json.loads(body[2 + tlen:])
                except json.JSONDecodeError:
                    continue

    def close(self) -> None:
        try:
            self._send(0xE0, b"")
        finally:
            self.sock.close()


def status(name: str | None = None, wait: float = 8.0) -> dict[str, Any]:
    """Return the printer's full ``print`` state report (temps, job, AMS...)."""
    cfg = printer(name)
    m = _MQTT(cfg)
    try:
        m.subscribe(f"device/{cfg['serial']}/report")
        m.publish(f"device/{cfg['serial']}/request",
                  {"pushing": {"sequence_id": "0", "command": "pushall"}})
        for msg in m.messages(wait):
            if "print" in msg and "gcode_state" in msg["print"]:
                return msg["print"]
    finally:
        m.close()
    raise TimeoutError("no status report from printer")


def summary(state: dict[str, Any]) -> dict[str, Any]:
    keys = ("gcode_state", "mc_percent", "mc_remaining_time", "nozzle_temper",
            "nozzle_target_temper", "bed_temper", "bed_target_temper",
            "chamber_temper", "subtask_name", "layer_num", "total_layer_num",
            "wifi_signal", "nozzle_diameter", "print_error", "sdcard")
    out = {k: state.get(k) for k in keys if k in state}
    trays = []
    for unit in (state.get("ams") or {}).get("ams", []) or []:
        for t in unit.get("tray", []):
            if t.get("tray_type"):
                trays.append({"ams": unit.get("id"), "slot": t.get("id"),
                              "type": t.get("tray_type"), "color": t.get("tray_color")})
    vt = state.get("vt_tray") or {}
    if vt.get("tray_type"):
        trays.append({"ams": "external", "slot": 254, "type": vt["tray_type"],
                      "color": vt.get("tray_color")})
    out["filament"] = trays
    return out


# ------------------------------------------------------------------ FTPS
class _ImplicitFTPS(ftplib.FTP_TLS):
    def connect(self, host: str = "", port: int = 990, timeout: float = 30, source_address=None):
        self.host, self.port, self.timeout = host, port, timeout
        self.sock = socket.create_connection((host, port), timeout)
        self.af = self.sock.family
        self.sock = self.context.wrap_socket(self.sock, server_hostname=None)
        self.file = self.sock.makefile("r", encoding=self.encoding)
        self.welcome = self.getresp()
        return self.welcome

    def ntransfercmd(self, cmd, rest=None):  # reuse TLS session (printer requires it)
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=None, session=self.sock.session)
        return conn, size


def upload(path: str, name: str | None = None) -> str:
    cfg = printer(name)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ftp = _ImplicitFTPS(context=ctx)
    ftp.connect(cfg["host"], 990)
    ftp.login("bblp", cfg["access_code"])
    ftp.prot_p()
    remote = Path(path).name
    ftp.voidcmd("TYPE I")
    # Bambu's FTPS server never answers TLS close_notify, so storbinary's
    # unwrap() hangs; send the bytes and close the data socket directly.
    conn = ftp.transfercmd(f"STOR {remote}")
    with open(path, "rb") as fh:
        conn.sendall(fh.read())
    conn.close()
    ftp.voidresp()
    if ftp.size(remote) != Path(path).stat().st_size:
        raise IOError(f"upload size mismatch for {remote}")
    ftp.quit()
    return remote


def start_print(remote_name: str, name: str | None = None, *, plate: int = 1,
                use_ams: bool = False, bed_leveling: bool = True,
                timelapse: bool = False, confirm_wait: float = 10.0) -> None:
    """Start a ``.gcode.3mf`` already on the printer's SD card.

    Raises ``PermissionError`` if the printer rejects the command (e.g. error
    84033543 when LAN-only + Developer Mode are off on newer firmware).
    """
    cfg = printer(name)
    m = _MQTT(cfg)
    try:
        m.subscribe(f"device/{cfg['serial']}/report")
        m.publish(f"device/{cfg['serial']}/request", {"print": {
            "sequence_id": "0", "command": "project_file",
            "param": f"Metadata/plate_{plate}.gcode",
            "url": f"ftp:///{remote_name}", "file": remote_name,
            "subtask_name": remote_name.removesuffix(".gcode.3mf"), "md5": "",
            "bed_type": "auto", "bed_leveling": bed_leveling, "flow_cali": False,
            "vibration_cali": False, "layer_inspect": False, "timelapse": timelapse,
            "use_ams": use_ams, "ams_mapping": [0] if use_ams else [],
            "profile_id": "0", "project_id": "0", "subtask_id": "0", "task_id": "0"}})
        for msg in m.messages(confirm_wait):
            reply = msg.get("print", {})
            if reply.get("command") == "project_file":
                err = reply.get("err_code")
                if err:
                    hint = (" (enable LAN Only Mode and Developer Mode on the printer)"
                            if err == 84033543 else "")
                    raise PermissionError(f"printer rejected print: err_code {err}{hint}")
                return
    finally:
        m.close()


__all__ = ["discover", "load_printers", "printer", "save_printer", "start_print", "stop_print",
           "status", "summary", "upload"]


def stop_print(name: str | None = None) -> None:
    """Abort the current job."""
    cfg = printer(name)
    m = _MQTT(cfg)
    try:
        m.publish(f"device/{cfg['serial']}/request",
                  {"print": {"sequence_id": "0", "command": "stop", "param": ""}})
    finally:
        m.close()

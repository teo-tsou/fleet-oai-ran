#!/usr/bin/env python3
"""OAI RAN MCP server: the platform's cluster assistant reads the health of this gNB CU-CP through MCP.

One read-only tool, `ran_status`: is the CU-CP connected to the 5G core (N2 to the AMF), how many DUs (F1-C) and CU-UPs
(E1) are connected, how many UEs are attached and how many have a PDU session up. It runs as a sidecar in the CU-CP's
pod and reads two things the pod already has, with no Kubernetes API access and no privilege:
  - /proc/net/sctp/assocs (the pod's own network namespace): the SCTP associations, by port: 38412 remote = N2 to the
    AMF, 38472 local = F1-C from a DU, 38462 local = E1 from a CU-UP;
  - nrRRC_stats.log, which the CU-CP rewrites every second in its working directory (an emptyDir shared with this
    sidecar): one block per UE (RNTI, PDU sessions and their status, last RRC activity) and the connected DUs with their
    cells (OAI v3.0.0, openair2/RRC/NR/rrc_gNB.c write_rrc_stats, rrc_gNB_du.c dump_du_info).
Identities stay in the pod: the random UE identity and the S-TMSI are never returned (RNTI only, a radio-local id).

Served as the platform expects an edge app's MCP server (the same shape as fleet-free5gc-control's free5gc-mcp):
Streamable HTTP, JSON-RPC 2.0, POST /mcp, Python standard library (+ `cryptography` only when PLATFORM_KEY is given);
the tools are exactly those of mcp-manifest.json. On IntEdge the platform's MCP guard sits in front and lets only
itself reach this port; given PLATFORM_KEY (base64 of the hub's PEM) the server also checks every request's
X-Platform-Token itself (signed by the hub's key, ECDSA P-256, for this namespace, for the SHA-256 of this exact body,
unexpired, used once).
"""
import base64
import hashlib
import json
import os
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MANIFEST = os.environ.get("MANIFEST", os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp-manifest.json"))
PORT = int(os.environ.get("PORT", "8811"))
STATS = os.environ.get("RRC_STATS", "/run/oai/nrRRC_stats.log")
SCTP_ASSOCS = os.environ.get("SCTP_ASSOCS", "/proc/net/sctp/assocs")
VERSIONS = ("2025-06-18", "2025-03-26")
MAX_BODY = 64 * 1024
MAX_STATS = 512 * 1024           # the stats file is read up to this many bytes (a bounded read, never the whole disk)
STALE_S = 10                     # the CU-CP rewrites its stats every second: older than this, the CU-CP is not running
SESSION_TTL_S = 900
N2_PORT, F1C_PORT, E1_PORT = 38412, 38472, 38462

_sessions = {}
_lock = threading.Lock()
TOKEN_HEADER = "X-Platform-Token"
ISSUER = "platform-hub"
SKEW_S, MAX_TTL_S = 30, 300
_NS = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")
_seen = {}


# ── the platform's token (identical to the platform's reference MCP server) ──────────────────────────────────────────
def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def own_namespace():
    ns = os.environ.get("POD_NAMESPACE", "").strip()
    return ns if _NS.match(ns) else ""


def expected_audience():
    ns = own_namespace()
    if not ns:
        return None, "the app's namespace is unknown (POD_NAMESPACE): every call is refused"
    return "mcp:ns/" + ns, None


def _platform_key():
    raw = os.environ.get("PLATFORM_KEY", "").strip()
    if not raw:
        return None
    from cryptography.hazmat.primitives import serialization
    return serialization.load_pem_public_key(base64.b64decode(raw))


def check_token(token, body, now=None):
    """None when the platform sent this request, else why not."""
    try:
        key = _platform_key()
    except Exception:  # noqa: BLE001
        return "the platform key is not readable"
    if key is None:
        return None          # no key given: the platform's MCP guard in front of this server checks every call
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    aud, why = expected_audience()
    if why:
        return why
    if not token or token.count(".") != 1:
        return "no platform token"
    now = time.time() if now is None else now
    try:
        payload, sig = (_b64d(p) for p in token.split("."))
        key.verify(sig, payload, ec.ECDSA(hashes.SHA256()))
        c = json.loads(payload)
    except (InvalidSignature, ValueError):
        return "the platform token is not valid"
    if not isinstance(c, dict) or c.get("iss") != ISSUER:
        return "the platform token is not valid"
    if c.get("aud") != aud:
        return "the token is for another app"
    if c.get("body") != hashlib.sha256(body).hexdigest():
        return "the token is for another request"
    iat, exp = c.get("iat"), c.get("exp")
    if not isinstance(iat, int) or not isinstance(exp, int) or exp - iat > MAX_TTL_S or iat > now + SKEW_S \
            or exp < now - SKEW_S:
        return "the token has expired"
    with _lock:
        for j in [j for j, e in _seen.items() if e < now - SKEW_S]:
            _seen.pop(j)
        if c.get("jti") in _seen:
            return "the token was already used"
        _seen[c.get("jti")] = exp
    return None


# ── what the pod knows ───────────────────────────────────────────────────────────────────────────────────────────────
def parse_assocs(text):
    """PURE. The SCTP associations of /proc/net/sctp/assocs as [{"lport", "rport", "state"}] (columns found by the
    header's names; a line that does not parse is skipped)."""
    lines = [ln.split() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return []
    head = lines[0]
    try:
        il, ir, ist = head.index("LPORT"), head.index("RPORT"), head.index("ST")
    except ValueError:
        return []
    out = []
    for t in lines[1:]:
        try:
            out.append({"lport": int(t[il]), "rport": int(t[ir]), "state": int(t[ist])})
        except (IndexError, ValueError):
            continue
    return out


_UE = re.compile(r"^UE (\d+) CU UE ID (\d+) DU UE ID (-?\d+) RNTI ([0-9a-fA-F]{1,4})\b")
_LAST = re.compile(r"^\s+last RRC activity: (-?\d+) seconds ago")
_PDU = re.compile(r"^\s+PDU session ID (\d+) status ([a-z-]+)")
_DUS = re.compile(r"^(\d+) connected DUs")
_DU = re.compile(r"^\[(\d+)\] DU ID (\d+) \((.{0,200})\) .*?(?:: (no cells|(\d+) cells?))?\s*$")
# A DU names itself in its F1 Setup: any DU that reaches F1-C can put any text there. Only a plain name is returned
# (what goes back to the assistant's model is never a DU's free text), and at most MAX_DUS of them.
_DU_NAME = re.compile(r"^[A-Za-z0-9._-]{0,32}$")
MAX_DUS = 16
# The RF simulator DU of oai-du-rfsim (its gNB_name). Any other DU connected means a radio may be on air while the rfsim
# test UE's subscriber, with free5GC's PUBLIC test keys, may still be in the core.
TEST_DU_NAMES = {n for n in os.environ.get("TEST_DU_NAMES", "du-rfsim").split(",") if n}
TEST_SIM_WARNING = ("a radio DU is connected: delete the RF simulator test UE's subscriber (imsi-208930000000004, "
                    "free5GC's public test keys) from the core, and any other subscriber with public test keys, before "
                    "a radio is on air")


def parse_stats(text):
    """PURE. nrRRC_stats.log → {"ues": [{"rnti", "pdu_sessions": [{"id", "status"}], "last_activity_s"}],
    "dus": [{"id", "name", "cells"}], "dus_count"}. Unknown lines are ignored (a newer OAI adds lines, never breaks
    this reading); identities other than the RNTI are not kept."""
    ues, dus, dcount, cur = [], [], None, None
    for ln in (text or "").splitlines():
        m = _UE.match(ln)
        if m:
            cur = {"rnti": m.group(4).lower(), "pdu_sessions": [], "last_activity_s": None}
            ues.append(cur)
            continue
        m = _LAST.match(ln)
        if m and cur is not None:
            cur["last_activity_s"] = int(m.group(1))
            continue
        m = _PDU.match(ln)
        if m and cur is not None:
            cur["pdu_sessions"].append({"id": int(m.group(1)), "status": m.group(2)})
            continue
        m = _DUS.match(ln)
        if m:
            dcount, cur = int(m.group(1)), None
            continue
        m = _DU.match(ln)
        if m and len(dus) < MAX_DUS:
            cells = 0 if m.group(4) == "no cells" else int(m.group(5) or 0)
            name = m.group(3) if _DU_NAME.match(m.group(3)) else "(name withheld)"
            dus.append({"id": int(m.group(2)), "name": name, "cells": cells})
    return {"ues": ues, "dus": dus, "dus_count": dcount}


ESTABLISHED = 3        # Linux sctp_state_t SCTP_STATE_ESTABLISHED, as /proc/net/sctp/assocs prints it


def status(assocs_text, stats_text, stats_age_s):
    """PURE. The tool's answer from what was read (None = could not be read)."""
    a = parse_assocs(assocs_text) if assocs_text is not None else None
    s = parse_stats(stats_text) if stats_text is not None else None
    up = [x for x in (a or []) if x["state"] == ESTABLISHED]
    n2 = sum(1 for x in up if x["rport"] == N2_PORT)
    f1 = sum(1 for x in up if x["lport"] == F1C_PORT)
    e1 = sum(1 for x in up if x["lport"] == E1_PORT)
    problems = []
    if a is None:
        problems.append("the CU-CP's SCTP associations could not be read")
    else:
        if not n2:
            problems.append("no N2 association to the AMF: the 5G core is not reachable from the CU-CP")
        if not f1:
            problems.append("no DU is connected (F1-C)")
        if not e1:
            problems.append("no CU-UP is connected (E1): no user plane")
    if s is None or stats_age_s is None or stats_age_s > STALE_S:
        problems.append("the CU-CP is not writing its statistics: it is not running, or just started")
    ues = (s or {}).get("ues") or []
    with_pdu = [u for u in ues if any(p["status"] == "established" for p in u["pdu_sessions"])]
    warnings = []
    if any(d["name"] not in TEST_DU_NAMES for d in (s or {}).get("dus") or []):
        warnings.append(TEST_SIM_WARNING)
    return {
        "healthy": not problems,
        "problems": problems,
        "warnings": warnings,
        "n2_amf_associations": n2 if a is not None else None,
        "f1_dus": f1 if a is not None else None,
        "e1_cu_ups": e1 if a is not None else None,
        "dus": (s or {}).get("dus") or [],
        "ues_attached": len(ues) if s is not None else None,
        "ues_with_pdu_session": len(with_pdu) if s is not None else None,
        "ues": [{"rnti": u["rnti"], "pdu_sessions": u["pdu_sessions"], "last_activity_s": u["last_activity_s"]}
                for u in ues[:64]],
        "stats_age_s": None if stats_age_s is None else round(stats_age_s, 1),
    }


def _read(path, limit):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return None


def read_status(now=None):
    now = time.time() if now is None else now
    try:
        age = now - os.stat(STATS).st_mtime
    except OSError:
        age = None
    return status(_read(SCTP_ASSOCS, MAX_STATS), _read(STATS, MAX_STATS), age)


def call_tool(name, args):
    if name == "ran_status":
        if args:
            raise ValueError("ran_status takes no arguments")
        return read_status()
    raise KeyError(name)


def tools():
    with open(MANIFEST) as f:
        declared = json.load(f)["tools"]
    return [{"name": t["name"], "description": t["description"], "inputSchema": t["input_schema"],
             "annotations": {"readOnlyHint": t.get("read_only") is True}} for t in declared]


# ── MCP over streamable HTTP ──────────────────────────────────────────────────────────────────────────────────────
def _result(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def handle(msg, session):
    """→ (reply or None, new session id or None, http status)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _error(None, -32600, "invalid request"), None, 400
    method, mid, params = msg["method"], msg.get("id"), msg.get("params") or {}
    if method == "initialize":
        sid = uuid.uuid4().hex
        with _lock:
            now = time.time()
            for k in [k for k, t in _sessions.items() if now - t > SESSION_TTL_S]:
                _sessions.pop(k, None)
            _sessions[sid] = now
        ver = params.get("protocolVersion") if params.get("protocolVersion") in VERSIONS else VERSIONS[0]
        return _result(mid, {"protocolVersion": ver, "capabilities": {"tools": {"listChanged": False}},
                             "serverInfo": {"name": "oai-ran-mcp", "version": "1"}}), sid, 200
    with _lock:
        if session not in _sessions:
            return _error(mid, -32001, "unknown session"), None, 404
        _sessions[session] = time.time()
    if mid is None:
        return None, None, 202
    if method == "ping":
        return _result(mid, {}), None, 200
    if method == "tools/list":
        return _result(mid, {"tools": tools()}), None, 200
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in {t["name"] for t in tools()} or not isinstance(args, dict):
            return _error(mid, -32602, f"unknown tool {name}"), None, 200
        try:
            out = call_tool(name, args)
        except (ValueError, KeyError, OSError) as e:
            return _result(mid, {"content": [{"type": "text", "text": str(e)}], "isError": True}), None, 200
        return _result(mid, {"content": [{"type": "text", "text": json.dumps(out)}], "structuredContent": out}), None, 200
    return _error(mid, -32601, f"method not found: {method}"), None, 200


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def _send(self, code, body=b"", ctype="application/json", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            return self._send(200, b'{"ok": true}')
        self._send(405, b'{"error": "use POST"}')

    def do_DELETE(self):
        with _lock:
            _sessions.pop(self.headers.get("Mcp-Session-Id"), None)
        self._send(200)

    def do_POST(self):
        if self.path.split("?")[0] != "/mcp":
            return self._send(404, b'{"error": "not found"}')
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self._send(413, b'{"error": "body too large or empty"}')
        raw = self.rfile.read(n)
        why = check_token(self.headers.get(TOKEN_HEADER), raw)
        if why:
            return self._send(401, json.dumps({"error": why}).encode())
        try:
            msg = json.loads(raw)
        except ValueError:
            return self._send(400, json.dumps(_error(None, -32700, "parse error")).encode())
        reply, sid, code = handle(msg, self.headers.get("Mcp-Session-Id"))
        headers = {"Mcp-Session-Id": sid} if sid else {}
        if reply is None:
            return self._send(code, headers=headers)
        self._send(code, json.dumps(reply).encode(), headers=headers)

    def log_message(self, fmt, *a):      # no bodies, no arguments in the log
        print("[oai-ran-mcp]", self.address_string(), self.command, self.path, flush=True)


if __name__ == "__main__":
    aud, why = expected_audience()
    print(f"[oai-ran-mcp] http on {PORT}, stats {STATS}, audience {aud or 'none (' + why + ')'}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()

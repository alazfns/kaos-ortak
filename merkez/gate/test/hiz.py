"""Hız ölçümü: gerçek Python ofis istemcisi + TCP_NODELAY'li Python sahip bağlantısı (tarayıcı gibi).
Önce yerel Gate açık olmalı (wrangler dev --port 8799). Kullanım: python -X utf8 test/hiz.py [tur]"""
import sys, time, json, hmac, hashlib, socket, os, base64, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "office"))
from gate_client import GateClient
S = (Path(__file__).parent.parent / ".dev.vars").read_text().split("GATE_SECRET=")[1].strip()
O = "hiz-%d" % time.time(); exp = int(time.time()) + 600; N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
okey = hmac.new(S.encode(), f"office:{O}".encode(), hashlib.sha256).hexdigest()
got = {}
def h(mid, text): got[mid] = time.perf_counter(); return ("tamam", "answered")
office = GateClient("ws://127.0.0.1:8799", O, okey, h, log=lambda s: None); office.start(); office.connected.wait(10)
t = f"{O}.{exp}." + hmac.new(S.encode(), f"owner:{O}.{exp}".encode(), hashlib.sha256).hexdigest()
own = GateClient("ws://127.0.0.1:8799", O, "x", lambda a, b: ("", ""), log=lambda s: None)
s = socket.create_connection(("127.0.0.1", 8799)); s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
k = base64.b64encode(os.urandom(16)).decode()
s.sendall(f"GET /v1/owner?t={t} HTTP/1.1\r\nHost: 127.0.0.1:8799\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {k}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
r = b""
while b"\r\n\r\n" not in r: r += s.recv(4096)
own._sock = s; own._buf = bytearray(r.split(b"\r\n\r\n", 1)[1]); s.settimeout(5); own._recv_text()
time.sleep(0.5)
reach, rec, rep = [], [], []
for i in range(N):
    mid = str(uuid.uuid4()); t0 = time.perf_counter()
    own._send_raw(json.dumps({"t": "send", "id": mid, "text": "hız"}))
    while True:
        m = json.loads(own._recv_text())
        if m.get("state") == "received" and m.get("id") == mid: rec.append((time.perf_counter() - t0) * 1000)
        if m.get("t") == "reply" and m.get("id") == mid: break
    rep.append((time.perf_counter() - t0) * 1000); reach.append((got[mid] - t0) * 1000)
    time.sleep(0.2)
for ad, x in (("mesaj ofise ulaştı (işleyici başladı)", reach), ("sahip 'ulaştı' tikini gördü", rec), ("sahip cevabı gördü", rep)):
    x.sort(); print(f"{ad}: ortanca {x[len(x)//2]:.1f} ms, %90 {x[int(len(x)*0.9)]:.1f} ms, en kötü {x[-1]:.1f} ms, >100ms: {sum(v>100 for v in x)}/{len(x)}")
office.stop(); s.close()

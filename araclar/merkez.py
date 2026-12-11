"""KAOS merkez denetim aracı: ekibin (ve Claude'un) paneli komut satırından yönetmesi.

Panel yalnız KAOS ekibinindir; müşteri panele girmez. Bu araç parola ve çerez kullanmaz: her isteği panel
sırrıyla imzalar (X-KAOS-Api başlığı, bkz. merkez/panel/src/index.ts). Sır repoda DEĞİL; şu sırayla aranır:
  1. KAOS_PANEL_SIR ortam değişkeni (sırrın kendisi)
  2. KAOS_PANEL_SIR_DOSYASI ortam değişkeni (sırrın durduğu dosya)
  3. repo klasörünün kardeşi ../kaos-gate/.panel-secret (Alaz'ın masaüstü düzeni)

Kullanım (yalnız Python standart kütüphanesi):
  python araclar/merkez.py ofisler                       # bütün ofisler: çevrimiçi mi, WhatsApp, program, personel, kapı
  python araclar/merkez.py ofis <ad|id>                  # bir ofisin tam durumu (JSON)
  python araclar/merkez.py gorevler <ofis> [--durum running,waiting]
  python araclar/merkez.py gorev <ofis> <gorev-id>
  python araclar/merkez.py mesajlar <ofis> [--adet 20]
  python araclar/merkez.py komut <ofis> tani|ofis_durdur|ofis_devam|tetikci_ac|tetikci_kapat|gorev_duraklat|gorev_devam|gorev_iptal|gorev_tetikle|ekran_izin_ac|ekran_izin_kapat [--gorev ID]
  python araclar/merkez.py mesaj <ofis> "metin" [--bekle 120]   # personele kapıdan mesaj; cevabı bekler
  python araclar/merkez.py kod <ofis>                    # yeni kurulum bağlantısı (eskisi geçersiz olur)
  python araclar/merkez.py aski <ofis> al|kaldir          # askıya al / askıyı kaldır
  python araclar/merkez.py deneme <ofis> ac|kapat         # deneme ofisi işareti (yeni eşleşmede ofise iner)
  python araclar/merkez.py kullanim <ofis> [--gun 2026-12-09]
  python araclar/merkez.py denetim <ofis> [--sonuc supheli]   # denetçi: işler gerçekten bitti mi (hüküm + kayıt)
<ofis> yerine ofis adının bir parçası ya da id'nin başı yazılabilir.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

PANEL = os.environ.get("KAOS_PANEL_URL", "https://kaos-panel.yenoktao.workers.dev").rstrip("/")
KOMUTLAR = ("ofis_durdur", "ofis_devam", "gorev_duraklat", "gorev_devam", "gorev_iptal", "tani", "tetikci_ac", "tetikci_kapat",
            "gorev_tetikle", "ekran_izin_ac", "ekran_izin_kapat")


def _sir() -> str:
    if os.environ.get("KAOS_PANEL_SIR"):
        return os.environ["KAOS_PANEL_SIR"].strip()
    yol = os.environ.get("KAOS_PANEL_SIR_DOSYASI") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "kaos-gate", ".panel-secret")
    try:
        with open(yol, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        sys.exit(f"panel sırrı bulunamadı ({yol}). KAOS_PANEL_SIR ya da KAOS_PANEL_SIR_DOSYASI ayarlayın.")


def istek(yontem: str, yol: str, govde: dict | None = None):
    ham = b"" if govde is None else json.dumps(govde, ensure_ascii=False).encode("utf-8")
    z = str(int(time.time()))
    imza = hmac.new(_sir().encode(), f"api:{z} {yontem} {yol} {hashlib.sha256(ham).hexdigest()}".encode(),
                    hashlib.sha256).hexdigest()
    bas = {"X-KAOS-Api": f"{z}.{imza}", "User-Agent": "kaos-merkez-araci/1"}
    if govde is not None:
        bas["Content-Type"] = "application/json"
    r = urllib.request.Request(PANEL + yol, data=ham if govde is not None else None, headers=bas, method=yontem)
    try:
        with urllib.request.urlopen(r, timeout=30) as c:
            metin = c.read().decode("utf-8")
            return json.loads(metin) if metin else {}
    except urllib.error.HTTPError as h:
        metin = h.read().decode("utf-8", "replace")
        if h.code == 404 and not metin:
            sys.exit("404: yol yok ya da imza reddedildi (sır yanlış ya da bilgisayar saati 5 dakikadan fazla kaymış).")
        sys.exit(f"{h.code}: {metin[:400]}")


def _zaman(sn) -> str:
    if not sn:
        return "-"
    fark = time.time() - sn
    saat = time.strftime("%d.%m %H:%M", time.localtime(sn))
    if fark < 120:
        return f"{saat} (az önce)"
    if fark < 3600:
        return f"{saat} ({int(fark // 60)} dk önce)"
    if fark < 172800:
        return f"{saat} ({int(fark // 3600)} sa önce)"
    return f"{saat} ({int(fark // 86400)} gün önce)"


def ofis_bul(ifade: str) -> dict:
    liste = istek("GET", "/api/ofisler?adet=100")["ofisler"]
    i = ifade.lower()
    aday = [o for o in liste if o["id"] == i] or [o for o in liste if o["id"].startswith(i) or i in o["ad"].lower()]
    if not aday:
        sys.exit(f"'{ifade}' ile eşleşen ofis yok. Ofisler: " + ", ".join(o["ad"] for o in liste))
    if len(aday) > 1:
        sys.exit(f"'{ifade}' birden çok ofisle eşleşti: " + ", ".join(f"{o['ad']} ({o['id'][:8]})" for o in aday))
    return aday[0]


def k_ofisler(a) -> None:
    j = istek("GET", "/api/ofisler?adet=100")
    for o in j["ofisler"]:
        oz = o.get("ozet") or {}
        d = oz.get("durum") or {}
        cevrimici = oz.get("son_kalp") and j["zaman"] - oz["son_kalp"] <= 11 * 60
        muh = d.get("muhasebe") or {}
        print(f"{o['ad']}  [{o['id'][:8]}]  {'ÇEVRİMİÇİ' if cevrimici else 'ÇEVRİMDIŞI'}{'  ASKIDA' if oz.get('askida') else ''}")
        print(f"  son kalp atışı : {_zaman(oz.get('son_kalp'))}")
        print(f"  whatsapp {d.get('whatsapp', '-')}, personel {d.get('personel', '-')}, kapı {d.get('kapi', '-')}, "
              f"model {d.get('model', '-')}, {o['program']} {muh.get('durum', '-')}, etkin iş {oz.get('etkin_is', 0)}")
        if not cevrimici and oz.get("son_kalp"):
            print("  (çevrimdışıyken yukarıdaki bileşen durumları son kalp atışındaki haldir)")


def k_ofis(a) -> None:
    print(json.dumps(istek("GET", f"/api/ofisler/{ofis_bul(a.ofis)['id']}"), ensure_ascii=False, indent=1))


def k_gorevler(a) -> None:
    o = ofis_bul(a.ofis)
    q = "?adet=50" + (f"&durum={urllib.parse.quote(a.durum)}" if a.durum else "")
    print(json.dumps(istek("GET", f"/api/ofisler/{o['id']}/gorevler{q}"), ensure_ascii=False, indent=1))


def k_gorev(a) -> None:
    o = ofis_bul(a.ofis)
    print(json.dumps(istek("GET", f"/api/ofisler/{o['id']}/gorevler/{urllib.parse.quote(a.gorev)}"), ensure_ascii=False, indent=1))


def k_mesajlar(a) -> None:
    o = ofis_bul(a.ofis)
    j = istek("GET", f"/api/ofisler/{o['id']}/mesajlar?adet={a.adet}")
    for m in reversed(j.get("mesajlar") or []):
        print(f"{_zaman(m.get('zaman'))}  {m.get('yon', '?'):>5}  {m.get('metin', '')}")
    if not j.get("mesajlar"):
        print(json.dumps(j, ensure_ascii=False, indent=1))


def k_komut(a) -> None:
    o = ofis_bul(a.ofis)
    govde = {"id": str(uuid.uuid4()), "ad": a.ad}
    if a.gorev:
        govde["gorev"] = a.gorev
    print(json.dumps(istek("POST", f"/api/ofisler/{o['id']}/komut", govde), ensure_ascii=False, indent=1))


def k_kod(a) -> None:
    o = ofis_bul(a.ofis)
    print(json.dumps(istek("POST", f"/api/ofisler/{o['id']}/esleme-kodu", {}), ensure_ascii=False, indent=1))


def k_aski(a) -> None:
    o = ofis_bul(a.ofis)
    print(json.dumps(istek("POST", f"/api/ofisler/{o['id']}/aski", {"askida": a.durum == "al"}), ensure_ascii=False, indent=1))


def k_deneme(a) -> None:
    o = ofis_bul(a.ofis)
    print(json.dumps(istek("POST", f"/api/ofisler/{o['id']}/deneme", {"acik": a.durum == "ac"}), ensure_ascii=False, indent=1))
    print("Ofise bir sonraki eşleşmede iner: önce bunu, sonra 'kod' ile yeni kurulum bağlantısı.")


def k_kullanim(a) -> None:
    o = ofis_bul(a.ofis)
    q = f"?gun={urllib.parse.quote(a.gun)}" if a.gun else ""
    print(json.dumps(istek("GET", f"/api/ofisler/{o['id']}/kullanim{q}"), ensure_ascii=False, indent=1))


def k_denetim(a) -> None:
    o = ofis_bul(a.ofis)
    q = "?adet=50" + (f"&sonuc={urllib.parse.quote(a.sonuc)}" if a.sonuc else "")
    print(json.dumps(istek("GET", f"/api/ofisler/{o['id']}/denetim{q}"), ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- kapı (canlı mesaj)
class _Ws:
    """En küçük WebSocket istemcisi (metin çerçeveleri, istemci maskeli). Yalnız bu araç için."""

    def __init__(self, url: str):
        u = urllib.parse.urlparse(url)
        port = u.port or (443 if u.scheme == "wss" else 80)
        s = socket.create_connection((u.hostname, port), timeout=15)
        if u.scheme == "wss":
            s = ssl.create_default_context().wrap_socket(s, server_hostname=u.hostname)
        anahtar = base64.b64encode(os.urandom(16)).decode()
        yol = u.path + ("?" + u.query if u.query else "")
        s.sendall((f"GET {yol} HTTP/1.1\r\nHost: {u.hostname}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {anahtar}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        bas = b""
        while b"\r\n\r\n" not in bas:
            p = s.recv(4096)
            if not p:
                raise ConnectionError("kapı el sıkışması yarım")
            bas += p
        ilk, _, self.buf = bas.partition(b"\r\n\r\n")
        satir = ilk.split(b"\r\n")[0]
        if b" 101 " not in satir + b" ":
            raise ConnectionError("kapı reddetti: " + satir.decode("latin1"))
        self.s = s
        self.buf = bytearray(self.buf)

    def gonder(self, metin: str) -> None:
        veri = metin.encode()
        maske = os.urandom(4)
        n = len(veri)
        bas = bytearray([0x81])
        if n < 126:
            bas.append(0x80 | n)
        elif n < 65536:
            bas += bytes([0x80 | 126]) + n.to_bytes(2, "big")
        else:
            bas += bytes([0x80 | 127]) + n.to_bytes(8, "big")
        self.s.sendall(bytes(bas) + maske + bytes(b ^ maske[i % 4] for i, b in enumerate(veri)))

    def _oku(self, n: int) -> bytes:
        while len(self.buf) < n:
            p = self.s.recv(65536)
            if not p:
                raise ConnectionError("kapı bağlantısı kapandı")
            self.buf += p
        v = bytes(self.buf[:n])
        del self.buf[:n]
        return v

    def al(self, zaman_asimi: float) -> str | None:
        self.s.settimeout(zaman_asimi)
        try:
            b1, b2 = self._oku(2)
        except (socket.timeout, TimeoutError):
            return None
        n = b2 & 0x7F
        if n == 126:
            n = int.from_bytes(self._oku(2), "big")
        elif n == 127:
            n = int.from_bytes(self._oku(8), "big")
        veri = self._oku(n)
        if b1 & 0x0F == 0x8:
            raise ConnectionError("kapı bağlantıyı kapattı")
        return veri.decode("utf-8", "replace") if b1 & 0x0F == 0x1 else ""


def k_mesaj(a) -> None:
    o = ofis_bul(a.ofis)
    b = istek("POST", f"/api/ofisler/{o['id']}/bilet", {})
    if not b.get("url"):
        sys.exit("kapı yapılandırılmamış")
    ws = _Ws(f"{b['url'].rstrip('/')}/v1/owner?t={urllib.parse.quote(b['bilet'])}")
    kimlik = str(uuid.uuid4())
    merhaba = None
    bitis = time.time() + 10
    while merhaba is None and time.time() < bitis:
        m = ws.al(5)
        if m and m != "pong":
            j = json.loads(m)
            if j.get("t") == "hello":
                merhaba = j
    print(f"kapı: ofis {'bağlı' if merhaba and merhaba.get('online') else 'BAĞLI DEĞİL (mesaj kapıda bekler, ofis bağlanınca gider)'}")
    ws.gonder(json.dumps({"t": "send", "id": kimlik, "text": a.metin}, ensure_ascii=False))
    bitis = time.time() + a.bekle
    son_ping = time.time()
    while time.time() < bitis:
        if time.time() - son_ping > 20:
            ws.gonder("ping")
            son_ping = time.time()
        m = ws.al(5)
        if not m or m == "pong":
            continue
        j = json.loads(m)
        t = j.get("t")
        if t == "msg-status" and j.get("id") == kimlik:
            print(f"  durum: {j.get('state')}")
        elif t == "status" and j.get("id") == kimlik:
            print(f"  personel: {j.get('state')}")
        elif t == "reply" and j.get("id") == kimlik:
            print(f"CEVAP ({j.get('outcome', '')}): {j.get('text', '')}")
            return
        elif t == "say":
            print(f"PERSONEL: {j.get('text', '')}")
        elif t == "presence":
            print(f"  kapı: ofis {'bağlandı' if j.get('online') else 'koptu'}")
    print(f"{a.bekle} sn içinde cevap gelmedi; mesaj kapıda kayıtlı (id {kimlik}). Sonra: merkez.py mesajlar {a.ofis}")


def main() -> None:
    p = argparse.ArgumentParser(prog="merkez.py", description="KAOS merkez denetim aracı (yalnız ekip)")
    alt = p.add_subparsers(dest="komut", required=True)
    alt.add_parser("ofisler").set_defaults(f=k_ofisler)
    x = alt.add_parser("ofis"); x.add_argument("ofis"); x.set_defaults(f=k_ofis)
    x = alt.add_parser("gorevler"); x.add_argument("ofis"); x.add_argument("--durum"); x.set_defaults(f=k_gorevler)
    x = alt.add_parser("gorev"); x.add_argument("ofis"); x.add_argument("gorev"); x.set_defaults(f=k_gorev)
    x = alt.add_parser("mesajlar"); x.add_argument("ofis"); x.add_argument("--adet", type=int, default=20); x.set_defaults(f=k_mesajlar)
    x = alt.add_parser("komut"); x.add_argument("ofis"); x.add_argument("ad", choices=KOMUTLAR); x.add_argument("--gorev")
    x.set_defaults(f=k_komut)
    x = alt.add_parser("mesaj"); x.add_argument("ofis"); x.add_argument("metin"); x.add_argument("--bekle", type=int, default=120)
    x.set_defaults(f=k_mesaj)
    x = alt.add_parser("kod"); x.add_argument("ofis"); x.set_defaults(f=k_kod)
    x = alt.add_parser("aski"); x.add_argument("ofis"); x.add_argument("durum", choices=("al", "kaldir")); x.set_defaults(f=k_aski)
    x = alt.add_parser("deneme"); x.add_argument("ofis"); x.add_argument("durum", choices=("ac", "kapat")); x.set_defaults(f=k_deneme)
    x = alt.add_parser("kullanim"); x.add_argument("ofis"); x.add_argument("--gun"); x.set_defaults(f=k_kullanim)
    x = alt.add_parser("denetim"); x.add_argument("ofis"); x.add_argument("--sonuc"); x.set_defaults(f=k_denetim)
    a = p.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    a.f(a)


if __name__ == "__main__":
    main()

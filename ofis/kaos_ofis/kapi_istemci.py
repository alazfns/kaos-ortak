"""KAOS kapı (gate) ofis istemcisi. Yalnız standart kütüphane. Sözleşme: mimari/MERKEZ-PROTOKOLU.md bölüm 3.

Ofis bilgisayarı kapıya kendisi bağlanır (dışarı giden wss) ve bağlantıyı açık tutar; ofiste port açılmaz.

- Mesaj (`msg`) gelince hemen "ack" yollanır, iş ayrı iş parçacığında `mesaj_geldi(id, metin)` ile yapılır.
- Komut (`cmd`: durdur, devam, iptal ...) mesaj kuyruğunu BEKLEMEZ: kendi iş parçacığında
  `komut_geldi(id, ad, gorev)` ile uygulanır ve "cmd-ack" döner. Uzun bir iş sürerken bile durdurma anında işlenir.
- `olay()` canlı görünüm içindir (bağlantı yoksa atılır); `soyle()` ve cevaplar bağlantı gelene kadar bellekte bekler.
  Kalıcı teslim bu istemcinin işi değildir: mesajın kalıcı kaydı panele ayrıca yazılır (merkez.py).
"""
from __future__ import annotations

import base64
import collections
import email.utils
import hashlib
import hmac
import json
import os
import queue
import random
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

PING_SN = 25.0            # kapı "ping" metnine nesneyi uyandırmadan "pong" döner
SESSIZLIK_SN = 70.0       # bu kadar sürede hiçbir şey gelmezse bağlantı ölü sayılır
BEKLEME_EN_AZ, BEKLEME_EN_COK = 1.0, 30.0
GORULEN_SAKLA = 1000      # yeniden bağlanmada tekrar gelen mesaj iki kez işlenmesin (kalıcı koruma çekirdekte)
BEKLEYEN_EN_COK = 500
EN_BUYUK_CERCEVE = 1 << 20
OLAY_EN_COK = 8 * 1024

MesajIsleyici = Callable[[str, str], "dict | None"]
KomutIsleyici = Callable[[str, str, "str | None"], "tuple[bool, str]"]


def saat_farki_olc(taban_url: str, zaman_asimi: float = 10.0) -> float:
    """Sunucu saati - yerel saat (sn). Ofis bilgisayarının saati yanlışsa imza yine de geçsin diye ölçülür.
    Ölçülemezse 0 döner (yerel saate güvenilir)."""
    u = urllib.parse.urlsplit(taban_url)
    http = urllib.parse.urlunsplit(({"wss": "https", "ws": "http"}.get(u.scheme, u.scheme), u.netloc, "/", "", ""))
    try:
        req = urllib.request.Request(http, method="GET", headers={"User-Agent": "kaos-ofis/1"})
        try:
            with urllib.request.urlopen(req, timeout=zaman_asimi) as r:
                tarih = r.headers.get("Date")
        except urllib.error.HTTPError as h:   # kapı bilinmeyen yola 404 verir; Date başlığı yine gelir
            tarih = h.headers.get("Date")
        if not tarih:
            return 0.0
        return email.utils.parsedate_to_datetime(tarih).timestamp() - time.time()
    except Exception:
        return 0.0


class KapiIstemci:
    def __init__(self, taban_url: str, ofis: str, anahtar: str, nesil: int = 0,
                 mesaj_geldi: MesajIsleyici | None = None, komut_geldi: KomutIsleyici | None = None,
                 baglanti_degisti: Callable[[bool], None] | None = None,
                 log: Callable[[str], None] = print, saat_farki: float | None = None,
                 ekran_geldi: Callable[[bool], None] | None = None):
        u = urllib.parse.urlsplit(taban_url)
        if u.scheme not in ("wss", "ws"):
            raise ValueError("kapı adresi wss:// ya da ws:// olmalı")
        if u.scheme == "ws" and u.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError("şifresiz ws:// yalnız yerel testte kullanılır")
        self.u = u
        self.taban_url = taban_url
        self.ofis = ofis
        self.anahtar = anahtar
        self.nesil = int(nesil)
        self.mesaj_geldi = mesaj_geldi or (lambda _i, _m: None)
        self.komut_geldi = komut_geldi or (lambda _i, _a, _g: (False, "komut işleyici yok"))
        self.baglanti_degisti = baglanti_degisti or (lambda _b: None)
        self.ekran_geldi = ekran_geldi or (lambda _ac: None)   # {"t":"ekran","ac":bool}; bloklamamalı (ekran.py)
        self.log = log
        self.saat_farki = saat_farki            # None: ilk bağlantıda ölçülür
        self.duruyor = threading.Event()
        self.bagli = threading.Event()
        self.reddedildi = 0                     # art arda el sıkışma reddi (iptal edilmiş kimlik belirtisi)
        self._sock: socket.socket | None = None
        self._gonder_kilidi = threading.Lock()
        self._buf = bytearray()
        self._parcalar: list[bytes] = []
        self._gorulen: collections.OrderedDict[str, float] = collections.OrderedDict()
        self._komut_cevabi: collections.OrderedDict[str, dict] = collections.OrderedDict()
        self._isler: queue.Queue[tuple[str, str]] = queue.Queue()
        self._komutlar: queue.Queue[tuple[str, str, str | None]] = queue.Queue()
        self._bekleyen: collections.deque[dict] = collections.deque(maxlen=BEKLEYEN_EN_COK)
        self._bekleyen_kilidi = threading.Lock()

    # ------------------------------------------------------------------ dış arayüz
    def baslat(self) -> None:
        for ad, hedef in (("kapi-baglanti", self._calis), ("kapi-is", self._isci), ("kapi-komut", self._komutcu)):
            threading.Thread(target=hedef, name=ad, daemon=True).start()

    def durdur(self) -> None:
        self.duruyor.set()
        self._kapat()

    def olay(self, tur: str, veri: dict) -> bool:
        """Canlı görünüm olayı. Bağlantı yoksa ya da olay büyükse atılır (kalıcı kayıt panele ayrıca gider)."""
        metin = json.dumps({"t": "evt", "k": tur, "v": veri}, ensure_ascii=False)
        if len(metin.encode("utf-8")) > OLAY_EN_COK or not self.bagli.is_set():
            return False
        try:
            self._ham_gonder(metin)
            return True
        except Exception:
            return False

    def soyle(self, kimlik: str, tur: str, gorev: str | None, metin: str) -> None:
        """Ofisin kendiliğinden yazdığı mesaj (kabul, soru, sonuç). Bağlantı yoksa gelince gider."""
        self._gonder({"t": "say", "id": kimlik, "tur": tur, "gorev": gorev, "text": metin}, sakla=True)

    def kare_gonder(self, nesne: dict) -> bool:
        """Ekran karesi ({"t":"kare",...}). Kalıcı değildir: bağlantı yoksa False döner, bellekte beklemez."""
        if not self.bagli.is_set():
            return False
        try:
            self._ham_gonder(json.dumps(nesne, ensure_ascii=False))
            return True
        except Exception:
            return False

    def durum(self, kimlik: str, durum: str) -> None:
        self._gonder({"t": "status", "id": kimlik, "state": durum}, sakla=False)

    def cevap(self, kimlik: str, metin: str, sonuc: str = "answered") -> None:
        self._gonder({"t": "reply", "id": kimlik, "text": metin or "", "outcome": sonuc}, sakla=True)

    # ------------------------------------------------------------------ bağlantı döngüsü
    def _calis(self) -> None:
        bekleme = BEKLEME_EN_AZ
        while not self.duruyor.is_set():
            try:
                if self.saat_farki is None:
                    self.saat_farki = saat_farki_olc(self.taban_url)
                self._baglan()
                bekleme = BEKLEME_EN_AZ
                self.reddedildi = 0
                self.bagli.set()
                self.baglanti_degisti(True)
                self.log("kapı: bağlandı")
                self._bekleyenleri_gonder()
                self._oku()
            except _Reddedildi as h:
                self.reddedildi += 1
                self.saat_farki = None    # saat kaymış olabilir: bir sonraki denemede yeniden ölç
                if not self.duruyor.is_set():
                    self.log(f"kapı: bağlantı reddedildi ({h}); {bekleme:.0f} sn sonra yeniden")
            except Exception as h:  # ağ, el sıkışma, kopma
                if not self.duruyor.is_set():
                    self.log(f"kapı: bağlantı yok ({type(h).__name__}: {h}); {bekleme:.0f} sn sonra")
            finally:
                if self.bagli.is_set():
                    self.bagli.clear()
                    self.baglanti_degisti(False)
                self._kapat()
            # Rastgele bekleme: bütün ofisler aynı saniyede geri gelmesin.
            self.duruyor.wait(bekleme * (0.5 + random.random()))
            bekleme = min(BEKLEME_EN_COK, bekleme * 2)

    def _baglan(self) -> None:
        ts = int(time.time() + (self.saat_farki or 0.0))
        imza = hmac.new(self.anahtar.encode(), f"{self.ofis}.{ts}".encode(), hashlib.sha256).hexdigest()
        sorgu = {"office": self.ofis, "ts": ts, "sig": imza}
        if self.nesil:
            sorgu["gen"] = self.nesil
        q = urllib.parse.urlencode(sorgu)
        host = self.u.hostname or ""
        tls = self.u.scheme == "wss"
        port = self.u.port or (443 if tls else 80)
        ham = socket.create_connection((host, port), timeout=15)
        sock = ssl.create_default_context().wrap_socket(ham, server_hostname=host) if tls else ham
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        anahtar = base64.b64encode(os.urandom(16)).decode()
        kabul = base64.b64encode(hashlib.sha1((anahtar + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        host_bas = host if self.u.port is None else f"{host}:{port}"
        sock.sendall((
            f"GET /v1/office?{q} HTTP/1.1\r\nHost: {host_bas}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {anahtar}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: kaos-ofis/1\r\n\r\n"
        ).encode())
        cevap = b""
        while b"\r\n\r\n" not in cevap:
            parca = sock.recv(4096)
            if not parca or len(cevap) > 16384:
                sock.close()
                raise ConnectionError("el sıkışma yarım")
            cevap += parca
        bas, _, kalan = cevap.partition(b"\r\n\r\n")
        metin = bas.decode("latin1")
        ilk = metin.split("\r\n")[0]
        if " 101 " not in ilk + " " or kabul not in metin:
            sock.close()
            if " 404 " in ilk + " " or " 403 " in ilk + " ":
                raise _Reddedildi(ilk)
            raise ConnectionError(f"beklenmeyen cevap: {ilk}")
        sock.settimeout(PING_SN)
        self._buf = bytearray(kalan)
        self._parcalar = []
        self._sock = sock

    def _oku(self) -> None:
        son_ping = sessiz = time.monotonic()
        while not self.duruyor.is_set():
            metin = self._al()
            simdi = time.monotonic()
            if metin is not None:
                sessiz = simdi
            elif simdi - sessiz > SESSIZLIK_SN:
                raise ConnectionError("sessiz bağlantı")
            if simdi - son_ping >= PING_SN:
                self._ham_gonder("ping")
                son_ping = simdi
            if metin is None or metin == "pong":
                continue
            try:
                m = json.loads(metin)
            except ValueError:
                continue
            if isinstance(m, dict) and m.get("t") == "ekran":      # kimliksiz çerçeve: ekran izleme aç/kapat
                if isinstance(m.get("ac"), bool):
                    try:
                        self.ekran_geldi(m["ac"])
                    except Exception as h:
                        self.log(f"kapı: ekran işleyici hatası: {h!r}")
                continue
            if not isinstance(m, dict) or not isinstance(m.get("id"), str):
                continue
            if m.get("t") == "msg" and isinstance(m.get("text"), str):
                self._gonder({"t": "ack", "id": m["id"]}, sakla=False)   # ilk iş: "ulaştı"
                if self._gordum(m["id"]):
                    continue                                              # yeniden teslim, işi tekrar yapma
                self._isler.put((m["id"], m["text"]))
            elif m.get("t") == "cmd" and isinstance(m.get("ad"), str):
                onceki = self._komut_cevabi.get(m["id"])
                if onceki is not None:                                    # yeniden teslim: aynı cevabı yinele
                    self._gonder(onceki, sakla=True)
                    continue
                if self._gordum("cmd:" + m["id"]):
                    continue                                              # hâlâ işleniyor
                gorev = m.get("gorev") if isinstance(m.get("gorev"), str) else None
                self._komutlar.put((m["id"], m["ad"], gorev))

    def _gordum(self, kimlik: str) -> bool:
        if kimlik in self._gorulen:
            return True
        self._gorulen[kimlik] = time.time()
        while len(self._gorulen) > GORULEN_SAKLA:
            self._gorulen.popitem(last=False)
        return False

    # ------------------------------------------------------------------ iş parçacıkları
    def _isci(self) -> None:
        while not self.duruyor.is_set():
            try:
                kimlik, metin = self._isler.get(timeout=1)
            except queue.Empty:
                continue
            try:
                r = self.mesaj_geldi(kimlik, metin)
            except Exception as h:
                self.log(f"kapı: mesaj işleyici hatası ({kimlik}): {h!r}")
                r = {"cevap": "Mesaj işlenemedi. Dijital personelin durumunu kontrol edin.", "sonuc": "failed"}
            if not r:
                continue
            if r.get("cevap") is not None:
                self.cevap(kimlik, str(r["cevap"]), "failed" if r.get("sonuc") == "failed" else "answered")
            elif r.get("durum") in ("accepted", "running", "waiting"):
                self.durum(kimlik, r["durum"])

    def _komutcu(self) -> None:
        while not self.duruyor.is_set():
            try:
                kimlik, ad, gorev = self._komutlar.get(timeout=1)
            except queue.Empty:
                continue
            try:
                ok, sonuc = self.komut_geldi(kimlik, ad, gorev)
            except Exception as h:
                self.log(f"kapı: komut işleyici hatası ({ad}): {h!r}")
                ok, sonuc = False, "komut uygulanırken hata oluştu"
            cevap = {"t": "cmd-ack", "id": kimlik, "ok": bool(ok), "sonuc": str(sonuc or "")[:300]}
            self._komut_cevabi[kimlik] = cevap
            while len(self._komut_cevabi) > GORULEN_SAKLA:
                self._komut_cevabi.popitem(last=False)
            self._gonder(cevap, sakla=True)

    # ------------------------------------------------------------------ gönderme
    def _gonder(self, nesne: dict, sakla: bool) -> None:
        try:
            self._ham_gonder(json.dumps(nesne, ensure_ascii=False))
        except Exception:
            if sakla:                         # kaybolmasın: bağlanınca gider
                with self._bekleyen_kilidi:
                    self._bekleyen.append(nesne)

    def _bekleyenleri_gonder(self) -> None:
        with self._bekleyen_kilidi:
            bekleyen = list(self._bekleyen)
            self._bekleyen.clear()
        for nesne in bekleyen:
            self._gonder(nesne, sakla=True)

    def _ham_gonder(self, metin: str) -> None:
        sock = self._sock
        if sock is None:
            raise ConnectionError("bağlı değil")
        yuk = metin.encode("utf-8")
        bas = bytearray([0x81])
        n = len(yuk)
        if n < 126:
            bas.append(0x80 | n)
        elif n < 65536:
            bas.append(0x80 | 126)
            bas += struct.pack("!H", n)
        else:
            bas.append(0x80 | 127)
            bas += struct.pack("!Q", n)
        maske = os.urandom(4)
        bas += maske
        maskeli = bytes(b ^ maske[i & 3] for i, b in enumerate(yuk))
        with self._gonder_kilidi:
            sock.sendall(bytes(bas) + maskeli)

    # ------------------------------------------------------------------ alma
    def _cerceve(self) -> tuple[int, bytes] | None:
        """Tamponda TAM bir çerçeve varsa (ilk bayt, veri) döndürür; yoksa None. Yarım çerçevede tampon
        bozulmaz: soket zaman aşımı araya girse bile akış kaymaz."""
        b = self._buf
        if len(b) < 2:
            return None
        n, i = b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, i = struct.unpack_from("!H", b, 2)[0], 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, i = struct.unpack_from("!Q", b, 2)[0], 10
        if n > EN_BUYUK_CERCEVE:
            raise ConnectionError("çerçeve çok büyük")
        maske = b""
        if b[1] & 0x80:
            if len(b) < i + 4:
                return None
            maske, i = bytes(b[i:i + 4]), i + 4
        if len(b) < i + n:
            return None
        ilk, veri = b[0], bytes(b[i:i + n])
        del b[:i + n]
        if maske:
            veri = bytes(x ^ maske[j & 3] for j, x in enumerate(veri))
        return ilk, veri

    def _al(self) -> str | None:
        """Bir metin mesajı döndürür; soket zaman aşımında None."""
        sock = self._sock
        if sock is None:
            raise ConnectionError("bağlı değil")
        while True:
            c = self._cerceve()
            if c is None:
                try:
                    parca = sock.recv(65536)
                except socket.timeout:
                    return None
                if not parca:
                    raise EOFError("kapı bağlantıyı kapattı")
                self._buf += parca
                continue
            ilk, veri = c
            son, op = ilk & 0x80, ilk & 0x0F
            if op == 0x8:
                raise EOFError("kapı bağlantıyı kapattı")
            if op == 0x9:                                   # ping: aynı yükü maskeli pong olarak geri yolla
                m = os.urandom(4)
                with self._gonder_kilidi:
                    sock.sendall(bytes([0x8A, 0x80 | len(veri)]) + m + bytes(x ^ m[j & 3] for j, x in enumerate(veri)))
                continue
            if op == 0xA:
                continue
            if op in (0x1, 0x0):
                self._parcalar.append(veri)
                if son:
                    metin = b"".join(self._parcalar).decode("utf-8", "replace")
                    self._parcalar = []
                    return metin

    def _kapat(self) -> None:
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


class _Reddedildi(ConnectionError):
    """Kapı el sıkışmayı reddetti (yanlış anahtar, iptal edilmiş nesil, kapatılmış ofis ya da saat farkı)."""

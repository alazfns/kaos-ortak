"""WhatsApp köprüsü bağlayıcısı (dosya kuyruğu protokolü).

Köprü ayrı bir süreçtir (Node + Baileys) ve bizim değildir: biz yalnız onun klasörleriyle konuşuruz.
  agent-inbox\\<zaman>-<id>.json   köprü yazar, SİLMEZ; işlenenleri biz kendi defterimizde tutarız
  agent-outbox\\<ad>.json          biz yazarız; köprü gönderince agent-processed\\sent-<zaman>-<ad>.json yapar
  status.json                     köprünün durumu (state, updated_at)

Kurallar:
- Varsayılan KAPALIDIR. Aynı yetkiliyi dinleyen eski adaptörle birlikte çalıştırılmaz: ikisi de cevap yazar.
- İlk açılışta klasörde duran eski mesajlar işlenmez (başlangıç çizgisi): geçmiş iş yeniden başlatılmaz.
- Grup mesajına hiçbir zaman işlem yapılmaz.
- Dosya adı gönderimin tekillik anahtarıdır: aynı mesaj ikinci kez yazılmaz.

Bu bağlayıcı köprünün devir paketindeki tarifine göre yazıldı ve sahte bir köprü klasörüyle sınandı;
gerçek köprüyle denenmedi.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import time

from .servis_depo import ServisDepo

DURUM_TAZE_SN = 90.0


def son10(numara: str) -> str:
    return re.sub(r"\D", "", numara or "")[-10:]


def _zaman(v) -> float | None:
    """Köprünün yazdığı zaman: saniye, milisaniye ya da ISO metni olabilir."""
    if isinstance(v, (int, float)):
        return float(v) / 1000.0 if v > 1e11 else float(v)
    if isinstance(v, str) and v.strip():
        try:
            return float(v) / 1000.0 if float(v) > 1e11 else float(v)
        except ValueError:
            pass
        try:
            return datetime.datetime.fromisoformat(v.strip().replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


class Kopru:
    def __init__(self, dizin: str, sdb: ServisDepo, yetkililer: list[str], calisma_klasoru: str, log=print):
        self.dizin = dizin
        self.sdb = sdb
        self.calisma = calisma_klasoru
        self.log = log
        # son 10 hane → ayardaki yazılış (çekirdekte gönderen kimliği budur)
        self.yetkili = {son10(y): y for y in yetkililer if len(son10(y)) == 10}
        self._bilinen: set[str] = set()
        if self.sdb.imlec("wa_baslangic") is None:
            self.sdb.imlec_yaz("wa_baslangic", time.time())
        self.baslangic = float(self.sdb.imlec("wa_baslangic"))

    def _yol(self, *p: str) -> str:
        return os.path.join(self.dizin, *p)

    # ---- sağlık
    def durum(self) -> str:
        """hazir | qr | kapali | yok. Köprünün kendi bildirdiği durumdur; mesaj gidip geldiğini kanıtlamaz."""
        try:
            with open(self._yol("status.json"), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return "yok"
        t = _zaman(d.get("updated_at"))
        taze = t is not None and -5.0 <= time.time() - t <= DURUM_TAZE_SN
        durum = str(d.get("state") or "")
        if durum in ("qr", "pairing_code") and taze:
            return "qr"
        return "hazir" if durum == "ready" and taze else "kapali"

    # ---- gelen
    def gelenleri_oku(self) -> list[dict]:
        """İşlenmemiş doğrudan mesajlar: [{kimlik, msg_id, sender, text, attachments}]. Her biri kapıya verildikten
        sonra `islendi(kimlik)` çağrılmalıdır; çağrılmazsa bir sonraki turda yeniden gelir (en az bir kez)."""
        try:
            adlar = sorted(e.name for e in os.scandir(self._yol("agent-inbox")) if e.name.endswith(".json"))
        except OSError:
            return []
        cikti = []
        for ad in adlar:
            if ad in self._bilinen:
                continue
            try:
                with open(self._yol("agent-inbox", ad), encoding="utf-8") as f:
                    m = json.load(f)
            except (OSError, ValueError):
                continue   # yazımı sürüyor olabilir; bir sonraki turda yeniden bakılır
            kimlik = str(m.get("source_id") or m.get("id") or ad)
            if self.sdb.wa_goruldu_mu(kimlik):
                self._bilinen.add(ad)
                continue
            alindi = _zaman(m.get("received_at")) or _zaman(ad.split("-", 1)[0]) or 0.0
            chat = str(m.get("chat_id") or "")
            if alindi < self.baslangic or chat.endswith("@g.us"):
                self._gec(ad, kimlik)   # bağlayıcı açılmadan önceki mesaj ya da grup mesajı
                continue
            telefon = re.sub(r"\D", "", str(m.get("phone") or ""))
            gonderen = self.yetkili.get(son10(telefon), "+" + telefon if telefon else chat or "bilinmeyen")
            dm = m.get("direct_message") if isinstance(m.get("direct_message"), dict) else {}
            metin = str(m.get("body") or dm.get("body") or "")
            if gonderen in self.yetkili.values():
                self.sdb.wa_kisi_yaz(gonderen, telefon, chat)
                ekler = self._ekleri_al(kimlik, m.get("media"))
            else:
                ekler = []   # yetkisiz gönderenin dosyası çalışma klasörüne alınmaz
            cikti.append({"kimlik": kimlik, "dosya": ad, "msg_id": "wa:" + kimlik, "sender": gonderen, "text": metin,
                          "attachments": ekler})
        return cikti

    def _gec(self, ad: str, kimlik: str) -> None:
        self.sdb.wa_goruldu(kimlik)
        self._bilinen.add(ad)

    def islendi(self, mesaj: dict) -> None:
        self._gec(mesaj["dosya"], mesaj["kimlik"])

    def _ekleri_al(self, kimlik: str, medya) -> list[str]:
        """Ekleri çalışma klasörüne kopyalar (köprünün dosyasına dokunulmaz); çalışma klasörüne göre yollar döner."""
        yollar = []
        if not isinstance(medya, list):
            return yollar
        hedef_ad = "gelen/" + hashlib.sha256(kimlik.encode("utf-8")).hexdigest()[:16]
        for i, e in enumerate(medya):
            if not isinstance(e, dict) or not e.get("path"):
                continue
            kaynak = str(e["path"])
            if not os.path.isabs(kaynak):
                kaynak = self._yol(kaynak)
            ad = re.sub(r"[^\w.\-() ]+", "_", os.path.basename(str(e.get("filename") or kaynak)))[:120] or f"ek-{i}"
            hedef = os.path.join(self.calisma, hedef_ad, ad)
            try:
                os.makedirs(os.path.dirname(hedef), exist_ok=True)
                if not os.path.exists(hedef):
                    shutil.copyfile(kaynak, hedef + ".yeni")
                    os.replace(hedef + ".yeni", hedef)
                yollar.append(f"{hedef_ad}/{ad}")
            except OSError as h:
                self.log(f"[köprü] ek alınamadı ({ad}): {h}")
        return yollar

    # ---- giden
    @staticmethod
    def dosya_adi(anahtar: str) -> str:
        return "kaos-" + hashlib.sha256(anahtar.encode("utf-8")).hexdigest()[:24]

    def _gonderildi_mi(self, ad: str) -> bool:
        try:
            return any(e.name.startswith("sent-") and e.name.endswith(f"-{ad}.json")
                       for e in os.scandir(self._yol("agent-processed")))
        except OSError:
            return False

    def gonder(self, gonderen: str, metin: str, anahtar: str) -> str:
        """Mesajı köprünün giden klasörüne bırakır. Dönen değer dosya adıdır (köprü mesaj kimliği vermez).
        Klasöre yazılamazsa OSError: mesaj kesin gitmemiştir, yeniden denenir."""
        ad = self.dosya_adi(anahtar)
        if os.path.exists(self._yol("agent-outbox", ad + ".json")) or self._gonderildi_mi(ad):
            return ad   # aynı anahtar ikinci kez yazılmaz
        kisi = self.sdb.wa_kisi(gonderen) or {}
        telefon = kisi.get("phone") or re.sub(r"\D", "", gonderen)
        if not telefon:
            raise OSError(f"alıcının numarası bilinmiyor: {gonderen}")
        govde = {"phone": telefon, "chat_id": kisi.get("chat_id") or f"{telefon}@s.whatsapp.net", "body": metin}
        os.makedirs(self._yol("agent-outbox"), exist_ok=True)
        gecici = self._yol("agent-outbox", ad + ".yaziliyor")   # .json değil: köprü yarım dosyayı okumaz
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(govde, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(gecici, self._yol("agent-outbox", ad + ".json"))
        return ad

    def sorgula(self, anahtar: str):
        """Teslimi belirsiz mesaj için: True gitmiş, False hiç yazılmamış, None köprü henüz göndermemiş."""
        ad = self.dosya_adi(anahtar)
        if self._gonderildi_mi(ad):
            return True
        return None if os.path.exists(self._yol("agent-outbox", ad + ".json")) else False

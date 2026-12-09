"""Model katmanı: çekirdek modelle yalnız bu sözleşmeyle konuşur (MIMARI.md bölüm 4).

Sağlayıcıya özel her şey sürücünün içinde kalır. Yeni sağlayıcı = yeni sürücü sınıfı.
Döngü her turda bağlamı iş deposundan yeniden kurduğu için istek her zaman tek atımlıktır
(sistem + tek kullanıcı mesajı): sağlayıcıların farklı "araç sonucu" biçimlerine bağımlılık yok.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

GECICI, KOTA, ICERIK, KALICI = "gecici", "kota", "icerik", "kalici"


@dataclass
class Arac:
    ad: str
    aciklama: str
    sema: dict


@dataclass
class Istek:
    profil: str
    sistem: str
    mesaj: str
    araclar: list[Arac] = field(default_factory=list)
    en_fazla_cikti: int = 2048
    zaman_asimi: float = 120.0
    etiket: dict = field(default_factory=dict)   # {"gorev", "adim"}: yalnız KAOS model geçidine başlık olarak gider


@dataclass
class AracCagrisi:
    ad: str
    girdi: dict
    cagri_id: str = ""


@dataclass
class Kullanim:
    saglayici: str = ""
    model: str = ""
    giris: int = 0
    onbellek: int = 0
    cikis: int = 0
    # Önbelleğe YAZILAN (cache write / creation) belirteç. Anlam sağlayıcıya göre değişir:
    #   Anthropic: giris yalnız önbellek dışı girdi; onbellek (okuma) ve yazma ayrı, üçü birbirinden bağımsız toplanır.
    #   OpenAI uyumlu: giris toplam girdidir, onbellek ve yazma onun içinde sayılır.
    yazma: int = 0


def _say(v) -> int:
    """Sağlayıcı alanını güvenle tamsayıya çevirir (yok, boş ya da bozuksa 0; eksi değer sayılmaz)."""
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


@dataclass
class Cevap:
    metin: str = ""
    cagrilar: list[AracCagrisi] = field(default_factory=list)
    kullanim: Kullanim = field(default_factory=Kullanim)
    yazma_izni: bool = True  # onaysız yedek modelden gelen cevapta yazma yapılmaz


class ModelHatasi(Exception):
    def __init__(self, sinif: str, aciklama: str):
        super().__init__(f"{sinif}: {aciklama}")
        self.sinif = sinif
        self.aciklama = aciklama


class Surucu:
    saglayici = "?"
    model = "?"
    # Yedek olarak kullanıldığında programa yazma kararı verebilir mi? Yalnız kendi kabul testlerinden
    # geçmiş yedekte True yapılır (değerlendirme: yedek yalnız yan etkisiz adımlarda).
    yedekte_yazabilir = False

    def cagir(self, istek: Istek) -> Cevap:  # pragma: no cover - arayüz
        raise NotImplementedError


class ModelKatmani:
    """Profil → [ana sürücü, yedek, ...]. Yedeğe yalnız geçici ve kota hatalarında geçilir."""

    def __init__(self, profiller: dict[str, list[Surucu]], olay: Callable[[str], None] | None = None):
        self.profiller = profiller
        self.olay = olay or (lambda _m: None)

    def cagir(self, istek: Istek) -> Cevap:
        zincir = self.profiller.get(istek.profil) or self.profiller.get("muhakeme")
        if not zincir:
            raise ModelHatasi(KALICI, f"profil tanımsız: {istek.profil}")
        son: ModelHatasi | None = None
        for i, s in enumerate(zincir):
            try:
                c = s.cagir(istek)
                # Aynı modele başka yoldan ulaşmak (ör. merkez geçidi düşünce doğrudan sağlayıcı)
                # model değişikliği değildir; yazma izni sürer. Farklı model ancak onaylıysa yazar.
                ayni_model = getattr(s, "model_kimligi", s.model) == getattr(zincir[0], "model_kimligi", zincir[0].model)
                c.yazma_izni = (i == 0) or ayni_model or bool(getattr(s, "yedekte_yazabilir", False))
                if i > 0:
                    self.olay(f"yedek model kullanıldı: {s.saglayici}/{s.model} ({son.sinif if son else ''})")
                return c
            except ModelHatasi as h:
                son = h
                if h.sinif not in (GECICI, KOTA):
                    raise
        assert son is not None
        raise son


# --------------------------------------------------------------------------- sürücüler

def _post(url: str, govde: dict, basliklar: dict, zaman_asimi: float) -> dict:
    veri = json.dumps(govde).encode("utf-8")
    req = urllib.request.Request(url, data=veri, method="POST",
                                 # İstemci adı şart: Cloudflare, Python'un varsayılan adını 403 (hata 1010) ile reddeder.
                                 headers={"Content-Type": "application/json", "User-Agent": "kaos-cekirdek/1", **basliklar})
    try:
        with urllib.request.urlopen(req, timeout=zaman_asimi) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        govde_metni = e.read().decode("utf-8", "replace")[:500]
        if e.code == 429:
            raise ModelHatasi(KOTA, f"HTTP 429 {govde_metni}")
        if e.code >= 500 or e.code == 408:
            raise ModelHatasi(GECICI, f"HTTP {e.code} {govde_metni}")
        if e.code in (401, 402, 403):
            raise ModelHatasi(KOTA if e.code == 402 else KALICI, f"HTTP {e.code} {govde_metni}")
        raise ModelHatasi(KALICI, f"HTTP {e.code} {govde_metni}")
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
        raise ModelHatasi(GECICI, f"bağlantı: {e}")
    except json.JSONDecodeError as e:
        raise ModelHatasi(GECICI, f"bozuk cevap: {e}")


def _girdi_coz(ham) -> dict:
    if isinstance(ham, dict):
        return ham
    try:
        v = json.loads(ham or "{}")
        return v if isinstance(v, dict) else {"_ham": v}
    except json.JSONDecodeError:
        return {"_ham": ham}


class OpenAIUyumlu(Surucu):
    """OpenAI /chat/completions biçimi: OpenAI, DeepSeek, OpenRouter, Gemini'nin OpenAI uyumlu ucu,
    Groq, vLLM, Ollama ve ileride KAOS model geçidi."""

    def __init__(self, taban_url: str, anahtar: str, model: str, saglayici: str = "openai-uyumlu",
                 ek_basliklar: dict | None = None, etiket_basliklari: bool = False):
        self.taban_url = taban_url.rstrip("/")
        self.anahtar = anahtar
        self.model = model
        self.saglayici = saglayici
        self.ek_basliklar = ek_basliklar or {}
        # Görev/adım kimliği yalnız kendi geçidimize gider (sayaç makbuzu için); üçüncü taraf sağlayıcıya gitmez.
        self.etiket_basliklari = etiket_basliklari

    def cagir(self, istek: Istek) -> Cevap:
        govde: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": istek.sistem},
                         {"role": "user", "content": istek.mesaj}],
            "max_tokens": istek.en_fazla_cikti,
        }
        if istek.araclar:
            govde["tools"] = [{"type": "function", "function": {
                "name": a.ad, "description": a.aciklama, "parameters": a.sema}} for a in istek.araclar]
        basliklar = {"Authorization": f"Bearer {self.anahtar}", **self.ek_basliklar}
        if self.etiket_basliklari:
            for alan, baslik in (("gorev", "X-KAOS-Gorev"), ("adim", "X-KAOS-Adim")):
                if istek.etiket.get(alan) not in (None, ""):
                    basliklar[baslik] = str(istek.etiket[alan])[:64]
        r = _post(self.taban_url + "/chat/completions", govde, basliklar, istek.zaman_asimi)
        try:
            msg = r["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise ModelHatasi(GECICI, f"beklenmeyen cevap: {str(r)[:300]}")
        cagrilar = [AracCagrisi(ad=tc["function"]["name"], girdi=_girdi_coz(tc["function"].get("arguments")),
                                cagri_id=tc.get("id", ""))
                    for tc in (msg.get("tool_calls") or []) if tc.get("function")]
        u = r.get("usage") or {}
        det = u.get("prompt_tokens_details") if isinstance(u.get("prompt_tokens_details"), dict) else {}
        # Okunan önbellek: OpenAI/Gemini uyumlu `cached_tokens`; DeepSeek tipi `prompt_cache_hit_tokens`.
        # Yazılan önbellek: OpenRouter tipi `cache_write_tokens`, Anthropic tipi `cache_creation_input_tokens`
        # (yalnız sağlayıcı bildirirse; bildirmeyen sağlayıcıda 0, uydurma yok).
        return Cevap(metin=msg.get("content") or "", cagrilar=cagrilar,
                     kullanim=Kullanim(self.saglayici, r.get("model") or self.model,
                                       _say(u.get("prompt_tokens")),
                                       _say(det.get("cached_tokens") or u.get("prompt_cache_hit_tokens")),
                                       _say(u.get("completion_tokens")),
                                       _say(det.get("cache_write_tokens") or det.get("cache_creation_input_tokens")
                                            or u.get("cache_creation_input_tokens"))))


class Anthropic(Surucu):
    """Anthropic Messages API (Claude)."""

    def __init__(self, anahtar: str, model: str, taban_url: str = "https://api.anthropic.com"):
        self.anahtar = anahtar
        self.model = model
        self.taban_url = taban_url.rstrip("/")
        self.saglayici = "anthropic"

    def cagir(self, istek: Istek) -> Cevap:
        govde: dict = {
            "model": self.model,
            "system": istek.sistem,
            "messages": [{"role": "user", "content": istek.mesaj}],
            "max_tokens": istek.en_fazla_cikti,
        }
        if istek.araclar:
            govde["tools"] = [{"name": a.ad, "description": a.aciklama, "input_schema": a.sema}
                              for a in istek.araclar]
        basliklar = {"x-api-key": self.anahtar, "anthropic-version": "2023-06-01"}
        r = _post(self.taban_url + "/v1/messages", govde, basliklar, istek.zaman_asimi)
        if r.get("type") == "error":
            raise ModelHatasi(GECICI, str(r.get("error"))[:300])
        metin, cagrilar = [], []
        for b in r.get("content") or []:
            if b.get("type") == "text":
                metin.append(b.get("text", ""))
            elif b.get("type") == "tool_use":
                cagrilar.append(AracCagrisi(ad=b["name"], girdi=_girdi_coz(b.get("input")), cagri_id=b.get("id", "")))
        u = r.get("usage") or {}
        return Cevap(metin="\n".join(metin), cagrilar=cagrilar,
                     kullanim=Kullanim("anthropic", r.get("model") or self.model,
                                       _say(u.get("input_tokens")),
                                       _say(u.get("cache_read_input_tokens")),
                                       _say(u.get("output_tokens")),
                                       _say(u.get("cache_creation_input_tokens"))))


class SahteModel(Surucu):
    """Test sürücüsü. `senaryo` her çağrıda (istek) -> Cevap döndüren bir fonksiyon
    ya da sırayla verilecek Cevap/ModelHatasi listesidir."""

    def __init__(self, senaryo, ad: str = "sahte"):
        self.senaryo = senaryo
        self.saglayici = "sahte"
        self.model = ad
        self.istekler: list[Istek] = []

    def cagir(self, istek: Istek) -> Cevap:
        self.istekler.append(istek)
        if callable(self.senaryo):
            c = self.senaryo(istek)
        else:
            if not self.senaryo:
                c = Cevap(metin="(senaryo bitti)")
            else:
                c = self.senaryo.pop(0)
        if isinstance(c, ModelHatasi):
            raise c
        c.kullanim = Kullanim("sahte", self.model, len(istek.mesaj) // 4, 0, 10)
        return c


def cagri(ad: str, **girdi) -> AracCagrisi:
    return AracCagrisi(ad=ad, girdi=girdi)

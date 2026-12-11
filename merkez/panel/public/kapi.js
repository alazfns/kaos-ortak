// Kapı (kaos-gate) tarayıcı istemcisi. kaos-gate/panel/gate-chat.js'den uyarlandı:
// - bilet panelden alınır (POST /api/ofisler/{id}/bilet), her bağlanışta yenisi;
// - mesaj ("send") ve acil komut ("cmd") için ayrı giden kutusu: bağlantı yokken yazılan kaybolmaz,
//   bağlanınca aynı kimlikle yeniden gider (kapı ve ofis kimlikten tekilleştirir);
// - bağlantı durumu dürüst bildirilir: baglaniyor | bagli | yeniden | kopuk | yok (kapı yapılandırılmamış).
// Yoklama yoktur: veri yalnız kapıdan gelen olayla akar; 25 sn'de bir "ping" yalnız bağlantıyı canlı tutar.

import {api, ApiHatasi} from './api.js';

const KOPUK_ESIGI = 3;

export class KapiIstemcisi {
  constructor({ofis, olay, durum}) {
    this.ofis = ofis;
    this.olay = olay;
    this.durumBildir = durum;
    this.durum = 'baglaniyor';
    this.ws = null;
    this.mesajKutusu = new Map();
    this.komutKutusu = new Map();
    this.geri = 500;
    this.basarisiz = 0;
    this.dur = false;
    this.zamanlayici = null;
    this.hicBaglanmadi = true;
    this.uyan = () => {
      if (!this.dur && !document.hidden && (!this.ws || this.ws.readyState > 1)) this.simdiBaglan();
    };
  }

  baslat() {
    this.dur = false;
    window.addEventListener('online', this.uyan);
    document.addEventListener('visibilitychange', this.uyan);
    this.baglan();
  }

  durdur() {
    this.dur = true;
    clearTimeout(this.zamanlayici);
    clearInterval(this.ping);
    window.removeEventListener('online', this.uyan);
    document.removeEventListener('visibilitychange', this.uyan);
    try {
      this.ws?.close(1000, 'sekme');
    } catch {
      /* kapalı */
    }
  }

  /** Mesaj gönderir; kimliği döndürür. Bağlantı yoksa kutuda bekler. */
  gonder(metin, id = crypto.randomUUID()) {
    this.mesajKutusu.set(id, metin);
    this.bosalt();
    return id;
  }

  /** Acil komut. Bağlıysa hemen gider; değilse kutuda bekler (kalp atışı yolu ayrıca paneldedir). */
  komut(id, ad, gorev) {
    this.komutKutusu.set(id, {ad, gorev: gorev ?? null});
    this.bosalt();
    return this.ws?.readyState === 1;
  }

  /** Ekran izleme isteği (aç/yenile ya da kapat). Kutuda bekletilmez: bağlantı yoksa false döner. */
  ekran(ac) {
    if (this.ws?.readyState !== 1) return false;
    this.ws.send(JSON.stringify({t: 'ekran', ac: !!ac}));
    return true;
  }

  durumYaz(d) {
    if (this.durum === d) return;
    this.durum = d;
    this.durumBildir(d);
  }

  simdiBaglan() {
    clearTimeout(this.zamanlayici);
    this.geri = 500;
    this.baglan();
  }

  async baglan() {
    if (this.dur) return;
    if (this.ws && this.ws.readyState <= 1) return;
    this.durumYaz(this.hicBaglanmadi && this.basarisiz === 0 ? 'baglaniyor' : this.basarisiz >= KOPUK_ESIGI ? 'kopuk' : 'yeniden');
    let b;
    try {
      b = await api(`/ofisler/${this.ofis}/bilet`, {yontem: 'POST'});
    } catch (e) {
      if (e instanceof ApiHatasi && (e.durum === 401 || e.durum === 404)) return this.durumYaz('yok');
      return this.tekrar();
    }
    if (!b?.url || !b?.bilet) return this.durumYaz('yok');
    if (this.dur) return;
    let ws;
    try {
      ws = new WebSocket(`${b.url.replace(/\/+$/, '')}/v1/owner?t=${encodeURIComponent(b.bilet)}`);
    } catch {
      return this.tekrar();
    }
    this.ws = ws;
    ws.onopen = () => {
      this.geri = 500;
      this.basarisiz = 0;
      const ilk = this.hicBaglanmadi;
      this.hicBaglanmadi = false;
      this.durumYaz('bagli');
      clearInterval(this.ping);
      this.ping = setInterval(() => ws.readyState === 1 && ws.send('ping'), 25000);
      this.olay({t: 'baglandi', ilk});
      this.bosalt();
    };
    ws.onmessage = ev => {
      if (ev.data === 'pong') return;
      let e;
      try {
        e = JSON.parse(ev.data);
      } catch {
        return;
      }
      if (e.t === 'status' || e.t === 'reply') this.mesajKutusu.delete(e.id);
      if (e.t === 'cmd-status') this.komutKutusu.delete(e.id);
      if (e.t === 'hello') {
        for (const id of e.pending ?? []) this.mesajKutusu.delete(id);
        for (const c of e.cmds ?? []) this.komutKutusu.delete(c?.id ?? c);
      }
      this.olay(e);
    };
    ws.onclose = () => {
      clearInterval(this.ping);
      if (this.ws === ws) this.ws = null;
      if (this.dur) return;
      this.basarisiz++;
      this.olay({t: 'koptu'});
      this.tekrar();
    };
    ws.onerror = () => {
      try {
        ws.close();
      } catch {
        /* kapalı */
      }
    };
  }

  bosalt() {
    const ws = this.ws;
    if (ws?.readyState !== 1) return;
    for (const [id, {ad, gorev}] of this.komutKutusu) ws.send(JSON.stringify({t: 'cmd', id, ad, gorev}));
    for (const [id, text] of this.mesajKutusu) ws.send(JSON.stringify({t: 'send', id, text}));
  }

  tekrar() {
    if (this.dur) return;
    this.durumYaz(this.hicBaglanmadi && this.basarisiz < KOPUK_ESIGI ? 'baglaniyor' : this.basarisiz >= KOPUK_ESIGI ? 'kopuk' : 'yeniden');
    const bekle = this.geri * (0.5 + Math.random());
    this.geri = Math.min(15000, this.geri * 2);
    clearTimeout(this.zamanlayici);
    this.zamanlayici = setTimeout(() => this.baglan(), document.hidden ? Math.max(bekle, 30000) : bekle);
  }
}

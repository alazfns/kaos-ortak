// OfisKayit: ofis başına bir Durable Object. Cihaz, durum, görevler, adımlar, olaylar, mesajlar, komutlar,
// kullanım sayaçları ve kapı/model geçidine yönetim bildirimleri. Ofisler arası yalıtım yapıdan gelir:
// her ofisin verisi yalnız kendi nesnesinin SQLite deposundadır.

import {DurableObject} from 'cloudflare:workers';
import {
  type Env,
  type Json,
  type JsonNesne,
  UUID_RE,
  dec,
  hmacHex,
  imlecOku,
  imlecYaz,
  istanbulGun,
  metin,
  sabitEsit,
  sayi,
  sha256hex,
  simdi,
  unixSn,
  type Uzak,
} from './ortak';
import type {Dizin} from './dizin';
import {fiyatlariOku, tutarHesapla, type TutarNedeni} from './fiyat';
import {type Hedef, YONETIM_YOLU, yonetimCagir, yonetimYapilandirildi} from './yonetim';

// Var olan depolara sonradan eklenen sütunlar (CREATE TABLE IF NOT EXISTS var olan tabloya sütun eklemez).
const EK_SUTUNLAR: Array<[string, string, string]> = [
  ['gorevler', 'yazma', 'INTEGER NOT NULL DEFAULT 0'],
  ['kullanim', 'yazma', 'INTEGER NOT NULL DEFAULT 0'],
];

const SEMA = `
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS gorevler (id TEXT PRIMARY KEY, durum TEXT, kanal TEXT, tur TEXT, olusturma INTEGER,
  guncelleme INTEGER NOT NULL DEFAULT 0, model_cagri INTEGER NOT NULL DEFAULT 0, arac_cagri INTEGER NOT NULL DEFAULT 0,
  kalem TEXT, notu TEXT, giris INTEGER NOT NULL DEFAULT 0, onbellek INTEGER NOT NULL DEFAULT 0, cikis INTEGER NOT NULL DEFAULT 0,
  kullanim_cagri INTEGER NOT NULL DEFAULT 0, bilinmeyen INTEGER NOT NULL DEFAULT 0, son_adim INTEGER, yazma INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS gorevler_g ON gorevler(guncelleme DESC, id);
CREATE TABLE IF NOT EXISTS adimlar (gorev TEXT NOT NULL, n INTEGER NOT NULL, zaman INTEGER, kaynak TEXT, araclar TEXT, PRIMARY KEY (gorev, n));
CREATE TABLE IF NOT EXISTS olaylar (sira INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, tur TEXT, gorev TEXT, zaman INTEGER, alindi INTEGER);
CREATE TABLE IF NOT EXISTS mesajlar (sira INTEGER PRIMARY KEY AUTOINCREMENT, anahtar TEXT UNIQUE NOT NULL, yon TEXT NOT NULL, tur TEXT,
  gorev TEXT, metin TEXT NOT NULL, zaman INTEGER NOT NULL, alindi INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS komutlar (id TEXT PRIMARY KEY, ad TEXT NOT NULL, gorev TEXT, durum TEXT NOT NULL, kaynak TEXT NOT NULL,
  olusturma INTEGER NOT NULL, iletim TEXT, iletim_zaman INTEGER, sonuc TEXT, sonuc_zaman INTEGER);
CREATE INDEX IF NOT EXISTS komutlar_o ON komutlar(olusturma);
CREATE TABLE IF NOT EXISTS kullanim (gun TEXT NOT NULL, model TEXT NOT NULL, profil TEXT NOT NULL, saglayici TEXT,
  cagri INTEGER NOT NULL DEFAULT 0, giris INTEGER NOT NULL DEFAULT 0, onbellek INTEGER NOT NULL DEFAULT 0,
  cikis INTEGER NOT NULL DEFAULT 0, bilinmeyen INTEGER NOT NULL DEFAULT 0, yazma INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (gun, model, profil));
CREATE TABLE IF NOT EXISTS adim_belirteci (gorev TEXT NOT NULL, n INTEGER NOT NULL, cagri INTEGER NOT NULL DEFAULT 0,
  giris INTEGER NOT NULL DEFAULT 0, onbellek INTEGER NOT NULL DEFAULT 0, yazma INTEGER NOT NULL DEFAULT 0,
  cikis INTEGER NOT NULL DEFAULT 0, bilinmeyen INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (gorev, n));
CREATE TABLE IF NOT EXISTS islemler (sira INTEGER PRIMARY KEY AUTOINCREMENT, tur TEXT NOT NULL, zaman INTEGER NOT NULL, surum INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS denetimler (gorev TEXT PRIMARY KEY, sonuc TEXT NOT NULL, iddia TEXT, bulgular TEXT, kalem TEXT,
  zaman INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS denetimler_z ON denetimler(zaman DESC);
CREATE TABLE IF NOT EXISTS denetim_kaydi (sira INTEGER PRIMARY KEY AUTOINCREMENT, gorev TEXT NOT NULL, sonuc TEXT NOT NULL, iddia TEXT,
  bulgular TEXT, zaman INTEGER NOT NULL, alindi INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tetikler (sira INTEGER PRIMARY KEY AUTOINCREMENT, gorev TEXT NOT NULL, hukum TEXT NOT NULL, eylem TEXT NOT NULL,
  deneme INTEGER NOT NULL DEFAULT 0, en_fazla INTEGER NOT NULL DEFAULT 0, sonuc TEXT NOT NULL, kaynak TEXT NOT NULL,
  zaman INTEGER NOT NULL, alindi INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS tetikler_g ON tetikler(gorev, sira DESC);
CREATE TABLE IF NOT EXISTS senkron (hedef TEXT PRIMARY KEY, surum INTEGER NOT NULL DEFAULT 0, iletilen INTEGER NOT NULL DEFAULT 0,
  deneme INTEGER NOT NULL DEFAULT 0, son_hata TEXT, son_deneme INTEGER, sonraki INTEGER);
`;

/** Saklama sınırları (README'de yazılı). Eşik aşılınca sınıra kadar budanır; her yazmada budanmaz. */
export const SAKLAMA = {
  gorev: 500, adim: 300, olay: 2000, mesaj: 500, komut: 300, islem: 100, kullanimGun: 120, adimBelirteci: 1000,
  denetim: 1000, denetimKaydi: 5000, tetik: 5000,
};
/** Denetçinin hükümleri (cekirdek/kaos_cekirdek/denetci.py). */
export const DENETIM_SONUCLARI = ['bitti', 'supheli', 'eksik', 'takildi', 'geciken', 'iptal'] as const;
/** Tetikçinin eylemleri, sonuçları ve tetiklemenin kaynağı (cekirdek/kaos_cekirdek/tetikci.py). */
const TETIK_EYLEMLERI = ['surdur', 'dogrulat', 'hatirlat', 'yok'] as const;
export const TETIK_SONUCLARI = ['yapildi', 'tavan', 'vazgecti', 'uygun_degil'] as const;
const TETIK_KAYNAKLARI = ['otomatik', 'panel', 'yerel'] as const;
const BULGU_RE = /^[a-z_]{1,40}$/;
const BUDAMA_PAYI = 1.1;
/** Tam budama en çok saatte bir koşar. Arada sıra numaralı tablolar ve görev başına adım tabloları, yazıldıkları istekte
 *  ucuz ölçüyle (MAX - MIN, dizinden iki satır) denetlenir; görev, denetim ve komut tablosu yeni satır sayısı bu borca
 *  ulaşınca beklemeden budanır. Böylece hiçbir tablo sınırının %10 fazlasından ve bir saatlik girişten çok büyümez. */
const BUDAMA_ARALIGI_SN = 3600;
const BUDAMA_BORCU = 50;
/** Tekilleştirme satırı yazılmayan olay türleri: ikinci kez işlenmeleri zararsızdır (eş-güçlü). `gorev` güncelleme zamanıyla
 *  yukarı-yazar (eski ya da aynı özet aynı satırı verir), `adim` aynı `n`'i bir kez ekler. Kullanım, komut, denetim, tetik,
 *  tanı ve bilinmeyen türler satır yazar: onlarda tekrar çift sayım ya da eski değerle ezme olurdu. */
const TEKIL_SATIRSIZ = new Set(['gorev', 'adim']);

/** Bir olay isteğinin dokunduğu yerler: budama ve etkin iş sayımı yalnız bunlara bakar. */
type Iz = {tablolar: Set<string>; adim: Set<string>; belirtec: Set<string>; etkinKirli: boolean; borc: number};
const yeniIz = (...tablolar: string[]): Iz => ({tablolar: new Set(tablolar), adim: new Set(), belirtec: new Set(), etkinKirli: false, borc: 0});
const SIRA_SINIRI: Record<string, number> = {
  olaylar: SAKLAMA.olay, mesajlar: SAKLAMA.mesaj, islemler: SAKLAMA.islem, denetim_kaydi: SAKLAMA.denetimKaydi, tetikler: SAKLAMA.tetik,
};

export const GOREV_DURUMLARI = [
  'received', 'accepted', 'running', 'waiting_information', 'waiting_external', 'paused_by_user',
  'verification_required', 'stuck', 'cancelled', 'completed', 'partially_completed',
] as const;
export const BITMIS = ['cancelled', 'completed', 'partially_completed'];
const ETKIN = GOREV_DURUMLARI.filter(d => !BITMIS.includes(d));

export const KOMUTLAR = [
  'ofis_durdur', 'ofis_devam', 'gorev_duraklat', 'gorev_devam', 'gorev_iptal', 'tani', 'tetikci_ac', 'tetikci_kapat', 'gorev_tetikle',
  'ekran_izin_ac', 'ekran_izin_kapat',
] as const;
const KOMUT_OMRU_SN = 24 * 3600;
const IMZA_PENCERE_SN = 300;
const CEVRIMICI_SN = 11 * 60; // iki kalp atışı kaçarsa çevrimdışı
const GERI_CEKILME_SN = [60, 300, 900, 3600, 6 * 3600];

const KIMLIK_RE = /^[A-Za-z0-9._:-]{1,100}$/;
const GOREV_RE = /^[A-Za-z0-9._:-]{1,64}$/;

const DURUM_DEGERLERI: Record<string, readonly string[]> = {
  kapi: ['bagli', 'kopuk'],
  whatsapp: ['hazir', 'qr', 'kapali', 'yok'],
  model: ['hazir', 'hata', 'bilinmiyor'],
  masaustu: ['var', 'yok'],
  personel: ['calisiyor', 'durduruldu'],
  tetikci: ['acik', 'kapali'],
};
const MUHASEBE_DURUMLARI = ['hazir', 'oturum_yok', 'bilinmiyor'];
const ARAC_HALLERI = ['completed', 'in_progress', 'retryable_error', 'blocked', 'outcome_unknown'];
const KAYNAKLAR = ['model', 'recete', 'yoklama'];

export type CihazBilgisi = {ad: string | null; isletim: string | null; surum: string | null; makine?: string | null};
/** Bilgisayarın izi: SHA-256, 64 onaltılık karakter (ofis/kaos_ofis/makine.py). */
export const MAKINE_RE = /^[0-9a-f]{64}$/;
export type EsleCevabi = {
  ofis: string; ad: string; nesil: number;
  gate: {url: string | null; anahtar: string | null};
  model: {url: string | null; belirtec: string | null};
  panel: {url: string; anahtar: string};
  /** Yönetici bu ofisi deneme ofisi diye işaretlediyse true: ofis yalnız sabit deneme aracını ve ortak kuralları açar. */
  deneme: boolean;
};
export type CihazCevabi = {durum: number; govde: JsonNesne | null; basliklar?: Record<string, string>};

type GorevSatiri = {
  id: string; durum: string | null; kanal: string | null; tur: string | null; olusturma: number | null; guncelleme: number;
  model_cagri: number; arac_cagri: number; kalem: string | null; notu: string | null; giris: number; onbellek: number;
  cikis: number; kullanim_cagri: number; bilinmeyen: number; son_adim: number | null; yazma: number;
};
type BelirtecSatiri = {n: number; cagri: number; giris: number; onbellek: number; yazma: number; cikis: number; bilinmeyen: number};
function belirtecJson(b: BelirtecSatiri | undefined): JsonNesne | null {
  return b ? {giris: b.giris, onbellek: b.onbellek, yazma: b.yazma, cikis: b.cikis, cagri: b.cagri, bilinmeyen: b.bilinmeyen} : null;
}
type KomutSatiri = {
  id: string; ad: string; gorev: string | null; durum: string; kaynak: string; olusturma: number; iletim: string | null;
  iletim_zaman: number | null; sonuc: string | null; sonuc_zaman: number | null;
};
type SenkronSatiri = {hedef: string; surum: number; iletilen: number; deneme: number; son_hata: string | null; son_deneme: number | null; sonraki: number | null};

function kisalt(v: unknown, n: number): string | null {
  return typeof v === 'string' && v.length ? v.slice(0, n) : null;
}

/** Tanı özeti: yalnız sayı, evet/hayır ve kısa sözcük; iç içe en çok bir düzey. */
function taniTemizle(v: unknown, derinlik = 0): Json {
  if (typeof v === 'number' && Number.isFinite(v)) return v;
  if (typeof v === 'boolean' || v === null) return v;
  if (typeof v === 'string') return v.slice(0, 40);
  if (derinlik < 2 && v && typeof v === 'object' && !Array.isArray(v)) {
    const o: JsonNesne = {};
    for (const [k, x] of Object.entries(v).slice(0, 60)) if (/^[\w.-]{1,40}$/.test(k)) o[k] = taniTemizle(x, derinlik + 1);
    return o;
  }
  return null;
}

export class OfisKayit extends DurableObject<Env> {
  private sql: SqlStorage;
  private kurulu: boolean | undefined;
  private m: Map<string, Json> | undefined;
  private senkronSuruyor: Promise<void> | null = null;
  private sonOzet = '';
  /** Son tam budamadan beri eklenen görev / denetim / komut satırı (bellekte; nesne uyuyunca sıfırlanır, saatlik budama kalır). */
  private budamaBorcu = 0;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
  }

  // ---------- temel ----------

  /** Ofis kurulmamışsa şema da yaratılmaz: rastgele kimlikle gelen istek depo açtırmaz. */
  private hazir(): boolean {
    if (this.kurulu === undefined) {
      this.kurulu = this.sql.exec("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'").toArray().length > 0;
      if (this.kurulu) this.semaKur(); // yeni sürümde eklenen tablolar ve sütunlar için
    }
    return this.kurulu;
  }

  private meta(): Map<string, Json> {
    if (!this.m) {
      this.m = new Map();
      for (const r of this.sql.exec<{k: string; v: string}>('SELECT k, v FROM meta')) this.m.set(r.k, JSON.parse(r.v) as Json);
    }
    return this.m;
  }

  private al<T extends Json>(k: string, varsayilan: T): T {
    const v = this.meta().get(k);
    return (v === undefined ? varsayilan : v) as T;
  }

  /** Değer değişmediyse yazılmaz (kalpte aynı durum, sayılar, sürüm her seferinde yeniden yazılmasın). */
  private koy(k: string, v: Json) {
    const onceki = this.meta().get(k);
    if (onceki !== undefined && JSON.stringify(onceki) === JSON.stringify(v)) return;
    this.meta().set(k, v);
    this.sql.exec('INSERT INTO meta (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v', k, JSON.stringify(v));
  }

  private get id(): string {
    return this.al('id', '');
  }

  async programYaz(program: string): Promise<void> {
    if (!this.hazir()) return;
    this.koy('program', program);
  }

  private semaKur() {
    this.sql.exec(SEMA);
    for (const [tablo, ad, tip] of EK_SUTUNLAR) {
      const var_ = this.sql.exec<{name: string}>(`PRAGMA table_info(${tablo})`).toArray().some(r => r.name === ad);
      if (!var_) this.sql.exec(`ALTER TABLE ${tablo} ADD COLUMN ${ad} ${tip}`);
    }
  }

  async kur(id: string, ad: string, program: string, olusturma: number): Promise<void> {
    this.semaKur();
    this.kurulu = true;
    this.m = undefined;
    if (this.al('id', '')) return;
    this.koy('id', id);
    this.koy('ad', ad);
    this.koy('program', program);
    this.koy('olusturma', olusturma);
    this.koy('nesil', 0);
    this.koy('nesil_min', 1);
    this.koy('askida', false);
    this.koy('surum_sayac', 0);
    for (const h of ['kapi', 'model']) this.sql.exec('INSERT OR IGNORE INTO senkron (hedef) VALUES (?)', h);
    await this.ozetGonder();
  }

  // ---------- eşleştirme ve kimlik ----------

  /** Yeni cihaz nesli açar ve cihaza verilecek anahtarları döndürür. Önceki nesil bununla geçersiz olur. */
  async esle(cihaz: CihazBilgisi, panelUrl: string): Promise<EsleCevabi | null> {
    if (!this.hazir() || !this.id) return null;
    const nesil = Math.max(this.al('nesil', 0) + 1, this.al('nesil_min', 1));
    this.koy('nesil', nesil);
    this.koy('nesil_min', nesil);
    this.koy('cihaz', {...cihaz, makine: cihaz.makine ?? null, eslesme: simdi(), nesil, iptal: null});
    this.koy('makine_red', null);
    this.koy('son_kalp', null);
    this.koy('durum', null);
    this.islemEkle('esleme');
    this.ctx.waitUntil(this.senkronDene(true));
    await this.ozetGonder();
    const ofis = this.id;
    const e = this.env;
    return {
      ofis,
      ad: this.al('ad', ''),
      nesil,
      gate: {
        url: e.GATE_URL || null,
        anahtar: e.GATE_SECRET ? await hmacHex(e.GATE_SECRET, `office:${ofis}:${nesil}`) : null,
      },
      model: {
        url: e.MODEL_URL || null,
        belirtec: e.MODEL_SECRET ? `${ofis}.${nesil}.${await hmacHex(e.MODEL_SECRET, `model:${ofis}:${nesil}`)}` : null,
      },
      panel: {url: panelUrl, anahtar: await hmacHex(e.PANEL_SECRET!, `cihaz:${ofis}:${nesil}`)},
      deneme: this.al<boolean>('deneme', false) === true,
    };
  }

  /** Deneme ofisi işareti (varsayılan kapalı). Ofise eşleşme cevabıyla iner (olağan ve aktivasyon kodlu eşleşmede aynı
   *  cevap); değişiklik bir sonraki eşleşmede geçerli olur. Her değişiklik zamanıyla saklanır (son 20). */
  async denemeAyarla(acik: boolean): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    if (this.al('deneme', false) !== acik) {
      this.koy('deneme', acik);
      const gecmis = this.al<Json[]>('deneme_gecmis', []);
      this.koy('deneme_gecmis', [{acik, zaman: simdi()}, ...gecmis].slice(0, 20));
    }
    return {deneme: acik, deneme_gecmis: this.al<Json[]>('deneme_gecmis', [])};
  }

  /** İmzalı cihaz isteği: zaman, imza, nesil denetimi; sonra uca göre işleme. */
  async cihazIstegi(yontem: string, yol: string, nesilB: string, zamanB: string, imzaB: string, govde: ArrayBuffer, makineB = ''): Promise<CihazCevabi> {
    const red = (durum: number, kod: string, ek?: JsonNesne): CihazCevabi => ({durum, govde: {hata: kod, ...ek}});
    if (!this.hazir() || !this.id) return red(401, 'kimlik');
    const nesil = Number(nesilB);
    const zaman = Number(zamanB);
    const imza = imzaB.toLowerCase();
    if (!/^\d{1,9}$/.test(nesilB) || nesil < 1 || !/^\d{1,12}$/.test(zamanB) || !/^[0-9a-f]{64}$/.test(imza)) return red(401, 'kimlik');
    const t = simdi();
    if (Math.abs(t - zaman) > IMZA_PENCERE_SN) return red(401, 'zaman', {zaman: t});
    const anahtar = await hmacHex(this.env.PANEL_SECRET!, `cihaz:${this.id}:${nesil}`);
    // Bilgisayarın izi gönderildiyse imzaya da girer (başlık yolda değiştirilemez). Eski kurulum göndermez.
    const makine = makineB.toLowerCase();
    if (makine && !MAKINE_RE.test(makine)) return red(401, 'kimlik');
    const beklenen = await hmacHex(anahtar, `${yontem}\n${yol}\n${zamanB}\n${await sha256hex(govde)}${makine ? `\n${makine}` : ''}`);
    if (!sabitEsit(imza, beklenen)) return red(401, 'kimlik');
    if (nesil > this.al('nesil', 0)) return red(401, 'kimlik');
    if (nesil < this.al('nesil_min', 1)) return red(403, 'iptal');
    // Makine kilidi: kimlik eşleştiği bilgisayara bağlıdır. Anahtar doğru olsa da başka izle (ya da izsiz) gelen istek
    // reddedilir ve panelde görünür. Kilitten önce eşleşmiş ofis ilk gönderdiği ize kilitlenir.
    const c = this.al<({makine?: string | null} & JsonNesne) | null>('cihaz', null);
    if (c?.makine) {
      if (makine !== c.makine) {
        const r = this.al<{ilk: number; sayi: number} | null>('makine_red', null);
        this.koy('makine_red', {ilk: r?.ilk ?? t, son: t, sayi: (r?.sayi ?? 0) + 1, iz: makine ? makine.slice(-8) : null});
        return red(403, 'makine');
      }
    } else if (c && makine) {
      this.koy('cihaz', {...c, makine});
    }
    let b: unknown;
    try {
      b = JSON.parse(dec.decode(govde));
    } catch {
      return red(400, 'istek', {neden: 'json'});
    }
    if (!b || typeof b !== 'object' || Array.isArray(b)) return red(400, 'istek', {neden: 'json'});
    const g = b as Record<string, unknown>;
    if (yol === '/api/cihaz/kalp') return this.kalp(g);
    if (yol === '/api/cihaz/olaylar') return this.olaylar(g);
    if (yol === '/api/cihaz/mesajlar') return this.mesajYaz(g);
    return {durum: 404, govde: null};
  }

  // ---------- cihaz uçları ----------

  private async kalp(b: Record<string, unknown>): Promise<CihazCevabi> {
    const t = simdi();
    const d = b.durum && typeof b.durum === 'object' ? (b.durum as Record<string, unknown>) : {};
    const durum: JsonNesne = {};
    for (const [k, izinli] of Object.entries(DURUM_DEGERLERI)) {
      if (typeof d[k] === 'string') durum[k] = izinli.includes(d[k] as string) ? (d[k] as string) : 'bilinmiyor';
    }
    if (d.muhasebe && typeof d.muhasebe === 'object') {
      const mu = d.muhasebe as Record<string, unknown>;
      durum.muhasebe = {
        program: kisalt(mu.program, 20),
        durum: typeof mu.durum === 'string' && MUHASEBE_DURUMLARI.includes(mu.durum) ? mu.durum : 'bilinmiyor',
      };
    }
    const sh = unixSn(d.son_hareket);
    if (sh) durum.son_hareket = sh;
    if (typeof d.ekran_izni === 'boolean') durum.ekran_izni = d.ekran_izni;
    const sayilar: JsonNesne = {};
    if (b.sayilar && typeof b.sayilar === 'object') {
      for (const [k, v] of Object.entries(b.sayilar).slice(0, 40)) {
        const n = sayi(v);
        if (n !== null && /^[\w.-]{1,40}$/.test(k)) sayilar[k] = n;
      }
    }
    // Alan hiç gönderilmediyse önceki bilgi korunur (gönderildiyse bütünüyle yenisi geçer).
    if (b.durum !== undefined) this.koy('durum', durum);
    if (b.sayilar !== undefined) this.koy('sayilar', sayilar);
    this.koy('son_kalp', t);
    const surum = kisalt(b.surum, 40);
    if (surum) this.koy('yazilim', surum);
    this.komutlariEskit();
    const bekleyen = this.sql
      .exec<{id: string; ad: string; gorev: string | null}>(
        "SELECT id, ad, gorev FROM komutlar WHERE durum IN ('bekliyor', 'iletildi') ORDER BY olusturma LIMIT 50",
      )
      .toArray();
    for (const k of bekleyen) {
      this.sql.exec(
        "UPDATE komutlar SET durum = 'iletildi', iletim = COALESCE(iletim, 'kalp'), iletim_zaman = COALESCE(iletim_zaman, ?) WHERE id = ?",
        t,
        k.id,
      );
    }
    await this.ozetGonder();
    if (this.bekleyenSenkronVar()) this.ctx.waitUntil(this.senkronDene(false));
    return {
      durum: 200,
      govde: {
        zaman: t,
        ofis_durumu: this.al('askida', false) ? 'askida' : 'etkin',
        komutlar: bekleyen.map(k => ({id: k.id, ad: k.ad, gorev: k.gorev})),
      },
    };
  }

  private async olaylar(b: Record<string, unknown>): Promise<CihazCevabi> {
    if (!Array.isArray(b.olaylar) || b.olaylar.length > 100) return {durum: 400, govde: {hata: 'istek', neden: 'en çok 100 olay'}};
    const alinan: string[] = [];
    const reddedilen: JsonNesne[] = [];
    const etkinOnce = this.etkinIs();
    const t = simdi();
    const iz = yeniIz();
    this.ctx.storage.transactionSync(() => {
      for (const ham of b.olaylar as unknown[]) {
        const o = ham && typeof ham === 'object' ? (ham as Record<string, unknown>) : {};
        const id = typeof o.id === 'string' && KIMLIK_RE.test(o.id) ? o.id : null;
        if (!id) {
          reddedilen.push({id: typeof o.id === 'string' ? o.id.slice(0, 100) : null, neden: 'kimlik'});
          continue;
        }
        if (this.sql.exec('SELECT 1 FROM olaylar WHERE id = ?', id).toArray().length) {
          alinan.push(id); // ikinci kez gelen olay yazılmaz, sayaç artmaz
          continue;
        }
        const tur = typeof o.tur === 'string' ? o.tur.slice(0, 30) : '';
        const gorev = typeof o.gorev === 'string' && GOREV_RE.test(o.gorev) ? o.gorev : null;
        const zaman = unixSn(o.zaman) ?? t;
        const veri = o.veri && typeof o.veri === 'object' && !Array.isArray(o.veri) ? (o.veri as Record<string, unknown>) : {};
        const neden = this.olayIsle(tur, gorev, zaman, veri, iz);
        if (neden) {
          reddedilen.push({id, neden});
          continue;
        }
        if (!TEKIL_SATIRSIZ.has(tur)) {
          this.sql.exec('INSERT INTO olaylar (id, tur, gorev, zaman, alindi) VALUES (?, ?, ?, ?, ?)', id, tur, gorev, zaman, t);
          iz.tablolar.add('olaylar');
        }
        alinan.push(id);
      }
    });
    this.budaGerekirse(iz);
    if (iz.etkinKirli) this.etkinYenile();
    if (this.etkinIs() !== etkinOnce) await this.ozetGonder();
    return {durum: 200, govde: {alinan, reddedilen}};
  }

  /** Tek olayı işler. Hata nedeni döndürürse olay kaydedilmez (ofis düzeltip yeniden gönderebilir). */
  private olayIsle(tur: string, gorev: string | null, zaman: number, v: Record<string, unknown>, iz: Iz): string | null {
    switch (tur) {
      case 'gorev': {
        if (!gorev) return 'gorev';
        const g = this.gorevBul(gorev);
        const guncelleme = unixSn(v.guncelleme) ?? zaman;
        if (g && g.guncelleme > guncelleme) return null; // sıra dışı gelen eski özet: yok sayılır
        const kalem: JsonNesne = {};
        if (v.kalem && typeof v.kalem === 'object') {
          for (const s of ['1', '2', '3', '4', '5', '6']) {
            const n = sayi((v.kalem as Record<string, unknown>)[s]);
            if (n !== null) kalem[s] = n;
          }
        }
        const durum = typeof v.durum === 'string' ? v.durum.slice(0, 40) : g?.durum ?? null;
        const yeni = [
          durum,
          kisalt(v.kanal, 30) ?? g?.kanal ?? null,
          kisalt(v.tur, 40) ?? g?.tur ?? null,
          unixSn(v.olusturma) ?? g?.olusturma ?? zaman,
          guncelleme,
          sayi(v.model_cagri) ?? g?.model_cagri ?? 0,
          sayi(v.arac_cagri) ?? g?.arac_cagri ?? 0,
          Object.keys(kalem).length ? JSON.stringify(kalem) : g?.kalem ?? null,
          typeof v.not === 'string' ? v.not.slice(0, 500) : g?.notu ?? null,
        ] as const;
        if (!g || g.durum !== durum) iz.etkinKirli = true; // etkin iş sayısı yalnız durum değişince yeniden sayılır
        if (!g) iz.borc++;
        if (g) {
          this.sql.exec(
            'UPDATE gorevler SET durum=?, kanal=?, tur=?, olusturma=?, guncelleme=?, model_cagri=?, arac_cagri=?, kalem=?, notu=? WHERE id=?',
            ...yeni,
            gorev,
          );
        } else {
          this.sql.exec(
            'INSERT INTO gorevler (durum, kanal, tur, olusturma, guncelleme, model_cagri, arac_cagri, kalem, notu, id) VALUES (?,?,?,?,?,?,?,?,?,?)',
            ...yeni,
            gorev,
          );
        }
        return null;
      }
      case 'adim': {
        if (!gorev) return 'gorev';
        const n = sayi(v.n);
        if (n === null) return 'adim_no';
        const araclar = Array.isArray(v.araclar)
          ? v.araclar.slice(0, 50).map(a => {
              const x = a && typeof a === 'object' ? (a as Record<string, unknown>) : {};
              const hal = typeof x.hal === 'string' && ARAC_HALLERI.includes(x.hal) ? x.hal : 'bilinmiyor';
              return {ad: kisalt(x.ad, 80) ?? '?', hal};
            })
          : [];
        const kaynak = typeof v.kaynak === 'string' && KAYNAKLAR.includes(v.kaynak) ? v.kaynak : 'bilinmiyor';
        if (this.gorevKocani(gorev, zaman)) iz.borc++;
        iz.adim.add(gorev);
        this.sql.exec(
          'INSERT OR IGNORE INTO adimlar (gorev, n, zaman, kaynak, araclar) VALUES (?, ?, ?, ?, ?)',
          gorev,
          n,
          unixSn(v.zaman) ?? zaman,
          kaynak,
          JSON.stringify(araclar),
        );
        this.sql.exec('UPDATE gorevler SET son_adim = MAX(COALESCE(son_adim, -1), ?) WHERE id = ?', n, gorev);
        return null;
      }
      case 'kullanim': {
        const giris = sayi(v.giris);
        const cikis = sayi(v.cikis);
        const onbellek = sayi(v.onbellek) ?? 0;
        const yazma = sayi(v.yazma) ?? 0; // önbelleğe yazılan; eski ofis sürümü göndermez (0)
        const adim = sayi(v.adim);
        // Bilinmeyen kullanım sıfır yazılmaz: "bilinmeyen" sayılır.
        const bilinmiyor = giris === null || cikis === null ? 1 : 0;
        const gi = giris ?? 0;
        const ci = cikis ?? 0;
        if (gorev) {
          if (this.gorevKocani(gorev, zaman)) iz.borc++;
          this.sql.exec(
            'UPDATE gorevler SET giris = giris + ?, cikis = cikis + ?, onbellek = onbellek + ?, yazma = yazma + ?, kullanim_cagri = kullanim_cagri + 1, bilinmeyen = bilinmeyen + ? WHERE id = ?',
            gi, ci, onbellek, yazma, bilinmiyor, gorev,
          );
          if (adim !== null) {
            iz.belirtec.add(gorev);
            // Adım başına toplam: aynı adımda birden çok model çağrısı olabilir (yeniden deneme, yedek model).
            this.sql.exec(
              `INSERT INTO adim_belirteci (gorev, n, cagri, giris, onbellek, yazma, cikis, bilinmeyen) VALUES (?, ?, 1, ?, ?, ?, ?, ?)
               ON CONFLICT(gorev, n) DO UPDATE SET cagri = cagri + 1, giris = giris + excluded.giris, onbellek = onbellek + excluded.onbellek,
                 yazma = yazma + excluded.yazma, cikis = cikis + excluded.cikis, bilinmeyen = bilinmeyen + excluded.bilinmeyen`,
              gorev, adim, gi, onbellek, yazma, ci, bilinmiyor,
            );
          }
        }
        this.sql.exec(
          `INSERT INTO kullanim (gun, model, profil, saglayici, cagri, giris, onbellek, yazma, cikis, bilinmeyen) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
           ON CONFLICT(gun, model, profil) DO UPDATE SET cagri = cagri + 1, giris = giris + excluded.giris,
             onbellek = onbellek + excluded.onbellek, yazma = yazma + excluded.yazma, cikis = cikis + excluded.cikis, bilinmeyen = bilinmeyen + excluded.bilinmeyen,
             saglayici = COALESCE(excluded.saglayici, saglayici)`,
          istanbulGun(zaman),
          kisalt(v.model, 80) ?? 'bilinmiyor',
          kisalt(v.profil, 40) ?? '',
          kisalt(v.saglayici, 40),
          gi, onbellek, yazma, ci, bilinmiyor,
        );
        return null;
      }
      case 'komut': {
        const kid = typeof v.id === 'string' ? v.id.toLowerCase() : '';
        if (!UUID_RE.test(kid)) return 'komut_id';
        const durum = v.ok === true ? 'uygulandi' : 'reddedildi';
        const sonuc = typeof v.sonuc === 'string' ? v.sonuc.slice(0, 300) : null;
        const k = this.sql.exec<{durum: string}>('SELECT durum FROM komutlar WHERE id = ?', kid).toArray()[0];
        if (!k) {
          iz.borc++;
          const ad = typeof v.ad === 'string' && (KOMUTLAR as readonly string[]).includes(v.ad) ? v.ad : 'bilinmiyor';
          this.sql.exec(
            "INSERT INTO komutlar (id, ad, gorev, durum, kaynak, olusturma, sonuc, sonuc_zaman) VALUES (?, ?, ?, ?, 'ofis', ?, ?, ?)",
            kid, ad, gorev, durum, zaman, sonuc, zaman,
          );
        } else if (k.durum !== 'uygulandi' && k.durum !== 'reddedildi') {
          this.sql.exec('UPDATE komutlar SET durum = ?, sonuc = ?, sonuc_zaman = ? WHERE id = ?', durum, sonuc, zaman, kid);
        }
        return null;
      }
      case 'denetim': {
        // Denetçinin hükmü: yalnız hüküm, iddia (personelin dediği durum), bulgu kodu ve sayılar. İçerik taşımaz.
        if (!gorev) return 'gorev';
        const sonuc = typeof v.sonuc === 'string' && (DENETIM_SONUCLARI as readonly string[]).includes(v.sonuc) ? v.sonuc : null;
        if (!sonuc) return 'sonuc';
        const iddia = kisalt(v.iddia, 40);
        const bulgular: JsonNesne[] = [];
        if (Array.isArray(v.bulgular)) {
          for (const b of v.bulgular.slice(0, 20)) {
            const x = b && typeof b === 'object' ? (b as Record<string, unknown>) : {};
            const n = sayi(x.sayi);
            if (typeof x.kod === 'string' && BULGU_RE.test(x.kod)) bulgular.push({kod: x.kod, sayi: n ?? 1});
          }
        }
        const kalem: JsonNesne = {};
        if (v.kalem && typeof v.kalem === 'object') {
          for (const s of ['1', '2', '3', '4', '5', '6']) {
            const n = sayi((v.kalem as Record<string, unknown>)[s]);
            if (n !== null) kalem[s] = n;
          }
        }
        const anZaman = unixSn(v.zaman) ?? zaman;
        const b = JSON.stringify(bulgular);
        this.sql.exec(
          `INSERT INTO denetimler (gorev, sonuc, iddia, bulgular, kalem, zaman) VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(gorev) DO UPDATE SET sonuc = excluded.sonuc, iddia = excluded.iddia, bulgular = excluded.bulgular,
             kalem = excluded.kalem, zaman = excluded.zaman WHERE excluded.zaman >= denetimler.zaman`,
          gorev, sonuc, iddia, b, JSON.stringify(kalem), anZaman,
        );
        this.sql.exec(
          'INSERT INTO denetim_kaydi (gorev, sonuc, iddia, bulgular, zaman, alindi) VALUES (?, ?, ?, ?, ?, ?)',
          gorev, sonuc, iddia, b, anZaman, simdi(),
        );
        iz.tablolar.add('denetim_kaydi');
        iz.borc++; // denetimler tablosu (görev başına bir satır) büyüyebilir
        return null;
      }
      case 'tetik': {
        // Tetikçinin kararı: hangi hükümde ne yaptı, kaçıncı deneme, sonucu. Yalnız sabit kodlar ve sayılar; içerik taşımaz.
        if (!gorev) return 'gorev';
        const sec = (x: unknown, izinli: readonly string[]) => (typeof x === 'string' && izinli.includes(x) ? x : null);
        const hukum = sec(v.hukum, DENETIM_SONUCLARI);
        const eylem = sec(v.eylem, TETIK_EYLEMLERI);
        const sonuc = sec(v.sonuc, TETIK_SONUCLARI);
        if (!hukum || !eylem || !sonuc) return 'tetik';
        this.sql.exec(
          'INSERT INTO tetikler (gorev, hukum, eylem, deneme, en_fazla, sonuc, kaynak, zaman, alindi) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
          gorev, hukum, eylem, Math.min(sayi(v.sira) ?? 0, 99), Math.min(sayi(v.en_fazla) ?? 0, 99), sonuc,
          sec(v.kaynak, TETIK_KAYNAKLARI) ?? 'otomatik', unixSn(v.zaman) ?? zaman, simdi(),
        );
        iz.tablolar.add('tetikler');
        return null;
      }
      case 'tani': {
        this.koy('tani', taniTemizle(v.ozet ?? {}));
        this.koy('tani_zaman', zaman);
        return null;
      }
      default:
        // Bilinmeyen tür: kaydedilir (ofis yeniden göndermesin) ama işlenmez. Yeni sürüm ofis eski panelle çalışabilsin.
        return null;
    }
  }

  /** Adım ya da kullanım, görev özetinden önce gelirse görev satırı boş durumla açılır. */
  private gorevKocani(gorev: string, zaman: number): boolean {
    return this.sql.exec('INSERT OR IGNORE INTO gorevler (id, guncelleme) VALUES (?, ?)', gorev, zaman).rowsWritten > 0;
  }

  private async mesajYaz(b: Record<string, unknown>): Promise<CihazCevabi> {
    const anahtar = typeof b.anahtar === 'string' && KIMLIK_RE.test(b.anahtar) ? b.anahtar : null;
    const yon = b.yon === 'gelen' || b.yon === 'giden' ? b.yon : null;
    const m = typeof b.metin === 'string' && b.metin.length > 0 ? b.metin.slice(0, 16000) : null;
    if (!anahtar || !yon || !m) return {durum: 400, govde: {hata: 'istek'}};
    const gorev = typeof b.gorev === 'string' && GOREV_RE.test(b.gorev) ? b.gorev : null;
    const t = simdi();
    const once = this.sql.exec('SELECT 1 FROM mesajlar WHERE anahtar = ?', anahtar).toArray().length > 0;
    if (!once) {
      this.sql.exec(
        'INSERT INTO mesajlar (anahtar, yon, tur, gorev, metin, zaman, alindi) VALUES (?, ?, ?, ?, ?, ?, ?)',
        anahtar, yon, kisalt(b.tur, 30), gorev, m, unixSn(b.zaman) ?? t, t,
      );
      this.budaGerekirse(yeniIz('mesajlar'));
    }
    return {durum: 200, govde: {tamam: true, yeni: !once}};
  }

  // ---------- sahip uçları ----------

  async detay(): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    this.komutlariEskit();
    // "Sonraki fırsat": iletilemeyen yönetim bildirimi varsa bu istekte yeniden denenir (en çok ~5 sn bekler).
    if (this.bekleyenSenkronVar(5)) await this.senkronDene(true);
    const durumSayilari: JsonNesne = {};
    for (const r of this.sql.exec<{durum: string | null; n: number}>('SELECT durum, COUNT(*) AS n FROM gorevler GROUP BY durum')) {
      durumSayilari[r.durum ?? 'bilinmiyor'] = r.n;
    }
    return {
      zaman: simdi(),
      cevrimici_sn: CEVRIMICI_SN,
      ofis: {
        id: this.id,
        ad: this.al('ad', ''),
        program: this.al('program', ''),
        olusturma: this.al('olusturma', 0),
        askida: this.al('askida', false),
      },
      cihaz: this.cihazGoster(),
      // Kilitli kimlik başka bir bilgisayardan (ya da izsiz) kullanılmak istendiyse: ilk ve son zaman, kaç kez.
      makine_red: this.al('makine_red', null),
      yazilim: this.al('yazilim', null),
      nesil: this.al('nesil', 0),
      nesil_min: this.al('nesil_min', 1),
      son_kalp: this.al('son_kalp', null),
      durum: this.al('durum', null),
      sayilar: this.al('sayilar', null),
      tani: this.al('tani', null),
      tani_zaman: this.al('tani_zaman', null),
      etkin_is: this.etkinIs(),
      durum_sayilari: durumSayilari,
      komutlar: this.sql
        .exec<KomutSatiri>('SELECT * FROM komutlar ORDER BY olusturma DESC LIMIT 20')
        .toArray()
        .map(k => this.komutJson(k)),
      islemler: this.islemListesi(),
      deneme: this.al('deneme', false),
      deneme_gecmis: this.al<Json[]>('deneme_gecmis', []),
      yonetim: {kapi: yonetimYapilandirildi(this.env, 'kapi'), model: yonetimYapilandirildi(this.env, 'model')},
      // YALNIZ YEREL TEST (TEST_KISA_SURE=1): saklama sınırlarının testi tablo boyutlarına bakar. Yayında alan yoktur.
      ...(this.env.TEST_KISA_SURE === '1' ? {tablo_sayilari: this.tabloSayilari()} : {}),
    };
  }

  /** Panele giden cihaz bilgisi: bilgisayarın izi tam gösterilmez, yalnız son 8 karakteri (kilit var mı, hangi iz). */
  private cihazGoster(): Json {
    const c = this.al<({makine?: string | null} & JsonNesne) | null>('cihaz', null);
    return c ? {...c, makine: c.makine ? c.makine.slice(-8) : null} : null;
  }

  async gorevler(durum: string | null, once: string | null, adet: number): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    const kosul: string[] = [];
    const arg: (string | number)[] = [];
    if (durum) {
      const liste = durum === 'etkin' ? ETKIN : durum === 'biten' ? BITMIS : durum.split(',').slice(0, 12);
      kosul.push(`durum IN (${liste.map(() => '?').join(',')})`);
      arg.push(...liste);
    }
    const im = imlecOku(once);
    if (im && im.length === 2 && typeof im[0] === 'number' && typeof im[1] === 'string') {
      kosul.push('(guncelleme < ? OR (guncelleme = ? AND id > ?))');
      arg.push(im[0], im[0], im[1]);
    }
    const satirlar = this.sql
      .exec<GorevSatiri>(
        `SELECT * FROM gorevler ${kosul.length ? 'WHERE ' + kosul.join(' AND ') : ''} ORDER BY guncelleme DESC, id ASC LIMIT ?`,
        ...arg,
        adet + 1,
      )
      .toArray();
    const sayfa = satirlar.slice(0, adet);
    const son = sayfa[sayfa.length - 1];
    return {
      gorevler: sayfa.map(g => this.gorevJson(g)),
      sonraki: satirlar.length > adet && son ? imlecYaz([son.guncelleme, son.id]) : null,
    };
  }

  async gorev(gid: string, once: number | null): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    const g = this.gorevBul(gid);
    if (!g) return null;
    const satirlar = this.sql
      .exec<{n: number; zaman: number | null; kaynak: string | null; araclar: string | null}>(
        'SELECT n, zaman, kaynak, araclar FROM adimlar WHERE gorev = ? AND n < ? ORDER BY n DESC LIMIT 101',
        gid,
        once ?? Number.MAX_SAFE_INTEGER,
      )
      .toArray();
    const sayfa = satirlar.slice(0, 100).reverse();
    const bel = new Map(
      this.sql
        .exec<BelirtecSatiri>(
          'SELECT n, cagri, giris, onbellek, yazma, cikis, bilinmeyen FROM adim_belirteci WHERE gorev = ? AND n >= ? AND n <= ?',
          gid,
          sayfa[0]?.n ?? 0,
          sayfa[sayfa.length - 1]?.n ?? -1,
        )
        .toArray()
        .map(b => [b.n, b] as const),
    );
    // Adıma bağlı belirteçlerin görev toplamı: arayüz bunu görev toplamıyla karşılaştırıp adıma bağlanamayan payı gösterir.
    const adimToplam = this.sql
      .exec<BelirtecSatiri>(
        'SELECT 0 AS n, COALESCE(SUM(cagri),0) AS cagri, COALESCE(SUM(giris),0) AS giris, COALESCE(SUM(onbellek),0) AS onbellek, COALESCE(SUM(yazma),0) AS yazma, COALESCE(SUM(cikis),0) AS cikis, COALESCE(SUM(bilinmeyen),0) AS bilinmeyen FROM adim_belirteci WHERE gorev = ?',
        gid,
      )
      .one();
    // Kapı, yeni bağlanan sekmeye son canlı olayları yeniden oynatır. Arayüz, `belirtec` toplamına zaten girmiş bir
    // kullanım olayını ikinci kez toplamasın diye bu göreve sayılmış son olayların kimliği de verilir. Pencere,
    // kapının tuttuğu olay sayısından (40) geniş olmalıdır.
    const sayilan = this.sql
      .exec<{id: string}>("SELECT id FROM olaylar WHERE gorev = ? AND tur = 'kullanim' ORDER BY sira DESC LIMIT 100", gid)
      .toArray()
      .map(r => r.id);
    return {
      gorev: this.gorevJson(g),
      adimlar: sayfa.map(a => ({n: a.n, zaman: a.zaman, kaynak: a.kaynak, araclar: JSON.parse(a.araclar ?? '[]') as Json, belirtec: belirtecJson(bel.get(a.n))})),
      adim_belirtec_toplam: belirtecJson(adimToplam),
      daha_eski: satirlar.length > 100 && sayfa[0] ? sayfa[0].n : null,
      sayilan_kullanim: sayilan,
    };
  }

  /** Denetim bölümü: hüküm sayımı, her işin son hükmü (görev bilgisiyle) ve silinmeyen denetim kaydı (sayfalı). */
  async denetim(sonucSuzgec: string | null, once: number | null, adet: number): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    const sayim: JsonNesne = Object.fromEntries(DENETIM_SONUCLARI.map(s => [s, 0]));
    for (const r of this.sql.exec<{sonuc: string; n: number}>('SELECT sonuc, COUNT(*) AS n FROM denetimler GROUP BY sonuc').toArray()) {
      sayim[r.sonuc] = r.n;
    }
    const json = (v: string | null) => {
      try {
        return v ? (JSON.parse(v) as Json) : null;
      } catch {
        return null;
      }
    };
    const suzgec = sonucSuzgec && (DENETIM_SONUCLARI as readonly string[]).includes(sonucSuzgec) ? sonucSuzgec : null;
    // Tetikçi: sonuç sayımı, son tetiklemeler ve her işin en son tetiklemesi.
    const tetikSayim: JsonNesne = Object.fromEntries(TETIK_SONUCLARI.map(s => [s, 0]));
    for (const r of this.sql.exec<{sonuc: string; n: number}>('SELECT sonuc, COUNT(*) AS n FROM tetikler GROUP BY sonuc').toArray()) {
      tetikSayim[r.sonuc] = r.n;
    }
    type Tetik = {sira: number; gorev: string; hukum: string; eylem: string; deneme: number; en_fazla: number; sonuc: string;
      kaynak: string; zaman: number};
    const tetikler = this.sql
      .exec<Tetik>('SELECT sira, gorev, hukum, eylem, deneme, en_fazla, sonuc, kaynak, zaman FROM tetikler ORDER BY sira DESC LIMIT 200')
      .toArray();
    const sonTetik = new Map<string, Tetik>();
    for (const x of tetikler) if (!sonTetik.has(x.gorev)) sonTetik.set(x.gorev, x);
    const isler = this.sql
      .exec<{gorev: string; sonuc: string; iddia: string | null; bulgular: string | null; kalem: string | null; zaman: number;
        tur: string | null; kanal: string | null; olusturma: number | null}>(
        `SELECT d.*, g.tur, g.kanal, g.olusturma FROM denetimler d LEFT JOIN gorevler g ON g.id = d.gorev
         ${suzgec ? 'WHERE d.sonuc = ?' : ''} ORDER BY d.zaman DESC LIMIT 200`,
        ...(suzgec ? [suzgec] : []),
      )
      .toArray()
      .map(r => ({gorev: r.gorev, sonuc: r.sonuc, iddia: r.iddia, bulgular: json(r.bulgular), kalem: json(r.kalem), zaman: r.zaman,
        tur: r.tur, kanal: r.kanal, olusturma: r.olusturma, tetik: sonTetik.get(r.gorev) ?? null}));
    const kayit = this.sql
      .exec<{sira: number; gorev: string; sonuc: string; iddia: string | null; bulgular: string | null; zaman: number}>(
        'SELECT sira, gorev, sonuc, iddia, bulgular, zaman FROM denetim_kaydi WHERE sira < ? ORDER BY sira DESC LIMIT ?',
        once ?? Number.MAX_SAFE_INTEGER,
        adet + 1,
      )
      .toArray();
    const sayfa = kayit.slice(0, adet);
    return {
      sayim,
      isler,
      tetik: {durum: ((this.al('durum', null) as JsonNesne | null)?.tetikci as string | undefined) ?? null, sayim: tetikSayim, son: tetikler.slice(0, 30)},
      kayit: sayfa.map(r => ({...r, bulgular: json(r.bulgular)})),
      sonraki: kayit.length > adet && sayfa.length ? String(sayfa[sayfa.length - 1].sira) : null,
    };
  }

  async mesajlar(once: number | null, adet: number): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    const satirlar = this.sql
      .exec<{sira: number; anahtar: string; yon: string; tur: string | null; gorev: string | null; metin: string; zaman: number}>(
        'SELECT sira, anahtar, yon, tur, gorev, metin, zaman FROM mesajlar WHERE sira < ? ORDER BY sira DESC LIMIT ?',
        once ?? Number.MAX_SAFE_INTEGER,
        adet + 1,
      )
      .toArray();
    const sayfa = satirlar.slice(0, adet).reverse();
    return {mesajlar: sayfa, sonraki: satirlar.length > adet && sayfa[0] ? String(sayfa[0].sira) : null};
  }

  async kullanim(gun: string | null): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    const t = simdi();
    let bas: string;
    let bit: string;
    // `gun` iki biçimde gelir: tek gün (YYYY-AA-GG) ya da geriye doğru gün sayısı (1-90, varsayılan 14).
    const tarih = gun && /^\d{4}-\d{2}-\d{2}$/.test(gun) ? gun : null;
    if (tarih) {
      bas = bit = tarih;
    } else {
      const n = Math.min(90, Math.max(1, Number(gun) || 14));
      bas = istanbulGun(t - (n - 1) * 86400);
      bit = istanbulGun(t);
    }
    type KSatir = {gun: string; model: string; profil: string; saglayici: string | null; cagri: number; giris: number; onbellek: number; yazma: number; cikis: number; bilinmeyen: number};
    const oku = (a: string, b: string) =>
      this.sql.exec<KSatir>('SELECT * FROM kullanim WHERE gun >= ? AND gun <= ? ORDER BY gun DESC, model, profil', a, b).toArray();
    const satirlar = oku(bas, bit);
    // Tahmini tutar: yalnız FIYATLAR tanımlıysa. Fiyat yoksa hiçbir tutar alanı üretilmez (uydurma fiyat yok).
    const fiyat = fiyatlariOku(this.env.FIYATLAR);
    const fiyatVar = fiyat.modeller.size > 0;
    let tutar: JsonNesne | null = null;
    let satirTutar: JsonNesne[] = satirlar as unknown as JsonNesne[];
    if (fiyatVar) {
      const toplamla = (liste: KSatir[]) => {
        let usd = 0;
        let hesaplanamayan = 0;
        let alt = false;
        const eksik = new Set<string>();
        for (const x of liste) {
          const h = tutarHesapla(fiyat, x);
          if (h.tutar === null) {
            hesaplanamayan += 1;
            eksik.add(x.model);
          } else usd += h.tutar;
          if (x.bilinmeyen > 0) alt = true;
        }
        return {usd, hesaplanamayan, eksik: [...eksik].slice(0, 10), alt_sinir: alt || hesaplanamayan > 0};
      };
      const bugunGun = istanbulGun(t);
      const ayBasi = `${bugunGun.slice(0, 8)}01`;
      const ay = oku(ayBasi, bugunGun);
      tutar = {
        para: 'USD',
        secili: toplamla(satirlar),
        bugun: toplamla(ay.filter(x => x.gun === bugunGun)),
        ay: toplamla(ay),
        ay_bas: ayBasi,
      };
      satirTutar = satirlar.map(x => {
        const h = tutarHesapla(fiyat, x);
        return {...x, tutar: h.tutar, tutar_neden: (h.neden ?? null) as TutarNedeni | null} as unknown as JsonNesne;
      });
    }
    let gecit: Json = null;
    if (yonetimYapilandirildi(this.env, 'model')) {
      // Model geçidi `gun` için yalnız boş ya da YYYY-AA-GG kabul eder (başkasına 404). Arayüzün gönderdiği gün
      // sayısı (1, 7, 14, 30, 90) geçide iletilmez: geçit o zaman bugünü ve son 30 günün toplamlarını döndürür.
      const q = new URLSearchParams({ofis: this.id});
      if (tarih) q.set('gun', tarih);
      const r = await yonetimCagir(this.env, 'model', 'GET', `/v1/yonetim/kullanim?${q.toString()}`);
      gecit = r.ok ? {veri: (r.veri ?? null) as Json} : {hata: r.hata};
    }
    return {
      bas,
      bit,
      kaynak: 'ofis_olaylari',
      satirlar: satirTutar,
      gecit,
      fiyat: {tanimli: fiyatVar, model_sayisi: fiyat.modeller.size, hata: fiyat.hata},
      tutar,
    };
  }

  async komutEkle(id: string, ad: string, gorev: string | null): Promise<{durum: number; govde: JsonNesne | null}> {
    if (!this.hazir() || !this.id) return {durum: 404, govde: null};
    const var_ = this.sql.exec<KomutSatiri>('SELECT * FROM komutlar WHERE id = ?', id).toArray()[0];
    if (var_) {
      // Aynı kimlik ikinci kez: yeni kayıt açılmaz. Başka içerikle gelirse çakışma.
      if (var_.ad !== ad || (var_.gorev ?? null) !== gorev) return {durum: 409, govde: {hata: 'komut_cakisma'}};
      return {durum: 200, govde: {komut: this.komutJson(var_)}};
    }
    const t = simdi();
    this.sql.exec(
      "INSERT INTO komutlar (id, ad, gorev, durum, kaynak, olusturma) VALUES (?, ?, ?, 'bekliyor', 'panel', ?)",
      id, ad, gorev, t,
    );
    const iz = yeniIz();
    iz.borc++;
    this.budaGerekirse(iz);
    const k = this.sql.exec<KomutSatiri>('SELECT * FROM komutlar WHERE id = ?', id).one();
    return {durum: 201, govde: {komut: this.komutJson(k)}};
  }

  async cihazIptal(): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    const yeniMin = this.al('nesil', 0) + 1;
    this.koy('nesil_min', yeniMin);
    const c = this.al<Json>('cihaz', null);
    if (c && typeof c === 'object' && !Array.isArray(c)) this.koy('cihaz', {...c, iptal: simdi()});
    this.islemEkle('cihaz_iptal');
    await this.senkronDene(true);
    await this.ozetGonder();
    return {nesil_min: yeniMin, islemler: this.islemListesi()};
  }

  async aski(askida: boolean): Promise<JsonNesne | null> {
    if (!this.hazir() || !this.id) return null;
    this.koy('askida', askida);
    this.islemEkle(askida ? 'askiya_alma' : 'askidan_cikarma');
    await this.senkronDene(true);
    await this.ozetGonder();
    return {askida, islemler: this.islemListesi()};
  }

  // ---------- yönetim bildirimi (kapı + model geçidi) ----------

  private islemEkle(tur: string) {
    const surum = this.al('surum_sayac', 0) + 1;
    this.koy('surum_sayac', surum);
    const t = simdi();
    this.sql.exec('INSERT INTO islemler (tur, zaman, surum) VALUES (?, ?, ?)', tur, t, surum);
    this.sql.exec('UPDATE senkron SET surum = ?, deneme = 0, son_hata = NULL, sonraki = ?', surum, t);
  }

  private bekleyenSenkronVar(enAzAraSn = 0): boolean {
    const t = simdi();
    return this.sql
      .exec<SenkronSatiri>('SELECT * FROM senkron WHERE iletilen < surum')
      .toArray()
      .some(s => (enAzAraSn > 0 ? t - (s.son_deneme ?? 0) >= enAzAraSn : (s.sonraki ?? 0) <= t));
  }

  /** Bildirim tam durumdur (idempotent): yeniden denemede o anki nesil ve askı durumu gider. */
  private async senkronDene(zorla: boolean): Promise<void> {
    // Süren tur eski durumu gönderiyor olabilir: o bitince yeni tur açılır (yeni işlem atlanmasın).
    while (this.senkronSuruyor) await this.senkronSuruyor;
    this.senkronSuruyor = this.senkronTuru(zorla);
    try {
      await this.senkronSuruyor;
    } finally {
      this.senkronSuruyor = null;
    }
  }

  private async senkronTuru(zorla: boolean): Promise<void> {
    const t = simdi();
    for (const s of this.sql.exec<SenkronSatiri>('SELECT * FROM senkron WHERE iletilen < surum').toArray()) {
      if (!zorla && (s.sonraki ?? 0) > t) continue;
      const hedef = s.hedef as Hedef;
      const govde = JSON.stringify(
        hedef === 'kapi'
          ? {office: this.id, gen_min: this.al('nesil_min', 1), closed: this.al('askida', false)}
          : {ofis: this.id, nesil_min: this.al('nesil_min', 1), askida: this.al('askida', false)},
      );
      const r = await yonetimCagir(this.env, hedef, 'POST', YONETIM_YOLU[hedef], govde);
      const t2 = simdi();
      if (r.ok) {
        this.sql.exec(
          'UPDATE senkron SET iletilen = MAX(iletilen, ?), deneme = 0, son_hata = NULL, son_deneme = ?, sonraki = NULL WHERE hedef = ?',
          s.surum, t2, hedef,
        );
      } else {
        const deneme = s.deneme + 1;
        const bekle = GERI_CEKILME_SN[Math.min(deneme - 1, GERI_CEKILME_SN.length - 1)];
        this.sql.exec(
          'UPDATE senkron SET deneme = ?, son_hata = ?, son_deneme = ?, sonraki = ? WHERE hedef = ?',
          deneme, r.hata, t2, t2 + bekle, hedef,
        );
      }
    }
    await this.alarmKur();
  }

  private async alarmKur() {
    const r = this.sql.exec<{s: number | null}>('SELECT MIN(sonraki) AS s FROM senkron WHERE iletilen < surum').one();
    if (r.s) await this.ctx.storage.setAlarm(Math.max(Date.now() + 1000, r.s * 1000));
  }

  async alarm(): Promise<void> {
    if (!this.hazir()) return;
    await this.senkronDene(false);
  }

  private islemListesi(): Json[] {
    const sk = new Map(this.sql.exec<SenkronSatiri>('SELECT * FROM senkron').toArray().map(s => [s.hedef, s]));
    const hal = (h: Hedef, surum: number): JsonNesne => {
      const s = sk.get(h);
      if (!s) return {durum: 'bekliyor'};
      if (s.iletilen >= surum) return {durum: 'iletildi'};
      if (s.deneme > 0) return {durum: 'iletilemedi', hata: s.son_hata, sonraki: s.sonraki, deneme: s.deneme};
      return {durum: 'bekliyor'};
    };
    return this.sql
      .exec<{sira: number; tur: string; zaman: number; surum: number}>('SELECT * FROM islemler ORDER BY sira DESC LIMIT 10')
      .toArray()
      .map(i => ({tur: i.tur, zaman: i.zaman, kapi: hal('kapi', i.surum), model: hal('model', i.surum)}));
  }

  // ---------- yardımcılar ----------

  private gorevBul(id: string): GorevSatiri | undefined {
    return this.sql.exec<GorevSatiri>('SELECT * FROM gorevler WHERE id = ?', id).toArray()[0];
  }

  private gorevJson(g: GorevSatiri): JsonNesne {
    return {
      id: g.id,
      durum: g.durum,
      kanal: g.kanal,
      tur: g.tur,
      olusturma: g.olusturma,
      guncelleme: g.guncelleme,
      model_cagri: g.model_cagri,
      arac_cagri: g.arac_cagri,
      kalem: g.kalem ? (JSON.parse(g.kalem) as Json) : null,
      not: g.notu,
      belirtec: {giris: g.giris, onbellek: g.onbellek, yazma: g.yazma ?? 0, cikis: g.cikis, cagri: g.kullanim_cagri, bilinmeyen: g.bilinmeyen},
      son_adim: g.son_adim,
    };
  }

  private komutJson(k: KomutSatiri): JsonNesne {
    return {...k};
  }

  /** Etkin iş sayısı meta'da durur (kalpte ve her olayda tabloyu taramamak için); görev durumu değişince yeniden sayılır. */
  private etkinIs(): number {
    const v = this.al<Json>('etkin_is', null);
    return typeof v === 'number' ? v : this.etkinYenile();
  }

  private etkinYenile(): number {
    const n = this.sql
      .exec<{n: number}>(`SELECT COUNT(*) AS n FROM gorevler WHERE durum IN (${ETKIN.map(() => '?').join(',')})`, ...ETKIN)
      .one().n;
    this.koy('etkin_is', n);
    return n;
  }

  /** 24 saatte ofise ulaşmayan komut "süresi doldu" olur; arayüz bunu "iletilemedi" diye gösterir. */
  private komutlariEskit() {
    this.sql.exec(
      "UPDATE komutlar SET durum = 'suresi_doldu' WHERE durum IN ('bekliyor', 'iletildi') AND olusturma < ?",
      simdi() - KOMUT_OMRU_SN,
    );
  }

  private say(tablo: string): number {
    return this.sql.exec<{n: number}>(`SELECT COUNT(*) AS n FROM ${tablo}`).one().n;
  }

  private tabloSayilari(): JsonNesne {
    const o: JsonNesne = {};
    for (const t of ['gorevler', 'denetimler', 'komutlar', ...Object.keys(SIRA_SINIRI)]) o[t] = this.say(t);
    o.adim_en_cok = this.sql.exec<{n: number | null}>('SELECT MAX(c) AS n FROM (SELECT COUNT(*) AS c FROM adimlar GROUP BY gorev)').one().n ?? 0;
    o.belirtec_en_cok = this.sql.exec<{n: number | null}>('SELECT MAX(c) AS n FROM (SELECT COUNT(*) AS c FROM adim_belirteci GROUP BY gorev)').one().n ?? 0;
    return o;
  }

  /** Yazan istekten sonra: süresi ya da borcu dolduysa tam budama, değilse yalnız dokunulan tabloların ucuz denetimi. */
  private budaGerekirse(iz: Iz) {
    this.budamaBorcu += iz.borc;
    if (this.budamaBorcu >= BUDAMA_BORCU || simdi() - this.al<number>('son_budama', 0) >= BUDAMA_ARALIGI_SN) {
      this.buda();
      return;
    }
    for (const tablo of iz.tablolar) this.siraBuda(tablo);
    for (const g of iz.adim) this.gorevBasinaBuda('adimlar', g, SAKLAMA.adim);
    for (const g of iz.belirtec) this.gorevBasinaBuda('adim_belirteci', g, SAKLAMA.adimBelirteci);
  }

  /** Sıra numaralı tablo: satırlar yalnız eklenir ve yalnız alttan budanır, MAX - MIN + 1 satır sayısıdır (dizinden iki satır). */
  private siraBuda(tablo: string) {
    const sinir = SIRA_SINIRI[tablo];
    if (!sinir) return;
    const r = this.sql
      .exec<{a: number | null; b: number | null}>(`SELECT (SELECT MAX(sira) FROM ${tablo}) AS a, (SELECT MIN(sira) FROM ${tablo}) AS b`)
      .one();
    if (r.a === null || r.b === null || r.a - r.b + 1 <= Math.floor(sinir * BUDAMA_PAYI)) return;
    this.sql.exec(`DELETE FROM ${tablo} WHERE sira <= ?`, r.a - sinir);
  }

  /** Görev başına adım sınırı (adimlar, adim_belirteci): yalnız o isteğin dokunduğu görevler, önce MAX - MIN ile. */
  private gorevBasinaBuda(tablo: 'adimlar' | 'adim_belirteci', gorev: string, sinir: number) {
    const p = Math.floor(sinir * BUDAMA_PAYI);
    const r = this.sql
      .exec<{a: number | null; b: number | null}>(
        `SELECT (SELECT MAX(n) FROM ${tablo} WHERE gorev = ?) AS a, (SELECT MIN(n) FROM ${tablo} WHERE gorev = ?) AS b`, gorev, gorev,
      )
      .one();
    if (r.a === null || r.b === null || r.a - r.b + 1 <= p) return;
    if (this.sql.exec<{n: number}>(`SELECT COUNT(*) AS n FROM ${tablo} WHERE gorev = ?`, gorev).one().n <= p) return;
    this.sql.exec(
      `DELETE FROM ${tablo} WHERE gorev = ? AND n NOT IN (SELECT n FROM ${tablo} WHERE gorev = ? ORDER BY n DESC LIMIT ?)`,
      gorev, gorev, sinir,
    );
  }

  /** Saklama sınırları. Eşik (sınır × 1.1) aşılınca sınıra kadar silinir. En çok saatte bir (ya da borç dolunca) koşar;
   *  görev başına adım sınırı burada değil, adım yazılırken denetlenir (bütün adım tablosunu taramamak için). */
  private buda() {
    this.budamaBorcu = 0;
    this.koy('son_budama', simdi());
    const p = (n: number) => Math.floor(n * BUDAMA_PAYI);
    if (this.say('gorevler') > p(SAKLAMA.gorev)) {
      this.sql.exec(
        `DELETE FROM adimlar WHERE gorev IN (SELECT id FROM gorevler ORDER BY guncelleme DESC, id ASC LIMIT -1 OFFSET ?)`,
        SAKLAMA.gorev,
      );
      this.sql.exec(
        `DELETE FROM gorevler WHERE id IN (SELECT id FROM gorevler ORDER BY guncelleme DESC, id ASC LIMIT -1 OFFSET ?)`,
        SAKLAMA.gorev,
      );
      this.sql.exec('DELETE FROM adim_belirteci WHERE gorev NOT IN (SELECT id FROM gorevler)');
      this.etkinYenile(); // silinen eski görevlerin arasında süren iş olabilir
    }
    if (this.say('denetimler') > p(SAKLAMA.denetim)) {
      this.sql.exec(
        'DELETE FROM denetimler WHERE gorev IN (SELECT gorev FROM denetimler ORDER BY zaman DESC LIMIT -1 OFFSET ?)',
        SAKLAMA.denetim,
      );
    }
    for (const tablo of Object.keys(SIRA_SINIRI)) this.siraBuda(tablo);
    if (this.say('komutlar') > p(SAKLAMA.komut)) {
      this.sql.exec(
        'DELETE FROM komutlar WHERE id IN (SELECT id FROM komutlar ORDER BY olusturma DESC LIMIT -1 OFFSET ?)',
        SAKLAMA.komut,
      );
    }
    this.sql.exec('DELETE FROM kullanim WHERE gun < ?', istanbulGun(simdi() - SAKLAMA.kullanimGun * 86400));
  }

  /** Ofis listesindeki özet Dizin'de durur; değişince yazılır. */
  private async ozetGonder() {
    const ozet: JsonNesne = {
      son_kalp: this.al('son_kalp', null),
      durum: this.al('durum', null),
      etkin_is: this.etkinIs(),
      askida: this.al('askida', false),
      nesil: this.al('nesil', 0),
      nesil_min: this.al('nesil_min', 1),
    };
    const s = JSON.stringify(ozet);
    if (s === this.sonOzet) return;
    try {
      await (this.env.DIZIN.get(this.env.DIZIN.idFromName('dizin')) as unknown as Uzak<Dizin>).ozetYaz(this.id, ozet);
      this.sonOzet = s;
    } catch (e) {
      console.error('özet yazılamadı', e instanceof Error ? e.message : '');
    }
  }
}

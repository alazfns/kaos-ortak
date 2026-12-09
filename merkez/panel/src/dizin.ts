// Dizin: tekil Durable Object. Sahipler, oturumlar, ofis listesi (özetle), eşleştirme kodları, hatalı deneme kayıtları.
// Ofisin kendi verisi (görev, adım, mesaj, komut) burada DEĞİL, ofisin OfisKayit nesnesindedir.

import {DurableObject} from 'cloudflare:workers';
import {
  type Env,
  type Json,
  type JsonNesne,
  aktivasyonNormal,
  aktivasyonUret,
  b64url,
  hmacHex,
  kodGoster,
  kodNormal,
  kodUret,
  kurulumKomutu,
  metin,
  rastgele,
  sabitEsit,
  sha256hex,
  simdi,
  type Uzak,
} from './ortak';
import type {CihazBilgisi, OfisKayit} from './ofis';

const SEMA = `
CREATE TABLE IF NOT EXISTS sahipler (id TEXT PRIMARY KEY, kullanici TEXT UNIQUE NOT NULL, parola TEXT NOT NULL, olusturma INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS oturumlar (ozet TEXT PRIMARY KEY, sahip TEXT NOT NULL, olusturma INTEGER NOT NULL, son INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS ofisler (sira INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, ad TEXT NOT NULL, program TEXT NOT NULL, olusturma INTEGER NOT NULL, ozet TEXT);
CREATE TABLE IF NOT EXISTS esleme (ozet TEXT PRIMARY KEY, ofis TEXT NOT NULL, bitis INTEGER NOT NULL, kullanildi INTEGER NOT NULL DEFAULT 0,
  aktivasyon TEXT, hatali INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS esleme_ofis ON esleme(ofis);
CREATE TABLE IF NOT EXISTS davetler (ozet TEXT PRIMARY KEY, acan TEXT NOT NULL, bitis INTEGER NOT NULL, kullanildi INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS denemeler (anahtar TEXT NOT NULL, zaman INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS denemeler_az ON denemeler(anahtar, zaman);
`;

export const OTURUM_HAREKETSIZ_SN = 12 * 3600;
export const OTURUM_MUTLAK_SN = 14 * 24 * 3600;
const PENCERE_SN = 15 * 60;
const SINIR = {giris: 8, esle: 10};
/** Panel sırrıyla imzalı yönetim isteğinin oturum yerine geçen işareti (index.ts koyar). */
export const YONETIM_OZETI = 'yonetim';
/** Tek yönetici girişinin oturum sahibi (sahipler tablosundaki satır; parolası Cloudflare sırrında). */
const YONETICI = 'yonetici';
export const ESLEME_SURE_SN = 30 * 24 * 3600;   // 30 gün: uzak ofise gönderilen kurulum bağlantısı geç açılsa da çalışsın (Alaz, 9 Ara). Kod yine tek kullanımlık.
export const PROGRAMLAR = ['luca', 'eta'] as const;

export type Sonuc = {durum: number; hata?: string; bekle?: number; veri?: JsonNesne; ek?: JsonNesne};
/** Aktivasyon kodu kaç yanlış denemeden sonra geçersiz olur (kurulum kodu da onunla birlikte ölür). */
export const AKTIVASYON_HAKKI = 5;

/** Yönetici oturumu. `ofis` eski sütundur, kullanılmaz. */
type Oturum = {sahip: string; kullanici: string; ofis: string | null};

export class Dizin extends DurableObject<Env> {
  private sql: SqlStorage;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(SEMA);
    // Sonradan eklenen sütunlar (eski tek-ofis hesabı denemesi). Artık kullanılmıyor: doluysa hesap/davet kapalı.
    for (const [t, c] of [['sahipler', 'ofis'], ['davetler', 'ofis']]) {
      const var_ = this.sql.exec<{name: string}>(`PRAGMA table_info(${t})`).toArray().some(r => r.name === c);
      if (!var_) this.sql.exec(`ALTER TABLE ${t} ADD COLUMN ${c} TEXT`);
    }
    // Aktivasyon kodlu uzaktan kurulum (10 Ara): aktivasyon = kodun özetiyle bağlı HMAC, hatali = yanlış deneme sayısı.
    const eslemeSutunlari = this.sql.exec<{name: string}>('PRAGMA table_info(esleme)').toArray().map(r => r.name);
    if (!eslemeSutunlari.includes('aktivasyon')) this.sql.exec('ALTER TABLE esleme ADD COLUMN aktivasyon TEXT');
    if (!eslemeSutunlari.includes('hatali')) this.sql.exec('ALTER TABLE esleme ADD COLUMN hatali INTEGER NOT NULL DEFAULT 0');
  }

  // ---------- deneme sınırı ----------

  /** Sınırdaysa kaç saniye beklenmesi gerektiğini, değilse 0 döndürür. */
  private sinirda(anahtar: string, sinir: number): number {
    const t = simdi();
    const r = this.sql
      .exec<{n: number; ilk: number | null}>(
        'SELECT COUNT(*) AS n, MIN(zaman) AS ilk FROM denemeler WHERE anahtar = ? AND zaman > ?',
        anahtar,
        t - PENCERE_SN,
      )
      .one();
    return r.n >= sinir ? Math.max(1, (r.ilk ?? t) + PENCERE_SN - t) : 0;
  }

  private hataYaz(...anahtarlar: string[]) {
    const t = simdi();
    for (const a of anahtarlar) this.sql.exec('INSERT INTO denemeler (anahtar, zaman) VALUES (?, ?)', a, t);
    this.sql.exec('DELETE FROM denemeler WHERE zaman <= ?', t - PENCERE_SN);
  }

  private temizle(...anahtarlar: string[]) {
    for (const a of anahtarlar) this.sql.exec('DELETE FROM denemeler WHERE anahtar = ?', a);
  }

  // ---------- sahip ve oturum ----------

  private oturumBul(ozet: string): Oturum | null {
    // Panel sırrıyla imzalı yönetim isteği (index.ts doğrular): ortakla aynı yetki, hesapsız. Gerçek özet 64 hex olduğundan çakışmaz.
    if (ozet === YONETIM_OZETI) return {sahip: 'yonetim', kullanici: 'yonetim', ofis: null};
    const r = this.sql
      .exec<{sahip: string; kullanici: string; ofis: string | null; olusturma: number; son: number}>(
        'SELECT o.sahip, s.kullanici, s.ofis, o.olusturma, o.son FROM oturumlar o JOIN sahipler s ON s.id = o.sahip WHERE o.ozet = ?',
        ozet,
      )
      .toArray()[0];
    if (!r) return null;
    // Yalnız yönetici oturumu geçer. Eski kullanıcı adı/parola hesaplarının oturumu artık geçersiz.
    if (r.kullanici !== YONETICI) return null;
    const t = simdi();
    if (t - r.son > OTURUM_HAREKETSIZ_SN || t - r.olusturma > OTURUM_MUTLAK_SN) {
      this.sql.exec('DELETE FROM oturumlar WHERE ozet = ?', ozet);
      return null;
    }
    // Her istekte yazmamak için hareket zamanı dakikada bir güncellenir.
    if (t - r.son > 60) this.sql.exec('UPDATE oturumlar SET son = ? WHERE ozet = ?', t, ozet);
    return {sahip: r.sahip, kullanici: r.kullanici, ofis: r.ofis ?? null};
  }

  private oturumAc(sahip: string, ozet: string) {
    const t = simdi();
    this.sql.exec(
      'DELETE FROM oturumlar WHERE son < ? OR olusturma < ?',
      t - OTURUM_HAREKETSIZ_SN,
      t - OTURUM_MUTLAK_SN,
    );
    this.sql.exec('INSERT INTO oturumlar (ozet, sahip, olusturma, son) VALUES (?, ?, ?, ?)', ozet, sahip, t, t);
  }

  /** Yönetici parolası Cloudflare sırrıdır (YONETICI_PAROLASI, en az 12 karakter); koda ve depoya girmez. */
  private parolaAyarli(): boolean {
    return (this.env.YONETICI_PAROLASI ?? '').length >= 12;
  }

  async durum(ozet: string | null): Promise<JsonNesne> {
    const o = ozet ? this.oturumBul(ozet) : null;
    return {kurulu: this.parolaAyarli(), giris: !!o};
  }

  /** Tek yönetici girişi (DENK yönetici ekranı gibi): kullanıcı adı yok, yalnız yönetici parolası. */
  async giris(parola: unknown, ip: string, oturumOzeti: string): Promise<Sonuc> {
    if (!this.parolaAyarli()) return {durum: 503, hata: 'parola_ayarli_degil'};
    const ipAnahtar = `girisip:${ip}`;
    const bekle = this.sinirda(ipAnahtar, SINIR.giris);
    if (bekle) return {durum: 429, hata: 'deneme_siniri', bekle};
    const p = typeof parola === 'string' && parola.length <= 1024 ? parola : '';
    // Uzunluk sızmasın: iki tarafın özeti sabit sürede karşılaştırılır.
    const dogru = p.length > 0 && sabitEsit(await sha256hex(p), await sha256hex(this.env.YONETICI_PAROLASI!));
    if (!dogru) {
      this.hataYaz(ipAnahtar);
      return {durum: 401, hata: 'giris'};
    }
    this.temizle(ipAnahtar);
    let s = this.sql.exec<{id: string}>('SELECT id FROM sahipler WHERE kullanici = ?', YONETICI).toArray()[0];
    if (!s) {
      s = {id: crypto.randomUUID()};
      this.sql.exec('INSERT INTO sahipler (id, kullanici, parola, olusturma) VALUES (?, ?, ?, ?)', s.id, YONETICI, '-', simdi());
    }
    this.oturumAc(s.id, oturumOzeti);
    return {durum: 200, veri: {giris: true}};
  }

  async cikis(ozet: string): Promise<void> {
    this.sql.exec('DELETE FROM oturumlar WHERE ozet = ?', ozet);
  }

  /** Oturumu doğrular; `ofis` verilirse ofisin varlığını ve etkin eşleştirme kodunun bitişini de döndürür. */
  async oturum(ozet: string, ofis?: string): Promise<{kullanici: string; ofis: JsonNesne | null} | null> {
    const o = this.oturumBul(ozet);
    if (!o) return null;
    if (!ofis) return {kullanici: o.kullanici, ofis: null};
    const r = this.sql
      .exec<{id: string; ad: string; program: string}>('SELECT id, ad, program FROM ofisler WHERE id = ?', ofis)
      .toArray()[0];
    return {kullanici: o.kullanici, ofis: r ? {...r, esleme_bitis: this.eslemeBitis(ofis)} : null};
  }

  private eslemeBitis(ofis: string): number | null {
    const r = this.sql
      .exec<{b: number | null}>('SELECT MAX(bitis) AS b FROM esleme WHERE ofis = ? AND kullanildi = 0 AND bitis > ?', ofis, simdi())
      .one();
    return r.b ?? null;
  }

  // ---------- ofisler ----------

  async ofisler(ozet: string, once: number | null, adet: number): Promise<Sonuc> {
    const ben = this.oturumBul(ozet);
    if (!ben) return {durum: 401, hata: 'oturum'};
    const t = simdi();
    const satirlar = this.sql
      .exec<{sira: number; id: string; ad: string; program: string; olusturma: number; ozet: string | null; esleme_bitis: number | null}>(
        `SELECT o.sira, o.id, o.ad, o.program, o.olusturma, o.ozet,
           (SELECT MAX(bitis) FROM esleme e WHERE e.ofis = o.id AND e.kullanildi = 0 AND e.bitis > ?) AS esleme_bitis
         FROM ofisler o WHERE o.sira < ? AND (? IS NULL OR o.id = ?) ORDER BY o.sira DESC LIMIT ?`,
        t,
        once ?? Number.MAX_SAFE_INTEGER,
        ben.ofis,
        ben.ofis,
        adet + 1,
      )
      .toArray();
    const sayfa = satirlar.slice(0, adet);
    return {
      durum: 200,
      veri: {
        zaman: t,
        ofisler: sayfa.map(r => ({
          id: r.id,
          ad: r.ad,
          program: r.program,
          olusturma: r.olusturma,
          esleme_bitis: r.esleme_bitis,
          ozet: r.ozet ? (JSON.parse(r.ozet) as Json) : null,
        })),
        sonraki: satirlar.length > adet ? String(sayfa[sayfa.length - 1].sira) : null,
      },
    };
  }

  /** Yönetim yolu: ofisin muhasebe programı etiketini değiştirir (dizin + ofis nesnesi). Botun yeteneğini değiştirmez. */
  async programDegistir(ofis: unknown, program: unknown): Promise<Sonuc> {
    if (typeof ofis !== 'string' || !/^[0-9a-f-]{36}$/.test(ofis)) return {durum: 400, hata: 'ofis'};
    if (typeof program !== 'string' || !(PROGRAMLAR as readonly string[]).includes(program)) return {durum: 400, hata: 'program'};
    if (!this.sql.exec('SELECT 1 FROM ofisler WHERE id = ?', ofis).toArray().length) return {durum: 404, hata: 'ofis'};
    this.sql.exec('UPDATE ofisler SET program = ? WHERE id = ?', program, ofis);
    await this.ofisNesnesi(ofis).programYaz(program);
    return {durum: 200, veri: {ofis, program}};
  }

  async ofisAc(ozet: string, ad: unknown, program: unknown, panelUrl: string, sure: unknown): Promise<Sonuc> {
    const ben = this.oturumBul(ozet);
    if (!ben) return {durum: 401, hata: 'oturum'};
    if (ben.ofis) return {durum: 403, hata: 'yetki'};
    const a = metin(ad, 80, 1);
    if (!a) return {durum: 400, hata: 'ad'};
    if (typeof program !== 'string' || !(PROGRAMLAR as readonly string[]).includes(program)) return {durum: 400, hata: 'program'};
    const id = crypto.randomUUID();
    const t = simdi();
    this.sql.exec('INSERT INTO ofisler (id, ad, program, olusturma) VALUES (?, ?, ?, ?)', id, a, program, t);
    try {
      await this.ofisNesnesi(id).kur(id, a, program, t);
    } catch (e) {
      this.sql.exec('DELETE FROM ofisler WHERE id = ?', id);
      throw e;
    }
    const esleme = await this.kodYaz(id, panelUrl, sure);
    return {durum: 201, veri: {ofis: {id, ad: a, program, olusturma: t}, esleme}};
  }

  async kodYenile(ozet: string, ofis: string, panelUrl: string, sure: unknown, aktivasyonlu = false): Promise<Sonuc> {
    const ben = this.oturumBul(ozet);
    if (!ben) return {durum: 401, hata: 'oturum'};
    if (ben.ofis && ben.ofis !== ofis) return {durum: 404};
    if (!this.sql.exec('SELECT 1 FROM ofisler WHERE id = ?', ofis).toArray().length) return {durum: 404};
    return {durum: 200, veri: await this.kodYaz(ofis, panelUrl, sure, aktivasyonlu)};
  }

  /**
   * Yeni kod üretir; ofisin önceki kodları geçersiz olur. Depoda yalnız HMAC özeti durur.
   * `aktivasyonlu`: uzaktan kurulum. Bağlantı tek başına çalışmaz; eşleştirme ayrıca 6 rakamlı aktivasyon kodunu ister.
   * Merkez bağlantıyı gönderir, aktivasyon kodunu ayrı bir yoldan (telefonla) söyler: bağlantıyı ele geçiren kuramaz.
   */
  private async kodYaz(ofis: string, panelUrl: string, sure: unknown, aktivasyonlu = false): Promise<JsonNesne> {
    let sn = ESLEME_SURE_SN;
    if (this.env.TEST_KISA_SURE === '1' && typeof sure === 'number' && Number.isFinite(sure)) {
      sn = Math.min(ESLEME_SURE_SN, Math.max(1, Math.floor(sure)));
    }
    const kod = kodUret();
    const ozet = await hmacHex(this.env.PANEL_SECRET!, `esle:${kod}`);
    const bitis = simdi() + sn;
    this.sql.exec('DELETE FROM esleme WHERE ofis = ? OR bitis < ?', ofis, simdi() - 86400);
    const aktivasyon = aktivasyonlu ? aktivasyonUret() : null;
    const aktivasyonOzeti = aktivasyon ? await hmacHex(this.env.PANEL_SECRET!, `aktivasyon:${ozet}:${aktivasyon}`) : null;
    this.sql.exec('INSERT INTO esleme (ozet, ofis, bitis, aktivasyon) VALUES (?, ?, ?, ?)', ozet, ofis, bitis, aktivasyonOzeti);
    const goster = kodGoster(kod);
    return {kod: goster, bitis, sure: sn, komut: kurulumKomutu(panelUrl, goster), indir: `${panelUrl}/kur/${goster}`, aktivasyon};
  }

  /** Cihaz eşleştirme. Yanlış, süresi geçmiş ve kullanılmış kodun hepsi aynı 404'tür. */
  async esle(kod: unknown, aktivasyon: unknown, ip: string, cihaz: CihazBilgisi, panelUrl: string): Promise<Sonuc> {
    const anahtar = `esle:${ip}`;
    const bekle = this.sinirda(anahtar, SINIR.esle);
    if (bekle) return {durum: 429, hata: 'deneme_siniri', bekle};
    const k = kodNormal(kod);
    const ozet = k ? await hmacHex(this.env.PANEL_SECRET!, `esle:${k}`) : null;
    const r = ozet
      ? this.sql
          .exec<{ofis: string; aktivasyon: string | null; hatali: number}>(
            'SELECT ofis, aktivasyon, hatali FROM esleme WHERE ozet = ? AND kullanildi = 0 AND bitis > ?', ozet, simdi())
          .toArray()[0]
      : undefined;
    if (!r || !ozet) {
      this.hataYaz(anahtar);
      return {durum: 404};
    }
    if (r.aktivasyon) {
      // Uzaktan kurulum: kod doğru ama aktivasyon kodu da gerekli. Yanlış deneme sayılır; hak bitince kod ölür.
      const a = aktivasyonNormal(aktivasyon);
      if (!a) return {durum: 403, hata: 'aktivasyon_gerekli'};
      if (!sabitEsit(await hmacHex(this.env.PANEL_SECRET!, `aktivasyon:${ozet}:${a}`), r.aktivasyon)) {
        this.hataYaz(anahtar);
        const kalan = AKTIVASYON_HAKKI - (r.hatali + 1);
        if (kalan <= 0) this.sql.exec('DELETE FROM esleme WHERE ozet = ?', ozet);
        else this.sql.exec('UPDATE esleme SET hatali = hatali + 1 WHERE ozet = ?', ozet);
        return {durum: 403, hata: 'aktivasyon', ek: {kalan: Math.max(0, kalan)}};
      }
    }
    // Önce tüket (eşzamanlı ikinci kullanım göremesin), ofis tarafı başarısız olursa geri aç.
    this.sql.exec('UPDATE esleme SET kullanildi = 1 WHERE ozet = ?', ozet);
    try {
      const veri = await this.ofisNesnesi(r.ofis).esle(cihaz, panelUrl);
      if (!veri) throw new Error('ofis kaydı yok');
      this.temizle(anahtar);            // geçerli kodla eşleşen istemcinin önceki yanlış denemeleri sayılmaz
      return {durum: 200, veri: veri as unknown as JsonNesne};
    } catch (e) {
      this.sql.exec('UPDATE esleme SET kullanildi = 0 WHERE ozet = ?', ozet);
      console.error('eşleştirme ofis tarafında başarısız', e instanceof Error ? e.message : '');
      return {durum: 503, hata: 'gecici'};
    }
  }

  /** OfisKayit, özeti değişince buraya yazar: ofis listesi tek istekte, ofis nesneleri uyandırılmadan okunur. */
  async ozetYaz(ofis: string, ozet: JsonNesne): Promise<void> {
    this.sql.exec('UPDATE ofisler SET ozet = ? WHERE id = ?', JSON.stringify(ozet), ofis);
  }

  private ofisNesnesi(id: string) {
    return this.env.OFIS.get(this.env.OFIS.idFromName(id)) as unknown as Uzak<OfisKayit>;
  }
}

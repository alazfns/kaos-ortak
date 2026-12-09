// Dizin: tekil Durable Object. Sahipler, oturumlar, ofis listesi (özetle), eşleştirme kodları, hatalı deneme kayıtları.
// Ofisin kendi verisi (görev, adım, mesaj, komut) burada DEĞİL, ofisin OfisKayit nesnesindedir.

import {DurableObject} from 'cloudflare:workers';
import {
  type Env,
  type Json,
  type JsonNesne,
  b64url,
  b64urlCoz,
  enc,
  hmacHex,
  kodGoster,
  kodNormal,
  kodUret,
  kurulumKomutu,
  metin,
  rastgele,
  sabitEsit,
  simdi,
  type Uzak,
} from './ortak';
import type {CihazBilgisi, OfisKayit} from './ofis';

const SEMA = `
CREATE TABLE IF NOT EXISTS sahipler (id TEXT PRIMARY KEY, kullanici TEXT UNIQUE NOT NULL, parola TEXT NOT NULL, olusturma INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS oturumlar (ozet TEXT PRIMARY KEY, sahip TEXT NOT NULL, olusturma INTEGER NOT NULL, son INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS ofisler (sira INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, ad TEXT NOT NULL, program TEXT NOT NULL, olusturma INTEGER NOT NULL, ozet TEXT);
CREATE TABLE IF NOT EXISTS esleme (ozet TEXT PRIMARY KEY, ofis TEXT NOT NULL, bitis INTEGER NOT NULL, kullanildi INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS esleme_ofis ON esleme(ofis);
CREATE TABLE IF NOT EXISTS davetler (ozet TEXT PRIMARY KEY, acan TEXT NOT NULL, bitis INTEGER NOT NULL, kullanildi INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS denemeler (anahtar TEXT NOT NULL, zaman INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS denemeler_az ON denemeler(anahtar, zaman);
`;

export const OTURUM_HAREKETSIZ_SN = 12 * 3600;
export const OTURUM_MUTLAK_SN = 14 * 24 * 3600;
const PENCERE_SN = 15 * 60;
const SINIR = {giris: 5, girisIp: 20, kurulum: 5, esle: 10, davet: 5};
/** Panel sırrıyla imzalı yönetim isteğinin oturum yerine geçen işareti (index.ts koyar). */
export const YONETIM_OZETI = 'yonetim';
export const DAVET_SURE_SN = 7 * 24 * 3600;
export const ESLEME_SURE_SN = 30 * 24 * 3600;   // 30 gün: müşteriye gönderilen kurulum bağlantısı geç açılsa da çalışsın (Alaz, 9 Ara). Kod yine tek kullanımlık.
const KULLANICI_RE = /^[a-z0-9._-]{3,40}$/;
export const PROGRAMLAR = ['luca', 'eta'] as const;

export type Sonuc = {durum: number; hata?: string; bekle?: number; veri?: JsonNesne};

/** ofis: null = ortak (bütün ofisler, yönetim yetkisi); dolu = müşteri (yalnız o ofis, yönetim düğmeleri kapalı). */
type Oturum = {sahip: string; kullanici: string; ofis: string | null};

function turSayisi(env: Env): number {
  const n = Number(env.PBKDF2_TUR ?? 100000);
  // Workers WebCrypto PBKDF2 için 100000 turun üstünü desteklemez.
  return Number.isSafeInteger(n) ? Math.min(100000, Math.max(10000, n)) : 100000;
}

async function pbkdf2(parola: string, tuz: Uint8Array, tur: number): Promise<Uint8Array> {
  const k = await crypto.subtle.importKey('raw', enc.encode(parola), 'PBKDF2', false, ['deriveBits']);
  return new Uint8Array(await crypto.subtle.deriveBits({name: 'PBKDF2', hash: 'SHA-256', salt: tuz, iterations: tur}, k, 256));
}

/** Kayıt biçimi: pbkdf2$sha256$tur$tuz$ozet (tuz ve özet base64url). */
async function parolaOzetle(parola: string, tur: number): Promise<string> {
  const tuz = rastgele(16);
  return `pbkdf2$sha256$${tur}$${b64url(tuz)}$${b64url(await pbkdf2(parola, tuz, tur))}`;
}

async function parolaDogrula(parola: string, kayit: string): Promise<boolean> {
  const p = kayit.split('$');
  if (p.length !== 5 || p[0] !== 'pbkdf2' || p[1] !== 'sha256') return false;
  const tur = Number(p[2]);
  const tuz = b64urlCoz(p[3]);
  if (!Number.isSafeInteger(tur) || tur < 1 || tur > 100000 || !tuz) return false;
  return sabitEsit(b64url(await pbkdf2(parola, tuz, tur)), p[4]);
}

export class Dizin extends DurableObject<Env> {
  private sql: SqlStorage;
  private sahipVarMi: boolean | undefined;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(SEMA);
    // Sonradan eklenen sütunlar: ofis dolu = müşteri hesabı/daveti (yalnız o ofis).
    for (const [t, c] of [['sahipler', 'ofis'], ['davetler', 'ofis']]) {
      const var_ = this.sql.exec<{name: string}>(`PRAGMA table_info(${t})`).toArray().some(r => r.name === c);
      if (!var_) this.sql.exec(`ALTER TABLE ${t} ADD COLUMN ${c} TEXT`);
    }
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

  private sahipVar(): boolean {
    return (this.sahipVarMi ??= this.sql.exec('SELECT 1 FROM sahipler LIMIT 1').toArray().length > 0);
  }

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
    // Panel yalnız KAOS ekibinin (ortak). Ofise bağlı (eski müşteri) hesabın oturumu geçersiz.
    if (r.ofis) return null;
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

  async durum(ozet: string | null): Promise<JsonNesne> {
    const o = ozet ? this.oturumBul(ozet) : null;
    return {kurulu: this.sahipVar(), giris: !!o, kullanici: o?.kullanici ?? null, rol: o ? (o.ofis ? 'musteri' : 'ortak') : null, ofis: o?.ofis ?? null};
  }

  async kurulum(kod: unknown, kullanici: unknown, parola: unknown, ip: string, oturumOzeti: string): Promise<Sonuc> {
    if (this.sahipVar()) return {durum: 404};
    const anahtar = `kurulum:${ip}`;
    const bekle = this.sinirda(anahtar, SINIR.kurulum);
    if (bekle) return {durum: 429, hata: 'deneme_siniri', bekle};
    const gercek = this.env.KURULUM_KODU ?? '';
    if (gercek.length < 8) return {durum: 503, hata: 'kurulum_kapali'};
    if (typeof kod !== 'string' || !sabitEsit(kod.trim(), gercek)) {
      this.hataYaz(anahtar);
      return {durum: 403, hata: 'kurulum_kodu'};
    }
    const k = typeof kullanici === 'string' ? kullanici.trim().toLowerCase() : '';
    if (!KULLANICI_RE.test(k)) return {durum: 400, hata: 'kullanici'};
    if (typeof parola !== 'string' || parola.length < 10 || parola.length > 200) return {durum: 400, hata: 'parola'};
    const kayit = await parolaOzetle(parola, turSayisi(this.env));
    // Özetleme sırasında başka bir kurulum isteği bitmiş olabilir.
    this.sahipVarMi = undefined;
    if (this.sahipVar()) return {durum: 404};
    const id = crypto.randomUUID();
    this.sql.exec('INSERT INTO sahipler (id, kullanici, parola, olusturma) VALUES (?, ?, ?, ?)', id, k, kayit, simdi());
    this.sahipVarMi = true;
    this.temizle(anahtar);
    this.oturumAc(id, oturumOzeti);
    return {durum: 200, veri: {kullanici: k}};
  }

  async giris(kullanici: unknown, parola: unknown, ip: string, oturumOzeti: string): Promise<Sonuc> {
    const k = typeof kullanici === 'string' ? kullanici.trim().toLowerCase().slice(0, 60) : '';
    const cift = `giris:${k}|${ip}`;
    const ipAnahtar = `girisip:${ip}`;
    const bekle = Math.max(this.sinirda(cift, SINIR.giris), this.sinirda(ipAnahtar, SINIR.girisIp));
    if (bekle) return {durum: 429, hata: 'deneme_siniri', bekle};
    const p = typeof parola === 'string' && parola.length <= 200 ? parola : '';
    const s = KULLANICI_RE.test(k)
      ? this.sql
          .exec<{id: string; parola: string; ofis: string | null}>('SELECT id, parola, ofis FROM sahipler WHERE kullanici = ?', k)
          .toArray()[0]
      : undefined;
    // Kullanıcı yoksa da aynı süre harcanır: varlık zamanlamadan anlaşılmasın.
    const kayit = s?.parola ?? `pbkdf2$sha256$${turSayisi(this.env)}$AAAAAAAAAAAAAAAAAAAAAA$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA`;
    const dogru = (await parolaDogrula(p, kayit)) && !!s && p.length > 0;
    if (!dogru || !s) {
      this.hataYaz(cift, ipAnahtar);
      return {durum: 401, hata: 'giris'};
    }
    // Ofise bağlı (eski müşteri) hesap: panel yalnız ekibin; parolası doğru olsa da oturum açılmaz.
    if (s.ofis) return {durum: 403, hata: 'hesap_kapali'};
    this.temizle(cift, ipAnahtar);
    this.oturumAc(s.id, oturumOzeti);
    return {durum: 200, veri: {kullanici: k, rol: s.ofis ? 'musteri' : 'ortak', ofis: s.ofis ?? null}};
  }

  /** Girişli kullanıcı, bir kişinin kendi hesabını açabileceği tek kullanımlık kod üretir. Depoda yalnız HMAC özeti durur. */
  async davetAc(oturumOzeti: string | null, ofis: unknown = null): Promise<Sonuc> {
    // oturumOzeti null: panel sırrıyla imzalı yönetim isteği (index.ts doğrular); hesap açılmadan da davet üretilebilir.
    const o = oturumOzeti ? this.oturumBul(oturumOzeti) : {sahip: 'yonetim', ofis: null};
    if (!o) return {durum: 401, hata: 'oturum'};
    // Panel yalnız ekibin: ofise bağlı (müşteri) davet yok.
    if (o.ofis || (ofis !== null && ofis !== undefined && ofis !== '')) return {durum: 400, hata: 'musteri_hesabi_yok'};
    ofis = null;
    const kod = kodUret();
    const ozet = await hmacHex(this.env.PANEL_SECRET!, `davet:${kod}`);
    const bitis = simdi() + DAVET_SURE_SN;
    this.sql.exec('DELETE FROM davetler WHERE bitis < ?', simdi() - 86400); // süresi geçeni bir gün sonra siler
    this.sql.exec('INSERT INTO davetler (ozet, acan, bitis, ofis) VALUES (?, ?, ?, ?)', ozet, o.sahip, bitis, ofis as string | null);
    return {durum: 201, veri: {kod: kodGoster(kod), bitis, sure: DAVET_SURE_SN, ofis: ofis as string | null}};
  }

  /** Davet koduyla yeni hesap. Yanlış, süresi geçmiş ve kullanılmış kodun hepsi aynı cevaptır. */
  async davetKabul(kod: unknown, kullanici: unknown, parola: unknown, ip: string, oturumOzeti: string): Promise<Sonuc> {
    const anahtar = `davet:${ip}`;
    const bekle = this.sinirda(anahtar, SINIR.davet);
    if (bekle) return {durum: 429, hata: 'deneme_siniri', bekle};
    const kn = kodNormal(kod);
    const ozet = kn ? await hmacHex(this.env.PANEL_SECRET!, `davet:${kn}`) : null;
    const gecerli = () =>
      !!ozet && this.sql.exec('SELECT 1 FROM davetler WHERE ozet = ? AND kullanildi = 0 AND bitis > ?', ozet, simdi()).toArray().length > 0;
    if (!gecerli()) {
      this.hataYaz(anahtar);
      return {durum: 403, hata: 'davet_kodu'};
    }
    const k = typeof kullanici === 'string' ? kullanici.trim().toLowerCase() : '';
    if (!KULLANICI_RE.test(k)) return {durum: 400, hata: 'kullanici'};
    if (typeof parola !== 'string' || parola.length < 10 || parola.length > 200) return {durum: 400, hata: 'parola'};
    const varMi = () => this.sql.exec('SELECT 1 FROM sahipler WHERE kullanici = ?', k).toArray().length > 0;
    if (varMi()) return {durum: 409, hata: 'kullanici_var'};
    const kayit = await parolaOzetle(parola, turSayisi(this.env));
    // Özetleme sırasında kod kullanılmış ya da ad alınmış olabilir.
    if (!gecerli()) return {durum: 403, hata: 'davet_kodu'};
    if (varMi()) return {durum: 409, hata: 'kullanici_var'};
    const davetOfis = this.sql.exec<{ofis: string | null}>('SELECT ofis FROM davetler WHERE ozet = ?', ozet).one().ofis ?? null;
    if (davetOfis) return {durum: 403, hata: 'davet_kodu'}; // eski müşteri daveti: panel yalnız ekibin
    this.sql.exec('UPDATE davetler SET kullanildi = 1 WHERE ozet = ?', ozet);
    const id = crypto.randomUUID();
    this.sql.exec('INSERT INTO sahipler (id, kullanici, parola, olusturma, ofis) VALUES (?, ?, ?, ?, ?)', id, k, kayit, simdi(), davetOfis);
    this.sahipVarMi = true;
    this.temizle(anahtar);
    this.oturumAc(id, oturumOzeti);
    return {durum: 200, veri: {kullanici: k, rol: davetOfis ? 'musteri' : 'ortak', ofis: davetOfis}};
  }

  async cikis(ozet: string): Promise<void> {
    this.sql.exec('DELETE FROM oturumlar WHERE ozet = ?', ozet);
  }

  /** Oturumu doğrular; `ofis` verilirse ofisin varlığını ve etkin eşleştirme kodunun bitişini de döndürür. */
  async oturum(ozet: string, ofis?: string): Promise<{kullanici: string; ofis: JsonNesne | null; musteri: boolean} | null> {
    const o = this.oturumBul(ozet);
    if (!o) return null;
    if (!ofis) return {kullanici: o.kullanici, ofis: null, musteri: !!o.ofis};
    if (o.ofis && o.ofis !== ofis) return {kullanici: o.kullanici, ofis: null, musteri: true};
    const r = this.sql
      .exec<{id: string; ad: string; program: string}>('SELECT id, ad, program FROM ofisler WHERE id = ?', ofis)
      .toArray()[0];
    return {kullanici: o.kullanici, ofis: r ? {...r, esleme_bitis: this.eslemeBitis(ofis)} : null, musteri: !!o.ofis};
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

  /** Yönetim yolu: hesapları listeler ya da bir hesabı ortak yapar. Ofise bağlı hesap artık açılamaz. */
  async rolDegistir(kullanici: unknown, ofis: unknown): Promise<Sonuc> {
    const liste = () => this.sql.exec<{kullanici: string; ofis: string | null}>('SELECT kullanici, ofis FROM sahipler ORDER BY olusturma').toArray()
      .map(r => ({kullanici: r.kullanici, rol: r.ofis ? 'musteri' : 'ortak', ofis: r.ofis ?? null}));
    if (kullanici === undefined || kullanici === null || kullanici === '') return {durum: 200, veri: {hesaplar: liste()}};
    const k = typeof kullanici === 'string' ? kullanici.trim().toLowerCase() : '';
    const s = this.sql.exec<{id: string; ofis: string | null}>('SELECT id, ofis FROM sahipler WHERE kullanici = ?', k).toArray()[0];
    if (!s) return {durum: 404, hata: 'kullanici'};
    // Panel yalnız ekibin: hesap yalnız ortak yapılabilir (eski müşteri hesabı böyle açılır).
    if (ofis !== null && ofis !== undefined && ofis !== '') return {durum: 400, hata: 'musteri_hesabi_yok'};
    const yeni: string | null = null;
    this.sql.exec('UPDATE sahipler SET ofis = ? WHERE id = ?', yeni, s.id);
    return {durum: 200, veri: {kullanici: k, rol: yeni ? 'musteri' : 'ortak', ofis: yeni}};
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

  async kodYenile(ozet: string, ofis: string, panelUrl: string, sure: unknown): Promise<Sonuc> {
    const ben = this.oturumBul(ozet);
    if (!ben) return {durum: 401, hata: 'oturum'};
    if (ben.ofis && ben.ofis !== ofis) return {durum: 404};
    if (!this.sql.exec('SELECT 1 FROM ofisler WHERE id = ?', ofis).toArray().length) return {durum: 404};
    return {durum: 200, veri: await this.kodYaz(ofis, panelUrl, sure)};
  }

  /** Yeni kod üretir; ofisin önceki kodları geçersiz olur. Depoda yalnız HMAC özeti durur. */
  private async kodYaz(ofis: string, panelUrl: string, sure: unknown): Promise<JsonNesne> {
    let sn = ESLEME_SURE_SN;
    if (this.env.TEST_KISA_SURE === '1' && typeof sure === 'number' && Number.isFinite(sure)) {
      sn = Math.min(ESLEME_SURE_SN, Math.max(1, Math.floor(sure)));
    }
    const kod = kodUret();
    const ozet = await hmacHex(this.env.PANEL_SECRET!, `esle:${kod}`);
    const bitis = simdi() + sn;
    this.sql.exec('DELETE FROM esleme WHERE ofis = ? OR bitis < ?', ofis, simdi() - 86400);
    this.sql.exec('INSERT INTO esleme (ozet, ofis, bitis) VALUES (?, ?, ?)', ozet, ofis, bitis);
    const goster = kodGoster(kod);
    return {kod: goster, bitis, sure: sn, komut: kurulumKomutu(panelUrl, goster), indir: `${panelUrl}/kur/${goster}`};
  }

  /** Cihaz eşleştirme. Yanlış, süresi geçmiş ve kullanılmış kodun hepsi aynı 404'tür. */
  async esle(kod: unknown, ip: string, cihaz: CihazBilgisi, panelUrl: string): Promise<Sonuc> {
    const anahtar = `esle:${ip}`;
    const bekle = this.sinirda(anahtar, SINIR.esle);
    if (bekle) return {durum: 429, hata: 'deneme_siniri', bekle};
    const k = kodNormal(kod);
    const ozet = k ? await hmacHex(this.env.PANEL_SECRET!, `esle:${k}`) : null;
    const r = ozet
      ? this.sql
          .exec<{ofis: string}>('SELECT ofis FROM esleme WHERE ozet = ? AND kullanildi = 0 AND bitis > ?', ozet, simdi())
          .toArray()[0]
      : undefined;
    if (!r || !ozet) {
      this.hataYaz(anahtar);
      return {durum: 404};
    }
    // Önce tüket (eşzamanlı ikinci kullanım göremesin), ofis tarafı başarısız olursa geri aç.
    this.sql.exec('UPDATE esleme SET kullanildi = 1 WHERE ozet = ?', ozet);
    try {
      const veri = await this.ofisNesnesi(r.ofis).esle(cihaz, panelUrl);
      if (!veri) throw new Error('ofis kaydı yok');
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

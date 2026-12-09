// Ortak yardımcılar: kriptografi, kodlama, cevap kalıpları, ortam tanımı.
// Bu dosyada iş kuralı yoktur; kurallar dizin.ts ve ofis.ts içindedir.

import type {Dizin} from './dizin';
import type {OfisKayit} from './ofis';

export interface Env {
  ASSETS: Fetcher;
  DIZIN: DurableObjectNamespace<Dizin>;
  OFIS: DurableObjectNamespace<OfisKayit>;
  // Service binding'ler: yönetim çağrısı yayında bunlardan gider (*_YONETIM_URL verilmişse o adres öne geçer).
  GATE?: Fetcher;
  MODEL?: Fetcher;
  // Sırlar
  GATE_SECRET?: string;
  MODEL_SECRET?: string;
  PANEL_SECRET?: string;
  /** Tek yönetici girişinin parolası (en az 12 karakter). `wrangler secret put YONETICI_PAROLASI` ile Alaz girer. */
  YONETICI_PAROLASI?: string;
  // Değişkenler
  GATE_URL?: string;
  MODEL_URL?: string;
  PANEL_URL?: string;
  GATE_YONETIM_URL?: string;
  MODEL_YONETIM_URL?: string;
  PBKDF2_TUR?: string;
  /** İsteğe bağlı JSON: model adı -> {giris, cikis, onbellek?, yazma?} (milyon belirteç başına USD). Tanımsızsa tutar gösterilmez. */
  FIYATLAR?: string;
  /** Yalnız yerel test: "1" ise eşleştirme kodu süresi istekle kısaltılabilir. Yayında TANIMLANMAZ. */
  TEST_KISA_SURE?: string;
}

/** Ofis servisinin eşleştirme komutu. Tek kaynak burasıdır; arayüz sunucudan gelen metni gösterir.
 *  Bayrak adları ofis komut satırıyla aynı olmalıdır (ofis/kaos_ofis/__main__.py: `esle --panel … --kod …`). */
// Tek satır, boş bir Windows bilgisayarında PowerShell'e yapıştırılır: kodu indirir, eşler, servisi başlatır.
// Git gerekmez (yalnız Python 3.11+). Eşleşme başarısızsa servis başlatılmaz. Yollar / ile yazılır: PowerShell kabul eder,
// ters bölü ise JS dizgesinde kaçış olarak yutulur.
export const KURULUM_KOMUTU =
  '$d="$env:ProgramData/KAOS/kod"; New-Item -ItemType Directory -Force $d | Out-Null; ' +
  'Invoke-WebRequest https://github.com/alazfns/kaos-ortak/archive/refs/heads/main.zip -OutFile "$d/kaos.zip"; ' +
  'Expand-Archive "$d/kaos.zip" $d -Force; cd "$d/kaos-ortak-main/ofis"; ' +
  'python -m kaos_ofis esle --panel {PANEL_URL} --kod {KOD}; if ($LASTEXITCODE -eq 0) { python -m kaos_ofis calistir }';

// RPC sınırından geçen değerler. Derin özyinelemeli tip RPC tip çıkarımını boğduğu için gevşek tutuldu.
export type Json = unknown;
export type JsonNesne = Record<string, unknown>;

/** DO saplamasının yalnız açık async yöntemleri. RPC tip çıkarımı (Rpc.Result) bu gevşek tiplerle "never" ürettiği için
 *  saplamalar bu tipe çevrilerek kullanılır; çalışma zamanı davranışı aynıdır (yapılandırılmış klonlama). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Uzak<T> = {[K in keyof T as T[K] extends (...a: any[]) => Promise<unknown> ? K : never]: T[K]};

export const enc = new TextEncoder();
export const dec = new TextDecoder();

export const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export const simdi = () => Math.floor(Date.now() / 1000);

export function hex(b: ArrayBuffer | Uint8Array): string {
  const u = b instanceof Uint8Array ? b : new Uint8Array(b);
  let s = '';
  for (const x of u) s += x.toString(16).padStart(2, '0');
  return s;
}

export async function sha256hex(d: string | ArrayBuffer | Uint8Array): Promise<string> {
  const veri = typeof d === 'string' ? enc.encode(d) : d;
  return hex(await crypto.subtle.digest('SHA-256', veri));
}

const anahtarlar = new Map<string, CryptoKey>();

/** H(sır, metin) = HMAC-SHA256, küçük harf onaltılık (MERKEZ-PROTOKOLU bölüm 2). */
export async function hmacHex(sir: string, metin: string): Promise<string> {
  let k = anahtarlar.get(sir);
  if (!k) {
    k = await crypto.subtle.importKey('raw', enc.encode(sir), {name: 'HMAC', hash: 'SHA-256'}, false, ['sign']);
    if (anahtarlar.size > 256) anahtarlar.clear();
    anahtarlar.set(sir, k);
  }
  return hex(await crypto.subtle.sign('HMAC', k, enc.encode(metin)));
}

/** Uzunluktan bağımsız sabit süreli karşılaştırma. */
export function sabitEsit(a: string, b: string): boolean {
  const n = Math.max(a.length, b.length);
  let f = a.length ^ b.length;
  for (let i = 0; i < n; i++) f |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return f === 0;
}

export function b64url(b: Uint8Array): string {
  let s = '';
  for (const x of b) s += String.fromCharCode(x);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function b64urlCoz(s: string): Uint8Array | null {
  if (!/^[A-Za-z0-9_-]*$/.test(s)) return null;
  try {
    const t = atob(s.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (s.length % 4)) % 4));
    return Uint8Array.from(t, c => c.charCodeAt(0));
  } catch {
    return null;
  }
}

export const rastgele = (n: number) => crypto.getRandomValues(new Uint8Array(n));

// Eşleştirme kodu: 12 karakter Crockford base32 (60 bit). 256, 32'nin katı olduğu için "& 31" eşit dağılımlıdır.
const CROCKFORD = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

export function kodUret(): string {
  let s = '';
  for (const x of rastgele(12)) s += CROCKFORD[x & 31];
  return s;
}

/** Kullanıcının yazdığı kodu tek biçime indirir: büyük harf, tire/boşluk yok, I/L→1, O→0. */
export function kodNormal(g: unknown): string | null {
  if (typeof g !== 'string' || g.length > 40) return null;
  const s = g.toUpperCase().replace(/[\s-]/g, '').replace(/[IL]/g, '1').replace(/O/g, '0');
  return /^[0-9A-HJKMNP-TV-Z]{12}$/.test(s) ? s : null;
}

/** Aktivasyon kodu: uzaktan kurulumda bağlantıdan ayrı bir yoldan söylenen 6 rakam. Deneme hakkı sınırlıdır (dizin.ts). */
export function aktivasyonUret(): string {
  for (;;) {
    const [a, b, c, d] = rastgele(4);
    const n = ((a << 24) | (b << 16) | (c << 8) | d) >>> 0;
    if (n < 4_294_000_000) return String(n % 1_000_000).padStart(6, '0');   // eşit dağılım için üstteki artık atılır
  }
}

/** Yazılan aktivasyon kodunu tek biçime indirir: yalnız rakamlar, tam 6 hane. */
export function aktivasyonNormal(g: unknown): string | null {
  if (typeof g !== 'string' && typeof g !== 'number') return null;
  const s = String(g).replace(/[\s-]/g, '');
  return /^\d{6}$/.test(s) ? s : null;
}

export const kodGoster = (k: string) => `${k.slice(0, 4)}-${k.slice(4, 8)}-${k.slice(8)}`;

export function kurulumKomutu(panelUrl: string, kod: string): string {
  return KURULUM_KOMUTU.replace('{PANEL_URL}', panelUrl).replace('{KOD}', kod);
}

/** İmleç: ters çevrilmesi zor olmayan ama istemcinin içini bilmesi gerekmeyen metin. */
export function imlecYaz(parcalar: (string | number)[]): string {
  return b64url(enc.encode(JSON.stringify(parcalar)));
}

export function imlecOku(s: string | null): (string | number)[] | null {
  if (!s || s.length > 400) return null;
  const b = b64urlCoz(s);
  if (!b) return null;
  try {
    const v: unknown = JSON.parse(dec.decode(b));
    return Array.isArray(v) && v.every(x => typeof x === 'string' || typeof x === 'number') ? v : null;
  } catch {
    return null;
  }
}

export function json(veri: unknown, durum = 200, ek?: Record<string, string>): Response {
  const h = new Headers(ek);
  h.set('Content-Type', 'application/json; charset=utf-8');
  return new Response(JSON.stringify(veri), {status: durum, headers: h});
}

/** Gövdesiz cevap (bilinmeyen yol, yanlış eşleştirme kodu: hepsi aynı görünür). */
export const bos = (durum = 404) => new Response(null, {status: durum});

export const hata = (durum: number, kod: string, ek?: JsonNesne, basliklar?: Record<string, string>) =>
  json({hata: kod, ...ek}, durum, basliklar);

/** Panelin kendi kökeni: PANEL_URL varsa ondan, yoksa isteğin kendisinden. */
export function panelKoken(env: Env, istekUrl: URL): string {
  if (env.PANEL_URL) {
    try {
      return new URL(env.PANEL_URL).origin;
    } catch {
      /* geçersiz değişken: isteğin kökenine düş */
    }
  }
  return istekUrl.origin;
}

/** Metin alanı temizliği: kontrol karakteri yok, uzunluk sınırı. Geçersizse null. */
export function metin(v: unknown, enCok: number, enAz = 0): string | null {
  if (typeof v !== 'string') return null;
  const s = v.normalize('NFC').trim();
  if (s.length < enAz || s.length > enCok) return null;
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(s)) return null;
  return s;
}

/** Unix saniye: sayı ya da ISO metin kabul edilir. */
export function unixSn(v: unknown): number | null {
  if (typeof v === 'number' && Number.isFinite(v) && v > 0) {
    // Milisaniye gönderilmişse saniyeye indir.
    return Math.floor(v > 1e12 ? v / 1000 : v);
  }
  if (typeof v === 'string' && v.length < 40) {
    const t = Date.parse(v);
    if (Number.isFinite(t)) return Math.floor(t / 1000);
  }
  return null;
}

export const sayi = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) && v >= 0 && v < 1e15 ? Math.floor(v) : null;

/** Türkiye saatiyle gün (UTC+3, yaz saati yok). Sayaçların gün sınırı budur. */
export const istanbulGun = (sn: number) => new Date((sn + 3 * 3600) * 1000).toISOString().slice(0, 10);

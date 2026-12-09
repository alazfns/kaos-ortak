// Model fiyat tablosu ve tahmini tutar. Fiyat KOD İÇİNDE YOKTUR: yalnız FIYATLAR panel değişkeninden gelir
// (biçim: panel/README.md, "Tahmini tutar"). Tanımsız model için tutar hesaplanmaz, uydurma fiyat kullanılmaz.

export interface Fiyat {
  /** Milyon girdi belirteci başına USD (önbellek dışı). */
  giris: number;
  /** Milyon çıktı belirteci başına USD. */
  cikis: number;
  /** Milyon önbellekten okunan belirteç başına USD. Yoksa, önbellekten okuma olan satırın tutarı hesaplanmaz. */
  onbellek?: number;
  /** Milyon önbelleğe yazılan belirteç başına USD. Yoksa, önbelleğe yazma olan satırın tutarı hesaplanmaz. */
  yazma?: number;
}

export interface FiyatTablosu {
  modeller: Map<string, Fiyat>;
  /** Okunamayan ya da geçersiz girdiler (kullanıcıya gösterilir; sessizce yutulmaz). */
  hata: string | null;
}

const sayiMi = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v) && v >= 0;

/** FIYATLAR değişkenini (JSON metin) okur. Boş/yok: tablo boş, hata yok. Bozuk JSON: tablo boş, hata var. */
export function fiyatlariOku(ham: string | undefined | null): FiyatTablosu {
  const bos: FiyatTablosu = {modeller: new Map(), hata: null};
  if (!ham || !ham.trim()) return bos;
  let j: unknown;
  try {
    j = JSON.parse(ham);
  } catch {
    return {...bos, hata: 'FIYATLAR geçerli JSON değil'};
  }
  if (!j || typeof j !== 'object' || Array.isArray(j)) return {...bos, hata: 'FIYATLAR bir nesne olmalı (model adı: fiyat)'};
  const gecersiz: string[] = [];
  for (const [ad, v] of Object.entries(j as Record<string, unknown>)) {
    const x = v && typeof v === 'object' ? (v as Record<string, unknown>) : null;
    if (!x || !sayiMi(x.giris) || !sayiMi(x.cikis) || (x.onbellek !== undefined && !sayiMi(x.onbellek)) || (x.yazma !== undefined && !sayiMi(x.yazma))) {
      gecersiz.push(ad.slice(0, 60));
      continue;
    }
    bos.modeller.set(ad.toLowerCase(), {giris: x.giris, cikis: x.cikis, onbellek: x.onbellek as number | undefined, yazma: x.yazma as number | undefined});
  }
  if (gecersiz.length) bos.hata = `FIYATLAR içinde geçersiz girdi atlandı: ${gecersiz.slice(0, 5).join(', ')}`;
  return bos;
}

/** Tam eşleşme, yoksa en uzun önek eşleşmesi (sağlayıcı "model-20260101" gibi sürümlü ad döndürebilir). */
export function fiyatBul(t: FiyatTablosu, model: string): Fiyat | null {
  const m = model.toLowerCase();
  const tam = t.modeller.get(m);
  if (tam) return tam;
  let en: string | null = null;
  for (const k of t.modeller.keys()) if (m.startsWith(k) && (!en || k.length > en.length)) en = k;
  return en ? t.modeller.get(en)! : null;
}

export interface KullanimSatiri {
  model: string;
  saglayici: string | null;
  giris: number;
  onbellek: number;
  yazma: number;
  cikis: number;
}

export type TutarNedeni = 'fiyat_yok' | 'onbellek_fiyati_yok' | 'yazma_fiyati_yok';

/**
 * Bir satırın tahmini tutarı (USD). Sağlayıcıya göre sayım farkı:
 *  - anthropic: giris yalnız önbellek dışı girdidir; onbellek (okuma) ve yazma ayrı kalemlerdir.
 *  - diğerleri (OpenAI uyumlu, Gemini): giris toplam girdidir, önbellek ve yazma onun içindedir; ayrık girdi = giris - onbellek - yazma.
 */
export function tutarHesapla(t: FiyatTablosu, s: KullanimSatiri): {tutar: number | null; neden?: TutarNedeni} {
  const f = fiyatBul(t, s.model);
  if (!f) return {tutar: null, neden: 'fiyat_yok'};
  if (s.onbellek > 0 && f.onbellek === undefined) return {tutar: null, neden: 'onbellek_fiyati_yok'};
  if (s.yazma > 0 && f.yazma === undefined) return {tutar: null, neden: 'yazma_fiyati_yok'};
  const ayrik = s.saglayici === 'anthropic' ? s.giris : Math.max(0, s.giris - s.onbellek - s.yazma);
  const usd = (ayrik * f.giris + s.onbellek * (f.onbellek ?? 0) + s.yazma * (f.yazma ?? 0) + s.cikis * f.cikis) / 1e6;
  return {tutar: usd};
}

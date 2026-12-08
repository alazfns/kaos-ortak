// Panel → kapı / model geçidi yönetim çağrısı (MERKEZ-PROTOKOLU bölüm 2, "Yönetim imzası").
// Yol önceliği: *_YONETIM_URL değişkeni → service binding (GATE / MODEL) → yok (çağrı "iletilemedi" kalır).
// Yayında adres değişkeni boş bırakılır, çağrı service binding'den gider (genel ağa çıkmaz). Yerel zincirde ve
// testte adres açıkça verilir; binding tanımlı olsa da o adres kullanılır (yerelde binding'in karşısı çalışmıyor olabilir).

import {type Env, hmacHex, sha256hex, simdi} from './ortak';

export type Hedef = 'kapi' | 'model';
export type YonetimSonucu = {ok: true; veri: unknown} | {ok: false; hata: string};

export const YONETIM_YOLU: Record<Hedef, string> = {
  kapi: '/v1/admin/office',
  model: '/v1/yonetim/ofis',
};

/** `zaman + "." + H(sır, "admin:" + zaman + "." + sha256hex(imzalanan))`.
 *  İmzalanan metin yönteme göre değişir: POST'ta gövde, GET'te yol + sorgu (gövde olmadığı için).
 *  Karşı taraftaki doğrulama: gate/src/index.ts (yalnız POST) ve model/src/index.ts (POST gövde, GET yol + sorgu). */
export async function yonetimImzasi(sir: string, imzalanan: string, zaman = simdi()): Promise<string> {
  return `${zaman}.${await hmacHex(sir, `admin:${zaman}.${await sha256hex(imzalanan)}`)}`;
}

export function yonetimYapilandirildi(env: Env, hedef: Hedef): boolean {
  const sir = hedef === 'kapi' ? env.GATE_SECRET : env.MODEL_SECRET;
  const yol = hedef === 'kapi' ? env.GATE_YONETIM_URL || env.GATE : env.MODEL_YONETIM_URL || env.MODEL;
  return !!sir && !!yol;
}

export async function yonetimCagir(
  env: Env,
  hedef: Hedef,
  yontem: 'GET' | 'POST',
  yol: string,
  govde = '',
): Promise<YonetimSonucu> {
  const sir = hedef === 'kapi' ? env.GATE_SECRET : env.MODEL_SECRET;
  if (!sir) return {ok: false, hata: 'sır tanımlı değil'};
  const baglanti = hedef === 'kapi' ? env.GATE : env.MODEL;
  const taban = hedef === 'kapi' ? env.GATE_YONETIM_URL : env.MODEL_YONETIM_URL;
  if (!baglanti && !taban) return {ok: false, hata: 'adres yapılandırılmadı'};
  // GET'te imzalanan yol, karşı tarafın gördüğü yol + sorgu ile birebir aynı olmalıdır: bu yüzden *_YONETIM_URL
  // taban adresinde yol bulunmaz (yalnız köken), `yol` de sorgusuyla birlikte buraya hazır gelir.
  const init: RequestInit = {
    method: yontem,
    headers: {'Content-Type': 'application/json', 'X-KAOS-Yonetim': await yonetimImzasi(sir, yontem === 'GET' ? yol : govde)},
    body: yontem === 'POST' ? govde : undefined,
    signal: AbortSignal.timeout(5000),
  };
  try {
    const r = taban
      ? await fetch(`${taban.replace(/\/+$/, '')}${yol}`, init)
      : await baglanti!.fetch(new Request(`https://yonetim.ic${yol}`, init));
    const t = await r.text();
    if (!r.ok) return {ok: false, hata: `HTTP ${r.status}`};
    let veri: unknown = null;
    try {
      veri = t ? JSON.parse(t) : null;
    } catch {
      veri = null;
    }
    return {ok: true, veri};
  } catch (e) {
    const ad = e instanceof Error ? e.name : '';
    return {ok: false, hata: ad === 'TimeoutError' || ad === 'AbortError' ? 'zaman aşımı' : 'bağlantı kurulamadı'};
  }
}

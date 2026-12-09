// Panel API istemcisi. Durum değiştiren isteklerde X-KAOS: 1 + JSON (sunucu Origin'i de denetler).

export class ApiHatasi extends Error {
  constructor(durum, kod, veri = null) {
    super(kod || `HTTP ${durum}`);
    this.durum = durum;
    this.kod = kod;
    this.veri = veri;
  }
}

/** Oturum düşünce uygulama giriş ekranına döner. */
export const oturumOlayi = new EventTarget();

export async function api(yol, {yontem = 'GET', govde} = {}) {
  let r;
  try {
    r = await fetch(`/api${yol}`, {
      method: yontem,
      headers: yontem === 'GET' ? {Accept: 'application/json'} : {'Content-Type': 'application/json', 'X-KAOS': '1', Accept: 'application/json'},
      body: yontem === 'GET' ? undefined : JSON.stringify(govde ?? {}),
      credentials: 'same-origin',
      cache: 'no-store',
    });
  } catch {
    throw new ApiHatasi(0, 'ag');
  }
  const metin = await r.text();
  let veri = null;
  try {
    veri = metin ? JSON.parse(metin) : null;
  } catch {
    veri = null;
  }
  if (!r.ok) {
    if (r.status === 401 && veri?.hata === 'oturum') oturumOlayi.dispatchEvent(new Event('bitti'));
    throw new ApiHatasi(r.status, veri?.hata ?? (r.status === 404 ? 'bulunamadi' : ''), veri);
  }
  return veri;
}

/** Kullanıcıya gösterilecek kısa açıklama. */
export function hataMetni(e) {
  if (!(e instanceof ApiHatasi)) return 'Beklenmeyen bir hata oluştu.';
  const m = {
    ag: 'Panele ulaşılamadı. İnternet bağlantısını kontrol edin.',
    oturum: 'Oturumunuz kapandı. Yeniden giriş yapın.',
    giris: 'Kullanıcı adı ya da parola yanlış.',
    hesap_kapali: 'Bu hesap kapatıldı: panel yalnız KAOS ekibi içindir.',
    musteri_hesabi_yok: 'Panel yalnız KAOS ekibi içindir; ofise bağlı hesap açılamaz.',
    deneme_siniri: `Çok fazla hatalı deneme. ${e.veri?.bekle ? Math.ceil(e.veri.bekle / 60) + ' dakika' : 'Bir süre'} sonra yeniden deneyin.`,
    kurulum_kodu: 'Kurulum kodu yanlış.',
    davet_kodu: 'Davet kodu yanlış, kullanılmış ya da süresi geçmiş.',
    kullanici_var: 'Bu kullanıcı adı alınmış; başka bir ad seçin.',
    kurulum_kapali: 'Kurulum kodu sunucuda tanımlı değil.',
    kullanici: 'Kullanıcı adı 3-40 karakter olmalı: küçük harf, rakam, nokta, tire, alt çizgi.',
    parola: 'Parola en az 10 karakter olmalı.',
    ad: 'Ofis adı 1-80 karakter olmalı.',
    program: 'Program seçin.',
    koken: 'İstek reddedildi (güvenlik denetimi). Sayfayı yenileyin.',
    yapilandirma: 'Panel sunucusu yapılandırılmamış (PANEL_SECRET).',
    bulunamadi: 'Kayıt bulunamadı.',
    komut_cakisma: 'Komut kimliği çakıştı. Yeniden deneyin.',
  };
  return m[e.kod] ?? `İstek başarısız (${e.durum || 'ağ'}${e.kod ? ', ' + e.kod : ''}).`;
}

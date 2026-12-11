// kaos-panel: KAOS Dijital Personel merkez paneli.
// Worker yalnız yönlendirir, ucuz denetimleri yapar (biçim, köken, çerez özeti, bilet imzası).
// Ağır ve durumlu iş Durable Object'lerde: Dizin (tekil) ve OfisKayit (ofis başına).
// Sözleşme: kaos-ortak/mimari/MERKEZ-PROTOKOLU.md bölüm 5.

import {
  type Env,
  type JsonNesne,
  UUID_RE,
  b64url,
  bos,
  hata,
  hmacHex,
  sabitEsit,
  json,
  metin,
  panelKoken,
  rastgele,
  sha256hex,
  simdi,
  type Uzak,
} from './ortak';
import {type Dizin, OTURUM_MUTLAK_SN, type Sonuc, YONETIM_OZETI} from './dizin';
import {KOMUTLAR, MAKINE_RE, type OfisKayit} from './ofis';
import {kurulumDosyasi, paketBilgisi, paketKurulumBetigi, paketKurulumDosyasi} from './kurulum-dosyasi';

export {Dizin} from './dizin';
export {OfisKayit} from './ofis';

const CEREZ = 'kaos_oturum';
const BILET_SURE_SN = 300;
const SAHIP_GOVDE_SINIRI = 16 * 1024;
const CIHAZ_GOVDE_SINIRI: Record<string, number> = {
  '/api/cihaz/kalp': 32 * 1024,
  '/api/cihaz/olaylar': 512 * 1024,
  '/api/cihaz/mesajlar': 64 * 1024,
};

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url);
    let r: Response;
    try {
      r = await yonlendir(req, env, url);
    } catch (e) {
      // Sır, gövde, çerez loglanmaz; yalnız hata adı ve yol.
      console.error('panel hatası', url.pathname, e instanceof Error ? `${e.name}: ${e.message}` : 'bilinmiyor');
      r = hata(500, 'sunucu');
    }
    return guvenlikBasliklari(r, env, url);
  },
} satisfies ExportedHandler<Env>;

// ---------------------------------------------------------------- başlıklar

function gateKokeni(env: Env): string {
  try {
    return env.GATE_URL ? new URL(env.GATE_URL).origin : '';
  } catch {
    return '';
  }
}

function kabukCsp(env: Env): string {
  const kapi = gateKokeni(env);
  return [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self'",
    "font-src 'self'",
    `connect-src 'self'${kapi ? ' ' + kapi : ''}`,
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    "worker-src 'none'",
    "manifest-src 'self'",
  ].join('; ');
}

function guvenlikBasliklari(r: Response, env: Env, url: URL): Response {
  const y = new Response(r.body, r);
  const h = y.headers;
  h.set('X-Content-Type-Options', 'nosniff');
  h.set('Referrer-Policy', 'no-referrer');
  h.set('X-Frame-Options', 'DENY');
  h.set('Strict-Transport-Security', 'max-age=63072000; includeSubDomains');
  h.set('Cross-Origin-Opener-Policy', 'same-origin');
  h.set('Cross-Origin-Resource-Policy', 'same-origin');
  h.set('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=(), usb=()');
  const kabuk = url.pathname === '/' || url.pathname === '/index.html';
  h.set('Content-Security-Policy', kabuk && r.ok ? kabukCsp(env) : "default-src 'none'; frame-ancestors 'none'");
  if (!kabuk || !r.ok) h.set('Cache-Control', 'no-store');
  else h.set('Cache-Control', 'no-cache');
  return y;
}

// ---------------------------------------------------------------- yönlendirme

async function yonlendir(req: Request, env: Env, url: URL): Promise<Response> {
  const yol = url.pathname;
  const yontem = req.method;

  if (yol === '/' || yol === '/index.html') {
    if (yontem !== 'GET' && yontem !== 'HEAD') return bos();
    return env.ASSETS.fetch(new Request(new URL('/', url), {method: yontem}));
  }
  const kur = /^\/kur\/([A-Za-z0-9-]{14})(\/ps)?$/.exec(yol);
  if (kur) {
    // Çift tıklanan kurulum dosyası: kod ve panel adresi gömülü. Kod tek kullanımlık ve 30 günlük; geçerliliği eşlemede denetlenir.
    if (yontem !== 'GET' && yontem !== 'HEAD') return bos();
    // Yayında kurulum paketi varsa dosya onu panelden indirip kuran başlatıcıdır (kod yazılmaz, paket taşınmaz);
    // yoksa eski yol: Python ve kodu internetten kuran tek dosya.
    let paket = null;
    try {
      const r = await env.ASSETS.fetch(new Request(new URL('/indir/paket.json', url)));
      if (r.ok) paket = paketBilgisi(await r.json());
    } catch {
      paket = null;
    }
    const koken = panelKoken(env, url);
    if (kur[2]) {
      // Dosyasız yol: panelden kopyalanan komut bu metni indirip çalıştırır. Paket yayında değilse yoktur.
      const betik = paket ? paketKurulumBetigi(koken, kur[1], paket) : null;
      if (!betik) return bos();
      return new Response(yontem === 'HEAD' ? null : betik, {
        headers: {'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store', 'X-KAOS-Kurulum': 'paket-komut'},
      });
    }
    const dosya = paket ? paketKurulumDosyasi(koken, kur[1], paket) : kurulumDosyasi(koken, kur[1]);
    if (!dosya) return bos();
    return new Response(yontem === 'HEAD' ? null : dosya, {
      headers: {
        'Content-Type': 'application/octet-stream',
        'Content-Disposition': `attachment; filename="${paket ? 'DENK-KAOS-Kurulum.cmd' : 'KAOS-Kurulum.cmd'}"`,
        'Cache-Control': 'no-store',
        'X-KAOS-Kurulum': paket ? 'paket' : 'tek-dosya',
      },
    });
  }
  if (!yol.startsWith('/api/')) return bos();
  if (!env.PANEL_SECRET || env.PANEL_SECRET.length < 32) return hata(503, 'yapilandirma');

  if (yol === '/api/zaman' && yontem === 'GET') return json({zaman: simdi()});
  if (yol === '/api/cihaz/esle' && yontem === 'POST') return cihazEsle(req, env, url);
  if (yol in CIHAZ_GOVDE_SINIRI && yontem === 'POST') return cihazUcu(req, env, yol);
  return sahipUcu(req, env, url);
}

function istemciIp(req: Request): string {
  return (req.headers.get('CF-Connecting-IP') ?? 'yerel').slice(0, 64);
}

const dizin = (env: Env) => env.DIZIN.get(env.DIZIN.idFromName('dizin')) as unknown as Uzak<Dizin>;
const ofisNesnesi = (env: Env, id: string) => env.OFIS.get(env.OFIS.idFromName(id)) as unknown as Uzak<OfisKayit>;

async function govdeOku(req: Request, sinir: number): Promise<ArrayBuffer | null> {
  const uzunluk = Number(req.headers.get('Content-Length') ?? '0');
  if (uzunluk > sinir) return null;
  const b = await req.arrayBuffer();
  return b.byteLength > sinir ? null : b;
}

function jsonNesne(b: ArrayBuffer): Record<string, unknown> | null {
  if (b.byteLength === 0) return {};
  try {
    const v: unknown = JSON.parse(new TextDecoder().decode(b));
    return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function sonucCevabi(s: Sonuc, ek?: Record<string, string>): Response {
  if (s.durum === 404) return bos();
  const basliklar: Record<string, string> = {...ek};
  if (s.bekle) basliklar['Retry-After'] = String(s.bekle);
  if (s.hata) return hata(s.durum, s.hata, s.bekle ? {...s.ek, bekle: s.bekle} : s.ek, basliklar);
  return json(s.veri ?? {tamam: true}, s.durum, basliklar);
}

// ---------------------------------------------------------------- cihaz uçları

async function cihazEsle(req: Request, env: Env, url: URL): Promise<Response> {
  const b = await govdeOku(req, 8 * 1024);
  const g = b && jsonNesne(b);
  if (!g) return hata(400, 'istek');
  const c = g.cihaz && typeof g.cihaz === 'object' ? (g.cihaz as Record<string, unknown>) : null;
  const cihaz = {
    ad: c ? metin(c.ad, 80) : null,
    isletim: c ? metin(c.isletim, 80) : null,
    surum: c ? metin(c.surum, 40) : null,
    // Bilgisayarın izi (ofis/kaos_ofis/makine.py): kimlik bu ize kilitlenir. Eski kurulum göndermez.
    makine: c && typeof c.makine === 'string' && MAKINE_RE.test(c.makine) ? c.makine : null,
  };
  if (!cihaz.ad) return hata(400, 'istek', {neden: 'cihaz.ad'});
  const s = await dizin(env).esle(g.kod, g.aktivasyon, istemciIp(req), cihaz, panelKoken(env, url));
  return sonucCevabi(s);
}

async function cihazUcu(req: Request, env: Env, yol: string): Promise<Response> {
  const ofis = (req.headers.get('X-KAOS-Ofis') ?? '').toLowerCase();
  if (!UUID_RE.test(ofis)) return hata(401, 'kimlik');
  const b = await govdeOku(req, CIHAZ_GOVDE_SINIRI[yol]);
  if (!b) return hata(413, 'buyuk');
  const r = await ofisNesnesi(env, ofis).cihazIstegi(
    req.method,
    yol,
    req.headers.get('X-KAOS-Nesil') ?? '',
    req.headers.get('X-KAOS-Zaman') ?? '',
    req.headers.get('X-KAOS-Imza') ?? '',
    b,
    req.headers.get('X-KAOS-Makine') ?? '',
  );
  return r.govde === null ? bos(r.durum) : json(r.govde, r.durum);
}

// ---------------------------------------------------------------- sahip uçları

function cerezOku(req: Request, ad: string): string | null {
  for (const p of (req.headers.get('Cookie') ?? '').split(';')) {
    const i = p.indexOf('=');
    if (i > 0 && p.slice(0, i).trim() === ad) return p.slice(i + 1).trim();
  }
  return null;
}

function cerezYaz(env: Env, url: URL, deger: string, omur: number): string {
  // Yerel http testinde Secure çerez gönderilmez; PANEL_URL https ise (yayın) Secure zorunlu.
  const guvenli = panelKoken(env, url).startsWith('https:');
  return `${CEREZ}=${deger}; Path=/api; HttpOnly; SameSite=Strict; Max-Age=${omur}${guvenli ? '; Secure' : ''}`;
}

/** Durum değiştiren sahip isteği: Origin panelin kendisi, X-KAOS: 1, Content-Type application/json. */
function durumDenetimi(req: Request, env: Env, url: URL): Response | null {
  if (req.headers.get('Origin') !== panelKoken(env, url)) return hata(403, 'koken');
  if (req.headers.get('X-KAOS') !== '1') return hata(403, 'koken');
  const ct = (req.headers.get('Content-Type') ?? '').split(';')[0].trim().toLowerCase();
  if (ct !== 'application/json') return hata(415, 'icerik_turu');
  return null;
}

type Rota =
  | {ad: 'ben' | 'giris' | 'cikis' | 'ofisler' | 'ofisAc' | 'programYonetim'}
  | {ad: 'ofis' | 'kod' | 'iptal' | 'aski' | 'bilet' | 'komut' | 'gorevler' | 'mesajlar' | 'kullanim' | 'denetim' | 'deneme'; ofis: string}
  | {ad: 'gorev'; ofis: string; gorev: string};

function rotaBul(yontem: string, yol: string): Rota | null {
  const G = yontem === 'GET';
  const P = yontem === 'POST';
  if (yol === '/api/ben') return G ? {ad: 'ben'} : null;
  if (yol === '/api/giris') return P ? {ad: 'giris'} : null;
  if (yol === '/api/cikis') return P ? {ad: 'cikis'} : null;
  if (yol === '/api/yonetim/program') return P ? {ad: 'programYonetim'} : null;
  if (yol === '/api/ofisler') return G ? {ad: 'ofisler'} : P ? {ad: 'ofisAc'} : null;
  const m = /^\/api\/ofisler\/([0-9a-f-]{36})(?:\/([a-z-]+)(?:\/([A-Za-z0-9._:-]{1,64}))?)?$/.exec(yol);
  if (!m || !UUID_RE.test(m[1])) return null;
  const [, ofis, alt, gorev] = m;
  if (!alt) return G ? {ad: 'ofis', ofis} : null;
  if (gorev) return alt === 'gorevler' && G ? {ad: 'gorev', ofis, gorev} : null;
  const postlar = {'esleme-kodu': 'kod', 'cihaz-iptal': 'iptal', aski: 'aski', bilet: 'bilet', komut: 'komut', deneme: 'deneme'} as const;
  const getler = {gorevler: 'gorevler', mesajlar: 'mesajlar', kullanim: 'kullanim', denetim: 'denetim'} as const;
  if (P && alt in postlar) return {ad: postlar[alt as keyof typeof postlar], ofis};
  if (G && alt in getler) return {ad: getler[alt as keyof typeof getler], ofis};
  return null;
}

function sayiParam(v: string | null, varsayilan: number, enCok: number): number {
  const n = Number(v);
  return Number.isSafeInteger(n) && n > 0 ? Math.min(n, enCok) : varsayilan;
}

function imlecSayi(v: string | null): number | null {
  return v && /^\d{1,15}$/.test(v) ? Number(v) : null;
}

async function sahipUcu(req: Request, env: Env, url: URL): Promise<Response> {
  const rota = rotaBul(req.method, url.pathname);
  if (!rota) return bos();

  // Claude/araç erişimi (araclar/merkez.py): çerez yerine panel sırrıyla imzalı istek. Girişli kullanıcıyla aynı yetki.
  // Başlık X-KAOS-Api: `zaman.H(PANEL_SECRET, "api:" + zaman + " " + YÖNTEM + " " + yol?sorgu + " " + sha256(gövde))`.
  // İmza yöntem, yol ve gövdeye bağlı; 5 dakikadan eski imza geçmez. Yanlış imza: gövdesiz 404 (uç varlığı belli olmasın).
  const apiBasligi = req.headers.get('X-KAOS-Api');
  let g: Record<string, unknown> = {};
  let govde: ArrayBuffer | null = null;
  if (req.method === 'POST') {
    if (!apiBasligi) {
      const red = durumDenetimi(req, env, url);
      if (red) return red;
    }
    govde = await govdeOku(req, SAHIP_GOVDE_SINIRI);
    const j = govde && jsonNesne(govde);
    if (!j) return hata(400, 'istek');
    g = j;
  }

  let ozet: string | null;
  if (apiBasligi) {
    const [z, imza] = apiBasligi.split('.');
    const zaman = Number(z);
    const beklenen = await hmacHex(env.PANEL_SECRET!, `api:${z} ${req.method} ${url.pathname}${url.search} ${await sha256hex(govde ?? '')}`);
    if (!imza || !Number.isSafeInteger(zaman) || Math.abs(simdi() - zaman) > 300 || !sabitEsit(imza, beklenen)) return bos();
    if (rota.ad === 'giris' || rota.ad === 'cikis') return bos();
    ozet = YONETIM_OZETI;
  } else {
    const ham = cerezOku(req, CEREZ);
    ozet = ham && /^[A-Za-z0-9_-]{43}$/.test(ham) ? await sha256hex(ham) : null;
  }
  const d = dizin(env);
  const ip = istemciIp(req);
  const koken = panelKoken(env, url);

  switch (rota.ad) {
    case 'ben':
      return json(await d.durum(ozet));
    case 'giris': {
      const belirtec = b64url(rastgele(32));
      const s = await d.giris(g.parola, ip, await sha256hex(belirtec));
      return sonucCevabi(s, s.durum === 200 ? {'Set-Cookie': cerezYaz(env, url, belirtec, OTURUM_MUTLAK_SN)} : undefined);
    }
    case 'programYonetim': {
      // Arayüzde düğmesi yok: ofisin muhasebe programı etiketini yayını yapan kişi içeriden değiştirir.
      // Başlık `zaman.H(PANEL_SECRET, "admin:"+zaman+".program")`, gövde {"ofis": uuid, "program": "luca"|"eta"}.
      const [z, imza] = (req.headers.get('X-KAOS-Yonetim') ?? '').split('.');
      const zaman = Number(z);
      const beklenen = await hmacHex(env.PANEL_SECRET!, `admin:${z}.program`);
      if (!imza || !Number.isSafeInteger(zaman) || Math.abs(simdi() - zaman) > 300 || !sabitEsit(imza, beklenen)) return bos();
      return sonucCevabi(await d.programDegistir(g.ofis, g.program));
    }
    case 'cikis':
      if (ozet) await d.cikis(ozet);
      return json({tamam: true}, 200, {'Set-Cookie': cerezYaz(env, url, '', 0)});
  }

  if (!ozet) return hata(401, 'oturum');

  if (rota.ad === 'ofisler') {
    return sonucCevabi(await d.ofisler(ozet, imlecSayi(url.searchParams.get('once')), sayiParam(url.searchParams.get('adet'), 50, 100)));
  }
  if (rota.ad === 'ofisAc') return sonucCevabi(await d.ofisAc(ozet, g.ad, g.program, koken, g.sure_sn));
  if (rota.ad === 'kod') return sonucCevabi(await d.kodYenile(ozet, rota.ofis, koken, g.sure_sn, g.aktivasyon === true));

  if (!('ofis' in rota)) return bos();
  // Ofise özgü uçlar: önce oturum + ofis varlığı (Dizin), sonra ofisin kendi nesnesi.
  const o = await d.oturum(ozet, rota.ofis);
  if (!o) return hata(401, 'oturum');
  if (!o.ofis) return bos();
  const ofis = ofisNesnesi(env, rota.ofis);
  const q = url.searchParams;
  const sonuc = (v: JsonNesne | null) => (v ? json(v) : bos());

  switch (rota.ad) {
    case 'ofis': {
      const v = await ofis.detay();
      return v ? json({...v, esleme_bitis: o.ofis.esleme_bitis}) : bos();
    }
    case 'bilet': {
      if (!env.GATE_URL || !env.GATE_SECRET) return json({url: null, bilet: null, bitis: null});
      const bitis = simdi() + BILET_SURE_SN;
      // Kapının authOwner doğrulamasıyla aynı: ofis + "." + bitis + "." + H(GATE_SECRET, "owner:" + ofis + "." + bitis)
      const bilet = `${rota.ofis}.${bitis}.${await hmacHex(env.GATE_SECRET, `owner:${rota.ofis}.${bitis}`)}`;
      return json({url: env.GATE_URL, bilet, bitis});
    }
    case 'komut': {
      const id = typeof g.id === 'string' ? g.id.toLowerCase() : '';
      const ad = typeof g.ad === 'string' ? g.ad : '';
      const gorev = typeof g.gorev === 'string' && g.gorev ? g.gorev : null;
      if (!UUID_RE.test(id) || !(KOMUTLAR as readonly string[]).includes(ad)) return hata(400, 'istek');
      if (ad.startsWith('gorev_') !== !!gorev) return hata(400, 'istek', {neden: 'gorev'});
      if (gorev && !/^[A-Za-z0-9._:-]{1,64}$/.test(gorev)) return hata(400, 'istek', {neden: 'gorev'});
      const r = await ofis.komutEkle(id, ad, gorev);
      return r.govde ? json(r.govde, r.durum) : bos(r.durum);
    }
    case 'iptal':
      return sonuc(await ofis.cihazIptal());
    case 'aski':
      if (typeof g.askida !== 'boolean') return hata(400, 'istek');
      return sonuc(await ofis.aski(g.askida));
    case 'gorevler': {
      const durum = q.get('durum');
      if (durum && !/^[a-z_,]{1,200}$/.test(durum)) return hata(400, 'istek');
      return sonuc(await ofis.gorevler(durum || null, q.get('once'), sayiParam(q.get('adet'), 30, 100)));
    }
    case 'gorev':
      return sonuc(await ofis.gorev(rota.gorev, imlecSayi(q.get('once'))));
    case 'mesajlar':
      return sonuc(await ofis.mesajlar(imlecSayi(q.get('once')), sayiParam(q.get('adet'), 50, 100)));
    case 'denetim': {
      const sonucQ = q.get('sonuc');
      if (sonucQ && !/^[a-z]{1,20}$/.test(sonucQ)) return hata(400, 'istek');
      return sonuc(await ofis.denetim(sonucQ, imlecSayi(q.get('once')), sayiParam(q.get('adet'), 50, 200)));
    }
    case 'deneme':
      // Yalnız yönetici (panel girişi ya da merkez.py imzası). Ofise eşleşme cevabıyla iner (`deneme`).
      if (typeof g.acik !== 'boolean') return hata(400, 'istek');
      return sonuc(await ofis.denemeAyarla(g.acik));
    case 'kullanim': {
      const gun = q.get('gun');
      if (gun && !/^(\d{1,2}|\d{4}-\d{2}-\d{2})$/.test(gun)) return hata(400, 'istek');
      return sonuc(await ofis.kullanim(gun));
    }
  }
  return bos();
}

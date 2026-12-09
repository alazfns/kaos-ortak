// kaos-panel uçtan uca testi. Yalnız Node 22 yerleşikleri (fetch, crypto, http). Tarayıcı otomasyonu yok.
//
//   cd merkez
//   node panel/test/e2e.mjs
//
// Test `wrangler dev`i geçici bir --persist-to klasörüyle kendisi başlatır ve sonunda kapatır.
// panel/.dev.vars dosyasından yalnız SIRLAR okunur (PANEL_SECRET, GATE_SECRET, MODEL_SECRET, KURULUM_KODU).
// Adresler ve test anahtarları bu dosyadadır (TEST_VARS) ve Worker'a geçici bir --env-file ile verilir; böylece
// .dev.vars içindeki adresler (yerel zincir: kapı 8789, model 8788, panel 8787) teste karışmaz.
// Kapı ve model geçidinin yönetim ucu yerine 8796'da sahte bir sunucu açılır; panelin yönetim imzasını
// (X-KAOS-Yonetim) burada, gerçek uçlarla aynı kuralla doğrular.
// 127.0.0.1:8797'de zaten çalışan bir panel varsa ona karşı koşar: o panel TEST_VARS ile başlatılmış ve
// durumu taze (sahip kurulmamış) olmalıdır.

import {spawn, execSync} from 'node:child_process';
import {createHmac, createHash, randomUUID} from 'node:crypto';
import {readFileSync, writeFileSync, mkdtempSync, rmSync} from 'node:fs';
import {createServer} from 'node:http';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

const PANEL_DIR = fileURLToPath(new URL('..', import.meta.url));
const MERKEZ_DIR = fileURLToPath(new URL('../..', import.meta.url));
const TABAN = 'http://127.0.0.1:8797';
const SIR_ADLARI = ['PANEL_SECRET', 'GATE_SECRET', 'MODEL_SECRET', 'KURULUM_KODU'];
const dosyaVars = Object.fromEntries(
  readFileSync(join(PANEL_DIR, '.dev.vars'), 'utf8')
    .split(/\r?\n/)
    .filter(l => l && !l.startsWith('#') && l.includes('='))
    .map(l => [l.slice(0, l.indexOf('=')).trim(), l.slice(l.indexOf('=') + 1).trim()]),
);
const eksik = SIR_ADLARI.filter(k => !dosyaVars[k]);
if (eksik.length) {
  console.error(`panel/.dev.vars içinde eksik: ${eksik.join(', ')} (biçim: panel/README.md)`);
  process.exit(2);
}
const TEST_VARS = {
  PANEL_URL: TABAN,
  GATE_URL: 'ws://127.0.0.1:8799',
  MODEL_URL: 'http://127.0.0.1:8798',
  GATE_YONETIM_URL: 'http://127.0.0.1:8796/kapi',
  MODEL_YONETIM_URL: 'http://127.0.0.1:8796/model',
  PBKDF2_TUR: '100000',
  TEST_KISA_SURE: '1',
  // Örnek fiyatlar (gerçek fiyat değil, yalnız test). Biri bilerek geçersiz: panel bunu atlayıp hata olarak bildirmeli.
  FIYATLAR: JSON.stringify({
    'ornek/model-a': {giris: 1, cikis: 2, onbellek: 0.1},
    'ornek/claude-x': {giris: 3, cikis: 15, onbellek: 0.3, yazma: 3.75},
    'ornek/yazmasiz': {giris: 1, cikis: 1, onbellek: 0.5},
    'ornek/bozuk': {giris: 'x', cikis: 1},
  }),
};
const vars = {...Object.fromEntries(SIR_ADLARI.map(k => [k, dosyaVars[k]])), ...TEST_VARS};
const ORIGIN = new URL(vars.PANEL_URL).origin;

// ------------------------------------------------------------ küçük test çerçevesi
let gecen = 0;
const hatalar = [];
let bolum = '';
function ok(ad, kosul, ek = '') {
  if (kosul) {
    gecen++;
    console.log(`  GEÇTİ  ${ad}`);
  } else {
    hatalar.push(`${bolum} / ${ad} ${ek}`);
    console.log(`  HATA   ${ad} ${ek}`);
  }
}
const baslik = b => {
  bolum = b;
  console.log(`\n# ${b}`);
};
const bekle = ms => new Promise(r => setTimeout(r, ms));
async function kadar(f, ms = 6000) {
  const son = Date.now() + ms;
  while (Date.now() < son) {
    const v = await f();
    if (v) return v;
    await bekle(100);
  }
  return null;
}

const H = (sir, metin) => createHmac('sha256', sir).update(metin).digest('hex');
const sha = b => createHash('sha256').update(b).digest('hex');
const simdi = () => Math.floor(Date.now() / 1000);

// ------------------------------------------------------------ sahte yönetim sunucusu (kapı + model)
const yonetimCagrilari = [];
const sahte = {modelHata: false};
const yonetimSunucusu = createServer((req, res) => {
  let govde = '';
  req.on('data', c => (govde += c));
  req.on('end', () => {
    const hedef = req.url.startsWith('/kapi/') ? 'kapi' : req.url.startsWith('/model/') ? 'model' : null;
    const sir = hedef === 'kapi' ? vars.GATE_SECRET : vars.MODEL_SECRET;
    const [ts, imza] = String(req.headers['x-kaos-yonetim'] ?? '').split('.');
    // Gerçek uçlarla aynı kural (gate/src/index.ts, model/src/index.ts): POST'ta gövde, GET'te yol + sorgu imzalanır.
    // Test tabanındaki önek (/kapi, /model) gerçek Worker'da yoktur; imzalanan yol öneksizdir.
    const icYol = hedef ? req.url.slice(hedef === 'kapi' ? '/kapi'.length : '/model'.length) : req.url;
    const imzalanan = req.method === 'GET' ? icYol : govde;
    const gecerli = !!hedef && imza === H(sir, `admin:${ts}.${sha(imzalanan)}`) && Math.abs(simdi() - Number(ts)) < 120;
    yonetimCagrilari.push({hedef, yontem: req.method, yol: req.url, govde: govde ? JSON.parse(govde) : null, gecerli});
    if (!gecerli) return res.writeHead(404).end();
    if (hedef === 'model' && sahte.modelHata) return res.writeHead(500).end();
    if (req.method === 'GET') {
      // Model geçidi gibi: yalnız /v1/yonetim/kullanim; gun boş ya da YYYY-AA-GG, başkası 404.
      const u = new URL(icYol, 'http://yonetim.ic');
      const gun = u.searchParams.get('gun') ?? '';
      if (hedef !== 'model' || u.pathname !== '/v1/yonetim/kullanim' || (gun && !/^\d{4}-\d{2}-\d{2}$/.test(gun))) return res.writeHead(404).end();
      return res.writeHead(200, {'Content-Type': 'application/json'}).end(JSON.stringify({ornek: true, cagri: 0, gun: gun || 'bugun'}));
    }
    res.writeHead(200, {'Content-Type': 'application/json'}).end('{"ok":true}');
  });
});
await new Promise((r, j) => yonetimSunucusu.once('error', j).listen(8796, '127.0.0.1', r));

// ------------------------------------------------------------ panel sunucusu
let wrangler = null;
let durumKlasoru = null;
async function ayakta() {
  try {
    return (await fetch(`${TABAN}/api/zaman`)).ok;
  } catch {
    return false;
  }
}
if (!(await ayakta())) {
  durumKlasoru = mkdtempSync(join(tmpdir(), 'kaos-panel-e2e-'));
  // --env-file verilince wrangler .dev.vars dosyasını okumaz: Worker yalnız bu dosyadaki değerleri görür.
  const envDosyasi = join(durumKlasoru, 'test.env');
  writeFileSync(envDosyasi, Object.entries(vars).map(([k, v]) => `${k}=${v}`).join('\n') + '\n');
  console.log(`wrangler dev başlatılıyor (durum: ${durumKlasoru})`);
  wrangler = spawn(
    'npx',
    ['--no-install', 'wrangler', 'dev', '-c', 'panel/wrangler.jsonc', '--port', '8797', '--ip', '127.0.0.1', '--persist-to', durumKlasoru, '--env-file', envDosyasi],
    {cwd: MERKEZ_DIR, shell: process.platform === 'win32', stdio: ['ignore', 'pipe', 'pipe']},
  );
  let gunluk = '';
  wrangler.stdout.on('data', d => (gunluk += d));
  wrangler.stderr.on('data', d => (gunluk += d));
  if (!(await kadar(ayakta, 90000))) {
    console.error(gunluk.slice(-4000));
    await kapat(2);
  }
}

async function kapat(kod) {
  yonetimSunucusu.close();
  if (wrangler) {
    try {
      if (process.platform === 'win32') {
        execSync(`taskkill /pid ${wrangler.pid} /T /F`, {stdio: 'ignore'});
        // npx → cmd → node → workerd zinciri taskkill'den kaçabiliyor: geçici durum klasörünü taşıyan süreçler de kapatılır.
        const ad = durumKlasoru.split(/[\\/]/).pop();
        execSync(`powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -like '*${ad}*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"`, {stdio: 'ignore'});
      }
      else wrangler.kill('SIGTERM');
    } catch {
      /* zaten kapanmış */
    }
    await bekle(500);
    try {
      rmSync(durumKlasoru, {recursive: true, force: true});
    } catch {
      /* Windows dosya kilidi: geçici klasör kalabilir */
    }
  }
  process.exit(kod);
}

// ------------------------------------------------------------ istek yardımcıları
let cerez = '';
async function istek(yol, {yontem = 'GET', govde, basliklar = {}, oturum = true, ham} = {}) {
  const h = {...basliklar};
  if (oturum && cerez) h.Cookie = cerez;
  if (govde !== undefined && yontem !== 'GET') {
    h['Content-Type'] ??= 'application/json';
    h['X-KAOS'] ??= '1';
    h.Origin ??= ORIGIN;
  }
  const r = await fetch(TABAN + yol, {method: yontem, headers: h, body: ham ?? (govde !== undefined ? JSON.stringify(govde) : undefined)});
  const metin = await r.text();
  let veri = null;
  try {
    veri = metin ? JSON.parse(metin) : null;
  } catch {
    veri = null;
  }
  return {durum: r.status, veri, metin, h: r.headers};
}
const post = (yol, govde = {}, ek = {}) => istek(yol, {yontem: 'POST', govde, ...ek});

function cerezAl(r) {
  const s = r.h.get('set-cookie') ?? '';
  const m = /kaos_oturum=([^;]*)/.exec(s);
  return m ? `kaos_oturum=${m[1]}` : '';
}

async function cihaz(kimlik, yol, govdeNesne, {zaman = simdi(), imzaBoz = false, govdeDegistir = null, ofisBasligi} = {}) {
  const govde = JSON.stringify(govdeNesne);
  let imza = H(kimlik.panelAnahtar, `POST\n${yol}\n${zaman}\n${sha(govde)}`);
  if (imzaBoz) imza = (imza[0] === 'a' ? 'b' : 'a') + imza.slice(1);
  const r = await fetch(TABAN + yol, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-KAOS-Ofis': ofisBasligi ?? kimlik.ofis,
      'X-KAOS-Nesil': String(kimlik.nesil),
      'X-KAOS-Zaman': String(zaman),
      'X-KAOS-Imza': imza,
    },
    body: govdeDegistir ?? govde,
  });
  const metin = await r.text();
  return {durum: r.status, veri: metin ? JSON.parse(metin) : null};
}

const kimlikAl = v => ({ofis: v.ofis, nesil: v.nesil, panelAnahtar: v.panel.anahtar});

// ============================================================ TESTLER
try {
  baslik('Başlangıç ve statik dosyalar');
  const ben0 = await istek('/api/ben', {oturum: false});
  if (ben0.veri?.kurulu) {
    console.error('\nBu panelde sahip zaten kurulu. Testi taze durumla çalıştırın: çalışan wrangler dev\'i kapatın, test kendisi başlatır.');
    await kapat(2);
  }
  ok('GET /api/ben: kurulu değil', ben0.durum === 200 && ben0.veri.kurulu === false && ben0.veri.giris === false);
  const zaman = await istek('/api/zaman');
  ok('GET /api/zaman', zaman.durum === 200 && Math.abs(zaman.veri.zaman - simdi()) < 5);
  ok('güvenlik başlıkları (API)', ['x-content-type-options', 'referrer-policy', 'strict-transport-security', 'content-security-policy'].every(k => zaman.h.get(k)) && /frame-ancestors 'none'/.test(zaman.h.get('content-security-policy')));
  const kabuk = await istek('/');
  const csp = kabuk.h.get('content-security-policy') ?? '';
  ok('HTML kabuğu + sıkı CSP', kabuk.durum === 200 && /<html/i.test(kabuk.metin) && /script-src 'self'/.test(csp) && !/unsafe-inline/.test(csp) && csp.includes(`connect-src 'self' ${new URL(vars.GATE_URL).origin}`), csp);
  const css = await fetch(`${TABAN}/app.css`);
  ok('statik dosya (_headers ile nosniff)', css.ok && css.headers.get('x-content-type-options') === 'nosniff');
  const js = await fetch(`${TABAN}/app.js`);
  ok('arayüz modülü javascript türüyle', js.ok && /javascript/.test(js.headers.get('content-type') ?? ''));
  ok('kabuk modülü ve stil dosyasını yalnız kendi kökeninden yükler', /<script type="module" src="\/app.js"><\/script>/.test(kabuk.metin) && !/<script>|style=/.test(kabuk.metin));
  const hd = await fetch(`${TABAN}/_headers`);
  ok('_headers dosyası yayınlanmaz', hd.status === 404);
  for (const y of ['/yok', '/api/yok', '/api/ofisler/00000000-0000-4000-8000-000000000000/bilinmeyen', '/api/cihaz/bilinmeyen']) {
    const r = await istek(y);
    ok(`bilinmeyen yol gövdesiz 404: ${y}`, r.durum === 404 && r.metin === '');
  }

  baslik('Kurulum');
  const sahip = {kullanici: 'sahip.test', parola: 'uzun-bir-test-parolasi-' + Date.now()};
  let r = await post('/api/kurulum', {kod: 'yanlis-kod-123', ...sahip});
  ok('yanlış kurulum kodu 403', r.durum === 403 && r.veri?.hata === 'kurulum_kodu');
  r = await post('/api/kurulum', {kod: vars.KURULUM_KODU, ...sahip}, {basliklar: {'X-KAOS': '0'}});
  ok('X-KAOS başlığı yoksa 403', r.durum === 403 && r.veri?.hata === 'koken');
  r = await post('/api/kurulum', {kod: vars.KURULUM_KODU, ...sahip}, {basliklar: {Origin: 'https://saldirgan.example'}});
  ok('yabancı Origin 403', r.durum === 403 && r.veri?.hata === 'koken');
  r = await post('/api/kurulum', {kod: vars.KURULUM_KODU, ...sahip}, {basliklar: {'Content-Type': 'text/plain'}});
  ok('Content-Type json değilse 415', r.durum === 415);
  r = await post('/api/kurulum', {kod: vars.KURULUM_KODU, kullanici: 'sahip.test', parola: 'kisa'});
  ok('kısa parola 400', r.durum === 400 && r.veri?.hata === 'parola');
  r = await post('/api/kurulum', {kod: vars.KURULUM_KODU, ...sahip});
  const sc = r.h.get('set-cookie') ?? '';
  ok('doğru kurulum 200 + çerez', r.durum === 200 && /HttpOnly/i.test(sc) && /SameSite=Strict/i.test(sc) && /Path=\/api/.test(sc), sc);
  ok('http PANEL_URL için Secure atlanır', !/;\s*Secure/i.test(sc));
  cerez = cerezAl(r);
  r = await post('/api/kurulum', {kod: vars.KURULUM_KODU, kullanici: 'ikinci', parola: 'baska-bir-parola-123'});
  ok('ikinci kurulum gövdesiz 404', r.durum === 404 && r.metin === '');
  r = await istek('/api/ben');
  ok('kurulumdan sonra oturum açık', r.veri?.kurulu === true && r.veri?.giris === true && r.veri?.kullanici === 'sahip.test');

  baslik('Oturum, giriş, deneme sınırı, çıkış');
  r = await istek('/api/ofisler', {oturum: false});
  ok('oturumsuz ofis listesi 401', r.durum === 401 && r.veri?.hata === 'oturum');
  r = await istek('/api/ofisler', {oturum: false, basliklar: {Cookie: 'kaos_oturum=' + 'A'.repeat(43)}});
  ok('uydurma çerez 401', r.durum === 401);
  r = await istek('/api/ofisler/00000000-0000-4000-8000-000000000000', {oturum: false});
  ok('oturumsuz ofis ayrıntısı 401', r.durum === 401);
  r = await post('/api/cikis', {});
  ok('çıkış 200 + çerez silinir', r.durum === 200 && /Max-Age=0/.test(r.h.get('set-cookie') ?? ''));
  r = await istek('/api/ofisler');
  ok('çıkıştan sonra eski çerez 401', r.durum === 401);
  r = await post('/api/giris', {kullanici: sahip.kullanici, parola: 'yanlis-parola-xxx'}, {oturum: false});
  ok('yanlış parola 401', r.durum === 401 && r.veri?.hata === 'giris');
  r = await post('/api/giris', sahip, {oturum: false, basliklar: {Origin: 'https://saldirgan.example'}});
  ok('girişte de Origin denetimi', r.durum === 403);
  r = await post('/api/giris', sahip, {oturum: false});
  ok('doğru parola 200', r.durum === 200 && r.veri?.kullanici === 'sahip.test');
  cerez = cerezAl(r);
  const sahteKullanici = 'yok' + Date.now();
  const durumlar = [];
  for (let i = 0; i < 6; i++) durumlar.push((await post('/api/giris', {kullanici: sahteKullanici, parola: 'yanlis-parola-' + i}, {oturum: false})).durum);
  const altinci = await post('/api/giris', {kullanici: sahteKullanici, parola: 'yanlis-parola-x'}, {oturum: false});
  ok('5 hatadan sonra 429 + Retry-After', durumlar.slice(0, 5).every(d => d === 401) && durumlar[5] === 429 && altinci.durum === 429 && Number(altinci.h.get('retry-after')) > 0, durumlar.join(','));
  r = await post('/api/giris', sahip, {oturum: false});
  ok('sınır kullanıcı+IP çiftine göre: gerçek sahip etkilenmez', r.durum === 200);
  cerez = cerezAl(r);

  baslik('Davet koduyla ikinci hesap');
  {
    const z = String(simdi());
    let y = await post('/api/yonetim/davet', {}, {oturum: false});
    ok('imzasız yönetim daveti gövdesiz 404', y.durum === 404 && y.metin === '');
    y = await post('/api/yonetim/davet', {}, {oturum: false, basliklar: {'X-KAOS-Yonetim': `${z}.${H('yanlis-sir-'.repeat(4), `admin:${z}.davet`)}`}});
    ok('yanlış sırla yönetim daveti 404', y.durum === 404);
    y = await post('/api/yonetim/davet', {}, {oturum: false, basliklar: {'X-KAOS-Yonetim': `${z}.${H(vars.PANEL_SECRET, `admin:${z}.davet`)}`}});
    ok('panel sırrıyla hesapsız davet kodu üretilir', y.durum === 201 && /^[0-9A-HJKMNP-TV-Z]{4}-/.test(y.veri?.kod ?? ''));
    y = await post('/api/davet-kabul', {kod: y.veri.kod, kullanici: 'yonetim.davetli', parola: 'yonetim-parola-123'}, {oturum: false});
    ok('yönetim davetiyle hesap açılır', y.durum === 200 && y.veri?.kullanici === 'yonetim.davetli');
  }
  r = await post('/api/davet', {}, {oturum: false});
  ok('oturumsuz davet 401', r.durum === 401);
  const davet = await post('/api/davet', {});
  ok('davet kodu üretildi, 7 gün geçerli', davet.durum === 201 && /^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$/.test(davet.veri?.kod ?? '') && Math.abs(davet.veri.bitis - simdi() - 7 * 86400) < 5);
  const konuk = {kullanici: 'konuk.test', parola: 'konuk-parolasi-123'};
  r = await post('/api/davet-kabul', {kod: 'AAAA-BBBB-CCCC', ...konuk}, {oturum: false});
  ok('yanlış davet kodu 403', r.durum === 403 && r.veri?.hata === 'davet_kodu');
  r = await post('/api/davet-kabul', {kod: davet.veri.kod, ...konuk}, {oturum: false, basliklar: {Origin: 'https://saldirgan.example'}});
  ok('davet kabulünde Origin denetimi', r.durum === 403);
  r = await post('/api/davet-kabul', {kod: davet.veri.kod, kullanici: sahip.kullanici, parola: konuk.parola}, {oturum: false});
  ok('alınmış kullanıcı adı 409, kod yanmaz', r.durum === 409 && r.veri?.hata === 'kullanici_var');
  r = await post('/api/davet-kabul', {kod: davet.veri.kod, kullanici: konuk.kullanici, parola: 'kisa'}, {oturum: false});
  ok('kısa parola 400, kod yanmaz', r.durum === 400 && r.veri?.hata === 'parola');
  r = await post('/api/davet-kabul', {kod: davet.veri.kod.toLowerCase(), ...konuk}, {oturum: false});
  const konukCerez = cerezAl(r);
  ok('doğru davet 200 + çerez', r.durum === 200 && r.veri?.kullanici === 'konuk.test' && !!konukCerez);
  r = await istek('/api/ben', {oturum: false, basliklar: {Cookie: konukCerez}});
  ok('davetli oturumu açık', r.veri?.giris === true && r.veri?.kullanici === 'konuk.test');
  r = await post('/api/davet-kabul', {kod: davet.veri.kod, kullanici: 'ucuncu.test', parola: konuk.parola}, {oturum: false});
  ok('kullanılmış davet kodu 403', r.durum === 403 && r.veri?.hata === 'davet_kodu');
  r = await post('/api/giris', konuk, {oturum: false});
  ok('davetli kendi parolasıyla girer', r.durum === 200 && r.veri?.kullanici === 'konuk.test');
  r = await istek('/api/ofisler', {oturum: false, basliklar: {Cookie: cerezAl(r)}});
  ok('davetli ofis listesini görür', r.durum === 200);

  baslik('Ofis açma ve listeleme');
  r = await post('/api/ofisler', {ad: 'Örnek Ofis A', program: 'excel'});
  ok('geçersiz program 400', r.durum === 400);
  r = await post('/api/ofisler', {ad: 'Örnek Ofis A', program: 'luca'}, {basliklar: {'X-KAOS': ''}});
  ok('ofis açmada X-KAOS denetimi', r.durum === 403);
  const ofisA = await post('/api/ofisler', {ad: 'Örnek Ofis A', program: 'luca'});
  ok('ofis A açıldı + eşleştirme kodu', ofisA.durum === 201 && /^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$/.test(ofisA.veri.esleme.kod));
  // Bayrak adı ofis komut satırıyla aynı olmalı (ofis/kaos_ofis/__main__.py: esle --panel … --kod …).
  ok('kurulum komutu tek satır: indirir, eşler, başlatır', ofisA.veri.esleme.komut.includes(`python -m kaos_ofis esle --panel ${ORIGIN} --kod ${ofisA.veri.esleme.kod}`) && ofisA.veri.esleme.komut.includes('Invoke-WebRequest') && ofisA.veri.esleme.komut.includes('kaos_ofis calistir') && ofisA.veri.esleme.komut.includes('"$d/kaos-ortak-main/ofis"') && !/[\r\n]/.test(ofisA.veri.esleme.komut), ofisA.veri.esleme.komut);
  ok('kod 30 gün geçerli', Math.abs(ofisA.veri.esleme.bitis - simdi() - 30 * 24 * 3600) < 5);
  {
    const ind = ofisA.veri.esleme.indir;
    ok('eşleştirmede kurulum dosyası bağlantısı var', ind === `${ORIGIN}/kur/${ofisA.veri.esleme.kod}`, ind);
    const r = await fetch(TABAN + new URL(ind).pathname);
    const t = await r.text();
    ok('kurulum dosyası iner (.cmd, ek olarak)', r.status === 200 && /attachment; filename="KAOS-Kurulum\.cmd"/.test(r.headers.get('content-disposition') ?? ''));
    ok('kurulum dosyasında kod ve panel gömülü, satırlar CRLF', t.includes(`$KOD = '${ofisA.veri.esleme.kod}'`) && t.includes(`$PANEL = '${ORIGIN}'`) && t.startsWith('@echo off\r\n') && !/[^\r]\n/.test(t));
    ok('kurulum dosyası eşler ve açılışa ekler', t.includes('kaos_ofis esle --panel $PANEL --kod $KOD') && t.includes("GetFolderPath('Startup')") && t.includes('#PS-BASLA'));
    ok('bozuk kodla kurulum dosyası gövdesiz 404', (await fetch(TABAN + '/kur/XXXX-XXXX-XXX!')).status === 404 && (await fetch(TABAN + '/kur/abc')).status === 404);
  }
  const A = ofisA.veri.ofis.id;
  {
    const z = String(simdi());
    let y = await post('/api/yonetim/program', {ofis: A, program: 'eta'}, {oturum: false});
    ok('imzasız program değişikliği gövdesiz 404', y.durum === 404 && y.metin === '');
    y = await post('/api/yonetim/program', {ofis: A, program: 'eta'}, {oturum: false, basliklar: {'X-KAOS-Yonetim': `${z}.${H(vars.PANEL_SECRET, `admin:${z}.program`)}`}});
    ok('panel sırrıyla ofis programı değişir', y.durum === 200 && y.veri?.program === 'eta', JSON.stringify([y.durum, y.metin]));
    const l = await istek('/api/ofisler');
    const o = await istek(`/api/ofisler/${A}`);
    ok('program değişikliği listede ve ofis ayrıntısında görünür', JSON.stringify(l.veri).includes('"eta"') && JSON.stringify(o.veri).includes('"program":"eta"'), JSON.stringify(o.veri).slice(0, 200));
    y = await post('/api/yonetim/program', {ofis: A, program: 'luca'}, {oturum: false, basliklar: {'X-KAOS-Yonetim': `${z}.${H(vars.PANEL_SECRET, `admin:${z}.program`)}`}});
  }
  const ofisB = await post('/api/ofisler', {ad: 'Örnek Ofis B', program: 'eta'});
  const B = ofisB.veri.ofis.id;
  {
    // Müşteri hesabı: yalnız kendi ofisi; yönetim uçları kapalı.
    const ortakCerez = cerez;
    const md = await post('/api/davet', {ofis: B});
    ok('ortak müşteri daveti açar (ofise bağlı)', md.durum === 201 && md.veri?.ofis === B);
    const yanlisOfis = await post('/api/davet', {ofis: '00000000-0000-4000-8000-000000000000'});
    ok('olmayan ofise müşteri daveti 400', yanlisOfis.durum === 400);
    const mk = await post('/api/davet-kabul', {kod: md.veri.kod, kullanici: 'ornek.musteri', parola: 'musteri-parola-123'}, {oturum: false});
    ok('müşteri davetiyle hesap açılır, rolü müşteri', mk.durum === 200 && mk.veri?.rol === 'musteri' && mk.veri?.ofis === B);
    cerez = cerezAl(mk);
    const benM = await istek('/api/ben');
    ok('müşteri /ben: rol ve ofis', benM.veri?.rol === 'musteri' && benM.veri?.ofis === B);
    const lm = await istek('/api/ofisler');
    ok('müşteri ofis listesinde yalnız kendi ofisi', lm.durum === 200 && lm.veri.ofisler.length === 1 && lm.veri.ofisler[0].id === B);
    ok('müşteri başka ofisin ayrıntısını göremez', (await istek(`/api/ofisler/${A}`)).durum === 404);
    ok('müşteri başka ofisin görevlerini göremez', (await istek(`/api/ofisler/${A}/gorevler`)).durum === 404);
    ok('müşteri kendi ofisinin ayrıntısını görür', (await istek(`/api/ofisler/${B}`)).durum === 200);
    ok('müşteri kendi ofisinin görev ve mesajlarını görür', (await istek(`/api/ofisler/${B}/gorevler`)).durum === 200 && (await istek(`/api/ofisler/${B}/mesajlar`)).durum === 200);
    ok('müşteri sohbet bileti alır', (await post(`/api/ofisler/${B}/bilet`, {})).durum === 200);
    ok('müşteri yeni ofis açamaz', (await post('/api/ofisler', {ad: 'X', program: 'eta'})).durum === 403);
    const md2 = await post('/api/davet', {ofis: A});
    ok('müşterinin daveti kendi ofisine bağlanır (başka ofise davet açamaz)', md2.durum === 201 && md2.veri?.ofis === B);
    ok('müşteri kendi ofisine eşleştirme kodu üretir', (await post(`/api/ofisler/${B}/esleme-kodu`, {})).durum === 200);
    ok('müşteri başka ofise eşleştirme kodu üretemez', (await post(`/api/ofisler/${A}/esleme-kodu`, {})).durum === 404);
    ok('müşteri başka ofisi askıya alamaz', (await post(`/api/ofisler/${A}/aski`, {askida: true})).durum === 404);
    let ak = await post(`/api/ofisler/${B}/aski`, {askida: true});
    ok('müşteri kendi ofisini askıya alır ve geri açar', ak.durum === 200 && (await post(`/api/ofisler/${B}/aski`, {askida: false})).durum === 200);
    const gm = await post('/api/giris', {kullanici: 'ornek.musteri', parola: 'musteri-parola-123'}, {oturum: false});
    ok('müşteri girişte rolünü alır', gm.durum === 200 && gm.veri?.rol === 'musteri' && gm.veri?.ofis === B);
    cerez = ortakCerez;
    const rolImza = () => { const z = String(simdi()); return {'X-KAOS-Yonetim': `${z}.${H(vars.PANEL_SECRET, `admin:${z}.rol`)}`}; };
    ok('imzasız rol değişikliği 404', (await post('/api/yonetim/rol', {kullanici: 'ornek.musteri', ofis: null}, {oturum: false})).durum === 404);
    let rl = await post('/api/yonetim/rol', {}, {oturum: false, basliklar: rolImza()});
    ok('rol listesi hesapları gösterir', rl.durum === 200 && rl.veri.hesaplar.some(x => x.kullanici === 'ornek.musteri' && x.rol === 'musteri'));
    rl = await post('/api/yonetim/rol', {kullanici: 'yonetim.davetli', ofis: A}, {oturum: false, basliklar: rolImza()});
    ok('ortak müşteri yapılır', rl.durum === 200 && rl.veri.rol === 'musteri' && rl.veri.ofis === A);
    rl = await post('/api/yonetim/rol', {kullanici: 'yonetim.davetli', ofis: null}, {oturum: false, basliklar: rolImza()});
    ok('müşteri yeniden ortak yapılır', rl.durum === 200 && rl.veri.rol === 'ortak');
    const hesaplar = (await post('/api/yonetim/rol', {}, {oturum: false, basliklar: rolImza()})).veri.hesaplar;
    for (const x of hesaplar.filter(x => x.rol === 'ortak').slice(1)) await post('/api/yonetim/rol', {kullanici: x.kullanici, ofis: A}, {oturum: false, basliklar: rolImza()});
    const son = hesaplar.find(x => x.rol === 'ortak');
    rl = await post('/api/yonetim/rol', {kullanici: son.kullanici, ofis: A}, {oturum: false, basliklar: rolImza()});
    ok('son ortak müşteri yapılamaz', rl.durum === 409);
    for (const x of hesaplar.filter(x => x.rol === 'ortak').slice(1)) await post('/api/yonetim/rol', {kullanici: x.kullanici, ofis: null}, {oturum: false, basliklar: rolImza()});
    const benO = await istek('/api/ben');
    ok('ortak /ben: rol ortak', benO.veri?.rol === 'ortak' && benO.veri?.ofis === null);
  }
  ok('ofis B açıldı', ofisB.durum === 201 && /^[0-9a-f-]{36}$/.test(B));
  const s1 = await istek('/api/ofisler?adet=1');
  const s2 = await istek(`/api/ofisler?adet=1&once=${s1.veri.sonraki}`);
  ok('ofis listesi imleçli', s1.veri.ofisler.length === 1 && s1.veri.sonraki && s2.veri.ofisler.length === 1 && s1.veri.ofisler[0].id !== s2.veri.ofisler[0].id && s2.veri.sonraki === null);
  ok('listede bekleyen kod bitişi görünür', s1.veri.ofisler[0].esleme_bitis > simdi());
  r = await istek('/api/ofisler/00000000-0000-4000-8000-000000000000');
  ok('olmayan ofis gövdesiz 404', r.durum === 404 && r.metin === '');

  baslik('Eşleştirme kodu');
  const cihazBilgi = {ad: 'ORNEK-PC', isletim: 'Windows 11', surum: '0.1.0'};
  r = await post('/api/cihaz/esle', {kod: 'ABCD-EFGH-JKMN', cihaz: cihazBilgi}, {basliklar: {'X-KAOS': undefined}});
  ok('yanlış kod gövdesiz 404', r.durum === 404 && r.metin === '');
  r = await post('/api/cihaz/esle', {kod: 'bozuk', cihaz: cihazBilgi});
  ok('biçimsiz kod da aynı 404', r.durum === 404 && r.metin === '');
  const kodA = ofisA.veri.esleme.kod;
  const esleA = await post('/api/cihaz/esle', {kod: kodA.toLowerCase().replace(/-/g, ''), cihaz: cihazBilgi});
  ok('doğru kod (küçük harf, tiresiz) 200', esleA.durum === 200 && esleA.veri.ofis === A && esleA.veri.nesil === 1 && esleA.veri.ad === 'Örnek Ofis A');
  const v = esleA.veri;
  ok('kapı anahtarı = H(GATE_SECRET, office:ofis:nesil)', v.gate.anahtar === H(vars.GATE_SECRET, `office:${A}:1`) && v.gate.url === vars.GATE_URL);
  ok('model belirteci = ofis.nesil.H(MODEL_SECRET, model:ofis:nesil)', v.model.belirtec === `${A}.1.${H(vars.MODEL_SECRET, `model:${A}:1`)}`);
  ok('panel anahtarı = H(PANEL_SECRET, cihaz:ofis:nesil)', v.panel.anahtar === H(vars.PANEL_SECRET, `cihaz:${A}:1`) && v.panel.url === ORIGIN);
  r = await post('/api/cihaz/esle', {kod: kodA, cihaz: cihazBilgi});
  ok('ikinci kullanım aynı 404', r.durum === 404 && r.metin === '');
  const kisa = await post(`/api/ofisler/${B}/esleme-kodu`, {sure_sn: 1});
  ok('test için kısa süreli kod', kisa.durum === 200 && kisa.veri.sure === 1);
  await bekle(2200);
  r = await post('/api/cihaz/esle', {kod: kisa.veri.kod, cihaz: cihazBilgi});
  ok('süresi geçmiş kod aynı 404', r.durum === 404 && r.metin === '');
  r = await post('/api/cihaz/esle', {kod: ofisB.veri.esleme.kod, cihaz: cihazBilgi});
  ok('yeni kod üretilince eski kod geçersiz', r.durum === 404);
  const kodB = await post(`/api/ofisler/${B}/esleme-kodu`, {});
  const esleB = await post('/api/cihaz/esle', {kod: kodB.veri.kod, cihaz: {...cihazBilgi, ad: 'ORNEK-PC-B'}});
  ok('B eşleşti', esleB.durum === 200 && esleB.veri.ofis === B && esleB.veri.nesil === 1);
  const kA = kimlikAl(esleA.veri);
  const kB = kimlikAl(esleB.veri);

  baslik('Yönetim bildirimi (kapı + model geçidi)');
  const ilk = await kadar(() => {
    const k = yonetimCagrilari.find(c => c.hedef === 'kapi' && c.govde?.office === A);
    const m = yonetimCagrilari.find(c => c.hedef === 'model' && c.govde?.ofis === A);
    return k && m ? {k, m} : null;
  });
  ok('eşleşince kapıya gen_min=1 imzalı gitti', ilk?.k.gecerli && ilk.k.yol === '/kapi/v1/admin/office' && ilk.k.govde.gen_min === 1 && ilk.k.govde.closed === false);
  ok('eşleşince modele nesil_min=1 imzalı gitti', ilk?.m.gecerli && ilk.m.yol === '/model/v1/yonetim/ofis' && ilk.m.govde.nesil_min === 1 && ilk.m.govde.askida === false);

  baslik('Cihaz imzası');
  r = await cihaz(kA, '/api/cihaz/kalp', {surum: '0.1.0', durum: {kapi: 'bagli', whatsapp: 'hazir', muhasebe: {program: 'luca', durum: 'hazir'}, model: 'hazir', masaustu: 'var', personel: 'calisiyor', son_hareket: simdi() - 30}, sayilar: {acik_gorev: 2}});
  ok('geçerli imza: kalp 200', r.durum === 200 && r.veri.ofis_durumu === 'etkin' && Array.isArray(r.veri.komutlar) && Math.abs(r.veri.zaman - simdi()) < 5);
  r = await cihaz(kA, '/api/cihaz/kalp', {surum: '0.1.0'}, {imzaBoz: true});
  ok('bozuk imza 401', r.durum === 401 && r.veri.hata === 'kimlik');
  r = await cihaz(kA, '/api/cihaz/kalp', {surum: '0.1.0'}, {govdeDegistir: '{"surum":"9.9.9"}'});
  ok('imzadan sonra değişen gövde 401', r.durum === 401);
  r = await cihaz(kA, '/api/cihaz/kalp', {surum: '0.1.0'}, {zaman: simdi() - 400});
  ok('eski zaman (400 sn) 401 zaman', r.durum === 401 && r.veri.hata === 'zaman' && typeof r.veri.zaman === 'number');
  r = await cihaz(kA, '/api/cihaz/kalp', {surum: '0.1.0'}, {zaman: simdi() + 250});
  ok('pencere içi saat farkı (+250 sn) kabul', r.durum === 200);
  r = await cihaz({...kA, nesil: 2, panelAnahtar: H(vars.PANEL_SECRET, `cihaz:${A}:2`)}, '/api/cihaz/kalp', {});
  ok('verilmemiş nesil 401', r.durum === 401);
  r = await cihaz({...kA, nesil: 2}, '/api/cihaz/kalp', {});
  ok('yanlış nesil (anahtar uyuşmaz) 401', r.durum === 401);
  r = await cihaz(kA, '/api/cihaz/kalp', {}, {ofisBasligi: '00000000-0000-4000-8000-000000000000'});
  ok('bilinmeyen ofis 401', r.durum === 401);

  baslik('Ofisler arası yalıtım');
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: [{id: 'yalitim-1', tur: 'gorev', gorev: 'g-yalitim', veri: {durum: 'running'}}]}, {ofisBasligi: B});
  ok('A cihazı B adına yazamaz (401)', r.durum === 401);
  r = await cihaz({...kA, ofis: B}, '/api/cihaz/mesajlar', {anahtar: 'x', yon: 'gelen', metin: 'x', zaman: simdi()});
  ok('A anahtarıyla B mesajı reddedilir', r.durum === 401);

  baslik('Olaylar: tekilleşme ve sayaçlar');
  const t0 = simdi();
  const paket = [
    {id: 'o-1', zaman: t0, tur: 'gorev', gorev: 'g1', veri: {durum: 'running', kanal: 'whatsapp', olusturma: t0 - 60, guncelleme: t0, model_cagri: 3, arac_cagri: 5, kalem: {1: 2, 2: 1, 5: 4}, tur: 'fatura_isleme'}},
    {id: 'o-2', zaman: t0, tur: 'adim', gorev: 'g1', veri: {n: 1, zaman: t0 - 50, kaynak: 'model', araclar: [{ad: 'luca_fatura_ara', hal: 'completed'}]}},
    {id: 'o-3', zaman: t0, tur: 'adim', gorev: 'g1', veri: {n: 2, zaman: t0 - 20, kaynak: 'yoklama', araclar: [{ad: 'luca_kaydet', hal: 'in_progress'}, {ad: 'luca_geri_oku', hal: 'outcome_unknown'}]}},
    {id: 'o-4', zaman: t0, tur: 'kullanim', gorev: 'g1', veri: {adim: 1, profil: 'kaos-muhakeme', saglayici: 'workers-ai', model: 'ornek/model-a', giris: 1000, onbellek: 200, cikis: 150}},
    {id: 'o-5', zaman: t0, tur: 'kullanim', gorev: 'g1', veri: {adim: 2, profil: 'kaos-muhakeme', saglayici: 'workers-ai', model: 'ornek/model-a'}},
    {id: 'o-6', zaman: t0, tur: 'tani', veri: {ozet: {bekleyen_mesaj: 0, masaustu: true}}},
  ];
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: paket});
  ok('6 olay alındı', r.durum === 200 && r.veri.alinan.length === 6 && r.veri.reddedilen.length === 0, JSON.stringify(r.veri));
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: paket});
  ok('aynı paket ikinci kez: hepsi "alındı" döner', r.durum === 200 && r.veri.alinan.length === 6);
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: [{tur: 'gorev', gorev: 'g9', veri: {}}, {id: 'o-7', tur: 'adim', veri: {n: 1}}]});
  ok('kimliksiz / görevsiz olay reddedilir', r.durum === 200 && r.veri.reddedilen.length === 2 && r.veri.alinan.length === 0);
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: Array.from({length: 101}, (_, i) => ({id: 'f' + i, tur: 'x'}))});
  ok('100 olay üstü 400', r.durum === 400);
  const g1 = await istek(`/api/ofisler/${A}/gorevler/g1`);
  ok('görev yukarı-yazıldı', g1.durum === 200 && g1.veri.gorev.durum === 'running' && g1.veri.gorev.model_cagri === 3 && g1.veri.gorev.kalem['5'] === 4);
  ok('belirteç sayaçları çift artmadı', g1.veri.gorev.belirtec.giris === 1000 && g1.veri.gorev.belirtec.cikis === 150 && g1.veri.gorev.belirtec.cagri === 2 && g1.veri.gorev.belirtec.bilinmeyen === 1, JSON.stringify(g1.veri.gorev.belirtec));
  ok('adımlar bir kez yazıldı', g1.veri.adimlar.length === 2 && g1.veri.adimlar[1].araclar[1].hal === 'outcome_unknown' && g1.veri.adimlar[1].kaynak === 'yoklama');
  // Arayüz, kapının yeniden oynattığı kullanım olayını ikinci kez toplamamak için bu listeye bakar.
  ok('görev ayrıntısı sayılmış kullanım olaylarını verir (yalnız o görevin, yalnız kullanım)',
    JSON.stringify([...(g1.veri.sayilan_kullanim ?? [])].sort()) === JSON.stringify(['o-4', 'o-5']), JSON.stringify(g1.veri.sayilan_kullanim));
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: [{id: 'o-eski', tur: 'gorev', gorev: 'g1', veri: {durum: 'accepted', guncelleme: t0 - 100}}]});
  const g1b = await istek(`/api/ofisler/${A}/gorevler/g1`);
  ok('sıra dışı eski özet durumu geri almaz', g1b.veri.gorev.durum === 'running');
  const kul = await istek(`/api/ofisler/${A}/kullanim?gun=7`);
  const satir = kul.veri?.satirlar?.find(s => s.model === 'ornek/model-a');
  ok('gün sayacı: 2 çağrı, 1000 giriş, 1 bilinmeyen', satir?.cagri === 2 && satir.giris === 1000 && satir.cikis === 150 && satir.onbellek === 200 && satir.bilinmeyen === 1, JSON.stringify(satir));
  ok('kullanım: model geçidi kaynağı ayrı', kul.veri.kaynak === 'ofis_olaylari' && kul.veri.gecit?.veri?.ornek === true, JSON.stringify(kul.veri.gecit));
  const sonGet = () => yonetimCagrilari.filter(c => c.hedef === 'model' && c.yontem === 'GET').at(-1);
  const getGun = c => (c ? new URL(c.yol, 'http://yonetim.ic').searchParams.get('gun') ?? '' : null);
  ok('GET yönetim imzası yol + sorgu üzerinden geçerli', sonGet()?.gecerli === true && sonGet().yol.startsWith(`/model/v1/yonetim/kullanim?ofis=${A}`), JSON.stringify(sonGet()));
  ok('gün sayısı (gun=7) geçide iletilmez: geçit bugünü döndürür', getGun(sonGet()) === '' && kul.veri.gecit?.veri?.gun === 'bugun', JSON.stringify(sonGet()));
  const bugun = new Date((simdi() + 3 * 3600) * 1000).toISOString().slice(0, 10);
  const kulGun = await istek(`/api/ofisler/${A}/kullanim?gun=${bugun}`);
  ok('tarih (YYYY-AA-GG) geçide aynen iletilir', kulGun.durum === 200 && getGun(sonGet()) === bugun && kulGun.veri.gecit?.veri?.gun === bugun && kulGun.veri.bas === bugun && kulGun.veri.bit === bugun, JSON.stringify(kulGun.veri?.gecit));
  const kulVarsayilan = await istek(`/api/ofisler/${A}/kullanim`);
  ok('gun verilmezse de geçit okunur (son 14 gün)', kulVarsayilan.durum === 200 && kulVarsayilan.veri.gecit?.veri?.ornek === true && getGun(sonGet()) === '', JSON.stringify(kulVarsayilan.veri?.gecit));
  baslik('Adım başına belirteç ve önbellek yazma');
  const g1c = await istek(`/api/ofisler/${A}/gorevler/g1`);
  const ad1 = g1c.veri.adimlar.find(x => x.n === 1);
  const ad2 = g1c.veri.adimlar.find(x => x.n === 2);
  ok('adım 1: giriş/önbellek/çıkış kendi çağrısından', ad1?.belirtec?.giris === 1000 && ad1.belirtec.onbellek === 200 && ad1.belirtec.cikis === 150 && ad1.belirtec.cagri === 1 && ad1.belirtec.yazma === 0, JSON.stringify(ad1?.belirtec));
  ok('adım 2: kullanımı bilinmeyen çağrı sıfır sayılmaz, işaretlenir', ad2?.belirtec?.giris === 0 && ad2.belirtec.bilinmeyen === 1 && ad2.belirtec.cagri === 1, JSON.stringify(ad2?.belirtec));
  const yazmaPaketi = [
    {id: 'y-1', zaman: t0, tur: 'kullanim', gorev: 'g1', veri: {adim: 1, profil: 'kaos-muhakeme', saglayici: 'anthropic', model: 'ornek/claude-x', giris: 500, onbellek: 0, yazma: 300, cikis: 50}},
    {id: 'y-2', zaman: t0, tur: 'kullanim', gorev: 'g1', veri: {adim: 1, profil: 'kaos-muhakeme', saglayici: 'workers-ai', model: 'ornek/model-a-v2', giris: 100, onbellek: 0, cikis: 10}},
    {id: 'y-3', zaman: t0, tur: 'kullanim', gorev: 'g1', veri: {adim: 2, profil: 'kaos-muhakeme', saglayici: 'workers-ai', model: 'ornek/model-yok', giris: 40, onbellek: 0, cikis: 4}},
    {id: 'y-4', zaman: t0, tur: 'kullanim', gorev: 'g1', veri: {adim: 2, profil: 'kaos-muhakeme', saglayici: 'workers-ai', model: 'ornek/yazmasiz', giris: 100, onbellek: 0, yazma: 20, cikis: 1}},
    {id: 'y-5', zaman: t0, tur: 'kullanim', gorev: 'g1', veri: {profil: 'kaos-muhakeme', saglayici: 'workers-ai', model: 'ornek/model-a', giris: 7, onbellek: 0, cikis: 1}},
  ];
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: yazmaPaketi});
  ok('kullanım olayları (yazma alanlı) alındı', r.durum === 200 && r.veri.alinan.length === 5, JSON.stringify(r.veri));
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: yazmaPaketi});
  ok('aynı paket ikinci kez: sayaçlar çift artmaz', r.durum === 200 && r.veri.alinan.length === 5);
  const g1d = await istek(`/api/ofisler/${A}/gorevler/g1`);
  const bd1 = g1d.veri.adimlar.find(x => x.n === 1)?.belirtec;
  const bd2 = g1d.veri.adimlar.find(x => x.n === 2)?.belirtec;
  ok('adım 1 toplamı: iki çağrı eklendi, önbellek yazma görünür', bd1?.giris === 1600 && bd1.yazma === 300 && bd1.cikis === 210 && bd1.cagri === 3 && bd1.onbellek === 200, JSON.stringify(bd1));
  ok('adım 2 toplamı', bd2?.giris === 140 && bd2.yazma === 20 && bd2.cagri === 3 && bd2.bilinmeyen === 1, JSON.stringify(bd2));
  const gb = g1d.veri.gorev.belirtec;
  ok('görev toplamı yazmayı içerir', gb.yazma === 320 && gb.giris === 1747 && gb.cagri === 7, JSON.stringify(gb));
  const at = g1d.veri.adim_belirtec_toplam;
  ok('adıma bağlı toplam: adımsız çağrı (y-5) görev toplamından farkı verir', at?.giris === 1740 && gb.giris - at.giris === 7 && gb.cikis - at.cikis === 1, JSON.stringify(at));
  const kul2 = await istek(`/api/ofisler/${A}/kullanim?gun=7`);
  const kr = kul2.veri;
  const bul = m => kr.satirlar.find(x => x.model === m);
  const yakin = (x, y) => typeof x === 'number' && Math.abs(x - y) < 1e-9;
  ok('kullanım: önbellek yazma sütunu gün tablosunda', bul('ornek/claude-x')?.yazma === 300, JSON.stringify(bul('ornek/claude-x')));
  ok('tutar: anthropic (giriş yalnız önbellek dışı) = 500*3 + 300*3.75 + 50*15 µUSD', yakin(bul('ornek/claude-x')?.tutar, (1500 + 1125 + 750) / 1e6), JSON.stringify(bul('ornek/claude-x')));
  ok('tutar: OpenAI uyumlu (giriş toplam, önbellek içinden düşer) = 800*1 + 200*0.1 + 150*2 µUSD (+ y-5: 7*1 + 1*2)', yakin(bul('ornek/model-a')?.tutar, (800 + 20 + 300 + 7 + 2) / 1e6), JSON.stringify(bul('ornek/model-a')));
  ok('tutar: sürümlü model adı en uzun önek fiyatıyla eşleşir', yakin(bul('ornek/model-a-v2')?.tutar, (100 + 20) / 1e6), JSON.stringify(bul('ornek/model-a-v2')));
  ok('tutar: fiyatı olmayan model uydurulmaz (null + neden)', bul('ornek/model-yok')?.tutar === null && bul('ornek/model-yok').tutar_neden === 'fiyat_yok', JSON.stringify(bul('ornek/model-yok')));
  ok('tutar: önbellek yazma fiyatı tanımsızsa hesaplanmaz', bul('ornek/yazmasiz')?.tutar === null && bul('ornek/yazmasiz').tutar_neden === 'yazma_fiyati_yok', JSON.stringify(bul('ornek/yazmasiz')));
  const beklenen = (1500 + 1125 + 750 + 800 + 20 + 300 + 7 + 2 + 120) / 1e6;
  ok('günlük ve aylık tahmini tutar: eksik fiyatlı satırlar toplama girmez, alt sınır işaretlenir', kr.tutar?.para === 'USD' && yakin(kr.tutar.bugun.usd, beklenen) && yakin(kr.tutar.ay.usd, beklenen) && yakin(kr.tutar.secili.usd, beklenen)
    && kr.tutar.bugun.hesaplanamayan === 2 && kr.tutar.bugun.alt_sinir === true && kr.tutar.bugun.eksik.includes('ornek/model-yok'), JSON.stringify(kr.tutar));
  ok('fiyat tablosu: geçerli 3 model, geçersiz girdi atlandı ve bildirildi', kr.fiyat?.tanimli === true && kr.fiyat.model_sayisi === 3 && /ornek\/bozuk/.test(kr.fiyat.hata ?? ''), JSON.stringify(kr.fiyat));
  const fiyatModulu = await import('../src/fiyat.ts').catch(e => ({hata: String(e)}));
  if (fiyatModulu.hata) {
    ok('fiyat.ts birim denetimi (Node türleri soyabiliyor)', false, fiyatModulu.hata);
  } else {
    const {fiyatlariOku, tutarHesapla} = fiyatModulu;
    ok('FIYATLAR yoksa/boşsa tablo boş, hata yok (tutar gösterilmez)', fiyatlariOku(undefined).modeller.size === 0 && fiyatlariOku('  ').modeller.size === 0 && fiyatlariOku('').hata === null);
    ok('FIYATLAR bozuk JSON: boş tablo + hata', fiyatlariOku('{x').modeller.size === 0 && fiyatlariOku('{x').hata !== null && fiyatlariOku('[1]').hata !== null);
    const tb = fiyatlariOku('{"m":{"giris":1,"cikis":1}}');
    ok('onbellek fiyatı yokken önbellek okuması varsa hesaplanmaz; yoksa hesaplanır', tutarHesapla(tb, {model: 'm', saglayici: 'x', giris: 10, onbellek: 5, yazma: 0, cikis: 1}).neden === 'onbellek_fiyati_yok'
      && yakin(tutarHesapla(tb, {model: 'M', saglayici: 'x', giris: 10, onbellek: 0, yazma: 0, cikis: 1}).tutar, 11 / 1e6));
    ok('eksi/NaN fiyat reddedilir', fiyatlariOku('{"m":{"giris":-1,"cikis":1}}').modeller.size === 0);
  }

  const dA = await istek(`/api/ofisler/${A}`);
  ok('ofis ayrıntısı: durum, tanı, etkin iş', dA.durum === 200 && dA.veri.durum.whatsapp === 'hazir' && dA.veri.durum.muhasebe.durum === 'hazir' && dA.veri.tani.bekleyen_mesaj === 0 && dA.veri.etkin_is === 1 && dA.veri.cihaz.ad === 'ORNEK-PC');
  const gB = await istek(`/api/ofisler/${B}/gorevler`);
  ok('B ofisinde A görevi görünmez', gB.durum === 200 && gB.veri.gorevler.length === 0);
  r = await istek(`/api/ofisler/${B}/gorevler/g1`);
  ok('B üzerinden A görevi 404', r.durum === 404);

  baslik('Görev listesi imleci ve süzgeç');
  const ek = [];
  for (let i = 0; i < 5; i++) ek.push({id: `og-${i}`, tur: 'gorev', gorev: `t${i}`, veri: {durum: i % 2 ? 'completed' : 'waiting_external', guncelleme: t0 - 1000 + i, olusturma: t0 - 2000}});
  await cihaz(kA, '/api/cihaz/olaylar', {olaylar: ek});
  const tum = [];
  let imlec = null;
  let sayfaSayisi = 0;
  do {
    r = await istek(`/api/ofisler/${A}/gorevler?adet=2${imlec ? '&once=' + imlec : ''}`);
    tum.push(...r.veri.gorevler.map(g => g.id));
    imlec = r.veri.sonraki;
    sayfaSayisi++;
  } while (imlec && sayfaSayisi < 10);
  ok('imleçle 6 görev, tekrarsız, güncelleme sırasıyla', tum.length === 6 && new Set(tum).size === 6 && tum[0] === 'g1' && sayfaSayisi === 3, tum.join(','));
  r = await istek(`/api/ofisler/${A}/gorevler?durum=completed`);
  ok('durum süzgeci', r.veri.gorevler.length === 2 && r.veri.gorevler.every(g => g.durum === 'completed'));
  r = await istek(`/api/ofisler/${A}/gorevler?durum=etkin`);
  ok('"etkin" süzgeci', r.veri.gorevler.length === 4);

  baslik('Mesajlar: tekilleşme ve imleç');
  r = await cihaz(kA, '/api/cihaz/mesajlar', {anahtar: 'm-1', yon: 'gelen', tur: 'yetkili', metin: 'Örnek mesaj', zaman: t0});
  ok('mesaj yazıldı', r.durum === 200 && r.veri.tamam === true && r.veri.yeni === true);
  r = await cihaz(kA, '/api/cihaz/mesajlar', {anahtar: 'm-1', yon: 'gelen', tur: 'yetkili', metin: 'Örnek mesaj', zaman: t0});
  ok('aynı anahtar ikinci kez yazılmaz', r.durum === 200 && r.veri.yeni === false);
  for (let i = 2; i <= 8; i++) await cihaz(kA, '/api/cihaz/mesajlar', {anahtar: `m-${i}`, yon: i % 2 ? 'gelen' : 'giden', tur: 'sonuc', metin: `Örnek ${i}`, zaman: t0 + i});
  const mes = [];
  imlec = null;
  let ms = 0;
  do {
    r = await istek(`/api/ofisler/${A}/mesajlar?adet=3${imlec ? '&once=' + imlec : ''}`);
    mes.unshift(...r.veri.mesajlar.map(m => m.anahtar));
    imlec = r.veri.sonraki;
    ms++;
  } while (imlec && ms < 10);
  ok('mesaj geçmişi yukarı doğru, 8 tekil, sıralı', mes.length === 8 && mes.join() === 'm-1,m-2,m-3,m-4,m-5,m-6,m-7,m-8' && ms === 3, mes.join());
  r = await cihaz(kA, '/api/cihaz/mesajlar', {anahtar: 'm-x', yon: 'yanlis', metin: 'x'});
  ok('geçersiz yön 400', r.durum === 400);

  baslik('Komutlar ve kalp atışı');
  const kid = randomUUID();
  r = await post(`/api/ofisler/${A}/komut`, {id: kid, ad: 'ofis_durdur'}, {basliklar: {'X-KAOS': '0'}});
  ok('komutta X-KAOS denetimi', r.durum === 403);
  r = await post(`/api/ofisler/${A}/komut`, {id: kid, ad: 'ofis_durdur'});
  ok('komut kaydedildi: bekliyor', r.durum === 201 && r.veri.komut.durum === 'bekliyor');
  r = await post(`/api/ofisler/${A}/komut`, {id: kid, ad: 'ofis_durdur'});
  ok('aynı komut kimliği yeni kayıt açmaz', r.durum === 200 && r.veri.komut.id === kid);
  r = await post(`/api/ofisler/${A}/komut`, {id: randomUUID(), ad: 'sil_hepsini'});
  ok('bilinmeyen komut 400', r.durum === 400);
  r = await post(`/api/ofisler/${A}/komut`, {id: randomUUID(), ad: 'gorev_iptal'});
  ok('görev komutu görevsiz 400', r.durum === 400);
  const gk = randomUUID();
  r = await post(`/api/ofisler/${A}/komut`, {id: gk, ad: 'gorev_duraklat', gorev: 'g1'});
  ok('görev komutu kaydedildi', r.durum === 201);
  r = await cihaz(kA, '/api/cihaz/kalp', {surum: '0.1.0', durum: {personel: 'calisiyor'}});
  const donen = r.veri.komutlar.map(k => k.id);
  ok('kalp atışı bekleyen komutları döndürür', donen.includes(kid) && donen.includes(gk) && r.veri.komutlar.find(k => k.id === gk).gorev === 'g1');
  let d = await istek(`/api/ofisler/${A}`);
  ok('kalpten sonra komut "iletildi"', d.veri.komutlar.find(k => k.id === kid)?.durum === 'iletildi' && d.veri.komutlar.find(k => k.id === kid)?.iletim === 'kalp');
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: [
    {id: 'k-1', tur: 'komut', veri: {id: kid, ad: 'ofis_durdur', ok: true, sonuc: 'durduruldu'}},
    {id: 'k-2', tur: 'komut', gorev: 'g1', veri: {id: gk, ad: 'gorev_duraklat', ok: false, sonuc: 'görev zaten bitmiş'}},
  ]});
  d = await istek(`/api/ofisler/${A}`);
  ok('komut olayıyla "uygulandı"', d.veri.komutlar.find(k => k.id === kid)?.durum === 'uygulandi');
  ok('ret olayıyla "reddedildi"', d.veri.komutlar.find(k => k.id === gk)?.durum === 'reddedildi');
  r = await cihaz(kA, '/api/cihaz/kalp', {surum: '0.1.0'});
  ok('uygulanan komut yeniden dönmez', r.veri.komutlar.length === 0);

  baslik('Kapı bileti');
  r = await post(`/api/ofisler/${A}/bilet`, {});
  const [bo, bb, bi] = (r.veri?.bilet ?? '').split('.');
  ok('bilet biçimi ofis.bitis.imza', r.durum === 200 && r.veri.url === vars.GATE_URL && bo === A && Number(bb) === r.veri.bitis);
  ok('bilet imzası kapının authOwner hesabıyla aynı', bi === H(vars.GATE_SECRET, `owner:${A}.${bb}`));
  ok('bilet kapının biçim denetimine uyar', /^[A-Za-z0-9-]{8,64}$/.test(bo) && /^[a-f0-9]{64}$/.test(bi) && r.veri.bitis > simdi() && r.veri.bitis <= simdi() + 300);
  r = await post(`/api/ofisler/${A}/bilet`, {}, {oturum: false});
  ok('oturumsuz bilet 401', r.durum === 401);

  baslik('Cihaz iptali ve yeni nesil');
  sahte.modelHata = true;
  const onceki = yonetimCagrilari.length;
  r = await post(`/api/ofisler/${A}/cihaz-iptal`, {});
  ok('iptal: nesil_min 2', r.durum === 200 && r.veri.nesil_min === 2);
  const islem = r.veri.islemler[0];
  ok('kapıya iletildi, model iletilemedi (gizlenmedi)', islem.tur === 'cihaz_iptal' && islem.kapi.durum === 'iletildi' && islem.model.durum === 'iletilemedi' && islem.model.hata === 'HTTP 500', JSON.stringify(islem));
  ok('kapıya gen_min=2 gitti', yonetimCagrilari.slice(onceki).some(c => c.hedef === 'kapi' && c.govde.gen_min === 2 && c.gecerli));
  r = await cihaz(kA, '/api/cihaz/kalp', {});
  ok('eski anahtar 403 iptal', r.durum === 403 && r.veri.hata === 'iptal');
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: [{id: 'iptal-sonra', tur: 'gorev', gorev: 'gx', veri: {durum: 'running'}}]});
  ok('eski anahtarla olay da reddedilir', r.durum === 403);
  sahte.modelHata = false;
  await bekle(5500);
  d = await istek(`/api/ofisler/${A}`);
  ok('sonraki istekte yeniden denendi: model iletildi', d.veri.islemler[0].model.durum === 'iletildi', JSON.stringify(d.veri.islemler[0]));
  const kodA2 = await post(`/api/ofisler/${A}/esleme-kodu`, {});
  const esleA2 = await post('/api/cihaz/esle', {kod: kodA2.veri.kod, cihaz: cihazBilgi});
  ok('yeni kodla nesil 2', esleA2.durum === 200 && esleA2.veri.nesil === 2 && esleA2.veri.gate.anahtar === H(vars.GATE_SECRET, `office:${A}:2`));
  const kA2 = kimlikAl(esleA2.veri);
  r = await cihaz(kA2, '/api/cihaz/kalp', {surum: '0.1.1'});
  ok('yeni nesil çalışır', r.durum === 200);
  r = await cihaz(kA, '/api/cihaz/kalp', {});
  ok('eski nesil hâlâ reddedilir', r.durum === 403);

  baslik('Askıya alma');
  r = await post(`/api/ofisler/${A}/aski`, {askida: 'evet'});
  ok('askı değeri boolean olmalı', r.durum === 400);
  const onceki2 = yonetimCagrilari.length;
  r = await post(`/api/ofisler/${A}/aski`, {askida: true});
  ok('askıya alındı, iki hedefe iletildi', r.durum === 200 && r.veri.islemler[0].kapi.durum === 'iletildi' && r.veri.islemler[0].model.durum === 'iletildi');
  ok('kapıya closed:true gitti', yonetimCagrilari.slice(onceki2).some(c => c.hedef === 'kapi' && c.govde.closed === true && c.govde.gen_min === 2));
  r = await cihaz(kA2, '/api/cihaz/kalp', {});
  ok('kalp cevabı "askida"', r.durum === 200 && r.veri.ofis_durumu === 'askida');
  const liste = await istek('/api/ofisler');
  ok('ofis listesi özeti askıyı gösterir', liste.veri.ofisler.find(o => o.id === A)?.ozet?.askida === true);
  r = await post(`/api/ofisler/${A}/aski`, {askida: false});
  r = await cihaz(kA2, '/api/cihaz/kalp', {});
  ok('askıdan çıkınca "etkin"', r.veri.ofis_durumu === 'etkin');

  baslik('Eşleştirme deneme sınırı');
  let son = 0;
  for (let i = 0; i < 12; i++) son = (await post('/api/cihaz/esle', {kod: `ZZZZ-ZZZZ-ZZ${String(i).padStart(2, '0')}`, cihaz: cihazBilgi})).durum;
  ok('IP başına deneme sınırı 429', son === 429);
} catch (e) {
  hatalar.push(`beklenmeyen hata: ${e?.stack ?? e}`);
  console.error(e);
}

console.log(`\nSONUÇ: ${gecen + hatalar.length} denetim, ${gecen} geçti, ${hatalar.length} hata`);
for (const h of hatalar) console.log('  - ' + h);
await kapat(hatalar.length ? 1 : 0);

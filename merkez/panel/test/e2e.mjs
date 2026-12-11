// kaos-panel uçtan uca testi. Yalnız Node 22 yerleşikleri (fetch, crypto, http). Tarayıcı otomasyonu yok.
//
//   cd merkez
//   node panel/test/e2e.mjs
//
// Test `wrangler dev`i geçici bir --persist-to klasörüyle kendisi başlatır ve sonunda kapatır.
// panel/.dev.vars dosyasından yalnız SIRLAR okunur (PANEL_SECRET, GATE_SECRET, MODEL_SECRET).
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
const SIR_ADLARI = ['PANEL_SECRET', 'GATE_SECRET', 'MODEL_SECRET'];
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
  // Yalnız test: her koşuda rastgele üretilen yönetici parolası (gerçek parola değil).
  YONETICI_PAROLASI: 'test-yonetici-' + randomUUID(),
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

async function cihaz(kimlik, yol, govdeNesne, {zaman = simdi(), imzaBoz = false, govdeDegistir = null, ofisBasligi, makine = '', makineImzasiz = false} = {}) {
  const govde = JSON.stringify(govdeNesne);
  // Bilgisayarın izi gönderiliyorsa imzaya da girer (ofis/kaos_ofis/panel_istemci.py ile aynı kural).
  let imza = H(kimlik.panelAnahtar, `POST\n${yol}\n${zaman}\n${sha(govde)}${makine && !makineImzasiz ? `\n${makine}` : ''}`);
  if (imzaBoz) imza = (imza[0] === 'a' ? 'b' : 'a') + imza.slice(1);
  const r = await fetch(TABAN + yol, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-KAOS-Ofis': ofisBasligi ?? kimlik.ofis,
      'X-KAOS-Nesil': String(kimlik.nesil),
      'X-KAOS-Zaman': String(zaman),
      'X-KAOS-Imza': imza,
      ...(makine ? {'X-KAOS-Makine': makine} : {}),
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
  ok('GET /api/ben: parola ayarlı, giriş yok, kullanıcı alanı yok', ben0.durum === 200 && ben0.veri.kurulu === true && ben0.veri.giris === false && !('kullanici' in ben0.veri));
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

  baslik('Yönetici girişi (tek parola, kullanıcı adı yok)');
  const P = vars.YONETICI_PAROLASI;
  let r = await post('/api/giris', {parola: P}, {oturum: false, basliklar: {'X-KAOS': '0'}});
  ok('X-KAOS başlığı yoksa 403', r.durum === 403 && r.veri?.hata === 'koken');
  r = await post('/api/giris', {parola: P}, {oturum: false, basliklar: {Origin: 'https://saldirgan.example'}});
  ok('yabancı Origin 403', r.durum === 403 && r.veri?.hata === 'koken');
  r = await post('/api/giris', {parola: P}, {oturum: false, basliklar: {'Content-Type': 'text/plain'}});
  ok('Content-Type json değilse 415', r.durum === 415);
  r = await post('/api/giris', {parola: 'yanlis-parola-xxx'}, {oturum: false});
  ok('yanlış parola 401', r.durum === 401 && r.veri?.hata === 'giris');
  r = await post('/api/giris', {}, {oturum: false});
  ok('boş parola 401', r.durum === 401);
  r = await post('/api/giris', {parola: P}, {oturum: false});
  const sc = r.h.get('set-cookie') ?? '';
  ok('doğru parola 200 + çerez', r.durum === 200 && /HttpOnly/i.test(sc) && /SameSite=Strict/i.test(sc) && /Path=\/api/.test(sc), sc);
  ok('http PANEL_URL için Secure atlanır', !/;\s*Secure/i.test(sc));
  cerez = cerezAl(r);
  r = await istek('/api/ben');
  ok('girişten sonra oturum açık', r.veri?.kurulu === true && r.veri?.giris === true);
  for (const y of ['/api/kurulum', '/api/davet', '/api/davet-kabul', '/api/yonetim/davet', '/api/yonetim/hesap', '/api/yonetim/rol']) {
    ok(`kaldırılan yol gövdesiz 404: ${y}`, (await post(y, {})).durum === 404);
  }

  baslik('Oturum, deneme sınırı, çıkış');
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
  r = await post('/api/giris', {parola: P}, {oturum: false});
  cerez = cerezAl(r);
  ok('yeniden giriş 200', r.durum === 200 && !!cerez);
  const ikinci = cerezAl(await post('/api/giris', {parola: P}, {oturum: false}));
  ok('iki tarayıcı aynı anda açık kalır', (await istek('/api/ofisler', {oturum: false, basliklar: {Cookie: ikinci}})).durum === 200 && (await istek('/api/ofisler')).durum === 200);
  {
    const d = [];
    for (let i = 0; i < 9; i++) d.push((await post('/api/giris', {parola: 'yanlis-' + i}, {oturum: false})).durum);
    const son = await post('/api/giris', {parola: P}, {oturum: false});
    ok('8 hatalı denemeden sonra 429 (doğru parola da bekler)', d.slice(0, 8).every(x => x === 401) && d[8] === 429 && son.durum === 429 && Number(son.h.get('retry-after')) > 0, d.join(','));
    ok('sınır açık oturumu etkilemez', (await istek('/api/ofisler')).durum === 200);
  }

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
    // Yayında kurulum paketi varsa (public/indir/paket.json) dosya paket başlatıcısıdır, yoksa eski tek dosyalık kurulum.
    const tur = r.headers.get('x-kaos-kurulum');
    const paketJson = await fetch(TABAN + '/indir/paket.json').then(x => (x.ok ? x.json() : null)).catch(() => null);
    const paketVar = !!paketJson && typeof paketJson.dosya === 'string';
    ok('kurulum dosyasının türü yayındaki pakete göre', tur === (paketVar ? 'paket' : 'tek-dosya') && r.headers.get('cache-control') === 'no-store', `${tur} paket=${paketVar}`);
    ok('kurulum dosyası iner (.cmd, ek olarak)', r.status === 200 && new RegExp(`attachment; filename="${paketVar ? 'DENK-KAOS-Kurulum' : 'KAOS-Kurulum'}[.]cmd"`).test(r.headers.get('content-disposition') ?? ''));
    ok('kurulum dosyasında kod ve panel gömülü, satırlar CRLF', t.includes(`$KOD = '${ofisA.veri.esleme.kod}'`) && t.includes(`$PANEL = '${ORIGIN}'`) && t.startsWith('@echo off\r\n') && !/[^\r]\n/.test(t));
    if (paketVar) {
      ok('başlatıcı paketi panelden indirir, özetini denetler, kurulumu kodla başlatır',
        t.includes(`$ZIP = '${paketJson.dosya}'`) && t.includes(`$SHA = '${String(paketJson.sha256).toUpperCase()}'`) && t.includes("$PANEL + '/indir/' + $ZIP") &&
        t.includes("-Kod ' + $KOD + ' -Panel ' + $PANEL + ' -Baslat'") && t.includes('#PS-BASLA') && !t.includes('__'), t.slice(0, 300));
    } else {
      ok('kurulum dosyası eşler ve açılışa ekler', t.includes('kaos_ofis esle --panel $PANEL --kod $KOD') && t.includes("GetFolderPath('Startup')") && t.includes('#PS-BASLA'));
    }
    {
      // Dosyasız yol: panelden kopyalanan komut bu metni indirip çalıştırır (irm | iex).
      const rp = await fetch(TABAN + new URL(ind).pathname + '/ps');
      const tp = await rp.text();
      if (paketVar) {
        ok('dosyasız kurulum betiği: düz metin, kod ve paket gömülü, hata halinde bekler',
          rp.status === 200 && (rp.headers.get('content-type') ?? '').startsWith('text/plain; charset=utf-8') && rp.headers.get('x-kaos-kurulum') === 'paket-komut' &&
          tp.startsWith('#PS-BASLA') && tp.includes(`$KOD = '${ofisA.veri.esleme.kod}'`) && tp.includes(`$ZIP = '${paketJson.dosya}'`) && tp.includes('Read-Host') && !tp.includes('__'), tp.slice(0, 200));
      } else {
        ok('paket yayında değilken dosyasız kurulum betiği yok (404)', rp.status === 404);
      }
    }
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

    // Claude/araç erişimi: çerezsiz, panel sırrıyla imzalı (X-KAOS-Api). Ortakla aynı yetki.
    const api = (yontem, yol, govde, {sir = vars.PANEL_SECRET, z = String(simdi()), imzaYol = yol} = {}) => {
      const ham = govde === undefined ? '' : JSON.stringify(govde);
      const imza = H(sir, `api:${z} ${yontem} ${imzaYol} ${sha(ham)}`);
      const h = {'X-KAOS-Api': `${z}.${imza}`};
      if (govde !== undefined) h['Content-Type'] = 'application/json';
      return istek(yol, {yontem, oturum: false, basliklar: h, ham: govde === undefined ? undefined : ham});
    };
    let a1 = await api('GET', '/api/ofisler');
    ok('imzalı istek ofis listesini görür (çerezsiz)', a1.durum === 200 && a1.veri.ofisler.some(o => o.id === A) && a1.veri.ofisler.some(o => o.id === B));
    a1 = await api('GET', `/api/ofisler/${A}`);
    ok('imzalı istek ofis ayrıntısını görür', a1.durum === 200 && JSON.stringify(a1.veri).includes(A));
    ok('imzalı istek görev ve mesajları görür', (await api('GET', `/api/ofisler/${A}/gorevler`)).durum === 200 && (await api('GET', `/api/ofisler/${A}/mesajlar?adet=5`)).durum === 200);
    ok('imzalı istek sohbet bileti alır', (await api('POST', `/api/ofisler/${A}/bilet`, {})).durum === 200);
    ok('yanlış sırla imza gövdesiz 404', (await api('GET', '/api/ofisler', undefined, {sir: 'yanlis-sir'})).metin === '');
    ok('başka yola ait imza geçmez', (await api('GET', `/api/ofisler/${A}`, undefined, {imzaYol: '/api/ofisler'})).durum === 404);
    ok('10 dakikalık eski imza geçmez', (await api('GET', '/api/ofisler', undefined, {z: String(simdi() - 600)})).durum === 404);
    {
      const z = String(simdi());
      const imza = H(vars.PANEL_SECRET, `api:${z} POST /api/ofisler/${A}/aski ${sha(JSON.stringify({askida: false}))}`);
      const r = await istek(`/api/ofisler/${A}/aski`, {yontem: 'POST', oturum: false, basliklar: {'X-KAOS-Api': `${z}.${imza}`, 'Content-Type': 'application/json'}, ham: JSON.stringify({askida: true})});
      ok('gövdesi değiştirilmiş imzalı istek geçmez', r.durum === 404);
    }
    ok('imzalı istekle giriş/kurulum yapılamaz', (await api('POST', '/api/giris', {kullanici: 'x', parola: 'y'})).durum === 404);
    const ak = await api('POST', `/api/ofisler/${B}/aski`, {askida: true});
    ok('imzalı istek ofisi askıya alır ve geri açar', ak.durum === 200 && (await api('POST', `/api/ofisler/${B}/aski`, {askida: false})).durum === 200);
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
  baslik('Denetim: hüküm, kayıt ve süzgeç');
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: [
    {id: 'd:1:g1', zaman: t0, tur: 'denetim', gorev: 'g1', veri: {sonuc: 'bitti', iddia: 'completed', zaman: t0 - 5, bulgular: [{kod: 'sonuc_bekliyor', sayi: 1}], kalem: {5: 4}}},
    {id: 'd:2:g1', zaman: t0, tur: 'denetim', gorev: 'g1', veri: {sonuc: 'supheli', iddia: 'completed', zaman: t0, bulgular: [{kod: 'sonuc_gitmedi', sayi: 1}, {kod: 'KOTU KOD', sayi: 3}], kalem: {5: 4}}},
    {id: 'd:3:g2', zaman: t0, tur: 'denetim', gorev: 'g2', veri: {sonuc: 'eksik', iddia: 'partially_completed', zaman: t0, bulgular: [{kod: 'acik_kalem', sayi: 2}]}},
    {id: 'd:4:g3', zaman: t0, tur: 'denetim', gorev: 'g3', veri: {sonuc: 'bilinmeyen', iddia: 'completed'}},
    {id: 'd:5:g1', zaman: t0, tur: 'denetim', gorev: 'g1', veri: {sonuc: 'bitti', iddia: 'completed', zaman: t0 - 60}},
  ]});
  ok('denetim olayları: geçersiz hüküm reddedilir', r.durum === 200 && r.veri.alinan.length === 4 && r.veri.reddedilen.length === 1 && r.veri.reddedilen[0].id === 'd:4:g3', JSON.stringify(r.veri));
  const den = await istek(`/api/ofisler/${A}/denetim`);
  const dg1 = den.veri?.isler?.find(x => x.gorev === 'g1');
  ok('denetim: sayım işlerin son hükmünü sayar', den.durum === 200 && den.veri.sayim.supheli === 1 && den.veri.sayim.eksik === 1 && den.veri.sayim.bitti === 0, JSON.stringify(den.veri?.sayim));
  ok('denetim: sıra dışı eski hüküm son hükmü geri almaz', dg1?.sonuc === 'supheli' && dg1.tur === 'fatura_isleme', JSON.stringify(dg1));
  ok('denetim: geçersiz bulgu kodu atılır', JSON.stringify(dg1?.bulgular) === JSON.stringify([{kod: 'sonuc_gitmedi', sayi: 1}]), JSON.stringify(dg1?.bulgular));
  ok('denetim kaydı: her hüküm bir satır, yeniden eskiye', den.veri.kayit.length === 4 && den.veri.kayit[0].gorev === 'g1' && den.veri.kayit[0].sonuc === 'bitti', JSON.stringify(den.veri.kayit));
  const denS = await istek(`/api/ofisler/${A}/denetim?sonuc=eksik&adet=2`);
  ok('denetim süzgeci ve sayfalama', denS.durum === 200 && denS.veri.isler.length === 1 && denS.veri.isler[0].gorev === 'g2' && denS.veri.kayit.length === 2 && denS.veri.sonraki !== null, JSON.stringify(denS.veri));
  const denE = await istek(`/api/ofisler/${A}/denetim?once=${denS.veri.sonraki}&adet=2`);
  ok('denetim kaydı: daha eski sayfa', denE.durum === 200 && denE.veri.kayit.length === 2 && denE.veri.sonraki === null, JSON.stringify(denE.veri));
  ok('denetim: bozuk süzgeç 400', (await istek(`/api/ofisler/${A}/denetim?sonuc=X1`)).durum === 400);
  baslik('Tetikçi: tetikleme kaydı ve komutlar');
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: [
    {id: 'k:1:g1', zaman: t0, tur: 'tetik', gorev: 'g1', veri: {hukum: 'supheli', eylem: 'dogrulat', sira: 1, en_fazla: 1, sonuc: 'yapildi', kaynak: 'otomatik', zaman: t0}},
    {id: 'k:2:g2', zaman: t0, tur: 'tetik', gorev: 'g2', veri: {hukum: 'takildi', eylem: 'surdur', sira: 2, en_fazla: 2, sonuc: 'vazgecti', kaynak: 'otomatik', zaman: t0 + 1}},
    {id: 'k:3:g2', zaman: t0, tur: 'tetik', gorev: 'g2', veri: {hukum: 'takildi', eylem: 'sil_hepsini', sira: 1, sonuc: 'yapildi'}},
    {id: 'k:4:g2', zaman: t0, tur: 'tetik', gorev: 'g2', veri: {hukum: 'takildi', eylem: 'surdur', sira: 3, sonuc: 'yapildi', kaynak: 'Ornek Firma A.S.', not: 'serbest metin gitmemeli'}},
    {id: 'k:1:g1', zaman: t0, tur: 'tetik', gorev: 'g1', veri: {hukum: 'supheli', eylem: 'dogrulat', sira: 1, en_fazla: 1, sonuc: 'yapildi'}},
  ]});
  ok('tetik olayları: bilinmeyen eylem reddedilir, yinelenen olay bir kez yazılır', r.durum === 200 && r.veri.reddedilen.length === 1 && r.veri.reddedilen[0].id === 'k:3:g2', JSON.stringify(r.veri));
  const tet = await istek(`/api/ofisler/${A}/denetim`);
  ok('tetik sayımı ve son tetiklemeler', tet.durum === 200 && tet.veri.tetik.sayim.yapildi === 2 && tet.veri.tetik.sayim.vazgecti === 1 && tet.veri.tetik.son.length === 3, JSON.stringify(tet.veri?.tetik));
  ok('tetik: işin son tetiklemesi hüküm satırına eklenir', tet.veri.isler.find(x => x.gorev === 'g1')?.tetik?.eylem === 'dogrulat' && tet.veri.isler.find(x => x.gorev === 'g2')?.tetik?.deneme === 3, JSON.stringify(tet.veri.isler.map(x => x.tetik)));
  ok('tetik: tanınmayan kaynak ve serbest metin saklanmaz', !JSON.stringify(tet.veri.tetik).includes('Ornek Firma') && !JSON.stringify(tet.veri.tetik).includes('serbest') && tet.veri.tetik.son[0].kaynak === 'otomatik', JSON.stringify(tet.veri.tetik.son[0]));
  const tk1 = randomUUID();
  const tk2 = randomUUID();
  r = await post(`/api/ofisler/${A}/komut`, {id: tk1, ad: 'gorev_tetikle', gorev: 'g1'});
  ok('komut: gorev_tetikle kabul edilir', r.durum === 201 && r.veri.komut.ad === 'gorev_tetikle' && r.veri.komut.gorev === 'g1', JSON.stringify(r.veri));
  ok('komut: gorev_tetikle görevsiz reddedilir', (await post(`/api/ofisler/${A}/komut`, {id: randomUUID(), ad: 'gorev_tetikle'})).durum === 400);
  r = await post(`/api/ofisler/${A}/komut`, {id: tk2, ad: 'tetikci_kapat'});
  ok('komut: tetikci_kapat kabul edilir', r.durum === 201 && r.veri.komut.ad === 'tetikci_kapat', JSON.stringify(r.veri));
  r = await cihaz(kA, '/api/cihaz/kalp', {surum: '0.1.0', durum: {kapi: 'bagli', whatsapp: 'hazir', muhasebe: {program: 'luca', durum: 'hazir'}, model: 'hazir', masaustu: 'var', personel: 'calisiyor', tetikci: 'kapali', son_hareket: simdi() - 30}, sayilar: {acik_gorev: 2}});
  const tetDurum = await istek(`/api/ofisler/${A}`);
  ok('kalp: tetikçi durumu saklanır', r.durum === 200 && tetDurum.veri?.durum?.tetikci === 'kapali', JSON.stringify(tetDurum.veri?.durum));
  ok('denetim cevabı tetikçi durumunu taşır', (await istek(`/api/ofisler/${A}/denetim`)).veri?.tetik?.durum === 'kapali');
  r = await cihaz(kA, '/api/cihaz/olaylar', {olaylar: [
    {id: 'c:' + tk1, tur: 'komut', gorev: 'g1', veri: {id: tk1, ad: 'gorev_tetikle', ok: true, sonuc: 'Kaldığı yerden sürdürüldü'}},
    {id: 'c:' + tk2, tur: 'komut', veri: {id: tk2, ad: 'tetikci_kapat', ok: true, sonuc: 'tetikçi kapatıldı'}},
  ]});
  const tetKomut = (await istek(`/api/ofisler/${A}`)).veri?.komutlar ?? [];
  ok('tetikçi komutları sonuç olayıyla "uygulandı"', tetKomut.find(k => k.id === tk1)?.durum === 'uygulandi' && tetKomut.find(k => k.id === tk2)?.durum === 'uygulandi', JSON.stringify(tetKomut.slice(0, 3)));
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

  baslik('Deneme ofisi işareti');
  ok('eşleşme cevabında deneme varsayılan false', esleA2.veri.deneme === false && esleB.veri.deneme === false);
  r = await post(`/api/ofisler/${B}/deneme`, {acik: 'evet'});
  ok('deneme değeri boolean olmalı', r.durum === 400);
  r = await post(`/api/ofisler/${B}/deneme`, {acik: true}, {basliklar: {'X-KAOS': '0'}});
  ok('deneme ayarında X-KAOS denetimi', r.durum === 403);
  r = await post(`/api/ofisler/${B}/deneme`, {acik: true}, {oturum: false});
  ok('oturumsuz deneme ayarı reddedilir', r.durum === 401);
  r = await post(`/api/ofisler/${B}/deneme`, {acik: true});
  ok('deneme açıldı, zamanıyla geçmişe yazıldı', r.durum === 200 && r.veri.deneme === true && r.veri.deneme_gecmis.length === 1 && r.veri.deneme_gecmis[0].acik === true && r.veri.deneme_gecmis[0].zaman > 0);
  const kodB2 = await post(`/api/ofisler/${B}/esleme-kodu`, {});
  const esleB2 = await post('/api/cihaz/esle', {kod: kodB2.veri.kod, cihaz: {...cihazBilgi, ad: 'ORNEK-PC-B'}});
  ok('deneme ofisinin eşleşme cevabı deneme:true taşır', esleB2.durum === 200 && esleB2.veri.deneme === true);
  d = await istek(`/api/ofisler/${B}`);
  const denemeA = await istek(`/api/ofisler/${A}`);
  ok('ayrıntıda deneme görünür, başka ofis etkilenmez', d.veri.deneme === true && denemeA.veri.deneme === false);
  r = await post(`/api/ofisler/${B}/deneme`, {acik: false});
  ok('deneme kapatıldı, geçmiş iki kayıt', r.durum === 200 && r.veri.deneme === false && r.veri.deneme_gecmis.length === 2);

  baslik('Ekran izleme izni');
  r = await cihaz(kA2, '/api/cihaz/kalp', {surum: '0.1.1', durum: {kapi: 'bagli', personel: 'calisiyor', ekran_izni: true}});
  d = await istek(`/api/ofisler/${A}`);
  ok('kalpteki ekran izni ayrıntıda görünür', r.durum === 200 && d.veri.durum.ekran_izni === true);
  r = await cihaz(kA2, '/api/cihaz/kalp', {surum: '0.1.1', durum: {kapi: 'bagli', personel: 'calisiyor', ekran_izni: 'evet'}});
  d = await istek(`/api/ofisler/${A}`);
  ok('boolean olmayan ekran izni saklanmaz', d.veri.durum.ekran_izni === undefined);
  r = await post(`/api/ofisler/${A}/komut`, {id: randomUUID(), ad: 'ekran_izin_ac'});
  ok('ekran_izin_ac komutu kabul edilir', r.durum === 201 && r.veri.komut.ad === 'ekran_izin_ac');
  r = await post(`/api/ofisler/${A}/komut`, {id: randomUUID(), ad: 'ekran_izin_kapat', gorev: 'g-1'});
  ok('ekran izni komutu göreve bağlanamaz', r.durum === 400);
  r = await post(`/api/ofisler/${A}/komut`, {id: randomUUID(), ad: 'ekran_izin_kapat'}, {oturum: false});
  ok('oturumsuz ekran izni komutu reddedilir', r.durum === 401);
  r = await cihaz(kA2, '/api/cihaz/kalp', {surum: '0.1.1'});
  ok('kalp atışı ekran izni komutunu ofise taşır', r.veri.komutlar.some(k => k.ad === 'ekran_izin_ac'));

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

  baslik('Uzaktan kurulum: aktivasyon kodu');
  const ofisC = await post('/api/ofisler', {ad: 'Örnek Ofis C', program: 'eta'});
  const C = ofisC.veri.ofis.id;
  ok('olağan kodda aktivasyon yok', ofisC.durum === 201 && ofisC.veri.esleme.aktivasyon === null);
  const akt = await post(`/api/ofisler/${C}/esleme-kodu`, {aktivasyon: true});
  ok('aktivasyonlu kod: 6 rakam ayrı verilir, bağlantıda yer almaz',
    akt.durum === 200 && /^\d{6}$/.test(akt.veri.aktivasyon) && !akt.veri.indir.includes(akt.veri.aktivasyon) && !akt.veri.komut.includes(akt.veri.aktivasyon));
  r = await post('/api/cihaz/esle', {kod: ofisC.veri.esleme.kod, cihaz: cihazBilgi});
  ok('aktivasyonlu kod üretilince önceki bağlantı geçersiz', r.durum === 404);
  r = await post('/api/cihaz/esle', {kod: akt.veri.kod, cihaz: cihazBilgi});
  ok('aktivasyon kodu verilmeden eşleşmez (403 aktivasyon_gerekli)', r.durum === 403 && r.veri.hata === 'aktivasyon_gerekli');
  const yanlis = akt.veri.aktivasyon === '000000' ? '111111' : '000000';
  r = await post('/api/cihaz/esle', {kod: akt.veri.kod, aktivasyon: yanlis, cihaz: cihazBilgi});
  ok('yanlış aktivasyon kodu reddedilir, kalan hak bildirilir', r.durum === 403 && r.veri.hata === 'aktivasyon' && r.veri.kalan === 4);
  r = await istek(`/api/ofisler/${C}`);
  ok('yanlış denemeler ofisi eşleştirmez', r.veri.cihaz === null);
  const esleC = await post('/api/cihaz/esle', {kod: akt.veri.kod, aktivasyon: `${akt.veri.aktivasyon.slice(0, 3)} ${akt.veri.aktivasyon.slice(3)}`, cihaz: cihazBilgi});
  ok('doğru aktivasyon koduyla eşleşir (boşluklu yazım da kabul)', esleC.durum === 200 && esleC.veri.ofis === C && esleC.veri.nesil === 1);
  r = await post('/api/cihaz/esle', {kod: akt.veri.kod, aktivasyon: akt.veri.aktivasyon, cihaz: cihazBilgi});
  ok('aktivasyonlu kod da tek kullanımlık', r.durum === 404);
  const akt2 = await post(`/api/ofisler/${C}/esleme-kodu`, {aktivasyon: true});
  const yanlis2 = akt2.veri.aktivasyon === '000000' ? '111111' : '000000';
  let sonAkt = null;
  for (let i = 0; i < 5; i++) sonAkt = await post('/api/cihaz/esle', {kod: akt2.veri.kod, aktivasyon: yanlis2, cihaz: cihazBilgi});
  ok('beşinci yanlışta kalan hak 0', sonAkt.durum === 403 && sonAkt.veri.hata === 'aktivasyon' && sonAkt.veri.kalan === 0);
  r = await post('/api/cihaz/esle', {kod: akt2.veri.kod, aktivasyon: akt2.veri.aktivasyon, cihaz: cihazBilgi});
  ok('hak bitince kod ölür: doğru aktivasyon da kabul edilmez', r.durum === 404);

  baslik('Makine kilidi');
  const kC = kimlikAl(esleC.veri);
  const izA = 'a'.repeat(64);
  const izB = 'b'.repeat(64);
  r = await cihaz(kC, '/api/cihaz/kalp', {surum: '0.1.0'});
  ok('kilitten önce eşleşmiş ofis izsiz kabul edilir', r.durum === 200);
  r = await istek(`/api/ofisler/${C}`);
  ok('kilitsiz ofiste iz görünmez', r.veri.cihaz.makine === null && r.veri.makine_red === null);
  r = await cihaz(kC, '/api/cihaz/kalp', {surum: '0.1.0'}, {makine: izA, makineImzasiz: true});
  ok('iz başlığı imzaya girmemişse istek reddedilir', r.durum === 401);
  r = await cihaz(kC, '/api/cihaz/kalp', {surum: '0.1.0'}, {makine: 'kisa'});
  ok('biçimsiz iz reddedilir', r.durum === 401);
  r = await cihaz(kC, '/api/cihaz/kalp', {surum: '0.1.0'}, {makine: izA});
  ok('ilk görülen ize kilitlenir', r.durum === 200);
  r = await cihaz(kC, '/api/cihaz/kalp', {surum: '0.1.0'}, {makine: izB});
  ok('başka bilgisayarın iziyle gelen istek 403 makine', r.durum === 403 && r.veri.hata === 'makine');
  r = await cihaz(kC, '/api/cihaz/olaylar', {olaylar: []});
  ok('kilitli ofiste izsiz istek de reddedilir', r.durum === 403 && r.veri.hata === 'makine');
  r = await cihaz(kC, '/api/cihaz/kalp', {surum: '0.1.0'}, {makine: izA});
  ok('kilitli olduğu bilgisayar çalışmaya devam eder', r.durum === 200);
  r = await istek(`/api/ofisler/${C}`);
  ok('panel kilidi ve reddedilen kullanımı gösterir, tam izi göstermez',
    r.veri.cihaz.makine === 'aaaaaaaa' && r.veri.makine_red?.sayi === 2 && r.veri.makine_red.iz === null && !JSON.stringify(r.veri).includes(izA));
  const kodC3 = await post(`/api/ofisler/${C}/esleme-kodu`, {});
  const esleC3 = await post('/api/cihaz/esle', {kod: kodC3.veri.kod, cihaz: {...cihazBilgi, makine: izB}});
  ok('yeniden eşleştirme kilidi yeni bilgisayara taşır', esleC3.durum === 200 && esleC3.veri.nesil === 2);
  const kC3 = kimlikAl(esleC3.veri);
  r = await cihaz(kC3, '/api/cihaz/kalp', {surum: '0.1.0'}, {makine: izB});
  ok('yeni bilgisayar kabul edilir', r.durum === 200);
  r = await cihaz(kC3, '/api/cihaz/kalp', {surum: '0.1.0'}, {makine: izA});
  ok('eski bilgisayarın izi yeni kimlikle kabul edilmez', r.durum === 403 && r.veri.hata === 'makine');
  r = await cihaz(kC, '/api/cihaz/kalp', {surum: '0.1.0'}, {makine: izA});
  ok('eski bilgisayarın eski kimliği iptal sayılır', r.durum === 403 && r.veri.hata === 'iptal');
  r = await istek(`/api/ofisler/${C}`);
  ok('yeni eşleşmede iz eşleştirmeden gelir, eski red kaydı silinip yenisi sayılır', r.veri.cihaz.makine === 'bbbbbbbb' && r.veri.makine_red?.sayi === 1);

  baslik('Deneme işareti aktivasyonlu uzaktan kurulumda');
  ok('aktivasyonlu eşleşme cevabında deneme alanı var (varsayılan false)', esleC.veri.deneme === false);
  r = await post(`/api/ofisler/${C}/deneme`, {acik: true});
  const akt3 = await post(`/api/ofisler/${C}/esleme-kodu`, {aktivasyon: true});
  r = await post('/api/cihaz/esle', {kod: akt3.veri.kod, cihaz: {...cihazBilgi, makine: izB}});
  ok('deneme ofisinde de aktivasyon kodu şart', r.durum === 403 && r.veri.hata === 'aktivasyon_gerekli' && r.veri.deneme === undefined);
  const esleC4 = await post('/api/cihaz/esle', {kod: akt3.veri.kod, aktivasyon: akt3.veri.aktivasyon, cihaz: {...cihazBilgi, makine: izB}});
  ok('aktivasyon kodlu eşleşme deneme:true taşır', esleC4.durum === 200 && esleC4.veri.deneme === true && esleC4.veri.nesil === 3);
  r = await post(`/api/ofisler/${C}/deneme`, {acik: false});

  baslik('Tüketim: etkin iş önbelleği, tekilleştirme satırı, saklama sınırları');
  {
    // Ayrı ofis: tablo boyutları (yalnız TEST_KISA_SURE=1 iken ayrıntıda `tablo_sayilari`) başka bölümlerden etkilenmesin.
    const ofisS = await post('/api/ofisler', {ad: 'Örnek Ofis Saklama', program: 'luca'});
    const S = ofisS.veri.ofis.id;
    const kS = kimlikAl((await post('/api/cihaz/esle', {kod: ofisS.veri.esleme.kod, cihaz: cihazBilgi})).veri);
    const ts = simdi();
    const yolla = async olaylar => {
      for (let i = 0; i < olaylar.length; i += 100) {
        const y = await cihaz(kS, '/api/cihaz/olaylar', {olaylar: olaylar.slice(i, i + 100)});
        if (y.durum !== 200 || y.veri.reddedilen.length) throw new Error('olay yollanamadı: ' + JSON.stringify(y.veri));
      }
    };
    const ayr = async () => (await istek(`/api/ofisler/${S}`)).veri;
    const listede = async () => (await istek('/api/ofisler')).veri.ofisler.find(o => o.id === S);
    let a = await ayr();
    ok('test ayrıntısı tablo boyutlarını verir', typeof a.tablo_sayilari?.olaylar === 'number' && a.etkin_is === 0, JSON.stringify(a.tablo_sayilari));

    await yolla([{id: 's-g1', zaman: ts, tur: 'gorev', gorev: 'sg1', veri: {durum: 'running', guncelleme: ts}}]);
    a = await ayr();
    ok('etkin iş: süren görev sayılır (ayrıntı ve liste)', a.etkin_is === 1 && (await listede())?.ozet?.etkin_is === 1, JSON.stringify((await listede())?.ozet));
    await yolla([{id: 's-g1', zaman: ts, tur: 'gorev', gorev: 'sg1', veri: {durum: 'running', guncelleme: ts}},
      {id: 's-g2', zaman: ts, tur: 'gorev', gorev: 'sg1', veri: {durum: 'running', guncelleme: ts + 1, model_cagri: 2}}]);
    ok('etkin iş: aynı durumdaki güncelleme sayıyı değiştirmez', (await ayr()).etkin_is === 1);
    await yolla([{id: 's-g3', zaman: ts, tur: 'gorev', gorev: 'sg1', veri: {durum: 'completed', guncelleme: ts + 2}}]);
    ok('etkin iş: görev bitince düşer (ayrıntı ve liste)', (await ayr()).etkin_is === 0 && (await listede())?.ozet?.etkin_is === 0);
    await yolla([{id: 's-g4', zaman: ts, tur: 'gorev', gorev: 'sg1', veri: {durum: 'running', guncelleme: ts + 1}}]);
    ok('etkin iş: eski özet bitmiş görevi geri açmaz', (await ayr()).etkin_is === 0);

    // gorev ve adim eş-güçlüdür: tekilleştirme satırı yazılmaz; ikinci gönderim yine "alındı" döner, sayı değişmez.
    const once = (await ayr()).tablo_sayilari.olaylar;
    const adimlar = Array.from({length: 5}, (_, i) => ({id: `s-a${i}`, zaman: ts, tur: 'adim', gorev: 'sg1', veri: {n: i + 1, kaynak: 'model'}}));
    await yolla(adimlar);
    r = await cihaz(kS, '/api/cihaz/olaylar', {olaylar: adimlar});
    a = await ayr();
    ok('görev/adım olayı tekilleştirme satırı yazmaz, tekrarı zararsız', a.tablo_sayilari.olaylar === once && r.veri.alinan.length === 5 && a.tablo_sayilari.adim_en_cok === 5, JSON.stringify(a.tablo_sayilari));
    const kul = [{id: 's-k1', zaman: ts, tur: 'kullanim', gorev: 'sg1', veri: {adim: 1, model: 'ornek/model-a', giris: 10, cikis: 1}},
      {id: 's-t1', zaman: ts, tur: 'tetik', gorev: 'sg1', veri: {hukum: 'takildi', eylem: 'surdur', sira: 1, en_fazla: 2, sonuc: 'yapildi'}},
      {id: 's-d1', zaman: ts, tur: 'denetim', gorev: 'sg1', veri: {sonuc: 'bitti', iddia: 'completed', zaman: ts}}];
    await yolla(kul);
    await yolla(kul);
    a = await ayr();
    const gS = (await istek(`/api/ofisler/${S}/gorevler/sg1`)).veri.gorev;
    ok('kullanım/tetik/denetim satır yazar, tekrarında çift sayım yok',
      a.tablo_sayilari.olaylar === once + 3 && gS.belirtec.cagri === 1 && gS.belirtec.giris === 10 && a.tablo_sayilari.tetikler === 1 && a.tablo_sayilari.denetim_kaydi === 1,
      JSON.stringify([a.tablo_sayilari, gS.belirtec]));

    // Görev başına adım sınırı (300, eşik 330): adım yazılırken o görev için denetlenir.
    await yolla(Array.from({length: 345}, (_, i) => ({id: `s-b${i}`, zaman: ts, tur: 'adim', gorev: 'sg2', veri: {n: i + 1, kaynak: 'model'}})));
    a = await ayr();
    ok('görev başına adım sınırı korunur (≤ 330)', a.tablo_sayilari.adim_en_cok >= 300 && a.tablo_sayilari.adim_en_cok <= 330, String(a.tablo_sayilari.adim_en_cok));
    const sg2 = (await istek(`/api/ofisler/${S}/gorevler/sg2`)).veri;
    ok('budamada en yeni adımlar kalır', sg2.adimlar.some(x => x.n === 345) && !sg2.adimlar.some(x => x.n === 1), JSON.stringify(sg2.adimlar.slice(0, 2)));

    // Tekilleştirme satırı (2000, eşik 2200) ve adım başına belirteç (1000, eşik 1100): kullanım olayı ikisini de büyütür.
    await yolla(Array.from({length: 2300}, (_, i) => ({id: `s-u${i}`, zaman: ts, tur: 'kullanim', gorev: 'sg3', veri: {adim: i, model: 'ornek/model-a', giris: 1, cikis: 1}})));
    a = await ayr();
    ok('tekilleştirme satırı sınırı korunur (2000..2200)', a.tablo_sayilari.olaylar >= 2000 && a.tablo_sayilari.olaylar <= 2200, String(a.tablo_sayilari.olaylar));
    ok('adım başına belirteç sınırı korunur (1000..1100)', a.tablo_sayilari.belirtec_en_cok >= 1000 && a.tablo_sayilari.belirtec_en_cok <= 1100, String(a.tablo_sayilari.belirtec_en_cok));
    const sg3 = (await istek(`/api/ofisler/${S}/gorevler/sg3`)).veri.gorev;
    ok('budama görev toplamına dokunmaz', sg3.belirtec.cagri === 2300 && sg3.belirtec.giris === 2300, JSON.stringify(sg3.belirtec));

    // Görev sınırı (500, eşik 550): tam budama saatte bir, ama 50 yeni görevde bir de beklemeden koşar.
    await yolla(Array.from({length: 600}, (_, i) => ({id: `s-y${i}`, zaman: ts, tur: 'gorev', gorev: `sy${i}`, veri: {durum: i < 590 ? 'completed' : 'running', guncelleme: ts + 10 + i}})));
    a = await ayr();
    ok('görev sınırı korunur (500..550)', a.tablo_sayilari.gorevler >= 500 && a.tablo_sayilari.gorevler <= 550, String(a.tablo_sayilari.gorevler));
    ok('görev budaması sonrası etkin iş doğru (10 süren)', a.etkin_is === 10 && (await listede())?.ozet?.etkin_is === 10, String(a.etkin_is));

    // Kalp: aynı durum yeniden yazılmaz ama son kalp ve liste özeti güncel kalır.
    const kalpGovde = {surum: '0.2.0', durum: {kapi: 'bagli', personel: 'calisiyor'}, sayilar: {acik_gorev: 1}};
    r = await cihaz(kS, '/api/cihaz/kalp', kalpGovde);
    r = await cihaz(kS, '/api/cihaz/kalp', kalpGovde);
    a = await ayr();
    ok('aynı içerikli kalp: durum, sayılar, sürüm korunur; liste çevrimiçi', r.durum === 200 && a.durum?.kapi === 'bagli' && a.sayilar?.acik_gorev === 1 && a.yazilim === '0.2.0' && Math.abs(a.son_kalp - simdi()) < 5 && Math.abs(((await listede())?.ozet?.son_kalp ?? 0) - simdi()) < 5);
  }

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

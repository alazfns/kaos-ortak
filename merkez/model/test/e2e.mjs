// Model geçidi uçtan uca testi. Çalışan bir geçide karşı koşar.
//   yerel:  npm run dev:model   (başka terminal)   →   node model/test/e2e.mjs
//   canlı:  MODEL_URL=https://kaos-model....workers.dev MODEL_SECRET=... MODEL_CANLI=1 node model/test/e2e.mjs
// Canlıda deneme sağlayıcısı yoktur: sağlayıcıya giden denetimler tek küçük gerçek çağrıyla yapılır.
import {createHash, createHmac, randomBytes} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {existsSync, readFileSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const dir = path.dirname(fileURLToPath(import.meta.url));
const TABAN = (process.env.MODEL_URL ?? 'http://127.0.0.1:8798').replace(/\/+$/, '');
const CANLI = process.env.MODEL_CANLI === '1';
const vars = path.join(dir, '..', '.dev.vars');
const SECRET = process.env.MODEL_SECRET ?? (existsSync(vars) ? /MODEL_SECRET=(\S+)/.exec(readFileSync(vars, 'utf8'))?.[1] : undefined);
if (!SECRET) { console.error('MODEL_SECRET yok (ortam değişkeni ya da model/.dev.vars)'); process.exit(2); }

const H = (sir, veri) => createHmac('sha256', sir).update(veri).digest('hex');
const sha = veri => createHash('sha256').update(veri).digest('hex');
const yeniOfis = () => 'test-' + randomBytes(8).toString('hex');
const belirtec = (ofis, nesil = 1, sir = SECRET) => `${ofis}.${nesil}.${H(sir, `model:${ofis}:${nesil}`)}`;
const yonetimBasligi = (imzalanan, {sir = SECRET, kayma = 0} = {}) => {
  const ts = Math.floor(Date.now() / 1000) + kayma;
  return `${ts}.${H(sir, `admin:${ts}.${sha(imzalanan)}`)}`;
};

let hata = 0, gecen = 0;
function denetle(ad, kosul, ayrinti = '') {
  if (kosul) { gecen++; console.log('OK   ' + ad); }
  else { hata++; console.log('HATA ' + ad + (ayrinti ? `  → ${ayrinti}` : '')); }
}

async function sohbet(tok, govde, basliklar = {}) {
  const r = await fetch(TABAN + '/v1/chat/completions', {
    method: 'POST', headers: {'Content-Type': 'application/json', ...(tok ? {Authorization: `Bearer ${tok}`} : {}), ...basliklar},
    body: typeof govde === 'string' ? govde : JSON.stringify(govde),
  });
  let j = null;
  try { j = await r.json(); } catch { /* gövdesiz */ }
  return {http: r.status, j, kod: j?.error?.code, h: r.headers};
}
const istek = (metin, ek = {}) => ({model: 'kaos-muhakeme', messages: [{role: 'system', content: 'Kısa cevap ver.'}, {role: 'user', content: metin}], max_tokens: 40, ...ek});

async function yonetimOfis(govde, secenek) {
  const ham = JSON.stringify(govde);
  const r = await fetch(TABAN + '/v1/yonetim/ofis', {method: 'POST', body: ham,
    headers: {'Content-Type': 'application/json', ...(secenek?.imzasiz ? {} : {'X-KAOS-Yonetim': yonetimBasligi(ham, secenek)})}});
  return {http: r.status, j: r.status === 200 ? await r.json() : null};
}
async function kullanim(ofis, secenek) {
  const yol = `/v1/yonetim/kullanim?ofis=${ofis}&gun=`;
  const r = await fetch(TABAN + yol, {headers: secenek?.imzasiz ? {} : {'X-KAOS-Yonetim': yonetimBasligi(yol, secenek)}});
  return {http: r.status, j: r.status === 200 ? await r.json() : null};
}

const A = yeniOfis();
console.log(`# model geçidi: ${TABAN} (${CANLI ? 'canlı' : 'yerel, deneme sağlayıcısı'}) ofis=${A}`);

// 1. Kimlik
denetle('1 belirteçsiz istek 401 kimlik', (await sohbet(null, istek('a'))).kod === 'kimlik');
denetle('1 yanlış sırla üretilmiş belirteç 401', (await sohbet(belirtec(A, 1, 'x'.repeat(40)), istek('a'))).http === 401);
denetle('1 nesil 0 belirteci 401', (await sohbet(belirtec(A, 0), istek('a'))).http === 401);
denetle('1 başka ofisin anahtarıyla 401', (await sohbet(`${A}.1.${belirtec(yeniOfis()).split('.')[2]}`, istek('a'))).http === 401);

// 2. İstek doğrulama (sağlayıcıya gitmeden)
denetle('2 JSON olmayan gövde 400', (await sohbet(belirtec(A), '{bozuk')).kod === 'istek');
denetle('2 messages yok 400', (await sohbet(belirtec(A), {model: 'kaos-muhakeme'})).kod === 'istek');
denetle('2 stream istenirse 400', (await sohbet(belirtec(A), istek('a', {stream: true}))).kod === 'istek');
denetle('2 bilinmeyen takma ad 400', (await sohbet(belirtec(A), istek('a', {model: 'kaos-olmayan'}))).kod === 'istek');
denetle('2 sağlayıcı model adıyla doğrudan istek 400', (await sohbet(belirtec(A), istek('a', {model: '@cf/meta/llama-3.3-70b-instruct-fp8-fast'}))).http === 400);

// 3. Başarılı çağrı
const r3 = await sohbet(belirtec(A), istek('Tek kelimeyle selam ver.'), {'X-KAOS-Gorev': 'T-7', 'X-KAOS-Adim': '3', 'X-KAOS-Istek': 'i-1'});
const m3 = r3.j?.choices?.[0]?.message;
denetle('3 geçerli istek 200 ve OpenAI biçimi', r3.http === 200 && r3.j?.object === 'chat.completion' && typeof (m3?.content ?? '') === 'string', JSON.stringify(r3.j)?.slice(0, 300));
denetle('3 cevap gerçek modeli söyler (saglayici/model)', /^[a-z-]+\/.+/.test(r3.j?.model ?? ''), r3.j?.model);
denetle('3 kullanım sayıları var', r3.j?.usage?.prompt_tokens > 0 && r3.j?.usage?.completion_tokens > 0, JSON.stringify(r3.j?.usage));
denetle('3 tavan yokken kalan başlığı yok', !r3.h.has('X-KAOS-Kalan'));

const arac = {type: 'function', function: {name: 'belge_ara', description: 'Belge numarasına göre programda kayıt arar.',
  parameters: {type: 'object', properties: {belge_no: {type: 'string'}}, required: ['belge_no']}}};
if (!CANLI) {
  const r = await sohbet(belirtec(A), istek('ABC2026000000123 numaralı belge kayıtlı mı?', {tools: [arac]}));
  const tc = r.j?.choices?.[0]?.message?.tool_calls?.[0];
  denetle('3 araç çağrısı OpenAI biçiminde döner', r.http === 200 && tc?.type === 'function' && tc.function?.name === 'belge_ara'
    && typeof tc.function.arguments === 'string' && typeof JSON.parse(tc.function.arguments) === 'object' && r.j.choices[0].finish_reason === 'tool_calls', JSON.stringify(r.j)?.slice(0, 300));

  // 4. Sağlayıcı hataları
  const r503 = await sohbet(belirtec(A), istek('[hata-503]'));
  denetle('4 sağlayıcı kapalıysa 503 saglayici + Retry-After', r503.http === 503 && r503.kod === 'saglayici' && r503.h.has('Retry-After'));
  const r429 = await sohbet(belirtec(A), istek('[hata-429]'));
  denetle('4 sağlayıcı kotası 429 saglayici_kota', r429.http === 429 && r429.kod === 'saglayici_kota');
  denetle('4 Workers AI bağı yokken sessizce başka modele geçilmez (503)', (await sohbet(belirtec(A), istek('a', {model: 'kaos-ai'}))).kod === 'saglayici');
  const rb = await sohbet(belirtec(A), istek('[kullanim-yok]'));
  denetle('4 kullanım bildirmeyen sağlayıcıda usage uydurulmaz', rb.http === 200 && rb.j.usage === undefined);
}

// 5. Yönetim imzası
denetle('5 imzasız yönetim isteği 404', (await yonetimOfis({ofis: A, askida: true}, {imzasiz: true})).http === 404);
denetle('5 yanlış sırla imza 404', (await yonetimOfis({ofis: A, askida: true}, {sir: 'y'.repeat(40)})).http === 404);
denetle('5 eski zamanlı imza 404', (await yonetimOfis({ofis: A, askida: true}, {kayma: -600})).http === 404);
denetle('5 imzasız kullanım sorgusu 404', (await kullanim(A, {imzasiz: true})).http === 404);
denetle('5 reddedilen yönetim isteği ofisi etkilemedi', (await sohbet(belirtec(A), istek('a', {model: 'kaos-olmayan'}))).http === 400);

// 6. Sayaç
const k6 = await kullanim(A);
const satir = k6.j?.gunluk?.find(s => s.takma === 'kaos-muhakeme');
if (CANLI) {
  denetle('6 sayaç: 1 başarılı çağrı', k6.http === 200 && satir?.cagri === 1 && satir.giris > 0 && satir.cikis > 0, JSON.stringify(k6.j?.gunluk));
} else {
  denetle('6 sayaç: 3 başarılı, 2 hatalı, 1 bilinmeyen kullanım', k6.http === 200 && satir?.cagri === 3 && satir.hata === 2 && satir.bilinmeyen === 1 && satir.giris > 0,
    JSON.stringify(k6.j?.gunluk));
  denetle('6 sayaç gerçek modeli yazar', satir?.model === 'sahte/yanki');
}
denetle('6 sayaçta içerik alanı yok', k6.j && !JSON.stringify(k6.j).includes('selam'));

// 7. Günlük tavan
const t7 = await yonetimOfis({ofis: A, gunluk_tavan: 1});
denetle('7 tavan ayarı yazılır', t7.http === 200 && t7.j.gunluk_tavan === 1);
const r7 = await sohbet(belirtec(A), istek('a'));
denetle('7 tavan dolunca 429 gunluk_tavan + Retry-After', r7.http === 429 && r7.kod === 'gunluk_tavan' && Number(r7.h.get('Retry-After')) > 0);
await yonetimOfis({ofis: A, gunluk_tavan: 10_000_000});
const r7b = await sohbet(belirtec(A), istek('a', {model: 'kaos-olmayan'}));
denetle('7 tavan yükselince istek yeniden kabul edilir', r7b.http === 400);

// 7b. Aylık tavan (ofis ayarı)
{
  const B = yeniOfis(), tok = belirtec(B);
  const ilk = await sohbet(tok, istek('aylık tavan öncesi'));
  denetle('7b tavan yokken çağrı geçer', ilk.http === 200);
  const t = await yonetimOfis({ofis: B, aylik_tavan: 1});
  denetle('7b aylık tavan ayarı yazılır', t.http === 200 && t.j.aylik_tavan === 1);
  const r = await sohbet(tok, istek('a'));
  denetle('7b aylık tavan dolunca 429 aylik_tavan + Retry-After', r.http === 429 && r.kod === 'aylik_tavan' && Number(r.h.get('Retry-After')) > 0, `${r.http}/${r.kod}`);
  denetle('7b gövdede açık "hata" alanı', r.j?.hata === 'aylik_tavan');
  const k = await kullanim(B);
  denetle('7b kullanım özeti ay toplamını ve etkin tavanı verir', k.j?.ay_toplam > 1 && k.j?.aylik_tavan_etkin === 1 && k.j?.ayar?.aylik_tavan === 1, JSON.stringify(k.j)?.slice(0, 200));
  denetle('7b aylık tavan başka ofisi etkilemez', (await sohbet(belirtec(yeniOfis()), istek('a', {model: 'kaos-olmayan'}))).http === 400);
  await yonetimOfis({ofis: B, aylik_tavan: 10_000_000});
  const ust = await sohbet(tok, istek('a'));
  denetle('7b tavan yükselince çağrı geçer, kalan başlığı var', ust.http === 200 && Number(ust.h.get('X-KAOS-Kalan')) > 0, `${ust.http}/${ust.kod}`);
  await yonetimOfis({ofis: B, aylik_tavan: 0});
  const sifir = await sohbet(tok, istek('a'));
  denetle('7b tavan 0 = tavan yok', sifir.http === 200 && !sifir.h.has('X-KAOS-Kalan'));
  if (process.env.AYLIK_VAR_TEST === '1') {
    // Sunucu AYLIK_TAVAN=1 (tek sayı) ile başlatıldı: ofis ayarı yokken varsayılan geçerli olmalı.
    const C = yeniOfis(), tc = belirtec(C);
    const c1 = await sohbet(tc, istek('ilk')), c2 = await sohbet(tc, istek('ikinci'));
    denetle('7b AYLIK_TAVAN değişkeni varsayılan olarak uygulanır', c1.http === 200 && c2.http === 429 && c2.kod === 'aylik_tavan', `${c1.http}/${c2.http}/${c2.kod}`);
    await yonetimOfis({ofis: C, aylik_tavan: 0});
    denetle('7b ofis ayarı 0 değişken varsayılanını kaldırır', (await sohbet(tc, istek('üçüncü'))).http === 200);
  }
}

// 8. Askı
await yonetimOfis({ofis: A, askida: true});
const r8 = await sohbet(belirtec(A), istek('a'));
denetle('8 askıdaki ofis 503 askida', r8.http === 503 && r8.kod === 'askida');
const m8 = await fetch(TABAN + '/v1/models', {headers: {Authorization: `Bearer ${belirtec(A)}`}}).then(r => r.json());
denetle('8 /v1/models askıyı ve takma adları gösterir', m8.durum === 'askida' && m8.data.some(d => d.id === 'kaos-muhakeme'));
await yonetimOfis({ofis: A, askida: false});
denetle('8 askı kalkınca istek kabul edilir', (await sohbet(belirtec(A), istek('a', {model: 'kaos-olmayan'}))).http === 400);

// 9. Nesil (iptal)
const n9 = await yonetimOfis({ofis: A, nesil_min: 2});
denetle('9 nesil_min yükselir', n9.j?.nesil_min === 2);
const r9 = await sohbet(belirtec(A, 1), istek('a'));
denetle('9 eski nesil 403 iptal', r9.http === 403 && r9.kod === 'iptal');
denetle('9 yeni nesil kabul edilir', (await sohbet(belirtec(A, 2), istek('a', {model: 'kaos-olmayan'}))).http === 400);
const n9b = await yonetimOfis({ofis: A, nesil_min: 1});
denetle('9 nesil geri alınamaz', n9b.j?.nesil_min === 2 && (await sohbet(belirtec(A, 1), istek('a'))).http === 403);
denetle('9 iptal başka ofisi etkilemez', (await sohbet(belirtec(yeniOfis(), 1), istek('a', {model: 'kaos-olmayan'}))).http === 400);

// 10. Ofise özel takma ad
if (!CANLI) {
  await yonetimOfis({ofis: A, profiller: {'kaos-ozel': {saglayici: 'sahte', model: 'ozel'}}});
  const r10 = await sohbet(belirtec(A, 2), istek('a', {model: 'kaos-ozel'}));
  denetle('10 ofise özel takma ad çalışır', r10.http === 200 && r10.j.model === 'sahte/ozel');
  denetle('10 özel takma ad başka ofiste yok', (await sohbet(belirtec(yeniOfis()), istek('a', {model: 'kaos-ozel'}))).http === 400);
}

// 11. Deneme ucu
{
  const ham = JSON.stringify({takma: 'kaos-muhakeme'});
  const r = await fetch(TABAN + '/v1/yonetim/dene', {method: 'POST', body: ham, headers: {'X-KAOS-Yonetim': yonetimBasligi(ham)}});
  const j = await r.json();
  denetle('11 deneme ucu modeli araç çağrısıyla dener', r.status === 200 && j.tamam === true && j.arac_cagirdi === true, JSON.stringify(j).slice(0, 400));
  const r2 = await fetch(TABAN + '/v1/yonetim/dene', {method: 'POST', body: ham});
  denetle('11 imzasız deneme 404', r2.status === 404);
}

// 12. Dakikalık hız sınırı (sağlayıcıya gitmeyen isteklerle)
{
  const B = yeniOfis();
  const tok = belirtec(B);
  const sonuc = [];
  for (let i = 0; i < 6; i++) sonuc.push(...await Promise.all(Array.from({length: 10}, () => sohbet(tok, istek('a', {model: 'kaos-olmayan'})))));
  const son = await sohbet(tok, istek('a', {model: 'kaos-olmayan'}));
  denetle('12 dakikada 60 istek geçer, 61. 429 hiz', sonuc.every(x => x.http === 400) && son.http === 429 && son.kod === 'hiz' && son.h.has('Retry-After'),
    `${sonuc.filter(x => x.http === 400).length} kabul, son=${son.http}/${son.kod}`);
  denetle('12 hız sınırı ofis başınadır', (await sohbet(belirtec(A, 2), istek('a', {model: 'kaos-olmayan'}))).http === 400);
}

// 13. Bilinmeyen yollar
denetle('13 bilinmeyen yol gövdesiz 404', await fetch(TABAN + '/').then(async r => r.status === 404 && (await r.text()) === ''));
denetle('13 yanlış yöntem 404', (await fetch(TABAN + '/v1/chat/completions')).status === 404);

// 14. Çekirdeğin kendi sürücüsü
if (!CANLI) {
  const [C, D, E, F] = [yeniOfis(), yeniOfis(), yeniOfis(), yeniOfis()];
  await yonetimOfis({ofis: C, nesil_min: 5});
  await yonetimOfis({ofis: D, askida: true});
  await sohbet(belirtec(E), istek('doldur'));
  await yonetimOfis({ofis: E, gunluk_tavan: 1});
  await sohbet(belirtec(F), istek('doldur'));
  await yonetimOfis({ofis: F, aylik_tavan: 1});
  const p = spawnSync('python', [path.join(dir, 'cekirdek_surucu.py'), TABAN, belirtec(yeniOfis()), belirtec(C, 1), belirtec(D), belirtec(E), belirtec(F)],
    {encoding: 'utf8', env: {...process.env, PYTHONIOENCODING: 'utf-8'}});
  for (const s of (p.stdout ?? '').split(/\r?\n/).filter(Boolean)) { if (s.startsWith('OK')) gecen++; else hata++; console.log(s); }
  if (p.status !== 0 && !(p.stdout ?? '').includes('HATA')) { hata++; console.log('HATA çekirdek sürücüsü betiği çalışmadı  → ' + (p.stderr ?? '').slice(-400)); }
}

console.log(hata ? `SONUÇ: ${hata} hata, ${gecen} geçti` : `SONUÇ: hepsi geçti (${gecen})`);
process.exit(hata ? 1 : 0);

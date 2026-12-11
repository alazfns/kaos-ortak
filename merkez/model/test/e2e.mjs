// Model geçidi uçtan uca testi. Çalışan bir geçide karşı koşar.
//   yerel:  npm run dev:model   (başka terminal)   →   node model/test/e2e.mjs
//   canlı:  MODEL_URL=https://kaos-model....workers.dev MODEL_SECRET=... MODEL_CANLI=1 node model/test/e2e.mjs
// Canlıda deneme sağlayıcısı yoktur: sağlayıcıya giden denetimler tek küçük gerçek çağrıyla yapılır.
import {createHash, createHmac, randomBytes} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {existsSync, readFileSync} from 'node:fs';
import {createServer} from 'node:http';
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

// 15. Anthropic sağlayıcısı (yerel sahte Messages API ucu; gerçek API'ye çağrı yok)
if (!CANLI) {
  const SAHTE_PORT = Number(process.env.SAHTE_ANTHROPIC_PORT ?? 8799);
  const gelen = [];
  const sunucu = createServer((q, s) => {
    let ham = '';
    q.on('data', p => { ham += p; });
    q.on('end', () => {
      const yaz = (kod, g) => { s.writeHead(kod, {'Content-Type': 'application/json'}); s.end(JSON.stringify(g)); };
      let g = {};
      try { g = JSON.parse(ham); } catch { /* boş */ }
      gelen.push({yol: q.url, basliklar: q.headers, govde: g});
      if (q.method !== 'POST' || q.url !== '/v1/messages') return yaz(404, {type: 'error', error: {type: 'not_found_error'}});
      if (q.headers['x-api-key'] !== 'yerel-deneme-anahtari') return yaz(401, {type: 'error', error: {type: 'authentication_error'}});
      const son = JSON.stringify(g.messages?.at(-1)?.content ?? '');
      for (const [isaret, kod] of [['[a-429]', 429], ['[a-500]', 500], ['[a-529]', 529], ['[a-400]', 400]]) {
        if (son.includes(isaret)) return yaz(kod, {type: 'error', error: {type: 'x', message: 'gizli hesap ayrıntısı'}});
      }
      const usage = {input_tokens: 21, output_tokens: 9, cache_read_input_tokens: 4, cache_creation_input_tokens: 2};
      const dusunce = {type: 'thinking', thinking: '', signature: 'sahte-imza'};
      if (son.includes('[a-ret]')) return yaz(200, {type: 'message', role: 'assistant', model: g.model, content: [], stop_reason: 'refusal',
        stop_details: {type: 'refusal', category: 'cyber'}, usage});
      if (Array.isArray(g.tools) && g.tools.length && !son.includes('tool_result')) {
        return yaz(200, {type: 'message', role: 'assistant', model: g.model, stop_reason: 'tool_use', usage,
          content: [dusunce, {type: 'text', text: 'Bakıyorum.'}, {type: 'tool_use', id: 'toolu_01Sahte', name: g.tools[0].name, input: {belge_no: 'ABC2026000000123', adet: 3}}]});
      }
      return yaz(200, {type: 'message', role: 'assistant', model: g.model, stop_reason: 'end_turn', usage, content: [dusunce, {type: 'text', text: 'Merhaba.'}]});
    });
  });
  await new Promise((ok, red) => { sunucu.once('error', red); sunucu.listen(SAHTE_PORT, '127.0.0.1', ok); });
  try {
    const O = yeniOfis(), tok = belirtec(O);
    const opus = {saglayici: 'anthropic', model: 'claude-opus-5-5', en_az_cikti: 4096, en_fazla_cikti: 16000, caba: 'medium'};
    const y = await yonetimOfis({ofis: O, profiller: {'kaos-muhakeme': opus, 'kaos-siniflandirma': {...opus, caba: 'low'}}, aylik_tavan: 3_000_000});
    denetle('15 ofis profili ve aylık tavan tek çağrıyla yazılır', y.http === 200 && y.j.profiller?.['kaos-muhakeme']?.model === 'claude-opus-5-5' && y.j.aylik_tavan === 3_000_000);

    // düz metin
    gelen.length = 0;
    const r1 = await sohbet(tok, istek('Selam ver.', {temperature: 0.2}));
    const g1 = gelen.at(-1);
    denetle('15 düz metin cevabı OpenAI biçiminde, thinking bloğu sızmaz', r1.http === 200 && r1.j?.choices?.[0]?.message?.content === 'Merhaba.'
      && r1.j.choices[0].finish_reason === 'stop' && !JSON.stringify(r1.j).includes('sahte-imza'), JSON.stringify(r1.j)?.slice(0, 300));
    denetle('15 cevap gerçek modeli söyler', r1.j?.model === 'anthropic/claude-opus-5-5', r1.j?.model);
    denetle('15 istek Messages API biçiminde: x-api-key, anthropic-version, system yukarıda',
      g1?.yol === '/v1/messages' && g1.basliklar['x-api-key'] === 'yerel-deneme-anahtari' && /^\d{4}-\d{2}-\d{2}$/.test(g1.basliklar['anthropic-version'] ?? '')
      && !g1.basliklar.authorization && g1.govde.system === 'Kısa cevap ver.' && g1.govde.messages?.length === 1 && g1.govde.messages[0].role === 'user',
      JSON.stringify(g1?.govde)?.slice(0, 300));
    denetle('15 temperature/thinking/tool_choice gönderilmez, model profilden', g1 && !('temperature' in g1.govde) && !('thinking' in g1.govde)
      && !('tool_choice' in g1.govde) && g1.govde.model === 'claude-opus-5-5');
    denetle('15 max_tokens tabanı (en_az_cikti) ve çaba uygulanır', g1?.govde.max_tokens === 4096 && g1.govde.output_config?.effort === 'medium', JSON.stringify(g1?.govde));
    denetle('15 kullanım: giriş = girdi + önbellek okuma + yazma, çıkış düşünme dahil', r1.j?.usage?.prompt_tokens === 27 && r1.j.usage.completion_tokens === 9
      && r1.j.usage.prompt_tokens_details?.cached_tokens === 4 && r1.j.usage.prompt_tokens_details?.cache_creation_input_tokens === 2, JSON.stringify(r1.j?.usage));
    denetle('15 aylık tavanla kalan başlığı döner', Number(r1.h.get('X-KAOS-Kalan')) > 0 && Number(r1.h.get('X-KAOS-Kalan')) < 3_000_000);

    // araç çağrısı
    gelen.length = 0;
    const r2 = await sohbet(tok, istek('ABC2026000000123 kayıtlı mı?', {tools: [arac], max_tokens: 99_999}));
    const g2 = gelen.at(-1), tc = r2.j?.choices?.[0]?.message?.tool_calls?.[0];
    denetle('15 araç tanımı input_schema olarak çevrilir', g2?.govde.tools?.[0]?.name === 'belge_ara' && g2.govde.tools[0].input_schema?.required?.[0] === 'belge_no' && !g2.govde.tools[0].function);
    denetle('15 max_tokens profil tavanını aşamaz', g2?.govde.max_tokens === 16000, String(g2?.govde.max_tokens));
    denetle('15 tool_use → OpenAI tool_calls (kimlik korunur, girdi JSON metni)', r2.http === 200 && tc?.type === 'function' && tc.id === 'toolu_01Sahte'
      && tc.function?.name === 'belge_ara' && JSON.parse(tc.function.arguments).adet === 3 && r2.j.choices[0].finish_reason === 'tool_calls'
      && r2.j.choices[0].message.content === 'Bakıyorum.', JSON.stringify(r2.j)?.slice(0, 400));

    // araç sonucu turu (geçidin kendisi taşır; çekirdek bugün tek atımlık)
    gelen.length = 0;
    const r3 = await sohbet(tok, {model: 'kaos-muhakeme', max_tokens: 100, tools: [arac], messages: [
      {role: 'system', content: 'S1'}, {role: 'user', content: 'soru'},
      {role: 'assistant', content: null, tool_calls: [{id: 'toolu_01Sahte', type: 'function', function: {name: 'belge_ara', arguments: '{"belge_no":"X"}'}},
                                                      {id: 'toolu_02Sahte', type: 'function', function: {name: 'belge_ara', arguments: '{"belge_no":"Y"}'}}]},
      {role: 'tool', tool_call_id: 'toolu_01Sahte', content: 'kayıtlı'}, {role: 'tool', tool_call_id: 'toolu_02Sahte', content: 'yok'},
      {role: 'system', content: 'S2'}]});
    const m3 = gelen.at(-1)?.govde.messages ?? [];
    denetle('15 assistant tool_calls → tool_use, tool → tek user mesajında tool_result, system birleşir', r3.http === 200
      && m3.length === 3 && m3[1].role === 'assistant' && m3[1].content.map(b => b.type).join() === 'tool_use,tool_use' && m3[1].content[0].input.belge_no === 'X'
      && m3[2].role === 'user' && m3[2].content.length === 2 && m3[2].content[1].tool_use_id === 'toolu_02Sahte' && gelen.at(-1).govde.system === 'S1\nS2',
      JSON.stringify(gelen.at(-1)?.govde)?.slice(0, 500));

    // hata sınıfları
    const e429 = await sohbet(tok, istek('[a-429]'));
    denetle('15 sağlayıcı 429 → 429 saglayici_kota + Retry-After', e429.http === 429 && e429.kod === 'saglayici_kota' && e429.h.has('Retry-After'));
    const e500 = await sohbet(tok, istek('[a-500]')), e529 = await sohbet(tok, istek('[a-529]'));
    denetle('15 sağlayıcı 500/529 → 503 saglayici + Retry-After', e500.http === 503 && e500.kod === 'saglayici' && e529.http === 503 && e529.kod === 'saglayici' && e529.h.has('Retry-After'));
    denetle('15 sağlayıcının hata gövdesi ofise aktarılmaz', !JSON.stringify([e429.j, e500.j, e529.j]).includes('gizli'));
    const e400 = await sohbet(tok, istek('[a-400]'));
    denetle('15 sağlayıcı 400 → 400 istek', e400.http === 400 && e400.kod === 'istek');
    const ret = await sohbet(tok, istek('[a-ret]'));
    denetle('15 model reddi (refusal) → 400 icerik', ret.http === 400 && ret.kod === 'icerik', JSON.stringify(ret.j));

    // anahtar yok
    const P = yeniOfis();
    await yonetimOfis({ofis: P, profiller: {'kaos-muhakeme': {saglayici: 'anthropic-anahtarsiz', model: 'claude-opus-5-5'}}});
    const ay = await sohbet(belirtec(P), istek('a'));
    denetle('15 anahtar yoksa çökmez: 503 yapilandirma "model yapılandırılmamış" + Retry-After', ay.http === 503 && ay.kod === 'yapilandirma'
      && /yapılandırılmamış/.test(ay.j?.error?.message ?? '') && ay.h.has('Retry-After'), JSON.stringify(ay.j));
    const T = yeniOfis();
    await yonetimOfis({ofis: T, profiller: {'kaos-muhakeme': {saglayici: 'tanimsiz-saglayici', model: 'x'}}});
    denetle('15 tanımsız sağlayıcı da 503 yapilandirma', (await sohbet(belirtec(T), istek('a'))).kod === 'yapilandirma');

    // sayaç
    const k = await kullanim(O);
    const sa = k.j?.gunluk?.find(s => s.takma === 'kaos-muhakeme');
    denetle('15 sayaç: 3 başarılı, 5 hatalı; ret dahil faturalanan belirteç sayılır', sa?.model === 'anthropic/claude-opus-5-5' && sa.cagri === 3 && sa.hata === 5
      && sa.giris === 27 * 4 && sa.cikis === 9 * 4 && sa.bilinmeyen === 0, JSON.stringify(k.j?.gunluk));

    // başka ofis değişmedi
    const baska = await sohbet(belirtec(yeniOfis()), istek('a'));
    denetle('15 başka ofisin eşlemesi değişmez (sahte/yanki)', baska.http === 200 && baska.j?.model === 'sahte/yanki', baska.j?.model);
    const eskiA = await sohbet(belirtec(A, 2), istek('a'));
    denetle('15 önceki ofis (A) eşlemesi değişmez', eskiA.http === 200 && eskiA.j?.model === 'sahte/yanki', eskiA.j?.model);

    // deneme ucu ofis profiliyle
    const ham = JSON.stringify({takma: 'kaos-muhakeme', ofis: O});
    const d = await fetch(TABAN + '/v1/yonetim/dene', {method: 'POST', body: ham, headers: {'X-KAOS-Yonetim': yonetimBasligi(ham)}}).then(r => r.json());
    denetle('15 deneme ucu ofisin eşlemesini (Opus) araç çağrısıyla dener', d.tamam === true && d.model === 'anthropic/claude-opus-5-5' && d.arac_cagirdi === true, JSON.stringify(d).slice(0, 300));
    const hamP = JSON.stringify({takma: 'kaos-muhakeme', ofis: P});
    const dP = await fetch(TABAN + '/v1/yonetim/dene', {method: 'POST', body: hamP, headers: {'X-KAOS-Yonetim': yonetimBasligi(hamP)}}).then(r => r.json());
    denetle('15 deneme ucu anahtar yokluğunu açıkça söyler', dP.tamam === false && dP.kod === 'yapilandirma', JSON.stringify(dP));
  } finally {
    await new Promise(ok => sunucu.close(ok));
  }
}

console.log(hata ? `SONUÇ: ${hata} hata, ${gecen} geçti` : `SONUÇ: hepsi geçti (${gecen})`);
process.exit(hata ? 1 : 0);

// Uçtan uca test: wrangler dev (yerel Gate) + gerçek Python ofis istemcisi + Node sahip sekmesi.
// Önce: npx wrangler dev --port 8799 --ip 127.0.0.1   (ayrı pencerede)
// Sonra: node test/e2e.mjs   (merkez/gate klasöründen)
import {spawn} from 'node:child_process';
import {createHash, createHmac, randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';

const BASE = process.env.GATE_URL ?? 'ws://127.0.0.1:8799';
const SECRET = process.env.GATE_SECRET ?? readFileSync(new URL('../.dev.vars', import.meta.url), 'utf8').match(/GATE_SECRET=(.+)/)[1].trim();
const HTTP = BASE.replace(/^ws/, 'http');
const OFFICE = 'ofis-test-' + Date.now();
const hmac = (k, d) => createHmac('sha256', k).update(d).digest('hex');
const officeKey = hmac(SECRET, `office:${OFFICE}`);
const ticket = (office = OFFICE, exp = Math.floor(Date.now() / 1000) + 600) => `${office}.${exp}.${hmac(SECRET, `owner:${office}.${exp}`)}`;

let fail = 0;
const ok = (name, cond, extra = '') => { console.log(`${cond ? 'OK  ' : 'HATA'} ${name} ${extra}`); if (!cond) fail++; };
const sleep = ms => new Promise(r => setTimeout(r, ms));

function owner(t = ticket()) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(`${BASE}/v1/owner?t=${t}`);
    const events = [];
    ws.onmessage = e => events.push({...JSON.parse(e.data), _rx: performance.now()});
    ws.onopen = () => resolve({ws, events, send: (id, text) => ws.send(JSON.stringify({t: 'send', id, text}))});
    ws.onerror = () => reject(new Error('owner bağlanamadı'));
  });
}
async function waitFor(events, pred, ms = 8000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { const e = events.find(pred); if (e) return e; await sleep(5); }
  return null;
}

// Ofis istemcisi: gerçek gate_client.py; işleyici metni ters çevirip cevaplar, her çağrıyı stdout'a yazar.
function startOffice(key = officeKey, gen = 0) {
  const code = `
import sys, time, threading; sys.path.insert(0, '../../ofis')
from kaos_ofis.kapi_istemci import KapiIstemci
yavas = threading.Event()
def h(mid, text):
    print('RUN', mid, flush=True)
    if text == 'yavas':
        yavas.wait(20)
    return {'cevap': 'cevap:' + text[::-1], 'sonuc': 'answered'}
def k(kid, ad, gorev):
    print('CMD', kid, ad, gorev, flush=True)
    if ad == 'ofis_devam':
        yavas.set()
    return (ad != 'reddet', 'tamam:' + ad)
g = KapiIstemci(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), h, k, log=lambda s: print('LOG', s, flush=True))
g.baslat()
for satir in sys.stdin:
    satir = satir.strip()
    if satir.startswith('EVT '):
        print('EVT_OK' if g.olay('adim', {'n': int(satir[4:])}) else 'EVT_YOK', flush=True)
    elif satir.startswith('SAY '):
        g.soyle(satir[4:40], 'sonuc', 'g123', 'is bitti')
`;
  const p = spawn('python', ['-X', 'utf8', '-c', code, BASE, OFFICE, key, String(gen)], {cwd: new URL('..', import.meta.url)});
  p.lines = [];
  let buf = '';
  p.stdout.on('data', d => { buf += d.toString(); const parts = buf.split(/\r?\n/); buf = parts.pop(); p.lines.push(...parts.filter(Boolean)); });
  p.stderr.on('data', d => p.lines.push('ERR ' + d.toString()));
  return p;
}

// 1) Yanlış kapılar: hepsi aynı 404'ü vermeli (kapı yapısını ele vermez)
for (const [name, url] of [
  ['bilinmeyen yol', `${HTTP}/`],
  ['websocketsiz owner', `${HTTP}/v1/owner?t=${ticket()}`],
]) { const r = await fetch(url); ok(`${name} -> 404`, r.status === 404, `(${r.status})`); }
const badTicket = await new Promise(res => { const ws = new WebSocket(`${BASE}/v1/owner?t=${OFFICE}.9999999999.${'0'.repeat(64)}`); ws.onopen = () => res('acildi'); ws.onerror = () => res('red'); });
ok('sahte bilet reddedilir', badTicket === 'red');
const expired = await new Promise(res => { const ws = new WebSocket(`${BASE}/v1/owner?t=${ticket(OFFICE, 1000)}`); ws.onopen = () => res('acildi'); ws.onerror = () => res('red'); });
ok('süresi geçmiş bilet reddedilir', expired === 'red');

// 2) Ofis kapalıyken mesaj: sırada bekler
const o = await owner();
const hello = await waitFor(o.events, e => e.t === 'hello');
ok('sahip bağlandı, ofis çevrimdışı', hello && hello.online === false);
const offlineId = randomUUID();
o.send(offlineId, 'kapalıyken');
ok('ofis kapalıyken: queued', !!await waitFor(o.events, e => e.id === offlineId && e.state === 'queued'));

// 3) Ofis bağlanınca bekleyen mesaj anında düşer ve cevaplanır
const office = startOffice();
ok('ofis bağlandı (presence)', !!await waitFor(o.events, e => e.t === 'presence' && e.online === true, 15000));
const r0 = await waitFor(o.events, e => e.t === 'reply' && e.id === offlineId);
ok('bekleyen mesaj bağlanınca teslim + cevap', r0?.text === 'cevap:' + 'kapalıyken'.split('').reverse().join(''), r0?.text ?? '');

// 4) Hız: ofis açıkken gönder -> ulaştı (ack) süresi
const lat = [];
for (let i = 0; i < 20; i++) {
  const id = randomUUID(); const t0 = performance.now();
  o.send(id, 'hız testi ' + i);
  const rec = await waitFor(o.events, e => e.id === id && e.state === 'received');
  const rep = await waitFor(o.events, e => e.id === id && e.t === 'reply');
  if (rec && rep) lat.push([rec._rx - t0, rep._rx - t0]);
}
lat.sort((a, b) => a[0] - b[0]);
const med = lat[Math.floor(lat.length / 2)];
ok('20/20 mesaj ulaştı ve cevaplandı', lat.length === 20, `ulaşma ortanca ${med?.[0].toFixed(1)} ms, en kötü ${lat.at(-1)?.[0].toFixed(1)} ms; cevap ortanca ${med?.[1].toFixed(1)} ms`);

// 5) Aynı kimlik iki kez: işleyici bir kez çalışır
const dupId = randomUUID();
o.send(dupId, 'iki kez'); await waitFor(o.events, e => e.id === dupId && e.t === 'reply');
o.send(dupId, 'iki kez');
ok('tekrar kimlik: duplicate', !!await waitFor(o.events, e => e.id === dupId && e.state === 'duplicate'));
await sleep(300);
ok('işleyici bir kez çalıştı', office.lines.filter(l => l === `RUN ${dupId}`).length === 1);

// 6) İkinci sahip sekmesi aynı olayları görür
const o2 = await owner();
const id2 = randomUUID(); o.send(id2, 'iki sekme');
ok('ikinci sekme cevabı da aldı', !!await waitFor(o2.events, e => e.id === id2 && e.t === 'reply'));

// 7) Ofis kopar -> çevrimdışı görünür; tekrar bağlanınca kaldığı yerden
office.kill();
ok('ofis kopunca presence=false', !!await waitFor(o.events, e => e.t === 'presence' && e.online === false, 15000));
const id3 = randomUUID(); o.send(id3, 'kopukken');
ok('kopukken: queued', !!await waitFor(o.events, e => e.id === id3 && e.state === 'queued'));
const office2 = startOffice();
ok('yeniden bağlanınca teslim + cevap', !!await waitFor(o.events, e => e.id === id3 && e.t === 'reply', 15000));

// 8) Başka ofisin bileti bu ofise erişemez
const other = await owner(ticket('baska-ofis-0001'));
const oh = await waitFor(other.events, e => e.t === 'hello');
ok('başka ofisin odası ayrı (pending görünmez, çevrimdışı)', oh && oh.online === false && oh.pending.length === 0);

// ---- v2: komut, canlı olay, ofisin kendi mesajı, cihaz nesli, yönetim ucu ----
const cmd = (id, ad, gorev = null) => o.ws.send(JSON.stringify({t: 'cmd', id, ad, gorev}));

// 9) Komut: ofis açıkken anında uygulanır ve durumu döner
const c1 = randomUUID(); cmd(c1, 'ofis_durdur');
ok('komut: sent', !!await waitFor(o.events, e => e.t === 'cmd-status' && e.id === c1 && e.state === 'sent'));
const a1 = await waitFor(o.events, e => e.t === 'cmd-status' && e.id === c1 && e.state === 'applied');
ok('komut: applied + sonuç', a1?.sonuc === 'tamam:ofis_durdur', a1?.sonuc ?? '');
const c1b = randomUUID(); cmd(c1b, 'reddet');
ok('ofisin reddettiği komut: rejected', !!await waitFor(o.events, e => e.t === 'cmd-status' && e.id === c1b && e.state === 'rejected'));
cmd(c1, 'ofis_durdur');
ok('aynı komut kimliği: duplicate', !!await waitFor(o.events, e => e.t === 'cmd-status' && e.id === c1 && e.state === 'duplicate'));
await sleep(200);
ok('komut işleyici bir kez çalıştı', office2.lines.filter(l => l.startsWith(`CMD ${c1} `)).length === 1);
o.ws.send(JSON.stringify({t: 'cmd', id: randomUUID(), ad: 'KÖTÜ AD'}));
ok('bozuk komut adı reddedilir', !!await waitFor(o.events, e => e.t === 'error' && e.code === 'bad-command'));

// 10) Uzun iş sürerken komut beklemez: mesaj işleyicisi takılıyken komut uygulanır
const slow = randomUUID(); o.send(slow, 'yavas');
ok('uzun iş başladı', !!await waitFor(o.events, e => e.id === slow && e.state === 'received'));
await sleep(300);
const c2 = randomUUID(); const tc = performance.now(); cmd(c2, 'ofis_devam');
const a2 = await waitFor(o.events, e => e.t === 'cmd-status' && e.id === c2 && e.state === 'applied', 5000);
ok('uzun iş sürerken komut uygulandı', !!a2, a2 ? `(${(a2._rx - tc).toFixed(0)} ms)` : '');
ok('uzun iş komuttan sonra bitti', !!await waitFor(o.events, e => e.id === slow && e.t === 'reply', 8000));

// 11) Canlı olay ve ofisin kendi mesajı açık sekmelere ulaşır, yeni sekme de görür
office2.stdin.write('EVT 7\n');
const ev = await waitFor(o.events, e => e.t === 'evt' && e.k === 'adim' && e.v?.n === 7);
ok('canlı olay sekmeye ulaştı', !!ev);
const sayId = randomUUID(); office2.stdin.write(`SAY ${sayId}\n`);
const say = await waitFor(o.events, e => e.t === 'say' && e.id === sayId);
ok('ofisin kendi mesajı ulaştı', say?.text === 'is bitti' && say?.tur === 'sonuc' && say?.gorev === 'g123');
const o3 = await owner();
const h3 = await waitFor(o3.events, e => e.t === 'hello');
ok('yeni sekme son olayları ve mesajı görür', h3?.events?.some(e => e.v?.n === 7) && h3?.recent?.some(e => e.id === sayId));
o3.ws.close();

// 12) Ofis kapalıyken komut sırada bekler, bağlanınca mesajlardan ÖNCE gelir
office2.kill();
await waitFor(o.events, e => e.t === 'presence' && e.online === false && e._rx > (say?._rx ?? 0), 15000);
const c3 = randomUUID(); const m3 = randomUUID();
o.send(m3, 'sonra'); cmd(c3, 'ofis_durdur');
ok('kapalıyken komut: queued', !!await waitFor(o.events, e => e.t === 'cmd-status' && e.id === c3 && e.state === 'queued'));
const office3 = startOffice();
ok('bağlanınca komut uygulandı', !!await waitFor(o.events, e => e.t === 'cmd-status' && e.id === c3 && e.state === 'applied', 15000));
await waitFor(o.events, e => e.id === m3 && e.t === 'reply', 8000);
const iCmd = office3.lines.findIndex(l => l.startsWith(`CMD ${c3} `)), iRun = office3.lines.findIndex(l => l === `RUN ${m3}`);
ok('komut mesajdan önce işlendi', iCmd >= 0 && iRun >= 0 && iCmd < iRun, `(komut ${iCmd}, mesaj ${iRun})`);

// 13) Yönetim ucu: imzasız / bozuk imza 404; nesil yükselince eski anahtar düşer, yeni nesil bağlanır
const sha = s => createHash('sha256').update(s).digest('hex');
const admin = async (body, secret = SECRET, ts = Math.floor(Date.now() / 1000)) => fetch(`${HTTP}/v1/admin/office`, {
  method: 'POST', body, headers: {'X-KAOS-Yonetim': `${ts}.${hmac(secret, `admin:${ts}.${sha(body)}`)}`}});
ok('imzasız yönetim çağrısı -> 404', (await fetch(`${HTTP}/v1/admin/office`, {method: 'POST', body: '{}'})).status === 404);
ok('yanlış sırla yönetim -> 404', (await admin(JSON.stringify({office: OFFICE, gen_min: 1}), 'x'.repeat(40))).status === 404);
ok('eski zamanlı yönetim -> 404', (await admin(JSON.stringify({office: OFFICE, gen_min: 1}), SECRET, 1000)).status === 404);
const tPre = performance.now();
const ar = await admin(JSON.stringify({office: OFFICE, gen_min: 1}));
ok('nesil 1 şart koşuldu', ar.status === 200 && (await ar.json()).gen_min === 1);
ok('eski nesil bağlantısı düşürüldü', !!await waitFor(o.events, e => e.t === 'presence' && e.online === false && e._rx > tPre, 15000));
await sleep(2500);
ok('eski nesil yeniden bağlanamıyor', office3.lines.some(l => l.includes('reddedildi')), office3.lines.filter(l => l.startsWith('LOG')).at(-1) ?? '');
office3.kill();
const tGen = performance.now();
const office4 = startOffice(hmac(SECRET, `office:${OFFICE}:1`), 1);
ok('yeni nesil anahtarla bağlandı', !!await waitFor(o.events, e => e.t === 'presence' && e.online === true && e._rx > tGen, 15000));
const ar0 = await admin(JSON.stringify({office: OFFICE, gen_min: 0}));
ok('nesil geri düşürülemez', (await ar0.json()).gen_min === 1);

// 14) Ofis kapatılınca bağlantı düşer, açılınca geri gelir
const tClose = performance.now();
await admin(JSON.stringify({office: OFFICE, closed: true}));
ok('kapatılan ofis düştü', !!await waitFor(o.events, e => e.t === 'presence' && e.online === false && e._rx > tClose, 15000));
ok('kapanış açık sekmeye "kapalı" diye duyuruldu', o.events.some(e => e.t === 'presence' && e.closed === true && e._rx > tClose));
const tOpen = performance.now();
await admin(JSON.stringify({office: OFFICE, closed: false}));
// Açık sekme yenilenmeden öğrenmeli: yoksa şerit "kapı bu ofisi kapattı" demeye devam eder.
ok('açılış açık sekmeye "kapalı değil" diye duyuruldu', !!await waitFor(o.events, e => e.t === 'presence' && e.closed === false && e._rx > tOpen, 5000));
const geri = await waitFor(o.events, e => e.t === 'presence' && e.online === true && e._rx > tOpen, 45000);
ok('açılan ofis geri bağlandı', !!geri);
ok('geri bağlanan ofis "kapalı değil" olarak bildirildi', geri?.closed === false);

office4.kill(); o.ws.close(); o2.ws.close(); other.ws.close();
const errs = [...office.lines, ...office2.lines, ...office3.lines, ...office4.lines].filter(l => l.startsWith('ERR'));
ok('ofis istemcisinde hata çıktısı yok', errs.length === 0, errs.join(' | ').slice(0, 300));
console.log(`\nSONUÇ: ${fail ? fail + ' hata' : 'hepsi geçti'}`);
process.exit(fail ? 1 : 0);

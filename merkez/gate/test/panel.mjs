// Panel parçalarının testi: gate-panel.ts (bilet + ofis anahtarı) ve gate-chat.js (tarayıcı istemcisi)
// gerçek yerel Gate'e ve gerçek Python ofis istemcisine karşı.
// node --experimental-strip-types test/panel.mjs
import {spawn} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {gateTicket, gateDeviceConfig} from '../panel/gate-panel.ts';
import {GateChat} from '../panel/gate-chat.js';

const env = {GATE_SECRET: process.env.GATE_SECRET ?? readFileSync(new URL('../.dev.vars', import.meta.url), 'utf8').match(/GATE_SECRET=(.+)/)[1].trim(), GATE_URL: process.env.GATE_URL ?? 'ws://127.0.0.1:8799'};
const OFFICE = 'panel-test-' + Date.now();
let fail = 0;
const ok = (n, c, x = '') => { console.log(`${c ? 'OK  ' : 'HATA'} ${n} ${x}`); if (!c) fail++; };
const sleep = ms => new Promise(r => setTimeout(r, ms));
const until = async (f, ms = 10000) => { const end = Date.now() + ms; while (Date.now() < end) { const v = f(); if (v) return v; await sleep(5); } return null; };

ok('GATE_SECRET yoksa kapalı', (await gateTicket({}, OFFICE)).enabled === false && (await gateDeviceConfig({}, OFFICE)) === null);
const dev = await gateDeviceConfig(env, OFFICE);

const events = [], states = [];
const chat = new GateChat({officeId: OFFICE, getTicket: () => gateTicket(env, OFFICE), onEvent: e => events.push(e), onState: s => states.push(s)});

// Bağlanmadan önce yazılan mesaj kaybolmaz: bağlanınca gider
const early = chat.send('bağlanmadan önce');
chat.start();
ok('sekme bağlandı', !!await until(() => states.includes('open')));
ok('önceden yazılan mesaj gate\'e ulaştı (queued)', !!await until(() => events.find(e => e.id === early && e.state === 'queued')));

const office = spawn('python', ['-X', 'utf8', '-c', `
import sys, time; sys.path.insert(0, 'office')
from gate_client import GateClient
GateClient(sys.argv[1], sys.argv[2], sys.argv[3], lambda m, t: ('ok:' + t, 'answered'), log=lambda s: None).start()
while True: time.sleep(1)`, dev.url, OFFICE, dev.key], {cwd: new URL('..', import.meta.url)});

ok('ofis panelin verdiği anahtarla bağlandı', !!await until(() => events.find(e => e.t === 'presence' && e.online)));
ok('bekleyen mesaj cevaplandı', (await until(() => events.find(e => e.id === early && e.t === 'reply')))?.text === 'ok:bağlanmadan önce');

const t0 = performance.now();
const id = chat.send('panelden anlık');
const rec = await until(() => events.find(e => e.id === id && e.state === 'received'));
const t1 = performance.now();
const rep = await until(() => events.find(e => e.id === id && e.t === 'reply'));
ok('anlık mesaj: ulaştı + cevap', !!rec && rep?.text === 'ok:panelden anlık', `ulaştı ${(t1 - t0).toFixed(1)} ms, cevap ${(performance.now() - t0).toFixed(1)} ms`);

// Sekme bağlantısı koparsa kendisi yeniden bağlanır
chat.ws.close();
ok('kopunca yeniden bağlandı', !!await until(() => states.filter(s => s === 'open').length >= 2, 15000));
const id2 = chat.send('yeniden bağlandıktan sonra');
ok('yeniden bağlanınca mesaj gidiyor', !!await until(() => events.find(e => e.id === id2 && e.t === 'reply')));

chat.stop(); office.kill();
console.log(`\nSONUÇ: ${fail ? fail + ' hata' : 'hepsi geçti'}`);
process.exit(fail ? 1 : 0);

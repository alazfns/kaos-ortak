// KAOS Gate: panelden ofisteki dijital personele anlık mesaj, acil komut ve canlı olay kapısı.
// Sözleşme: mimari/MERKEZ-PROTOKOLU.md bölüm 3.
//
// Akış:  sahip (panel sekmesi) --wss--> Gate (ofis başına bir Durable Object) <--wss-- ofis servisi
// - Ofis kendisi dışarı bağlanır, ofiste port açılmaz.
// - Gate'in panel veritabanına, panel anahtarlarına bağı yoktur; tek sırrı GATE_SECRET'tir.
// - Mesaj ve komut yalnız ofis "aldım" diyene kadar DO'nun kendi deposunda durur. Yoklama yok.
// - Boştaki bağlantılar hibernation'da bekler (süre ücreti işlemez); "ping" metnine DO uyanmadan "pong" döner.
// - Komut (durdur, devam, iptal) mesaj kuyruğunun arkasında beklemez: ofis onu okuyucu iş parçacığında alır.
// - Ekran izleme: sekme "ekran" ister, ofis "kare" yollar; kare hiçbir yerde saklanmaz, yalnız o an açık sekmelere gider.

export interface Env {
  OFFICE_GATE: DurableObjectNamespace;
  GATE_SECRET: string;
}

const ID_RE = /^[A-Za-z0-9-]{8,64}$/;
const MSG_ID_RE = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
const CMD_RE = /^[a-z_]{2,32}$/;
const TASK_RE = /^[A-Za-z0-9_-]{1,64}$/;
const KIND_RE = /^[a-z_]{1,24}$/;
const CLOCK_SKEW_S = 120;
const MAX_FRAME = 64 * 1024;
const MAX_TEXT = 12_000;
const MAX_REPLY = 32_000;
const MAX_EVT = 8 * 1024;
const MAX_KARE = 420_000; // ekran karesi (yalnız ofisten; saklanmaz, açık sekmelere aktarılır)
const EKRAN_PER_MIN = 30;
// Ofisten gelen kare: ortalama saniyede 1, küçük patlama payıyla (KARE_PATLAMA kare / KARE_PATLAMA sn). Fazlası sessizce düşer.
const KARE_PATLAMA = 3;
// Sahip bağlantısı yalnız bağlanırken biletle doğrulanır. Bilet süresi geçmiş bir sekme ekran isteyemez (bağlantı kapanır,
// panel istemcisi yeniden bağlanırken oturumla yeni bilet alır) ve bu paydan sonra kare almaz. Pay, panelin 10 sn'lik
// yenileme aralığından büyüktür: izleyen sekme kare kesilmeden önce kendi isteğiyle yenilenir.
const KARE_BILET_PAYI_MS = 15_000;
const MAX_ADMIN_BODY = 2048;
const SEND_PER_MIN = 30;
const CMD_PER_MIN = 20; // komutun kendi kotası var: yoğun sohbet acil durdurmayı engelleyemez
const SEEN_KEEP_MS = 7 * 24 * 3600 * 1000;
const CMD_KEEP_MS = 15 * 60 * 1000; // kapı yalnız anlık yoldur; geç kalan komutu panel kalp atışıyla iletir
const RECENT_KEEP = 50;
const EVENTS_KEEP = 40;
// Yeniden oynatma listeleri (recent, events) bellekte tutulur ve depoya en çok bu aralıkla yazılır: her canlı olayda
// bir satır yazmak yerine. Bekleyen yazma zamanlayıcısı nesneyi uyutmaz; yalnız nesne çökerse ya da yeniden yüklenirse
// son ≤ 30 sn'nin canlı olayları kaybolur (kalıcı kayıt zaten paneldedir).
const REPLAY_FLUSH_MS = 30_000;
const MAX_GEN = 1_000_000;

const enc = new TextEncoder();
const keyCache = new Map<string, CryptoKey>();

async function hmacHex(secret: string, data: string): Promise<string> {
  let key = keyCache.get(secret);
  if (!key) {
    key = await crypto.subtle.importKey('raw', enc.encode(secret), {name: 'HMAC', hash: 'SHA-256'}, false, ['sign']);
    if (keyCache.size > 256) keyCache.clear();
    keyCache.set(secret, key);
  }
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', key, enc.encode(data)));
  return [...sig].map(b => b.toString(16).padStart(2, '0')).join('');
}

async function sha256Hex(data: string): Promise<string> {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', enc.encode(data)));
  return [...d].map(b => b.toString(16).padStart(2, '0')).join('');
}

function sameHex(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

/** Ofise verilen anahtar. Nesil 0 eski biçimdir; cihaz iptalinde panel nesli artırır ve eski anahtar ölür. */
export function officeKey(secret: string, officeId: string, gen = 0) {
  return hmacHex(secret, gen > 0 ? `office:${officeId}:${gen}` : `office:${officeId}`);
}

/** Panelin, oturum açmış sahibe verdiği kısa ömürlü bilet: "<ofis>.<bitiş sn>.<imza>". */
export async function ownerTicket(secret: string, officeId: string, expiresAtS: number) {
  return `${officeId}.${expiresAtS}.${await hmacHex(secret, `owner:${officeId}.${expiresAtS}`)}`;
}

/** Panelin yönetim çağrısı imzası: "<zaman>.<imza>", imza = H(sır, "admin:"+zaman+"."+sha256(gövde)). */
export async function adminSignature(secret: string, body: string, ts = Math.floor(Date.now() / 1000)) {
  return `${ts}.${await hmacHex(secret, `admin:${ts}.${await sha256Hex(body)}`)}`;
}

// Bilinmeyen her şeye gövdesiz 404: kapının varlığını ve yapısını ele vermez.
const notFound = () => new Response(null, {status: 404});

async function authOffice(url: URL, env: Env): Promise<{id: string; gen: number} | null> {
  const id = url.searchParams.get('office') ?? '';
  const ts = Number(url.searchParams.get('ts'));
  const gen = Number(url.searchParams.get('gen') ?? '0');
  const sig = (url.searchParams.get('sig') ?? '').toLowerCase();
  if (!ID_RE.test(id) || !Number.isSafeInteger(ts) || !/^[a-f0-9]{64}$/.test(sig)) return null;
  if (!Number.isSafeInteger(gen) || gen < 0 || gen > MAX_GEN) return null;
  if (Math.abs(Date.now() / 1000 - ts) > CLOCK_SKEW_S) return null;
  const expected = await hmacHex(await officeKey(env.GATE_SECRET, id, gen), `${id}.${ts}`);
  return sameHex(sig, expected) ? {id, gen} : null;
}

async function authOwner(url: URL, env: Env): Promise<{id: string; exp: number} | null> {
  const parts = (url.searchParams.get('t') ?? '').split('.');
  if (parts.length !== 3) return null;
  const [id, expRaw, sig] = parts;
  const exp = Number(expRaw);
  if (!ID_RE.test(id) || !Number.isSafeInteger(exp) || !/^[a-f0-9]{64}$/.test(sig)) return null;
  if (exp < Date.now() / 1000) return null;
  const expected = await hmacHex(env.GATE_SECRET, `owner:${id}.${exp}`);
  return sameHex(sig.toLowerCase(), expected) ? {id, exp} : null;
}

async function authAdmin(request: Request, body: string, env: Env): Promise<boolean> {
  const [tsRaw, sig] = (request.headers.get('X-KAOS-Yonetim') ?? '').split('.');
  const ts = Number(tsRaw);
  if (!Number.isSafeInteger(ts) || !/^[a-f0-9]{64}$/.test(sig ?? '')) return false;
  if (Math.abs(Date.now() / 1000 - ts) > CLOCK_SKEW_S) return false;
  return sameHex(sig, await hmacHex(env.GATE_SECRET, `admin:${ts}.${await sha256Hex(body)}`));
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (!env.GATE_SECRET || env.GATE_SECRET.length < 32) return new Response(null, {status: 503});
    const url = new URL(request.url);

    if (url.pathname === '/v1/admin/office') {
      if (request.method !== 'POST') return notFound();
      const body = await request.text();
      if (body.length > MAX_ADMIN_BODY || !(await authAdmin(request, body, env))) return notFound();
      let m: {office?: unknown};
      try { m = JSON.parse(body); } catch { return notFound(); }
      if (typeof m.office !== 'string' || !ID_RE.test(m.office)) return notFound();
      const stub = env.OFFICE_GATE.get(env.OFFICE_GATE.idFromName(m.office));
      return stub.fetch(new Request(request.url, {method: 'POST', headers: {'X-Gate-Role': 'admin'}, body}));
    }

    const role = url.pathname === '/v1/office' ? 'office' : url.pathname === '/v1/owner' ? 'owner' : null;
    if (!role || request.method !== 'GET' || request.headers.get('Upgrade')?.toLowerCase() !== 'websocket') return notFound();
    let officeId: string | null;
    let gen = 0;
    let exp = 0;
    if (role === 'office') {
      const a = await authOffice(url, env);
      officeId = a?.id ?? null;
      gen = a?.gen ?? 0;
    } else {
      const a = await authOwner(url, env);
      officeId = a?.id ?? null;
      exp = a?.exp ?? 0;
    }
    if (!officeId) return notFound();
    const stub = env.OFFICE_GATE.get(env.OFFICE_GATE.idFromName(officeId));
    const headers = new Headers(request.headers);
    headers.set('X-Gate-Role', role);
    headers.set('X-Gate-Gen', String(gen));
    headers.set('X-Gate-Exp', String(exp));
    return stub.fetch(new Request(request.url, {method: 'GET', headers}));
  },
};

type Pending = {id: string; text: string; at: number};
type PendingCmd = {id: string; ad: string; gorev: string | null; at: number};
type Config = {gen_min: number; closed: boolean};
type Event = {t: string; id?: string; [k: string]: unknown};

export class OfficeGate implements DurableObject {
  private sendLog: number[] = [];
  private cmdLog: number[] = [];
  private ekranLog: number[] = [];
  private kareLog: number[] = [];
  private recent: Event[] | undefined;
  private events: Event[] | undefined;
  private dirty = new Set<'recent' | 'events'>();
  private lastFlush = 0;
  private flushTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(private ctx: DurableObjectState, private env: Env) {
    // Canlılık kontrolü DO'yu uyandırmadan cevaplanır.
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
  }

  async fetch(request: Request): Promise<Response> {
    const role = request.headers.get('X-Gate-Role');
    if (role === 'admin') return this.admin(await request.text());
    if (role !== 'office' && role !== 'owner') return notFound();
    const cfg = this.config();
    const gen = Number(request.headers.get('X-Gate-Gen') ?? '0');
    // İptal edilmiş cihaz kimliği ya da kapatılmış ofis: bağlantı hiç kurulmaz.
    if (role === 'office' && (cfg.closed || gen < cfg.gen_min)) return notFound();

    const pair = new WebSocketPair();
    const [client, server] = Object.values(pair) as [WebSocket, WebSocket];
    const exp = Number(request.headers.get('X-Gate-Exp') ?? '0');
    // Sahip etiketi biletin bitişini taşır (hibernation'da da kalır): ekran isteği ve kare aktarımı buna bakar.
    this.ctx.acceptWebSocket(server, role === 'office' ? ['office', `g${gen}`] : ['owner', `e${Number.isSafeInteger(exp) ? exp : 0}`]);
    if (role === 'office') {
      // Aynı ofisten eski bağlantı kaldıysa kapat: tek yürütücü.
      for (const ws of this.ctx.getWebSockets('office')) if (ws !== server) this.close(ws, 4000, 'replaced');
      this.broadcast('owner', {t: 'presence', online: true, closed: false});
      // Önce komutlar (durdur beklemez), sonra mesajlar.
      const now = Date.now();
      for (const c of this.pendingCmds()) {
        if (now - c.at > CMD_KEEP_MS) {
          this.kv.delete(`c:${c.id}`);
          this.record({t: 'cmd-status', id: c.id, state: 'expired', at: now});
        } else {
          this.sendTo(server, {t: 'cmd', id: c.id, ad: c.ad, gorev: c.gorev, at: c.at});
          this.record({t: 'cmd-status', id: c.id, state: 'sent', at: now});
        }
      }
      for (const p of this.pending()) this.sendTo(server, {t: 'msg', id: p.id, text: p.text, at: p.at});
    } else {
      this.sendTo(server, {
        t: 'hello',
        online: this.officeOnline(),
        closed: cfg.closed,
        pending: this.pending().map(p => p.id),
        cmds: this.pendingCmds().map(c => c.id),
        recent: this.loadRecent(),
        events: this.loadEvents(),
      });
    }
    await this.ensureAlarm();
    return new Response(null, {status: 101, webSocket: client});
  }

  /** Panelin yönetim çağrısı: cihaz kimlik nesli ve ofisin açık/kapalı durumu. İmza Worker'da doğrulandı. */
  private admin(body: string): Response {
    let m: {gen_min?: unknown; closed?: unknown};
    try { m = JSON.parse(body); } catch { return notFound(); }
    const cfg = this.config();
    const kapaliydi = cfg.closed;
    if (typeof m.gen_min === 'number' && Number.isSafeInteger(m.gen_min) && m.gen_min >= 0 && m.gen_min <= MAX_GEN) {
      cfg.gen_min = Math.max(cfg.gen_min, m.gen_min); // nesil yalnız ilerler: eski anahtar geri dirilmez
    }
    if (typeof m.closed === 'boolean') cfg.closed = m.closed;
    this.kv.put('cfg', cfg);
    for (const ws of this.ctx.getWebSockets('office')) {
      const g = Number((this.ctx.getTags(ws).find(t => t.startsWith('g')) ?? 'g0').slice(1));
      if (cfg.closed || g < cfg.gen_min) this.close(ws, 4403, 'revoked');
    }
    // Açık sekmeler kapanışı da açılışı da yenilemeden görür; açılışta ofis henüz bağlı değildir.
    if (cfg.closed) this.broadcast('owner', {t: 'presence', online: false, closed: true});
    else if (kapaliydi) this.broadcast('owner', {t: 'presence', online: this.officeOnline(), closed: false});
    return new Response(JSON.stringify({ok: true, gen_min: cfg.gen_min, closed: cfg.closed}), {
      status: 200, headers: {'Content-Type': 'application/json'},
    });
  }

  async webSocketMessage(ws: WebSocket, raw: string | ArrayBuffer) {
    const role = this.ctx.getTags(ws)[0];
    // Ofisten gelen ekran karesi büyük olabilir; başka her çerçeve MAX_FRAME ile sınırlı (aşağıda yeniden denetlenir).
    if (typeof raw !== 'string' || raw.length > (role === 'office' ? MAX_KARE : MAX_FRAME)) return this.close(ws, 1009, 'too-big');
    let m: Event;
    try { m = JSON.parse(raw); } catch { return this.sendTo(ws, {t: 'error', code: 'bad-json'}); }
    if (!m || typeof m !== 'object') return this.sendTo(ws, {t: 'error', code: 'bad-json'});
    if (role === 'owner') return this.fromOwner(ws, m);
    if (role === 'office') {
      if (m.t === 'kare') return this.kare(m);
      if (raw.length > MAX_FRAME) return this.close(ws, 1009, 'too-big');
      return this.fromOffice(m, raw.length);
    }
  }

  async webSocketClose(ws: WebSocket) {
    if (this.ctx.getTags(ws)[0] === 'office' && !this.officeOnline(ws)) this.broadcast('owner', {t: 'presence', online: false});
  }

  async webSocketError(ws: WebSocket) {
    await this.webSocketClose(ws);
  }

  /** Ofisin yolladığı ekran karesi ya da "izin kapalı / masaüstü yok" bildirimi. Saklanmaz. */
  private kare(m: Event) {
    if (this.kareLimited()) return; // hız sınırı: fazlası sessizce düşer
    if (typeof m.hata === 'string' && KIND_RE.test(m.hata)) return this.broadcast('owner', {t: 'kare', hata: m.hata, at: Date.now()});
    if (typeof m.b64 !== 'string' || m.b64.length < 100 || !/^[A-Za-z0-9+/]+={0,2}$/.test(m.b64)) return;
    const boyut = (v: unknown) => (typeof v === 'number' && Number.isSafeInteger(v) && v > 0 && v <= 16384 ? v : 0);
    const e: Event = {t: 'kare', b64: m.b64, w: boyut(m.w), h: boyut(m.h), n: boyut(m.n), at: Date.now()};
    // Görüntü yalnız bileti taze (ya da en çok KARE_BILET_PAYI_MS önce bitmiş) sekmelere gider.
    for (const ws of this.ctx.getWebSockets('owner')) if (this.ownerFresh(ws, KARE_BILET_PAYI_MS)) this.sendTo(ws, e);
  }

  private kareLimited(): boolean {
    const now = Date.now();
    this.kareLog = this.kareLog.filter(t => now - t < KARE_PATLAMA * 1000);
    if (this.kareLog.length >= KARE_PATLAMA) return true;
    this.kareLog.push(now);
    return false;
  }

  /** Sahip bağlantısının bileti `pay` ms öncesinden daha yakın zamanda mı bitiyor/bitti (yani hâlâ taze mi)? */
  private ownerFresh(ws: WebSocket, pay = 0): boolean {
    const tag = this.ctx.getTags(ws).find(t => t.startsWith('e')) ?? 'e0';
    const exp = Number(tag.slice(1));
    return Number.isSafeInteger(exp) && exp * 1000 + pay > Date.now();
  }

  private ekranLimited(): boolean {
    const now = Date.now();
    this.ekranLog = this.ekranLog.filter(t => now - t < 60_000);
    if (this.ekranLog.length >= EKRAN_PER_MIN) return true;
    this.ekranLog.push(now);
    return false;
  }

  private rateLimited(kind: 'send' | 'cmd'): boolean {
    const now = Date.now();
    const log = (kind === 'cmd' ? this.cmdLog : this.sendLog).filter(t => now - t < 60_000);
    const limited = log.length >= (kind === 'cmd' ? CMD_PER_MIN : SEND_PER_MIN);
    if (!limited) log.push(now);
    if (kind === 'cmd') this.cmdLog = log; else this.sendLog = log;
    return limited;
  }

  private async fromOwner(ws: WebSocket, m: Event) {
    const id = typeof m.id === 'string' ? m.id.toLowerCase() : '';
    const now = Date.now();

    if (m.t === 'cmd') {
      const ad = typeof m.ad === 'string' ? m.ad : '';
      const gorev = typeof m.gorev === 'string' && m.gorev ? m.gorev : null;
      if (!MSG_ID_RE.test(id) || !CMD_RE.test(ad) || (gorev !== null && !TASK_RE.test(gorev))) {
        return this.sendTo(ws, {t: 'error', id, code: 'bad-command'});
      }
      if (this.rateLimited('cmd')) return this.sendTo(ws, {t: 'error', id, code: 'rate-limited'});
      if (this.kv.get(`s:${id}`) !== undefined) return this.sendTo(ws, {t: 'cmd-status', id, state: 'duplicate'});
      const office = this.ctx.getWebSockets('office');
      for (const o of office) this.sendTo(o, {t: 'cmd', id, ad, gorev, at: now});
      this.kv.put(`c:${id}`, {id, ad, gorev, at: now} satisfies PendingCmd);
      this.kv.put(`s:${id}`, now);
      return this.record({t: 'cmd-status', id, ad, gorev, state: office.length ? 'sent' : 'queued', at: now});
    }

    if (m.t === 'ekran') {
      // Ekran izleme isteği: durumsuz aktarılır. Ofis son "ac"tan 30 sn sonra kendiliğinden durur; sekme yeniler.
      if (typeof m.ac !== 'boolean') return this.sendTo(ws, {t: 'error', code: 'bad-message'});
      // Bileti bitmiş sekme izleme başlatamaz/yenileyemez: bağlantı kapanır, istemci oturumla yeni bilet alıp yeniden
      // bağlanır (çıkış yapılmışsa bilet alamaz). Durdurma ("ac:false") her zaman geçer.
      if (m.ac && !this.ownerFresh(ws)) return this.close(ws, 4401, 'ticket-expired');
      if (this.ekranLimited()) return this.sendTo(ws, {t: 'error', code: 'rate-limited'});
      const office = this.ctx.getWebSockets('office');
      if (!office.length) return this.sendTo(ws, {t: 'kare', hata: 'cevrimdisi', at: now});
      for (const o of office) this.sendTo(o, {t: 'ekran', ac: m.ac});
      return;
    }

    if (m.t !== 'send') return this.sendTo(ws, {t: 'error', code: 'unknown-type'});
    const text = typeof m.text === 'string' ? m.text : '';
    if (!MSG_ID_RE.test(id) || !text.trim() || text.length > MAX_TEXT) return this.sendTo(ws, {t: 'error', id, code: 'bad-message'});
    if (this.rateLimited('send')) return this.sendTo(ws, {t: 'error', id, code: 'rate-limited'});

    // Aynı kimlik ikinci kez gelirse yeniden gönderilmez; yalnız son durumu söylenir.
    // Senkron SQLite deposu: await yok, yazma olay sonunda tek işlemde kalıcılaşır (output gate).
    if (this.kv.get(`s:${id}`) !== undefined) return this.sendTo(ws, {t: 'status', id, state: 'duplicate'});
    const office = this.ctx.getWebSockets('office');
    for (const o of office) this.sendTo(o, {t: 'msg', id, text, at: now});
    this.kv.put(`m:${id}`, {id, text, at: now} satisfies Pending);
    this.kv.put(`s:${id}`, now);
    this.record({t: 'status', id, state: office.length ? 'sent' : 'queued', at: now});
  }

  private async fromOffice(m: Event, size: number) {
    const now = Date.now();

    // Canlı olay: kimliksiz, yalnız açık sekmelere yayılır ve son EVENTS_KEEP tanesi tutulur.
    if (m.t === 'evt') {
      if (size > MAX_EVT || typeof m.k !== 'string' || !KIND_RE.test(m.k) || !m.v || typeof m.v !== 'object') return;
      const e: Event = {t: 'evt', k: m.k, v: m.v, at: now};
      this.broadcast('owner', e);
      this.events = [...this.loadEvents(), e].slice(-EVENTS_KEEP);
      this.persistLater('events');
      return;
    }

    const id = typeof m.id === 'string' ? m.id.toLowerCase() : '';
    if (!MSG_ID_RE.test(id)) return;

    if (m.t === 'ack') {
      // Silme kritik değil (silinmezse yeniden bağlanmada tekrar gider, ofis kimlikten atar): onay bekletmez.
      this.ctx.storage.delete(`m:${id}`, {allowUnconfirmed: true});
      return this.record({t: 'status', id, state: 'received', at: now});
    }
    if (m.t === 'status' && ['accepted', 'running', 'waiting'].includes(String(m.state))) {
      return this.record({t: 'status', id, state: String(m.state), at: now});
    }
    if (m.t === 'reply' && typeof m.text === 'string') {
      const outcome = m.outcome === 'failed' ? 'failed' : 'answered';
      this.ctx.storage.delete(`m:${id}`, {allowUnconfirmed: true});
      return this.record({t: 'reply', id, outcome, text: m.text.slice(0, MAX_REPLY), at: now});
    }
    if (m.t === 'cmd-ack') {
      if (this.kv.get(`c:${id}`) === undefined) return; // bilinmeyen ya da çoktan kapanmış komut
      this.kv.delete(`c:${id}`);
      const sonuc = typeof m.sonuc === 'string' ? m.sonuc.slice(0, 300) : '';
      return this.record({t: 'cmd-status', id, state: m.ok === false ? 'rejected' : 'applied', sonuc, at: now});
    }
    if (m.t === 'say' && typeof m.text === 'string' && m.text.trim()) {
      // Ofisin kendiliğinden yazdığı mesaj (kabul, soru, sonuç). Aynı kimlik ikinci kez gösterilmez.
      if (this.loadRecent().some(e => e.t === 'say' && e.id === id)) return;
      const tur = typeof m.tur === 'string' && KIND_RE.test(m.tur) ? m.tur : 'bilgi';
      const gorev = typeof m.gorev === 'string' && TASK_RE.test(m.gorev) ? m.gorev : null;
      return this.record({t: 'say', id, tur, gorev, text: m.text.slice(0, MAX_REPLY), at: now});
    }
  }

  /** Olayı açık sahip sekmelerine yollar ve son RECENT_KEEP olayı saklar (sekme sonradan açılırsa görsün). */
  private record(e: Event) {
    this.broadcast('owner', e);
    this.recent = [...this.loadRecent(), e].slice(-RECENT_KEEP);
    // Geçmiş listesi yalnız yeni açılan sekme içindir: yazma onayı canlı mesajları bekletmesin.
    this.persistLater('recent');
  }

  /** Yeniden oynatma listesini en çok REPLAY_FLUSH_MS'de bir depoya yazar; aradakiler tek yazmada toplanır. */
  private persistLater(key: 'recent' | 'events') {
    this.dirty.add(key);
    const wait = this.lastFlush + REPLAY_FLUSH_MS - Date.now();
    if (wait <= 0) return this.flush();
    this.flushTimer ??= setTimeout(() => this.flush(), wait);
  }

  private flush() {
    if (this.flushTimer) clearTimeout(this.flushTimer);
    this.flushTimer = null;
    this.lastFlush = Date.now();
    for (const key of this.dirty) {
      this.ctx.storage.put(key, key === 'events' ? this.loadEvents() : this.loadRecent(), {allowUnconfirmed: true});
    }
    this.dirty.clear();
  }

  private loadRecent(): Event[] {
    return (this.recent ??= this.kv.get<Event[]>('recent') ?? []);
  }

  private loadEvents(): Event[] {
    return (this.events ??= this.kv.get<Event[]>('events') ?? []);
  }

  private config(): Config {
    const c = this.kv.get<Partial<Config>>('cfg') ?? {};
    return {gen_min: typeof c.gen_min === 'number' ? c.gen_min : 0, closed: c.closed === true};
  }

  private pending(): Pending[] {
    return [...this.kv.list<Pending>({prefix: 'm:'})].map(([, v]) => v).sort((a, b) => a.at - b.at);
  }

  private pendingCmds(): PendingCmd[] {
    return [...this.kv.list<PendingCmd>({prefix: 'c:'})].map(([, v]) => v).sort((a, b) => a.at - b.at);
  }

  private get kv() {
    return this.ctx.storage.kv;
  }

  private officeOnline(except?: WebSocket) {
    return this.ctx.getWebSockets('office').some(ws => ws !== except && ws.readyState === WebSocket.READY_STATE_OPEN);
  }

  private broadcast(tag: string, e: Event) {
    for (const ws of this.ctx.getWebSockets(tag)) this.sendTo(ws, e);
  }

  private sendTo(ws: WebSocket, e: Event) {
    try { ws.send(JSON.stringify(e)); } catch { /* kapanmış bağlantı */ }
  }

  private close(ws: WebSocket, code: number, reason: string) {
    try { ws.close(code, reason); } catch { /* zaten kapalı */ }
  }

  private async ensureAlarm() {
    if ((await this.ctx.storage.getAlarm()) === null) await this.ctx.storage.setAlarm(Date.now() + 24 * 3600 * 1000);
  }

  /** Günlük temizlik: eski tekrar-koruma kayıtları ve süresi geçmiş komutlar silinir. Bekleyen mesajlara dokunulmaz. */
  async alarm() {
    const now = Date.now();
    for (const [k, at] of [...this.kv.list<number>({prefix: 's:'})]) if (at < now - SEEN_KEEP_MS) this.kv.delete(k);
    for (const c of this.pendingCmds()) if (now - c.at > CMD_KEEP_MS) this.kv.delete(`c:${c.id}`);
    if (this.ctx.getWebSockets().length || this.pending().length) await this.ensureAlarm();
  }
}

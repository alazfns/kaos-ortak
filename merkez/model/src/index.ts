// KAOS model geçidi. Sözleşme: mimari/MERKEZ-PROTOKOLU.md bölüm 4.
//
// Ofis yalnız kendi cihaz belirtecini bilir; sağlayıcı anahtarı burada kalır (MIMARI.md K1).
// Panelden bağımsızdır: panel düşse de çalışır. Mesaj içeriği saklanmaz, yalnız sayaç tutulur.
// Bir takma ad = bir sağlayıcı + bir model. Sessizce başka modele geçilmez: yedeğe geçme kararı çekirdeğindir.

export interface Env {
  OFIS_MODEL: DurableObjectNamespace;
  MODEL_SECRET: string;
  AI?: {run(model: string, input: unknown): Promise<unknown>};
  PROFILLER?: string;      // JSON: {"kaos-muhakeme": {"saglayici": "workers-ai", "model": "@cf/..."}}
  SAGLAYICILAR?: string;   // JSON: {"ad": {"taban": "https://.../v1", "anahtar": "SIR_ADI", "tur"?: "openai"|"anthropic"}}
  AYLIK_TAVAN?: string;    // varsayılan aylık belirteç tavanı: tek sayı ("2000000") ya da {"ofis_id": n, "*": n}; yok = tavan yok
  KAPALI?: string;         // "1": bütün çağrılar 503
  SAHTE_SAGLAYICI?: string; // "1": yalnız yerel testte, modelsiz deneme sağlayıcısı
  [k: string]: unknown;
}

// caba: yalnız anthropic türü, `output_config.effort` (low|medium|high|xhigh|max); yoksa modelin varsayılanı.
// en_az_cikti: max_tokens tabanı. Düşünmesi kapatılamayan modelde (Opus 5.5) düşünme de max_tokens'tan yer.
type Profil = {saglayici: string; model: string; arac_bicimi?: 'openai' | 'duz'; en_fazla_cikti?: number; en_az_cikti?: number; caba?: string};
// tur: "openai" (varsayılan, /chat/completions) ya da "anthropic" (yerel Messages API, /messages). surum: anthropic-version.
type Saglayici = {taban: string; anahtar: string; tur?: 'openai' | 'anthropic'; surum?: string};
type Mesaj = {role: string; content: unknown; tool_calls?: unknown; tool_call_id?: unknown};
type Arac = {type?: string; function?: {name: string; description?: string; parameters?: unknown}};
type Cagri = {ad: string; girdi: string; id?: string};
// giris = toplam girdi (önbellekten okunan ve önbelleğe yazılan dahil, OpenAI prompt_tokens anlamı).
type Sonuc = {metin: string; cagrilar: Cagri[]; giris: number | null; cikis: number | null; bitis: string; okunan?: number; yazilan?: number};

const ID_RE = /^[A-Za-z0-9-]{8,64}$/;
const TAKMA_RE = /^[a-z0-9][a-z0-9._-]{1,63}$/;
const SKEW_S = 120;
const MAX_GOVDE = 512 * 1024;
const MAX_YONETIM = 16 * 1024;
const SAGLAYICI_SURE_MS = 110_000;
const MAKBUZ_SAKLA = 2000;
const MAKBUZ_BUDAMA = 50;
const DAKIKA_TAVAN = 60;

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

/** Ofisin model belirteci: "<ofis>.<nesil>.<H(MODEL_SECRET, 'model:'+ofis+':'+nesil)>" */
export async function modelBelirteci(secret: string, ofis: string, nesil: number) {
  return `${ofis}.${nesil}.${await hmacHex(secret, `model:${ofis}:${nesil}`)}`;
}

const json = (govde: unknown, status = 200, ek: Record<string, string> = {}) =>
  new Response(JSON.stringify(govde), {status, headers: {'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...ek}});

const hata = (status: number, code: string, message: string, ek: Record<string, string> = {}) =>
  json({error: {type: 'kaos_model', code, message}}, status, ek);

const yok = () => new Response(null, {status: 404});

class SaglayiciHatasi extends Error {
  // giris/cikis: sağlayıcı cevap verdi ama kullanılamaz (ör. ret) ve belirteç faturalandıysa; sayaca ve tavana yazılır.
  constructor(public status: number, public code: string, message: string, public giris: number | null = null, public cikis: number | null = null) { super(message); }
}

function ayristir<T>(metin: string | undefined, varsayilan: T): T {
  if (!metin) return varsayilan;
  try { return JSON.parse(metin) as T; } catch { return varsayilan; }
}

async function kimlik(request: Request, env: Env): Promise<{ofis: string; nesil: number} | null> {
  const m = /^Bearer ([A-Za-z0-9-]{8,64})\.(\d{1,7})\.([a-f0-9]{64})$/.exec(request.headers.get('Authorization') ?? '');
  if (!m) return null;
  const [, ofis, nesilHam, anahtar] = m;
  const nesil = Number(nesilHam);
  if (!ID_RE.test(ofis) || nesil < 1) return null;
  return sameHex(anahtar, await hmacHex(env.MODEL_SECRET, `model:${ofis}:${nesil}`)) ? {ofis, nesil} : null;
}

/** Yönetim imzası. POST'ta gövde, GET'te yol+sorgu imzalanır. */
async function yonetim(request: Request, imzalanan: string, env: Env): Promise<boolean> {
  const [tsHam, imza] = (request.headers.get('X-KAOS-Yonetim') ?? '').split('.');
  const ts = Number(tsHam);
  if (!Number.isSafeInteger(ts) || !/^[a-f0-9]{64}$/.test(imza ?? '')) return false;
  if (Math.abs(Date.now() / 1000 - ts) > SKEW_S) return false;
  return sameHex(imza, await hmacHex(env.MODEL_SECRET, `admin:${ts}.${await sha256Hex(imzalanan)}`));
}

const nesne = (env: Env, ofis: string) => env.OFIS_MODEL.get(env.OFIS_MODEL.idFromName(ofis));

async function nesneCagir<T>(env: Env, ofis: string, yol: string, govde?: unknown): Promise<T> {
  const r = await nesne(env, ofis).fetch(new Request(`https://nesne${yol}`, {
    method: govde === undefined ? 'GET' : 'POST',
    body: govde === undefined ? undefined : JSON.stringify(govde),
  }));
  return (await r.json()) as T;
}

// --------------------------------------------------------------------------- sağlayıcılar

function metinOl(v: unknown): string {
  if (v == null) return '';
  return typeof v === 'string' ? v : JSON.stringify(v);
}

/** Sağlayıcı cevabını tek biçime indirir. Workers AI modelleri üç ayrı biçim döndürebiliyor. */
function normallestir(r: any): Sonuc {
  const say = (u: any) => ({
    giris: Number.isFinite(u?.prompt_tokens) ? Number(u.prompt_tokens) : Number.isFinite(u?.input_tokens) ? Number(u.input_tokens) : null,
    cikis: Number.isFinite(u?.completion_tokens) ? Number(u.completion_tokens) : Number.isFinite(u?.output_tokens) ? Number(u.output_tokens) : null,
  });
  const cagri = (c: any) => {
    const f = c?.function ?? c;
    return typeof f?.name === 'string' ? {ad: f.name, girdi: typeof f.arguments === 'string' ? f.arguments : JSON.stringify(f.arguments ?? {})} : null;
  };
  // OpenAI sohbet biçimi
  const msg = r?.choices?.[0]?.message;
  if (msg) {
    return {metin: metinOl(msg.content), cagrilar: (msg.tool_calls ?? []).map(cagri).filter(Boolean), ...say(r.usage),
            bitis: r.choices[0].finish_reason ?? 'stop'};
  }
  // OpenAI "responses" biçimi
  if (Array.isArray(r?.output)) {
    const cagrilar: Sonuc['cagrilar'] = [];
    let metin = '';
    for (const o of r.output) {
      if (o?.type === 'function_call') { const c = cagri(o); if (c) cagrilar.push(c); }
      if (o?.type === 'message') for (const p of o.content ?? []) if (typeof p?.text === 'string') metin += p.text;
    }
    return {metin, cagrilar, ...say(r.usage), bitis: 'stop'};
  }
  // Workers AI düz biçimi
  if (r && typeof r === 'object' && ('response' in r || 'tool_calls' in r)) {
    return {metin: metinOl(r.response), cagrilar: (r.tool_calls ?? []).map(cagri).filter(Boolean), ...say(r.usage), bitis: 'stop'};
  }
  throw new SaglayiciHatasi(503, 'saglayici', 'sağlayıcıdan tanınmayan biçimde cevap geldi');
}

async function workersAi(env: Env, p: Profil, mesajlar: Mesaj[], araclar: Arac[], enFazla: number, sicaklik?: number): Promise<Sonuc> {
  if (!env.AI) throw new SaglayiciHatasi(503, 'saglayici', 'bu ortamda Workers AI bağı yok');
  const girdi: Record<string, unknown> = {messages: mesajlar, max_tokens: enFazla};
  if (sicaklik !== undefined) girdi.temperature = sicaklik;
  if (araclar.length) {
    girdi.tools = p.arac_bicimi === 'duz'
      ? araclar.map(a => ({name: a.function?.name, description: a.function?.description ?? '', parameters: a.function?.parameters ?? {type: 'object', properties: {}}}))
      : araclar;
  }
  try {
    return normallestir(await env.AI.run(p.model, girdi));
  } catch (h) {
    if (h instanceof SaglayiciHatasi) throw h;
    const m = String((h as Error)?.message ?? h).slice(0, 300);
    if (/neuron|allocation|quota|rate.?limit|too many|\b429\b|\b4006\b/i.test(m)) throw new SaglayiciHatasi(429, 'saglayici_kota', m);
    throw new SaglayiciHatasi(503, 'saglayici', m);
  }
}

async function openaiUyumlu(env: Env, s: Saglayici, p: Profil, govde: Record<string, unknown>): Promise<Sonuc> {
  const anahtar = env[s.anahtar];
  if (typeof anahtar !== 'string' || !anahtar) throw new SaglayiciHatasi(503, 'saglayici', 'sağlayıcı anahtarı merkezde tanımlı değil');
  let r: Response;
  try {
    r = await fetch(s.taban.replace(/\/+$/, '') + '/chat/completions', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', Authorization: `Bearer ${anahtar}`},
      body: JSON.stringify({...govde, model: p.model, stream: false}),
      signal: AbortSignal.timeout(SAGLAYICI_SURE_MS),
    });
  } catch (h) {
    throw new SaglayiciHatasi(503, 'saglayici', `sağlayıcıya ulaşılamadı: ${String((h as Error)?.message ?? h).slice(0, 200)}`);
  }
  if (!r.ok) {
    // Sağlayıcının hata gövdesi ofise aynen aktarılmaz (anahtar/hesap ayrıntısı sızmasın).
    if (r.status === 429) throw new SaglayiciHatasi(429, 'saglayici_kota', 'sağlayıcı kota/hız sınırı');
    if (r.status === 400 || r.status === 413 || r.status === 422) throw new SaglayiciHatasi(400, 'istek', `sağlayıcı isteği reddetti (HTTP ${r.status})`);
    throw new SaglayiciHatasi(503, 'saglayici', `sağlayıcı hatası (HTTP ${r.status})`);
  }
  try {
    return normallestir(await r.json());
  } catch (h) {
    if (h instanceof SaglayiciHatasi) throw h;
    throw new SaglayiciHatasi(503, 'saglayici', 'sağlayıcı cevabı okunamadı');
  }
}

// --- Anthropic (Claude) yerel Messages API.
// OpenAI uyumlu ucu kullanılmaz: belge "test ve karşılaştırma içindir, üretim için değil" diyor ve `strict`'i yok sayıyor.
// Belge: https://platform.claude.com/docs/en/api/openai-sdk , https://platform.claude.com/docs/en/build-with-claude/thinking
// Opus 5.5'te düşünme hep açık: `thinking` gönderilmez, `temperature` 400 verir (gönderilmez), zorunlu `tool_choice` 400 verir
// (gönderilmez, varsayılan auto). Cevaptaki thinking blokları ofise taşınmaz: çekirdek tek atımlıktır (araç sonucu mesajı yok).

const ANTHROPIC_SURUM = '2026-10-21';
const TOOL_ID_RE = /^[A-Za-z0-9_-]{1,128}$/;

function parcaMetni(v: unknown): string {
  if (Array.isArray(v)) return v.map(p => (typeof p === 'string' ? p : typeof p?.text === 'string' ? p.text : '')).join('');
  return metinOl(v);
}

function kullaniciIcerigi(v: unknown): unknown[] {
  if (!Array.isArray(v)) return [{type: 'text', text: metinOl(v)}];
  const bloklar: unknown[] = [];
  for (const p of v as any[]) {
    if (typeof p === 'string') bloklar.push({type: 'text', text: p});
    else if (p?.type === 'text' && typeof p.text === 'string') bloklar.push({type: 'text', text: p.text});
    else if (p?.type === 'image_url' && typeof p.image_url?.url === 'string') {
      const m = /^data:(image\/[a-z+.-]+);base64,(.+)$/i.exec(p.image_url.url);
      bloklar.push(m ? {type: 'image', source: {type: 'base64', media_type: m[1], data: m[2]}}
                     : {type: 'image', source: {type: 'url', url: p.image_url.url}});
    }
  }
  return bloklar;
}

/** OpenAI sohbet mesajlarını Messages API biçimine çevirir: system yukarı alınır, tool_calls → tool_use, tool → tool_result. */
export function anthropicMesajlari(mesajlar: Mesaj[]): {system: string; messages: {role: string; content: unknown[]}[]} {
  const sistem: string[] = [];
  const cikti: {role: string; content: unknown[]}[] = [];
  const ekle = (role: string, bloklar: unknown[]) => {
    if (!bloklar.length) return;
    const son = cikti.at(-1);
    if (son && son.role === role) son.content.push(...bloklar); // ardışık aynı rol tek mesaj olur (paralel araç sonuçları dahil)
    else cikti.push({role, content: [...bloklar]});
  };
  for (const m of mesajlar) {
    if (m.role === 'system' || m.role === 'developer') { const t = parcaMetni(m.content); if (t) sistem.push(t); continue; }
    if (m.role === 'user') { ekle('user', kullaniciIcerigi(m.content)); continue; }
    if (m.role === 'tool') {
      const id = typeof m.tool_call_id === 'string' ? m.tool_call_id : '';
      if (!TOOL_ID_RE.test(id)) throw new SaglayiciHatasi(400, 'istek', 'araç sonucu geçersiz tool_call_id taşıyor');
      ekle('user', [{type: 'tool_result', tool_use_id: id, content: parcaMetni(m.content)}]);
      continue;
    }
    if (m.role === 'assistant') {
      const bloklar: unknown[] = [];
      const t = parcaMetni(m.content);
      if (t) bloklar.push({type: 'text', text: t});
      for (const c of (Array.isArray(m.tool_calls) ? m.tool_calls : []) as any[]) {
        const f = c?.function;
        if (typeof f?.name !== 'string' || !TOOL_ID_RE.test(String(c?.id ?? ''))) throw new SaglayiciHatasi(400, 'istek', 'asistan araç çağrısı eksik (id/name)');
        let girdi: unknown = {};
        try { girdi = typeof f.arguments === 'string' ? JSON.parse(f.arguments || '{}') : (f.arguments ?? {}); } catch { girdi = {}; }
        bloklar.push({type: 'tool_use', id: c.id, name: f.name, input: girdi && typeof girdi === 'object' && !Array.isArray(girdi) ? girdi : {}});
      }
      ekle('assistant', bloklar);
      continue;
    }
    throw new SaglayiciHatasi(400, 'istek', `desteklenmeyen mesaj rolü: ${String(m.role).slice(0, 20)}`);
  }
  return {system: sistem.join('\n'), messages: cikti};
}

const sayi = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? v : null);

async function anthropic(env: Env, s: Saglayici, p: Profil, mesajlar: Mesaj[], araclar: Arac[], enFazla: number): Promise<Sonuc> {
  const anahtar = env[s.anahtar];
  // Anahtarsız geçit çökmez: ofis 503 `yapilandirma` görür (çekirdekte geçici: anahtar konunca kendiliğinden yürür).
  if (typeof anahtar !== 'string' || !anahtar) throw new SaglayiciHatasi(503, 'yapilandirma', 'model yapılandırılmamış: sağlayıcı anahtarı merkezde tanımlı değil');
  const {system, messages} = anthropicMesajlari(mesajlar);
  if (!messages.length) throw new SaglayiciHatasi(400, 'istek', 'sistem dışında mesaj yok');
  const govde: Record<string, unknown> = {model: p.model, max_tokens: enFazla, messages};
  if (system) govde.system = system;
  if (araclar.length) {
    govde.tools = araclar.filter(a => a.function?.name).map(a => ({
      name: a.function!.name, description: a.function!.description ?? '',
      input_schema: a.function!.parameters ?? {type: 'object', properties: {}},
    }));
  }
  if (p.caba) govde.output_config = {effort: p.caba};
  let r: Response;
  try {
    r = await fetch(s.taban.replace(/\/+$/, '') + '/messages', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'x-api-key': anahtar, 'anthropic-version': s.surum ?? ANTHROPIC_SURUM},
      body: JSON.stringify(govde),
      signal: AbortSignal.timeout(SAGLAYICI_SURE_MS),
    });
  } catch (h) {
    throw new SaglayiciHatasi(503, 'saglayici', `sağlayıcıya ulaşılamadı: ${String((h as Error)?.message ?? h).slice(0, 200)}`);
  }
  if (!r.ok) {
    // Hata gövdesi ofise aktarılmaz (hesap ayrıntısı sızmasın); yalnız durum kodu.
    if (r.status === 429) throw new SaglayiciHatasi(429, 'saglayici_kota', 'sağlayıcı kota/hız sınırı');
    if (r.status === 401 || r.status === 403 || r.status === 404) throw new SaglayiciHatasi(503, 'yapilandirma', `model yapılandırması geçersiz (HTTP ${r.status}: anahtar ya da model adı)`);
    if (r.status === 400 || r.status === 413 || r.status === 422) throw new SaglayiciHatasi(400, 'istek', `sağlayıcı isteği reddetti (HTTP ${r.status})`);
    throw new SaglayiciHatasi(503, 'saglayici', `sağlayıcı hatası (HTTP ${r.status})`); // 500, 529 (aşırı yük) vb.
  }
  let j: any;
  try { j = await r.json(); } catch { throw new SaglayiciHatasi(503, 'saglayici', 'sağlayıcı cevabı okunamadı'); }
  if (!Array.isArray(j?.content)) throw new SaglayiciHatasi(503, 'saglayici', 'sağlayıcıdan tanınmayan biçimde cevap geldi');
  const u = j.usage ?? {};
  const okunan = sayi(u.cache_read_input_tokens) ?? 0, yazilan = sayi(u.cache_creation_input_tokens) ?? 0;
  const girisHam = sayi(u.input_tokens), cikis = sayi(u.output_tokens); // çıkış düşünme belirteçlerini de içerir (faturalanan)
  const giris = girisHam === null ? null : girisHam + okunan + yazilan;
  if (j.stop_reason === 'refusal') {
    throw new SaglayiciHatasi(400, 'icerik', `model isteği güvenlik gerekçesiyle reddetti (${String(j.stop_details?.category ?? 'kategori yok').slice(0, 40)})`, giris, cikis);
  }
  let metin = '';
  const cagrilar: Cagri[] = [];
  for (const b of j.content) {
    if (b?.type === 'text' && typeof b.text === 'string') metin += b.text;
    else if (b?.type === 'tool_use' && typeof b.name === 'string') cagrilar.push({ad: b.name, girdi: JSON.stringify(b.input ?? {}), id: typeof b.id === 'string' ? b.id : undefined});
    // thinking / redacted_thinking: ofise gitmez (çıkış belirteci olarak sayılır).
  }
  const bitis = j.stop_reason === 'max_tokens' ? 'length' : j.stop_reason === 'tool_use' ? 'tool_calls' : 'stop';
  return {metin, cagrilar, giris, cikis, bitis, okunan, yazilan};
}

/** Yalnız yerel test: ilk aracı çağırır ya da kullanıcı mesajını yankılar. */
function sahte(mesajlar: Mesaj[], araclar: Arac[]): Sonuc {
  const son = metinOl(mesajlar.at(-1)?.content);
  if (son.includes('[hata-503]')) throw new SaglayiciHatasi(503, 'saglayici', 'deneme: sağlayıcı kapalı');
  if (son.includes('[hata-429]')) throw new SaglayiciHatasi(429, 'saglayici_kota', 'deneme: kota');
  const kullanim = son.includes('[kullanim-yok]') ? {giris: null, cikis: null} : {giris: Math.ceil(JSON.stringify(mesajlar).length / 4), cikis: 12};
  if (araclar.length && araclar[0].function) {
    return {metin: '', cagrilar: [{ad: araclar[0].function.name, girdi: JSON.stringify({yanki: son.slice(0, 80)})}], ...kullanim, bitis: 'tool_calls'};
  }
  return {metin: 'yankı: ' + son.slice(0, 200), cagrilar: [], ...kullanim, bitis: 'stop'};
}

async function cagir(env: Env, p: Profil, govde: Record<string, unknown>): Promise<Sonuc> {
  const mesajlar = govde.messages as Mesaj[];
  const araclar = (Array.isArray(govde.tools) ? govde.tools : []) as Arac[];
  const tavan = p.en_fazla_cikti ?? 8192;
  const enFazla = Math.min(Math.max(Number(govde.max_tokens) || 2048, p.en_az_cikti ?? 0), tavan);
  const sicaklik = typeof govde.temperature === 'number' ? govde.temperature : undefined;
  if (p.saglayici === 'workers-ai') return workersAi(env, p, mesajlar, araclar, enFazla, sicaklik);
  if (p.saglayici === 'sahte') {
    if (env.SAHTE_SAGLAYICI !== '1') throw new SaglayiciHatasi(503, 'saglayici', 'deneme sağlayıcısı bu ortamda kapalı');
    return sahte(mesajlar, araclar);
  }
  const s = ayristir<Record<string, Saglayici>>(env.SAGLAYICILAR, {})[p.saglayici];
  if (!s?.taban || !s?.anahtar) throw new SaglayiciHatasi(503, 'yapilandirma', `model yapılandırılmamış: sağlayıcı tanımsız: ${p.saglayici}`);
  if (s.tur === 'anthropic') return anthropic(env, s, p, mesajlar, araclar, enFazla);
  return openaiUyumlu(env, s, p, {messages: mesajlar, tools: araclar.length ? araclar : undefined, max_tokens: enFazla, temperature: sicaklik});
}

function openaiCevabi(s: Sonuc, model: string) {
  // Sağlayıcının çağrı kimliği varsa korunur (araç sonucu aynı kimlikle geri gelebilsin).
  const tool_calls = s.cagrilar.map((c, i) => ({id: c.id ?? `call_${i}_${crypto.randomUUID().slice(0, 8)}`, type: 'function', function: {name: c.ad, arguments: c.girdi}}));
  const usage = s.giris === null && s.cikis === null ? undefined
    : {prompt_tokens: s.giris ?? 0, completion_tokens: s.cikis ?? 0, total_tokens: (s.giris ?? 0) + (s.cikis ?? 0),
       ...(s.okunan || s.yazilan ? {prompt_tokens_details: {cached_tokens: s.okunan ?? 0, cache_creation_input_tokens: s.yazilan ?? 0}} : {})};
  return {
    id: `kaos-${crypto.randomUUID()}`, object: 'chat.completion', created: Math.floor(Date.now() / 1000), model,
    choices: [{index: 0, message: {role: 'assistant', content: s.metin || null, ...(tool_calls.length ? {tool_calls} : {})},
               finish_reason: tool_calls.length ? 'tool_calls' : s.bitis}],
    ...(usage ? {usage} : {}),
  };
}

// --------------------------------------------------------------------------- Worker

type Izin = {izin: boolean; http?: number; kod?: string; mesaj?: string; sonra_sn?: number; profiller?: Record<string, Profil>; kalan?: number | null};

async function sohbet(request: Request, env: Env): Promise<Response> {
  const k = await kimlik(request, env);
  if (!k) return hata(401, 'kimlik', 'belirteç geçersiz');
  if (env.KAPALI === '1') return hata(503, 'kapali', 'model geçidi geçici olarak kapalı', {'Retry-After': '300'});
  if (Number(request.headers.get('Content-Length') ?? 0) > MAX_GOVDE * 4) return hata(400, 'istek', 'istek çok büyük');
  const ham = await request.text();
  if (ham.length > MAX_GOVDE) return hata(400, 'istek', 'istek çok büyük');
  let govde: Record<string, unknown>;
  try { govde = JSON.parse(ham); } catch { return hata(400, 'istek', 'gövde JSON değil'); }
  const takma = typeof govde.model === 'string' ? govde.model : '';
  if (!TAKMA_RE.test(takma) || !Array.isArray(govde.messages) || !govde.messages.length) return hata(400, 'istek', 'model ve messages zorunlu');
  if (govde.stream === true) return hata(400, 'istek', 'akış (stream) desteklenmiyor');

  const izin = await nesneCagir<Izin>(env, k.ofis, '/izin', {nesil: k.nesil, ofis: k.ofis});
  if (!izin.izin) {
    const ek: Record<string, string> = izin.sonra_sn ? {'Retry-After': String(izin.sonra_sn)} : {};
    if (izin.kod === 'aylik_tavan') {
      // Çekirdek 429'u kota sınıfına koyar; "hata" alanı insan/betik için açık işarettir.
      return json({hata: 'aylik_tavan', error: {type: 'kaos_model', code: 'aylik_tavan', message: izin.mesaj ?? 'aylık model kullanım tavanı doldu'}}, 429, ek);
    }
    return hata(izin.http ?? 503, izin.kod ?? 'saglayici', izin.mesaj ?? 'izin yok', ek);
  }
  const p = izin.profiller?.[takma] ?? ayristir<Record<string, Profil>>(env.PROFILLER, {})[takma];
  if (!p?.saglayici || !p?.model) return hata(400, 'istek', `bilinmeyen model takma adı: ${takma}`);

  const kayit = {
    istek: (request.headers.get('X-KAOS-Istek') ?? '').slice(0, 64), gorev: (request.headers.get('X-KAOS-Gorev') ?? '').slice(0, 64),
    adim: (request.headers.get('X-KAOS-Adim') ?? '').slice(0, 16), takma, model: `${p.saglayici}/${p.model}`,
  };
  const t0 = Date.now();
  // Sayaç yazılamasa da modelin verdiği cevap ofise döner: ödenmiş cevabı atıp yeniden istetmek daha kötüdür.
  const kaydet = async (ek: Record<string, unknown>): Promise<boolean> => {
    try { await nesneCagir(env, k.ofis, '/kayit', {...kayit, ...ek, ms: Date.now() - t0}); return true; }
    catch (h) { console.error('sayaç yazılamadı:', String((h as Error)?.message ?? h).slice(0, 200)); return false; }
  };
  let s: Sonuc;
  try {
    s = await cagir(env, p, govde);
  } catch (h) {
    const sh = h instanceof SaglayiciHatasi ? h : new SaglayiciHatasi(503, 'saglayici', 'beklenmeyen hata');
    await kaydet({giris: sh.giris, cikis: sh.cikis, durum: `hata:${sh.code}`}); // faturalanmış ret de tavana sayılır
    return hata(sh.status, sh.code, sh.message, sh.status === 429 ? {'Retry-After': '900'} : sh.status === 503 ? {'Retry-After': '60'} : {});
  }
  const yazildi = await kaydet({giris: s.giris, cikis: s.cikis, durum: 'tamam'});
  const ek: Record<string, string> = yazildi ? {} : {'X-KAOS-Sayac': 'yazilamadi'};
  if (izin.kalan != null) ek['X-KAOS-Kalan'] = String(Math.max(0, izin.kalan - (s.giris ?? 0) - (s.cikis ?? 0)));
  return json(openaiCevabi(s, kayit.model), 200, ek);
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (!env.MODEL_SECRET || env.MODEL_SECRET.length < 32) return new Response(null, {status: 503});
    const url = new URL(request.url);
    const yol = url.pathname;

    if (yol === '/v1/chat/completions' && request.method === 'POST') return sohbet(request, env);

    if (yol === '/v1/models' && request.method === 'GET') {
      const k = await kimlik(request, env);
      if (!k) return hata(401, 'kimlik', 'belirteç geçersiz');
      const izin = await nesneCagir<Izin>(env, k.ofis, '/izin', {nesil: k.nesil, yalniz_bak: true});
      if (!izin.izin && izin.kod === 'iptal') return hata(403, 'iptal', izin.mesaj ?? 'cihaz kimliği iptal edilmiş');
      const adlar = Object.keys({...ayristir<Record<string, Profil>>(env.PROFILLER, {}), ...(izin.profiller ?? {})});
      return json({object: 'list', data: adlar.map(id => ({id, object: 'model', owned_by: 'kaos'})), durum: izin.izin ? 'etkin' : izin.kod});
    }

    if (yol === '/v1/yonetim/ofis' && request.method === 'POST') {
      const ham = await request.text();
      if (ham.length > MAX_YONETIM || !(await yonetim(request, ham, env))) return yok();
      let m: {ofis?: unknown};
      try { m = JSON.parse(ham); } catch { return yok(); }
      if (typeof m.ofis !== 'string' || !ID_RE.test(m.ofis)) return yok();
      return json(await nesneCagir(env, m.ofis, '/ayar', m));
    }

    if (yol === '/v1/yonetim/kullanim' && request.method === 'GET') {
      if (!(await yonetim(request, yol + url.search, env))) return yok();
      const ofis = url.searchParams.get('ofis') ?? '';
      const gun = url.searchParams.get('gun') ?? '';
      if (!ID_RE.test(ofis) || (gun && !/^\d{4}-\d{2}-\d{2}$/.test(gun))) return yok();
      return json(await nesneCagir(env, ofis, `/kullanim?gun=${gun}&ofis=${ofis}`));
    }

    if (yol === '/v1/yonetim/dene' && request.method === 'POST') {
      const ham = await request.text();
      if (ham.length > MAX_YONETIM || !(await yonetim(request, ham, env))) return yok();
      const m = ayristir<{takma?: string; profil?: Profil; ofis?: string}>(ham, {});
      // "ofis" verilirse o ofisin eşlemesi denenir (ofis profili, yoksa PROFILLER): ofisi Opus'a aldıktan sonra yoklama.
      const ofisProfil = typeof m.ofis === 'string' && ID_RE.test(m.ofis)
        ? (await nesneCagir<{profiller: Record<string, Profil>}>(env, m.ofis, '/profiller')).profiller?.[m.takma ?? ''] : undefined;
      const p = m.profil ?? ofisProfil ?? ayristir<Record<string, Profil>>(env.PROFILLER, {})[m.takma ?? ''];
      if (!p?.saglayici || !p?.model) return hata(400, 'istek', 'takma ya da profil gerekli');
      const t0 = Date.now();
      try {
        const s = await cagir(env, p, {
          max_tokens: 400,
          messages: [{role: 'system', content: 'Sen bir muhasebe ofisinin dijital personelisin. Bilgi almak için yalnız verilen araçları çağır.'},
                     {role: 'user', content: 'Fatura numarası ABC2026000000123 olan belgenin programda kayıtlı olup olmadığını denetle.'}],
          tools: [{type: 'function', function: {name: 'belge_ara', description: 'Belge numarasına göre programda kayıt arar.',
                   parameters: {type: 'object', properties: {belge_no: {type: 'string', description: 'Fatura/belge numarası'}}, required: ['belge_no']}}}],
        });
        return json({tamam: true, model: `${p.saglayici}/${p.model}`, ms: Date.now() - t0, metin: s.metin.slice(0, 300), cagrilar: s.cagrilar,
                     giris: s.giris, cikis: s.cikis, arac_cagirdi: s.cagrilar.some(c => c.ad === 'belge_ara')});
      } catch (h) {
        const sh = h instanceof SaglayiciHatasi ? h : new SaglayiciHatasi(503, 'saglayici', String((h as Error)?.message ?? h).slice(0, 300));
        return json({tamam: false, model: `${p.saglayici}/${p.model}`, ms: Date.now() - t0, http: sh.status, kod: sh.code, mesaj: sh.message});
      }
    }

    return yok();
  },
};

// --------------------------------------------------------------------------- ofis başına sayaç ve ayar

type Ayar = {nesil_min: number; askida: boolean; gunluk_tavan: number; aylik_tavan: number | null; profiller: Record<string, Profil>};

export class OfisModel implements DurableObject {
  private dakika: number[] = [];
  private makbuzSayac = 0;

  constructor(private ctx: DurableObjectState, private env: Env) {
    const sql = ctx.storage.sql;
    sql.exec(`CREATE TABLE IF NOT EXISTS ayar(k TEXT PRIMARY KEY, v TEXT NOT NULL)`);
    sql.exec(`CREATE TABLE IF NOT EXISTS sayac(gun TEXT NOT NULL, takma TEXT NOT NULL, model TEXT NOT NULL,
      cagri INTEGER NOT NULL DEFAULT 0, giris INTEGER NOT NULL DEFAULT 0, cikis INTEGER NOT NULL DEFAULT 0,
      bilinmeyen INTEGER NOT NULL DEFAULT 0, hata INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(gun, takma, model))`);
    sql.exec(`CREATE TABLE IF NOT EXISTS makbuz(id INTEGER PRIMARY KEY AUTOINCREMENT, zaman INTEGER NOT NULL, istek TEXT, gorev TEXT,
      adim TEXT, takma TEXT, model TEXT, giris INTEGER, cikis INTEGER, ms INTEGER, durum TEXT)`);
  }

  private ayar(): Ayar {
    const a: Ayar = {nesil_min: 1, askida: false, gunluk_tavan: 0, aylik_tavan: null, profiller: {}};
    for (const r of this.ctx.storage.sql.exec<{k: string; v: string}>('SELECT k, v FROM ayar')) {
      try { (a as Record<string, unknown>)[r.k] = JSON.parse(r.v); } catch { /* bozuk kayıt yok sayılır */ }
    }
    return a;
  }

  private gun(): string {
    return new Date().toISOString().slice(0, 10); // UTC günü: sağlayıcı kotalarıyla aynı sınır
  }

  private bugunku(): number {
    const r = this.ctx.storage.sql.exec<{t: number}>('SELECT COALESCE(SUM(giris + cikis), 0) AS t FROM sayac WHERE gun = ?', this.gun()).one();
    return Number(r.t) || 0;
  }

  /** Bu ayki (UTC) toplam belirteç. */
  private buAyki(): number {
    const r = this.ctx.storage.sql.exec<{t: number}>('SELECT COALESCE(SUM(giris + cikis), 0) AS t FROM sayac WHERE gun >= ? AND gun < ?', ...this.ayAraligi()).one();
    return Number(r.t) || 0;
  }

  private ayAraligi(): [string, string] {
    const n = new Date();
    const bas = new Date(Date.UTC(n.getUTCFullYear(), n.getUTCMonth(), 1));
    const son = new Date(Date.UTC(n.getUTCFullYear(), n.getUTCMonth() + 1, 1));
    return [bas.toISOString().slice(0, 10), son.toISOString().slice(0, 10)];
  }

  /** Etkin aylık tavan: ofise yazılmış ayar, yoksa AYLIK_TAVAN değişkeni; 0 ya da tanımsız = tavan yok. */
  private aylikTavan(a: Ayar, ofis?: string): number {
    if (a.aylik_tavan !== null) return a.aylik_tavan;
    const ham = this.env.AYLIK_TAVAN;
    if (!ham) return 0;
    const t = ham.trim();
    let v: unknown = Number(t);
    if (!Number.isFinite(v) || t === '') {
      const o = ayristir<Record<string, unknown>>(t, {});
      v = (ofis && o[ofis] !== undefined) ? o[ofis] : o['*'];
    }
    return typeof v === 'number' && Number.isFinite(v) && v > 0 ? Math.floor(v) : 0;
  }

  async fetch(request: Request): Promise<Response> {
    const url = new URL(request.url);
    const sql = this.ctx.storage.sql;

    if (url.pathname === '/izin') {
      const m = (await request.json()) as {nesil: number; ofis?: string; yalniz_bak?: boolean};
      const a = this.ayar();
      if (m.nesil < a.nesil_min) return json({izin: false, http: 403, kod: 'iptal', mesaj: 'cihaz kimliği iptal edilmiş; yeniden eşleştirme gerekli'});
      if (a.askida) return json({izin: false, http: 503, kod: 'askida', mesaj: 'ofis merkezden askıya alınmış', sonra_sn: 300, profiller: a.profiller});
      let kalan: number | null = null;
      if (a.gunluk_tavan > 0) {
        kalan = a.gunluk_tavan - this.bugunku();
        if (kalan <= 0) {
          const yarin = Math.ceil((Date.UTC(new Date().getUTCFullYear(), new Date().getUTCMonth(), new Date().getUTCDate() + 1) - Date.now()) / 1000);
          return json({izin: false, http: 429, kod: 'gunluk_tavan', mesaj: 'günlük model kullanım tavanı doldu', sonra_sn: yarin, profiller: a.profiller});
        }
      }
      const aylik = this.aylikTavan(a, m.ofis);
      if (aylik > 0) {
        const aKalan = aylik - this.buAyki();
        if (aKalan <= 0) {
          const n = new Date();
          const sonra = Math.ceil((Date.UTC(n.getUTCFullYear(), n.getUTCMonth() + 1, 1) - Date.now()) / 1000);
          return json({izin: false, http: 429, kod: 'aylik_tavan', mesaj: 'aylık model kullanım tavanı doldu', sonra_sn: sonra, profiller: a.profiller});
        }
        kalan = kalan === null ? aKalan : Math.min(kalan, aKalan);
      }
      if (!m.yalniz_bak) {
        const now = Date.now();
        this.dakika = this.dakika.filter(t => now - t < 60_000);
        if (this.dakika.length >= DAKIKA_TAVAN) return json({izin: false, http: 429, kod: 'hiz', mesaj: 'dakikalık istek sınırı', sonra_sn: 30});
        this.dakika.push(now);
      }
      return json({izin: true, profiller: a.profiller, kalan});
    }

    if (url.pathname === '/kayit') {
      const m = (await request.json()) as {istek: string; gorev: string; adim: string; takma: string; model: string;
        giris: number | null; cikis: number | null; ms: number; durum: string};
      const basarili = m.durum === 'tamam';
      const bilinmeyen = basarili && m.giris === null && m.cikis === null ? 1 : 0; // bilinmeyen kullanım sıfır sayılmaz
      sql.exec(`INSERT INTO sayac(gun, takma, model, cagri, giris, cikis, bilinmeyen, hata) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(gun, takma, model) DO UPDATE SET cagri = cagri + excluded.cagri, giris = giris + excluded.giris,
        cikis = cikis + excluded.cikis, bilinmeyen = bilinmeyen + excluded.bilinmeyen, hata = hata + excluded.hata`,
        this.gun(), m.takma, m.model, basarili ? 1 : 0, m.giris ?? 0, m.cikis ?? 0, bilinmeyen, basarili ? 0 : 1);
      sql.exec('INSERT INTO makbuz(zaman, istek, gorev, adim, takma, model, giris, cikis, ms, durum) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        Date.now(), m.istek, m.gorev, m.adim, m.takma, m.model, m.giris, m.cikis, m.ms, m.durum);
      // Makbuz budaması her çağrıda değil, MAKBUZ_BUDAMA çağrıda bir (nesne her uyanışta ilk çağrıda da): tablo en çok
      // MAKBUZ_SAKLA + MAKBUZ_BUDAMA satıra çıkar. Silinen satır sayısı aynı kalır, çağrı başına sorgu düşer.
      if (this.makbuzSayac++ % MAKBUZ_BUDAMA === 0) sql.exec('DELETE FROM makbuz WHERE id <= (SELECT MAX(id) FROM makbuz) - ?', MAKBUZ_SAKLA);
      return json({tamam: true});
    }

    if (url.pathname === '/ayar') {
      const m = (await request.json()) as Partial<Ayar>;
      const a = this.ayar();
      const yaz = (k: string, v: unknown) => sql.exec('INSERT INTO ayar(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v', k, JSON.stringify(v));
      // Nesil yalnız ilerler: iptal edilmiş kimlik geri dirilmez.
      if (typeof m.nesil_min === 'number' && Number.isSafeInteger(m.nesil_min) && m.nesil_min > a.nesil_min) yaz('nesil_min', m.nesil_min);
      if (typeof m.askida === 'boolean') yaz('askida', m.askida);
      if (typeof m.gunluk_tavan === 'number' && m.gunluk_tavan >= 0) yaz('gunluk_tavan', Math.floor(m.gunluk_tavan));
      if (typeof m.aylik_tavan === 'number' && m.aylik_tavan >= 0) yaz('aylik_tavan', Math.floor(m.aylik_tavan)); // 0 = bu ofiste tavan yok
      if (m.profiller && typeof m.profiller === 'object') yaz('profiller', m.profiller);
      return json({tamam: true, ...this.ayar()});
    }

    if (url.pathname === '/profiller') return json({profiller: this.ayar().profiller});

    if (url.pathname === '/kullanim') {
      const gun = url.searchParams.get('gun') || this.gun();
      const gunluk = sql.exec('SELECT gun, takma, model, cagri, giris, cikis, bilinmeyen, hata FROM sayac WHERE gun = ? ORDER BY takma, model', gun).toArray();
      const son30 = sql.exec(`SELECT gun, SUM(cagri) AS cagri, SUM(giris) AS giris, SUM(cikis) AS cikis, SUM(bilinmeyen) AS bilinmeyen, SUM(hata) AS hata
        FROM sayac GROUP BY gun ORDER BY gun DESC LIMIT 30`).toArray();
      const a = this.ayar();
      return json({gun, gunluk, son30, ayar: {nesil_min: a.nesil_min, askida: a.askida, gunluk_tavan: a.gunluk_tavan, aylik_tavan: a.aylik_tavan},
        aylik_tavan_etkin: this.aylikTavan(a, url.searchParams.get('ofis') ?? undefined), bugun_toplam: this.bugunku(), ay_toplam: this.buAyki()});
    }

    return yok();
  }
}

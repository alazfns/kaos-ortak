// Arayüz yardımcıları: DOM kurucu, simge, biçimleme, Türkçe adlar, onay penceresi, duyuru.
// Kullanıcıdan / ağdan gelen hiçbir metin innerHTML ile basılmaz: her şey textContent ile gider.

const SVG = 'http://www.w3.org/2000/svg';

/** h('div', {class: 'x', on: {click}}, ...çocuklar). Çocuk: metin, düğüm, dizi, null/false (atlanır). */
export function h(etiket, ozellik = {}, ...cocuklar) {
  const el = document.createElement(etiket);
  for (const [k, v] of Object.entries(ozellik ?? {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k === 'on') for (const [olay, f] of Object.entries(v)) el.addEventListener(olay, f);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else if (k in el && typeof v !== 'string') el[k] = v;
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  ekle(el, cocuklar);
  return el;
}

function ekle(el, cocuklar) {
  for (const c of cocuklar) {
    if (c === null || c === undefined || c === false) continue;
    if (Array.isArray(c)) ekle(el, c);
    else el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}

/** Bir düğümün çocuklarını h() ile aynı kuralla değiştirir (null/false atlanır, dizi açılır).
 *  Tarayıcının kendi replaceChildren'ı null'u "null" yazısı olarak basar; koşullu çocuk varsa bu kullanılır. */
export function doldur(el, ...cocuklar) {
  const parca = document.createDocumentFragment();
  ekle(parca, cocuklar);
  el.replaceChildren(parca);
  return el;
}

/** Satır içi SVG simge (ikonlar.svg içindeki sembol). Süs simgesi: ekran okuyucudan gizli. */
export function ik(ad, sinif = '') {
  const s = document.createElementNS(SVG, 'svg');
  s.setAttribute('class', `ik ${sinif}`.trim());
  s.setAttribute('aria-hidden', 'true');
  s.setAttribute('focusable', 'false');
  const u = document.createElementNS(SVG, 'use');
  u.setAttribute('href', `/ikonlar.svg#${ad}`);
  s.append(u);
  return s;
}

// ------------------------------------------------------------ biçimleme

const sayiB = new Intl.NumberFormat('tr-TR');
const saatB = new Intl.DateTimeFormat('tr-TR', {hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: 'Europe/Istanbul'});
const kisaSaatB = new Intl.DateTimeFormat('tr-TR', {hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Istanbul'});
const tarihB = new Intl.DateTimeFormat('tr-TR', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Istanbul'});
const gunB = new Intl.DateTimeFormat('tr-TR', {weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC'});

export const sayi = n => (n === null || n === undefined || !Number.isFinite(n) ? '—' : sayiB.format(n));
export const saat = sn => (sn ? saatB.format(sn * 1000) : '—');
export const kisaSaat = sn => (sn ? kisaSaatB.format(sn * 1000) : '—');
export const tarihSaat = sn => (sn ? tarihB.format(sn * 1000) : '—');
export const gunAdi = gun => gunB.format(new Date(`${gun}T00:00:00Z`));
export const simdi = () => Math.floor(Date.now() / 1000);

/** "az önce", "4 dk önce", "2 sa önce", "3 gün önce". */
export function goreli(sn, t = simdi()) {
  if (!sn) return 'hiç';
  const f = Math.max(0, t - sn);
  if (f < 10) return 'az önce';
  if (f < 60) return `${f} sn önce`;
  if (f < 3600) return `${Math.floor(f / 60)} dk önce`;
  if (f < 86400) return `${Math.floor(f / 3600)} sa önce`;
  return `${Math.floor(f / 86400)} gün önce`;
}

/** Süre: "45 sn", "3 dk 12 sn", "1 sa 05 dk". */
export function sure(f) {
  if (f === null || f === undefined || !Number.isFinite(f) || f < 0) return '—';
  f = Math.floor(f);
  if (f < 60) return `${f} sn`;
  if (f < 3600) return `${Math.floor(f / 60)} dk ${String(f % 60).padStart(2, '0')} sn`;
  if (f < 86400) return `${Math.floor(f / 3600)} sa ${String(Math.floor((f % 3600) / 60)).padStart(2, '0')} dk`;
  return `${Math.floor(f / 86400)} gün ${Math.floor((f % 86400) / 3600)} sa`;
}

/** Geri sayım: "14:32". */
export function geriSayim(f) {
  f = Math.max(0, Math.floor(f));
  // Kurulum bağlantısı 30 gün geçerli: uzun sürede gün/saat, son saatte dakika:saniye.
  if (f >= 86400) return `${Math.floor(f / 86400)} gün ${Math.floor((f % 86400) / 3600)} sa`;
  if (f >= 3600) return `${Math.floor(f / 3600)} sa ${Math.floor((f % 3600) / 60)} dk`;
  return `${Math.floor(f / 60)}:${String(f % 60).padStart(2, '0')}`;
}

// ------------------------------------------------------------ Türkçe adlar
// ton: iyi | uyari | kotu | bekle | notr | bilinmiyor  (renk + şekil + metin birlikte)

export const GOREV_DURUM = {
  received: {ad: 'Alındı', ton: 'notr'},
  accepted: {ad: 'Kabul edildi', ton: 'iyi'},
  running: {ad: 'Çalışıyor', ton: 'iyi'},
  waiting_information: {ad: 'Bilgi bekliyor', ton: 'bekle'},
  waiting_external: {ad: 'Dış yanıt bekliyor', ton: 'bekle'},
  paused_by_user: {ad: 'Bekletildi', ton: 'notr'},
  verification_required: {ad: 'Doğrulama gerekiyor', ton: 'uyari'},
  stuck: {ad: 'Takıldı', ton: 'kotu'},
  cancelled: {ad: 'İptal edildi', ton: 'bilinmiyor'},
  completed: {ad: 'Tamamlandı', ton: 'tamam'},
  partially_completed: {ad: 'Kısmen tamamlandı', ton: 'uyari'},
};
export const BITMIS = new Set(['cancelled', 'completed', 'partially_completed']);
export const gorevDurum = d => GOREV_DURUM[d] ?? {ad: d ? `Bilinmeyen durum (${d})` : 'Durum bilinmiyor', ton: 'bilinmiyor'};

export const ARAC_HAL = {
  completed: {ad: 'Tamamlandı', ton: 'tamam', ik: 'tik'},
  in_progress: {ad: 'Sürüyor', ton: 'iyi', ik: 'saat'},
  retryable_error: {ad: 'Yeniden denenecek', ton: 'bekle', ik: 'yenile'},
  blocked: {ad: 'Engellendi', ton: 'kotu', ik: 'engel'},
  outcome_unknown: {ad: 'Sonuç belirsiz', ton: 'uyari', ik: 'soru'},
};
export const aracHal = x => ARAC_HAL[x] ?? {ad: 'Bilinmiyor', ton: 'bilinmiyor', ik: 'soru'};

export const KALEM = [
  ['1', 'Araştırılacak'],
  ['2', 'Uygulanacak'],
  ['3', 'Dış bilgi bekliyor'],
  ['4', 'Yetkilide'],
  ['5', 'Tamamlandı'],
  ['6', 'İnceleme açık'],
];

export const KAYNAK = {model: 'Model', recete: 'Reçete', yoklama: 'Yoklama'};

export const DURUM_ADI = {
  kapi: {bagli: ['Bağlı', 'iyi'], kopuk: ['Kopuk', 'kotu']},
  whatsapp: {hazir: ['Hazır', 'iyi'], qr: ['QR bekliyor', 'uyari'], kapali: ['Kapalı', 'kotu'], yok: ['Kurulu değil', 'notr']},
  muhasebe: {hazir: ['Oturum açık', 'iyi'], oturum_yok: ['Oturum yok', 'uyari'], bilinmiyor: ['Bilinmiyor', 'bilinmiyor']},
  model: {hazir: ['Hazır', 'iyi'], hata: ['Hata', 'kotu'], bilinmiyor: ['Bilinmiyor', 'bilinmiyor']},
  personel: {calisiyor: ['Çalışıyor', 'iyi'], durduruldu: ['Durduruldu', 'uyari']},
  masaustu: {var: ['Oturum açık', 'iyi'], yok: ['Masaüstü yok', 'uyari']},
};
export const PROGRAM = {luca: 'Luca', eta: 'ETA'};

export const KOMUT_ADI = {
  ofis_durdur: 'Personeli durdur',
  ofis_devam: 'Devam ettir',
  gorev_duraklat: 'Beklet',
  gorev_devam: 'Devam',
  gorev_iptal: 'İptal',
  tani: 'Tanı',
  tetikci_ac: 'Tetikçiyi aç',
  tetikci_kapat: 'Tetikçiyi kapat',
  gorev_tetikle: 'Şimdi tetikle',
  ekran_izin_ac: 'Ekran iznini aç',
  ekran_izin_kapat: 'Ekran iznini kapat',
};

export const KOMUT_DURUM = {
  bekliyor: {ad: 'Bekliyor', ton: 'notr', sira: 0},
  iletildi: {ad: 'İletildi', ton: 'iyi', sira: 1},
  uygulandi: {ad: 'Uygulandı', ton: 'tamam', sira: 2},
  reddedildi: {ad: 'Reddedildi', ton: 'kotu', sira: 2},
  iletilemedi: {ad: 'İletilemedi', ton: 'kotu', sira: 2},
};

export const ISLEM_ADI = {
  esleme: 'Cihaz eşleştirildi',
  cihaz_iptal: 'Cihaz kimliği iptal edildi',
  askiya_alma: 'Ofis askıya alındı',
  askidan_cikarma: 'Ofis askıdan çıkarıldı',
};

// ------------------------------------------------------------ bileşen parçaları

/** Durum rozeti: renk + şekil (nokta biçimi tona göre) + metin. */
export function rozet(metin, ton = 'notr', ek = '') {
  return h('span', {class: `rozet ton-${ton} ${ek}`.trim()}, h('span', {class: 'isaret', 'aria-hidden': 'true'}), metin);
}

/** Süre/yakınlık metni zamanlayıcıyla kendiliğinden tazelenir. */
export function goreliZaman(sn, onEk = '') {
  return h('time', {
    class: 'goreli',
    datetime: sn ? new Date(sn * 1000).toISOString() : undefined,
    title: sn ? tarihSaat(sn) : undefined,
    dataset: {goreli: String(sn ?? ''), onek: onEk},
    text: onEk + goreli(sn),
  });
}

/** Kalan süre metni (eşleştirme kodu); zamanlayıcı her saniye tazeler. */
export function kalanSure(bitis) {
  const k = bitis - simdi();
  return h('span', {class: 'sayi geri-sayim', dataset: {bitis: String(bitis)}, text: k > 0 ? geriSayim(k) : 'süresi doldu'});
}

export function gecenSure(baslangic, bitis = null) {
  return h('span', {class: 'gecen sayi', dataset: {bas: String(baslangic ?? ''), bit: String(bitis ?? '')}, text: sure((bitis ?? simdi()) - baslangic)});
}

/** Saniyede bir yalnız ekrandaki süre metinlerini tazeler (ağ isteği yok). Sekme gizliyken durur. */
export function zamanlayiciBaslat() {
  const tazele = () => {
    if (document.hidden) return;
    const t = simdi();
    for (const el of document.querySelectorAll('[data-goreli]')) {
      const sn = Number(el.dataset.goreli) || null;
      const m = (el.dataset.onek ?? '') + goreli(sn, t);
      if (el.textContent !== m) el.textContent = m;
    }
    for (const el of document.querySelectorAll('[data-bas]')) {
      const b = Number(el.dataset.bas);
      if (!b) continue;
      const m = sure((Number(el.dataset.bit) || t) - b);
      if (el.textContent !== m) el.textContent = m;
    }
    for (const el of document.querySelectorAll('[data-bitis]')) {
      const kalan = Number(el.dataset.bitis) - t;
      const m = kalan > 0 ? geriSayim(kalan) : 'süresi doldu';
      if (el.textContent !== m) el.textContent = m;
      el.classList.toggle('doldu', kalan <= 0);
    }
  };
  setInterval(tazele, 1000);
  document.addEventListener('visibilitychange', tazele);
}

// ------------------------------------------------------------ onay penceresi ve duyuru

/** Erişilebilir onay: <dialog> + showModal (odak tuzağı ve Esc tarayıcıdan). */
export function onayla({baslik, metin, onay = 'Onayla', vazgec = 'Vazgeç', tehlike = false}) {
  return new Promise(coz => {
    const d = h('dialog', {class: 'pencere', 'aria-labelledby': 'onay-baslik'},
      h('form', {method: 'dialog'},
        h('h2', {id: 'onay-baslik', text: baslik}),
        (Array.isArray(metin) ? metin : [metin]).map(p => h('p', {text: p})),
        h('div', {class: 'pencere-dugmeler'},
          h('button', {value: 'hayir', class: 'dugme ikincil', text: vazgec, autofocus: true}),
          h('button', {value: 'evet', class: `dugme ${tehlike ? 'tehlike' : 'birincil'}`, text: onay}),
        ),
      ),
    );
    // Karar düğme tıklanır tıklanmaz verilir. Chromium `close` olayını bir sonraki çizim karesinde
    // yollar; kare üretilmeyen (gizli, örtülü) pencerede yalnız ona güvenilirse onay askıda kalır.
    let bitti = false;
    const bitir = evet => {
      if (bitti) return;
      bitti = true;
      if (d.open) d.close();
      d.remove();
      coz(evet);
    };
    d.querySelector('form').addEventListener('submit', e => {
      e.preventDefault();
      bitir(e.submitter?.value === 'evet');
    });
    d.addEventListener('cancel', e => {
      e.preventDefault();
      bitir(false);
    });
    d.addEventListener('close', () => bitir(d.returnValue === 'evet'));
    document.body.append(d);
    d.showModal();
  });
}

/** İçerik penceresi (eşleştirme kodu gibi). Kapanınca çağıran odağı geri alır. */
export function pencere(baslik, govde, {genis = false} = {}) {
  const once = document.activeElement;
  const d = h('dialog', {class: `pencere ${genis ? 'genis' : ''}`, 'aria-labelledby': 'pencere-baslik'},
    h('div', {class: 'pencere-ust'},
      h('h2', {id: 'pencere-baslik', text: baslik}),
      h('button', {class: 'dugme simge-dugme', type: 'button', 'aria-label': 'Kapat', on: {click: () => d.close()}}, ik('kapat')),
    ),
    govde,
  );
  d.addEventListener('close', () => {
    d.remove();
    if (once instanceof HTMLElement) once.focus();
  });
  document.body.append(d);
  d.showModal();
  return d;
}

export function duyur(metin) {
  const el = document.getElementById('duyuru');
  if (!el) return;
  el.textContent = '';
  setTimeout(() => (el.textContent = metin), 50);
}

export async function kopyala(metin, dugme) {
  let tamam = false;
  try {
    await navigator.clipboard.writeText(metin);
    tamam = true;
  } catch {
    tamam = false;
  }
  if (dugme) {
    const eski = dugme.querySelector('.etiket')?.textContent;
    const et = dugme.querySelector('.etiket');
    if (et) et.textContent = tamam ? 'Kopyalandı' : 'Kopyalanamadı: elle seçin';
    setTimeout(() => et && eski && (et.textContent = eski), 2000);
  }
  duyur(tamam ? 'Panoya kopyalandı' : 'Kopyalanamadı');
  return tamam;
}

/** Hata kutusu: ne oldu + ne yapılabilir. */
export function hataKutusu(baslik, metin, eylem) {
  return h('div', {class: 'bos-durum hata', role: 'alert'},
    ik('uyari', 'buyuk'),
    h('h2', {text: baslik}),
    metin && h('p', {text: metin}),
    eylem,
  );
}

export function bosDurum(simge, baslik, metin, eylem) {
  return h('div', {class: 'bos-durum'}, ik(simge, 'buyuk'), h('h3', {text: baslik}), metin && h('p', {text: metin}), eylem);
}

export function yukleniyor(metin = 'Yükleniyor') {
  return h('div', {class: 'yukleniyor', role: 'status'}, h('span', {class: 'yuk-cizgi', 'aria-hidden': 'true'}), metin);
}

/** Yeniden çizimde klavye odağını korur: odaktaki öğenin data-odak anahtarı yeni düğümde aranır. */
export function odakKoru(kap, ciz) {
  const a = document.activeElement;
  const anahtar = a instanceof HTMLElement && kap.contains(a) ? a.dataset.odak : null;
  ciz();
  if (anahtar) kap.querySelector(`[data-odak="${CSS.escape(anahtar)}"]`)?.focus({preventScroll: true});
}

/** role=tablist için ok tuşlarıyla gezinme. */
export function sekmeKlavyesi(liste) {
  liste.addEventListener('keydown', e => {
    const sekmeler = [...liste.querySelectorAll('[role=tab]')];
    const i = sekmeler.indexOf(document.activeElement);
    if (i < 0) return;
    let j = null;
    if (e.key === 'ArrowRight') j = (i + 1) % sekmeler.length;
    if (e.key === 'ArrowLeft') j = (i - 1 + sekmeler.length) % sekmeler.length;
    if (e.key === 'Home') j = 0;
    if (e.key === 'End') j = sekmeler.length - 1;
    if (j === null) return;
    e.preventDefault();
    sekmeler[j].focus();
    sekmeler[j].click();
  });
}

// Ofis durumlarının yorumu. Her durum ayrı okunur; biri ötekinin kanıtı sayılmaz.
// Kalp atışı bayatsa (çevrimiçi eşiği aşıldıysa) kalpten gelen bilgi "Bilinmiyor" yazılır, son bilinen değer ipucunda durur.

import {DURUM_ADI, goreli, simdi, h, rozet, pencere, kopyala, ik, kalanSure} from './ui.js';

export const CEVRIMICI_SN = 11 * 60;

export function kalpTaze(sonKalp, t = simdi(), esik = CEVRIMICI_SN) {
  return !!sonKalp && t - sonKalp <= esik;
}

/** Ofisin kendisi: askıda / eşleşmedi / iptal / hiç bağlanmadı / çevrimiçi / çevrimdışı. */
export function ofisDurumu({son_kalp, nesil, nesil_min, askida}, t = simdi(), esik = CEVRIMICI_SN) {
  if (askida) return {metin: 'Askıda', ton: 'uyari', ipucu: 'Kapı ve model geçidi bu ofisi reddeder.'};
  if (!nesil) return {metin: 'Eşleşmedi', ton: 'bilinmiyor', ipucu: 'Ofis servisi henüz eşleştirme kodunu kullanmadı.'};
  if (nesil < (nesil_min ?? 1)) return {metin: 'Cihaz iptal edildi', ton: 'kotu', ipucu: 'Yeni eşleştirme kodu gerekiyor.'};
  if (!son_kalp) return {metin: 'Henüz bağlanmadı', ton: 'bilinmiyor', ipucu: 'Eşleşti ama kalp atışı gelmedi.'};
  if (kalpTaze(son_kalp, t, esik)) return {metin: 'Çevrimiçi', ton: 'iyi', ipucu: `Son kalp atışı ${goreli(son_kalp, t)}`};
  return {metin: 'Çevrimdışı', ton: 'kotu', ipucu: `Son kalp atışı ${goreli(son_kalp, t)}`};
}

/** Kalp atışıyla bildirilen tek bileşen (whatsapp, muhasebe, model, personel, kapi). */
export function bilesenDurumu(alan, deger, sonKalp, t = simdi(), esik = CEVRIMICI_SN) {
  if (deger === undefined || deger === null) return {metin: 'Bilinmiyor', ton: 'bilinmiyor', ipucu: 'Ofis bu bilgiyi bildirmedi.'};
  const [ad, ton] = DURUM_ADI[alan]?.[deger] ?? ['Bilinmiyor', 'bilinmiyor'];
  if (!kalpTaze(sonKalp, t, esik)) {
    return {metin: 'Bilinmiyor', ton: 'bilinmiyor', ipucu: sonKalp ? `Son bilgi (${goreli(sonKalp, t)}): ${ad}` : 'Kalp atışı yok.'};
  }
  return {metin: ad, ton, ipucu: `Kalp atışına göre (${goreli(sonKalp, t)})`};
}

/** Ofis listesi ve durum şeridi için ortak gösterge dizisi. */
export function gostergeler(o, t = simdi(), esik = CEVRIMICI_SN) {
  const d = o.durum ?? {};
  const sk = o.son_kalp;
  const muh = bilesenDurumu('muhasebe', d.muhasebe?.durum, sk, t, esik);
  return [
    {anahtar: 'kapi', etiket: 'Kapı', ...bilesenDurumu('kapi', d.kapi, sk, t, esik)},
    {anahtar: 'whatsapp', etiket: 'WhatsApp', ...bilesenDurumu('whatsapp', d.whatsapp, sk, t, esik)},
    {anahtar: 'muhasebe', etiket: d.muhasebe?.program ? `Muhasebe (${d.muhasebe.program})` : 'Muhasebe', ...muh},
    {anahtar: 'model', etiket: 'Model', ...bilesenDurumu('model', d.model, sk, t, esik)},
    {anahtar: 'personel', etiket: 'Personel', ...bilesenDurumu('personel', d.personel, sk, t, esik)},
  ];
}

/** Eşleştirme kodu penceresi: kod, kalan süre, kopyalanabilir kurulum komutu. */
export function eslemeGoster(esleme, ofisAd, {sonra} = {}) {
  const komutKutusu = h('pre', {class: 'komut-satiri', tabindex: '0', 'aria-label': 'Kurulum komutu'}, h('code', {text: esleme.komut}));
  const kopyaDugme = h('button', {type: 'button', class: 'dugme birincil', on: {click: e => kopyala(esleme.komut, e.currentTarget)}}, ik('kopyala'), h('span', {class: 'etiket', text: 'Komutu kopyala'}));
  const kodDugme = h('button', {type: 'button', class: 'dugme ikincil', on: {click: e => kopyala(esleme.kod, e.currentTarget)}}, ik('kopyala'), h('span', {class: 'etiket', text: 'Yalnız kodu kopyala'}));
  const govde = h('div', {class: 'esleme'},
    h('p', {class: 'soluk', text: `${ofisAd} için ofis bilgisayarında PowerShell'i açıp bu tek satırı yapıştırın. Kodu indirir, ofisi eşler ve servisi başlatır; pencere açık kaldıkça servis çalışır. Gereken tek şey Python 3.11+.`}),
    komutKutusu,
    h('div', {class: 'esleme-kod-satiri'},
      h('div', {},
        h('div', {class: 'kucuk-baslik', text: 'Eşleştirme kodu'}),
        h('div', {class: 'esleme-kod sayi', text: esleme.kod, 'aria-label': `Kod ${esleme.kod.split('').join(' ')}`}),
      ),
      h('div', {class: 'esleme-sure'},
        h('div', {class: 'kucuk-baslik', text: 'Kalan süre'}),
        h('div', {class: 'esleme-kalan'}, kalanSure(esleme.bitis)),
      ),
    ),
    h('ul', {class: 'bilgi-listesi'},
      h('li', {text: 'Kod bir kez kullanılır ve 1 saat geçerlidir. Bu pencere kapanınca kod bir daha gösterilmez.'}),
      h('li', {text: 'Yeni kod üretilirse bu kod geçersiz olur.'}),
      h('li', {text: 'Bu kod WhatsApp QR kodu değildir.'}),
    ),
    h('div', {class: 'pencere-dugmeler'}, kodDugme, kopyaDugme),
  );
  const d = pencere('Eşleştirme kodu', govde, {genis: true});
  if (sonra) d.addEventListener('close', sonra);
  return d;
}

export function gostergeRozeti(g) {
  return rozet(g.metin, g.ton);
}

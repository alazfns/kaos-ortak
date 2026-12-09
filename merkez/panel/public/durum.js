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

/**
 * Tam kurulum paketi kutusu. Paket kişiye ve ofise özel değildir (içinde kod ya da anahtar yoktur); panel yayınına
 * `python kurulum/paketle.py --panele` ile eklenir. Eklenmemişse kutu bunu söyler, indirme düğmesi göstermez.
 */
export function kurulumPaketi({kod = null} = {}) {
  const kutu = h('div', {class: 'kurulum-paketi'}, h('p', {class: 'soluk kucuk', text: 'Kurulum paketi denetleniyor…'}));
  const adimlar = h('ol', {class: 'bilgi-listesi'},
    h('li', {text: 'Paketi ofis bilgisayarına indirin (ya da bellekle götürün) ve zip dosyasına sağ tıklayıp "Tümünü ayıkla" deyin.'}),
    h('li', {text: 'Açılan klasördeki KUR dosyasına çift tıklayın. Yönetici olarak çalıştırmak gerekmez; Windows onay isteyince "Evet" deyin.'}),
    h('li', {text: kod ? `Kurulum kodu olarak ${kod} yazın ve "Kurulumu başlat" deyin.` : 'Bu ofis için üretilen eşleştirme kodunu yazın ve "Kurulumu başlat" deyin.'}),
    h('li', {text: 'Paket çalışma ortamını (Python), programı, Windows izinlerini ve otomatik başlatmayı kendisi kurar; internetten başka bir şey indirmez. Sonunda kurulum raporu açılır.'}));
  fetch('/indir/paket.json', {cache: 'no-store'}).then(r => (r.ok ? r.json() : null)).catch(() => null).then(p => {
    if (!p || typeof p.dosya !== 'string' || !/^[A-Za-z0-9._-]+\.zip$/.test(p.dosya)) {
      kutu.replaceChildren(h('p', {class: 'bilgi-satir'}, ik('uyari'),
        h('span', {text: 'Bu panel yayınına kurulum paketi eklenmemiş. Paketi üretip paneli yeniden yayınlayın (kurulum/README.md) ya da aşağıdaki tek dosyalık kurulumu kullanın.'})));
      return;
    }
    const mb = typeof p.boyut === 'number' ? `${(p.boyut / 1048576).toFixed(1).replace('.', ',')} MB` : '';
    kutu.replaceChildren(
      h('div', {class: 'pencere-dugmeler'},
        h('a', {class: 'dugme birincil', href: `/indir/${p.dosya}`, download: p.dosya}, ik('asagi'), h('span', {class: 'etiket', text: `Kurulum paketini indir${mb ? ` (${mb})` : ''}`}))),
      h('p', {class: 'soluk kucuk'},
        h('span', {text: `Sürüm ${p.surum ?? '?'} · kaynak ${p.commit ?? '?'}`}),
        typeof p.sha256 === 'string' ? h('span', {text: ' · SHA-256 '}) : null,
        typeof p.sha256 === 'string' ? h('code', {class: 'kucuk', text: p.sha256}) : null),
      adimlar);
  });
  return kutu;
}

/** Eşleştirme kodu penceresi: kod, kalan süre, kopyalanabilir kurulum komutu. */
export function eslemeGoster(esleme, ofisAd, {sonra} = {}) {
  // Asıl yol: kodu gömülü kurulum dosyası. Bağlantı WhatsApp'tan ofise gönderilir; ofiste açılıp çift tıklanır.
  const indirDugme = h('a', {class: 'dugme birincil', href: esleme.indir, download: 'KAOS-Kurulum.cmd'}, ik('asagi'), h('span', {class: 'etiket', text: 'Kurulum dosyasını indir'}));
  const baglantiDugme = h('button', {type: 'button', class: 'dugme ikincil', on: {click: e => kopyala(esleme.indir, e.currentTarget)}}, ik('kopyala'), h('span', {class: 'etiket', text: 'Bağlantıyı kopyala'}));
  const komutKutusu = h('pre', {class: 'komut-satiri', tabindex: '0', 'aria-label': 'Kurulum komutu'}, h('code', {text: esleme.komut}));
  const kopyaDugme = h('button', {type: 'button', class: 'dugme ikincil', on: {click: e => kopyala(esleme.komut, e.currentTarget)}}, ik('kopyala'), h('span', {class: 'etiket', text: 'Komutu kopyala'}));
  const govde = h('div', {class: 'esleme'},
    h('p', {class: 'soluk', text: `${ofisAd} için kurulum kodu üretildi. Sahada önerilen yol tam kurulum paketidir: her şey paketin içindedir, kurulum sırasında yalnız bu kod girilir.`}),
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
    h('h3', {class: 'kucuk-baslik', text: 'Tam kurulum paketi (önerilen)'}),
    kurulumPaketi({kod: esleme.kod}),
    h('h3', {class: 'kucuk-baslik', text: 'Uzaktan: tek dosyalık kurulum'}),
    h('p', {class: 'soluk kucuk', text: 'Ofise gidemiyorsanız bağlantıyı ofisteki bilgisayara gönderin (WhatsApp yeterli). Orada bağlantı açılır, inen KAOS-Kurulum dosyasına çift tıklanır; kod dosyanın içindedir. Bu yol Python kurulumunu ve programı internetten indirir, Windows izinlerini ayarlamaz.'}),
    h('div', {class: 'pencere-dugmeler'}, baglantiDugme, indirDugme),
    h('ul', {class: 'bilgi-listesi'},
      h('li', {text: 'Bağlantı ve kod bir kez kullanılır, 30 gün geçerlidir. Yeni kod üretilirse eskisi geçersiz olur. Bu pencere kapanınca bir daha gösterilmez.'}),
      h('li', {text: 'Tarayıcı ya da Windows "bu dosya zararlı olabilir / Windows bilgisayarınızı korudu" diyebilir: "Sakla" ve "Ek bilgi → Yine de çalıştır" seçilir.'}),
      h('li', {text: 'Yeni kod üretilirse bu bağlantı geçersiz olur.'}),
    ),
    h('details', {class: 'esleme-elle'},
      h('summary', {text: 'Bilen biri için: PowerShell komutu'}),
      komutKutusu,
      h('div', {class: 'pencere-dugmeler'}, kopyaDugme)),
  );
  const d = pencere('Ofisi bağla', govde, {genis: true});
  if (sonra) d.addEventListener('close', sonra);
  return d;
}

export function gostergeRozeti(g) {
  return rozet(g.metin, g.ton);
}

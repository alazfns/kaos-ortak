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
 * Elle kurulum için tam paket kutusu (ikinci yol). Paket kişiye ve ofise özel değildir (içinde kod ya da anahtar yoktur);
 * panel yayınına `python kurulum/paketle.py --panele` ile eklenir. Eklenmemişse kutu bunu söyler.
 */
export function kurulumPaketi({kod = null} = {}) {
  const kutu = h('div', {class: 'kurulum-paketi'}, h('p', {class: 'soluk kucuk', text: 'Kurulum paketi denetleniyor…'}));
  const adimlar = h('ol', {class: 'bilgi-listesi'},
    h('li', {text: 'Zip dosyasına sağ tıklayıp "Tümünü ayıkla" deyin, açılan klasördeki KUR dosyasına çift tıklayın.'}),
    h('li', {text: kod ? `Kurulum kodu olarak ${kod} yazın ve "Kurulumu başlat" deyin.` : 'Bu ofis için üretilen eşleştirme kodunu yazın ve "Kurulumu başlat" deyin.'}));
  fetch('/indir/paket.json', {cache: 'no-store'}).then(r => (r.ok ? r.json() : null)).catch(() => null).then(p => {
    if (!p || typeof p.dosya !== 'string' || !/^[A-Za-z0-9._-]+\.zip$/.test(p.dosya)) {
      kutu.replaceChildren(h('p', {class: 'bilgi-satir'}, ik('uyari'),
        h('span', {text: 'Bu panel yayınına kurulum paketi eklenmemiş. Paketi üretip paneli yeniden yayınlayın (kurulum/README.md).'})));
      return;
    }
    const mb = typeof p.boyut === 'number' ? `${(p.boyut / 1048576).toFixed(1).replace('.', ',')} MB` : '';
    kutu.replaceChildren(
      h('div', {class: 'pencere-dugmeler'},
        h('a', {class: 'dugme ikincil', href: `/indir/${p.dosya}`, download: p.dosya}, ik('asagi'), h('span', {class: 'etiket', text: `Paketi indir${mb ? ` (${mb})` : ''}`}))),
      h('p', {class: 'soluk kucuk'},
        h('span', {text: `Sürüm ${p.surum ?? '?'} · kaynak ${p.commit ?? '?'}`}),
        typeof p.sha256 === 'string' ? h('span', {text: ' · SHA-256 '}) : null,
        typeof p.sha256 === 'string' ? h('code', {class: 'kucuk', text: p.sha256}) : null),
      adimlar);
  });
  return kutu;
}

/** Yayındaki kurulum paketinin sürüm satırı (yoksa uyarı). "Bu bilgisayara kur" düğmesinin altında gösterilir. */
export function paketSurumu() {
  const satir = h('p', {class: 'soluk kucuk', text: 'Kurulum paketi denetleniyor…'});
  fetch('/indir/paket.json', {cache: 'no-store'}).then(r => (r.ok ? r.json() : null)).catch(() => null).then(p => {
    if (!p || typeof p.dosya !== 'string') {
      satir.textContent = 'Bu panel yayınında kurulum paketi yok: dosya Python ve programı internetten kuran eski yolla çalışır.';
      return;
    }
    const mb = typeof p.boyut === 'number' ? `, ${(p.boyut / 1048576).toFixed(1).replace('.', ',')} MB` : '';
    satir.textContent = `Kurulum paketi: sürüm ${p.surum ?? '?'} (kaynak ${p.commit ?? '?'}${mb}). Dosya paketi bu panelden kendisi indirir.`;
  });
  return satir;
}

/** Panelden kopyalanıp Windows'un "Çalıştır" kutusuna yapıştırılan tek satırlık kurulum komutu (dosya indirmez). */
export function kurulumKomutu(esleme) {
  return `powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; iex (irm '${esleme.indir}/ps')"`;
}

/**
 * Eşleştirme penceresi. Asıl yol: panel kurulum yapılacak bilgisayarda açılır, kurulum komutu kopyalanır, Windows + R ile çalıştırılır.
 * Komut kodu taşır ve paketi panelden indirir: kod elle yazılmaz, paket elden ya da bellekle taşınmaz, diske dosya inmez
 * (tarayıcı uyarısı, SmartScreen ve Windows 11 Akıllı Uygulama Denetimi devreye girmez).
 */
export function eslemeGoster(esleme, ofisAd, {sonra} = {}) {
  const komut = kurulumKomutu(esleme);
  const komutDugme = h('button', {type: 'button', class: 'dugme birincil', on: {click: e => kopyala(komut, e.currentTarget)}}, ik('kopyala'), h('span', {class: 'etiket', text: 'Kurulum komutunu kopyala'}));
  const komutKutusu = h('pre', {class: 'komut-satiri', tabindex: '0', 'aria-label': 'Kurulum komutu'}, h('code', {text: komut}));
  const indirDugme = h('a', {class: 'dugme ikincil', href: esleme.indir, download: 'DENK-KAOS-Kurulum.cmd'}, ik('asagi'), h('span', {class: 'etiket', text: 'Kurulum dosyasını indir'}));
  const govde = h('div', {class: 'esleme'},
    h('p', {class: 'soluk', text: `${ofisAd} için kurulum hazır. Bu paneli kurulum yapılacak bilgisayarda açtıysanız üç adım kaldı.`}),
    h('div', {class: 'pencere-dugmeler'}, komutDugme),
    paketSurumu(),
    h('ol', {class: 'bilgi-listesi'},
      h('li', {text: '"Kurulum komutunu kopyala" deyin.'}),
      h('li', {text: 'Klavyede Windows tuşu + R\'ye basın. Açılan "Çalıştır" kutusuna Ctrl + V ile yapıştırıp Enter\'a basın.'}),
      h('li', {text: 'Kurulum penceresi açılır ve kendiliğinden başlar: kod yazmak, paket taşımak gerekmez. Windows yönetici onayı isterse "Evet" deyin.'}),
      h('li', {text: 'Yaklaşık bir dakikada biter; panel bu ofisin sayfasında açılır, ofis "Çevrimiçi" görünür.'})),
    h('p', {class: 'soluk kucuk', text: 'Bu yolda bilgisayara dosya indirilmez; tarayıcının "zararlı olabilir" uyarısı ve Windows\'un indirilen dosya engelleri (SmartScreen, Akıllı Uygulama Denetimi) çıkmaz.'}),
    komutKutusu,
    h('h3', {class: 'kucuk-baslik', text: 'Kurulum başka bir bilgisayarda yapılacaksa'}),
    h('p', {class: 'soluk kucuk', text: 'En sağlamı o bilgisayarda bu panele girip aynı düğmeye basmaktır. Giremiyorsanız kopyaladığınız komutu o bilgisayara gönderin (WhatsApp yeterli) ve orada Windows + R ile çalıştırın.'}),
    h('ul', {class: 'bilgi-listesi'},
      h('li', {text: 'Komut bu ofise özeldir, bir kez kullanılır, 30 gün geçerlidir. Yeni kod üretilirse eskisi geçersiz olur.'}),
      h('li', {text: 'Bu pencere kapanınca komut bir daha gösterilmez; gerekirse Cihaz bölümünden yenisi üretilir.'})),
    h('details', {class: 'esleme-elle'},
      h('summary', {text: 'Diğer yollar (dosya olarak indir, elle kurulum)'}),
      h('p', {class: 'soluk kucuk', text: 'Dosya olarak: aynı kurulumu yapan DENK-KAOS-Kurulum dosyası. Windows 11\'de Akıllı Uygulama Denetimi açıksa bu dosya onay sorulmadan engellenir; o bilgisayarlarda yukarıdaki komutu kullanın.'}),
      h('div', {class: 'pencere-dugmeler'}, indirDugme),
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
      kurulumPaketi({kod: esleme.kod}),
      h('p', {class: 'soluk kucuk', text: 'Elle kurulumda zip dosyasını açmadan önce sağ tık → Özellikler → "Engeli kaldır" deyin; yoksa Windows içindeki KUR dosyasını engelleyebilir.'})),
  );
  const d = pencere('Ofisi kur', govde, {genis: true});
  if (sonra) d.addEventListener('close', sonra);
  return d;
}

export function gostergeRozeti(g) {
  return rozet(g.metin, g.ton);
}

// Ofis durumlarının yorumu. Her durum ayrı okunur; biri ötekinin kanıtı sayılmaz.
// Kalp atışı bayatsa (çevrimiçi eşiği aşıldıysa) kalpten gelen bilgi "Bilinmiyor" yazılır, son bilinen değer ipucunda durur.

import {DURUM_ADI, goreli, simdi, h, rozet, pencere, kopyala, ik, kalanSure} from './ui.js';
import {api, hataMetni} from './api.js';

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

/** Dosyanın engellendiği bilgisayarlar için yedek: Windows'un "Çalıştır" kutusuna yapıştırılan tek satırlık komut (dosya indirmez). */
export function kurulumKomutu(esleme) {
  return `powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; iex (irm '${esleme.indir}/ps')"`;
}

/**
 * Eşleştirme penceresi. Asıl yol tek tıktır: kurulum bağlantısı (ya da bu bilgisayarda düğme) küçük kurulum dosyasını indirir,
 * dosya açılınca paketi panelden indirir, kodu kendisi girer, onay sormadan kurar ve paneli açar.
 * Uzaktan kurulum: `ofisId` verildiyse pencereden aktivasyon kodlu bağlantı üretilebilir. O bağlantı tek başına çalışmaz;
 * kurulum 6 rakamlı aktivasyon kodunu sorar. Bağlantı gönderilir, kod ayrı bir yoldan (telefonla) söylenir.
 * Yedek yol: Windows dosyayı engellerse (Windows 11 Akıllı Uygulama Denetimi) aynı kurulumu yapan komut.
 */
export function eslemeGoster(esleme, ofisAd, {sonra, ofisId} = {}) {
  let govde = eslemeGovdesi(esleme, ofisAd, ofisId ? aktivasyonluUret : null);
  const d = pencere('Ofisi kur', govde, {genis: true});
  if (sonra) d.addEventListener('close', sonra);
  return d;

  async function aktivasyonluUret(dugme, hataEl) {
    dugme.disabled = true;
    hataEl.hidden = true;
    try {
      const e = await api(`/ofisler/${ofisId}/esleme-kodu`, {yontem: 'POST', govde: {aktivasyon: true}});
      const yeni = eslemeGovdesi(e, ofisAd, aktivasyonluUret);
      govde.replaceWith(yeni);
      govde = yeni;
    } catch (er) {
      hataEl.textContent = `Bağlantı üretilemedi: ${hataMetni(er)}`;
      hataEl.hidden = false;
      dugme.disabled = false;
    }
  }
}

function eslemeGovdesi(esleme, ofisAd, aktivasyonluUret) {
  const komut = kurulumKomutu(esleme);
  const aktivasyon = typeof esleme.aktivasyon === 'string' && esleme.aktivasyon ? esleme.aktivasyon : null;
  const indirDugme = h('a', {class: `dugme ${aktivasyon ? 'ikincil' : 'birincil'}`, href: esleme.indir, download: 'DENK-KAOS-Kurulum.cmd'}, ik('asagi'), h('span', {class: 'etiket', text: 'Bu bilgisayara kur'}));
  const baglantiDugme = h('button', {type: 'button', class: 'dugme birincil', on: {click: e => kopyala(esleme.indir, e.currentTarget)}}, ik('kopyala'), h('span', {class: 'etiket', text: 'Kurulum bağlantısını kopyala'}));
  const komutDugme = h('button', {type: 'button', class: 'dugme ikincil', on: {click: e => kopyala(komut, e.currentTarget)}}, ik('kopyala'), h('span', {class: 'etiket', text: 'Kurulum komutunu kopyala'}));
  const komutKutusu = h('pre', {class: 'komut-satiri', tabindex: '0', 'aria-label': 'Kurulum komutu'}, h('code', {text: komut}));
  const uretHata = h('p', {class: 'form-hata', role: 'alert', hidden: true});
  return h('div', {class: 'esleme'},
    h('p', {class: 'soluk', text: aktivasyon
      ? `${ofisAd} için uzaktan kurulum hazır. Bağlantıyı gönderin; aktivasyon kodunu ayrı bir yoldan söyleyin. Bağlantı, kod olmadan kurulum yapmaz.`
      : `${ofisAd} için kurulum hazır. Kurulum tek tıktır: bağlantıya tıklanır, inen dosya açılır, gerisi kendiliğinden olur.`}),
    aktivasyon
      ? h('div', {class: 'esleme-kod-satiri'},
          h('div', {},
            h('div', {class: 'kucuk-baslik', text: 'Aktivasyon kodu (bağlantıyla birlikte göndermeyin)'}),
            h('div', {class: 'esleme-kod sayi', text: `${aktivasyon.slice(0, 3)} ${aktivasyon.slice(3)}`, 'aria-label': `Aktivasyon kodu ${aktivasyon.split('').join(' ')}`})),
          h('div', {class: 'esleme-sure'},
            h('button', {type: 'button', class: 'dugme ikincil', on: {click: e => kopyala(aktivasyon, e.currentTarget)}}, ik('kopyala'), h('span', {class: 'etiket', text: 'Kodu kopyala'}))))
      : null,
    h('div', {class: 'pencere-dugmeler'}, baglantiDugme, indirDugme),
    h('pre', {class: 'komut-satiri', tabindex: '0', 'aria-label': 'Kurulum bağlantısı'}, h('code', {text: esleme.indir})),
    paketSurumu(),
    aktivasyon
      ? h('ol', {class: 'bilgi-listesi'},
          h('li', {text: '"Kurulum bağlantısını kopyala" deyip bağlantıyı kurulacak bilgisayara gönderin (WhatsApp yeterli).'}),
          h('li', {text: 'Aktivasyon kodunu ayrı bir yoldan söyleyin (telefonla). Bağlantı başkasının eline geçse de kod olmadan kurulum yapılamaz.'}),
          h('li', {text: 'Karşı taraf bağlantıya tıklar, inen DENK-KAOS-Kurulum dosyasını açar; kurulum bağlanma adımında aktivasyon kodunu sorar. Kod girilince kurulum biter ve panel bu ofisin sayfasında açılır.'}),
          h('li', {text: 'Kod 5 kez yanlış girilirse bağlantı geçersiz olur; buradan yenisi üretilir.'}))
      : h('ol', {class: 'bilgi-listesi'},
          h('li', {text: 'Kurulum başka bilgisayarda yapılacaksa "Kurulum bağlantısını kopyala" deyip bağlantıyı oraya gönderin (WhatsApp yeterli) ve orada tıklayın. Bu bilgisayara kurulacaksa "Bu bilgisayara kur" deyin.'}),
          h('li', {text: 'DENK-KAOS-Kurulum dosyası iner; açın. Windows "bilgisayarınızı korudu" derse "Ek bilgi → Yine de çalıştır".'}),
          h('li', {text: 'Kurulum kendiliğinden başlar ve yaklaşık yarım dakikada biter: kod yazmak, paket taşımak, onay vermek gerekmez. Bitince panel bu ofisin sayfasında açılır.'})),
    h('ul', {class: 'bilgi-listesi'},
      h('li', {text: 'Bağlantı bu ofise özeldir, bir kez kullanılır, 30 gün geçerlidir. Yeni kod üretilirse eskisi geçersiz olur.'}),
      h('li', {text: 'Kurulan yazılım yalnız kurulduğu bilgisayarda çalışır: ofis kimliği o bilgisayara kilitlenir, başka bilgisayara taşınırsa panel kabul etmez.'}),
      h('li', {text: aktivasyon
        ? 'Bu pencere kapanınca bağlantı ve aktivasyon kodu bir daha gösterilmez; gerekirse Cihaz bölümünden yenisi üretilir.'
        : 'Bu pencere kapanınca bağlantı bir daha gösterilmez; gerekirse Cihaz bölümünden yenisi üretilir.'})),
    !aktivasyon && aktivasyonluUret
      ? h('details', {class: 'esleme-elle'},
          h('summary', {text: 'Uzaktan kurulum (aktivasyon kodlu bağlantı)'}),
          h('p', {class: 'soluk kucuk', text: 'Bağlantıyı kurulumu sizin yapmayacağınız bir yere gönderiyorsanız aktivasyon kodlu bağlantı üretin: bağlantı tek başına çalışmaz, kurulum sizden alınan 6 rakamlı kodu sorar. Üretince yukarıdaki bağlantı geçersiz olur.'}),
          h('div', {class: 'pencere-dugmeler'},
            h('button', {type: 'button', class: 'dugme ikincil', on: {click: e => aktivasyonluUret(e.currentTarget, uretHata)}}, ik('anahtar'), h('span', {class: 'etiket', text: 'Aktivasyon kodlu bağlantı üret'}))),
          uretHata)
      : null,
    h('details', {class: 'esleme-elle'},
      h('summary', {text: 'Windows dosyayı engellerse (komutla kurulum)'}),
      h('p', {class: 'soluk kucuk', text: 'Windows 11\'de Akıllı Uygulama Denetimi açıksa inen dosya "Bir Uygulama Denetimi ilkesi bu dosyayı engelledi" diye açılmaz ve "yine de çalıştır" seçeneği çıkmaz. O bilgisayarda aynı kurulumu şu komut yapar: komutu kopyalayın, Windows tuşu + R\'ye basın, Ctrl + V ile yapıştırıp Enter\'a basın.'}),
      h('div', {class: 'pencere-dugmeler'}, komutDugme),
      komutKutusu),
    h('details', {class: 'esleme-elle'},
      h('summary', {text: 'Elle kurulum (paket ve kod ayrı)'}),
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
}

export function gostergeRozeti(g) {
  return rozet(g.metin, g.ton);
}

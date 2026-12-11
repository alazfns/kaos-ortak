// Ofis ekranının "Ekran" bölümü (uzaktan izleme, yalnız görüntü). Denetim sekmesi ofis.js içindedir.
// Ekran karesi kapıdan gelir, tuvale çizilir, hiçbir yerde saklanmaz.

import {h, doldur, ik, rozet, saat, simdi, yukleniyor, bosDurum, onayla, duyur} from './ui.js';

// ------------------------------------------------------------ ekran

const YENILEME_MS = 10_000; // ofis son istekten 30 sn sonra kendiliğinden durur; sekme 10 sn'de bir yeniler
const KARE_HATASI = {
  izin_kapali: ['Ekran izni kapalı', 'Bu ofiste ekran izleme izni kapalı. İzni aşağıdaki düğmeyle açabilirsiniz; komut ofise kaydıyla birlikte gider.'],
  masaustu_yok: ['Masaüstü oturumu yok', 'Ofis bilgisayarında açık bir Windows oturumu yok ya da ekran yakalanamadı.'],
  cevrimdisi: ['Ofis kapıya bağlı değil', 'Ofis şu an anlık bağlantıda değil; bağlanınca izleme yeniden istenebilir.'],
  gosterge_yok: ['İzleme işareti yok', 'Ofis bilgisayarında izleme işareti gösterilemedi; görüntü gönderilmedi.'],
};

export function ekranBolumu({kapi, komutGonder, detay, kapiDurumu}) {
  const S = {izliyor: false, zaman: null, kare: 0, sonKare: null, boyut: null, hata: null, gorunur: false, ciziliyor: false};
  const tuval = h('canvas', {class: 'ekran-tuval', width: 16, height: 9, role: 'img', 'aria-label': 'Ofis bilgisayarının ekranı'});
  const perde = h('div', {class: 'ekran-perde'});
  const durum = h('div', {class: 'ekran-durum', role: 'status'});
  const eylem = h('div', {class: 'dugme-grup'});
  const alt = h('p', {class: 'ekran-alt kucuk soluk'});
  const kok = h('div', {class: 'bolum-ic'},
    h('section', {class: 'panel kart ekran-kart'},
      h('div', {class: 'panel-ust'},
        h('div', {}, h('p', {class: 'mono-etiket', text: 'Uzaktan izleme'}), h('h2', {text: 'Ekran'})),
        durum),
      h('div', {class: 'ekran-cerceve'}, tuval, perde),
      alt,
      eylem,
      h('p', {class: 'kucuk soluk ekran-not', text: 'Yalnız görüntü: fare ve klavye gönderilmez. Kareler saklanmaz; yalnız bu sekme açıkken ve izleme sürerken ofisten gelir. İzin ofis başına açılır ve kapatılır.'})));

  const izinli = () => detay()?.durum?.ekran_izni === true;

  function ciz() {
    const d = detay();
    const izin = d?.durum?.ekran_izni;
    doldur(durum,
      S.izliyor ? rozet(S.sonKare ? 'Canlı' : 'Kare bekleniyor', S.sonKare ? 'iyi' : 'bekle') : rozet('İzleme kapalı', 'notr'),
      izin === true ? rozet('İzin açık', 'tamam') : izin === false ? rozet('İzin kapalı', 'uyari') : rozet('İzin bilinmiyor', 'bilinmiyor'));
    doldur(eylem,
      h('button', {type: 'button', class: `dugme ${S.izliyor ? 'ikincil' : 'birincil'}`, on: {click: () => (S.izliyor ? durdur() : baslat())}},
        ik(S.izliyor ? 'durdur' : 'oynat'), S.izliyor ? 'İzlemeyi durdur' : 'Ekranı izle'),
      izin === true
        ? h('button', {type: 'button', class: 'dugme tehlike-cizgi', on: {click: () => izinDegistir(false)}}, ik('engel'), 'Ekran iznini kapat')
        : h('button', {type: 'button', class: 'dugme ikincil', on: {click: () => izinDegistir(true)}}, ik('anahtar'), 'Ekran iznini aç'));
    if (S.hata) {
      const [baslik, metin] = KARE_HATASI[S.hata] ?? ['Ekran alınamadı', S.hata];
      doldur(perde, bosDurum('cihaz', baslik, metin));
      perde.hidden = false;
    } else if (!S.sonKare) {
      doldur(perde, S.izliyor ? yukleniyor('İlk kare bekleniyor') : bosDurum('cihaz', 'İzleme kapalı', izin === true ? '"Ekranı izle" ile ofis bilgisayarının o anki ekranını görürsünüz.' : 'Önce bu ofis için ekran iznini açın, sonra izlemeyi başlatın.'));
      perde.hidden = false;
    } else {
      perde.hidden = true;
    }
    doldur(alt, S.sonKare
      ? [h('span', {class: 'sayi', text: S.boyut ?? ''}), ' · son kare ', h('span', {class: 'sayi', text: saat(S.sonKare)}), ' · ', h('span', {class: 'sayi', text: String(S.kare)}), ' kare', S.izliyor ? '' : ' · izleme durdu, görüntü eski']
      : '');
  }

  function iste(ac) {
    return kapi.ekran(ac);
  }

  function baslat() {
    S.izliyor = true;
    S.hata = null;
    S.sonKare = null;
    S.kare = 0;
    if (!iste(true)) S.hata = 'cevrimdisi';
    clearInterval(S.zaman);
    S.zaman = setInterval(() => {
      if (S.izliyor && S.gorunur && !document.hidden) iste(true);
    }, YENILEME_MS);
    ciz();
  }

  function durdur(sessiz = false) {
    if (S.izliyor) iste(false);
    S.izliyor = false;
    clearInterval(S.zaman);
    if (!sessiz) ciz();
  }

  async function izinDegistir(ac) {
    const tamam = await onayla(ac
      ? {baslik: 'Ekran izni açılsın mı?', metin: 'Bu ofisin ekranı panelden izlenebilir olur. Ekranda mükellef verisi görünebilir: izni yalnız ofisin bilgisi ve onayı varken açın. Komut kayıt altına alınır.', onay: 'İzni aç'}
      : {baslik: 'Ekran izni kapatılsın mı?', metin: 'Ofis ekran karesi yollamayı bırakır. İzleme açıksa durur.', onay: 'İzni kapat', tehlike: true});
    if (!tamam) return;
    if (!ac) durdur(true);
    await komutGonder(ac ? 'ekran_izin_ac' : 'ekran_izin_kapat');
    duyur('Komut gönderildi; ofis uygulayınca izin durumu güncellenir.');
    ciz();
  }

  async function kareCiz(e) {
    if (S.ciziliyor) return; // önceki kare çizilirken geleni atla: geri kalmaktansa güncel kal
    S.ciziliyor = true;
    try {
      const ikili = atob(e.b64);
      const bayt = new Uint8Array(ikili.length);
      for (let i = 0; i < ikili.length; i++) bayt[i] = ikili.charCodeAt(i);
      const resim = await createImageBitmap(new Blob([bayt], {type: 'image/jpeg'}));
      if (tuval.width !== resim.width || tuval.height !== resim.height) {
        tuval.width = resim.width;
        tuval.height = resim.height;
      }
      tuval.getContext('2d').drawImage(resim, 0, 0);
      S.boyut = `${resim.width} × ${resim.height}`;
      resim.close?.();
      S.kare++;
      S.sonKare = simdi();
      S.hata = null;
    } catch {
      S.hata = 'Gelen kare çözülemedi.';
    } finally {
      S.ciziliyor = false;
    }
    ciz();
  }

  ciz();
  return {
    kok,
    /** Kapıdan gelen "kare" olayı. */
    olay(e) {
      if (!S.izliyor) return;
      if (e.hata) {
        S.hata = e.hata;
        if (e.hata !== 'cevrimdisi') durdur(true);
        return ciz();
      }
      if (typeof e.b64 === 'string') kareCiz(e);
    },
    goster() {
      S.gorunur = true;
      ciz();
    },
    /** Bölümden çıkınca izleme durur: görünmeyen ekran için ofisten kare istenmez. */
    gizle() {
      S.gorunur = false;
      if (S.izliyor) durdur();
    },
    yenile: ciz,
    izinli,
    kapat() {
      durdur(true);
    },
    kapiDurumu,
  };
}

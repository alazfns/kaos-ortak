// Ofis ekranı: durum şeridi, sohbet, canlı çalışma, görevler, denetim, kullanım, cihaz.
// Veri: açılışta ve elle yenilemede panelden okunur; sonrası yalnız kapıdan gelen olayla akar (yoklama yok).

import {api, hataMetni, ApiHatasi} from './api.js';
import {KapiIstemcisi} from './kapi.js';
import {
  h, doldur, ik, rozet, goreliZaman, gecenSure, sayi, saat, kisaSaat, tarihSaat, gunAdi, simdi,
  gorevDurum, aracHal, GOREV_DURUM, BITMIS, KALEM, KAYNAK, PROGRAM, KOMUT_ADI, KOMUT_DURUM, ISLEM_ADI,
  onayla, duyur, hataKutusu, bosDurum, yukleniyor, sekmeKlavyesi, kalanSure, odakKoru,
} from './ui.js';
import {ofisDurumu, gostergeler, eslemeGoster, paketSurumu} from './durum.js';
import {ekranBolumu} from './izleme.js';

const BOLUMLER = [
  ['calisma', 'Çalışma', 'canli'],
  ['denetim', 'Denetim', 'tik'],
  ['kullanim', 'Kullanım', 'grafik'],
  ['ekran', 'Ekran', 'ekran'],
  ['cihaz', 'Cihaz', 'cihaz'],
];
const MOBIL = [
  ['sohbet', 'Sohbet', 'sohbet'],
  ['canli', 'Canlı çalışma', 'canli'],
  ['gorevler', 'Görevler', 'liste'],
];
// Denetçinin hükümleri ve bulguları (cekirdek/kaos_cekirdek/denetci.py ile aynı kodlar).
const DENETIM = {
  bitti: {ad: 'Gerçekten bitti', ton: 'tamam', alt: 'her kalem kanıtlı, sonuç yetkiliye ulaştı'},
  supheli: {ad: 'Şüpheli', ton: 'kotu', alt: 'bitti denmiş, kanıt ya da teslim eksik'},
  eksik: {ad: 'Eksik bitti', ton: 'uyari', alt: 'açık kalem kaldı'},
  takildi: {ad: 'Takıldı', ton: 'kotu', alt: 'iş ilerlemiyor'},
  geciken: {ad: 'Gecikiyor', ton: 'bekle', alt: 'açık ve 24 saati aştı'},
  iptal: {ad: 'İptal edildi', ton: 'notr', alt: 'iş iptal edildi'},
};
const TETIK_EYLEM = {surdur: 'Sürdürüldü', dogrulat: 'Yeniden doğrulatıldı', hatirlat: 'Yetkiliye hatırlatıldı', yok: 'İşlem yok'};
const TETIK_SONUC = {
  yapildi: {ad: 'Tetiklendi', ton: 'iyi'},
  tavan: {ad: 'Tetiklenmedi: iş tavana dayandı', ton: 'uyari'},
  vazgecti: {ad: 'Hak bitti: insan bakmalı', ton: 'kotu'},
  uygun_degil: {ad: 'Personelin düzeltebileceği eksik yok', ton: 'notr'},
};
const TETIK_KAYNAK = {otomatik: 'otomatik', panel: 'panelden', yerel: 'ofisten'};
const TETIKLENEBILIR = ['takildi', 'supheli', 'geciken'];
const BULGU = {
  kalem_yok: 'İş kalemlere bölünmemiş',
  kanitsiz_kalem: 'Tamam sayılan kalemin kanıtı yok',
  dogrulanmamis_yazma: 'Yazma programdan geri okunmamış',
  belirsiz_yazma: 'Sonucu belirsiz yazma',
  yarim_yazma: 'Yarım kalmış yazma',
  acik_kalem: 'Tamamlanmamış kalem',
  cevapsiz_soru: 'Cevapsız soru',
  sonuc_gitmedi: 'Sonuç mesajı gitmedi',
  teslim_belirsiz: 'Sonuç mesajının teslimi belirsiz',
  yetkilide: 'Yetkilinin üstlendiği kalem',
  inceleme_acik: 'İncelemesi açık kalem',
  yalniz_izle: 'Yalnız izle: programa yazılmadı',
  sonuc_bekliyor: 'Sonuç mesajı gönderiliyor',
  sure_asildi: 'Süre aşıldı',
};
const denetimHukum = s => DENETIM[s] ?? {ad: s || 'Bilinmiyor', ton: 'bilinmiyor', alt: ''};
const bulguMetni = b => `${BULGU[b.kod] ?? b.kod}${b.sayi > 1 ? ` (${b.sayi})` : ''}`;
const KAPI_DURUM = {
  baglaniyor: {metin: 'Kapıya bağlanıyor', ton: 'notr', ik: 'baglanti'},
  bagli: {metin: 'Canlı', ton: 'iyi', ik: 'baglanti'},
  yeniden: {metin: 'Yeniden bağlanıyor', ton: 'bekle', ik: 'yenile'},
  kopuk: {metin: 'Kapı bağlantısı koptu', ton: 'kotu', ik: 'kopuk'},
  yok: {metin: 'Kapı yapılandırılmadı', ton: 'bilinmiyor', ik: 'kopuk'},
};
// Sohbet teslim sırası: geri gitmez. Bu, MESAJIN akıbetidir; işin güncel durumu değildir (o, görev satırında ve
// canlı çalışmada görünür). Bu yüzden etiket mesaj için kalıcı olarak doğru kalan bir söz olmalı: iş sonradan
// takılsa ya da bitse de mesajın altında "Çalışıyor" yazısı kalmamalı.
const TESLIM = {
  yerel: {sira: 0, metin: 'Gönderiliyor', ik: 'saat'},
  queued: {sira: 1, metin: 'Sırada', ik: 'saat'},
  sent: {sira: 2, metin: 'İletildi', ik: 'tik'},
  received: {sira: 3, metin: 'Ofis aldı', ik: 'tik2'},
  accepted: {sira: 4, metin: 'İşleme alındı', ik: 'tik2'},
  running: {sira: 4, metin: 'İşleme alındı', ik: 'tik2'},
  waiting: {sira: 4, metin: 'İşleme alındı (bekliyor)', ik: 'tik2'},
  yanitlandi: {sira: 5, metin: 'Yanıtlandı', ik: 'tik2'},
  basarisiz: {sira: 5, metin: 'Yanıtlanamadı', ik: 'uyari'},
};
const GATE_KOMUT = {queued: 'bekliyor', sent: 'iletildi', applied: 'uygulandi', rejected: 'reddedildi'};
// Sohbet etiketi. Giden mesaj türleri çekirdeğin giden kutusundan gelir (cekirdek/kaos_cekirdek: kapi.py, dongu.py,
// komut.py). Listede olmayan tür ham adıyla gösterilir: yeni sürüm ofis eski panelde de okunur kalsın.
const MESAJ_TUR = {
  yetkili: '', mesaj: '',
  kabul: 'Kabul', soru: 'Soru', netlestirme: 'Netleştirme', cevap_alindi: 'Cevap alındı', devam: 'Devam',
  bilgi: 'Bilgi', kismi_sonuc: 'Ara sonuç', sonuc: 'Sonuç', takildi: 'Takıldı', hata: 'Hata',
  paused_by_user: 'Bekletildi', cancelled: 'İptal edildi',
};
const SORUNLU_MESAJ = new Set(['hata', 'takildi']);
// Kalp atışıyla gelen sayaçların adı (ofis/kaos_ofis/servis.py, sayilar()). Listede olmayan ham adıyla gösterilir.
const SAYAC_ADI = {
  outbox_bekleyen: 'Gönderilmeyi bekleyen mesaj',
  teslim_belirsiz: 'Teslimi belirsiz mesaj',
  acik_yazma_niyeti: 'Doğrulanmamış program kaydı (0 olmalı)',
  olay_kuyrugu: 'Merkeze gidecek olay',
  mesaj_kuyrugu: 'Merkeze gidecek sohbet satırı',
};
const sayacAdi = k => SAYAC_ADI[k] ?? (k.startsWith('gorev.') ? `Görev: ${gorevDurum(k.slice(6)).ad}` : k.replace(/_/g, ' '));
// Tanı özeti (ofis/kaos_ofis/tani.py, ozet()): denetim adı → evet/hayır/sayı. Açıklama metni merkeze gelmez (dosya
// yolu, firma adı taşımasın diye); bu yüzden her denetimin okunur adı ve değerin anlamı burada tutulur.
// Listede olmayan denetim ham adı ve değeriyle gösterilir: yeni sürüm ofis eski panelde de okunur kalsın.
const PROGRAM_HAL = {hazir: 'Hazır', oturum_yok: 'Oturum açık değil', bilinmiyor: 'Bilinmiyor'};
const TANI = {
  surum: ['Yazılım sürümü', v => String(v)],
  oturum: ['Windows oturumu', v => (v === 0 ? 'Servis oturumu (0): masaüstü için yürütücü gerekir' : v === null ? 'Bilinmiyor' : `Kullanıcı oturumu ${v}`)],
  veri_klasoru: ['Veri klasörü', v => (v === null ? 'Yazılamıyor' : `Yazılabilir, ${sayi(v)} GB boş`)],
  is_deposu: ['İş deposu', v => (v === null ? 'Henüz yok ya da açılamadı' : v ? 'Bütünlük tamam' : 'Bozuk')],
  esleme: ['Eşleştirme', v => (v === null ? 'Eşleştirilmemiş' : `Kimlik var, nesil ${v}`)],
  panel: ['Panel', v => (v ? 'Ulaşılıyor' : 'Ulaşılamıyor')],
  model_gecidi: ['Model geçidi', v => (v ? 'Kimliği kabul etti' : 'Kimliği kabul etmedi ya da ulaşılamıyor')],
  kapi: ['Kapı', v => (v ? 'Bağlı' : 'Bağlı değil')],
  saat: ['Sunucuyla saat farkı', v => (v === null ? 'Bilinmiyor' : `${sayi(v)} sn`)],
  eklentiler: ['Araç eklentileri', v => (v === null ? 'Bilinmiyor' : `${sayi(v)} araç`)],
  masaustu: ['Masaüstü', v => (v ? 'Kullanılabilir' : 'Kullanılamıyor')],
  whatsapp: ['WhatsApp', v => ({hazir: 'Köprü hazır', qr: 'QR / eşleştirme bekliyor', kapali: 'Köprü çalışmıyor ya da bağlı değil', yok: 'Bağlayıcı kapalı'}[v] ?? String(v))],
  yetkililer: ['Yetkili listesi', () => 'Boş: hiçbir mesaj kabul edilmez'],
};
const taniSatiri = (k, v) => {
  if (TANI[k]) return [TANI[k][0], TANI[k][1](v ?? null)];
  if (k.startsWith('program_')) return [`Muhasebe programı (${k.slice(8)})`, PROGRAM_HAL[v] ?? String(v ?? 'Bilinmiyor')];
  return [k.replace(/_/g, ' '), typeof v === 'boolean' ? (v ? 'evet' : 'hayır') : v === null || v === undefined ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v)];
};

export function ofisEkrani(ofisId, ilkBolum) {
  const S = {
    id: ofisId,
    detay: null,
    gorevler: [],
    gorevSonraki: null,
    suzgec: '',
    secili: null,
    gorev: null,
    adimlar: [],
    adimDahaEski: null,
    adimYukleniyor: false,
    mesajlar: new Map(),
    mesajSonraki: null,
    komutlar: new Map(),
    kapiDurum: 'baglaniyor',
    ofisKapida: null,
    kapiKapali: false,
    bolum: BOLUMLER.some(b => b[0] === ilkBolum) ? ilkBolum : 'calisma',
    mobil: 'sohbet',
    kullanimGun: '14',
    denetimSuzgec: '',
    gorulenOlay: new Set(),
    // Belirteç sayacı = panelin toplamı (belirtecTaban) + panelin henüz saymadığı, kapıdan gelen kullanım olayları.
    // sayilan: panelin o toplama kattığı olay kimlikleri; null ise henüz bilinmiyor (ayrıntı yüklenmedi), ekleme yapılmaz.
    kullanimOlay: new Map(),
    belirtecTaban: null,
    // Adıma bağlı belirteçlerin görev toplamı (sunucudan); görev toplamıyla farkı "adıma bağlanamayan" paydır.
    adimToplamTaban: null,
    sayilan: null,
    kimliksiz: 0,
    // Bu sekmede kapıdan özeti gelmiş görevler. Kapı anlıktır, panel kaydı toplu gider: yeni başlayan iş panelde
    // birkaç saniye "yok" görünebilir; o sırada hata değil, kapıdan gelen bilgi gösterilir.
    canliGorev: new Set(),
    // Seçili görevi kullanıcı listeden kendi mi seçti? Öyleyse yeni iş başlayınca ekranı değiştirilmez.
    eliyle: false,
    kapali: false,
    kopuktan: false,
  };

  // ---------------------------------------------------------------- iskelet
  const el = {};
  el.baslik = h('h1', {class: 'ofis-ad', text: 'Ofis'});
  el.program = h('span', {class: 'etiket-cip'});
  el.aski = h('span', {});
  el.kapi = h('div', {class: 'kapi-gosterge', role: 'status'});
  el.acil = h('div', {class: 'acil'});
  el.serit = h('ul', {class: 'serit', 'aria-label': 'Ofis durumu'});
  el.uyari = h('div', {class: 'ust-uyari', hidden: true});
  el.gorevPanel = h('section', {class: 'panel p-gorevler', id: 'p-gorevler', 'aria-labelledby': 'b-gorevler'});
  el.canliPanel = h('section', {class: 'panel p-canli', id: 'p-canli', 'aria-labelledby': 'b-canli'});
  el.sohbetPanel = h('section', {class: 'panel p-sohbet', id: 'p-sohbet', 'aria-labelledby': 'b-sohbet'});
  el.denetim = h('div', {class: 'bolum-ic'});
  el.kullanim = h('div', {class: 'bolum-ic'});
  el.cihaz = h('div', {class: 'bolum-ic'});
  // Ekran bölümü kendi modülünde (izleme.js); kapı ve komut yolu buradan verilir.
  const ekranB = ekranBolumu({kapi: {ekran: ac => kapi.ekran(ac)}, komutGonder: ad => komutGonder(ad), detay: () => S.detay});

  const bolumSekme = BOLUMLER.map(([k, ad, s]) =>
    h('a', {role: 'tab', class: 'sekme', id: `t-${k}`, href: `#/ofis/${ofisId}${k === 'calisma' ? '' : '/' + k}`, 'aria-controls': `bolum-${k}`}, ik(s), ad),
  );
  const bolumListe = h('nav', {class: 'sekmeler bolum-sekmeleri', role: 'tablist', 'aria-label': 'Ofis bölümleri'}, bolumSekme);
  sekmeKlavyesi(bolumListe);

  const mobilSekme = MOBIL.map(([k, ad, s]) =>
    h('button', {type: 'button', role: 'tab', class: 'sekme', id: `m-${k}`, 'aria-controls': `p-${k}`, on: {click: () => mobilSec(k)}}, ik(s), ad),
  );
  const mobilListe = h('div', {class: 'sekmeler mobil-sekmeler', role: 'tablist', 'aria-label': 'Çalışma görünümü'}, mobilSekme);
  sekmeKlavyesi(mobilListe);

  const bolumler = {
    calisma: h('div', {class: 'bolum', id: 'bolum-calisma', role: 'tabpanel', 'aria-labelledby': 't-calisma'},
      mobilListe, h('div', {class: 'calisma-izgara'}, el.gorevPanel, el.canliPanel, el.sohbetPanel)),
    denetim: h('div', {class: 'bolum', id: 'bolum-denetim', role: 'tabpanel', 'aria-labelledby': 't-denetim'}, el.denetim),
    kullanim: h('div', {class: 'bolum', id: 'bolum-kullanim', role: 'tabpanel', 'aria-labelledby': 't-kullanim'}, el.kullanim),
    ekran: h('div', {class: 'bolum', id: 'bolum-ekran', role: 'tabpanel', 'aria-labelledby': 't-ekran'}, ekranB.kok),
    cihaz: h('div', {class: 'bolum', id: 'bolum-cihaz', role: 'tabpanel', 'aria-labelledby': 't-cihaz'}, el.cihaz),
  };

  const yenileDugme = h('button', {type: 'button', class: 'dugme ikincil', on: {click: () => yenile(true)}}, ik('yenile'), h('span', {class: 'etiket', text: 'Yenile'}));

  const kok = h('section', {class: 'ofis-ekran'},
    h('div', {class: 'ofis-ust'},
      h('a', {class: 'geri-bag', href: '#/'}, ik('geri'), 'Uzak ofisler'),
      h('div', {class: 'ofis-kimlik'}, el.baslik, el.program, el.aski),
      h('div', {class: 'ofis-eylem'}, el.kapi, yenileDugme),
    ),
    el.serit,
    h('div', {class: 'ust-cubuk'}, bolumListe, el.acil),
    // Uyarılar bölümlerin üstünde durur: cihaz ve kullanım bölümündeki bir işlemin hatası da görünsün.
    el.uyari,
    Object.values(bolumler),
  );

  // Görev paneli başlığı ve süzgeç bir kez kurulur (canlı olayda açık süzgeç kapanmasın); yalnız liste yenilenir.
  const suzgecSecenek = [['', 'Tümü'], ['etkin', 'Etkin'], ['biten', 'Bitenler'], ...Object.entries(GOREV_DURUM).map(([k, v]) => [k, v.ad])];
  el.suzgec = h('select', {id: 'gorev-suzgec', on: {change: e => suzgecDegis(e.target.value)}},
    suzgecSecenek.map(([k, ad]) => h('option', {value: k, text: ad})));
  el.gorevListe = h('div', {class: 'gorev-kutu'});
  el.gorevPanel.append(
    h('div', {class: 'panel-ust'},
      h('h2', {id: 'b-gorevler', text: 'Görevler'}),
      h('div', {class: 'suzgec'}, h('label', {for: 'gorev-suzgec', class: 'kucuk soluk', text: 'Süzgeç'}), el.suzgec)),
    el.gorevListe,
  );

  // Sohbet iskeleti bir kez kurulur; mesajlar artımlı eklenir (kaydırma yeri korunsun).
  el.eskiMesaj = h('button', {type: 'button', class: 'dugme metin-dugme eski-yukle', hidden: true, on: {click: eskiMesajlar}}, ik('yukari'), 'Daha eski mesajlar');
  el.mesajlar = h('div', {class: 'mesajlar', role: 'log', 'aria-live': 'polite', 'aria-relevant': 'additions', 'aria-label': 'Sohbet geçmişi'});
  el.mesajKutu = h('div', {class: 'mesaj-kutu', tabindex: '0', 'aria-label': 'Sohbet'}, el.eskiMesaj, el.mesajlar);
  el.yazi = h('textarea', {id: 'yazi', rows: '2', maxlength: '12000', placeholder: 'Dijital personele yazın', 'aria-describedby': 'yazi-not'});
  el.yaziNot = h('p', {class: 'yazi-not', id: 'yazi-not'});
  el.gonder = h('button', {type: 'submit', class: 'dugme birincil'}, ik('gonder'), h('span', {class: 'etiket', text: 'Gönder'}));
  const yaziForm = h('form', {class: 'yazma', on: {submit: e => (e.preventDefault(), mesajGonder())}},
    h('label', {for: 'yazi', class: 'ekran-okuyucu', text: 'Mesaj'}), el.yazi, el.gonder);
  el.yazi.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      mesajGonder();
    }
  });
  el.sohbetPanel.append(
    h('div', {class: 'panel-ust'}, h('h2', {id: 'b-sohbet', text: 'Sohbet'}), h('span', {class: 'soluk kucuk', text: 'WhatsApp ile aynı konuşma'})),
    el.mesajKutu, yaziForm, el.yaziNot,
  );
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(g => {
      if (g.some(x => x.isIntersecting) && S.mesajSonraki && !S.mesajYukleniyor) eskiMesajlar();
    }, {root: el.mesajKutu}).observe(el.eskiMesaj);
  }

  // Açık eşleştirme penceresi ({pen, nesil}: açıldığı andaki kimlik nesliyle) ve varlık haberi sonrası tek okuma.
  let eslemeAcik = null;
  let varlikZaman = null;

  const kapi = new KapiIstemcisi({ofis: ofisId, olay: kapiOlayi, durum: d => {
    if (d === 'kopuk' || d === 'yeniden') S.kopuktan = true;
    S.kapiDurum = d;
    cizKapi();
    cizSerit();
    cizYaziNot();
  }});

  // ---------------------------------------------------------------- yükleme

  async function yukle() {
    kok.querySelectorAll('.bolum').forEach(b => b.setAttribute('aria-busy', 'true'));
    el.canliPanel.replaceChildren(yukleniyor('Canlı çalışma yükleniyor'));
    try {
      const [d, g, m] = await Promise.all([
        api(`/ofisler/${ofisId}`),
        api(`/ofisler/${ofisId}/gorevler?adet=30`),
        api(`/ofisler/${ofisId}/mesajlar?adet=40`),
      ]);
      if (S.kapali) return;
      S.detay = d;
      for (const k of d.komutlar ?? []) komutBirlestir(k);
      S.gorevler = g.gorevler;
      S.gorevSonraki = g.sonraki;
      mesajlariEkle(m.mesajlar, 'once');
      S.mesajSonraki = m.sonraki;
      cizHepsi();
      const ilk = S.gorevler.find(x => !BITMIS.has(x.durum)) ?? S.gorevler[0];
      if (ilk) gorevSec(ilk.id, {odak: false});
      else cizCanli();
      kaydirAlta(true);
      kapi.baslat();
    } catch (e) {
      if (S.kapali) return;
      kok.replaceChildren(e instanceof ApiHatasi && e.durum === 404
        ? hataKutusu('Ofis bulunamadı', 'Bu ofis silinmiş ya da adres yanlış.', h('a', {class: 'dugme birincil', href: '#/', text: 'Ofislere dön'}))
        : hataKutusu('Ofis yüklenemedi', hataMetni(e), h('button', {type: 'button', class: 'dugme birincil', text: 'Yeniden dene', on: {click: () => location.reload()}})));
    } finally {
      kok.querySelectorAll('.bolum').forEach(b => b.removeAttribute('aria-busy'));
    }
  }

  /** Elle yenileme ya da kapı kopup geri gelince: panelden son durumu okur (yoklama değil, tek sefer). */
  async function yenile(elle = false) {
    if (elle) yenileDugme.disabled = true;
    try {
      const [d, g, m] = await Promise.all([
        api(`/ofisler/${ofisId}`),
        api(`/ofisler/${ofisId}/gorevler?adet=30${S.suzgec ? '&durum=' + S.suzgec : ''}`),
        api(`/ofisler/${ofisId}/mesajlar?adet=40`),
      ]);
      if (S.kapali) return;
      S.detay = d;
      for (const k of d.komutlar ?? []) komutBirlestir(k);
      S.gorevler = g.gorevler;
      S.gorevSonraki = g.sonraki;
      mesajlariEkle(m.mesajlar, 'sona');
      if (!S.mesajSonraki && m.sonraki) S.mesajSonraki = m.sonraki;
      cizHepsi();
      eslemeDenetle();
      if (S.secili) await gorevYukle(S.secili, {sessiz: true});
      if (S.bolum === 'kullanim') cizKullanim();
      if (elle) duyur('Ofis bilgileri yenilendi');
    } catch (e) {
      duyur(`Yenilenemedi: ${hataMetni(e)}`);
      if (elle) uyariGoster(`Yenilenemedi: ${hataMetni(e)}`);
    } finally {
      yenileDugme.disabled = false;
    }
  }

  function cizHepsi() {
    cizBaslik();
    cizSerit();
    cizKapi();
    cizAcil();
    cizGorevler();
    cizYaziNot();
    cizUyari();
    if (S.bolum === 'cihaz') cizCihaz();
    if (S.bolum === 'ekran') ekranB.yenile();
  }

  // ---------------------------------------------------------------- başlık, şerit, kapı, acil

  function cizBaslik() {
    const o = S.detay.ofis;
    el.baslik.textContent = o.ad;
    document.title = `${o.ad} · KAOS Merkez`;
    el.program.textContent = PROGRAM[o.program] ?? o.program;
    el.aski.replaceChildren(o.askida ? rozet('Askıda', 'uyari') : '');
  }

  function cizSerit() {
    if (!S.detay) return;
    const d = S.detay;
    const t = simdi();
    const esik = d.cevrimici_sn;
    const ofisD = ofisDurumu({...d, askida: d.ofis.askida}, t, esik);
    const g = Object.fromEntries(gostergeler(d, t, esik).map(x => [x.anahtar, x]));
    // Kapı: sekme kapıya bağlıysa ofisin kapıdaki varlığı canlı bilinir; değilse son kalp atışının söylediği.
    let kapiG = g.kapi;
    if (S.kapiDurum === 'bagli' && S.kapiKapali) {
      kapiG = {metin: 'Kapı bu ofisi kapattı', ton: 'uyari', ipucu: 'Ofis askıda: kapı ofis bağlantısını kabul etmiyor'};
    } else if (S.kapiDurum === 'bagli' && S.ofisKapida !== null) {
      kapiG = S.ofisKapida
        ? {metin: 'Ofis bağlı', ton: 'iyi', ipucu: 'Kapıdan canlı bilgi'}
        : {metin: 'Ofis bağlı değil', ton: 'kotu', ipucu: 'Kapıdan canlı bilgi: ofis servisi kapıya bağlı değil'};
    }
    const sonHareket = d.durum?.son_hareket ?? null;
    const hucre = (etiket, deger, alt) => h('li', {class: 'serit-hucre'}, h('span', {class: 'serit-etiket', text: etiket}), deger, alt ? h('span', {class: 'serit-alt', text: alt}) : null);
    const gHucre = (etiket, x) => hucre(etiket, rozet(x.metin, x.ton), x.ipucu);
    el.serit.replaceChildren(
      gHucre('Ofis', ofisD),
      gHucre('Kapı', kapiG),
      gHucre('WhatsApp', g.whatsapp),
      gHucre('Personel', g.personel),
      gHucre(g.muhasebe.etiket.replace('Muhasebe', 'Muhasebe oturumu'), g.muhasebe),
      gHucre('Model', g.model),
      hucre('Etkin iş', h('span', {class: 'serit-sayi sayi', text: sayi(d.etkin_is)}), etkinAlt(d)),
      hucre('Son gerçek hareket', sonHareket ? goreliZaman(sonHareket) : h('span', {class: 'serit-deger soluk', text: 'Bilinmiyor'}), sonHareket ? saat(sonHareket) : 'Ofis bildirmedi'),
    );
  }

  function etkinAlt(d) {
    const c = d.durum_sayilari ?? {};
    // Sıradaki iş "çalışıyor" sayılmaz (personel durdurulmuşken kabul edilen iş başlamaz); bekletilen iş de
    // sayıya dahildir, yoksa "1 etkin iş" yanında "bitmemiş görev yok" yazabilir.
    const sirada = (c.received ?? 0) + (c.accepted ?? 0);
    const bekleyen = (c.waiting_information ?? 0) + (c.waiting_external ?? 0) + (c.verification_required ?? 0);
    const parca = [];
    if (c.running) parca.push(`${c.running} çalışıyor`);
    if (sirada) parca.push(`${sirada} sırada`);
    if (bekleyen) parca.push(`${bekleyen} bekliyor`);
    if (c.paused_by_user) parca.push(`${c.paused_by_user} bekletildi`);
    if (c.stuck) parca.push(`${c.stuck} takıldı`);
    return parca.join(' · ') || (d.etkin_is ? 'ayrıntı için görevlere bakın' : 'bitmemiş görev yok');
  }

  function cizKapi() {
    const k = KAPI_DURUM[S.kapiDurum] ?? KAPI_DURUM.baglaniyor;
    el.kapi.className = `kapi-gosterge ton-${k.ton}`;
    el.kapi.replaceChildren(ik(k.ik), h('span', {text: k.metin}));
    el.kapi.title = S.kapiDurum === 'bagli' ? 'Veriler kapıdan canlı geliyor' : 'Canlı güncelleme yok; ekrandaki bilgiler son yüklemeden';
    cizUyari();
  }

  function cizUyari() {
    const parca = [];
    if (S.kapiDurum === 'kopuk') {
      parca.push(h('div', {class: 'uyari-satir ton-kotu', role: 'alert'},
        ik('kopuk'),
        h('span', {text: 'Kapı bağlantısı koptu. Ekrandaki bilgiler canlı değil; kendiliğinden yeniden bağlanılıyor.'}),
        h('button', {type: 'button', class: 'dugme metin-dugme', text: 'Şimdi dene', on: {click: () => kapi.simdiBaglan()}})));
    } else if (S.kapiDurum === 'yok') {
      parca.push(h('div', {class: 'uyari-satir ton-bilinmiyor'}, ik('kopuk'),
        h('span', {text: 'Kapı yapılandırılmadığı için canlı görünüm ve panelden mesaj yok. Komutlar ofise kalp atışıyla (en geç 5 dakikada) ulaşır.'})));
    }
    if (S.detay) {
      const o = ofisDurumu({...S.detay, askida: S.detay.ofis.askida}, simdi(), S.detay.cevrimici_sn);
      if (o.metin === 'Çevrimdışı') {
        parca.push(h('div', {class: 'uyari-satir ton-kotu'}, ik('uyari'),
          h('span', {text: `Ofis çevrimdışı görünüyor (${o.ipucu.toLowerCase()}). Mesajlar kapıda bekler, ofis bağlanınca iletilir.`})));
      } else if (o.metin === 'Eşleşmedi' || o.metin === 'Cihaz iptal edildi') {
        parca.push(h('div', {class: 'uyari-satir ton-bilinmiyor'}, ik('anahtar'),
          h('span', {text: o.metin === 'Eşleşmedi' ? 'Bu ofiste henüz dijital personel eşleşmedi.' : 'Cihaz kimliği iptal edildi; yeniden eşleştirme gerekiyor.'}),
          h('a', {class: 'dugme metin-dugme', href: `#/ofis/${ofisId}/cihaz`, text: 'Cihaz bölümüne git'})));
      }
    }
    el.uyari.replaceChildren(...parca);
    el.uyari.hidden = parca.length === 0;
  }

  /** Geçici satır: sonraki çizimde silinir. Varsayılan hata; `ton: 'iyi'` olumlu sonuç bildirir. */
  function uyariGoster(metin, ton = 'kotu') {
    el.uyari.hidden = false;
    el.uyari.prepend(h('div', {class: `uyari-satir ton-${ton}`, role: ton === 'kotu' ? 'alert' : 'status'}, ik(ton === 'kotu' ? 'uyari' : 'tik2'), h('span', {text: metin})));
  }

  function sonKomut(adlar, gorev = null) {
    let son = null;
    for (const k of S.komutlar.values()) {
      if (!adlar.includes(k.ad) || (gorev && k.gorev !== gorev)) continue;
      if (!son || k.olusturma >= son.olusturma) son = k;
    }
    return son;
  }

  function komutRozeti(k) {
    if (!k) return null;
    const d = KOMUT_DURUM[k.durum] ?? KOMUT_DURUM.bekliyor;
    return h('span', {class: 'komut-durum'},
      h('span', {class: 'soluk', text: `${KOMUT_ADI[k.ad] ?? k.ad}: `}),
      rozet(d.ad, d.ton),
      h('span', {class: 'soluk kucuk', text: ` ${kisaSaat(k.olusturma)}`}),
      k.sonuc ? h('span', {class: 'kucuk', text: ` · ${k.sonuc}`}) : null,
      k.not ? h('span', {class: 'kucuk', text: ` · ${k.not}`}) : null,
    );
  }

  function cizAcil() {
    const durdu = S.detay?.durum?.personel === 'durduruldu';
    odakKoru(el.acil, () => el.acil.replaceChildren(
      h('div', {class: 'acil-dugmeler', role: 'group', 'aria-label': 'Acil durdurma'},
        h('button', {type: 'button', class: 'dugme tehlike', dataset: {odak: 'durdur'}, on: {click: personeliDurdur}}, ik('durdur'), 'Personeli durdur'),
        h('button', {type: 'button', class: 'dugme ikincil', dataset: {odak: 'devam-et'}, on: {click: () => komutGonder('ofis_devam')}}, ik('oynat'), 'Devam ettir'),
      ),
      h('div', {class: 'acil-durum', role: 'status'},
        komutRozeti(sonKomut(['ofis_durdur', 'ofis_devam'])) ?? (durdu ? rozet('Personel durduruldu', 'uyari') : null)),
    ));
  }

  async function personeliDurdur() {
    const evet = await onayla({
      baslik: 'Dijital personel durdurulsun mu?',
      metin: [
        'Personel yeni adım başlatmaz ve programa yazmaz. Süren araç çağrısı yarım yazma bırakmamak için kesilmez.',
        'Gelen mesajlar kabul edilmeye devam eder. "Devam ettir" ile kaldırılır.',
      ],
      onay: 'Personeli durdur',
      tehlike: true,
    });
    if (evet) komutGonder('ofis_durdur');
  }

  // ---------------------------------------------------------------- komutlar

  function komutBirlestir(k) {
    const durum = k.durum === 'suresi_doldu' ? 'iletilemedi' : k.durum;
    const eski = S.komutlar.get(k.id);
    const yeni = {...eski, ...k, durum};
    if (eski && (KOMUT_DURUM[eski.durum]?.sira ?? 0) > (KOMUT_DURUM[durum]?.sira ?? 0)) yeni.durum = eski.durum;
    if (k.durum === 'suresi_doldu') yeni.not = '24 saat içinde ofise ulaşmadı';
    S.komutlar.set(k.id, yeni);
  }

  async function komutGonder(ad, gorev = null) {
    const id = crypto.randomUUID();
    S.komutlar.set(id, {id, ad, gorev, durum: 'bekliyor', olusturma: simdi()});
    cizKomutlar();
    let kayit = false;
    try {
      const r = await api(`/ofisler/${ofisId}/komut`, {yontem: 'POST', govde: {id, ad, gorev}});
      komutBirlestir(r.komut);
      kayit = true;
    } catch (e) {
      S.komutlar.get(id).not = `panel kaydı yapılamadı (${hataMetni(e)})`;
    }
    const anlik = kapi.komut(id, ad, gorev);
    const k = S.komutlar.get(id);
    if (!kayit && S.kapiDurum === 'yok') {
      k.durum = 'iletilemedi';
      k.not = 'panel kaydı yapılamadı ve kapı yok';
    } else if (!anlik && kayit && k.durum === 'bekliyor') {
      k.not = 'kapı bağlı değil: en geç bir kalp atışında ofise ulaşır';
    }
    cizKomutlar();
    duyur(`${KOMUT_ADI[ad]} komutu: ${KOMUT_DURUM[k.durum].ad}`);
  }

  function cizKomutlar() {
    cizAcil();
    if (S.gorev) cizGorevEylem();
    if (S.bolum === 'cihaz') cizCihaz();
    if (S.bolum === 'ekran') ekranB.yenile();
  }

  // ---------------------------------------------------------------- kapı olayları

  function kapiOlayi(e) {
    if (S.kapali) return;
    switch (e.t) {
      case 'baglandi':
        // Kopukluktan dönüşte aradaki boşluk panelden bir kez okunur.
        if (!e.ilk && S.kopuktan) yenile(false);
        S.kopuktan = false;
        return;
      case 'koptu':
        S.ofisKapida = null;
        cizSerit();
        return;
      case 'hello':
        S.ofisKapida = !!e.online;
        S.kapiKapali = e.closed === true;
        for (const id of e.pending ?? []) teslimGuncelle(id, 'queued');
        for (const r of e.recent ?? []) kapiOlayi(r);
        for (const x of e.events ?? []) kapiOlayi(x.t ? x : {t: 'evt', ...x});
        for (const c of e.cmds ?? []) if (c && typeof c === 'object') kapiOlayi({t: 'cmd-status', ...c});
        cizSerit();
        return;
      case 'presence': {
        const onceki = S.ofisKapida;
        S.ofisKapida = !!e.online;
        // Bağlı ofis kapalı olamaz: `closed` taşımayan bir "bağlandı" haberi de kapalı bilgisini siler.
        if (typeof e.closed === 'boolean') S.kapiKapali = e.closed;
        else if (e.online) S.kapiKapali = false;
        cizSerit();
        // Askının kalkması gibi durumu değiştirmeyen haberler "koptu" diye duyurulmaz.
        if (onceki !== S.ofisKapida) {
          duyur(e.online ? 'Ofis kapıya bağlandı' : 'Ofis kapıdan koptu');
          varlikYenile();
        }
        return;
      }
      case 'status':
        if (e.state === 'duplicate') return;
        teslimGuncelle(e.id, e.state);
        return;
      case 'reply':
        teslimGuncelle(e.id, e.outcome === 'failed' ? 'basarisiz' : 'yanitlandi');
        mesajlariEkle([{anahtar: `cevap:${e.id}`, yon: 'giden', tur: e.outcome === 'failed' ? 'hata' : 'sonuc', metin: e.text, zaman: Math.floor((e.at ?? Date.now()) / 1000)}], 'sona');
        return;
      case 'say':
        mesajlariEkle([{anahtar: e.id, yon: 'giden', tur: e.tur, gorev: e.gorev, metin: e.text, zaman: Math.floor((e.at ?? Date.now()) / 1000)}], 'sona');
        return;
      case 'cmd-status': {
        if (e.state === 'expired') {
          const k = S.komutlar.get(e.id);
          if (k && (KOMUT_DURUM[k.durum]?.sira ?? 0) < 2) {
            k.not = 'kapıda süresi doldu; kalp atışı yolu sürüyor';
            cizKomutlar();
          }
          return;
        }
        const d = GATE_KOMUT[e.state];
        if (!d) return;
        const k = S.komutlar.get(e.id) ?? {id: e.id, ad: e.ad ?? 'tani', gorev: e.gorev ?? null, olusturma: simdi()};
        komutBirlestir({...k, durum: d, sonuc: e.sonuc ?? k.sonuc, iletim: k.iletim ?? 'kapi'});
        cizKomutlar();
        return;
      }
      case 'evt':
        canliOlay(e.k, e.v);
        return;
      case 'kare':
        ekranB.olay(e);
        return;
      case 'error':
        if (e.code === 'rate-limited') uyariGoster('Çok hızlı mesaj gönderildi; kapı bir dakika bekletiyor.');
        if (e.id && e.code === 'bad-message') teslimGuncelle(e.id, 'basarisiz');
        return;
    }
  }

  /**
   * Ofisin kapıya bağlanması ya da kopması panelde de bir şeyin değiştiğini gösterir (yeni eşleşme, cihaz
   * iptali, servisin yeniden başlaması). Panel bir kez okunur: yoklama değil, olay başına tek istek.
   * Kısa bekleme, ofisin ilk kalp atışının panele varmasına yer bırakır.
   */
  function varlikYenile() {
    clearTimeout(varlikZaman);
    varlikZaman = setTimeout(() => { if (!S.kapali) yenile(false); }, 1500);
  }

  /** Eşleştirme penceresi açıkken kimlik nesli değiştiyse kod kullanılmıştır: pencere kapanır, sonuç söylenir. */
  function eslemeDenetle() {
    const a = eslemeAcik;
    if (!a || !S.detay?.cihaz) return;
    if (S.detay.nesil === a.nesil || S.detay.nesil < S.detay.nesil_min) return;
    eslemeAcik = null;
    a.pen.close();
    const mesaj = `Cihaz eşleşti: ${S.detay.cihaz.ad ?? 'ofis bilgisayarı'}`;
    duyur(mesaj);
    uyariGoster(mesaj, 'iyi');
  }

  /** Canlı olay. `v` panele giden olayla aynı biçimdeyse ({id,zaman,tur,gorev,veri}) o, değilse doğrudan veri kabul edilir. */
  function canliOlay(tur, v) {
    if (!v || typeof v !== 'object') return;
    const veri = v.veri && typeof v.veri === 'object' ? v.veri : v;
    const gorev = v.gorev ?? veri.gorev ?? null;
    if (v.id) {
      if (S.gorulenOlay.has(v.id)) return;
      S.gorulenOlay.add(v.id);
      if (S.gorulenOlay.size > 3000) S.gorulenOlay = new Set([...S.gorulenOlay].slice(-1500));
    }
    const t = simdi();
    if (S.detay && (tur === 'adim' || tur === 'gorev')) {
      // Olayın kendi zamanı kullanılır: kapının yeniden oynattığı eski olay "şimdi olmuş" sayılmaz.
      const z = Number.isFinite(v.zaman) ? Math.floor(v.zaman) : t;
      S.detay.durum = {...(S.detay.durum ?? {}), son_hareket: Math.max(S.detay.durum?.son_hareket ?? 0, z)};
    }
    if (tur === 'gorev' && gorev) {
      S.canliGorev.add(gorev);
      const eski = S.gorevler.find(g => g.id === gorev);
      const alanlar = Object.fromEntries(Object.entries({
        durum: veri.durum, kanal: veri.kanal, tur: veri.tur, olusturma: veri.olusturma, guncelleme: veri.guncelleme ?? t,
        model_cagri: veri.model_cagri, arac_cagri: veri.arac_cagri, kalem: veri.kalem, not: veri.not,
      }).filter(([, x]) => x !== undefined));
      const yeni = {...(eski ?? {id: gorev, belirtec: {giris: 0, onbellek: 0, cikis: 0, cagri: 0, bilinmeyen: 0}}), ...alanlar};
      if (eski && (eski.guncelleme ?? 0) > (yeni.guncelleme ?? 0)) return;
      S.gorevler = [yeni, ...S.gorevler.filter(g => g.id !== gorev)];
      if (S.suzgec && !suzgecUyar(yeni.durum)) S.gorevler = S.gorevler.filter(g => g.id !== gorev);
      if (S.detay) etkinSay();
      if (S.secili === gorev) {
        S.gorev = {...S.gorev, ...alanlar};
        canliUstGuncelle();
      } else if (!S.secili || (!eski && (BITMIS.has(S.gorev?.durum) || (!S.eliyle && S.gorev?.durum !== 'running')))) {
        // Yeni iş başlayınca canlı çalışma ona geçer: seçili görev yoksa, bitmişse ya da (takılmış, bekleyen
        // gibi) ilerlemiyorsa. Süren bir işi izleyen ya da görevi listeden kendi seçmiş kullanıcının ekranı
        // kendiliğinden değiştirilmez.
        gorevSec(gorev, {odak: false});
      }
      cizGorevler();
      cizSerit();
      return;
    }
    if (tur === 'adim' && gorev) {
      const g = S.gorevler.find(x => x.id === gorev);
      if (g) g.son_adim = Math.max(g.son_adim ?? -1, veri.n ?? -1);
      if (S.secili === gorev && Number.isFinite(veri.n) && !S.adimlar.some(a => a.n === veri.n)) {
        adimEkle({n: veri.n, zaman: veri.zaman ?? t, kaynak: veri.kaynak, araclar: Array.isArray(veri.araclar) ? veri.araclar : []});
        if (S.gorev) S.gorev.son_adim = Math.max(S.gorev.son_adim ?? -1, veri.n);
        if (el.sonAdim?.isConnected) cizNot();
      }
      cizSerit();
      return;
    }
    if (tur === 'kullanim' && gorev) {
      // Olay, görev seçili olmasa da saklanır: görev sonradan seçildiğinde panel bu çağrıyı henüz almadıysa
      // kaybolmaz, aldıysa (sayilan) ikinci kez toplanmaz. Kapının yeniden oynattığı olay da böylece çift sayılmaz.
      let m = S.kullanimOlay.get(gorev);
      if (!m) {
        if (S.kullanimOlay.size >= 40) S.kullanimOlay.delete(S.kullanimOlay.keys().next().value);
        S.kullanimOlay.set(gorev, m = new Map());
      }
      if (m.size >= 500) m.delete(m.keys().next().value);
      m.set(v.id ?? `kimliksiz:${++S.kimliksiz}`, {
        giris: Number.isFinite(veri.giris) ? veri.giris : 0,
        onbellek: Number.isFinite(veri.onbellek) ? veri.onbellek : 0,
        yazma: Number.isFinite(veri.yazma) ? veri.yazma : 0,
        adim: Number.isFinite(veri.adim) ? veri.adim : null,
        cikis: Number.isFinite(veri.cikis) ? veri.cikis : 0,
        bilinmiyor: !Number.isFinite(veri.giris) || !Number.isFinite(veri.cikis),
      });
      if (S.secili === gorev && S.gorev) {
        belirtecHesapla();
        cizSayaclar();
        if (Number.isFinite(veri.adim)) adimBelirtecYenile(veri.adim);
      }
      return;
    }
    if (tur === 'komut' && veri.id) {
      const k = S.komutlar.get(veri.id) ?? {id: veri.id, ad: veri.ad, gorev, olusturma: t};
      komutBirlestir({...k, durum: veri.ok ? 'uygulandi' : 'reddedildi', sonuc: veri.sonuc ?? null});
      cizKomutlar();
      return;
    }
    if (tur === 'tani' && S.detay) {
      S.detay.tani = veri.ozet ?? veri;
      S.detay.tani_zaman = t;
      if (S.bolum === 'cihaz') cizCihaz();
      if (S.bolum === 'ekran') ekranB.yenile();
      return;
    }
    if (tur === 'durum' && S.detay) {
      // Kalp atışı beklemeden gelen durum değişikliği (protokolde isteğe bağlı).
      S.detay.durum = {...(S.detay.durum ?? {}), ...veri};
      cizSerit();
      cizAcil();
    }
  }

  function etkinSay() {
    const c = {};
    for (const g of S.gorevler) c[g.durum ?? 'bilinmiyor'] = (c[g.durum ?? 'bilinmiyor'] ?? 0) + 1;
    // Liste sayfalı olduğu için yalnız artış/azalış yansıtılır; kesin sayı sonraki yüklemede panelden gelir.
    if (!S.gorevSonraki) {
      S.detay.durum_sayilari = c;
      S.detay.etkin_is = S.gorevler.filter(g => g.durum && !BITMIS.has(g.durum)).length;
    }
  }

  // ---------------------------------------------------------------- görevler

  function suzgecUyar(durum) {
    if (!S.suzgec) return true;
    if (S.suzgec === 'etkin') return !!durum && !BITMIS.has(durum);
    if (S.suzgec === 'biten') return BITMIS.has(durum);
    return S.suzgec === durum;
  }

  function cizGorevler() {
    el.suzgec.value = S.suzgec;
    const liste = S.gorevler.length
      ? h('ul', {class: 'gorev-listesi'}, S.gorevler.map(g => {
          const d = gorevDurum(g.durum);
          return h('li', {},
            h('button', {type: 'button', class: 'gorev-satir', dataset: {odak: `g:${g.id}`}, 'aria-pressed': String(S.secili === g.id), on: {click: () => gorevSec(g.id)}},
              h('span', {class: 'gorev-satir-ust'}, rozet(d.ad, d.ton), goreliZaman(g.guncelleme)),
              h('span', {class: 'gorev-satir-ad', text: gorevBasligi(g)}),
              h('span', {class: 'gorev-satir-alt'},
                h('code', {class: 'kimlik', text: g.id}),
                g.kalem ? kalemOzet(g.kalem) : null),
            ));
        }))
      : bosDurum('liste', S.suzgec ? 'Bu süzgeçte görev yok' : 'Henüz görev yok', S.suzgec ? 'Süzgeci "Tümü" yapın.' : 'Personel bir iş aldığında burada görünür.');
    odakKoru(el.gorevListe, () => el.gorevListe.replaceChildren(liste,
      S.gorevSonraki ? h('button', {type: 'button', class: 'dugme metin-dugme tam', dataset: {odak: 'daha'}, on: {click: dahaFazlaGorev}}, ik('asagi'), 'Daha fazla görev') : ''));
  }

  function gorevBasligi(g) {
    const tur = g.tur ? g.tur.replace(/_/g, ' ') : 'Görev';
    return tur.charAt(0).toLocaleUpperCase('tr') + tur.slice(1);
  }

  function kalemOzet(kalem) {
    const toplam = KALEM.reduce((a, [k]) => a + (kalem[k] ?? 0), 0);
    if (!toplam) return null;
    return h('span', {class: 'kucuk soluk sayi', text: `${sayi(kalem['5'] ?? 0)}/${sayi(toplam)} kalem tamam`});
  }

  async function suzgecDegis(v) {
    S.suzgec = v;
    try {
      const g = await api(`/ofisler/${ofisId}/gorevler?adet=30${v ? '&durum=' + v : ''}`);
      S.gorevler = g.gorevler;
      S.gorevSonraki = g.sonraki;
      cizGorevler();
      duyur(`${S.gorevler.length} görev listelendi`);
    } catch (e) {
      uyariGoster(`Görevler yüklenemedi: ${hataMetni(e)}`);
    }
  }

  async function dahaFazlaGorev(e) {
    const b = e.currentTarget;
    b.disabled = true;
    try {
      const g = await api(`/ofisler/${ofisId}/gorevler?adet=30&once=${encodeURIComponent(S.gorevSonraki)}${S.suzgec ? '&durum=' + S.suzgec : ''}`);
      const var_ = new Set(S.gorevler.map(x => x.id));
      S.gorevler.push(...g.gorevler.filter(x => !var_.has(x.id)));
      S.gorevSonraki = g.sonraki;
      cizGorevler();
    } catch (er) {
      b.disabled = false;
      uyariGoster(`Görevler yüklenemedi: ${hataMetni(er)}`);
    }
  }

  async function gorevSec(id, {odak = true} = {}) {
    S.secili = id;
    S.eliyle = odak;
    S.gorev = {...(S.gorevler.find(g => g.id === id) ?? {id})};
    S.belirtecTaban = S.gorev.belirtec ?? null;
    S.adimToplamTaban = null;
    S.sayilan = null;
    S.adimlar = [];
    S.adimDahaEski = null;
    cizGorevler();
    if (odak && matchMedia('(max-width: 759px)').matches) mobilSec('canli');
    cizCanli(true);
    await gorevYukle(id);
  }

  /** Seçili görevin belirteç sayacı: panelin toplamı + panelin henüz saymadığı (kapıdan gelen) kullanım olayları. */
  function belirtecHesapla() {
    if (!S.gorev) return;
    const t = {giris: 0, onbellek: 0, yazma: 0, cikis: 0, cagri: 0, bilinmeyen: 0, ...(S.belirtecTaban ?? {})};
    if (S.sayilan) {
      for (const [id, k] of S.kullanimOlay.get(S.gorev.id) ?? []) {
        if (S.sayilan.has(id)) continue;
        t.giris += k.giris;
        t.onbellek += k.onbellek;
        t.yazma += k.yazma ?? 0;
        t.cikis += k.cikis;
        t.cagri += 1;
        t.bilinmeyen += k.bilinmiyor ? 1 : 0;
      }
    }
    S.gorev.belirtec = t;
  }

  async function gorevYukle(id, {sessiz = false} = {}) {
    try {
      const r = await api(`/ofisler/${ofisId}/gorevler/${encodeURIComponent(id)}`);
      if (S.secili !== id || S.kapali) return;
      // İstek yoldayken kapıdan gelmiş, panele henüz ulaşmamış adımlar korunur (yoksa bir sonraki yenilemeye
      // kadar listede boşluk kalır).
      const sonN = r.adimlar.length ? r.adimlar[r.adimlar.length - 1].n : -1;
      const canli = S.adimlar.filter(a => a.n > sonN);
      S.gorev = r.gorev;
      S.belirtecTaban = r.gorev.belirtec ?? null;
      S.adimToplamTaban = r.adim_belirtec_toplam ?? null;
      S.sayilan = new Set(r.sayilan_kullanim ?? []);
      belirtecHesapla();
      S.adimlar = [...r.adimlar, ...canli];
      if (canli.length) S.gorev.son_adim = Math.max(S.gorev.son_adim ?? -1, canli[canli.length - 1].n);
      S.adimDahaEski = r.daha_eski;
      cizCanli();
      adimAlta(true);
    } catch (e) {
      if (S.secili !== id) return;
      if (e instanceof ApiHatasi && e.durum === 404 && S.canliGorev.has(id)) {
        // Panel bu görevi henüz almadı (süren işin olayları toplu gider): hata değildir. Hiçbir kullanım
        // sayılmamıştır; özet, adımlar ve sayaç kapıdan gelenlerle gösterilir.
        S.belirtecTaban = null;
        S.adimToplamTaban = null;
        S.sayilan = new Set();
        belirtecHesapla();
        cizCanli();
        adimAlta(true);
        return;
      }
      if (!sessiz) {
        S.gorev = {...S.gorev, _hata: e instanceof ApiHatasi && e.durum === 404 ? 'Bu görev panel kaydında yok (saklama sınırı nedeniyle silinmiş olabilir).' : hataMetni(e)};
        cizCanli();
      }
    }
  }

  // ---------------------------------------------------------------- canlı çalışma

  function cizCanli(yukleniyorMu = false) {
    const ust = h('div', {class: 'panel-ust'}, h('h2', {id: 'b-canli', text: 'Canlı çalışma'}));
    el.gorevBaslik = null;
    if (!S.secili || !S.gorev) {
      el.canliPanel.replaceChildren(ust, bosDurum('canli', 'Henüz görev yok', 'Personel bir iş aldığında adımları burada canlı akar.'));
      return;
    }
    const g = S.gorev;
    if (g._hata) {
      el.canliPanel.replaceChildren(ust, hataKutusu('Görev yüklenemedi', g._hata, h('button', {type: 'button', class: 'dugme ikincil', text: 'Yeniden dene', on: {click: () => gorevSec(g.id, {odak: false})}})));
      return;
    }
    el.gorevBaslik = canliBaslik(g);
    el.gorevNot = h('p', {class: 'gorev-not'});
    el.sayaclar = h('dl', {class: 'sayac-izgara'});
    el.kalem = h('div', {class: 'kalem-serit'});
    el.gorevEylem = h('div', {class: 'gorev-eylem'});
    el.sonAdim = h('span', {class: 'soluk kucuk sayi'});
    el.adimListe = h('ol', {class: 'adim-cizelge', 'aria-label': 'Adım zaman çizelgesi'});
    el.adimKutu = h('div', {class: 'adim-kutu', tabindex: '0', 'aria-label': 'Adımlar'});
    el.yeniAdim = h('button', {type: 'button', class: 'dugme yeni-adim', hidden: true, on: {click: () => adimAlta(true)}}, ik('asagi'), 'Yeni adım');
    el.adimKutu.addEventListener('scroll', () => {
      if (altaYakin(el.adimKutu)) el.yeniAdim.hidden = true;
    });
    const eskiAdim = S.adimDahaEski !== null && S.adimDahaEski !== undefined
      ? h('button', {type: 'button', class: 'dugme metin-dugme eski-yukle', on: {click: eskiAdimlar}}, ik('yukari'), 'Daha eski adımlar')
      : '';
    el.adimKutu.append(eskiAdim, el.adimListe);
    for (const a of S.adimlar) el.adimListe.append(adimDugumu(a));
    el.canliPanel.replaceChildren(
      ust,
      el.gorevBaslik,
      el.sayaclar,
      el.kalem,
      el.gorevNot,
      el.gorevEylem,
      h('div', {class: 'adim-ust'}, h('h3', {class: 'kucuk-baslik', text: 'Adımlar'}), el.sonAdim),
      el.adimsizNot = h('p', {class: 'soluk kucuk', hidden: true}),
      yukleniyorMu ? yukleniyor('Adımlar yükleniyor') : S.adimlar.length ? el.adimKutu : bosDurum('saat', 'Henüz adım yok', 'İlk adım gelince burada görünür.'),
      el.yeniAdim,
    );
    cizNot();
    cizSayaclar();
    cizKalem();
    cizGorevEylem();
  }

  function cizAdimsizNot() {
    if (!el.adimsizNot) return;
    const n = adimsizBelirtecNotu();
    el.adimsizNot.hidden = !n;
    el.adimsizNot.textContent = n ?? '';
  }

  function canliBaslik(g) {
    const d = gorevDurum(g.durum);
    const bitti = BITMIS.has(g.durum);
    return h('div', {class: 'canli-baslik'},
      h('div', {class: 'canli-ad'},
        h('h3', {text: gorevBasligi(g)}),
        h('code', {class: 'kimlik', text: g.id})),
      h('div', {class: 'canli-meta'},
        rozet(d.ad, d.ton, 'buyuk'),
        h('span', {class: 'meta-oge'}, h('span', {class: 'soluk', text: bitti ? 'Süre ' : 'Geçen '}),
          g.olusturma ? gecenSure(g.olusturma, bitti ? g.guncelleme : null) : h('span', {text: '—'})),
        g.kanal ? h('span', {class: 'meta-oge soluk', text: `Kanal: ${g.kanal === 'whatsapp' ? 'WhatsApp' : g.kanal}`}) : null,
        h('span', {class: 'meta-oge soluk'}, 'Güncelleme ', goreliZaman(g.guncelleme))),
    );
  }

  /** Görev özeti değişince adım çizelgesine (kaydırma, odak) dokunmadan üst kısmı tazeler. */
  function canliUstGuncelle() {
    if (!el.gorevBaslik?.isConnected || S.gorev?._hata) return cizCanli();
    const yeni = canliBaslik(S.gorev);
    el.gorevBaslik.replaceWith(yeni);
    el.gorevBaslik = yeni;
    cizNot();
    cizSayaclar();
    cizKalem();
    cizGorevEylem();
  }

  function cizNot() {
    const g = S.gorev;
    el.gorevNot.hidden = !g?.not;
    el.gorevNot.replaceChildren(...(g?.not ? [h('span', {class: 'soluk', text: 'Son not: '}), g.not] : []));
    const n = g?.son_adim;
    el.sonAdim.textContent = n !== null && n !== undefined ? `son adım ${n}` : '';
  }

  function cizSayaclar() {
    cizAdimsizNot();
    if (!el.sayaclar || !S.gorev) return;
    const g = S.gorev;
    const b = g.belirtec ?? {};
    const oge = (ad, deger, ipucu) => h('div', {class: 'sayac', title: ipucu}, h('dt', {text: ad}), h('dd', {class: 'sayi', text: sayi(deger)}));
    doldur(el.sayaclar,
      oge('Model çağrısı', g.model_cagri),
      oge('Araç çağrısı', g.arac_cagri),
      oge('Giriş belirteci', b.giris),
      oge('Önbellekten okunan', b.onbellek, 'Sağlayıcının önbellekten okuduğu girdi belirteci.'),
      b.yazma ? oge('Önbelleğe yazılan', b.yazma, 'Sağlayıcının önbelleğe yazdığı belirteç (önbellek oluşturma).') : null,
      oge('Çıkış belirteci', b.cikis),
      b.bilinmeyen ? oge('Kullanımı bilinmeyen çağrı', b.bilinmeyen, 'Sağlayıcı belirteç sayısı bildirmedi; sıfır sayılmadı.') : null,
    );
  }

  function cizKalem() {
    const k = S.gorev?.kalem;
    if (!k) {
      el.kalem.replaceChildren(h('p', {class: 'soluk kucuk', text: 'Kalem sınıfları bildirilmedi.'}));
      return;
    }
    const toplam = KALEM.reduce((a, [s]) => a + (k[s] ?? 0), 0);
    const cubuk = h('div', {class: 'kalem-cubuk', 'aria-hidden': 'true'});
    for (const [s] of KALEM) {
      if (!k[s]) continue;
      const p = h('span', {class: `kalem-parca s${s}`});
      p.style.setProperty('--oran', String(k[s] / toplam));
      cubuk.append(p);
    }
    doldur(el.kalem,
      h('div', {class: 'kalem-ust'}, h('h3', {class: 'kucuk-baslik', text: 'Kalemler'}), h('span', {class: 'soluk kucuk sayi', text: `toplam ${sayi(toplam)}`})),
      toplam ? cubuk : null,
      h('ul', {class: 'kalem-liste'}, KALEM.map(([s, ad]) =>
        h('li', {class: `kalem-oge s${s} ${k[s] ? '' : 'sifir'}`}, h('span', {class: 'kalem-isaret', 'aria-hidden': 'true'}), h('span', {class: 'kalem-sayi sayi', text: sayi(k[s] ?? 0)}), h('span', {class: 'kalem-ad', text: `${s} · ${ad}`})))),
    );
  }

  function cizGorevEylem() {
    if (!el.gorevEylem || !S.gorev) return;
    const g = S.gorev;
    const bitti = BITMIS.has(g.durum);
    const durakli = g.durum === 'paused_by_user';
    odakKoru(el.gorevEylem, () => el.gorevEylem.replaceChildren(
      h('div', {class: 'dugme-grup', role: 'group', 'aria-label': 'Görev komutları'},
        h('button', {type: 'button', class: 'dugme ikincil', dataset: {odak: 'beklet'}, disabled: bitti || durakli, on: {click: () => komutGonder('gorev_duraklat', g.id)}}, ik('beklet'), 'Beklet'),
        h('button', {type: 'button', class: 'dugme ikincil', dataset: {odak: 'devam'}, disabled: bitti, on: {click: () => komutGonder('gorev_devam', g.id)}}, ik('oynat'), 'Devam'),
        h('button', {type: 'button', class: 'dugme tehlike-cizgi', dataset: {odak: 'iptal'}, disabled: bitti, on: {click: async () => {
          if (await onayla({baslik: 'Görev iptal edilsin mi?', metin: 'Yeni adım başlamaz. Süren yazma aracın süresi kadar beklenir; sonucu belirsiz kalırsa öyle kaydedilir. İptal geri alınmaz.', onay: 'Görevi iptal et', tehlike: true})) komutGonder('gorev_iptal', g.id);
        }}}, ik('iptal'), 'İptal')),
      h('div', {class: 'komut-satir', role: 'status'}, komutRozeti(sonKomut(['gorev_duraklat', 'gorev_devam', 'gorev_iptal'], g.id))),
    ));
  }

  function adimDugumu(a) {
    const kaynak = KAYNAK[a.kaynak] ?? 'Kaynak bilinmiyor';
    return h('li', {class: 'adim', dataset: {n: String(a.n)}},
      h('div', {class: 'adim-bas'},
        h('span', {class: 'adim-no sayi', text: `Adım ${a.n}`}),
        h('time', {class: 'sayi soluk', text: saat(a.zaman), title: tarihSaat(a.zaman)}),
        h('span', {class: `kaynak k-${a.kaynak ?? 'bilinmiyor'}`, text: kaynak})),
      a.araclar?.length
        ? h('ul', {class: 'araclar'}, a.araclar.map(x => {
            const hl = aracHal(x.hal);
            return h('li', {class: `arac ton-${hl.ton} hal-${x.hal ?? 'bilinmiyor'}`}, ik(hl.ik), h('code', {class: 'arac-ad', text: x.ad}), h('span', {class: 'arac-hal', text: hl.ad}));
          }))
        : h('p', {class: 'soluk kucuk', text: 'Araç çağrısı yok'}),
      adimBelirtecSatiri(a),
    );
  }

  /** Adıma bağlı belirteç: sunucunun saydığı + panelin henüz saymadığı (kapıdan gelen) kullanım olayları. */
  function adimBelirteci(a) {
    let t = a.belirtec ? {giris: 0, onbellek: 0, yazma: 0, cikis: 0, cagri: 0, bilinmeyen: 0, ...a.belirtec} : null;
    if (S.sayilan && S.gorev) {
      for (const [id, k] of S.kullanimOlay.get(S.gorev.id) ?? []) {
        if (k.adim !== a.n || S.sayilan.has(id)) continue;
        t ??= {giris: 0, onbellek: 0, yazma: 0, cikis: 0, cagri: 0, bilinmeyen: 0};
        t.giris += k.giris;
        t.onbellek += k.onbellek;
        t.yazma += k.yazma ?? 0;
        t.cikis += k.cikis;
        t.cagri += 1;
        t.bilinmeyen += k.bilinmiyor ? 1 : 0;
      }
    }
    return t;
  }

  function adimBelirtecSatiri(a) {
    const t = adimBelirteci(a);
    if (!t) return h('p', {class: 'adim-belirtec soluk kucuk', text: 'Belirteç bildirilmedi'});
    const parcalar = [`Giriş ${sayi(t.giris)}`, `Önbellekten ${sayi(t.onbellek)}`];
    if (t.yazma) parcalar.push(`Önbelleğe yazılan ${sayi(t.yazma)}`);
    parcalar.push(`Çıkış ${sayi(t.cikis)}`, `${sayi(t.cagri)} model çağrısı`);
    if (t.bilinmeyen) parcalar.push(`${sayi(t.bilinmeyen)} çağrının kullanımı bilinmiyor`);
    return h('p', {class: 'adim-belirtec soluk kucuk sayi', text: parcalar.join(' · ')});
  }

  function adimBelirtecYenile(n) {
    const a = S.adimlar.find(x => x.n === n);
    const dugum = el.adimListe?.querySelector(`li.adim[data-n="${n}"] .adim-belirtec`);
    if (a && dugum) dugum.replaceWith(adimBelirtecSatiri(a));
  }

  /** Görev toplamı ile adımlara bağlanan toplam arasındaki fark (eski kayıt, adımı bildirilmeyen çağrı, budanmış adım). */
  function adimsizBelirtecNotu() {
    const g = S.gorev?.belirtec;
    if (!g || !S.adimToplamTaban || !S.sayilan) return null;
    const t = {giris: S.adimToplamTaban.giris ?? 0, cikis: S.adimToplamTaban.cikis ?? 0};
    for (const [id, k] of S.kullanimOlay.get(S.gorev.id) ?? []) {
      if (S.sayilan.has(id) || k.adim === null) continue;
      t.giris += k.giris;
      t.cikis += k.cikis;
    }
    const fg = (g.giris ?? 0) - t.giris;
    const fc = (g.cikis ?? 0) - t.cikis;
    if (fg <= 0 && fc <= 0) return null;
    return `Görev toplamının ${sayi(Math.max(0, fg))} giriş ve ${sayi(Math.max(0, fc))} çıkış belirteci bir adıma bağlanamadı (adımı bildirilmeyen çağrı ya da eski kayıt).`;
  }

  function adimEkle(a) {
    if (!el.adimListe || !el.canliPanel.contains(el.adimKutu)) {
      S.adimlar.push(a);
      cizCanli();
      adimAlta(true);
      return;
    }
    const alta = altaYakin(el.adimKutu);
    S.adimlar.push(a);
    S.adimlar.sort((x, y) => x.n - y.n);
    const dugum = adimDugumu(a);
    dugum.classList.add('yeni');
    const sonraki = [...el.adimListe.children].find(c => Number(c.dataset.n) > a.n);
    el.adimListe.insertBefore(dugum, sonraki ?? null);
    if (alta) adimAlta(false);
    else el.yeniAdim.hidden = false;
  }

  async function eskiAdimlar(e) {
    const b = e.currentTarget;
    b.disabled = true;
    try {
      const r = await api(`/ofisler/${ofisId}/gorevler/${encodeURIComponent(S.secili)}?once=${S.adimDahaEski}`);
      const ust = el.adimKutu.scrollHeight - el.adimKutu.scrollTop;
      const var_ = new Set(S.adimlar.map(a => a.n));
      S.adimlar = [...r.adimlar.filter(a => !var_.has(a.n)), ...S.adimlar];
      S.adimDahaEski = r.daha_eski;
      cizCanli();
      el.adimKutu.scrollTop = el.adimKutu.scrollHeight - ust;
    } catch (er) {
      b.disabled = false;
      uyariGoster(`Adımlar yüklenemedi: ${hataMetni(er)}`);
    }
  }

  function altaYakin(k) {
    return k.scrollHeight - k.scrollTop - k.clientHeight < 48;
  }

  function adimAlta(hemen) {
    if (!el.adimKutu) return;
    el.adimKutu.scrollTo({top: el.adimKutu.scrollHeight, behavior: hemen || azHareket() ? 'auto' : 'smooth'});
    if (el.yeniAdim) el.yeniAdim.hidden = true;
  }

  const azHareket = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---------------------------------------------------------------- sohbet

  function mesajlariEkle(liste, yer) {
    const alta = altaYakin(el.mesajKutu);
    const onceYukseklik = el.mesajKutu.scrollHeight - el.mesajKutu.scrollTop;
    const yeniler = [];
    for (const m of liste) {
      const key = m.anahtar ?? m.id;
      if (!key || !m.metin) continue;
      const eski = S.mesajlar.get(key);
      if (eski) {
        // Panel geçmişi yerel mesajı doğruladı: metin aynı, teslim bilgisi korunur.
        eski.zaman = m.zaman ?? eski.zaman;
        continue;
      }
      const kayit = {key, yon: m.yon, tur: m.tur ?? null, gorev: m.gorev ?? null, metin: m.metin, zaman: m.zaman ?? simdi(), teslim: m.teslim ?? null};
      kayit.dugum = mesajDugumu(kayit);
      S.mesajlar.set(key, kayit);
      yeniler.push(kayit);
    }
    if (!yeniler.length) return;
    if (yer === 'once') {
      el.mesajlar.prepend(...yeniler.map(m => m.dugum));
      el.mesajKutu.scrollTop = el.mesajKutu.scrollHeight - onceYukseklik;
    } else {
      for (const m of yeniler) el.mesajlar.append(m.dugum);
      if (alta || yeniler.some(m => m.teslim === 'yerel')) kaydirAlta(false);
    }
    el.eskiMesaj.hidden = !S.mesajSonraki;
    bosSohbet();
  }

  function bosSohbet() {
    const bos = el.mesajlar.querySelector('.bos-durum');
    if (S.mesajlar.size && bos) bos.remove();
    if (!S.mesajlar.size && !bos) el.mesajlar.append(bosDurum('sohbet', 'Henüz mesaj yok', 'Yazdığınız mesaj ofisteki dijital personele gider; WhatsApp\'tan yazılanlar da burada görünür.'));
  }

  function mesajDugumu(m) {
    const personel = m.yon === 'giden';
    const tur = MESAJ_TUR[m.tur] ?? (m.tur ? m.tur : '');
    const teslim = h('span', {class: 'teslim'});
    const dugum = h('div', {class: `mesaj ${personel ? 'personel' : 'yetkili'} ${SORUNLU_MESAJ.has(m.tur) ? 'hata' : ''}`},
      h('div', {class: 'mesaj-kim'}, personel ? 'Dijital personel' : 'Yetkili', tur ? h('span', {class: 'mesaj-tur', text: tur}) : null),
      h('div', {class: 'balon'}, h('p', {text: m.metin})),
      h('div', {class: 'mesaj-alt'},
        h('time', {class: 'sayi', text: kisaSaat(m.zaman), title: tarihSaat(m.zaman)}),
        m.gorev ? h('code', {class: 'kimlik kucuk', text: m.gorev}) : null,
        teslim),
    );
    dugum._teslim = teslim;
    teslimCiz(dugum, m.teslim);
    return dugum;
  }

  function teslimCiz(dugum, durum) {
    const t = TESLIM[durum];
    dugum._teslim.replaceChildren(t ? h('span', {class: `teslim-oge t-${durum}`}, ik(t.ik), t.metin) : '');
  }

  function teslimGuncelle(id, durum) {
    const m = S.mesajlar.get(id);
    if (!m || !TESLIM[durum]) return;
    if ((TESLIM[m.teslim]?.sira ?? -1) >= TESLIM[durum].sira) return;
    m.teslim = durum;
    teslimCiz(m.dugum, durum);
  }

  function mesajGonder() {
    const metin = el.yazi.value.trim();
    if (!metin) return;
    if (S.kapiDurum === 'yok') {
      duyur('Kapı yapılandırılmadı; mesaj gönderilemez.');
      return;
    }
    const id = crypto.randomUUID();
    mesajlariEkle([{anahtar: id, yon: 'gelen', tur: 'yetkili', metin, zaman: simdi(), teslim: 'yerel'}], 'sona');
    kapi.gonder(metin, id);
    // Mesajı yazan kişi sonucunu görmek ister: bu mesajdan doğan iş canlı çalışmaya gelsin.
    S.eliyle = false;
    el.yazi.value = '';
    el.yazi.focus();
  }

  async function eskiMesajlar() {
    if (!S.mesajSonraki || S.mesajYukleniyor) return;
    S.mesajYukleniyor = true;
    el.eskiMesaj.disabled = true;
    try {
      const m = await api(`/ofisler/${ofisId}/mesajlar?adet=40&once=${S.mesajSonraki}`);
      S.mesajSonraki = m.sonraki;
      mesajlariEkle(m.mesajlar, 'once');
      el.eskiMesaj.hidden = !S.mesajSonraki;
    } catch (e) {
      uyariGoster(`Mesajlar yüklenemedi: ${hataMetni(e)}`);
    } finally {
      S.mesajYukleniyor = false;
      el.eskiMesaj.disabled = false;
    }
  }

  function kaydirAlta(hemen) {
    el.mesajKutu.scrollTo({top: el.mesajKutu.scrollHeight, behavior: hemen || azHareket() ? 'auto' : 'smooth'});
  }

  function cizYaziNot() {
    const not = {
      yok: 'Kapı yapılandırılmadığı için panelden mesaj gönderilemez.',
      kopuk: 'Kapı bağlantısı yok: yazdığınız mesaj bağlantı gelince gönderilir.',
      yeniden: 'Yeniden bağlanılıyor: mesaj bağlantı gelince gönderilir.',
      baglaniyor: 'Kapıya bağlanılıyor.',
      bagli: S.ofisKapida === false ? 'Ofis şu an kapıya bağlı değil: mesaj kapıda bekler, ofis bağlanınca iletilir.' : 'Enter gönderir, Shift+Enter yeni satır.',
    }[S.kapiDurum];
    el.yaziNot.textContent = not ?? '';
    el.yazi.disabled = S.kapiDurum === 'yok';
    el.gonder.disabled = S.kapiDurum === 'yok';
  }

  // ---------------------------------------------------------------- denetim

  async function cizDenetim(eskiKayit = null) {
    const secim = h('select', {id: 'denetim-suzgec', on: {change: e => {
      S.denetimSuzgec = e.target.value;
      cizDenetim();
    }}}, [['', 'Bütün işler'], ...Object.entries(DENETIM).map(([k, d]) => [k, d.ad])].map(([v, ad]) => h('option', {value: v, text: ad, selected: v === S.denetimSuzgec})));
    const ust = h('div', {class: 'panel-ust'}, h('h2', {text: 'Denetim'}),
      h('div', {class: 'suzgec'}, h('label', {for: 'denetim-suzgec', class: 'kucuk soluk', text: 'Hüküm'}), secim));
    const aciklama = h('p', {class: 'soluk kucuk', text: 'Denetçi, dijital personelin "bitti" dediği her işi ofisteki iş kaydından bağımsız olarak yeniden denetler: her kalemin kanıtı var mı, programa yazılan her kayıt geri okunarak doğrulanmış mı, cevapsız soru kalmış mı, sonuç mesajı yetkiliye gerçekten gitmiş mi. İşe dokunmaz; yalnız hüküm verir ve kaydını tutar. Belge, firma ve tutar bilgisi merkeze gelmez; hangi kalemde olduğu ofiste "python -m kaos_ofis denetim" ile görülür.'});
    if (!eskiKayit) el.denetim.replaceChildren(h('section', {class: 'panel genis-panel'}, ust, yukleniyor('Denetim yükleniyor')));
    let r;
    try {
      const q = new URLSearchParams({adet: '50'});
      if (S.denetimSuzgec) q.set('sonuc', S.denetimSuzgec);
      if (eskiKayit) q.set('once', eskiKayit.sonraki);
      r = await api(`/ofisler/${ofisId}/denetim?${q.toString()}`);
    } catch (e) {
      el.denetim.replaceChildren(h('section', {class: 'panel genis-panel'}, ust, hataKutusu('Denetim yüklenemedi', hataMetni(e))));
      return;
    }
    if (S.bolum !== 'denetim') return;
    const kayitlar = [...(eskiKayit?.kayit ?? []), ...r.kayit];
    const ozetKart = (k, d) => h('div', {class: 'ozet-kart'}, h('div', {class: 'kucuk-baslik', text: d.ad}),
      h('div', {class: 'ozet-sayi sayi', text: sayi(r.sayim?.[k] ?? 0)}), h('div', {class: 'soluk kucuk', text: d.alt}));
    const bulgular = liste => (Array.isArray(liste) && liste.length
      ? h('ul', {class: 'duz-liste kucuk'}, liste.map(b => h('li', {text: bulguMetni(b)})))
      : h('span', {class: 'soluk', text: '—'}));
    const iseGit = id => h('button', {type: 'button', class: 'dugme metin-dugme', on: {click: () => {
      location.hash = `#/ofis/${ofisId}`;
      gorevSec(id);
    }}}, h('code', {text: id}));
    // Tetikçi: denetçinin hükmüne göre personeli yeniden harekete geçiren iç otomasyon (ofis servisinde çalışır).
    // Durum denetim cevabından okunur: sekme doğrudan açılınca ofis özeti henüz yüklenmemiş olabilir.
    const tetikDurum = r.tetik?.durum ?? S.detay?.durum?.tetikci ?? null;
    const tetikAcik = tetikDurum !== 'kapali';
    const tetikBilinmiyor = tetikDurum !== 'acik' && tetikDurum !== 'kapali';
    const tetikMetni = t => `${TETIK_EYLEM[t.eylem] ?? t.eylem}${t.deneme ? ` ${t.deneme}${t.en_fazla ? `/${t.en_fazla}` : ''}` : ''}`;
    const tetikHucre = x => {
      const parcalar = [];
      if (x.tetik) {
        const ts = TETIK_SONUC[x.tetik.sonuc] ?? {ad: x.tetik.sonuc, ton: 'notr'};
        parcalar.push(h('div', {class: 'kucuk'}, x.tetik.sonuc === 'yapildi' ? h('span', {text: `${tetikMetni(x.tetik)} · `}) : null, rozet(ts.ad, ts.ton)),
          h('div', {class: 'soluk kucuk'}, goreliZaman(x.tetik.zaman), h('span', {text: ` · ${TETIK_KAYNAK[x.tetik.kaynak] ?? x.tetik.kaynak}`})));
      }
      if (TETIKLENEBILIR.includes(x.sonuc)) {
        parcalar.push(h('button', {type: 'button', class: 'dugme ikincil kucuk-dugme', title: 'Deneme sınırına bakmadan personeli bu iş için şimdi tetikler',
          on: {click: () => komutGonder('gorev_tetikle', x.gorev)}}, ik('oynat'), 'Şimdi tetikle'));
      }
      return parcalar.length ? parcalar : h('span', {class: 'soluk', text: '—'});
    };
    const tetikBolumu = h('div', {class: 'tetikci-kutu'},
      h('div', {class: 'panel-ust'},
        h('h3', {class: 'kucuk-baslik', text: 'Tetikçi'}),
        h('div', {class: 'suzgec'},
          tetikBilinmiyor ? rozet('Durumu bilinmiyor', 'notr') : rozet(tetikAcik ? 'Açık' : 'Kapalı', tetikAcik ? 'iyi' : 'uyari'),
          h('button', {type: 'button', class: 'dugme ikincil', on: {click: () => komutGonder(tetikAcik ? 'tetikci_kapat' : 'tetikci_ac')}},
            tetikAcik ? 'Tetikçiyi kapat' : 'Tetikçiyi aç'))),
      h('p', {class: 'soluk kucuk', text: 'Zincir: kurallar → denetçi ve tetikçi → işi yapan personel. Denetçi bir işin takıldığını, kanıtı eksik kapatıldığını ya da cevap beklerken geciktiğini görürse tetikçi personeli kurallar dahilinde yeniden harekete geçirir. Varsayılan kurallar: takılan iş 10 dakika sonra kaldığı yerden sürdürülür (en fazla 2 kez); kanıtı eksik kalem bir kez programdan geri okutularak doğrulatılır, programa ikinci kez yazılmaz; cevap bekleyen iş için yetkiliye günde bir, en fazla 2 kez hatırlatılır. Deneme hakkı bitince iş insana bırakılır ve yetkiliye haber verilir. Model ya da süre tavanına dayanan iş tetiklenmez. Kurallar ofis ayarından değiştirilir; tetikçi ayrı bir servis değildir, ofis servisinin içinde çalışır.'}),
      h('div', {class: 'ozet-izgara'}, Object.entries(TETIK_SONUC).map(([k, d]) => h('div', {class: 'ozet-kart'},
        h('div', {class: 'kucuk-baslik', text: d.ad}), h('div', {class: 'ozet-sayi sayi', text: sayi(r.tetik?.sayim?.[k] ?? 0)})))),
      r.tetik?.son?.length
        ? h('div', {class: 'tablo-kutu', tabindex: '0', role: 'region', 'aria-label': 'Son tetiklemeler'},
            h('table', {class: 'tablo'},
              h('thead', {}, h('tr', {}, ['Zaman', 'Görev', 'Hüküm', 'Yapılan', 'Sonuç', 'Kaynak'].map(b => h('th', {scope: 'col', text: b})))),
              h('tbody', {}, r.tetik.son.map(t => {
                const ts = TETIK_SONUC[t.sonuc] ?? {ad: t.sonuc, ton: 'notr'};
                return h('tr', {},
                  h('td', {class: 'sayi', text: tarihSaat(t.zaman)}),
                  h('td', {}, h('code', {text: t.gorev})),
                  h('td', {text: denetimHukum(t.hukum).ad}),
                  h('td', {text: tetikMetni(t)}),
                  h('td', {}, rozet(ts.ad, ts.ton)),
                  h('td', {class: 'soluk', text: TETIK_KAYNAK[t.kaynak] ?? t.kaynak}));
              }))))
        : h('p', {class: 'soluk kucuk', text: 'Henüz tetikleme yok.'}));
    const isTablosu = r.isler.length
      ? h('div', {class: 'tablo-kutu', tabindex: '0', role: 'region', 'aria-label': 'İşlerin son denetim hükmü'},
          h('table', {class: 'tablo'},
            h('thead', {}, h('tr', {}, ['Görev', 'Tür', 'Personelin dediği', 'Denetim hükmü', 'Bulgular', 'Tetikçi', 'Denetim zamanı'].map(b => h('th', {scope: 'col', text: b})))),
            h('tbody', {}, r.isler.map(x => {
              const d = denetimHukum(x.sonuc);
              const g = gorevDurum(x.iddia);
              return h('tr', {},
                h('td', {}, iseGit(x.gorev)),
                h('td', {class: 'soluk', text: x.tur || '—'}),
                h('td', {}, rozet(g.ad, g.ton)),
                h('td', {}, rozet(d.ad, d.ton)),
                h('td', {}, bulgular(x.bulgular)),
                h('td', {}, tetikHucre(x)),
                h('td', {class: 'sayi'}, goreliZaman(x.zaman)));
            }))))
      : bosDurum('tik', S.denetimSuzgec ? 'Bu hükümde iş yok' : 'Henüz denetlenmiş iş yok',
          'Personel bir işi kapattığında (ya da iş 24 saati aştığında) denetçi en geç bir dakika içinde hükmünü verir ve burada görünür.');
    const kayitTablosu = kayitlar.length
      ? h('div', {class: 'tablo-kutu', tabindex: '0', role: 'region', 'aria-label': 'Denetim kaydı'},
          h('table', {class: 'tablo'},
            h('thead', {}, h('tr', {}, ['Zaman', 'Görev', 'Personelin dediği', 'Hüküm', 'Bulgular'].map(b => h('th', {scope: 'col', text: b})))),
            h('tbody', {}, kayitlar.map(x => {
              const d = denetimHukum(x.sonuc);
              return h('tr', {},
                h('td', {class: 'sayi', text: tarihSaat(x.zaman)}),
                h('td', {}, h('code', {text: x.gorev})),
                h('td', {text: gorevDurum(x.iddia).ad}),
                h('td', {}, rozet(d.ad, d.ton)),
                h('td', {}, bulgular(x.bulgular)));
            }))))
      : h('p', {class: 'soluk kucuk', text: 'Denetim kaydı boş.'});
    const dahaEski = r.sonraki
      ? h('button', {type: 'button', class: 'dugme ikincil', on: {click: () => cizDenetim({kayit: kayitlar, sonraki: r.sonraki})}}, 'Daha eski kayıtlar')
      : null;
    el.denetim.replaceChildren(h('section', {class: 'panel genis-panel'},
      ust,
      aciklama,
      h('div', {class: 'ozet-izgara'}, Object.entries(DENETIM).map(([k, d]) => ozetKart(k, d))),
      h('h3', {class: 'kucuk-baslik', text: 'İşlerin son hükmü'}),
      isTablosu,
      tetikBolumu,
      h('h3', {class: 'kucuk-baslik', text: 'Denetim kaydı'}),
      h('p', {class: 'soluk kucuk', text: 'Hüküm her değiştiğinde bir satır eklenir; kayıt düzeltilmez, silinmez (panel son 5000 satırı tutar, ofiste tamamı durur).'}),
      kayitTablosu,
      dahaEski,
    ));
  }

  // ---------------------------------------------------------------- kullanım

  async function cizKullanim() {
    const secim = h('select', {id: 'kullanim-gun', on: {change: e => {
      S.kullanimGun = e.target.value;
      cizKullanim();
    }}}, [['1', 'Bugün'], ['7', 'Son 7 gün'], ['14', 'Son 14 gün'], ['30', 'Son 30 gün'], ['90', 'Son 90 gün']].map(([v, ad]) => h('option', {value: v, text: ad, selected: v === S.kullanimGun})));
    const ust = h('div', {class: 'panel-ust'}, h('h2', {text: 'Model kullanımı'}),
      h('div', {class: 'suzgec'}, h('label', {for: 'kullanim-gun', class: 'kucuk soluk', text: 'Dönem'}), secim));
    el.kullanim.replaceChildren(h('section', {class: 'panel genis-panel'}, ust, yukleniyor('Kullanım yükleniyor')));
    let r;
    try {
      r = await api(`/ofisler/${ofisId}/kullanim?gun=${S.kullanimGun}`);
    } catch (e) {
      el.kullanim.replaceChildren(h('section', {class: 'panel genis-panel'}, ust, hataKutusu('Kullanım yüklenemedi', hataMetni(e))));
      return;
    }
    if (S.bolum !== 'kullanim') return;
    const toplam = {cagri: 0, giris: 0, onbellek: 0, yazma: 0, cikis: 0, bilinmeyen: 0};
    for (const s of r.satirlar) for (const k of Object.keys(toplam)) toplam[k] += s[k] ?? 0;
    const fiyatVar = r.fiyat?.tanimli === true;
    const NEDEN = {fiyat_yok: 'Bu model için fiyat tanımlı değil', onbellek_fiyati_yok: 'Önbellek okuma fiyatı tanımlı değil', yazma_fiyati_yok: 'Önbellek yazma fiyatı tanımlı değil'};
    const usd = n => (n === null || n === undefined || !Number.isFinite(n) ? '—' : `$${n.toLocaleString('tr-TR', {minimumFractionDigits: 2, maximumFractionDigits: n < 1 ? 4 : 2})}`);
    const tutarKart = (ad, o) => {
      if (!o) return null;
      const alt = o.hesaplanamayan ? `alt sınır: ${sayi(o.hesaplanamayan)} satırın fiyatı eksik` : o.alt_sinir ? 'alt sınır: kullanımı bilinmeyen çağrı var' : 'tahmini';
      return h('div', {class: 'ozet-kart'}, h('div', {class: 'kucuk-baslik', text: ad}), h('div', {class: 'ozet-sayi sayi', text: usd(o.usd)}), h('div', {class: 'soluk kucuk', text: alt}));
    };
    const ozetKart = (ad, v, alt) => h('div', {class: 'ozet-kart'}, h('div', {class: 'kucuk-baslik', text: ad}), h('div', {class: 'ozet-sayi sayi', text: sayi(v)}), alt ? h('div', {class: 'soluk kucuk', text: alt}) : null);
    const tablo = r.satirlar.length
      ? h('div', {class: 'tablo-kutu', tabindex: '0', role: 'region', 'aria-label': 'Gün ve model bazında kullanım'},
          h('table', {class: 'tablo'},
            h('thead', {}, h('tr', {}, ['Gün', 'Model', 'Profil', 'Çağrı', 'Giriş', 'Önbellekten', 'Önbelleğe yazılan', 'Çıkış', 'Kullanımı bilinmeyen', ...(fiyatVar ? ['Tahmini tutar'] : [])].map((b, i) => h('th', {scope: 'col', class: i > 2 ? 'sag' : '', text: b})))),
            h('tbody', {}, r.satirlar.map(s => h('tr', {},
              h('td', {class: 'sayi', text: gunAdi(s.gun)}),
              h('td', {}, h('code', {text: s.model})),
              h('td', {class: 'soluk', text: s.profil || '—'}),
              ...['cagri', 'giris', 'onbellek', 'yazma', 'cikis', 'bilinmeyen'].map(k => h('td', {class: 'sag sayi', text: sayi(s[k] ?? 0)})),
              fiyatVar ? h('td', {class: 'sag sayi', text: usd(s.tutar), title: s.tutar === null || s.tutar === undefined ? NEDEN[s.tutar_neden] ?? '' : ''}) : null,
            ))),
            h('tfoot', {}, h('tr', {}, h('th', {scope: 'row', colspan: '3', text: 'Toplam'}),
              ...['cagri', 'giris', 'onbellek', 'yazma', 'cikis', 'bilinmeyen'].map(k => h('td', {class: 'sag sayi', text: sayi(toplam[k])})),
              fiyatVar ? h('td', {class: 'sag sayi', text: usd(r.tutar?.secili?.usd)}) : null)),
          ))
      : bosDurum('grafik', 'Bu dönemde model çağrısı yok', 'Ofis model kullandıkça gün ve model bazında burada sayılır.');
    let gecit;
    if (r.gecit === null) gecit = h('p', {class: 'soluk kucuk', text: 'Model geçidinin kendi sayacı bu panele bağlı değil (yönetim adresi yapılandırılmadı).'});
    else if (r.gecit.hata) gecit = h('p', {class: 'kucuk ton-kotu-metin', text: `Model geçidinin sayacı okunamadı: ${r.gecit.hata}`});
    else gecit = gecitOzeti(r.gecit.veri);
    el.kullanim.replaceChildren(h('section', {class: 'panel genis-panel'},
      ust,
      h('div', {class: 'ozet-izgara'},
        ozetKart('Çağrı', toplam.cagri),
        ozetKart('Giriş belirteci', toplam.giris),
        ozetKart('Önbellekten', toplam.onbellek),
        ozetKart('Önbelleğe yazılan', toplam.yazma),
        ozetKart('Çıkış belirteci', toplam.cikis),
        ozetKart('Kullanımı bilinmeyen çağrı', toplam.bilinmeyen, 'sıfır sayılmadı'),
        fiyatVar ? tutarKart('Tahmini tutar: bugün', r.tutar?.bugun) : null,
        fiyatVar ? tutarKart('Tahmini tutar: bu ay', r.tutar?.ay) : null,
        fiyatVar ? tutarKart(`Tahmini tutar: ${r.bas === r.bit ? 'seçili gün' : 'seçili dönem'}`, r.tutar?.secili) : null),
      tablo,
      h('p', {class: 'soluk kucuk', text: `Kaynak: ofisin bildirdiği kullanım olayları (${r.bas} – ${r.bit}, Türkiye saati). ${fiyatVar
        ? 'Tutarlar tahmindir: yöneticinin panele girdiği model fiyatlarıyla (USD, milyon belirteç başına) hesaplanır; faturanın yerine geçmez.'
        : 'Fiyat bilgisi tanımlı olmadığı için tutar gösterilmez.'}`}),
      r.fiyat?.hata ? h('p', {class: 'kucuk ton-kotu-metin', text: r.fiyat.hata}) : null,
      h('h3', {class: 'kucuk-baslik', text: 'Model geçidinin sayacı'}),
      gecit,
    ));
  }

  /** Model geçidinin kendi sayacı (merkez/model, `/v1/yonetim/kullanim` cevabı). Tanınmayan biçim ham gösterilir:
   *  geçit panelden önce güncellenirse veri saklanmış olmaz. */
  function gecitOzeti(v) {
    if (!v || typeof v !== 'object' || !Array.isArray(v.gunluk) || !Array.isArray(v.son30)) {
      return h('pre', {class: 'ham-veri', text: JSON.stringify(v, null, 2).slice(0, 4000)});
    }
    const a = v.ayar ?? {};
    const sutunlar = [['cagri', 'Çağrı'], ['giris', 'Giriş'], ['cikis', 'Çıkış'], ['bilinmeyen', 'Kullanımı bilinmeyen'], ['hata', 'Hatalı çağrı']];
    const tablo = (etiket, ilk, satirlar, hucre) => h('div', {class: 'tablo-kutu', tabindex: '0', role: 'region', 'aria-label': etiket},
      h('table', {class: 'tablo'},
        h('thead', {}, h('tr', {}, ilk.map(b => h('th', {scope: 'col', text: b})), sutunlar.map(([, b]) => h('th', {scope: 'col', class: 'sag', text: b})))),
        h('tbody', {}, satirlar.map(s => h('tr', {}, hucre(s), sutunlar.map(([k]) => h('td', {class: 'sag sayi', text: sayi(s[k])})))))));
    const oge = (ad, deger) => h('div', {}, h('dt', {text: ad}), h('dd', {}, deger));
    const gun = typeof v.gun === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v.gun) ? v.gun : null;
    return h('div', {class: 'gecit'},
      h('p', {class: 'soluk kucuk', text: 'Merkezdeki model geçidinin kendi kaydıdır; ofisin bildirdiğinden bağımsız tutulur. İş açılmadan yapılan çağrılar (gelen mesajın sınıflandırılması gibi) yalnız burada görünür. Geçidin günü UTC ile döner: Türkiye saatiyle 03:00.'}),
      h('dl', {class: 'gecit-ozet'},
        oge('Bugün kullanılan belirteç', h('span', {class: 'sayi', text: sayi(v.bugun_toplam)})),
        oge('Günlük tavan', a.gunluk_tavan > 0 ? h('span', {class: 'sayi', text: `${sayi(a.gunluk_tavan)} belirteç`}) : 'Tanımlı değil'),
        oge('Geçitte ofis', a.askida ? rozet('Askıda', 'uyari') : rozet('Etkin', 'iyi'))),
      v.gunluk.length
        ? [h('p', {class: 'kucuk', text: `${gun ? gunAdi(gun) + ' günü (UTC)' : 'Seçili gün'}, takma ad ve model bazında:`}),
           tablo('Geçit sayacı, gün içi', ['Takma ad', 'Model'], v.gunluk,
             s => [h('td', {}, h('code', {text: s.takma})), h('td', {}, h('code', {text: s.model}))])]
        : h('p', {class: 'soluk kucuk', text: `${gun ? gunAdi(gun) + ' günü (UTC)' : 'Seçili gün'} için geçitte çağrı kaydı yok.`}),
      v.son30.length
        ? h('details', {class: 'gecit-gecmis'},
            h('summary', {text: `Geçidin son ${sayi(v.son30.length)} günü`}),
            tablo('Geçit sayacı, gün toplamları', ['Gün (UTC)'], v.son30, s => [h('td', {class: 'sayi', text: /^\d{4}-\d{2}-\d{2}$/.test(s.gun ?? '') ? gunAdi(s.gun) : String(s.gun ?? '—')})]))
        : null,
    );
  }

  // ---------------------------------------------------------------- cihaz

  function cizCihaz() {
    if (!S.detay) {
      el.cihaz.replaceChildren(yukleniyor());
      return;
    }
    const d = S.detay;
    const c = d.cihaz;
    const iptalEdildi = c && d.nesil < d.nesil_min;
    const satir = (ad, deger) => h('div', {class: 'tanim'}, h('dt', {text: ad}), h('dd', {}, deger ?? '—'));
    const cihazKart = h('section', {class: 'panel kart'},
      h('div', {class: 'panel-ust'}, h('h2', {text: 'Cihaz'}), iptalEdildi ? rozet('Kimlik iptal edildi', 'kotu') : c ? rozet('Eşleşmiş', 'iyi') : rozet('Eşleşmedi', 'bilinmiyor')),
      c
        ? h('dl', {class: 'tanim-listesi'},
            satir('Cihaz adı', c.ad),
            satir('İşletim sistemi', c.isletim),
            satir('Yazılım sürümü', d.yazilim ?? c.surum),
            satir('Eşleşme', c.eslesme ? tarihSaat(c.eslesme) : null),
            satir('Kimlik nesli', h('span', {class: 'sayi', text: `${d.nesil} (kabul edilen en düşük: ${d.nesil_min})`})),
            satir('Makine kilidi', c.makine ? `Bu bilgisayara kilitli (iz …${c.makine})` : 'Yok (eski sürüm; yazılım güncellenince kilitlenir)'),
            satir('Son kalp atışı', d.son_kalp ? goreliZaman(d.son_kalp) : 'yok'),
            c.iptal ? satir('İptal', tarihSaat(c.iptal)) : null)
        : bosDurum('anahtar', 'Bu ofiste eşleşmiş cihaz yok', 'Bu paneli kurulum yapılacak bilgisayarda açın ve "Bu bilgisayara kur" deyin.'),
      d.makine_red ? h('p', {class: 'bilgi-satir', role: 'alert'}, ik('engel'),
        h('span', {}, h('strong', {text: 'Bu ofisin kimliği başka bir bilgisayardan kullanılmak istendi ve reddedildi. '}),
          `${d.makine_red.sayi} istek, ilki ${tarihSaat(d.makine_red.ilk)}, sonuncusu ${tarihSaat(d.makine_red.son)}. Kimlik kurulduğu bilgisayarın dışına çıkmış olabilir: "Cihazı iptal et" deyip yeniden eşleştirin.`)) : null,
      d.esleme_bitis ? h('p', {class: 'bilgi-satir'}, ik('saat'),
        h('span', {}, 'Bekleyen bir eşleştirme kodu var, kalan süre ', kalanSure(d.esleme_bitis), '. Kod güvenlik için yalnız üretildiğinde gösterilir; "Bu bilgisayara kur" yenisini üretir.')) : null,
      h('div', {class: 'dugme-grup'},
        h('button', {type: 'button', class: 'dugme birincil', dataset: {odak: 'kod'}, on: {click: yeniKod}}, ik(c ? 'anahtar' : 'asagi'), c ? 'Yeniden eşleştir' : 'Bu bilgisayara kur'),
        c && !iptalEdildi ? h('button', {type: 'button', class: 'dugme tehlike-cizgi', dataset: {odak: 'iptal'}, on: {click: cihazIptal}}, ik('engel'), 'Cihazı iptal et') : null,
        h('button', {type: 'button', class: `dugme ${d.ofis.askida ? 'ikincil' : 'tehlike-cizgi'}`, dataset: {odak: 'aski'}, on: {click: askiDegistir}}, ik(d.ofis.askida ? 'oynat' : 'beklet'), d.ofis.askida ? 'Askıdan çıkar' : 'Ofisi askıya al')),
    );

    const hedefHal = (ad, x, yapilandi) => {
      const ton = x.durum === 'iletildi' ? 'tamam' : x.durum === 'iletilemedi' ? 'kotu' : 'notr';
      const metin = {iletildi: 'İletildi', iletilemedi: 'İletilemedi', bekliyor: 'Bekliyor'}[x.durum] ?? x.durum;
      return h('div', {class: 'hedef-hal'},
        h('span', {class: 'soluk', text: `${ad}: `}), rozet(metin, ton),
        x.durum === 'iletilemedi' ? h('span', {class: 'kucuk', text: ` ${x.hata ?? ''}${x.sonraki ? ` · sonraki deneme ${kisaSaat(x.sonraki)}` : ''}${yapilandi ? '' : ' · yönetim adresi yapılandırılmadı'}`}) : null);
    };
    const islemKart = h('section', {class: 'panel kart'},
      h('div', {class: 'panel-ust'}, h('h2', {text: 'Kapı ve model geçidine bildirim'})),
      h('p', {class: 'soluk kucuk', text: 'Eşleştirme, cihaz iptali ve askı kapıya ve model geçidine bildirilir. Ulaşmayan bildirim gizlenmez, kendiliğinden yeniden denenir; "Yenile" de bir deneme yapar.'}),
      d.islemler?.length
        ? h('ul', {class: 'islem-listesi', tabindex: '0', 'aria-label': 'Bildirim geçmişi, en yenisi üstte'}, d.islemler.map(i => h('li', {class: 'islem'},
            h('div', {class: 'islem-ust'}, h('strong', {text: ISLEM_ADI[i.tur] ?? i.tur}), h('time', {class: 'soluk kucuk sayi', text: tarihSaat(i.zaman)})),
            hedefHal('Kapı', i.kapi, d.yonetim?.kapi), hedefHal('Model geçidi', i.model, d.yonetim?.model))))
        : h('p', {class: 'soluk', text: 'Henüz yönetim işlemi yok.'}),
    );

    const taniVeri = d.tani && typeof d.tani === 'object' ? d.tani : {};
    const tani = Object.entries(taniVeri).filter(([k]) => !['kotu', 'uyari', 'toplam'].includes(k));
    const taniSonuc = Number.isFinite(taniVeri.toplam)
      ? rozet(`${sayi(taniVeri.toplam)} denetim: ${sayi(taniVeri.kotu ?? 0)} sorun, ${sayi(taniVeri.uyari ?? 0)} uyarı`,
          taniVeri.kotu ? 'kotu' : taniVeri.uyari ? 'uyari' : 'iyi')
      : null;
    const taniKart = h('section', {class: 'panel kart'},
      h('div', {class: 'panel-ust'}, h('h2', {text: 'Tanı'}),
        h('button', {type: 'button', class: 'dugme ikincil', dataset: {odak: 'tani'}, on: {click: () => komutGonder('tani')}}, ik('tani'), 'Tanı çalıştır')),
      komutRozeti(sonKomut(['tani'])),
      tani.length || taniSonuc
        ? [taniSonuc ? h('div', {}, taniSonuc) : null,
           h('dl', {class: 'tanim-listesi'}, tani.map(([k, v]) => satir(...taniSatiri(k, v))),
             satir('Son tanı', d.tani_zaman ? tarihSaat(d.tani_zaman) : null)),
           h('p', {class: 'soluk kucuk', text: 'Her satır ayrı bir denetimdir; biri ötekinin kanıtı sayılmaz. Model geçidinin kimliği kabul etmesi, modelin cevap verdiğini göstermez.'})]
        : h('p', {class: 'soluk', text: 'Tanı özeti yok. "Tanı çalıştır" salt-okur bir denetim başlatır; sonuç olay olarak gelir.'}),
      d.sayilar && Object.keys(d.sayilar).length
        ? h('div', {}, h('h3', {class: 'kucuk-baslik', text: 'Son kalp atışındaki sayılar'}),
            h('dl', {class: 'tanim-listesi'}, Object.entries(d.sayilar).map(([k, v]) => satir(sayacAdi(k), h('span', {class: 'sayi', text: sayi(v)})))))
        : null,
    );

    const komutlar = [...S.komutlar.values()].sort((a, b) => b.olusturma - a.olusturma).slice(0, 20);
    const komutKart = h('section', {class: 'panel kart genis'},
      h('div', {class: 'panel-ust'}, h('h2', {text: 'Komut geçmişi'})),
      komutlar.length
        ? h('div', {class: 'tablo-kutu', tabindex: '0', role: 'region', 'aria-label': 'Komut geçmişi'}, h('table', {class: 'tablo'},
            h('thead', {}, h('tr', {}, ['Komut', 'Görev', 'Durum', 'Verildi', 'Yol', 'Sonuç'].map(b => h('th', {scope: 'col', text: b})))),
            h('tbody', {}, komutlar.map(k => {
              const kd = KOMUT_DURUM[k.durum] ?? KOMUT_DURUM.bekliyor;
              return h('tr', {},
                h('td', {text: KOMUT_ADI[k.ad] ?? k.ad}),
                h('td', {}, k.gorev ? h('code', {class: 'kimlik', text: k.gorev}) : '—'),
                h('td', {}, rozet(kd.ad, kd.ton)),
                h('td', {class: 'sayi', text: tarihSaat(k.olusturma)}),
                h('td', {class: 'soluk', text: k.iletim === 'kalp' ? 'kalp atışı' : k.iletim === 'kapi' ? 'kapı' : k.kaynak === 'ofis' ? 'ofis (WhatsApp)' : '—'}),
                h('td', {text: k.sonuc ?? k.not ?? ''}));
            }))))
        : h('p', {class: 'soluk', text: 'Henüz komut verilmedi.'}),
    );
    const paketKart = h('section', {class: 'panel kart'},
      h('div', {class: 'panel-ust'}, h('h2', {text: 'Kurulum'})),
      h('p', {class: 'soluk kucuk', text: 'Kurulum bu panelden başlar: bu ofisin Cihaz bölümünde "' + (c ? 'Yeniden eşleştir' : 'Bu bilgisayara kur') + '" deyin; kurulum bağlantısı çıkar, kurulacak bilgisayarda o bağlantıya tıklanır. Kurulum tek tıktır: açılan penceredeki bağlantı (ya da "Bu bilgisayara kur" düğmesi) küçük bir kurulum dosyası indirir; dosya açılınca kurulum paketini bu panelden kendisi indirir, ofisin kodunu kendisi girer, onay sormadan kurar ve bitince paneli bu ofisin sayfasında açar. Paketi elden ya da bellekle taşımak, kod yazmak gerekmez.'}),
      h('div', {class: 'dugme-grup'},
        h('button', {type: 'button', class: 'dugme birincil', on: {click: yeniKod}}, ik('asagi'), c ? 'Bu bilgisayara yeniden kur' : 'Bu bilgisayara kur')),
      paketSurumu());
    odakKoru(el.cihaz, () => el.cihaz.replaceChildren(h('div', {class: 'kart-izgara'}, cihazKart, paketKart, islemKart, taniKart, komutKart)));
  }

  async function yeniKod() {
    const d = S.detay;
    if (d.cihaz && !(d.nesil < d.nesil_min)) {
      const evet = await onayla({
        baslik: 'Yeniden eşleştirme kodu üretilsin mi?',
        metin: 'Kod kullanıldığında yeni cihaz yeni kimlik nesli alır ve şu anki cihazın kimliği geçersiz olur. Kod kullanılmazsa şu anki cihaz çalışmaya devam eder.',
        onay: 'Kod üret',
      });
      if (!evet) return;
    }
    try {
      const e = await api(`/ofisler/${ofisId}/esleme-kodu`, {yontem: 'POST'});
      S.detay.esleme_bitis = e.bitis;
      cizCihaz();
      const pen = eslemeGoster(e, d.ofis.ad, {ofisId});
      eslemeAcik = {pen, nesil: d.nesil};
      // Pencereyi kullanıcı kapattıysa komutu çalıştırmış olabilir: sonuç görünsün diye panel bir kez okunur.
      pen.addEventListener('close', () => {
        if (eslemeAcik?.pen !== pen) return;
        eslemeAcik = null;
        if (!S.kapali) yenile(false);
      });
    } catch (er) {
      uyariGoster(`Kod üretilemedi: ${hataMetni(er)}`);
      cizCihaz();
    }
  }

  async function cihazIptal() {
    const evet = await onayla({
      baslik: 'Cihaz kimliği iptal edilsin mi?',
      metin: [
        'Kapı, model geçidi ve panel bu cihazın anahtarını reddeder. Ofisteki dijital personel yeni bir eşleştirme koduyla yeniden eşleşene kadar çalışamaz.',
        'Bu işlem geri alınmaz.',
      ],
      onay: 'Cihazı iptal et',
      tehlike: true,
    });
    if (!evet) return;
    try {
      const r = await api(`/ofisler/${ofisId}/cihaz-iptal`, {yontem: 'POST'});
      await yenile(false);
      const i = r.islemler?.[0];
      duyur(`Cihaz iptal edildi. Kapı: ${i?.kapi?.durum ?? '?'}, model geçidi: ${i?.model?.durum ?? '?'}`);
    } catch (e) {
      uyariGoster(`İptal edilemedi: ${hataMetni(e)}`);
    }
  }

  async function askiDegistir() {
    const askida = !S.detay.ofis.askida;
    const evet = await onayla(askida
      ? {baslik: 'Ofis askıya alınsın mı?', metin: 'Kapı bu ofisin bağlantısını kapatır, model geçidi çağrıları reddeder. Personel model gerektiren işleri yapamaz. Askı istendiğinde kaldırılabilir.', onay: 'Askıya al', tehlike: true}
      : {baslik: 'Askı kaldırılsın mı?', metin: 'Kapı ve model geçidi bu ofisi yeniden kabul eder.', onay: 'Askıdan çıkar'});
    if (!evet) return;
    try {
      await api(`/ofisler/${ofisId}/aski`, {yontem: 'POST', govde: {askida}});
      await yenile(false);
      duyur(askida ? 'Ofis askıya alındı' : 'Askı kaldırıldı');
    } catch (e) {
      uyariGoster(`İşlem yapılamadı: ${hataMetni(e)}`);
    }
  }

  // ---------------------------------------------------------------- bölüm ve sekmeler

  function bolumGoster(ad) {
    const onceki = S.bolum;
    S.bolum = BOLUMLER.some(b => b[0] === ad) ? ad : 'calisma';
    for (const [k] of BOLUMLER) {
      const secili = k === S.bolum;
      bolumler[k].hidden = !secili;
      const t = kok.querySelector(`#t-${k}`);
      t.setAttribute('aria-selected', String(secili));
      t.tabIndex = secili ? 0 : -1;
      if (secili) t.setAttribute('aria-current', 'page');
      else t.removeAttribute('aria-current');
    }
    if (S.bolum === 'denetim') cizDenetim();
    if (S.bolum === 'kullanim') cizKullanim();
    if (S.bolum === 'cihaz') cizCihaz();
    if (S.bolum === 'ekran') ekranB.goster();
    else if (onceki === 'ekran') ekranB.gizle();
    // Gizli bölümün kaydırma konumu tutulmaz: çalışma bölümüne dönüşte sohbet ve adımlar en sondan açılır.
    if (S.bolum === 'calisma' && onceki !== 'calisma') {
      kaydirAlta(true);
      adimAlta(true);
    }
  }

  function mobilSec(ad) {
    S.mobil = ad;
    for (const [k] of MOBIL) {
      const secili = k === ad;
      const t = kok.querySelector(`#m-${k}`);
      t.setAttribute('aria-selected', String(secili));
      t.tabIndex = secili ? 0 : -1;
      kok.querySelector(`#p-${k}`).classList.toggle('mobil-etkin', secili);
    }
    if (ad === 'sohbet') kaydirAlta(true);
  }

  bolumGoster(S.bolum);
  mobilSec(S.mobil);
  cizGorevler();
  bosSohbet();
  cizYaziNot();
  yukle();

  return {
    kok,
    ofisId,
    bolum: bolumGoster,
    kapat() {
      S.kapali = true;
      clearTimeout(varlikZaman);
      ekranB.kapat();
      kapi.durdur();
    },
  };
}

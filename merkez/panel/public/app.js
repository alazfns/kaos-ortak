// KAOS Merkez arayüzü: giriş akışı, yönlendirme, ofis listesi. Ofis ekranı ofis.js içinde.
// Çerçevesiz ES modülleri; dış istek yok. Yönlendirme adres çubuğundaki # ile: #/ ve #/ofis/<id>[/kullanim|/cihaz].

import {api, hataMetni, oturumOlayi} from './api.js';
import {h, ik, rozet, goreliZaman, sayi, simdi, PROGRAM, hataKutusu, bosDurum, yukleniyor, zamanlayiciBaslat, pencere, duyur, kalanSure} from './ui.js';
import {ofisDurumu, gostergeler, eslemeGoster} from './durum.js';
import {ofisEkrani} from './ofis.js';

const ana = document.getElementById('ana');
const ustSag = document.getElementById('ust-sag');
let ben = null;
let ekran = null;
let sonRota = '';

function goster(dugum, {baslik, odak = true} = {}) {
  ekran?.kapat?.();
  ekran = null;
  ana.replaceChildren(dugum);
  document.title = baslik ? `${baslik} · KAOS Merkez` : 'KAOS Merkez';
  if (odak) ana.focus({preventScroll: true});
}

function ustCiz() {
  ustSag.replaceChildren(
    ben?.giris
      ? h('div', {class: 'kullanici'},
          h('span', {class: 'kullanici-ad'}, ik('anahtar'), h('span', {text: ben.kullanici})),
          ben.rol === 'musteri' ? rozet('Tek ofis', 'notr') : null,
          h('button', {type: 'button', class: 'dugme metin-dugme', on: {click: cikis}}, ik('cikis'), 'Çıkış'))
      : '',
  );
}

async function cikis() {
  try {
    await api('/cikis', {yontem: 'POST'});
  } catch {
    /* çerez sunucuda silinemese de istemci giriş ekranına döner */
  }
  ben = {...ben, giris: false, kullanici: null};
  location.hash = '#/';
  yonlendir();
}

async function benYukle() {
  try {
    ben = await api('/ben');
    return true;
  } catch (e) {
    goster(hataKutusu('Panele ulaşılamadı', hataMetni(e), h('button', {type: 'button', class: 'dugme birincil', text: 'Yeniden dene', on: {click: () => benYukle().then(t => t && yonlendir())}})));
    return false;
  }
}

function yonlendir() {
  if (!ben) return;
  ustCiz();
  if (!ben.kurulu && !ben.giris) return location.hash === '#/davet' ? davetEkrani() : kurulumEkrani();
  if (!ben.giris) return location.hash === '#/davet' ? davetEkrani() : girisEkrani();
  let m = /^#\/ofis\/([0-9a-f-]{36})(?:\/(kullanim|cihaz))?$/.exec(location.hash);
  // Müşteri hesabı yalnız kendi ofisini görür: liste yok, başka ofis adresi kendi ofisine döner.
  if (ben.rol === 'musteri' && ben.ofis && m?.[1] !== ben.ofis) {
    history.replaceState(null, '', `#/ofis/${ben.ofis}`);
    m = [null, ben.ofis, undefined];
  }
  if (m) {
    if (ekran?.ofisId === m[1]) {
      ekran.bolum(m[2] ?? 'calisma');
      return;
    }
    const e = ofisEkrani(m[1], m[2] ?? 'calisma', {musteri: ben.rol === 'musteri'});
    goster(e.kok, {baslik: 'Ofis'});
    ekran = e;
    return;
  }
  if (location.hash && location.hash !== '#/' && location.hash !== '#ana') history.replaceState(null, '', '#/');
  ofislerEkrani();
}

// ------------------------------------------------------------ kurulum ve giriş

function alan(id, etiket, girdi, ipucu) {
  return h('div', {class: 'alan'},
    h('label', {for: id, text: etiket}),
    girdi,
    ipucu ? h('p', {class: 'ipucu', id: `${id}-ipucu`, text: ipucu}) : null);
}

function formEkrani({baslik, aciklama, alanlar, dugme, gonder}) {
  const hataEl = h('div', {class: 'form-hata', role: 'alert', hidden: true});
  const dugmeEl = h('button', {type: 'submit', class: 'dugme birincil tam'}, dugme);
  const form = h('form', {class: 'giris-form', novalidate: true, on: {submit: async e => {
    e.preventDefault();
    hataEl.hidden = true;
    dugmeEl.disabled = true;
    form.setAttribute('aria-busy', 'true');
    try {
      await gonder(new FormData(form));
    } catch (er) {
      hataEl.textContent = typeof er === 'string' ? er : hataMetni(er);
      hataEl.hidden = false;
      form.querySelector('input:not([type=hidden])')?.focus();
    } finally {
      dugmeEl.disabled = false;
      form.removeAttribute('aria-busy');
    }
  }}}, alanlar, hataEl, dugmeEl);
  return h('section', {class: 'giris-sayfa'},
    h('div', {class: 'giris-kart'},
      h('div', {class: 'giris-marka'}, ik('marka', 'marka-buyuk'), h('div', {}, h('div', {class: 'kucuk-baslik', text: 'KAOS Dijital Personel'}), h('h1', {text: baslik}))),
      aciklama ? h('p', {class: 'soluk', text: aciklama}) : null,
      form));
}

function kurulumEkrani() {
  goster(formEkrani({
    baslik: 'İlk kurulum',
    aciklama: 'Merkez panelinde henüz sahip hesabı yok. Kurulum kodu, panel yayınlanırken sunucuya girilen tek kullanımlık koddur.',
    alanlar: [
      alan('kod', 'Kurulum kodu', h('input', {id: 'kod', name: 'kod', type: 'password', autocomplete: 'off', required: true, spellcheck: 'false'})),
      alan('kullanici', 'Kullanıcı adı', h('input', {id: 'kullanici', name: 'kullanici', autocomplete: 'username', required: true, minlength: '3', maxlength: '40', spellcheck: 'false', autocapitalize: 'none', 'aria-describedby': 'kullanici-ipucu'}), 'Küçük harf, rakam, nokta, tire, alt çizgi; 3-40 karakter.'),
      alan('parola', 'Parola', h('input', {id: 'parola', name: 'parola', type: 'password', autocomplete: 'new-password', required: true, minlength: '10', 'aria-describedby': 'parola-ipucu'}), 'En az 10 karakter.'),
      alan('parola2', 'Parola (tekrar)', h('input', {id: 'parola2', name: 'parola2', type: 'password', autocomplete: 'new-password', required: true})),
      h('p', {class: 'soluk'}, h('a', {href: '#/davet', text: 'Davet kodum var'})),
    ],
    dugme: 'Hesabı aç',
    gonder: async f => {
      const kullanici = String(f.get('kullanici') ?? '').trim().toLowerCase();
      const parola = String(f.get('parola') ?? '');
      if (!/^[a-z0-9._-]{3,40}$/.test(kullanici)) throw 'Kullanıcı adı 3-40 karakter olmalı: küçük harf, rakam, nokta, tire, alt çizgi.';
      if (parola.length < 10) throw 'Parola en az 10 karakter olmalı.';
      if (parola !== f.get('parola2')) throw 'Parolalar aynı değil.';
      const r = await api('/kurulum', {yontem: 'POST', govde: {kod: String(f.get('kod') ?? ''), kullanici, parola}});
      ben = {kurulu: true, giris: true, kullanici: r.kullanici, rol: r.rol ?? 'ortak', ofis: r.ofis ?? null};
      location.hash = '#/';
      yonlendir();
      duyur('Hesap açıldı');
    },
  }), {baslik: 'İlk kurulum'});
}

function davetEkrani() {
  goster(formEkrani({
    baslik: 'Davetle hesap aç',
    aciklama: 'Panel sahibinin verdiği tek kullanımlık davet koduyla kendi kullanıcı adınızı ve parolanızı belirleyin. Parolanızı kimse görmez.',
    alanlar: [
      alan('kod', 'Davet kodu', h('input', {id: 'kod', name: 'kod', autocomplete: 'off', required: true, spellcheck: 'false', autocapitalize: 'characters'})),
      alan('kullanici', 'Kullanıcı adı', h('input', {id: 'kullanici', name: 'kullanici', autocomplete: 'username', required: true, minlength: '3', maxlength: '40', spellcheck: 'false', autocapitalize: 'none', 'aria-describedby': 'kullanici-ipucu'}), 'Küçük harf, rakam, nokta, tire, alt çizgi; 3-40 karakter.'),
      alan('parola', 'Parola', h('input', {id: 'parola', name: 'parola', type: 'password', autocomplete: 'new-password', required: true, minlength: '10', 'aria-describedby': 'parola-ipucu'}), 'En az 10 karakter.'),
      alan('parola2', 'Parola (tekrar)', h('input', {id: 'parola2', name: 'parola2', type: 'password', autocomplete: 'new-password', required: true})),
      h('p', {class: 'soluk'}, h('a', {href: '#/', text: 'Hesabım var, girişe dön'})),
    ],
    dugme: 'Hesabı aç',
    gonder: async f => {
      const kullanici = String(f.get('kullanici') ?? '').trim().toLowerCase();
      const parola = String(f.get('parola') ?? '');
      if (!/^[a-z0-9._-]{3,40}$/.test(kullanici)) throw 'Kullanıcı adı 3-40 karakter olmalı: küçük harf, rakam, nokta, tire, alt çizgi.';
      if (parola.length < 10) throw 'Parola en az 10 karakter olmalı.';
      if (parola !== f.get('parola2')) throw 'Parolalar aynı değil.';
      const r = await api('/davet-kabul', {yontem: 'POST', govde: {kod: String(f.get('kod') ?? ''), kullanici, parola}});
      ben = {kurulu: true, giris: true, kullanici: r.kullanici, rol: r.rol ?? 'ortak', ofis: r.ofis ?? null};
      location.hash = '#/';
      yonlendir();
      duyur('Hesap açıldı');
    },
  }), {baslik: 'Davetle hesap aç'});
  document.getElementById('kod')?.focus();
}

function davetVer() {
  const govde = h('div', {class: 'pencere-form'}, yukleniyor('Davet kodu üretiliyor'));
  const d = pencere('Kullanıcı davet et', govde);
  api('/davet', {yontem: 'POST', govde: {}}).then(r => {
    const adres = `${location.origin}/#/davet`;
    govde.replaceChildren(
      h('p', {text: 'Bu kodu davet ettiğiniz kişiye iletin. Kişi aşağıdaki adreste kendi kullanıcı adını ve parolasını belirler.'}),
      h('div', {class: 'alan'}, h('div', {class: 'kucuk-baslik', text: 'Davet kodu'}), h('div', {class: 'esleme-kod sayi', text: r.kod})),
      h('div', {class: 'alan'}, h('div', {class: 'kucuk-baslik', text: 'Adres'}), h('code', {text: adres})),
      h('p', {class: 'soluk', text: 'Kod bir kez kullanılır ve 7 gün geçerlidir. Bu pencere kapanınca kod bir daha gösterilmez. Davet edilen kişi bütün ofisleri görür ve yönetir.'}),
      h('div', {class: 'pencere-dugmeler'},
        h('button', {type: 'button', class: 'dugme ikincil', text: 'Kodu kopyala', on: {click: () => navigator.clipboard?.writeText(r.kod).then(() => duyur('Kod kopyalandı'))}}),
        h('button', {type: 'button', class: 'dugme birincil', text: 'Kapat', on: {click: () => d.close()}})));
  }).catch(er => govde.replaceChildren(h('div', {class: 'form-hata', role: 'alert', text: hataMetni(er)})));
}

function girisEkrani() {
  goster(formEkrani({
    baslik: 'Giriş',
    alanlar: [
      alan('kullanici', 'Kullanıcı adı', h('input', {id: 'kullanici', name: 'kullanici', autocomplete: 'username', required: true, spellcheck: 'false', autocapitalize: 'none'})),
      alan('parola', 'Parola', h('input', {id: 'parola', name: 'parola', type: 'password', autocomplete: 'current-password', required: true})),
      h('p', {class: 'soluk'}, h('a', {href: '#/davet', text: 'Davet kodum var'})),
    ],
    dugme: 'Giriş yap',
    gonder: async f => {
      const r = await api('/giris', {yontem: 'POST', govde: {kullanici: String(f.get('kullanici') ?? ''), parola: String(f.get('parola') ?? '')}});
      ben = {kurulu: true, giris: true, kullanici: r.kullanici, rol: r.rol ?? 'ortak', ofis: r.ofis ?? null};
      yonlendir();
    },
  }), {baslik: 'Giriş'});
  document.getElementById('kullanici')?.focus();
}

// ------------------------------------------------------------ ofis listesi

function ofislerEkrani() {
  const liste = h('div', {class: 'ofis-izgara', 'aria-live': 'polite', 'aria-busy': 'true'}, yukleniyor('Ofisler yükleniyor'));
  const sayac = h('span', {class: 'soluk sayi'});
  const dahaFazla = h('div', {class: 'daha-fazla'});
  const kok = h('section', {class: 'sayfa'},
    h('div', {class: 'sayfa-ust'},
      h('div', {}, h('h1', {text: 'Ofisler'}), sayac),
      h('div', {class: 'dugme-sira'},
        h('button', {type: 'button', class: 'dugme ikincil', on: {click: davetVer}}, 'Kullanıcı davet et'),
        h('button', {type: 'button', class: 'dugme birincil', on: {click: yeniOfis}}, ik('arti'), 'Yeni ofis'))),
    liste,
    dahaFazla);
  goster(kok, {baslik: 'Ofisler'});
  const tumu = [];

  async function sayfa(once) {
    try {
      const r = await api(`/ofisler?adet=48${once ? '&once=' + once : ''}`);
      const fark = r.zaman - simdi();
      tumu.push(...r.ofisler);
      if (!once) liste.replaceChildren();
      liste.removeAttribute('aria-busy');
      if (!tumu.length) {
        liste.replaceChildren(bosDurum('ofis', 'Henüz ofis yok', 'İlk ofisi ekleyin; bir eşleştirme kodu ve ofis bilgisayarında çalıştırılacak kurulum komutu verilir.',
          h('button', {type: 'button', class: 'dugme birincil', on: {click: yeniOfis}}, ik('arti'), 'Yeni ofis')));
      }
      for (const o of r.ofisler) liste.append(ofisKarti(o, simdi() + fark));
      sayac.textContent = tumu.length ? `${sayi(tumu.length)} ofis${r.sonraki ? '+' : ''}` : '';
      dahaFazla.replaceChildren(r.sonraki
        ? h('button', {type: 'button', class: 'dugme ikincil', on: {click: e => (e.currentTarget.disabled = true, sayfa(r.sonraki))}}, ik('asagi'), 'Daha fazla ofis')
        : '');
    } catch (e) {
      liste.removeAttribute('aria-busy');
      liste.replaceChildren(hataKutusu('Ofisler yüklenemedi', hataMetni(e), h('button', {type: 'button', class: 'dugme birincil', text: 'Yeniden dene', on: {click: () => ofislerEkrani()}})));
    }
  }
  sayfa(null);
}

function ofisKarti(o, t) {
  const oz = o.ozet ?? {};
  const durum = ofisDurumu({son_kalp: oz.son_kalp, nesil: oz.nesil, nesil_min: oz.nesil_min, askida: oz.askida}, t);
  const g = gostergeler({durum: oz.durum, son_kalp: oz.son_kalp}, t);
  const sonHareket = oz.durum?.son_hareket;
  return h('a', {class: 'ofis-kart', href: `#/ofis/${o.id}`},
    h('div', {class: 'kart-ust'},
      h('h2', {class: 'kart-ad', text: o.ad}),
      h('span', {class: 'etiket-cip', text: PROGRAM[o.program] ?? o.program})),
    h('div', {class: 'kart-durum'}, rozet(durum.metin, durum.ton, 'buyuk'), h('span', {class: 'soluk kucuk', text: durum.ipucu})),
    !oz.nesil && o.esleme_bitis
      ? h('p', {class: 'kucuk bilgi-satir'}, ik('saat'), 'Eşleştirme kodu bekliyor, kalan ', kalanSure(o.esleme_bitis))
      : null,
    h('ul', {class: 'gosterge-listesi', 'aria-label': 'Bileşen durumları'},
      g.map(x => h('li', {title: x.ipucu}, h('span', {class: 'gosterge-ad', text: x.etiket}), rozet(x.metin, x.ton)))),
    h('div', {class: 'kart-alt'},
      h('span', {}, h('span', {class: 'soluk', text: 'Etkin iş '}), h('strong', {class: 'sayi', text: sayi(oz.etkin_is ?? 0)})),
      h('span', {}, h('span', {class: 'soluk', text: 'Son hareket '}), sonHareket ? goreliZaman(sonHareket) : h('span', {text: 'bilinmiyor'}))),
  );
}

function yeniOfis() {
  const hataEl = h('div', {class: 'form-hata', role: 'alert', hidden: true});
  const dugme = h('button', {type: 'submit', class: 'dugme birincil'}, ik('arti'), 'Ofisi aç');
  const form = h('form', {class: 'pencere-form', novalidate: true},
    h('div', {class: 'alan'},
      h('label', {for: 'ofis-ad', text: 'Ofis adı'}),
      h('input', {id: 'ofis-ad', name: 'ad', required: true, maxlength: '80', autocomplete: 'off'})),
    h('fieldset', {class: 'alan secim'},
      h('legend', {text: 'Muhasebe programı'}),
      h('label', {class: 'secim-oge'}, h('input', {type: 'radio', name: 'program', value: 'luca', checked: true}), 'Luca'),
      h('label', {class: 'secim-oge'}, h('input', {type: 'radio', name: 'program', value: 'eta'}), 'ETA')),
    hataEl,
    h('div', {class: 'pencere-dugmeler'}, h('button', {type: 'button', class: 'dugme ikincil', text: 'Vazgeç', on: {click: () => d.close()}}), dugme),
  );
  const d = pencere('Yeni ofis', form);
  form.querySelector('#ofis-ad').focus();
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const f = new FormData(form);
    const ad = String(f.get('ad') ?? '').trim();
    if (!ad) {
      hataEl.textContent = 'Ofis adı gerekli.';
      hataEl.hidden = false;
      return;
    }
    dugme.disabled = true;
    try {
      const r = await api('/ofisler', {yontem: 'POST', govde: {ad, program: f.get('program')}});
      d.close();
      eslemeGoster(r.esleme, r.ofis.ad, {sonra: () => (location.hash = `#/ofis/${r.ofis.id}`)});
      if (!location.hash.startsWith('#/ofis/')) ofislerEkrani();
    } catch (er) {
      hataEl.textContent = hataMetni(er);
      hataEl.hidden = false;
      dugme.disabled = false;
    }
  });
}

// ------------------------------------------------------------ başlangıç

oturumOlayi.addEventListener('bitti', () => {
  if (!ben?.giris) return;
  ben = {...ben, giris: false, kullanici: null};
  yonlendir();
  duyur('Oturum kapandı, yeniden giriş yapın');
});

window.addEventListener('hashchange', () => {
  if (location.hash === '#ana') return;
  if (location.hash === sonRota) return;
  sonRota = location.hash;
  yonlendir();
});

document.querySelector('.atla')?.addEventListener('click', e => {
  e.preventDefault();
  ana.focus();
});
zamanlayiciBaslat();
sonRota = location.hash;
if (await benYukle()) yonlendir();

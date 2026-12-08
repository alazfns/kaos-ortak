import argparse
import html
import json
import secrets
import urllib.parse
import uuid
import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from servis import Servis, BRAND

STATE = {'service':None, 'csrf':secrets.token_urlsafe(32), 'port':3033}
ROOT = Path(__file__).resolve().parent


def esc(v):
    return html.escape(str(v if v is not None else ''))


def saat(value, milliseconds=False):
    if not value:
        return 'Henüz doğrulanmadı'
    d=datetime.datetime.fromtimestamp(value/(1000 if milliseconds else 1),datetime.timezone(datetime.timedelta(hours=3)))
    return d.strftime('%d.%m.%Y %H:%M:%S')


def form(kind, label):
    return '<form method="post" action="/tasks"><input type="hidden" name="csrf" value="'+STATE['csrf']+'"><input type="hidden" name="request_id" value="'+str(uuid.uuid4())+'"><input type="hidden" name="kind" value="'+kind+'"><button type="submit">'+label+'</button></form>'


def page():
    s=STATE['service'].durum()
    office=s.get('office') or {}
    support=office.get('support') or {}
    labels={'accepted':'Alındı','running':'Çalışıyor','waiting_external':'Cevap bekleniyor','completed':'Tamamlandı','stuck':'İlgilenmek gerekiyor','partially_completed':'Kısmen tamamlandı','cancelled':'İptal edildi','paused_by_user':'Bekletildi'}
    rows=[]
    for t in s['tasks']:
        details=''.join('<details><summary>Adım '+str(step['n'])+' · '+esc(step['model'])+'</summary><pre>'+esc(step['calls'])+'</pre></details>' for step in t['steps'])
        title={'ETA_CANLI_DURUM':'ETA durum kontrolü','ETA_ANA_EKRAN':'ETA ana ekranını açma','ETA_ACILIS_TANILAMA':'ETA açılışını araştırma','MODEL_API_BAGLANTI':'DeepSeek API bağlantısı'}.get(t['scope'],t['scope'])
        result=''
        for step in t['steps']:
            for call in json.loads(step['calls']):
                evidence=call.get('sonuc',{}).get('sonuc') or {}
                if 'eta_running' in evidence:
                    result='<p class="result">'+('ETA penceresi açık.' if evidence['eta_running'] else 'Bu okumada açık ETA penceresi doğrulanmadı.')+'</p><p>Windows cihazı: '+esc(evidence['computer_name'])+' · ETA süreç/hizmet sayısı: '+str(len(evidence['eta_processes']))+'</p>'
                elif evidence.get('provider')=='deepseek':
                    result='<p class="result">DeepSeek gerçek API cevabı alındı.</p><p>Model: '+esc(evidence['model'])+'</p>'
        rows.append('<article><div class="row"><h3>'+title+'</h3><span class="pill">'+esc(labels.get(t['status'],t['status']))+'</span></div>'+result+'<p>'+esc(t.get('last_note'))+'</p><small>'+esc(t['id'])+' · '+saat(t['created_at'])+'</small><details><summary>İşlem kanıtları</summary>'+details+'</details></article>')
    active=any(t['status'] in ('accepted','running','waiting_external') for t in s['tasks'])
    reports=''.join('<li>'+esc(m['text'])+'</li>' for m in s['reports'])
    usage=s.get('usage',[])
    tokens_in=sum(u['input_tokens'] for u in usage)
    tokens_out=sum(u['output_tokens'] for u in usage)
    tokens_cache=sum(u['cached_tokens'] for u in usage)
    usage_rows=''.join('<tr><td>'+esc(u['task_id'])+'</td><td>'+esc(u['provider'])+' / '+esc(u['model'])+'</td><td>'+str(u['calls'])+'</td><td>'+str(u['input_tokens'])+'</td><td>'+str(u['cached_tokens'])+'</td><td>'+str(u['output_tokens'])+'</td><td>Tarife bağlanmadı</td></tr>' for u in usage)
    fresh=bool(office.get('last_seen')) and __import__('time').time()-office['last_seen']/1000<180
    ready=fresh and support.get('agent')=='ready'
    body='''<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>'''+BRAND+'''</title><link rel="icon" href="/marka/denk.png"><link rel="stylesheet" href="/style.css">'''+('<meta http-equiv="refresh" content="10">' if active else '')+'''</head><body>
<header><img class="denk-logo" src="/marka/denk.png" alt="DENK"><img class="kaos-logo" src="/marka/kaos-dijital-personel.png" alt="K.A.O.S. Dijital Personel"><span>İşler · Bağlantılar · Kullanım</span></header><main>
<div class="intro"><div><p class="eyebrow">DENK K.A.O.S. DİJİTAL PERSONEL</p><h1>Ofisinizin iş merkezi</h1><p>İş verin. İlerlemesini ve sonucunu buradan izleyin.</p></div><span class="pill">'''+('Personel bağlı' if ready else 'Bağlantı kontrolü gerekiyor')+'''</span></div>
<section class="cards"><article><p class="eyebrow">OFİS VE PERSONEL</p><h2>'''+esc(office.get('name') or STATE['service'].name)+'''</h2><p>Cihaz: '''+esc(office.get('device_name') or STATE['service'].device)+'''</p><p><strong>'''+('Personelle bağlantı var.' if ready else 'Güncel personel bağlantısı doğrulanmadı.')+'''</strong></p><p>WhatsApp: '''+('Bağlı' if fresh and support.get('bridge')=='ready' else 'Güncel bağlantı doğrulanmadı')+'''</p><small>Son haber: '''+saat(office.get('last_seen'),True)+'''</small><form method="post" action="/refresh"><input type="hidden" name="csrf" value="'''+STATE['csrf']+'''"><button class="secondary" type="submit">Durumu yenile</button></form></article>
<article><p class="eyebrow">YENİ GÖREV</p><h2>ETA ile çalış</h2><p>Karşı bilgisayardaki ETA’nın durumunu oku veya kurulu ana uygulamayı açtır.</p>'''+form('eta','ETA’yı kontrol et')+form('eta_ac','ETA ana ekranını aç')+'''<small>Bu görevler muhasebe kaydı oluşturmaz; devam eden işi kesmez.</small></article>
<article><p class="eyebrow">MODEL BAĞLANTISI</p><h2>DeepSeek API</h2><p>API’den gerçek cevap alır; hangi modelin kaç token kullandığını aşağıya kaydeder.</p>'''+form('model','API bağlantısını kontrol et')+'''<small>Bu kontrolde müşteri belgesi gönderilmez.</small></article></section>
'''+('<p role="alert">'+esc(s['error'])+'</p>' if s['error'] else '')+'''
<section><h2>Kullanım sayaçları</h2><div class="stats"><div><span>API çağrısı</span><strong>'''+str(sum(u['calls'] for u in usage))+'''</strong></div><div><span>Giriş tokenı</span><strong>'''+str(tokens_in)+'''</strong></div><div><span>Önbellekten giriş</span><strong>'''+str(tokens_cache)+'''</strong></div><div><span>Çıkış tokenı</span><strong>'''+str(tokens_out)+'''</strong></div></div><p>Bu sayaç yeni API çağrılarının gerçek kullanımını gösterir. Önbellek giriş toplamına dahildir.</p>
<div class="table-wrap"><table><caption>İş ve model bazında API kullanımı</caption><thead><tr><th>İş</th><th>Model</th><th>Çağrı</th><th>Giriş</th><th>Önbellek</th><th>Çıkış</th><th>Maliyet</th></tr></thead><tbody>'''+(usage_rows or '<tr><td colspan="7">Henüz ölçülmüş API çağrısı yok.</td></tr>')+'''</tbody></table></div><p class="muted">Mevcut uzak personelin abonelik/model tüketimi bu sayaca bağlı değil; ölçülmediği için sıfır kabul edilmez.</p></section>
<section><h2>Verilen işler</h2>'''+(''.join(rows) or '<p>Henüz iş verilmedi. ETA veya API kontrolünü yukarıdan başlatabilirsiniz.</p>')+'''</section>
<details class="technical"><summary>Bu sürümde neler çalışıyor?</summary><p>Canlı ofis durumu, kalıcı görev kaydı, uzak ETA durum okuması ve gerçek API kullanım ölçümü. ETA’ya ulaşım mevcut ofis personeliyle sağlanır. Doğrudan yeni masaüstü yürütücüsü ve fatura/ekstre kayıt bağlantısı henüz tamamlanmadı.</p><p>Bu ekran yerel bilgisayarda çalışıyor. İnternet yayını yapılmadı.</p><h3>İş bildirimleri</h3><ul>'''+reports+'''</ul><p>Buradaki bildirimler panel kaydıdır; WhatsApp’a gönderilmiş sayılmaz.</p></details></main></body></html>'''
    return body.encode()


class Handler(BaseHTTPRequestHandler):
    def local(self):
        if self.headers.get('Host') not in ('127.0.0.1:'+str(STATE['port']),'localhost:'+str(STATE['port'])):
            raise ValueError('Bu kurulum yalnız yerel yönetim ekranıdır.')

    def do_GET(self):
        try:
            self.local()
            path=urllib.parse.urlsplit(self.path).path
            if path=='/':
                content,mime=page(),'text/html'
            elif path=='/api/state':
                content,mime=json.dumps(STATE['service'].durum(),ensure_ascii=False).encode(),'application/json'
            elif path=='/style.css':
                content,mime=(ROOT/'style.css').read_bytes(),'text/css'
            elif path in ('/marka/denk.png','/marka/kaos-dijital-personel.png'):
                content,mime=(ROOT.parent/'marka'/path.rsplit('/',1)[1]).read_bytes(),'image/png'
            else:
                self.send_error(404);return
            self.send_response(200)
            self.send_header('Content-Type',mime+'; charset=utf-8')
            self.send_header('Content-Length',str(len(content)))
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Security-Policy',"default-src 'none'; img-src 'self'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers();self.wfile.write(content)
        except Exception as e:
            self.send_error(500,esc(type(e).__name__))

    def do_POST(self):
        try:
            self.local()
            if self.headers.get('Origin') not in ('http://127.0.0.1:'+str(STATE['port']),'http://localhost:'+str(STATE['port'])):
                raise ValueError('İstek kaynağı eşleşmiyor.')
            size=int(self.headers.get('Content-Length','0'))
            if size<1 or size>4096:
                raise ValueError('İstek boyutu geçersiz.')
            data=urllib.parse.parse_qs(self.rfile.read(size).decode())
            if not secrets.compare_digest(data.get('csrf',[''])[0],STATE['csrf']):
                raise ValueError('Sayfayı yenileyip tekrar deneyin.')
            if self.path=='/tasks':
                STATE['service'].baslat(data['request_id'][0],data.get('kind',['eta'])[0])
            elif self.path=='/refresh':
                STATE['service'].yenile()
            else:
                raise ValueError('İşlem tanınmıyor.')
            self.send_response(303);self.send_header('Location','/');self.end_headers()
        except Exception as e:
            content=('<p>'+esc(str(e))+'</p><a href="/">İş merkezine dön</a>').encode()
            self.send_response(400);self.send_header('Content-Type','text/html; charset=utf-8');self.end_headers();self.wfile.write(content)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',required=True)
    parser.add_argument('--data',required=True)
    parser.add_argument('--port',type=int,default=3033)
    args=parser.parse_args()
    STATE['port']=args.port
    STATE['service']=Servis(args.config,args.data)
    STATE['service'].yenile()
    print(BRAND+f' http://127.0.0.1:{args.port}',flush=True)
    try:
        ThreadingHTTPServer(('127.0.0.1',args.port),Handler).serve_forever()
    finally:
        STATE['service'].core.durdur()

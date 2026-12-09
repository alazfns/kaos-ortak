"""Yeni ortak çekirdek + kalıcı görev + gerçek uzak okuma aracı."""
import json
import sys
import threading
import time
import uuid
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'cekirdek'))
from kaos_cekirdek import Ayar, Cekirdek, ModelKatmani
from kaos_cekirdek import depo as D
from kaos_cekirdek.araclar import AracKaydi, AracTanimi, OKUMA, YAZMA, Suruyor, Engellendi
from kaos_cekirdek.recete import Recete, ReceteAdimi, Bekle
from kaos_cekirdek.model import Istek
from model_api import DeepSeekAPI
from kontrol import Kontrol, cozumle, eta_komutu

BRAND = 'DENK K.A.O.S. Dijital Personel'


class Servis:
    def __init__(self, config_path, data_path):
        cfg = json.loads(Path(config_path).read_text(encoding='utf-8-sig'))
        self.control = Kontrol(cfg['origin'], cfg['password'])
        self.office = cfg['office_id']
        self.device = cfg['device_name']
        self.computer_name = cfg.get('computer_name')
        self.name = cfg['office_name']
        self.db_path = str(Path(data_path)/'operasyon.sqlite')
        Path(data_path).mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.error = None
        self.last_office = None
        self.model_key_file = cfg.get('model_key_file')

        def model_read(g):
            if not self.model_key_file:
                raise Engellendi('Model API bağlantısı yapılandırılmamış.')
            d=self._db()
            try:
                row=d.q1('SELECT * FROM operation_api_calls WHERE id=?',g['call_key'])
                if row:
                    if row['state']=='completed':
                        return json.loads(row['result'])
                    raise Engellendi('Önceki API çağrısının sonucu belirsiz veya başarısız; otomatik tekrar yapılmadı.')
                d.x('INSERT INTO operation_api_calls(id,state,created_at) VALUES(?,?,?)',g['call_key'],'requesting',time.time())
                key=Path(self.model_key_file).read_text(encoding='utf-8').strip()
                driver=DeepSeekAPI(key)
                try:
                    reply=driver.cagir(Istek(profil='baglanti',sistem=BRAND+'. Türkçe yanıt ver.',
                        mesaj='Bu bir istemci test mesajıdır. Yalnız TAMAM yaz.',en_fazla_cikti=64))
                    result={'provider':'deepseek','model':reply.kullanim.model,'text':reply.metin,
                        'usage':asdict(reply.kullanim),'checked_at':time.time(),'finish_reason':driver.finish_reason}
                    with d.islem():
                        d.x('UPDATE operation_api_calls SET state=?,result=? WHERE id=?','completed',json.dumps(result,ensure_ascii=False),g['call_key'])
                        d.kullanim_yaz(g['task_id'],0,'baglanti',reply.kullanim)
                        d.x('UPDATE tasks SET model_calls=model_calls+1 WHERE id=?',g['task_id'])
                    return result
                except Exception as e:
                    d.x('UPDATE operation_api_calls SET state=? WHERE id=?','failed',g['call_key'])
                    raise Engellendi('DeepSeek çağrısı tamamlanamadı: '+type(e).__name__)
            finally:
                d.kapat()

        def read(g, launch=False, dispatch=True, diagnose=False):
            probe = g['probe']
            r = self.control.cevap(self.office, probe)
            if r is None:
                if not dispatch:
                    return None
                # Aynı kimlik tekrar gönderilse de sunucu ikinci iş açmaz.
                self.control.mesaj(self.office, probe, eta_komutu(probe,launch,diagnose))
                raise Suruyor(probe, 'Uzak personelin gerçek çıktısı bekleniyor', sonra_sn=15)
            if not r.get('outcome'):
                raise Suruyor(probe, 'Görev iletildi; uzak işlem bekleniyor', sonra_sn=15)
            if r['outcome'] != 'answered':
                raise Engellendi('Uzak personel görevi başarısız bildirdi: '+str(r.get('reply',''))[:300])
            try:
                result = cozumle(r.get('reply',''),probe,self.computer_name)
            except (ValueError, KeyError, TypeError) as e:
                raise Engellendi(str(e))
            if launch and not result['eta_running']:
                raise Engellendi('ETA ana penceresinin açıldığı uzak süreç/pencere kanıtıyla doğrulanamadı.')
            return result | {'device_label':self.device,'remote_message_id':probe,'transport':'existing-office-personnel','received_at':time.time()}

        tools = AracKaydi([AracTanimi('eta_canli_durum', 'Uzak bilgisayarda gerçek ETA süreçlerini okur.',
            {'type':'object','properties':{'probe':{'type':'string'}},'required':['probe']},
            OKUMA, read, zaman_asimi=75, izle=lambda g,op:read(g), surec_tavani_sn=7200),
            AracTanimi('deepseek_baglanti','DeepSeek resmi API bağlantısını ve gerçek kullanım cevabını okur.',
                {'type':'object','properties':{'call_key':{'type':'string'},'task_id':{'type':'string'}},'required':['call_key','task_id']},
                OKUMA,model_read,zaman_asimi=150)])
        tools.ekle(AracTanimi('eta_ana_ekran_ac','Kurulu ETA ana uygulamasını açar; muhasebe kaydı yapmaz.',
            {'type':'object','properties':{'probe':{'type':'string'}},'required':['probe']},YAZMA,
            lambda g:read(g,True),anahtar=lambda g:g['probe'],ara=lambda g:read(g,True,False),
            geri_oku=lambda g,r:r if r and r.get('eta_running') else None,
            zaman_asimi=75,izle=lambda g,op:read(g,True),surec_tavani_sn=7200,yeniden_denenebilir=False))
        tools.ekle(AracTanimi('eta_acilis_tanila','ETA açılışı için Windows oturumu ve kurulu kısayolları salt okur.',
            {'type':'object','properties':{'probe':{'type':'string'}},'required':['probe']},OKUMA,
            lambda g:read(g,diagnose=True),zaman_asimi=75,izle=lambda g,op:read(g,diagnose=True),surec_tavani_sn=7200))

        def inspect(b):
            # Eski panel UUID v4 kabul eder. İlk üretimden sonra görev durumunda kalıcıdır.
            probe = b.durum.setdefault('probe', str(uuid.uuid4()))
            launch=b.depo.gorev(b.tid)['scope']=='ETA_ANA_EKRAN'
            diagnose=b.depo.gorev(b.tid)['scope']=='ETA_ACILIS_TANILAMA'
            r = b.arac('eta_ana_ekran_ac' if launch else 'eta_acilis_tanila' if diagnose else 'eta_canli_durum', kalem='eta-durum',probe=probe)
            if r.get('hata'):
                b.depo.durum_yaz(b.tid,D.STUCK,r['hata'])
                raise Bekle(r['hata'])

        def finish(b):
            # Sınıf 5, yalnız çekirdeğin gerçekten kaydettiği okuma kanıtıyla mümkündür.
            k = b.kalem('eta-durum')
            if not k or not k['evidence']:
                raise Bekle('Uzak okuma kanıtı bekleniyor.')
            r = b.cekirdek('kalem_sinifla',kalem='eta-durum',sinif=5,dayanak='Kimliği eşleşen taze uzak PowerShell JSON çıktısı.')
            if 'hata' in r:
                raise ValueError(r['hata'])

        def inspect_model(b):
            r=b.arac('deepseek_baglanti',kalem='model-durum',call_key='api/'+b.tid,task_id=b.tid)
            if r.get('hata'):
                b.depo.durum_yaz(b.tid,D.STUCK,r['hata'])
                raise Bekle(r['hata'])

        def finish_model(b):
            b.cekirdek('kalem_sinifla',kalem='model-durum',sinif=5,dayanak='Gerçek DeepSeek API cevabı ve sağlayıcının kullanım ölçümü.')

        recipe = Recete('eta-canli-baglanti',lambda text,files: text in ('ETA_CANLI_DURUM','ETA_ANA_EKRAN','ETA_ACILIS_TANILAMA'),
                        [ReceteAdimi('uzak-oku',inspect),ReceteAdimi('dogrula',finish)],canli=True)
        self.core = Cekirdek(self.db_path,Ayar(office_id=self.office,yetkililer={'yerel-yonetici'},program='eta',
            kurallar={'genel': BRAND+'. Yalnız gerçek kanıt; uydurma sonuç yok.'}), ModelKatmani({}),tools,
            receteler=[recipe,Recete('model-api-baglanti',lambda text,files:text=='MODEL_API_BAGLANTI',
                [ReceteAdimi('api-oku',inspect_model),ReceteAdimi('dogrula',finish_model)],canli=True)],log=lambda s:None)
        self.core.depo.x('CREATE TABLE IF NOT EXISTS operation_api_calls(id TEXT PRIMARY KEY,state TEXT,result TEXT,created_at REAL)')
        self.core.tek_surec_kilidi()
        self.core.kurtar()
        self.core.isciyi_baslat()

    def _db(self):
        return D.Depo(self.db_path)

    def yenile(self):
        try:
            result = self.control.durum()
            office = next(o for o in result['offices'] if o['id']==self.office)
            if office.get('device_name','').casefold() != self.device.casefold():
                raise ValueError('Bağlı cihaz beklenen cihazla eşleşmiyor.')
            self.last_office = {'id':office['id'],'name':office['name'],'device_name':office['device_name'],
                'active':office.get('active'),'last_seen':office.get('last_seen'),
                'support':office.get('support'),'checked_at':time.time()}
            self.error = None
        except Exception as e:
            self.error = type(e).__name__+': '+str(e)[:180]

    def baslat(self, request_id, kind='eta'):
        uuid.UUID(request_id)
        if kind not in ('eta','eta_ac','eta_tani','model'):
            raise ValueError('İş türü desteklenmiyor.')
        with self.lock:
            d = self._db()
            try:
                old = d.q1('SELECT task_id FROM messages_in WHERE msg_id=?', request_id)
                if old:
                    return old['task_id']
                task={'eta':'ETA_CANLI_DURUM','eta_ac':'ETA_ANA_EKRAN','eta_tani':'ETA_ACILIS_TANILAMA','model':'MODEL_API_BAGLANTI'}[kind]
                busy = d.q1("SELECT id FROM tasks WHERE scope=? AND status IN ('accepted','running','waiting_external') LIMIT 1",task)
                if busy:
                    return busy['id']
                if kind in ('eta','eta_ac','eta_tani'):
                    self.yenile()
                    if self.error or not self.last_office:
                        raise ValueError('Uzak cihaz bağlantısı doğrulanamadı.')
                    if time.time()-self.last_office['last_seen']/1000 > 180:
                        raise ValueError('Uzak personelin son sinyali güncel değil.')
                with d.islem():
                    tid=d.gorev_ac(self.office,'yerel-yonetici','panel',task,40,14400)
                    d.mesaj_ekle(tid,request_id,'emir',task,[])
                    d.x('INSERT INTO messages_in(msg_id,sender,channel,at,task_id,verdict) VALUES(?,?,?,?,?,?)',
                        request_id,'yerel-yonetici','panel',time.time(),tid,'gorev')
                    d.outbox_ekle(tid+':accepted',tid,'yerel-yonetici','panel','kabul',BRAND+': '+({'eta':'ETA kontrolü','eta_ac':'ETA ana ekranını açma','eta_tani':'ETA açılışını araştırma','model':'API kontrolü'}[kind])+' görevi alındı.')
                return tid
            finally:
                d.kapat()

    def durum(self):
        d=self._db()
        try:
            tasks=[]
            for g in d.q('SELECT * FROM tasks ORDER BY created_at DESC LIMIT 30'):
                item=dict(g)
                item['steps']=[dict(r) for r in d.q('SELECT n,at,model,calls,note FROM steps WHERE task_id=? ORDER BY n',g['id'])]
                item['items']=[dict(r) for r in d.kalemler(g['id'])]
                tasks.append(item)
            return dict(brand=BRAND,office=self.last_office,error=self.error,tasks=tasks,
                usage=[dict(r) for r in d.q('SELECT task_id,provider,model,COUNT(*) calls,SUM(input) input_tokens,SUM(cached) cached_tokens,SUM(output) output_tokens FROM usage GROUP BY task_id,provider,model')],
                api_configured=bool(self.model_key_file),
                model={'new_core':'Bu deterministik ETA kontrolünde çağrılmıyor.',
                       'remote_execution':'Mevcut ofis personeli; geçici ulaşım katmanı. Kullanımı ayrı.'},
                reports=[dict(r) for r in d.q('SELECT kind,text,created_at FROM outbox ORDER BY created_at DESC LIMIT 30')])
        finally:
            d.kapat()

"""Gerçek uzak personel bağlantısı. Yerine örnek sonuç üretmez."""
import datetime
import http.cookiejar
import json
import threading
import urllib.request


def cozumle(text, probe, device):
    decoder = json.JSONDecoder()
    value = None
    for i, char in enumerate(text):
        if char != '{':
            continue
        try:
            candidate, _ = decoder.raw_decode(text[i:])
            if isinstance(candidate, dict) and candidate.get('probe_id') == probe:
                value = candidate
                break
        except ValueError:
            continue
    if value is None or not isinstance(value.get('computer_name'),str) or not value['computer_name'].strip():
        raise ValueError('Bu görev ve cihaz için yapılandırılmış kanıt yok.')
    if device is not None and value['computer_name'].casefold() != device.casefold():
        raise ValueError('Windows bilgisayar adı beklenen fiziksel cihazla eşleşmiyor.')
    checked = datetime.datetime.fromisoformat(value['checked_at'].replace('Z', '+00:00'))
    if checked.tzinfo is None or abs((datetime.datetime.now(datetime.timezone.utc)-checked).total_seconds()) > 600:
        raise ValueError('Uzak kanıt güncel değil.')
    procs = value.get('eta_processes')
    if not isinstance(procs, list) or len(procs) > 80:
        raise ValueError('ETA süreç listesi geçersiz.')
    for p in procs:
        if not isinstance(p, dict) or not isinstance(p.get('Id'), int) or p['Id'] <= 0 or not isinstance(p.get('ProcessName'), str):
            raise ValueError('ETA süreç kanıtı geçersiz.')
    # Arka plan ETA hizmeti tek başına açık muhasebe penceresi değildir.
    return value | {'eta_running': any(bool(str(p.get('MainWindowTitle') or '').strip()) for p in procs)}


class Kontrol:
    def __init__(self, origin, password):
        if origin not in ('https://denk-api-agent.bilgi-04f.workers.dev','https://denk.kaosarc.com'):
            raise ValueError('Panel kaynağı tanınmıyor.')
        self.origin = origin
        self.password = password
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.lock = threading.RLock()
        self.logged_in = False

    def request(self, path, data=None):
        headers = {'Origin':self.origin, 'Referer':self.origin+'/', 'Content-Type':'application/json',
                   'User-Agent':'Mozilla/5.0 DENK-KAOS-Dijital-Personel/1.0'}
        with self.lock:
            if not self.logged_in:
                body = json.dumps({'password':self.password}).encode()
                with self.op.open(urllib.request.Request(self.origin+'/api/owner/login', body, headers), timeout=20) as r:
                    json.load(r)
                self.logged_in = True
            body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
            with self.op.open(urllib.request.Request(self.origin+path, body, headers), timeout=25) as r:
                return json.loads(r.read(2_000_000))

    def durum(self):
        return self.request('/api/owner/status')

    def mesaj(self, office, probe, text):
        return self.request(f'/api/owner/offices/{office}/support/chat', {'id':probe,'message':text})

    def cevap(self, office, probe):
        cursor = ''
        for _ in range(10):
            r = self.request(f'/api/owner/offices/{office}/support/chat'+cursor)
            for row in r.get('messages', []):
                if row['id'] == probe:
                    return row
            if not r.get('before'):
                return None
            cursor = '?before='+str(r['before'])
        raise ValueError('Mesaj geçmişinin kapsamı tamamlanamadı.')


def eta_komutu(probe, launch=False, diagnose=False):
    script = "$p=@(Get-Process -ErrorAction SilentlyContinue | Where-Object {$_.ProcessName -match '^eta'} | Select-Object Id,ProcessName,MainWindowTitle); [pscustomobject]@{probe_id='"+probe+"';computer_name=$env:COMPUTERNAME;checked_at=[DateTime]::UtcNow.ToString('o');eta_processes=$p} | ConvertTo-Json -Depth 5 -Compress"
    if diagnose:
        script = "$p=@(Get-Process -ErrorAction SilentlyContinue | Where-Object {$_.ProcessName -match '^eta'} | Select-Object Id,ProcessName,MainWindowTitle,SessionId,Path); $e=@(Get-Process explorer -ErrorAction SilentlyContinue | Select-Object Id,SessionId); $roots=@([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('CommonDesktopDirectory'),[Environment]::GetFolderPath('StartMenu'),[Environment]::GetFolderPath('CommonStartMenu')) | Where-Object {$_ -and (Test-Path -LiteralPath $_)}; $w=New-Object -ComObject WScript.Shell; $links=@(foreach($r in $roots){Get-ChildItem -LiteralPath $r -Filter '*eta*.lnk' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 20 | ForEach-Object {$s=$w.CreateShortcut($_.FullName); [pscustomobject]@{link=$_.FullName;target=$s.TargetPath;exists=(Test-Path -LiteralPath $s.TargetPath)}}}); [pscustomobject]@{probe_id='"+probe+"';computer_name=$env:COMPUTERNAME;checked_at=[DateTime]::UtcNow.ToString('o');eta_processes=$p;executor_session=(Get-Process -Id $PID).SessionId;explorer_sessions=$e;eta_shortcuts=$links} | ConvertTo-Json -Depth 6 -Compress"
    if launch:
        return ('DENK K.A.O.S. Dijital Personel — yetkili kullanıcının ETA ana uygulamasını açma görevi. '
                'Devam eden hiçbir muhasebe/berat işini kesme, açık modülleri kapatma. ETA V11 ana penceresi zaten açıksa yeni kopya açma. '
                'Ana pencere yoksa ofisteki mevcut kurulu ETA V11 uygulamasını bilinen normal kısayolundan/yolundan bir kez başlat. '
                'Yeni yazılım indirme/kurma, firma/dönem değiştirme, SQL veya muhasebe kaydı ve WhatsApp mesajı gönderme. '
                'Sonrasında aşağıdaki salt okunur PowerShell komutunu gerçekten çalıştır ve yalnız JSON çıktısını döndür. '
                'Uygulama açılamazsa gerçek engeli bildir; süreç veya pencere bilgisi üretme.\n\n'+script)
    return ('DENK K.A.O.S. Dijital Personel — yeni çekirdeğin salt okunur ETA bağlantı görevi. '
            'Devam eden işini kesmeden, aşağıdaki PowerShell komutunu bu bilgisayarda gerçekten çalıştır. '
            'Program kapatma/açma, firma değiştirme, fiş/berat kaydı veya WhatsApp mesajı gönderme. '
            'Komut çalışmazsa tam hatayı bildir; elle süreç veya başarı bilgisi üretme. '
            'Yanıtta yalnız gerçek komutun JSON çıktısını döndür.\n\n'+script)

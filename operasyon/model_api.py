"""DeepSeek güncel protokol ayarları; ortak çekirdeğin sürücü arayüzü."""
from kaos_cekirdek.model import Surucu, Cevap, Kullanim, AracCagrisi, ModelHatasi, GECICI, _post, _girdi_coz


class DeepSeekAPI(Surucu):
    saglayici='deepseek'
    model='deepseek-flash'

    def __init__(self, key):
        self.key=key
        self.finish_reason=None

    def cagir(self, istek):
        request={'model':self.model,'messages':[{'role':'system','content':istek.sistem},{'role':'user','content':istek.mesaj}],
                 'max_tokens':istek.en_fazla_cikti,
                 'reasoning_effort':'none' if istek.profil=='baglanti' else 'low'}
        if istek.araclar:
            request['tools']=[{'type':'function','function':{'name':a.ad,'description':a.aciklama,'parameters':a.sema}} for a in istek.araclar]
        result=_post('https://api.deepseek.com/chat/completions',request,{'Authorization':'Bearer '+self.key},istek.zaman_asimi)
        try:
            choice=result['choices'][0]
            message=choice['message']
            usage=result['usage']
            self.finish_reason=choice.get('finish_reason')
            # Eksik ölçüm sıfırla doldurulmaz.
            for key in ('prompt_tokens','completion_tokens','prompt_cache_hit_tokens'):
                if not isinstance(usage.get(key),int) or usage[key]<0:
                    raise ValueError('usage')
            calls=[AracCagrisi(tc['function']['name'],_girdi_coz(tc['function'].get('arguments')),tc.get('id','')) for tc in message.get('tool_calls') or []]
            return Cevap(metin=message.get('content') or '',cagrilar=calls,kullanim=Kullanim('deepseek',result['model'],usage['prompt_tokens'],usage['prompt_cache_hit_tokens'],usage['completion_tokens']))
        except (KeyError,IndexError,ValueError,TypeError):
            raise ModelHatasi(GECICI,'Sağlayıcı cevabı veya kullanım ölçümü doğrulanamadı.')

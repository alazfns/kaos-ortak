"""KAOS ofis servisi: çekirdeği ofis bilgisayarında çalıştırır ve merkeze bağlar."""
import os as _os
import sys as _sys

SURUM = "0.1.0"

# Çekirdek bu paketin kardeş klasöründe durur (…/cekirdek/kaos_cekirdek). Kurulu bir paket olarak bulunamıyorsa
# o klasör yola eklenir; böylece `python -m kaos_ofis` ek ayar istemeden çalışır.
try:
    import kaos_cekirdek as _c  # noqa: F401
except ImportError:
    _aday = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "cekirdek")
    if _os.path.isdir(_os.path.join(_aday, "kaos_cekirdek")):
        _sys.path.insert(0, _aday)

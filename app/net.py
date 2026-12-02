"""對外 HTTPS 連線（下載模型、天氣、搜尋）共用的憑證設定。

Python 在 Windows 上預設只認 Windows 憑證庫裡「已經有」的憑證，這會出兩種問題：
  1. Windows 的根憑證是「用到才下載」：Edge 連網站時系統會自動補上，Python 不會觸發，
     所以新電腦或很少開網頁的電腦會出現 CERTIFICATE_VERIFY_FAILED（unable to get local issuer certificate）。
  2. Python 也把 Windows 快取的「中繼」憑證當成信任起點；快取不完整時（例如 Let's Encrypt 的 YR1），
     驗證會走進死路，即使網站送了完整的憑證鏈也一樣失敗。
所以主要做法是：只信任「根憑證」＝ Windows 根憑證庫（保留公司網路、防毒軟體加的）＋ certs\\cacert.pem
（Mozilla 根憑證清單，來自 certifi），中繼憑證用網站自己送的。驗證失敗時再用 Python 原本的做法（加上
這份清單）試一次。兩種都只是「信任哪些根憑證」，網站憑證一樣要通過完整驗證，不會關掉任何檢查。
"""
import ssl
import urllib.error
import urllib.request
from functools import lru_cache

from .paths import ROOT

CA_FILE = ROOT / "certs" / "cacert.pem"


def _add_bundle(ctx: ssl.SSLContext):
    try:
        ctx.load_verify_locations(cafile=str(CA_FILE))
    except (OSError, ssl.SSLError):
        pass                                      # 清單不見了就只用 Windows 的


@lru_cache(maxsize=2)
def context(windows_ca: bool = False) -> ssl.SSLContext:
    if windows_ca or not hasattr(ssl, "enum_certificates"):
        ctx = ssl.create_default_context()        # Python 原本的做法：Windows 的根憑證＋中繼憑證
    else:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)   # 跟 create_default_context 一樣的安全設定，但先不放憑證
        for der, encoding, trust in ssl.enum_certificates("ROOT"):
            if encoding == "x509_asn" and (trust is True or ssl.Purpose.SERVER_AUTH.oid in trust):
                try:
                    ctx.load_verify_locations(cadata=der)
                except ssl.SSLError:
                    pass
    _add_bundle(ctx)
    return ctx


def _cert_failed(error: Exception) -> bool:
    return isinstance(getattr(error, "reason", error), ssl.SSLCertVerificationError)


def urlopen(req, timeout: float):
    """跟 urllib.request.urlopen 一樣（轉址也一樣），只是改用上面的憑證設定。"""
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=context())
    except (urllib.error.URLError, ssl.SSLError) as e:
        if not _cert_failed(e):
            raise
    return urllib.request.urlopen(req, timeout=timeout, context=context(windows_ca=True))


def explain(error: Exception) -> str:
    """把常見的連線錯誤換成看得懂的說明。"""
    if _cert_failed(error):
        reason = getattr(error, "reason", error)
        return ("網站憑證驗證失敗（" + (reason.verify_message or str(reason)) + "）。"
                "如果防毒軟體有「HTTPS 掃描／網頁防護」或公司網路會檢查加密連線，請暫時關閉後重試；"
                "也請確認電腦的日期時間正確。")
    return str(getattr(error, "reason", None) or error)

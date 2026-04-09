# ──────────────────────────────────────────────
#  cookies.py  –  Parse & kiểm tra cookie
#  Dùng curl_cffi để bypass TLS fingerprint của Facebook
# ──────────────────────────────────────────────

import json
import re
from curl_cffi import requests as cffi


_IMPERSONATE = "chrome124"


def parse_cookies(raw: str) -> list[dict]:
    """
    Chấp nhận 2 định dạng:
      - Chuỗi header:  name=value; name2=value2
      - JSON array:    [{"name":"..","value":".."}]
    """
    raw = raw.strip().rstrip(";")

    if raw.startswith("["):
        try:
            items = json.loads(raw)
            out = [
                {"name": i["name"], "value": i["value"],
                 "domain": i.get("domain", ".facebook.com"), "path": i.get("path", "/")}
                for i in items if "name" in i and "value" in i
            ]
            if out:
                return out
        except Exception:
            pass

    result = []
    for part in raw.split(";"):
        part = part.strip()
        if "=" not in part:
            continue
        idx   = part.index("=")
        name  = part[:idx].strip()
        value = part[idx + 1:].strip()
        if name:
            result.append({"name": name, "value": value,
                           "domain": ".facebook.com", "path": "/"})
    return result


def extract_uid(cookies: list[dict]) -> str | None:
    for c in cookies:
        if c["name"] == "c_user":
            val = c["value"]
            if "|" in val:
                return val.split("|")[0]
            return val
    return None


def _cookie_str(cookies: list[dict]) -> str:
    return "; ".join(f"{c['name']}={c['value']}" for c in cookies)


def _new_session(cookies: list[dict]) -> cffi.Session:
    """curl_cffi session giả lập Chrome — set cookies vào jar (không chỉ header)."""
    s = cffi.Session(impersonate=_IMPERSONATE)
    s.headers.update({
        "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
    })
    # Set vào cookie jar — một số endpoint Facebook yêu cầu cookie thật
    for c in cookies:
        s.cookies.set(c["name"], c["value"], domain=c.get("domain", ".facebook.com"))
    return s


def session_from_cookies(cookies: list[dict]) -> cffi.Session:
    return _new_session(cookies)


def check_cookie_live(cookies: list[dict]) -> tuple[bool, str, str]:
    """Dùng curl_cffi Chrome impersonation — bypass TLS fingerprint."""
    uid = extract_uid(cookies)
    if not uid:
        return False, "", ""

    try:
        s   = _new_session(cookies)
        res = s.get("https://www.facebook.com/", timeout=15)

        if uid in res.text:
            nm = re.search(r'"USER_ID":"' + uid + r'".*?"NAME":"([^"]+)"', res.text)
            return True, uid, nm.group(1) if nm else ""

        if "login" in res.url or '"is_logged_in":false' in res.text:
            return False, uid, ""

        if f'data-referenceobjectid="{uid}"' in res.text:
            return True, uid, ""

    except Exception:
        pass

    return False, uid, ""


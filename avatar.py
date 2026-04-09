# ──────────────────────────────────────────────
#  avatar.py  –  Upload & set Facebook avatar
#  Bước 1: POST multipart → lấy photo_id
#  Bước 2: GraphQL set làm profile picture
# ──────────────────────────────────────────────

import io
import json
import re
import sys
import time
import uuid

from curl_cffi import requests as cffi
from curl_cffi.curl import CurlMime


_IMPERSONATE = "chrome124"


def parse_cookies(raw: str) -> list[dict]:
    raw = raw.strip().rstrip(";")
    if raw.startswith("["):
        try:
            items = json.loads(raw)
            out = [{"name": i["name"], "value": i["value"],
                    "domain": ".facebook.com", "path": "/"}
                   for i in items if "name" in i and "value" in i]
            if out:
                return out
        except Exception:
            pass
    result = []
    for part in raw.split(";"):
        part = part.strip()
        if "=" not in part:
            continue
        idx = part.index("=")
        name, value = part[:idx].strip(), part[idx+1:].strip()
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


def make_session(cookies: list[dict]) -> cffi.Session:
    s = cffi.Session(impersonate=_IMPERSONATE)
    s.headers.update({
        "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
    })
    for c in cookies:
        s.cookies.set(c["name"], c["value"], domain=c.get("domain", ".facebook.com"))
    return s



def get_token(s: cffi.Session) -> tuple[str | None, str | None]:
    try:
        res = s.get("https://www.facebook.com/", timeout=15)
        html = res.text
        fb = (re.search(r'"DTSGInitialData".*?"token":"(.*?)"', html) or
              re.search(r'name="fb_dtsg" value="([^"]+)"', html))
        ls = (re.search(r'"LSD",\[\],\{"token":"(.*?)"\}', html) or
              re.search(r'name="lsd" value="([^"]+)"', html))
        if fb and ls:
            return fb.group(1), ls.group(1)
    except Exception as e:
        print(f"[token] {e}")
    return None, None


def upload_avatar(cookies: list[dict], img_path: str, log=print) -> tuple[bool, str]:
    """Upload avatar Facebook qua API. Trả về (ok, message)."""
    uid = extract_uid(cookies)
    if not uid:
        return False, "❌ Không tìm thấy UID trong cookie"

    # ── Đọc ảnh ───────────────────────────────────────────────────────────
    try:
        with open(img_path, "rb") as f:
            img_bytes = f.read()
    except Exception as e:
        return False, f"❌ Không đọc được file ảnh: {e}"

    ext  = img_path.lower().rsplit(".", 1)[-1] if "." in img_path else "jpg"
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg",
            "png": "image/png", "webp": "image/webp"}.get(ext, "image/jpeg")
    filename = f"{uuid.uuid4()}.{ext}"

    # ── Session & Token ───────────────────────────────────────────────────
    s = make_session(cookies)
    log("🔑 Lấy token...")
    fb, ls = get_token(s)
    if not fb:
        return False, "❌ Không lấy được token"
    log(f"✅ Token OK (fb_dtsg={fb[:20]}...)")

    # ── Bước 1: Upload ảnh ────────────────────────────────────────────────
    log("📤 Bước 1: Upload ảnh...")
    try:
        mp = CurlMime()
        mp.addpart(
            name="file",
            data=img_bytes,
            filename=filename,
            content_type=mime,
        )

        up_res = s.post(
            "https://www.facebook.com/profile/picture/upload/",
            params={
                "photo_source": "57",
                "profile_id":   uid,
                "av":           uid,
                "__user":       uid,
                "__a":          "1",
                "fb_dtsg":      fb,
                "jazoest":      "25275",
                "lsd":          ls,
            },
            multipart=mp,
            headers={
                "host":                        "www.facebook.com",
                "accept":                       "*/*",
                "accept-language":             "en-US,en;q=0.9,vi;q=0.8",
                "origin":                      "https://www.facebook.com",
                "priority":                    "u=1, i",
                "referer":                     f"https://www.facebook.com/profile.php?id={uid}",
                "sec-ch-prefers-color-scheme": "dark",
                "sec-ch-ua":                   '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
                "sec-ch-ua-full-version-list": '"Chromium";v="146.0.7680.165", "Not-A.Brand";v="24.0.0.0", "Google Chrome";v="146.0.7680.165"',
                "sec-ch-ua-mobile":            "?0",
                "sec-ch-ua-model":             '""',
                "sec-ch-ua-platform":          '"Windows"',
                "sec-ch-ua-platform-version":  '"19.0.0"',
                "sec-fetch-dest":              "empty",
                "sec-fetch-mode":              "cors",
                "sec-fetch-site":              "same-origin",
                "user-agent":                  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
                "x-asbd-id":                   "359341",
                "x-fb-lsd":                    ls,
            },
            timeout=30,
        )
        log(f"Upload status: {up_res.status_code}")
        log(f"Upload response: {up_res.text[:400]}")

    except Exception as e:
        return False, f"❌ Upload thất bại: {e}"

    # Lấy photo_id
    photo_id = None
    try:
        j = up_res.json()
        photo_id = (j.get("payload", {}).get("fbid") or
                    j.get("payload", {}).get("id") or
                    j.get("fbid") or j.get("id"))
    except Exception:
        pass
    if not photo_id:
        m = re.search(r'"(?:fbid|photo_id|id)"\s*:\s*"(\d{10,})"', up_res.text)
        if m:
            photo_id = m.group(1)
    if not photo_id:
        return False, f"❌ Không parse được photo_id. Response: {up_res.text[:300]}"
    log(f"✅ photo_id = {photo_id}")

    # ── Bước 2: Set làm Avatar qua GraphQL ────────────────────────────────
    log("🖼 Bước 2: Set làm avatar...")
    variables = json.dumps({
        "input": {
            "attribution_id_v2": f"ProfileCometTimelineListViewRoot.react,comet.profile.timeline.list,via_cold_start,{int(time.time()*1000)},525075,190055527696468,,",
            "caption":           "",
            "existing_photo_id": photo_id,
            "expiration_time":   None,
            "profile_id":        uid,
            "profile_pic_method": "EXISTING",
            "profile_pic_source": "TIMELINE",
            "scaled_crop_rect":  {"height": 1, "width": 0.75001, "x": 0.125, "y": 0},
            "skip_cropping":     True,
            "actor_id":          uid,
            "client_mutation_id": "1",
        },
        "isPage":    False,
        "isProfile": True,
        "sectionToken":    "UNKNOWN",
        "collectionToken": "UNKNOWN",
        "scale": 1,
        "__relay_internal__pv__ProfileGeminiIsCoinFlipEnabledrelayprovider": False,
    })

    try:
        gql = s.post(
            "https://www.facebook.com/api/graphql/",
            data={
                "fb_dtsg":                  fb,
                "lsd":                      ls,
                "jazoest":                  "25275",
                "fb_api_caller_class":      "RelayModern",
                "fb_api_req_friendly_name": "ProfileCometProfilePictureSetMutation",
                "variables":                variables,
                "server_timestamps":        "true",
                "doc_id":                   "26389411467342690",
            },
            headers={
                "host":                        "www.facebook.com",
                "accept":                       "*/*",
                "accept-language":             "en-US,en;q=0.9,vi;q=0.8",
                "content-type":                "application/x-www-form-urlencoded",
                "origin":                      "https://www.facebook.com",
                "priority":                    "u=1, i",
                "referer":                     f"https://www.facebook.com/profile.php?id={uid}",
                "sec-ch-prefers-color-scheme": "dark",
                "sec-ch-ua":                   '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
                "sec-ch-ua-full-version-list": '"Chromium";v="146.0.7680.165", "Not-A.Brand";v="24.0.0.0", "Google Chrome";v="146.0.7680.165"',
                "sec-ch-ua-mobile":            "?0",
                "sec-ch-ua-model":             '""',
                "sec-ch-ua-platform":          '"Windows"',
                "sec-ch-ua-platform-version":  '"19.0.0"',
                "sec-fetch-dest":              "empty",
                "sec-fetch-mode":              "cors",
                "sec-fetch-site":              "same-origin",
                "user-agent":                  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
                "x-asbd-id":                   "359341",
                "x-fb-friendly-name":          "ProfileCometProfilePictureSetMutation",
                "x-fb-lsd":                    ls,
            },
            timeout=20,
        )
        log(f"GraphQL status: {gql.status_code}")
        log(f"GraphQL response: {gql.text[:400]}")

        if '"errors"' in gql.text:
            err = re.search(r'"message":"([^"]+)"', gql.text)
            return False, f"❌ GraphQL lỗi: {err.group(1) if err else gql.text[:150]}"
        if gql.status_code == 200:
            return True, "✅ Avatar đã thay đổi thành công!"
        return False, f"❌ Thất bại (HTTP {gql.status_code})"

    except Exception as e:
        return False, f"❌ GraphQL thất bại: {e}"


def upload_cover(cookies: list[dict], img_path: str, log=print) -> tuple[bool, str]:
    """Upload cover photo Facebook qua API. Trả về (ok, message)."""
    uid = extract_uid(cookies)
    if not uid:
        return False, "❌ Không tìm thấy UID trong cookie"

    # ── Đọc ảnh ───────────────────────────────────────────────────────────
    try:
        with open(img_path, "rb") as f:
            img_bytes = f.read()
    except Exception as e:
        return False, f"❌ Không đọc được file ảnh: {e}"

    ext  = img_path.lower().rsplit(".", 1)[-1] if "." in img_path else "jpg"
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg",
            "png": "image/png", "webp": "image/webp"}.get(ext, "image/jpeg")
    filename = f"{uuid.uuid4()}.{ext}"

    # ── Session & Token ───────────────────────────────────────────────────
    s = make_session(cookies)
    log("🔑 Lấy token...")
    fb, ls = get_token(s)
    if not fb:
        return False, "❌ Không lấy được token"
    log(f"✅ Token OK (fb_dtsg={fb[:20]}...)")

    # ── Bước 1: Upload ảnh bìa ────────────────────────────────────────────
    log("📤 Bước 1: Upload ảnh bìa...")
    try:
        mp = CurlMime()
        mp.addpart(
            name="file",
            data=img_bytes,
            filename=filename,
            content_type=mime,
        )

        up_res = s.post(
            "https://www.facebook.com/profile/cover/comet_upload/",
            params={
                "profile_id":   uid,
                "av":           uid,
                "__user":       uid,
                "__a":          "1",
                "fb_dtsg":      fb,
                "jazoest":      "25485",
                "lsd":          ls,
            },
            multipart=mp,
            headers={
                "host":                        "www.facebook.com",
                "accept":                       "*/*",
                "accept-language":             "en-US,en;q=0.9,vi;q=0.8",
                "origin":                      "https://www.facebook.com",
                "priority":                    "u=1, i",
                "referer":                     f"https://www.facebook.com/profile.php?id={uid}",
                "sec-ch-prefers-color-scheme": "dark",
                "sec-ch-ua":                   '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
                "sec-ch-ua-full-version-list": '"Chromium";v="146.0.7680.178", "Not-A.Brand";v="24.0.0.0", "Google Chrome";v="146.0.7680.178"',
                "sec-ch-ua-mobile":            "?0",
                "sec-ch-ua-model":             '""',
                "sec-ch-ua-platform":          '"Windows"',
                "sec-ch-ua-platform-version":  '"19.0.0"',
                "sec-fetch-dest":              "empty",
                "sec-fetch-mode":              "cors",
                "sec-fetch-site":              "same-origin",
                "user-agent":                  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
                "x-asbd-id":                   "359341",
                "x-fb-lsd":                    ls,
            },
            timeout=30,
        )
        log(f"Upload status: {up_res.status_code}")
        log(f"Upload response: {up_res.text[:400]}")

    except Exception as e:
        return False, f"❌ Upload thất bại: {e}"

    # Lấy photo_id
    photo_id = None
    try:
        j = up_res.json()
        photo_id = (j.get("payload", {}).get("fbid") or
                    j.get("payload", {}).get("id") or
                    j.get("fbid") or j.get("id"))
    except Exception:
        pass
    if not photo_id:
        m = re.search(r'"(?:fbid|photo_id|id)"\s*:\s*"(\d{10,})"', up_res.text)
        if m:
            photo_id = m.group(1)
    if not photo_id:
        return False, f"❌ Không parse được photo_id. Response: {up_res.text[:300]}"
    log(f"✅ photo_id = {photo_id}")

    # ── Bước 2: Set làm Cover qua GraphQL ──────────────────────────────────
    log("🖼 Bước 2: Set làm ảnh bìa...")
    variables = json.dumps({
        "input": {
            "attribution_id_v2": f"ProfileCometTimelineListViewRoot.react,comet.profile.timeline.list,unexpected,{int(time.time()*1000)},921202,190055527696468,,;",
            "cover_photo_id": photo_id,
            "focus": {"x": 0.5, "y": 0.5},
            "target_user_id": uid,
            "actor_id": uid,
            "client_mutation_id": "1"
        },
        "scale": 3,
        "contextualProfileContext": None
    })

    try:
        gql = s.post(
            "https://www.facebook.com/api/graphql/",
            data={
                "av":                       uid,
                "__user":                   uid,
                "__a":                      "1",
                "fb_dtsg":                  fb,
                "lsd":                      ls,
                "jazoest":                  "25499",
                "fb_api_caller_class":      "RelayModern",
                "fb_api_req_friendly_name": "ProfileCometCoverPhotoUpdateMutation",
                "variables":                variables,
                "server_timestamps":        "true",
                "doc_id":                   "26517770824507733",
            },
            headers={
                "host":                        "www.facebook.com",
                "accept":                       "*/*",
                "accept-language":             "en-US,en;q=0.9,vi;q=0.8",
                "content-type":                "application/x-www-form-urlencoded",
                "origin":                      "https://www.facebook.com",
                "priority":                    "u=1, i",
                "referer":                     f"https://www.facebook.com/profile.php?id={uid}",
                "sec-ch-prefers-color-scheme": "dark",
                "sec-ch-ua":                   '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
                "sec-ch-ua-full-version-list": '"Chromium";v="146.0.7680.178", "Not-A.Brand";v="24.0.0.0", "Google Chrome";v="146.0.7680.178"',
                "sec-ch-ua-mobile":            "?0",
                "sec-ch-ua-model":             '""',
                "sec-ch-ua-platform":          '"Windows"',
                "sec-ch-ua-platform-version":  '"19.0.0"',
                "sec-fetch-dest":              "empty",
                "sec-fetch-mode":              "cors",
                "sec-fetch-site":              "same-origin",
                "user-agent":                  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
                "x-asbd-id":                   "359341",
                "x-fb-friendly-name":          "ProfileCometCoverPhotoUpdateMutation",
                "x-fb-lsd":                    ls,
            },
            timeout=20,
        )
        log(f"GraphQL status: {gql.status_code}")
        log(f"GraphQL response: {gql.text[:400]}")

        if '"errors"' in gql.text:
            err = re.search(r'"message":"([^"]+)"', gql.text)
            return False, f"❌ GraphQL lỗi: {err.group(1) if err else gql.text[:150]}"
        if gql.status_code == 200:
            return True, "✅ Ảnh bìa đã thay đổi thành công!"
        return False, f"❌ Thất bại (HTTP {gql.status_code})"

    except Exception as e:
        return False, f"❌ GraphQL thất bại: {e}"


# ── Chạy thử ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    cookie_file = "d:/python/changefb/cookie.txt"
    img_file    = sys.argv[1] if len(sys.argv) > 1 else input("Đường dẫn ảnh: ").strip()

    raw     = open(cookie_file, encoding="utf-8").read()
    cookies = parse_cookies(raw)
    print(f"Cookies: {len(cookies)} | UID: {extract_uid(cookies)}")
    print()

    ok, msg = upload_avatar(cookies, img_file)
    print()
    print("Kết quả:", msg)

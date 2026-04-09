# ──────────────────────────────────────────────
#  fb_api.py  –  Facebook API + token cache
# ──────────────────────────────────────────────

import json
import re
import time
import uuid
from curl_cffi import requests

from cookies import extract_uid, session_from_cookies



# ── Token cache (tránh fetch lại token mỗi lần) ──────────────────────────────
_token_cache: dict[str, tuple[str, str, float]] = {}
_TOKEN_TTL = 300  # giây


def _extract_uid_from_session(session) -> str:
    """Lấy uid từ Cookie header (vì dùng raw header thay vì session.cookies)."""
    cookie_hdr = session.headers.get("Cookie", "")
    m = re.search(r'(?:^|;\s*)c_user=(\d+)', cookie_hdr)
    return m.group(1) if m else ""


def _get_token(session, url: str) -> tuple[str | None, str | None]:
    uid = _extract_uid_from_session(session)
    cache_key = f"{uid}:{url}"
    now = time.time()

    if cache_key in _token_cache:
        fb, ls, ts = _token_cache[cache_key]
        if now - ts < _TOKEN_TTL:
            return fb, ls

    # Thử nhiều endpoint — mbasic ít bị bot-detect hơn www
    candidates = ["https://mbasic.facebook.com/", "https://m.facebook.com/", url]
    # Loại trùng nhưng giữ thứ tự
    seen = set()
    urls = [u for u in candidates if not (u in seen or seen.add(u))]  # type: ignore

    for try_url in urls:
        try:
            res  = session.get(try_url, timeout=12)
            html = res.text
            if res.status_code != 200:
                continue
            fb = (re.search(r'"DTSGInitialData".*?"token":"(.*?)"', html) or
                  re.search(r'name="fb_dtsg" value="([^"]+)"', html))
            ls = (re.search(r'"LSD",\[\],\{?"token":"(.*?)"\}?', html) or
                  re.search(r'name="lsd" value="([^"]+)"', html))
            if fb and ls:
                result = fb.group(1), ls.group(1)
                _token_cache[cache_key] = (*result, now)
                return result
        except Exception:
            continue
    return None, None



def _post_graphql(session, url, headers, data) -> requests.Response | None:
    """POST nhanh, timeout 12s."""
    try:
        return session.post(url, headers=headers, data=data, timeout=12)
    except Exception:
        return None


# ── Upload Avatar qua API – 2 bước (không cần Selenium) ─────────────────────

def change_avatar_api(cookies, img_path: str, dbg=None) -> tuple[bool, str]:
    """
    Bước 1: Upload ảnh → POST /profile/picture/upload/ → lấy photo_id
    Bước 2: Set làm avatar → POST /api/graphql/ ProfileCometProfilePictureSetMutation
    Nhanh hơn Selenium ~10x, không cần mở browser.
    """
    def log(m):
        if dbg: dbg(m)

    uid = extract_uid(cookies)
    if not uid:
        return False, "❌ Không tìm thấy UID"

    s = session_from_cookies(cookies)

    # ── Lấy token ──────────────────────────────────────────────────────────
    log("🔑 Lấy token Facebook...")
    fb, ls = _get_token(s, "https://www.facebook.com/")
    if not fb:
        return False, "❌ Không lấy được token"

    # ── Đọc file ảnh ───────────────────────────────────────────────────────
    try:
        with open(img_path, "rb") as f:
            img_bytes = f.read()
    except Exception as e:
        return False, f"❌ Đọc file thất bại: {e}"

    ext = img_path.lower().rsplit(".", 1)[-1] if "." in img_path else "jpg"
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg",
            "png": "image/png", "webp": "image/webp", "gif": "image/gif"}.get(ext, "image/jpeg")

    base_headers = {
        "Origin":  "https://www.facebook.com",
        "Referer": f"https://www.facebook.com/profile.php?id={uid}",
        "x-fb-lsd": ls,
    }

    # ── Bước 1: Upload ảnh ─────────────────────────────────────────────────
    # Params đặt trong query string, multipart body CHỈ có file (đúng theo browser)
    log("📤 Bước 1: Đang upload ảnh...")
    filename = f"{uuid.uuid4()}.{ext}"   # tên file random như browser
    try:
        up_res = s.post(
            "https://www.facebook.com/profile/picture/upload/",
            headers={**base_headers, "x-fb-friendly-name": "CometProfilePictureUpload"},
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
            multipart={"file": (filename, img_bytes, mime)},  # curl_cffi dùng multipart=
            timeout=30,
        )
        log(f"Upload response {up_res.status_code}: {up_res.text[:300]}")


        # Lấy photo_id từ response
        photo_id = None
        # Thử JSON
        try:
            j = up_res.json()
            # Facebook thường trả {"payload": {"fbid": "..."}} hoặc {"id": "..."}
            photo_id = (
                j.get("payload", {}).get("fbid") or
                j.get("payload", {}).get("id") or
                j.get("fbid") or j.get("id")
            )
        except Exception:
            pass

        # Thử regex nếu JSON không có
        if not photo_id:
            m = re.search(r'"(?:fbid|photo_id|id)"\s*:\s*"(\d+)"', up_res.text)
            if m:
                photo_id = m.group(1)

        if not photo_id:
            return False, f"❌ Không lấy được photo_id từ response upload"

        log(f"✅ Upload thành công! photo_id={photo_id}")

    except Exception as e:
        return False, f"❌ Upload thất bại: {e}"

    # ── Bước 2: Set làm Avatar qua GraphQL ────────────────────────────────
    log("🖼 Bước 2: Đang set làm avatar...")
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
        gql_res = s.post(
            "https://www.facebook.com/api/graphql/",
            headers={
                **base_headers,
                "content-type": "application/x-www-form-urlencoded",
                "x-fb-friendly-name": "ProfileCometProfilePictureSetMutation",
            },
            data={
                "fb_dtsg":                fb,
                "lsd":                    ls,
                "jazoest":                "25275",
                "fb_api_caller_class":    "RelayModern",
                "fb_api_req_friendly_name": "ProfileCometProfilePictureSetMutation",
                "variables":              variables,
                "server_timestamps":      "true",
                "doc_id":                 "26389411467342690",
            },
            timeout=20,
        )
        log(f"GraphQL response {gql_res.status_code}: {gql_res.text[:300]}")

        text = gql_res.text
        if '"errors"' in text:
            err = re.search(r'"message":"([^"]+)"', text)
            return False, f"❌ GraphQL lỗi: {err.group(1) if err else text[:150]}"

        if gql_res.status_code == 200:
            return True, "✅ Avatar đã thay đổi thành công (API)"

        return False, f"❌ Set avatar thất bại (HTTP {gql_res.status_code})"

    except Exception as e:
        return False, f"❌ GraphQL thất bại: {e}"


    """
    Upload avatar qua endpoint:
      POST https://www.facebook.com/profile/picture/upload/
    Nhanh hơn Selenium ~10x. Trả về (ok, message).
    """
    def log(m):
        if dbg:
            dbg(m)

    uid = extract_uid(cookies)
    if not uid:
        return False, "❌ Không tìm thấy UID"

    s = session_from_cookies(cookies)

    # Lấy token từ trang chủ
    log("Lấy token Facebook...")
    fb, ls = _get_token(s, "https://www.facebook.com/")
    if not fb:
        return False, "❌ Không lấy được token (cookie có thể đã die)"

    log(f"Token OK. Đang upload ảnh...")

    try:
        with open(img_path, "rb") as f:
            img_bytes = f.read()
    except Exception as e:
        return False, f"❌ Không đọc được file ảnh: {e}"

    # Xác định mime type
    ext = img_path.lower().rsplit(".", 1)[-1] if "." in img_path else "jpg"
    mime_map = {"jpg": "image/jpeg", "jpeg": "image/jpeg",
                "png": "image/png", "webp": "image/webp", "gif": "image/gif"}
    mime = mime_map.get(ext, "image/jpeg")

    # POST multipart
    files = {"file": (f"avatar.{ext}", img_bytes, mime)}
    data  = {
        "fb_dtsg":      fb,
        "lsd":          ls,
        "jazoest":      "25275",
        "photo_source": "57",
        "profile_id":   uid,
        "av":           uid,
        "__user":       uid,
        "__a":          "1",
    }
    headers = {
        "x-fb-lsd":    ls,
        "x-fb-friendly-name": "CometProfilePictureUpload",
        "Referer":     f"https://www.facebook.com/profile.php?id={uid}",
        "Origin":      "https://www.facebook.com",
    }

    try:
        res = s.post(
            "https://www.facebook.com/profile/picture/upload/",
            headers=headers, data=data, files=files, timeout=30,
        )
        text = res.text
        log(f"Response {res.status_code}: {text[:200]}")

        if res.status_code == 200 and (
            '"errorSummary"' not in text and "error" not in text.lower()[:100]
        ):
            return True, "✅ Avatar đã thay đổi thành công (API)"

        # Parse lỗi cụ thể
        err = re.search(r'"errorSummary":"([^"]+)"', text)
        if err:
            return False, f"❌ {err.group(1)}"
        return False, f"❌ Upload thất bại (HTTP {res.status_code})"

    except Exception as e:
        return False, f"❌ Lỗi request: {e}"


# ── Đổi Tên ───────────────────────────────────────────────────────────────────

def change_name(cookies, first: str, middle: str, last: str) -> tuple[bool, str]:
    full = " ".join(filter(None, [last, middle, first]))
    s    = session_from_cookies(cookies)
    fb, ls = _get_token(s, "https://accountscenter.facebook.com/")
    if not fb:
        return False, "❌ Không lấy được token AccountCenter"

    uid = extract_uid(cookies)
    data = {
        "fb_dtsg": fb, "lsd": ls, "jazoest": "25427",
        "fb_api_caller_class": "RelayModern",
        "fb_api_req_friendly_name": "useFXIMUpdateNameMutation",
        "variables": json.dumps({
            "client_mutation_id": "1", "family_device_id": "device_id_fetch_datr",
            "identity_ids": [uid], "full_name": full,
            "first_name": first, "middle_name": middle, "last_name": last, "interface": "FB_WEB",
        }),
        "doc_id": "9538143859625836",
    }
    headers = {
        "host": "accountscenter.facebook.com",
        "content-type": "application/x-www-form-urlencoded",
        "x-fb-lsd": ls, "x-asbd-id": "359341",
        "x-fb-friendly-name": "useFXIMUpdateNameMutation",
    }
    res = _post_graphql(s, "https://accountscenter.facebook.com/api/graphql/", headers, data)
    if res is None:
        return False, "❌ Timeout khi gửi request"
    if '"errors"' in res.text:
        try:
            msg = json.loads(res.text).get("errors", [{}])[0].get("message", "")
        except Exception:
            msg = res.text[:200]
        return False, f"❌ {msg}"
    return True, f"✅ Đổi tên → <b>{full}</b>"


# ── Đổi Ngôn Ngữ ──────────────────────────────────────────────────────────────

def change_language(cookies, locale: str) -> tuple[bool, str]:
    s = session_from_cookies(cookies)
    fb, ls = _get_token(s, "https://www.facebook.com/")
    if not fb:
        return False, "❌ Không lấy được token"
    data = {
        "fb_dtsg": fb, "lsd": ls, "jazoest": "25421",
        "fb_api_caller_class": "RelayModern",
        "fb_api_req_friendly_name": "useCometLocaleSelectorLanguageChangeMutation",
        "variables": f'{{"locale":"{locale}","referrer":"WWW_COMET_NAVBAR","fallback_locale":null}}',
        "doc_id": "29960775910235124",
    }
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "x-fb-friendly-name": "useCometLocaleSelectorLanguageChangeMutation",
        "x-fb-lsd": ls,
    }
    res = _post_graphql(s, "https://www.facebook.com/api/graphql/", headers, data)
    if res is None:
        return False, "❌ Timeout"
    if '"errors"' in res.text:
        return False, "❌ Đổi ngôn ngữ thất bại"
    return True, f"✅ Ngôn ngữ → <b>{locale}</b>"


# ── Đổi Sinh Nhật ─────────────────────────────────────────────────────────────

def _parse_date(s: str):
    p = s.split("/")
    if len(p) == 3:
        try:
            return int(p[0]), int(p[1]), int(p[2])
        except Exception:
            pass
    return None, None, None


def change_birthday(cookies, old_str: str, new_str: str) -> tuple[bool, str]:
    cd, cm, cy = _parse_date(old_str)
    nd, nm, ny = _parse_date(new_str)
    if not cd or not nd:
        return False, "❌ Sai định dạng DD/MM/YYYY"
    uid = extract_uid(cookies)
    s   = session_from_cookies(cookies)
    fb, ls = _get_token(s, "https://accountscenter.facebook.com/")
    if not fb:
        return False, "❌ Không lấy được token"
    data = {
        "fb_dtsg": fb, "lsd": ls, "jazoest": "25452",
        "fb_api_caller_class": "RelayModern",
        "fb_api_req_friendly_name": "useFXSettingsEditBirthdayMutation",
        "variables": json.dumps({"input": {
            "actor_id": uid, "client_mutation_id": "1",
            "mutate_params": {
                "current_birthday": {"day": cd, "month": cm, "year": cy},
                "mutation_source": "AC_EDIT_BIRTHDAY", "mutation_type": "EDIT_BIRTHDAY",
                "new_birthday": {"day": nd, "month": nm, "year": ny},
            }, "fdid": "device_id_fetch_datr",
        }}),
        "doc_id": "26010479841881946",
    }
    headers = {
        "host": "accountscenter.facebook.com",
        "content-type": "application/x-www-form-urlencoded",
        "x-fb-lsd": ls, "x-asbd-id": "359341",
        "x-fb-friendly-name": "useFXSettingsEditBirthdayMutation",
    }
    res = _post_graphql(s, "https://accountscenter.facebook.com/api/graphql/", headers, data)
    if res is None:
        return False, "❌ Timeout"
    if '"errors"' in res.text:
        return False, "❌ Đổi sinh nhật thất bại"
    return True, f"✅ Sinh nhật → <b>{new_str}</b>"


# ── Helpers cho Location API ───────────────────────────────────────────────────

_LOCATION_HDR = {
    "host":                        "www.facebook.com",
    "accept":                      "*/*",
    "accept-language":             "en-US,en;q=0.9,vi;q=0.8",
    "content-type":                "application/x-www-form-urlencoded",
    "origin":                      "https://www.facebook.com",
    "priority":                    "u=1, i",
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
}


def _search_city_id(s, fb: str, ls: str, city_name: str,
                    search_category: str = "CURRENT_CITY",
                    uid: str = "") -> str | None:
    """
    Tìm city_id (fbid) từ tên thành phố qua:
    useProfileCometDirectoryTypeaheadDataSourceQuery
    search_category: 'CURRENT_CITY' hoặc 'HOMETOWN'
    Yêu cầu cookies được set vào jar (không chỉ header).
    """
    referer = f"https://www.facebook.com/profile.php?id={uid}&sk=directory_personal_details"
    try:
        res = s.post(
            "https://www.facebook.com/api/graphql/",
            data={
                "av": uid, "__user": uid, "__a": "1",
                "fb_dtsg":                  fb,
                "lsd":                      ls,
                "jazoest":                  "25641",
                "fb_api_caller_class":      "RelayModern",
                "fb_api_req_friendly_name": "useProfileCometDirectoryTypeaheadDataSourceQuery",
                "variables":                json.dumps({
                    "search_category": search_category,
                    "query":           city_name,
                }),
                "server_timestamps":        "true",
                "doc_id":                   "24825162803742896",
            },
            headers={
                **_LOCATION_HDR,
                "referer":            referer,
                "x-fb-lsd":           ls,
                "x-fb-friendly-name": "useProfileCometDirectoryTypeaheadDataSourceQuery",
            },
            timeout=10,
        )
        text = res.text
        if not text:
            return None
        # Parse fbid từ response:
        # {"data":{"viewer":{"profile_directory_typeahead_suggestions":[{"fbid":"...","title":"..."},...]}}}
        try:
            data = json.loads(text)
            suggestions = (
                data.get("data", {})
                    .get("viewer", {})
                    .get("profile_directory_typeahead_suggestions", [])
            )
            if suggestions:
                return str(suggestions[0].get("fbid") or suggestions[0].get("id") or "")
        except Exception:
            pass
        # Fallback regex
        m = re.search(r'"fbid"\s*:\s*"(\d{5,})"', text)
        if m:
            return m.group(1)
    except Exception:
        pass
    return None


def _location_graphql(s, uid: str, fb: str, ls: str,
                      city_id: str, mutation_name: str,
                      city_id_key: str, doc_id: str) -> tuple[bool, str, str]:
    """Gửi GraphQL mutation đổi location. Trả về (ok, city_id, raw_text)."""
    referer = f"https://www.facebook.com/profile.php?id={uid}&sk=directory_personal_details"
    variables = json.dumps({
        "collectionToken": "",
        "input": {
            city_id_key:             city_id,
            "life_event_publish_type": "SUPPRESS_ALL",
            "logging_data":          {"nav_chain": ""},
            "privacy": {"allow": [], "base_state": "EVERYONE",
                        "deny": [], "tag_expansion_state": "UNSPECIFIED"},
            "actor_id":              uid,
            "client_mutation_id":    "1",
        },
        "scale": 1,
        "sectionToken":    "",
        "profileID":       uid,
        "useDefaultActor": False,
    })
    data = {
        "fb_dtsg": fb, "lsd": ls, "jazoest": "25451",
        "fb_api_caller_class":      "RelayModern",
        "fb_api_req_friendly_name": mutation_name,
        "variables":                variables,
        "server_timestamps":        "true",
        "doc_id":                   doc_id,
    }
    res = _post_graphql(s, "https://www.facebook.com/api/graphql/", {
        **_LOCATION_HDR,
        "referer": referer,
        "x-fb-lsd": ls,
        "x-fb-friendly-name": mutation_name,
    }, data)
    if res is None:
        return False, "", ""
    return True, city_id, res.text


# ── Đổi Quê Quán (Hometown) ───────────────────────────────────────────────────

def change_hometown(cookies, city_name: str) -> tuple[bool, str]:
    s   = session_from_cookies(cookies)
    uid = extract_uid(cookies)
    fb, ls = _get_token(s, "https://www.facebook.com/")
    if not fb:
        return False, "❌ Không lấy được token"

    city_id = _search_city_id(s, fb, ls, city_name, search_category="HOMETOWN", uid=uid)
    if not city_id:
        return False, f"❌ Không tìm thấy: {city_name}"


    ok, _, text = _location_graphql(
        s, uid, fb, ls, city_id,
        mutation_name="ProfileCometHometownProfileFieldSaveMutation",
        city_id_key="hometown_city_id",
        doc_id="26189680074016493",
    )
    if not ok:
        return False, "❌ Timeout"
    if '"errors"' in text:
        err = re.search(r'"message":"([^"]+)"', text)
        return False, f"❌ {err.group(1) if err else 'Lỗi không xác định'}"
    return True, f"✅ Quê quán → <b>{city_name}</b>"


# ── Đổi Thành Phố Hiện Tại (Current City) ────────────────────────────────────

def change_city(cookies, city_name: str) -> tuple[bool, str]:
    s   = session_from_cookies(cookies)
    uid = extract_uid(cookies)
    fb, ls = _get_token(s, "https://www.facebook.com/")
    if not fb:
        return False, "❌ Không lấy được token"

    city_id = _search_city_id(s, fb, ls, city_name, search_category="CURRENT_CITY", uid=uid)
    if not city_id:
        return False, f"❌ Không tìm thấy: {city_name}"

    ok, _, text = _location_graphql(
        s, uid, fb, ls, city_id,
        mutation_name="ProfileCometCurrentCityProfileFieldSaveMutation",
        city_id_key="current_city_id",
        doc_id="26520691677568733",
    )
    if not ok:
        return False, "❌ Timeout"
    if '"errors"' in text:
        err = re.search(r'"message":"([^"]+)"', text)
        return False, f"❌ {err.group(1) if err else 'Lỗi không xác định'}"
    return True, f"✅ Thành phố → <b>{city_name}</b>"

"""
change-info-clone  –  GUI tkinter
Flow: Dán cookie → Check Live/Die → Hiện nút hành động
"""

import time
import os
import re
import json
import traceback
import threading
import requests
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys

# ══════════════════════════════════════════════════════════════════════════════
#  COOKIE HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def parse_cookies(raw: str) -> list[dict]:
    raw = raw.strip()
    if raw.startswith("["):
        try:
            items = json.loads(raw)
            out = []
            for i in items:
                if "name" in i and "value" in i:
                    out.append({"name": i["name"], "value": i["value"],
                                "domain": i.get("domain", ".facebook.com"), "path": i.get("path", "/")})
            if out:
                return out
        except Exception:
            pass
    return [{"name": p.partition("=")[0].strip(),
             "value": p.partition("=")[2].strip(),
             "domain": ".facebook.com", "path": "/"}
            for p in raw.split(";") if "=" in p]


def extract_uid(cookies: list[dict]) -> str | None:
    for c in cookies:
        if c["name"] == "c_user":
            return c["value"]
    return None


def check_cookie_live(cookies: list[dict]) -> tuple[bool, str]:
    """Gọi API Facebook để xác minh cookie còn sống không."""
    session = requests.Session()
    for c in cookies:
        session.cookies.set(c["name"], c["value"])
    try:
        res = session.get("https://www.facebook.com/", timeout=15,
                          headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                                 "AppleWebKit/537.36 Chrome/124 Safari/537.36"})
        uid = extract_uid(cookies)
        if uid and uid in res.text:
            name_match = re.search(r'"USER_ID":"' + uid + r'".*?"NAME":"([^"]+)"', res.text)
            name = name_match.group(1) if name_match else ""
            return True, name
        if "login" in res.url or '"is_logged_in":false' in res.text:
            return False, ""
        # fallback check
        if uid and f'data-referenceobjectid="{uid}"' in res.text:
            return True, ""
        # Thử check qua graph
        g = session.get(f"https://graph.facebook.com/me?access_token=", timeout=10)
        if '"id"' in g.text and uid and uid in g.text:
            return True, ""
        return False, ""
    except Exception:
        return False, ""


# ══════════════════════════════════════════════════════════════════════════════
#  API ACTIONS
# ══════════════════════════════════════════════════════════════════════════════

def get_token(session, url="https://www.facebook.com/"):
    try:
        res = session.get(url, timeout=15)
        html = res.text
        fb = re.search(r'"DTSGInitialData".*?"token":"(.*?)"', html)
        ls = re.search(r'"LSD",\[\],\{?"token":"(.*?)"\}?', html)
        if not fb:
            fb = re.search(r'name="fb_dtsg" value="([^"]+)"', html)
        if not ls:
            ls = re.search(r'name="lsd" value="([^"]+)"', html)
        if fb and ls:
            return fb.group(1), ls.group(1)
    except Exception:
        pass
    return None, None


def session_from_cookies(cookies):
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    for c in cookies:
        s.cookies.set(c["name"], c["value"])
    return s


def api_change_name(cookies, first, middle, last) -> tuple[bool, str]:
    full = f"{last} {middle} {first}".strip()
    s = session_from_cookies(cookies)
    fb, ls = get_token(s, "https://accountscenter.facebook.com/")
    if not fb:
        return False, "Không lấy được token"
    uid = extract_uid(cookies)
    variables = {"client_mutation_id": "1", "family_device_id": "device_id_fetch_datr",
                 "identity_ids": [uid], "full_name": full,
                 "first_name": first, "middle_name": middle, "last_name": last, "interface": "FB_WEB"}
    data = {"fb_dtsg": fb, "lsd": ls, "jazoest": "25427",
            "fb_api_caller_class": "RelayModern",
            "fb_api_req_friendly_name": "useFXIMUpdateNameMutation",
            "variables": json.dumps(variables), "doc_id": "9538143859625836"}
    headers = {"host": "accountscenter.facebook.com", "content-type": "application/x-www-form-urlencoded",
               "x-fb-lsd": ls, "x-asbd-id": "359341",
               "x-fb-friendly-name": "useFXIMUpdateNameMutation"}
    res = s.post("https://accountscenter.facebook.com/api/graphql/", headers=headers, data=data)
    if '"errors"' in res.text:
        try:
            msg = json.loads(res.text).get("errors", [{}])[0].get("message", "unknown")
        except Exception:
            msg = res.text[:150]
        return False, msg
    return True, f"Tên → {full}"


def api_change_language(cookies, locale) -> tuple[bool, str]:
    s = session_from_cookies(cookies)
    fb, ls = get_token(s)
    if not fb:
        return False, "Không lấy được token"
    data = {"fb_dtsg": fb, "lsd": ls, "jazoest": "25421",
            "fb_api_caller_class": "RelayModern",
            "fb_api_req_friendly_name": "useCometLocaleSelectorLanguageChangeMutation",
            "variables": f'{{"locale":"{locale}","referrer":"WWW_COMET_NAVBAR","fallback_locale":null}}',
            "doc_id": "29960775910235124"}
    headers = {"Content-Type": "application/x-www-form-urlencoded",
               "x-fb-friendly-name": "useCometLocaleSelectorLanguageChangeMutation",
               "x-fb-lsd": ls}
    res = s.post("https://www.facebook.com/api/graphql/", headers=headers, data=data)
    if '"errors"' in res.text:
        return False, "Đổi ngôn ngữ thất bại"
    return True, f"Ngôn ngữ → {locale}"


def _parse_date(s):
    p = s.split("/")
    if len(p) == 3:
        try:
            return int(p[0]), int(p[1]), int(p[2])
        except Exception:
            pass
    return None, None, None


def api_change_birthday(cookies, old_str, new_str) -> tuple[bool, str]:
    cd, cm, cy = _parse_date(old_str)
    nd, nm, ny = _parse_date(new_str)
    if not cd or not nd:
        return False, "Sai định dạng DD/MM/YYYY"
    s = session_from_cookies(cookies)
    fb, ls = get_token(s, "https://accountscenter.facebook.com/")
    if not fb:
        return False, "Không lấy được token"
    uid = extract_uid(cookies)
    variables = {"input": {"actor_id": uid, "client_mutation_id": "1",
                           "mutate_params": {
                               "current_birthday": {"day": cd, "month": cm, "year": cy},
                               "mutation_source": "AC_EDIT_BIRTHDAY",
                               "mutation_type": "EDIT_BIRTHDAY",
                               "new_birthday": {"day": nd, "month": nm, "year": ny}},
                           "fdid": "device_id_fetch_datr"}}
    data = {"fb_dtsg": fb, "lsd": ls, "jazoest": "25452",
            "fb_api_caller_class": "RelayModern",
            "fb_api_req_friendly_name": "useFXSettingsEditBirthdayMutation",
            "variables": json.dumps(variables), "doc_id": "26010479841881946"}
    headers = {"host": "accountscenter.facebook.com", "content-type": "application/x-www-form-urlencoded",
               "x-fb-lsd": ls, "x-asbd-id": "359341",
               "x-fb-friendly-name": "useFXSettingsEditBirthdayMutation"}
    res = s.post("https://accountscenter.facebook.com/api/graphql/", headers=headers, data=data)
    if '"errors"' in res.text:
        return False, "Đổi sinh nhật thất bại"
    return True, f"Sinh nhật → {new_str}"


# ══════════════════════════════════════════════════════════════════════════════
#  SELENIUM ACTIONS
# ══════════════════════════════════════════════════════════════════════════════

def build_driver():
    opt = webdriver.ChromeOptions()
    opt.add_argument("--disable-notifications")
    opt.add_argument("--start-maximized")
    opt.add_experimental_option("excludeSwitches", ["enable-automation"])
    opt.add_experimental_option("useAutomationExtension", False)
    opt.add_argument("--disable-blink-features=AutomationControlled")
    return webdriver.Chrome(options=opt)


def inject_cookies(driver, cookies):
    driver.get("https://www.facebook.com")
    time.sleep(2)
    driver.delete_all_cookies()
    for c in cookies:
        try:
            driver.add_cookie(c)
        except Exception:
            pass
    driver.refresh()
    time.sleep(3)
    if "login" in driver.current_url or "checkpoint" in driver.current_url:
        raise RuntimeError("Cookie die hoặc bị checkpoint!")


def _click_first(driver, xpaths, timeout=8) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        for x in xpaths:
            try:
                for el in driver.find_elements(By.XPATH, x):
                    if el.is_displayed():
                        driver.execute_script("arguments[0].click();", el)
                        time.sleep(1.2)
                        return True
            except Exception:
                pass
        time.sleep(0.4)
    return False


def selenium_change_avatar(cookies, uid, image_path) -> tuple[bool, str]:
    path = os.path.abspath(os.path.expanduser(image_path))
    if not os.path.exists(path):
        return False, f"Không tìm thấy file: {path}"
    driver = build_driver()
    try:
        inject_cookies(driver, cookies)
        driver.get(f"https://www.facebook.com/profile.php?id={uid}")
        time.sleep(3)
        open_xpaths = [
            "//div[@role='button' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'update profile picture') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'edit profile picture') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'cập nhật ảnh đại diện'))]",
            "//div[@role='button'][.//span[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'update profile picture') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'cập nhật ảnh đại diện')]]",
        ]
        if not _click_first(driver, open_xpaths, 10):
            return False, "Không tìm thấy nút đổi avatar"
        menu_xpaths = [
            "//div[@role='button' or @role='menuitem'][.//span[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'upload photo') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'tải ảnh lên') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'select profile picture') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'chọn ảnh đại diện')]]",
        ]
        _click_first(driver, menu_xpaths, 6)
        file_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.XPATH,
                "(//input[@type='file' and (contains(@accept,'image') or contains(@accept,'video') or not(@accept))])[last()]"
            ))
        )
        driver.execute_script(
            "arguments[0].removeAttribute('hidden');"
            "arguments[0].style.display='block';"
            "arguments[0].style.visibility='visible';", file_input)
        file_input.send_keys(path)
        time.sleep(4)
        for labels in [["next", "tiếp"], ["save", "lưu"], ["done", "xong"]]:
            xpaths = []
            for lb in labels:
                xpaths += [
                    f"//div[(@role='button') and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{lb}') or .//span[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{lb}')])]"
                ]
            if _click_first(driver, xpaths, 8):
                time.sleep(3)
        input("[Chrome] Kiểm tra xong nhấn Enter để đóng...")
        return True, "Đổi avatar thành công"
    except RuntimeError as e:
        return False, str(e)
    except Exception as e:
        traceback.print_exc()
        return False, str(e)
    finally:
        try:
            driver.quit()
        except Exception:
            pass


def selenium_change_location(cookies, uid, loc_type, name) -> tuple[bool, str]:
    driver = build_driver()
    try:
        inject_cookies(driver, cookies)
        wait = WebDriverWait(driver, 20)
        target = f"https://www.facebook.com/profile.php?id={uid}&sk=directory_personal_details"
        driver.get(target)
        time.sleep(3)
        driver.execute_script("window.scrollTo(0, 800);")
        time.sleep(2)

        if loc_type == "city":
            btn_x = ("//div[@role='button' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'current city') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hiện tại') or .//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'current city') or contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hiện tại')])]"
                     "[not(contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'audience'))]")
            inp_x = "//input[@type='search' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'city') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'thành phố'))]"
        else:
            btn_x = ("//div[@role='button' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hometown') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'quê quán') or .//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hometown') or contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'quê quán')])]"
                     "[not(contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'audience'))]")
            inp_x = "//input[@type='search' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hometown') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'quê quán'))]"

        edit_btn = wait.until(EC.element_to_be_clickable((By.XPATH, btn_x)))
        driver.execute_script("arguments[0].click();", edit_btn)
        time.sleep(2)

        loc_input = wait.until(EC.element_to_be_clickable((By.XPATH, inp_x)))
        loc_input.send_keys(Keys.CONTROL + "a")
        loc_input.send_keys(Keys.BACKSPACE)
        time.sleep(1)
        loc_input.send_keys(name)
        time.sleep(3)
        loc_input.send_keys(Keys.DOWN)
        time.sleep(1)
        loc_input.send_keys(Keys.RETURN)
        time.sleep(2)

        save_x = ("//div[@role='button' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'save') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lưu') or .//span[contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'save') or contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lưu')])]")
        save_btn = wait.until(EC.element_to_be_clickable((By.XPATH, save_x)))
        driver.execute_script("arguments[0].click();", save_btn)
        time.sleep(3)
        return True, f"Đổi {loc_type} → {name}"
    except RuntimeError as e:
        return False, str(e)
    except Exception as e:
        traceback.print_exc()
        return False, str(e)
    finally:
        try:
            driver.quit()
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════════
#  GUI
# ══════════════════════════════════════════════════════════════════════════════

BG        = "#0f0f13"
BG2       = "#1a1a24"
BG3       = "#22223a"
ACCENT    = "#5865f2"
ACCENT2   = "#7289ff"
SUCCESS   = "#43b581"
DANGER    = "#f04747"
WARNING   = "#faa61a"
FG        = "#e8e8f0"
FG2       = "#9090b0"
FONT      = ("Segoe UI", 10)
FONT_B    = ("Segoe UI", 10, "bold")
FONT_H    = ("Segoe UI", 13, "bold")
FONT_BIG  = ("Segoe UI", 16, "bold")
RADIUS    = 10


class RoundButton(tk.Canvas):
    def __init__(self, master, text, command, bg=ACCENT, fg=FG, width=180, height=40,
                 font=FONT_B, hover_bg=ACCENT2, **kw):
        super().__init__(master, width=width, height=height,
                         bg=master["bg"], highlightthickness=0, **kw)
        self._bg = bg
        self._hbg = hover_bg
        self._fg = fg
        self._text = text
        self._cmd = command
        self._font = font
        self._w = width
        self._h = height
        self._draw(bg)
        self.bind("<Enter>", lambda e: self._draw(hover_bg))
        self.bind("<Leave>", lambda e: self._draw(bg))
        self.bind("<Button-1>", lambda e: command())

    def _draw(self, color):
        self.delete("all")
        r = self._h // 2
        w, h = self._w, self._h
        # Rounded rect via polygon
        self.create_arc(0, 0, r*2, h, start=90, extent=180, fill=color, outline=color)
        self.create_arc(w-r*2, 0, w, h, start=270, extent=180, fill=color, outline=color)
        self.create_rectangle(r, 0, w-r, h, fill=color, outline=color)
        self.create_text(w//2, h//2, text=self._text, fill=self._fg,
                         font=self._font, anchor="center")

    def update_text(self, text):
        self._text = text
        self._draw(self._bg)

    def set_color(self, bg, hbg=None):
        self._bg  = bg
        self._hbg = hbg or bg
        self._draw(bg)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("change-info-clone")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.geometry("520x680")

        self.cookies: list[dict] = []
        self.uid = ""
        self.fb_name = ""
        self._action_frame = None

        self._build_header()
        self._build_cookie_panel()
        self._build_log()
        self._build_action_area()

    # ── Header ─────────────────────────────────────────────────────────────────

    def _build_header(self):
        hdr = tk.Frame(self, bg=BG2, height=64)
        hdr.pack(fill="x")
        tk.Label(hdr, text="⚡ change-info-clone", font=FONT_BIG,
                 bg=BG2, fg=ACCENT2).pack(side="left", padx=20, pady=14)
        self.status_dot = tk.Label(hdr, text="●", font=("Segoe UI", 18),
                                   bg=BG2, fg=FG2)
        self.status_dot.pack(side="right", padx=8)
        self.status_lbl = tk.Label(hdr, text="Chưa có cookie", font=FONT,
                                   bg=BG2, fg=FG2)
        self.status_lbl.pack(side="right", padx=4)

    # ── Cookie panel ──────────────────────────────────────────────────────────

    def _build_cookie_panel(self):
        frame = tk.Frame(self, bg=BG, pady=10)
        frame.pack(fill="x", padx=20)

        tk.Label(frame, text="Dán Cookie Facebook:", font=FONT_B,
                 bg=BG, fg=FG).pack(anchor="w")

        self.cookie_txt = tk.Text(frame, height=4, font=("Consolas", 9),
                                  bg=BG3, fg=FG, insertbackground=FG,
                                  relief="flat", bd=0,
                                  wrap="word", selectbackground=ACCENT)
        self.cookie_txt.pack(fill="x", pady=(4, 8))

        btn_row = tk.Frame(frame, bg=BG)
        btn_row.pack(fill="x")

        self.check_btn = RoundButton(btn_row, "🔍  Kiểm tra Cookie",
                                     self._on_check_cookie,
                                     bg=ACCENT, width=200, height=38)
        self.check_btn.pack(side="left")

        RoundButton(btn_row, "🗑  Xoá Cookie",
                    self._clear_cookie,
                    bg=BG3, hover_bg="#2a2a45", width=160, height=38).pack(side="left", padx=10)

    # ── Log ───────────────────────────────────────────────────────────────────

    def _build_log(self):
        fr = tk.Frame(self, bg=BG, pady=4)
        fr.pack(fill="x", padx=20)
        tk.Label(fr, text="Log:", font=FONT_B, bg=BG, fg=FG2).pack(anchor="w")
        self.log_txt = tk.Text(fr, height=5, font=("Consolas", 9),
                               bg=BG2, fg=FG2, relief="flat", bd=0,
                               state="disabled", selectbackground=ACCENT)
        self.log_txt.pack(fill="x")
        self.log_txt.tag_config("ok",   foreground=SUCCESS)
        self.log_txt.tag_config("err",  foreground=DANGER)
        self.log_txt.tag_config("info", foreground=FG2)
        self.log_txt.tag_config("warn", foreground=WARNING)

    def _log(self, msg, tag="info"):
        self.log_txt.configure(state="normal")
        self.log_txt.insert("end", msg + "\n", tag)
        self.log_txt.see("end")
        self.log_txt.configure(state="disabled")

    # ── Action area (hidden until cookie live) ────────────────────────────────

    def _build_action_area(self):
        self._action_container = tk.Frame(self, bg=BG)
        self._action_container.pack(fill="both", expand=True, padx=20, pady=8)

    def _show_actions(self):
        for w in self._action_container.winfo_children():
            w.destroy()

        frame = self._action_container

        tk.Label(frame, text=f"✅  LIVE  —  UID: {self.uid}  {self.fb_name}",
                 font=FONT_B, bg=BG, fg=SUCCESS).pack(anchor="w", pady=(0, 10))

        sep = tk.Frame(frame, bg=BG3, height=1)
        sep.pack(fill="x", pady=4)

        tk.Label(frame, text="Chọn thao tác muốn thực hiện:",
                 font=FONT_B, bg=BG, fg=FG).pack(anchor="w", pady=(4, 8))

        # ── Đổi avatar ────────────────────────────────────────────────────────
        self._section(frame, "📷  Đổi Avatar",
                      rows=[
                          ("Chọn ảnh & Đổi avatar", self._do_avatar, ACCENT),
                      ])

        # ── Đổi tên ───────────────────────────────────────────────────────────
        name_fr = self._section_frame(frame, "👤  Đổi Tên")
        row = tk.Frame(name_fr, bg=BG2)
        row.pack(fill="x", pady=4)
        self._lbl_entry(row, "First", "first_name_e", 8)
        self._lbl_entry(row, "Middle", "middle_name_e", 8)
        self._lbl_entry(row, "Last", "last_name_e", 8)
        RoundButton(name_fr, "Lưu tên", self._do_name,
                    width=120, height=34).pack(anchor="e", pady=4)

        # ── Đổi ngôn ngữ ──────────────────────────────────────────────────────
        lang_fr = self._section_frame(frame, "🌐  Đổi Ngôn Ngữ")
        lang_row = tk.Frame(lang_fr, bg=BG2)
        lang_row.pack(fill="x", pady=4)
        self._lbl_entry(lang_row, "Locale (vd: vi_VN)", "lang_e", 16)
        RoundButton(lang_fr, "Đổi ngôn ngữ", self._do_lang,
                    width=140, height=34).pack(anchor="e", pady=4)

        # ── Đổi sinh nhật ─────────────────────────────────────────────────────
        bday_fr = self._section_frame(frame, "🎂  Đổi Sinh Nhật  (DD/MM/YYYY)")
        bday_row = tk.Frame(bday_fr, bg=BG2)
        bday_row.pack(fill="x", pady=4)
        self._lbl_entry(bday_row, "Cũ", "old_bday_e", 12)
        self._lbl_entry(bday_row, "Mới", "new_bday_e", 12)
        RoundButton(bday_fr, "Đổi sinh nhật", self._do_bday,
                    width=140, height=34).pack(anchor="e", pady=4)

        # ── City / Hometown ───────────────────────────────────────────────────
        loc_fr = self._section_frame(frame, "📍  City / Quê Quán")
        loc_row = tk.Frame(loc_fr, bg=BG2)
        loc_row.pack(fill="x", pady=4)
        self._lbl_entry(loc_row, "Thành phố hiện tại", "city_e", 18)
        RoundButton(loc_fr, "Đổi City", self._do_city,
                    width=120, height=34).pack(anchor="e", pady=2)
        loc_row2 = tk.Frame(loc_fr, bg=BG2)
        loc_row2.pack(fill="x", pady=4)
        self._lbl_entry(loc_row2, "Quê quán (Hometown)", "hometown_e", 18)
        RoundButton(loc_fr, "Đổi Hometown", self._do_hometown,
                    width=140, height=34).pack(anchor="e", pady=2)

    def _section(self, parent, title, rows):
        fr = self._section_frame(parent, title)
        for label, cmd, color in rows:
            RoundButton(fr, label, cmd, bg=color, hover_bg=color,
                        width=220, height=36).pack(anchor="w", pady=3)
        return fr

    def _section_frame(self, parent, title):
        fr = tk.Frame(parent, bg=BG2, bd=0, relief="flat", pady=8, padx=10)
        fr.pack(fill="x", pady=5)
        tk.Label(fr, text=title, font=FONT_B, bg=BG2, fg=FG).pack(anchor="w", pady=(0, 4))
        return fr

    def _lbl_entry(self, parent, label, attr, width):
        col = tk.Frame(parent, bg=parent["bg"])
        col.pack(side="left", padx=(0, 10))
        tk.Label(col, text=label, font=("Segoe UI", 8), bg=parent["bg"], fg=FG2).pack(anchor="w")
        e = tk.Entry(col, font=FONT, bg=BG3, fg=FG,
                     insertbackground=FG, relief="flat", width=width,
                     selectbackground=ACCENT)
        e.pack()
        setattr(self, attr, e)

    def _hide_actions(self):
        for w in self._action_container.winfo_children():
            w.destroy()

    def _set_status(self, live: bool, name=""):
        if live:
            self.status_dot.config(fg=SUCCESS)
            self.status_lbl.config(fg=SUCCESS,
                                   text=f"LIVE  {name}")
        else:
            self.status_dot.config(fg=DANGER)
            self.status_lbl.config(fg=DANGER, text="DIE / Chưa có cookie")

    # ── Cookie check ──────────────────────────────────────────────────────────

    def _on_check_cookie(self):
        raw = self.cookie_txt.get("1.0", "end").strip()
        if not raw:
            self._log("⚠  Dán cookie vào trước!", "warn")
            return
        cookies = parse_cookies(raw)
        if not cookies:
            self._log("✗  Không phân tích được cookie.", "err")
            return
        uid = extract_uid(cookies)
        if not uid:
            self._log("✗  Không tìm thấy c_user trong cookie.", "err")
            return

        self._log(f"🔍  Đang kiểm tra cookie (UID: {uid})...", "info")
        self.check_btn.update_text("⏳  Đang kiểm tra...")

        def _check():
            live, name = check_cookie_live(cookies)
            self.after(0, lambda: self._on_check_done(live, cookies, uid, name))

        threading.Thread(target=_check, daemon=True).start()

    def _on_check_done(self, live, cookies, uid, name):
        self.check_btn.update_text("🔍  Kiểm tra Cookie")
        if live:
            self.cookies = cookies
            self.uid = uid
            self.fb_name = f"({name})" if name else ""
            self._log(f"✓  LIVE  UID={uid}  {self.fb_name}", "ok")
            self._set_status(True, f"UID: {uid}  {self.fb_name}")
            self._show_actions()
        else:
            self._log("✗  Cookie DIE hoặc không hợp lệ. Hãy thay cookie mới!", "err")
            self._set_status(False)
            self._hide_actions()
            # Highlight ô cookie
            self.cookie_txt.config(bg="#2a1020")
            self.after(1500, lambda: self.cookie_txt.config(bg=BG3))

    def _clear_cookie(self):
        self.cookie_txt.delete("1.0", "end")
        self.cookies = []
        self.uid = ""
        self.fb_name = ""
        self._set_status(False)
        self._hide_actions()
        self._log("Cookie đã xoá.", "info")

    # ── Guards ────────────────────────────────────────────────────────────────

    def _need_cookie(self) -> bool:
        if not self.cookies:
            self._log("✗  Chưa có cookie live!", "err")
            return False
        return True

    def _run_bg(self, fn, *args):
        """Chạy hàm blocking trong thread, trả kết quả về GUI qua log."""
        def _worker():
            ok, msg = fn(*args)
            tag = "ok" if ok else "err"
            prefix = "✓" if ok else "✗"
            self.after(0, lambda: self._log(f"{prefix}  {msg}", tag))
        threading.Thread(target=_worker, daemon=True).start()

    # ── Actions ───────────────────────────────────────────────────────────────

    def _do_avatar(self):
        if not self._need_cookie():
            return
        path = filedialog.askopenfilename(
            title="Chọn ảnh đại diện",
            filetypes=[("Ảnh", "*.jpg *.jpeg *.png *.webp *.gif"), ("Tất cả", "*.*")]
        )
        if not path:
            return
        self._log(f"📷  Đang đổi avatar: {os.path.basename(path)}", "info")
        self._run_bg(selenium_change_avatar, self.cookies, self.uid, path)

    def _do_name(self):
        if not self._need_cookie():
            return
        fn = self.first_name_e.get().strip()
        mn = self.middle_name_e.get().strip()
        ln = self.last_name_e.get().strip()
        if not fn:
            self._log("⚠  Nhập ít nhất First name!", "warn")
            return
        self._log(f"👤  Đang đổi tên → {ln} {mn} {fn}".strip(), "info")
        self._run_bg(api_change_name, self.cookies, fn, mn, ln)

    def _do_lang(self):
        if not self._need_cookie():
            return
        locale = self.lang_e.get().strip()
        if not locale:
            self._log("⚠  Nhập locale (vd: vi_VN)", "warn")
            return
        self._log(f"🌐  Đổi ngôn ngữ → {locale}", "info")
        self._run_bg(api_change_language, self.cookies, locale)

    def _do_bday(self):
        if not self._need_cookie():
            return
        old = self.old_bday_e.get().strip()
        new = self.new_bday_e.get().strip()
        if not old or not new:
            self._log("⚠  Nhập đủ ngày sinh cũ và mới!", "warn")
            return
        self._log(f"🎂  Đổi sinh nhật {old} → {new}", "info")
        self._run_bg(api_change_birthday, self.cookies, old, new)

    def _do_city(self):
        if not self._need_cookie():
            return
        city = self.city_e.get().strip()
        if not city:
            self._log("⚠  Nhập tên thành phố!", "warn")
            return
        self._log(f"📍  Đổi City → {city}", "info")
        self._run_bg(selenium_change_location, self.cookies, self.uid, "city", city)

    def _do_hometown(self):
        if not self._need_cookie():
            return
        ht = self.hometown_e.get().strip()
        if not ht:
            self._log("⚠  Nhập quê quán!", "warn")
            return
        self._log(f"📍  Đổi Hometown → {ht}", "info")
        self._run_bg(selenium_change_location, self.cookies, self.uid, "hometown", ht)


if __name__ == "__main__":
    app = App()
    app.mainloop()

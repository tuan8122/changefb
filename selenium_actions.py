# ──────────────────────────────────────────────
#  selenium_actions.py  –  Selenium: avatar, city, hometown
# ──────────────────────────────────────────────

import time
import os
import traceback

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.keys import Keys

from cookies import extract_uid


# ── Driver ────────────────────────────────────────────────────────────────────

def build_driver() -> webdriver.Chrome:
    from config import HEADLESS

    opt = webdriver.ChromeOptions()

    if HEADLESS:
        # Chrome 112+: headless mới, ổn định hơn và ít bị FB detect hơn
        opt.add_argument("--headless=new")
        opt.add_argument("--window-size=1920,1080")
        opt.add_argument("--disable-gpu")
        opt.add_argument("--no-sandbox")
        opt.add_argument("--disable-dev-shm-usage")

    opt.add_argument("--disable-notifications")
    opt.add_argument("--disable-blink-features=AutomationControlled")
    opt.add_experimental_option("excludeSwitches", ["enable-automation"])
    opt.add_experimental_option("useAutomationExtension", False)

    if not HEADLESS:
        opt.add_argument("--start-maximized")

    driver = webdriver.Chrome(options=opt)
    # Xoá dấu hiệu webdriver để qua FB detect
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
    })
    return driver


def inject_cookies(driver, cookies: list[dict], dbg=None):
    """Mở Facebook, inject cookie, reload. Ném RuntimeError nếu cookie die."""
    _dbg(dbg, "🌐  Mở facebook.com...")
    driver.get("https://www.facebook.com")
    time.sleep(2)
    driver.delete_all_cookies()
    for c in cookies:
        try:
            driver.add_cookie(c)
        except Exception:
            pass
    _dbg(dbg, "🍪  Đã inject cookie, đang tải lại trang...")
    driver.refresh()
    time.sleep(3)
    if "login" in driver.current_url or "checkpoint" in driver.current_url:
        raise RuntimeError("Cookie die hoặc bị checkpoint!")
    _dbg(dbg, f"✅  Đăng nhập thành công!")


def _dbg(dbg, msg: str):
    if dbg:
        dbg(msg)


def _click_first(driver, xpaths: list[str], timeout=8) -> bool:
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


def _click_label(driver, labels: list[str], timeout=8) -> bool:
    xpaths = []
    for lb in labels:
        ll = lb.lower()
        xpaths += [
            f"//div[(@role='button') and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{ll}') or .//span[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{ll}')])]"
        ]
    return _click_first(driver, xpaths, timeout)


# ── Đổi Avatar ────────────────────────────────────────────────────────────────

def change_avatar(cookies: list[dict], uid: str, image_path: str,
                  dbg=None) -> tuple[bool, str]:

    path = os.path.abspath(os.path.expanduser(image_path))
    if not os.path.exists(path):
        return False, f"❌ Không tìm thấy file: {path}"

    driver = None
    try:
        _dbg(dbg, "🖥  Khởi động Chrome...")
        driver = build_driver()
        inject_cookies(driver, cookies, dbg)

        _dbg(dbg, f"👤  Mở profile UID={uid}...")
        driver.get(f"https://www.facebook.com/profile.php?id={uid}")
        time.sleep(3)

        _dbg(dbg, "🔍  Tìm nút 'Cập nhật ảnh đại diện'...")
        open_xpaths = [
            "//div[@role='button' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'update profile picture') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'edit profile picture') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'cập nhật ảnh đại diện') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'chỉnh sửa ảnh đại diện'))]",
            "//div[@role='button'][.//span[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'update profile picture') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'cập nhật ảnh đại diện')]]",
        ]
        if not _click_first(driver, open_xpaths, 10):
            return False, "❌ Không tìm thấy nút đổi avatar"
        _dbg(dbg, "👆  Đã click nút, mở menu chọn ảnh...")

        menu_xpaths = [
            "//div[@role='button' or @role='menuitem'][.//span[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'upload photo') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'tải ảnh lên') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'select profile picture') or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'chọn ảnh đại diện')]]",
        ]
        _click_first(driver, menu_xpaths, 6)

        _dbg(dbg, "📂  Tìm input file ẩn để inject ảnh...")
        wait = WebDriverWait(driver, 15)
        file_input = wait.until(EC.presence_of_element_located((By.XPATH,
            "(//input[@type='file' and (contains(@accept,'image') or contains(@accept,'video') or not(@accept))])[last()]"
        )))
        driver.execute_script(
            "arguments[0].removeAttribute('hidden');"
            "arguments[0].style.display='block';"
            "arguments[0].style.visibility='visible';",
            file_input,
        )
        _dbg(dbg, f"📤  Đang gán file: <code>{os.path.basename(path)}</code>")
        file_input.send_keys(path)
        time.sleep(4)

        _dbg(dbg, "🔍  Tìm nút Next / Save / Done...")
        for labels in [["next", "tiếp"], ["save", "lưu"], ["done", "xong"]]:
            if _click_label(driver, labels, 8):
                _dbg(dbg, f"👆  Đã bấm [{' / '.join(labels)}]")
                time.sleep(3)

        time.sleep(2)
        return True, "✅ Đổi avatar thành công!"

    except RuntimeError as e:
        return False, f"❌ {e}"
    except Exception as e:
        traceback.print_exc()
        return False, f"❌ Lỗi: {e}"
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass


# ── Đổi City / Hometown ───────────────────────────────────────────────────────

def change_location(cookies: list[dict], uid: str, loc_type: str, name: str,
                    dbg=None) -> tuple[bool, str]:

    if loc_type == "city":
        label_vn = "City (Thành phố hiện tại)"
        btn_x = (
            "//div[@role='button' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'current city') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hiện tại') or .//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'current city') or contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hiện tại')])]"
            "[not(contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'audience'))]"
        )
        inp_x = "//input[@type='search' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'city') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'thành phố'))]"
    else:
        label_vn = "Hometown (Quê quán)"
        btn_x = (
            "//div[@role='button' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hometown') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'quê quán') or .//span[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hometown') or contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'quê quán')])]"
            "[not(contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'audience'))]"
        )
        inp_x = "//input[@type='search' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'hometown') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'quê quán'))]"

    driver = None
    try:
        _dbg(dbg, "🖥  Khởi động Chrome...")
        driver = build_driver()
        inject_cookies(driver, cookies, dbg)

        target = f"https://www.facebook.com/profile.php?id={uid}&sk=directory_personal_details"
        _dbg(dbg, f"🌐  Mở trang Personal Details (UID={uid})...")
        driver.get(target)
        time.sleep(3)
        driver.execute_script("window.scrollTo(0, 800);")
        time.sleep(2)

        wait = WebDriverWait(driver, 20)
        _dbg(dbg, f"🔍  Tìm nút sửa [{label_vn}]...")
        edit_btn = wait.until(EC.element_to_be_clickable((By.XPATH, btn_x)))
        driver.execute_script("arguments[0].click();", edit_btn)
        time.sleep(2)

        _dbg(dbg, f"⌨️  Nhập '{name}' vào ô tìm kiếm...")
        loc_input = wait.until(EC.element_to_be_clickable((By.XPATH, inp_x)))
        loc_input.send_keys(Keys.CONTROL + "a")
        loc_input.send_keys(Keys.BACKSPACE)
        time.sleep(1)
        loc_input.send_keys(name)

        _dbg(dbg, "⏳  Chờ Facebook tải gợi ý (3s)...")
        time.sleep(3)
        loc_input.send_keys(Keys.DOWN)
        time.sleep(1)
        _dbg(dbg, "✔️  Chọn kết quả đầu tiên...")
        loc_input.send_keys(Keys.RETURN)
        time.sleep(2)

        save_x = (
            "//div[@role='button' and (contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'save') or contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lưu') or .//span[contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'save') or contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'lưu')])]"
        )
        _dbg(dbg, "💾  Tìm nút Lưu và click...")
        save_btn = wait.until(EC.element_to_be_clickable((By.XPATH, save_x)))
        driver.execute_script("arguments[0].click();", save_btn)
        time.sleep(3)

        return True, f"✅ Đổi <b>{label_vn}</b> → {name} thành công!"

    except RuntimeError as e:
        return False, f"❌ {e}"
    except Exception as e:
        traceback.print_exc()
        return False, f"❌ Lỗi: {e}"
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass

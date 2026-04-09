# ──────────────────────────────────────────────
#  bot.py  –  Auto Fake Clone  (python-telegram-bot v20)
# ──────────────────────────────────────────────

import asyncio
import json
import os
import re
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TimedOut, NetworkError
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters,
)
from telegram.request import HTTPXRequest

from config      import BOT_TOKEN, ADMIN_IDS, AUTHOR, BOT_NAME, GROUP_USERNAME, MAX_FREE_USES
from cookies     import parse_cookies, extract_uid, check_cookie_live
from fb_api      import change_name, change_language, change_birthday, change_avatar_api, change_city, change_hometown
from avatar      import upload_avatar, upload_cover

logging.basicConfig(format="%(asctime)s [%(levelname)s] %(message)s", level=logging.WARNING)


# ══════════════════════════════════════════════════════════════════════════════
#  STATE
# ══════════════════════════════════════════════════════════════════════════════

class UserState:
    def __init__(self):
        self.cookies:      list[dict] = []
        self.uid:          str        = ""
        self.fb_name:      str        = ""
        self.waiting_for:  str        = ""   # trạng thái chờ input
        self.bday_old:     str        = ""   # bước 1 sinh nhật
        # ── Cấu hình form ──────────────────────────────
        self.cfg_avatar:   str        = ""   # đường dẫn file local
        self.cfg_cover:    str        = ""   # đường dẫn file local (ảnh bìa)
        self.cfg_name:     str        = ""   # "First|Middle|Last"
        self.cfg_lang:     str        = ""   # "vi_VN"
        self.cfg_bday_old: str        = ""
        self.cfg_bday_new: str        = ""
        self.cfg_city:     str        = ""
        self.cfg_hometown: str        = ""
        self.cfg_msg_id:   int        = 0    # message_id của config menu


def get_state(context: ContextTypes.DEFAULT_TYPE) -> UserState:
    if "state" not in context.user_data:
        context.user_data["state"] = UserState()
    return context.user_data["state"]


# ══════════════════════════════════════════════════════════════════════════════
#  USER.JSON  –  Lưu lượt dùng theo Telegram user ID
# ══════════════════════════════════════════════════════════════════════════════

_USER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user.json")


def _load_users() -> dict:
    try:
        with open(_USER_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_users(data: dict):
    with open(_USER_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_remaining(tg_id: int) -> int:
    """Trả về số lượt còn lại. Admin = -1 (vô hạn)."""
    if tg_id in ADMIN_IDS:
        return -1
    users = _load_users()
    uid_str = str(tg_id)
    if uid_str not in users:
        users[uid_str] = {"uses": 0}
        _save_users(users)
    return max(0, MAX_FREE_USES - users[uid_str].get("uses", 0))


def consume_use(tg_id: int) -> bool:
    """Trừ 1 lượt. Trả True nếu còn lượt, False nếu hết."""
    if tg_id in ADMIN_IDS:
        return True
    users = _load_users()
    uid_str = str(tg_id)
    if uid_str not in users:
        users[uid_str] = {"uses": 0}
    current = users[uid_str].get("uses", 0)
    if current >= MAX_FREE_USES:
        return False
    users[uid_str]["uses"] = current + 1
    _save_users(users)
    return True


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


async def check_group_member(bot, tg_id: int) -> bool:
    """Kiểm tra user đã join @GROUP_USERNAME chưa."""
    if not GROUP_USERNAME:
        return True
    try:
        member = await bot.get_chat_member(f"@{GROUP_USERNAME}", tg_id)
        return member.status in ("member", "administrator", "creator")
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════════════════════
#  TEXT & KEYBOARDS
# ══════════════════════════════════════════════════════════════════════════════

def main_menu_text(st: UserState, tg_id: int = 0) -> str:
    if st.uid:
        uid_line = f"🪪 <b>UID:</b> <code>{st.uid}</code>  🟢 LIVE"
    else:
        uid_line = "🔐 Chưa có cookie"
    remaining = get_remaining(tg_id)
    if remaining == -1:
        uses_line = "👑 Admin — Không giới hạn"
    else:
        uses_line = f"🎫 Lượt còn lại: <b>{remaining}/{MAX_FREE_USES}</b>"
    return (
        f"😎 <b>{BOT_NAME}</b>\n"
        f"Made by {AUTHOR}\n"
        f"──────────────────\n"
        f"{uid_line}\n"
        f"{uses_line}\n"
        f"──────────────────\n"
        f"❤️ Chọn chức năng:"
    )


def kb_main(st: UserState) -> InlineKeyboardMarkup:
    if st.cookies:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🍪 Đổi Cookie",      callback_data="action_setcookie")],
            [InlineKeyboardButton("⚙️ Cấu hình & Chạy", callback_data="menu_config")],
            [InlineKeyboardButton("🗑 Xóa Cookie",      callback_data="action_delcookie")],
        ])
    else:
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("🍪 Nhập Cookie",     callback_data="action_setcookie")],
        ])


def _mark(val: str) -> str:
    return "✅" if val else "❌"


def config_text(st: UserState) -> str:
    def row(emoji, label, val):
        display = f"✅ <code>{val}</code>" if val else "❌ chưa điền"
        return f"{emoji} <b>{label}:</b> {display}"

    name_display = st.cfg_name.replace("|", " ") if st.cfg_name else ""
    bday_display = (f"{st.cfg_bday_old} → {st.cfg_bday_new}"
                    if st.cfg_bday_new else "")
    avatar_display = "có ảnh" if st.cfg_avatar else ""
    cover_display  = "có ảnh" if st.cfg_cover else ""

    lines = [
        f"⚙️ <b>Cấu hình thay đổi</b>",
        f"━━━━━━━━━━━━━━━━━━━",
        row("🖼", "Avatar",    avatar_display),
        row("🌄", "Ảnh Bìa",   cover_display),
        row("👤", "Tên",       name_display),
        row("🌐", "Ngôn Ngữ", st.cfg_lang),
        row("🎂", "Sinh Nhật", bday_display),
        row("📍", "City",      st.cfg_city),
        row("🏠", "Hometown",  st.cfg_hometown),
        f"━━━━━━━━━━━━━━━━━━━",
        f"📝 Điền mục muốn thay đổi, bỏ trống = bỏ qua",
        f"▶️ Nhấn <b>Chạy</b> khi đã điền xong",
    ]
    return "\n".join(lines)


def kb_config(st: UserState) -> InlineKeyboardMarkup:
    m = _mark
    has_any = any([st.cfg_avatar, st.cfg_cover, st.cfg_name, st.cfg_lang,
                   st.cfg_bday_new, st.cfg_city, st.cfg_hometown])
    rows = [
        [InlineKeyboardButton(f"{m(st.cfg_avatar)} 🖼 Avatar",     callback_data="cfg_avatar"),
         InlineKeyboardButton(f"{m(st.cfg_cover)} 🌄 Ảnh Bìa",     callback_data="cfg_cover")],
        [InlineKeyboardButton(f"{m(st.cfg_name)}   👤 Tên",        callback_data="cfg_name"),
         InlineKeyboardButton(f"{m(st.cfg_lang)}   🌐 Ngôn Ngữ",  callback_data="cfg_lang")],
        [InlineKeyboardButton(f"{m(st.cfg_bday_new)}🎂 Sinh Nhật", callback_data="cfg_bday"),
         InlineKeyboardButton(f"{m(st.cfg_city)}   📍 City",       callback_data="cfg_city")],
        [InlineKeyboardButton(f"{m(st.cfg_hometown)}🏠 Hometown",   callback_data="cfg_hometown")],
    ]
    if has_any:
        rows.append([
            InlineKeyboardButton("🚀 Chạy Tất Cả",  callback_data="cfg_run"),
            InlineKeyboardButton("🗑 Xóa Hết",      callback_data="cfg_clear"),
        ])
    rows.append([InlineKeyboardButton("🔙 Về Menu", callback_data="menu_main")])
    return InlineKeyboardMarkup(rows)


def kb_back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Về Menu", callback_data="menu_main")]])


def kb_set_cookie() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🍪 Nhập Cookie mới", callback_data="action_setcookie")],
        [InlineKeyboardButton("🔙 Menu",            callback_data="menu_main")],
    ])


# ══════════════════════════════════════════════════════════════════════════════
#  DEBUG HELPER
# ══════════════════════════════════════════════════════════════════════════════

def make_debugger(send_fn, edit_fn, header: str):
    """
    Trả về hàm dbg(msg, done=False).
    Mỗi lần gọi EDIT lại 1 tin nhắn → không spam.
    """
    lines  = [f"⚡ <b>{header}</b>"]
    holder = [None]
    loop   = asyncio.get_event_loop()

    def dbg(msg: str, done: bool = False):
        icon = "✅" if done else "  ▸"
        lines.append(f"{icon} {msg}")
        body = "\n".join(lines)
        if holder[0] is None:
            fut = asyncio.run_coroutine_threadsafe(send_fn(body), loop)
            holder[0] = fut.result(timeout=15)
        else:
            asyncio.run_coroutine_threadsafe(edit_fn(holder[0], body), loop).result(timeout=15)

    return dbg


# ══════════════════════════════════════════════════════════════════════════════
#  /start
# ══════════════════════════════════════════════════════════════════════════════

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user  = update.effective_user
    tg_id = user.id
    name  = user.full_name or user.username or str(tg_id)

    # ── Kiểm tra đã join group ────────────────────────────────────────────
    in_group = await check_group_member(context.bot, tg_id)
    if not in_group:
        print(f"❌ [{tg_id}] {name} — chưa vào nhóm @{GROUP_USERNAME}")
        await update.message.reply_text(
            f"⛔ <b>Bạn chưa tham gia nhóm!</b>\n\n"
            f"👉 Hãy join <b>@{GROUP_USERNAME}</b> rồi bấm /start lại.",
            parse_mode="HTML",
        )
        return

    remaining = get_remaining(tg_id)
    tag = "👑 Admin" if remaining == -1 else f"🎫 {remaining}/{MAX_FREE_USES}"
    print(f"✅ [{tg_id}] {name} — đã vào nhóm | {tag}")

    st = get_state(context)
    st.waiting_for = ""
    await update.message.reply_text(
        main_menu_text(st, tg_id), reply_markup=kb_main(st), parse_mode="HTML"
    )



# ══════════════════════════════════════════════════════════════════════════════
#  CALLBACK HANDLER
# ══════════════════════════════════════════════════════════════════════════════

async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user  = update.effective_user
    tg_id = user.id
    uname = user.full_name or user.username or str(tg_id)

    # ── Check group ────────────────────────────────────────────────────
    if not await check_group_member(context.bot, tg_id):
        await query.message.reply_text(
            f"⛔ <b>Bạn chưa tham gia nhóm!</b>\n"
            f"👉 Join <b>@{GROUP_USERNAME}</b> rồi bấm /start lại.",
            parse_mode="HTML",
        )
        return

    data = query.data
    st   = get_state(context)
    print(f"🔹 [{tg_id}] {uname} → {data}")

    async def reply(text, kb=None):
        await query.message.reply_text(text, reply_markup=kb, parse_mode="HTML")

    async def edit(text, kb=None):
        try:
            await query.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
        except Exception:
            await reply(text, kb)

    def need_cookie():
        return not st.cookies

    # ── Menu chính ────────────────────────────────────────────────────────────
    if data == "menu_main":
        st.waiting_for = ""
        await edit(main_menu_text(st, tg_id), kb_main(st))

    # ── Cookie ────────────────────────────────────────────────────────────────
    elif data == "action_setcookie":
        st.waiting_for = "cookie"
        await reply("🍪 <b>Dán cookie Facebook vào đây:</b>\n"
                    "<i>Chuỗi <code>name=value; ...</code> hoặc JSON array</i>")

    elif data == "action_delcookie":
        st.cookies = []; st.uid = ""; st.fb_name = ""
        await reply("🗑 Đã xoá cookie.", kb_main(st))

    # ── Cấu hình menu ─────────────────────────────────────────────────────────
    elif data == "menu_config":
        if need_cookie():
            await reply("⚠️ <b>Chưa có cookie!</b>\nNhập cookie trước.", kb_set_cookie())
            return
        sent = await reply(config_text(st), kb_config(st))
        if sent:
            st.cfg_msg_id = sent.message_id

    # ── Các mục cấu hình ──────────────────────────────────────────────────────
    elif data == "cfg_avatar":
        if need_cookie():
            await reply("⚠️ Chưa có cookie!"); return
        st.waiting_for = "cfg_avatar"
        await reply("🖼 <b>Gửi ảnh muốn đặt làm avatar</b>\n"
                    "<i>(Gửi dạng file/document để giữ chất lượng)</i>")

    elif data == "cfg_cover":
        if need_cookie():
            await reply("⚠️ Chưa có cookie!"); return
        st.waiting_for = "cfg_cover"
        await reply("🌄 <b>Gửi ảnh muốn đặt làm ảnh bìa (cover)</b>\n"
                    "<i>(Gửi dạng file/document để giữ chất lượng)</i>")

    elif data == "cfg_name":
        if need_cookie():
            await reply("⚠️ Chưa có cookie!"); return
        st.waiting_for = "cfg_name"
        await reply("👤 <b>Đặt Tên</b>\n\nGửi: <code>TenChinh TenDem Ho</code>\nVD: <code>Nam Van Nguyen</code>")

    elif data == "cfg_lang":
        if need_cookie():
            await reply("⚠️ Chưa có cookie!"); return
        st.waiting_for = "cfg_lang"
        await reply("🌐 <b>Chọn Ngôn Ngữ</b>\n\n"
                    "<code>vi_VN</code> – Tiếng Việt\n"
                    "<code>en_US</code> – English\n"
                    "<code>zh_CN</code> – 中文\n"
                    "<code>ko_KR</code> – 한국어\n\nGửi mã locale:")

    elif data == "cfg_bday":
        if need_cookie():
            await reply("⚠️ Chưa có cookie!"); return
        st.waiting_for = "cfg_bday_old"
        await reply("🎂 <b>Đổi Sinh Nhật</b>\n\nBước 1 – Gửi ngày sinh <b>CŨ</b> (DD/MM/YYYY):")

    elif data == "cfg_city":
        if need_cookie():
            await reply("⚠️ Chưa có cookie!"); return
        st.waiting_for = "cfg_city"
        await reply("📍 <b>Đặt City</b>\n\nGửi tên thành phố:")

    elif data == "cfg_hometown":
        if need_cookie():
            await reply("⚠️ Chưa có cookie!"); return
        st.waiting_for = "cfg_hometown"
        await reply("🏠 <b>Đặt Hometown</b>\n\nGửi tên quê quán:")

    elif data == "cfg_clear":
        st.cfg_avatar = st.cfg_cover = st.cfg_name = st.cfg_lang = ""
        st.cfg_bday_old = st.cfg_bday_new = ""
        st.cfg_city = st.cfg_hometown = ""
        await edit(config_text(st), kb_config(st))

    # ── Chạy tất cả ───────────────────────────────────────────────────────────
    elif data == "cfg_run":
        if need_cookie():
            await reply("⚠️ Chưa có cookie!"); return

        has_any = any([st.cfg_avatar, st.cfg_cover, st.cfg_name, st.cfg_lang,
                       st.cfg_bday_new, st.cfg_city, st.cfg_hometown])
        if not has_any:
            await reply("⚠️ Chưa điền thông tin nào!\nVào <b>Cấu hình</b> và điền ít nhất 1 mục.",
                        kb_back())
            return

        # ── Kiểm tra lượt dùng ────────────────────────────────────────────
        if not consume_use(tg_id):
            print(f"⛔ [{tg_id}] {uname} — hết lượt!")
            await reply(
                f"⛔ <b>Bạn đã hết {MAX_FREE_USES} lượt miễn phí!</b>\n"
                f"Liên hệ admin để được thêm lượt.",
                kb_back(),
            )
            return

        remaining = get_remaining(tg_id)
        items = [k for k, v in [("Avatar", st.cfg_avatar), ("Cover", st.cfg_cover), ("Tên", st.cfg_name),
                 ("Lang", st.cfg_lang), ("BDay", st.cfg_bday_new),
                 ("City", st.cfg_city), ("Hometown", st.cfg_hometown)] if v]
        print(f"🚀 [{tg_id}] {uname} — CHẠY [{', '.join(items)}] | còn {remaining} lượt")

        loop = asyncio.get_event_loop()

        async def send_plain(t):
            sent = await query.message.reply_text(t, parse_mode="HTML")
            return sent.message_id

        async def edit_plain(mid, t):
            await context.bot.edit_message_text(
                chat_id=query.message.chat_id, message_id=mid, text=t, parse_mode="HTML")

        dbg = make_debugger(send_plain, edit_plain, "Đang xử lý")

        snap_cookies  = list(st.cookies)
        snap_uid      = st.uid
        cfg_avatar    = st.cfg_avatar
        cfg_cover     = st.cfg_cover
        cfg_name      = st.cfg_name
        cfg_lang      = st.cfg_lang
        cfg_bday_old  = st.cfg_bday_old
        cfg_bday_new  = st.cfg_bday_new
        cfg_city      = st.cfg_city
        cfg_hometown  = st.cfg_hometown

        def _run_all():
            results = []

            # Avatar – dùng API thuần (curl_cffi), không cần Selenium
            if cfg_avatar:
                dbg("🖼 Đang upload Avatar...")
                ok, msg = upload_avatar(snap_cookies, cfg_avatar, dbg)
                dbg(f"🖼 Avatar → {msg}", done=ok)
                results.append(("Avatar", ok))

            # Cover
            if cfg_cover:
                dbg("🌄 Đang upload Ảnh Bìa...")
                ok, msg = upload_cover(snap_cookies, cfg_cover, dbg)
                dbg(f"🌄 Ảnh Bìa → {msg}", done=ok)
                results.append(("Ảnh Bìa", ok))

            # Tên
            if cfg_name:
                dbg("👤 Đổi Tên...")
                parts  = cfg_name.split("|")
                first  = parts[0] if len(parts) > 0 else ""
                middle = parts[1] if len(parts) > 1 else ""
                last   = parts[2] if len(parts) > 2 else ""
                ok, msg = change_name(snap_cookies, first, middle, last)
                dbg(f"👤 Tên → {msg}", done=ok)
                results.append(("Tên", ok))

            # Ngôn ngữ
            if cfg_lang:
                dbg(f"🌐 Đổi Ngôn Ngữ → {cfg_lang}...")
                ok, msg = change_language(snap_cookies, cfg_lang)
                dbg(f"🌐 Ngôn Ngữ → {msg}", done=ok)
                results.append(("Ngôn Ngữ", ok))

            # Sinh nhật
            if cfg_bday_new:
                dbg(f"🎂 Đổi Sinh Nhật {cfg_bday_old}→{cfg_bday_new}...")
                ok, msg = change_birthday(snap_cookies, cfg_bday_old, cfg_bday_new)
                dbg(f"🎂 Sinh Nhật → {msg}", done=ok)
                results.append(("Sinh Nhật", ok))

            # City – dùng API
            if cfg_city:
                dbg(f"📍 Đổi City → {cfg_city}...")
                ok, msg = change_city(snap_cookies, cfg_city)
                dbg(f"📍 City → {msg}", done=ok)
                results.append(("City", ok))

            # Hometown – dùng API
            if cfg_hometown:
                dbg(f"🏠 Đổi Hometown → {cfg_hometown}...")
                ok, msg = change_hometown(snap_cookies, cfg_hometown)
                dbg(f"🏠 Hometown → {msg}", done=ok)
                results.append(("Hometown", ok))

            # Tổng kết
            total  = len(results)
            passed = sum(1 for _, ok in results if ok)
            summary = "\n".join(
                f"{'✅' if ok else '❌'} {label}" for label, ok in results
            )
            dbg(f"\n━━━━━━━━━━━━━━━━━━━\n{summary}\n\n{'✅' if passed == total else '⚠️'} Hoàn thành {passed}/{total}", done=True)

        await loop.run_in_executor(None, _run_all)


# ══════════════════════════════════════════════════════════════════════════════
#  MESSAGE HANDLER
# ══════════════════════════════════════════════════════════════════════════════

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message is None:
        return

    tg_id = update.effective_user.id
    # ── Check group ────────────────────────────────────────────────────
    if not await check_group_member(context.bot, tg_id):
        await update.message.reply_text(
            f"⛔ Join <b>@{GROUP_USERNAME}</b> rồi bấm /start lại.",
            parse_mode="HTML",
        )
        return

    msg  = update.message
    text = (msg.text or "").strip()
    st   = get_state(context)
    loop = asyncio.get_event_loop()

    async def reply(t, kb=None):
        await msg.reply_text(t, reply_markup=kb, parse_mode="HTML")

    async def send_plain(t):
        sent = await msg.reply_text(t, parse_mode="HTML")
        return sent.message_id

    async def edit_plain(mid, t):
        await context.bot.edit_message_text(
            chat_id=msg.chat_id, message_id=mid, text=t, parse_mode="HTML")

    async def refresh_config():
        """Edit lại config menu sau khi set 1 field."""
        if st.cfg_msg_id:
            try:
                await context.bot.edit_message_text(
                    chat_id=msg.chat_id, message_id=st.cfg_msg_id,
                    text=config_text(st), reply_markup=kb_config(st), parse_mode="HTML")
            except Exception:
                pass

    # ── Cookie ────────────────────────────────────────────────────────────────
    if st.waiting_for == "cookie":
        uname = update.effective_user.full_name or str(tg_id)
        print(f"🍪 [{tg_id}] {uname} — nhập cookie ({len(text)} ký tự)")
        st.waiting_for = ""
        cookies = parse_cookies(text)
        uid     = extract_uid(cookies)
        if not cookies or not uid:
            print(f"   ❌ cookie không hợp lệ")
            await reply("❌ Không phân tích được cookie / thiếu c_user.", kb_set_cookie())
            return

        init = (f"⚡ <b>Kiểm tra Cookie</b>\n"
                f"  ▸ {len(cookies)} cookie | UID={uid}\n"
                f"  ▸ Đang kiểm tra...")
        check_msg = await msg.reply_text(init, parse_mode="HTML")

        def _check():
            return check_cookie_live(cookies)

        live, uid2, name = await loop.run_in_executor(None, _check)

        if live:
            st.cookies  = cookies
            st.uid      = uid2 or uid
            st.fb_name  = name
            print(f"   ✅ LIVE — UID={st.uid} Name={name}")
            done = (f"⚡ <b>Kiểm tra Cookie</b>\n"
                    f"  ▸ {len(cookies)} cookie | UID={uid}\n"
                    f"✅ LIVE – UID={st.uid}")
            await check_msg.edit_text(done, parse_mode="HTML")
            await reply(main_menu_text(st, tg_id), kb_main(st))
        else:
            print(f"   ❌ DIE")
            done = (f"⚡ <b>Kiểm tra Cookie</b>\n"
                    f"  ▸ {len(cookies)} cookie | UID={uid}\n"
                    f"❌ Cookie DIE hoặc không hợp lệ!")
            await check_msg.edit_text(done, parse_mode="HTML")
            await reply("🔴 <b>Cookie DIE!</b>\nLấy cookie mới và thử lại.", kb_set_cookie())
        return

    # ── Config: Avatar ────────────────────────────────────────────────────────
    if st.waiting_for == "cfg_avatar":
        file_id = None
        if msg.document: file_id = msg.document.file_id
        elif msg.photo:  file_id = msg.photo[-1].file_id
        if not file_id:
            await reply("⚠️ Hãy gửi ảnh dạng <b>file/document</b>."); return
        st.waiting_for = ""
        file = await context.bot.get_file(file_id)
        ext  = os.path.splitext(file.file_path)[1] or ".jpg"
        local = os.path.abspath(f"tg_avatar{ext}")
        await file.download_to_drive(local)
        st.cfg_avatar = local
        await reply(f"✅ Đã lưu ảnh: <code>{local}</code>")
        await refresh_config()
        return

    # ── Config: Ảnh Bìa ────────────────────────────────────────────────────────
    if st.waiting_for == "cfg_cover":
        file_id = None
        if msg.document: file_id = msg.document.file_id
        elif msg.photo:  file_id = msg.photo[-1].file_id
        if not file_id:
            await reply("⚠️ Hãy gửi ảnh dạng <b>file/document</b>."); return
        st.waiting_for = ""
        file = await context.bot.get_file(file_id)
        ext  = os.path.splitext(file.file_path)[1] or ".jpg"
        local = os.path.abspath(f"tg_cover{ext}")
        await file.download_to_drive(local)
        st.cfg_cover = local
        await reply(f"✅ Đã lưu ảnh bìa: <code>{local}</code>")
        await refresh_config()
        return

    # ── Config: Tên ───────────────────────────────────────────────────────────
    if st.waiting_for == "cfg_name" and text:
        tokens = text.split()
        first  = tokens[0] if tokens else ""
        last   = tokens[-1] if len(tokens) >= 2 else ""
        mid    = " ".join(tokens[1:-1]) if len(tokens) > 2 else ""
        st.cfg_name    = f"{first}|{mid}|{last}"
        st.waiting_for = ""
        await reply(f"✅ Đã lưu tên: <code>{first} {mid} {last}</code>")
        await refresh_config()
        return

    # ── Config: Ngôn ngữ ──────────────────────────────────────────────────────
    if st.waiting_for == "cfg_lang" and text:
        st.cfg_lang    = text.strip()
        st.waiting_for = ""
        await reply(f"✅ Đã lưu ngôn ngữ: <code>{st.cfg_lang}</code>")
        await refresh_config()
        return

    # ── Config: Sinh nhật (2 bước) ────────────────────────────────────────────
    if st.waiting_for == "cfg_bday_old" and text:
        if not re.match(r"\d{1,2}/\d{1,2}/\d{4}", text):
            await reply("⚠️ Sai định dạng! Gửi theo DD/MM/YYYY"); return
        st.cfg_bday_old = text.strip()
        st.waiting_for  = "cfg_bday_new"
        await reply(f"✅ Ngày sinh cũ: <code>{text}</code>\n\nBước 2 – Gửi ngày sinh <b>MỚI</b>:")
        return

    if st.waiting_for == "cfg_bday_new" and text:
        if not re.match(r"\d{1,2}/\d{1,2}/\d{4}", text):
            await reply("⚠️ Sai định dạng! Gửi theo DD/MM/YYYY"); return
        st.cfg_bday_new = text.strip()
        st.waiting_for  = ""
        await reply(f"✅ Đã lưu sinh nhật: <code>{st.cfg_bday_old} → {st.cfg_bday_new}</code>")
        await refresh_config()
        return

    # ── Config: City ──────────────────────────────────────────────────────────
    if st.waiting_for == "cfg_city" and text:
        st.cfg_city    = text.strip()
        st.waiting_for = ""
        await reply(f"✅ Đã lưu City: <code>{st.cfg_city}</code>")
        await refresh_config()
        return

    # ── Config: Hometown ──────────────────────────────────────────────────────
    if st.waiting_for == "cfg_hometown" and text:
        st.cfg_hometown = text.strip()
        st.waiting_for  = ""
        await reply(f"✅ Đã lưu Hometown: <code>{st.cfg_hometown}</code>")
        await refresh_config()
        return

    # Lệnh / không khớp
    if text.startswith("/"):
        st.waiting_for = ""
        await reply(main_menu_text(st), kb_main(st))


# ══════════════════════════════════════════════════════════════════════════════
#  ERROR HANDLER
# ══════════════════════════════════════════════════════════════════════════════

async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE):
    err = context.error
    if isinstance(err, (TimedOut, NetworkError)):
        return
    print(f"[ERROR] {err}")


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    print(f"🤖 {BOT_NAME} | Made by {AUTHOR}")
    print(f"   Token : {BOT_TOKEN[:20]}...")
    print(f"   Admins: {ADMIN_IDS if ADMIN_IDS else 'tất cả'}")
    print("   Gửi /start trong Telegram để bắt đầu.\n")

    req = HTTPXRequest(
        connection_pool_size=200,
        connect_timeout=30.0,
        read_timeout=60.0,
        write_timeout=30.0,
        pool_timeout=30.0,
    )
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .request(req)
        .concurrent_updates(256)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, on_message))
    app.add_error_handler(on_error)

    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()

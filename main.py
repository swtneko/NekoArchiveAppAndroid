# -*- coding: utf-8 -*-
"""
NW Auto Live (Android) — giao diện Kivy.
UI chỉ là "điều khiển từ xa": engine chạy trong foreground service (service/main.py),
hai bên nói chuyện qua file trong thư mục ipc/ (xem ngcore.py).
"""

import copy
import json
import os
import re
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.recycleboxlayout import RecycleBoxLayout
from kivy.uix.recycleview import RecycleView
from kivy.uix.screenmanager import NoTransition, Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner, SpinnerOption
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.utils import escape_markup, get_color_from_hex as hexc, platform

import droid
import ngcore as core

# ============================================================
# MÀU
# ============================================================
BG, CARD, INPUT, BORDER = hexc("#0c0f16"), hexc("#151a26"), hexc("#1b2131"), hexc("#2a3148")
TEXT, MUTED, ACCENT, ACCENT_D = hexc("#e9ecf5"), hexc("#8a93ad"), hexc("#7c6cff"), hexc("#6354e6")
GREEN, RED, AMBER, BLUE = hexc("#22c55e"), hexc("#ef4444"), hexc("#f59e0b"), hexc("#3b82f6")
GRAY, ORANGE, TOGGLE_OFF = hexc("#475069"), hexc("#f97316"), hexc("#3a4257")
WHITE = [1, 1, 1, 1]

STATE_UI = {
    core.STATE_STOPPED: ("Đã dừng", GRAY),
    core.STATE_STARTING: ("Khởi động", AMBER),
    core.STATE_OFFLINE: ("Đang theo dõi", BLUE),
    core.STATE_LIVE: ("ĐANG LIVE", RED),
    core.STATE_ERROR: ("Lỗi", ORANGE),
}
LEVEL_HEX = {"error": "#ef4444", "warn": "#f59e0b", "ok": "#22c55e", "info": "#e9ecf5"}

# Roboto không có ngoặc CJK 《》 -> dùng font hệ thống (nếu có) cho ô tiêu đề / mô tả
FALLBACK_FONT = next((p for p in (
    "/system/fonts/NotoSansCJK-Regular.ttc", "/system/fonts/NotoSansCJKjp-Regular.otf",
    "/system/fonts/NotoSansSC-Regular.otf", "/system/fonts/DroidSansFallback.ttf") if os.path.isfile(p)), "Roboto")

_palette = {"c_bg": BG, "c_card": CARD, "c_input": INPUT, "c_border": BORDER, "c_text": TEXT,
            "c_muted": MUTED, "c_accent": ACCENT, "c_off": TOGGLE_OFF}
KV_HEADER = "\n".join(f"#:set {k} {tuple(v)}" for k, v in _palette.items())

KV = KV_HEADER + """
<Card>:
    canvas.before:
        Color:
            rgba: self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.rad]

<WLabel>:
    color: c_text
    text_size: self.width, None
    size_hint_y: None
    height: self.texture_size[1]
    halign: 'left'
    valign: 'top'

<FLabel>:
    color: c_text
    text_size: self.size
    halign: 'left'
    valign: 'middle'

<Pill>:
    size_hint_y: None
    height: dp(28)
    bold: True
    font_size: sp(11)
    color: self.fg
    canvas.before:
        Color:
            rgba: self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(9)]

<Chip>:
    size_hint_x: None
    width: self.texture_size[0] + dp(26)

<Avatar>:
    size_hint: None, None
    size: dp(44), dp(44)
    bold: True
    font_size: sp(18)
    color: 1, 1, 1, 1
    canvas.before:
        Color:
            rgba: self.bg
        Ellipse:
            pos: self.pos
            size: self.size

<RBtn>:
    size_hint_y: None
    height: dp(46)
    bold: True
    font_size: sp(14)
    color: self.fg
    opacity: 0.4 if self.disabled else 1
    canvas.before:
        Color:
            rgba: self.bg_down if self.state == 'down' else self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(12)]

<RInput>:
    background_normal: ''
    background_active: ''
    background_color: 0, 0, 0, 0
    foreground_color: c_text
    cursor_color: c_accent
    hint_text_color: c_muted
    padding: [dp(14), dp(13), dp(14), dp(13)]
    size_hint_y: None
    font_size: sp(14)
    write_tab: False
    canvas.before:
        Color:
            rgba: c_accent if self.focus else c_border
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(12)]
        Color:
            rgba: c_input
        RoundedRectangle:
            pos: self.x + dp(1.2), self.y + dp(1.2)
            size: self.width - dp(2.4), self.height - dp(2.4)
            radius: [dp(11)]

<RSpinOption>:
    background_normal: ''
    background_down: ''
    background_color: 0.13, 0.16, 0.25, 1
    color: c_text
    size_hint_y: None
    height: dp(46)
    font_size: sp(14)
    halign: 'left'
    text_size: self.width - dp(24), None
    padding_x: dp(12)

<RSpin>:
    background_normal: ''
    background_down: ''
    background_color: 0, 0, 0, 0
    color: c_text
    size_hint_y: None
    height: dp(48)
    font_size: sp(14)
    halign: 'left'
    valign: 'middle'
    text_size: self.width - dp(44), self.height
    padding: [dp(14), 0]
    canvas.before:
        Color:
            rgba: c_border
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(12)]
        Color:
            rgba: c_input
        RoundedRectangle:
            pos: self.x + dp(1.2), self.y + dp(1.2)
            size: self.width - dp(2.4), self.height - dp(2.4)
            radius: [dp(11)]
    canvas.after:
        Color:
            rgba: c_muted
        Line:
            points: [self.right - dp(30), self.center_y + dp(3), self.right - dp(24), self.center_y - dp(3), self.right - dp(18), self.center_y + dp(3)]
            width: dp(1.6)

<Toggle>:
    size_hint: None, None
    size: dp(52), dp(30)
    canvas:
        Color:
            rgba: c_accent if self.active else c_off
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(15)]
        Color:
            rgba: 1, 1, 1, 1
        Ellipse:
            pos: self.x + (dp(25) if self.active else dp(3)), self.y + dp(3)
            size: dp(24), dp(24)

<NavBtn>:
    font_size: sp(12)
    bold: True
    color: c_accent if self.active else c_muted
    canvas.before:
        Color:
            rgba: c_accent if self.active else (0, 0, 0, 0)
        Rectangle:
            pos: self.x + dp(18), self.top - dp(3)
            size: self.width - dp(36), dp(3)

<LogLine>:
    markup: True
    size_hint_y: None
    text_size: self.width, None
    height: self.texture_size[1] + dp(3)
    font_size: sp(11)
    halign: 'left'
    valign: 'top'
    color: c_text
"""


# ============================================================
# WIDGET
# ============================================================
class Card(BoxLayout):
    bg = ListProperty(CARD)
    rad = NumericProperty(dp(16))


class WLabel(Label):
    pass


class FLabel(Label):
    pass


class Pill(Label):
    bg = ListProperty(GRAY)
    fg = ListProperty(WHITE)


class Chip(Pill):
    def __init__(self, **kw):
        kw.setdefault("bg", INPUT)
        kw.setdefault("fg", MUTED)
        super().__init__(**kw)


class Avatar(Label):
    bg = ListProperty(GRAY)


class RBtn(ButtonBehavior, Label):
    kind = StringProperty("primary")
    bg = ListProperty(ACCENT)
    bg_down = ListProperty(ACCENT_D)
    fg = ListProperty(WHITE)
    _STYLES = {
        "primary": (ACCENT, ACCENT_D, WHITE),
        "success": (GREEN, hexc("#16a34a"), WHITE),
        "danger": (RED, hexc("#dc2626"), WHITE),
        "ghost": (hexc("#232a40"), BORDER, TEXT),
    }

    def __init__(self, **kw):
        super().__init__(**kw)
        self._apply()

    def on_kind(self, *_):
        self._apply()

    def _apply(self):
        self.bg, self.bg_down, self.fg = self._STYLES.get(self.kind, self._STYLES["primary"])


class RInput(TextInput):
    pass


class RSpinOption(SpinnerOption):
    pass


class RSpin(Spinner):
    """Spinner hiển thị nhãn tiếng Việt, trả về giá trị thật."""
    def __init__(self, options, **kw):
        self.opts = options
        super().__init__(values=[o[0] for o in options], text=options[0][0] if options else "", **kw)
        self.option_cls = RSpinOption

    def value(self):
        for lb, val in self.opts:
            if lb == self.text:
                return val
        return self.text

    def setv(self, v):
        for lb, val in self.opts:
            if val == v:
                self.text = lb
                return
        self.text = str(v) if v not in (None, "") else (self.opts[0][0] if self.opts else "")


class Toggle(Widget):
    active = BooleanProperty(False)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self.active = not self.active
            return True
        return super().on_touch_down(touch)


class NavBtn(ButtonBehavior, Label):
    active = BooleanProperty(False)


class LogLine(Label):
    pass


def vscroll(child):
    sv = ScrollView(do_scroll_x=False, bar_width=dp(3), scroll_type=["bars", "content"])
    sv.add_widget(child)
    return sv


def vbox(**kw):
    b = BoxLayout(orientation="vertical", size_hint_y=None, **kw)
    b.bind(minimum_height=b.setter("height"))
    return b


# ============================================================
# TÙY CHỌN
# ============================================================
_DEF = ("Dùng mặc định", "default")
PRIV_C = [("Công khai (public)", "public"), ("Không công khai (unlisted)", "unlisted"), ("Riêng tư (private)", "private")]
PRIV_E = PRIV_C + [("Giữ nguyên (không đổi)", "keep")]
RES = [("720p", "720p"), ("1080p", "1080p"), ("1440p (2K)", "1440p"), ("2160p (4K)", "2160p"), ("Tự động (variable)", "variable")]
FPS = [("30 fps", "30fps"), ("60 fps", "60fps"), ("Tự động (variable)", "variable")]
CAT = [("Giải trí", "24"), ("Âm nhạc", "10"), ("Trò chơi", "20"), ("Con người & Blog", "22"),
       ("Tin tức & Chính trị", "25"), ("Giáo dục", "27"), ("Khoa học & Công nghệ", "28"),
       ("Thể thao", "17"), ("Phim & Hoạt hình", "1"), ("Hài kịch", "23"), ("Du lịch & Sự kiện", "19"),
       ("Thú cưng & Động vật", "15"), ("Xe cộ", "2"), ("Phong cách sống", "26")]
QUAL = [(x, x) for x in ("uhd", "origin", "best", "hd", "sd", "ld", "worst")]

GROUP_FORM = [
    ("Thông tin chung", [
        ("enabled", "Bật nhóm này", "switch", None, "Tắt = bỏ qua khi bấm “Chạy tất cả”."),
        ("name", "Tên nhóm", "str", None, "Cũng là tên stream key & playlist trên YouTube."),
        ("tiktok_username", "TikTok username", "str", None, "Không cần @ — ví dụ new.world.019 (dán link TikTok cũng được)."),
    ]),
    ("Kênh YouTube", [
        ("token_file", "File token", "token", None, "Nhập file token .json của kênh (chọn từ bộ nhớ máy)."),
    ]),
    ("Tiêu đề & mô tả", [
        ("title_template", "Mẫu tiêu đề", "strcjk", None, "Biến: {date} {time} {name} {user} {hashtag}"),
        ("description", "Mô tả live", "text", None, "Để trống = dùng mô tả mặc định ở tab Cài đặt."),
        ("category_id", "Danh mục video", "combo", [_DEF] + CAT, None),
    ]),
    ("Chất lượng & stream key", [
        ("quality", "Chất lượng luồng TikTok", "combo", [_DEF] + QUAL, "Không có đúng chất lượng thì tự hạ xuống mức gần nhất."),
        ("stream_name", "Tên stream key", "str", None, "Để trống = dùng Tên nhóm."),
        ("stream_resolution", "Độ phân giải key mới", "combo", [_DEF] + RES, "Chỉ áp dụng khi TẠO MỚI stream key."),
        ("stream_framerate", "FPS key mới", "combo", [_DEF] + FPS, None),
    ]),
    ("Quyền riêng tư", [
        ("privacy_on_create", "Khi tạo live", "combo", [_DEF] + PRIV_C, None),
        ("privacy_on_end", "Khi hết live", "combo", [_DEF] + PRIV_E, None),
    ]),
    ("Thumbnail & playlist", [
        ("thumbnail", "Ảnh thumbnail", "thumb", None, "Để trống = tự dùng ảnh trùng tên nhóm trong thư mục thumbs."),
        ("add_to_playlist", "Thêm vào playlist", "switch", None, None),
        ("playlist_id", "Playlist ID", "str", None, "Để trống = tự tìm / tự tạo playlist trùng tên nhóm."),
    ]),
]
GROUP_KEYS = [f[0] for sec in GROUP_FORM for f in sec[1]]
BOOL_KEYS = {"enabled", "add_to_playlist"}
SENTINEL = {"quality", "category_id", "stream_resolution", "stream_framerate", "privacy_on_create", "privacy_on_end"}

SETTINGS_FORM = [
    ("Mặc định cho các nhóm", [
        ("default_privacy_on_create", "Riêng tư khi tạo live", "combo", PRIV_C, None),
        ("default_privacy_on_end", "Riêng tư khi hết live", "combo", PRIV_E, None),
        ("default_quality", "Chất lượng luồng TikTok", "combo", QUAL, None),
        ("default_resolution", "Độ phân giải key mới", "combo", RES, None),
        ("default_framerate", "FPS key mới", "combo", FPS, None),
        ("default_category", "Danh mục video", "combo", CAT, None),
        ("default_description", "Mô tả live mặc định", "textcjk", None, "Biến: {date} {time} {name} {user} {hashtag}"),
        ("date_format", "Định dạng ngày {date}", "str", None, "%d/%m/%Y → 30/11/2026"),
    ]),
    ("Thời gian & vòng lặp", [
        ("poll_interval", "Chu kỳ check TikTok (giây)", "int", None, None),
        ("poll_jitter", "Ngẫu nhiên thêm tối đa (giây)", "int", None, None),
        ("stagger_delay", "Giãn cách khởi động nhóm (giây)", "int", None, "Áp dụng khi bấm “Chạy tất cả”."),
        ("retry_interval", "Giãn cách retry khi rớt (giây)", "int", None, None),
        ("retry_count", "Số lần retry khi rớt", "int", None, "Hết số lần mà TikTok vẫn offline → end broadcast."),
        ("check_timeout", "Timeout mỗi lần check (giây)", "int", None, None),
        ("stall_timeout", "Coi là đứng nếu không có dữ liệu (giây)", "int", None, None),
    ]),
    ("Streaming nâng cao", [
        ("ffmpeg_opts", "Tuỳ chọn ffmpeg", "str", None, "Mặc định: copy video, AAC 128k."),
        ("rtmp_url", "RTMP ingest URL", "str", None, "Stream key tự nối vào cuối."),
        ("max_thumbnail_mb", "Thumbnail tối đa (MB)", "str", None, "Ảnh lớn hơn sẽ bị bỏ qua."),
    ]),
    ("TikTok", [
        ("tiktok_cookie", "Cookie (tuỳ chọn)", "str", None, "Chỉ cần khi TikTok chặn truy cập ẩn danh. Dán chuỗi cookie của trình duyệt."),
        ("tiktok_user_agent", "User-Agent", "str", None, None),
    ]),
    ("Ứng dụng", [
        ("auto_start", "Tự chạy tất cả khi dịch vụ khởi động", "switch", None, None),
    ]),
]
INT_KEYS = {"poll_interval": 1, "poll_jitter": 0, "stagger_delay": 0, "retry_interval": 1,
            "retry_count": 1, "check_timeout": 5, "stall_timeout": 15}


def norm_group(d):
    out = {}
    for k in GROUP_KEYS:
        v = d.get(k)
        if k in BOOL_KEYS:
            out[k] = bool(v) if v is not None else True
        else:
            v = "" if v is None else str(v).strip()
            out[k] = "default" if (v == "" and k in SENTINEL) else v
    return out


def safe_name(name):
    base = os.path.basename(name or "file")
    return re.sub(r"[^\w.\-]+", "_", base, flags=re.U) or "file"


# ============================================================
# FORM
# ============================================================
class FormView:
    def __init__(self, app, box):
        self.app, self.box = app, box
        self.acc, self.widgets, self.token_spin = {}, {}, None

    def section(self, title, fields):
        card = Card(orientation="vertical", padding=dp(16), spacing=dp(8), size_hint_y=None)
        card.bind(minimum_height=card.setter("height"))
        card.add_widget(WLabel(text=title, bold=True, font_size=sp(16)))
        for f in fields:
            self.field(card, *f)
        self.box.add_widget(card)
        return card

    def field(self, card, key, label, kind, opts=None, hint=None):
        if kind == "switch":
            row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(10))
            row.add_widget(FLabel(text=label))
            w = Toggle()
            row.add_widget(w)
            card.add_widget(row)
            get, st = (lambda w=w: bool(w.active)), (lambda x, w=w: setattr(w, "active", bool(x)))
        else:
            card.add_widget(WLabel(text=label, color=MUTED, font_size=sp(12)))
            if kind in ("str", "int", "strcjk"):
                w = RInput(multiline=False, height=dp(48))
                if kind == "int":
                    w.input_filter = "int"
                if kind == "strcjk":
                    w.font_name = FALLBACK_FONT
                card.add_widget(w)
                get, st = (lambda w=w: w.text.strip()), (lambda x, w=w: setattr(w, "text", "" if x is None else str(x)))
            elif kind in ("text", "textcjk"):
                w = RInput(multiline=True, height=dp(110))
                if kind == "textcjk" or key == "description":
                    w.font_name = FALLBACK_FONT
                card.add_widget(w)
                get, st = (lambda w=w: w.text.strip()), (lambda x, w=w: setattr(w, "text", x or ""))
            elif kind == "combo":
                w = RSpin(opts)
                card.add_widget(w)
                get, st = w.value, w.setv
            elif kind == "token":
                w = RSpin([("(chưa chọn)", "")])
                self.token_spin = w
                card.add_widget(w)
                b = RBtn(text="Nhập file token…", kind="ghost", height=dp(42))
                b.bind(on_release=lambda *_: self.import_token())
                card.add_widget(b)
                self.refresh_tokens()
                get = lambda w=w: w.value()  # noqa: E731
                st = self._set_token
            elif kind == "thumb":
                w = RInput(multiline=False, height=dp(48), hint_text="(trống = tự tìm theo tên nhóm)")
                card.add_widget(w)
                row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
                b1 = RBtn(text="Chọn ảnh…", kind="ghost", height=dp(42))
                b1.bind(on_release=lambda *_: self.import_thumb(w))
                b2 = RBtn(text="Xoá", kind="ghost", height=dp(42))
                b2.bind(on_release=lambda *_: setattr(w, "text", ""))
                row.add_widget(b1)
                row.add_widget(b2)
                card.add_widget(row)
                get, st = (lambda w=w: w.text.strip()), (lambda x, w=w: setattr(w, "text", x or ""))
            else:
                raise ValueError(kind)
        if hint:
            card.add_widget(WLabel(text=hint, color=MUTED, font_size=sp(11)))
        self.acc[key], self.widgets[key] = (get, st), w

    # ---- token / thumbnail ----
    def refresh_tokens(self, extra=None):
        if self.token_spin is None:
            return
        names = core.list_tokens()
        if extra and extra not in names:
            names.append(extra)
        self.token_spin.opts = [("(chưa chọn)", "")] + [(n, n) for n in names]
        self.token_spin.values = [o[0] for o in self.token_spin.opts]

    def _set_token(self, name):
        self.refresh_tokens(extra=name or None)
        self.token_spin.setv(name or "")

    def import_token(self):
        def done(res):
            if not res:
                return
            name, data = res
            try:
                j = json.loads(data.decode("utf-8-sig"))
                if not (j.get("refresh_token") or j.get("token")):
                    raise ValueError("thiếu refresh_token")
            except Exception as e:
                self.app.toast(f"File token không hợp lệ: {e}", RED)
                return
            fn = safe_name(name)
            if not fn.lower().endswith(".json"):
                fn += ".json"
            with open(os.path.join(core.TOKENS_DIR, fn), "wb") as f:
                f.write(data)
            self._set_token(fn)
            self.app.toast(f"Đã nhập token {fn}", GREEN)
        droid.pick_file(done)

    def import_thumb(self, target):
        def done(res):
            if not res:
                return
            name, data = res
            fn = safe_name(name)
            with open(os.path.join(core.THUMBS_DIR, fn), "wb") as f:
                f.write(data)
            target.text = fn
            self.app.toast(f"Đã nhập ảnh {fn}", GREEN)
        droid.pick_file(done, "image/*")

    def get_all(self):
        return {k: g() for k, (g, _) in self.acc.items()}

    def set_all(self, d):
        for k, (_, s) in self.acc.items():
            s(d.get(k))


# ============================================================
# MÀN HÌNH
# ============================================================
class GroupCard(Card):
    def __init__(self, app, g, **kw):
        super().__init__(orientation="vertical", padding=dp(14), spacing=dp(8), size_hint_y=None, **kw)
        self.bind(minimum_height=self.setter("height"))
        self.app, self.gid = app, g["id"]
        self._state, self._running = None, None

        top = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(12))
        self.av = Avatar(text=(g["name"][:1] or "?").upper())
        top.add_widget(self.av)
        col = BoxLayout(orientation="vertical")
        n = FLabel(text=g["name"] or "(chưa đặt tên)", bold=True, font_size=sp(16), shorten=True)
        extra = "" if g.get("enabled", True) else "  •  (đã tắt)"
        s = FLabel(text=f"@{g['tiktok_username']}  •  {g.get('token_file') or '—'}{extra}", color=MUTED,
                   font_size=sp(11), shorten=True)
        col.add_widget(n)
        col.add_widget(s)
        top.add_widget(col)
        self.badge = Pill(size_hint_x=None, width=dp(112))
        top.add_widget(self.badge)
        self.add_widget(top)

        self.detail = WLabel(text="", color=MUTED, font_size=sp(12))
        self.add_widget(self.detail)

        row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        self.b_toggle = RBtn(text="Chạy", kind="success", height=dp(42))
        self.b_toggle.bind(on_release=lambda *_: app.toggle_group(self.gid))
        self.b_link = RBtn(text="Mở live", kind="ghost", height=dp(42))
        self.b_link.bind(on_release=lambda *_: app.open_live(self.gid))
        b_edit = RBtn(text="Sửa", kind="ghost", height=dp(42))
        b_edit.bind(on_release=lambda *_: app.open_group(self.gid))
        for b in (self.b_toggle, self.b_link, b_edit):
            row.add_widget(b)
        self.add_widget(row)

    def update_view(self, s, running):
        state = s.get("state", core.STATE_STOPPED) if running or s.get("state") == core.STATE_ERROR else core.STATE_STOPPED
        if state != self._state:
            text, color = STATE_UI[state]
            self.badge.text, self.badge.bg = text, color
            self.av.bg = color
            self._state = state
        detail = s.get("msg", "") if state != core.STATE_STOPPED else ""
        if state == core.STATE_LIVE and s.get("since"):
            el = int(time.time() - s["since"])
            detail = f"Đã phát {el // 3600}:{el % 3600 // 60:02d}:{el % 60:02d}  •  ID {s.get('bid')}\n{s.get('msg', '')}"
        if self.detail.text != detail:
            self.detail.text = detail
        if running != self._running:
            self.b_toggle.text = "Dừng" if running else "Chạy"
            self.b_toggle.kind = "danger" if running else "success"
            self._running = running
        self.b_link.disabled = not (s.get("bid") and running)


class DashScreen(Screen):
    def __init__(self, app, **kw):
        super().__init__(name="dash", **kw)
        self.app, self.cards = app, {}
        root = BoxLayout(orientation="vertical", padding=[dp(16), dp(14), dp(16), dp(8)], spacing=dp(10))
        root.add_widget(Label(text="Bảng điều khiển", bold=True, font_size=sp(24), color=TEXT, halign="left",
                              size_hint_y=None, height=dp(38), text_size=(Window.width - dp(32), None)))
        chips = BoxLayout(size_hint_y=None, height=dp(28), spacing=dp(8))
        self.c_all, self.c_run, self.c_live = Chip(), Chip(), Chip()
        for c in (self.c_all, self.c_run, self.c_live):
            chips.add_widget(c)
        chips.add_widget(Widget())
        root.add_widget(chips)
        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(10))
        b1 = RBtn(text="Chạy tất cả", kind="success")
        b1.bind(on_release=lambda *_: app.start_all())
        b2 = RBtn(text="Dừng tất cả", kind="danger")
        b2.bind(on_release=lambda *_: app.stop_all())
        row.add_widget(b1)
        row.add_widget(b2)
        root.add_widget(row)
        self.svc = Card(size_hint_y=None, height=dp(52), padding=[dp(14), 0, dp(8), 0], spacing=dp(8), rad=dp(12))
        self.svc_lbl = FLabel(text="", font_size=sp(12), color=MUTED)
        self.svc.add_widget(self.svc_lbl)
        self.svc_btn = RBtn(text="Bật dịch vụ", kind="primary", size_hint_x=None, width=dp(120), height=dp(36))
        self.svc_btn.pos_hint = {"center_y": .5}
        self.svc_btn.bind(on_release=lambda *_: app.start_service_now())
        self.svc.add_widget(self.svc_btn)
        root.add_widget(self.svc)
        self.listbox = vbox(spacing=dp(10), padding=[0, 0, 0, dp(10)])
        root.add_widget(vscroll(self.listbox))
        self.add_widget(root)
        self.rebuild()

    def rebuild(self):
        self.listbox.clear_widgets()
        self.cards = {}
        for g in self.app.cfg["groups"]:
            c = GroupCard(self.app, g)
            self.cards[g["id"]] = c
            self.listbox.add_widget(c)
        if not self.cards:
            self.listbox.add_widget(WLabel(text="Chưa có nhóm nào — sang tab “Nhóm” để thêm.", color=MUTED))

    def update_view(self, st, alive):
        groups = (st or {}).get("groups", {})
        n_run = n_live = 0
        for gid, c in self.cards.items():
            s = groups.get(gid, {})
            running = bool(alive and s.get("running"))
            n_run += running
            n_live += running and s.get("state") == core.STATE_LIVE
            c.update_view(s, running)
        self.c_all.text = f"{len(self.app.cfg['groups'])} nhóm"
        self.c_run.text = f"{n_run} theo dõi"
        self.c_live.text = f"{n_live} LIVE"
        self.svc_lbl.text = ("Dịch vụ chạy nền: đang chạy" if alive
                             else "Dịch vụ chạy nền: chưa chạy — nhóm sẽ không hoạt động")
        self.svc_lbl.color = GREEN if alive else AMBER
        self.svc_btn.disabled = bool(alive)


class GroupsScreen(Screen):
    def __init__(self, app, **kw):
        super().__init__(name="groups", **kw)
        self.app = app
        root = BoxLayout(orientation="vertical", padding=[dp(16), dp(14), dp(16), dp(8)], spacing=dp(10))
        root.add_widget(Label(text="Nhóm", bold=True, font_size=sp(24), color=TEXT, halign="left",
                              size_hint_y=None, height=dp(38), text_size=(Window.width - dp(32), None)))
        b = RBtn(text="+  Thêm nhóm", kind="primary")
        b.bind(on_release=lambda *_: app.add_group())
        root.add_widget(b)
        self.box = vbox(spacing=dp(10), padding=[0, 0, 0, dp(10)])
        root.add_widget(vscroll(self.box))
        self.add_widget(root)
        self.rebuild()

    def rebuild(self):
        self.box.clear_widgets()
        for g in self.app.cfg["groups"]:
            row = Card(size_hint_y=None, height=dp(66), padding=[dp(16), dp(8)], spacing=dp(10), rad=dp(14))
            col = BoxLayout(orientation="vertical")
            col.add_widget(FLabel(text=g["name"] or "(chưa đặt tên)", bold=True, font_size=sp(15), shorten=True))
            col.add_widget(FLabel(text=f"@{g['tiktok_username'] or '—'}  •  {g.get('token_file') or 'chưa có token'}",
                                  color=MUTED, font_size=sp(11), shorten=True))
            row.add_widget(col)
            p = Pill(text="Bật" if g.get("enabled", True) else "Tắt", size_hint_x=None, width=dp(56),
                     bg=GREEN if g.get("enabled", True) else GRAY, pos_hint={"center_y": .5})
            row.add_widget(p)
            e = RBtn(text="Sửa", kind="ghost", size_hint_x=None, width=dp(70), height=dp(40))
            e.bind(on_release=lambda *_, i=g["id"]: self.app.open_group(i))
            row.add_widget(e)
            self.box.add_widget(row)


class EditScreen(Screen):
    def __init__(self, app, **kw):
        super().__init__(name="edit", **kw)
        self.app, self.gid = app, None
        root = BoxLayout(orientation="vertical", padding=[dp(16), dp(14), dp(16), dp(8)], spacing=dp(8))
        self.title = Label(text="Chỉnh sửa nhóm", bold=True, font_size=sp(22), color=TEXT, halign="left",
                           size_hint_y=None, height=dp(36), text_size=(Window.width - dp(32), None))
        root.add_widget(self.title)
        self.box = vbox(spacing=dp(12), padding=[0, 0, 0, dp(12)])
        self.form = FormView(app, self.box)
        for title, fields in GROUP_FORM:
            self.form.section(title, fields)
        # kiểm tra nhanh
        card = Card(orientation="vertical", padding=dp(16), spacing=dp(8), size_hint_y=None)
        card.bind(minimum_height=card.setter("height"))
        card.add_widget(WLabel(text="Kiểm tra nhanh", bold=True, font_size=sp(16)))
        self.prev = WLabel(text="", color=ACCENT, font_size=sp(12), font_name=FALLBACK_FONT)
        card.add_widget(self.prev)
        b1 = RBtn(text="Xem trước tiêu đề", kind="ghost", height=dp(42))
        b1.bind(on_release=lambda *_: self.preview())
        b2 = RBtn(text="Kiểm tra token YouTube", kind="ghost", height=dp(42))
        b2.bind(on_release=lambda *_: self.check_token())
        b3 = RBtn(text="Kiểm tra TikTok có đang live", kind="ghost", height=dp(42))
        b3.bind(on_release=lambda *_: self.check_tiktok())
        for b in (b1, b2, b3):
            card.add_widget(b)
        self.res = WLabel(text="", color=MUTED, font_size=sp(12))
        card.add_widget(self.res)
        self.box.add_widget(card)
        root.add_widget(vscroll(self.box))

        bar = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        for text, kind, cb in (("Huỷ", "ghost", self.app.back_to_groups), ("Lưu", "primary", self.save)):
            b = RBtn(text=text, kind=kind)
            b.bind(on_release=lambda *_, cb=cb: cb())
            bar.add_widget(b)
        root.add_widget(bar)
        bar2 = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(8))
        for text, cb in (("Nhân bản", self.dup), ("Xoá nhóm", self.delete)):
            b = RBtn(text=text, kind="ghost", height=dp(40))
            b.bind(on_release=lambda *_, cb=cb: cb())
            bar2.add_widget(b)
        root.add_widget(bar2)
        self.add_widget(root)

    def cur(self):
        return next((g for g in self.app.cfg["groups"] if g["id"] == self.gid), None)

    def open(self, gid):
        self.gid = gid
        g = self.cur()
        self.form.set_all(norm_group(g))
        self.title.text = f"Sửa: {g['name'] or 'nhóm mới'}"
        self.res.text = self.prev.text = ""

    def preview(self):
        d = self.form.get_all()
        S = self.app.cfg["settings"]
        t = core.render_template(d["title_template"], d["name"], core.parse_username(d["tiktok_username"]), S["date_format"])
        self.prev.text = f"{t[:100]}  ({len(t)}/100)"

    def _say(self, text, color=MUTED):
        self.res.text, self.res.color = text, color

    def check_token(self):
        name = self.form.get_all()["token_file"]
        if not name:
            self._say("Chưa chọn file token.", AMBER)
            return
        self._say("Đang kiểm tra token…")

        def work():
            try:
                ch = core.test_token(name)
                Clock.schedule_once(lambda dt: self._say(f"Token hợp lệ — kênh: {ch}", GREEN))
            except Exception as e:
                msg = str(e)[:160]
                Clock.schedule_once(lambda dt: self._say(f"Lỗi token: {msg}", RED))
        threading.Thread(target=work, daemon=True).start()

    def check_tiktok(self):
        user = core.parse_username(self.form.get_all()["tiktok_username"])
        if not user:
            self._say("Chưa nhập username.", AMBER)
            return
        self._say("Đang kiểm tra TikTok…")
        S = copy.deepcopy(self.app.cfg["settings"])

        def work():
            try:
                st = core.tiktok_streams(user, S, use_cache=False)
                if st:
                    qs = ", ".join(k for k in core.QUALITY_ORDER if k in st) or ", ".join(st)
                    Clock.schedule_once(lambda dt: self._say(f"Đang LIVE — có chất lượng: {qs}", RED))
                else:
                    Clock.schedule_once(lambda dt: self._say(
                        "Chưa live (hoặc TikTok chặn truy cập — xem tab Nhật ký / thử dán Cookie).", MUTED))
            except Exception as e:
                msg = str(e)[:140]
                Clock.schedule_once(lambda dt: self._say(f"Lỗi: {msg}", RED))
        threading.Thread(target=work, daemon=True).start()

    def save(self):
        g = self.cur()
        if not g:
            return
        d = norm_group(self.form.get_all())
        d["tiktok_username"] = core.parse_username(d["tiktok_username"])
        errs = []
        if not d["name"]:
            errs.append("Tên nhóm không được trống")
        if not d["tiktok_username"]:
            errs.append("TikTok username không được trống")
        if not d["token_file"]:
            errs.append("Chưa chọn file token")
        for o in self.app.cfg["groups"]:
            if o is g:
                continue
            if d["name"] and o["name"].lower() == d["name"].lower():
                errs.append(f"Tên trùng nhóm “{o['name']}”")
            if d["tiktok_username"] and o["tiktok_username"].lower() == d["tiktok_username"].lower():
                errs.append(f"Username trùng nhóm “{o['name']}”")
        if errs:
            self.app.dialog("Không lưu được", "\n".join(errs), [("Đóng", "ghost", None)])
            return
        g.update(d)
        self.app.persist()
        self.app.back_to_groups()
        self.app.toast("Đã lưu", GREEN)

    def dup(self):
        g = self.cur()
        if not g:
            return
        c = copy.deepcopy(g)
        c["id"], c["name"], c["tiktok_username"] = core.new_id(), g["name"] + " (copy)", ""
        self.app.cfg["groups"].append(c)
        self.app.persist()
        self.app.open_group(c["id"])
        self.app.toast("Đã nhân bản — nhớ đổi TikTok username", AMBER)

    def delete(self):
        g = self.cur()
        if not g:
            return
        if self.app.is_running(g["id"]):
            self.app.dialog("Đang chạy", "Hãy dừng nhóm này trước khi xoá.", [("Đóng", "ghost", None)])
            return

        def do():
            self.app.cfg["groups"].remove(g)
            self.app.persist()
            self.app.back_to_groups()
        self.app.dialog("Xoá nhóm", f"Xoá nhóm “{g['name']}”?\n(Stream key / playlist trên YouTube không bị xoá)",
                        [("Xoá", "danger", do), ("Huỷ", "ghost", None)])


class SettingsScreen(Screen):
    def __init__(self, app, **kw):
        super().__init__(name="settings", **kw)
        self.app = app
        root = BoxLayout(orientation="vertical", padding=[dp(16), dp(14), dp(16), dp(8)], spacing=dp(8))
        root.add_widget(Label(text="Cài đặt", bold=True, font_size=sp(24), color=TEXT, halign="left",
                              size_hint_y=None, height=dp(38), text_size=(Window.width - dp(32), None)))
        self.box = vbox(spacing=dp(12), padding=[0, 0, 0, dp(12)])
        self._run_card()
        self.form = FormView(app, self.box)
        for title, fields in SETTINGS_FORM:
            self.form.section(title, fields)
        root.add_widget(vscroll(self.box))
        b = RBtn(text="Lưu cài đặt", kind="primary")
        b.bind(on_release=lambda *_: self.save())
        root.add_widget(b)
        self.add_widget(root)
        self.load()

    def _run_card(self):
        card = Card(orientation="vertical", padding=dp(16), spacing=dp(8), size_hint_y=None)
        card.bind(minimum_height=card.setter("height"))
        card.add_widget(WLabel(text="Chạy nền & hệ thống", bold=True, font_size=sp(16)))
        self.sys_lbl = WLabel(text="", color=MUTED, font_size=sp(12))
        card.add_widget(self.sys_lbl)
        for text, kind, cb in (
            ("Cho phép chạy nền (bỏ tối ưu pin)", "primary", self.app.ask_battery),
            ("Kiểm tra ffmpeg", "ghost", self.check_ffmpeg),
            ("Khởi động dịch vụ nền", "ghost", self.app.start_service_now),
            ("Tắt dịch vụ nền", "danger", self.app.shutdown_service),
        ):
            b = RBtn(text=text, kind=kind, height=dp(42))
            b.bind(on_release=lambda *_, cb=cb: cb())
            card.add_widget(b)
        card.add_widget(WLabel(
            text="Mẹo: ngoài việc bỏ tối ưu pin, hãy khoá app trong màn hình Recent và tắt “tự động quản lý” "
                 "(Auto-launch / Battery saver) cho NW Auto Live nếu máy có tuỳ chọn này (Xiaomi, Oppo, Samsung…).",
            color=MUTED, font_size=sp(11)))
        self.box.add_widget(card)

    def check_ffmpeg(self):
        self.sys_lbl.text, self.sys_lbl.color = "Đang kiểm tra ffmpeg…", MUTED

        def work():
            try:
                v = core.ffmpeg_version()
                Clock.schedule_once(lambda dt: self._set(f"ffmpeg OK: {v[:70]}", GREEN))
            except Exception as e:
                msg = str(e)[:200]
                Clock.schedule_once(lambda dt: self._set(f"Lỗi ffmpeg: {msg}", RED))
        threading.Thread(target=work, daemon=True).start()

    def _set(self, text, color):
        self.sys_lbl.text, self.sys_lbl.color = text, color

    def refresh_sys(self):
        ok = droid.is_ignoring_battery()
        self.sys_lbl.text = ("Pin: đã cho phép chạy nền." if ok else
                             "Pin: CHƯA bỏ tối ưu — Android có thể tắt app khi khoá màn hình.")
        self.sys_lbl.color = GREEN if ok else AMBER

    def load(self):
        self.form.set_all(self.app.cfg["settings"])

    def save(self):
        d = self.form.get_all()
        for k, mn in INT_KEYS.items():
            try:
                v = int(str(d[k]).strip())
                if v < mn:
                    raise ValueError
                d[k] = v
            except Exception:
                self.app.dialog("Giá trị không hợp lệ", f"“{k}” phải là số nguyên ≥ {mn}.", [("Đóng", "ghost", None)])
                return
        try:
            d["max_thumbnail_mb"] = float(str(d["max_thumbnail_mb"]).replace(",", "."))
        except Exception:
            self.app.dialog("Giá trị không hợp lệ", "Thumbnail tối đa phải là số.", [("Đóng", "ghost", None)])
            return
        for k in ("rtmp_url", "date_format", "ffmpeg_opts"):
            if not d[k]:
                self.app.dialog("Thiếu giá trị", f"Mục “{k}” không được để trống.", [("Đóng", "ghost", None)])
                return
        self.app.cfg["settings"].update(d)
        self.app.persist()
        self.app.toast("Đã lưu cài đặt", GREEN)


class LogScreen(Screen):
    MAX = 600

    def __init__(self, app, **kw):
        super().__init__(name="log", **kw)
        self.app, self.entries, self.off = app, [], 0
        root = BoxLayout(orientation="vertical", padding=[dp(16), dp(14), dp(16), dp(8)], spacing=dp(8))
        root.add_widget(Label(text="Nhật ký", bold=True, font_size=sp(24), color=TEXT, halign="left",
                              size_hint_y=None, height=dp(38), text_size=(Window.width - dp(32), None)))
        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        self.filter = RSpin([("Tất cả", "")])
        self.filter.bind(text=lambda *_: self.render())
        row.add_widget(self.filter)
        b = RBtn(text="Xoá", kind="ghost", size_hint_x=None, width=dp(80))
        b.bind(on_release=lambda *_: self.clear())
        row.add_widget(b)
        root.add_widget(row)
        self.rv = RecycleView(scroll_type=["bars", "content"], bar_width=dp(3))
        self.rv.viewclass = "LogLine"
        lay = RecycleBoxLayout(default_size=(None, None), default_size_hint=(1, None), size_hint_y=None,
                               orientation="vertical", spacing=dp(2))
        lay.bind(minimum_height=lay.setter("height"))
        self.rv.add_widget(lay)
        root.add_widget(self.rv)
        self.add_widget(root)
        try:
            size = os.path.getsize(core.LOG_FILE)
            self.off = max(0, size - 60000)
        except Exception:
            self.off = 0
        self.refresh_filter()

    def refresh_filter(self):
        cur = self.filter.text
        names = ["Tất cả"] + [g["name"] for g in self.app.cfg["groups"]] + ["dịch vụ"]
        self.filter.opts = [(n, n) for n in names]
        self.filter.values = names
        if cur not in names:
            self.filter.text = "Tất cả"

    def poll(self):
        try:
            size = os.path.getsize(core.LOG_FILE)
        except Exception:
            return
        if size < self.off:
            self.off = 0
        if size == self.off:
            return
        with open(core.LOG_FILE, "rb") as f:
            f.seek(self.off)
            raw = f.read()
        end = raw.rfind(b"\n")
        if end < 0:
            return
        chunk, self.off = raw[:end + 1], self.off + end + 1
        new = 0
        for line in chunk.splitlines():
            try:
                self.entries.append(json.loads(line.decode("utf-8", "replace")))
                new += 1
            except Exception:
                continue
        if len(self.entries) > self.MAX * 2:
            del self.entries[:-self.MAX]
        if new:
            self.render()

    def _fmt(self, e):
        c = LEVEL_HEX.get(e.get("l"), LEVEL_HEX["info"])
        return (f"[color=8a93ad]{e.get('t', '')}[/color] [color=7c6cff]{escape_markup(str(e.get('g', '')))}[/color]\n"
                f"[color={c[1:]}]{escape_markup(str(e.get('m', '')))}[/color]")

    def render(self):
        f = self.filter.text
        rows = [e for e in self.entries if f in ("Tất cả", "") or e.get("g") == f][-self.MAX:]
        self.rv.data = [{"text": self._fmt(e)} for e in rows]
        self.rv.scroll_y = 0

    def clear(self):
        self.entries.clear()
        self.rv.data = []


# ============================================================
# ỨNG DỤNG
# ============================================================
class NWApp(App):
    title = "NW Auto Live"

    def build(self):
        Builder.load_string(KV)
        Window.clearcolor = BG
        if platform == "android":
            Window.softinput_mode = "below_target"
        self.cfg = core.load_config()
        self.alive, self.status = False, None

        self.float = FloatLayout()
        main = BoxLayout(orientation="vertical", size_hint=(1, 1))
        self.sm = ScreenManager(transition=NoTransition())
        self.dash, self.groups = DashScreen(self), GroupsScreen(self)
        self.edit, self.settings = EditScreen(self), SettingsScreen(self)
        self.logs = LogScreen(self)
        for s in (self.dash, self.groups, self.edit, self.settings, self.logs):
            self.sm.add_widget(s)
        main.add_widget(self.sm)

        nav = Card(size_hint_y=None, height=dp(58), rad=0, bg=hexc("#10131c"))
        self.nav = {}
        for key, text in (("dash", "ĐIỀU KHIỂN"), ("groups", "NHÓM"), ("settings", "CÀI ĐẶT"), ("log", "NHẬT KÝ")):
            b = NavBtn(text=text)
            b.bind(on_release=lambda *_, k=key: self.go(k))
            nav.add_widget(b)
            self.nav[key] = b
        main.add_widget(nav)
        self.float.add_widget(main)

        self._toast = Pill(text="", size_hint=(None, None), height=dp(38), opacity=0,
                           pos_hint={"center_x": .5, "y": .1}, bg=hexc("#232a40"))
        self._toast.bind(texture_size=lambda w, ts: setattr(w, "width", ts[0] + dp(36)))
        self.float.add_widget(self._toast)

        Window.bind(on_keyboard=self.on_key)
        self.go("dash")
        return self.float

    def on_start(self):
        Clock.schedule_interval(self.tick, 1)
        Clock.schedule_once(lambda dt: self.ensure_service(), 0.5)
        self.settings.refresh_sys()

    def on_resume(self):
        self.settings.refresh_sys()

    # ---- điều hướng ----
    def go(self, key):
        self.sm.current = key
        for k, b in self.nav.items():
            b.active = (k == key)
        if key == "settings":
            self.settings.refresh_sys()

    def open_group(self, gid):
        self.edit.open(gid)
        self.sm.current = "edit"
        for b in self.nav.values():
            b.active = False
        self.nav["groups"].active = True

    def back_to_groups(self):
        self.go("groups")

    def on_key(self, window, key, *args):
        if key == 27 and self.sm.current == "edit":
            self.back_to_groups()
            return True
        return False

    # ---- tiện ích UI ----
    def toast(self, text, color=TEXT):
        self._toast.text = text
        self._toast.fg = color
        self._toast.opacity = 1
        Clock.unschedule(self._hide_toast)
        Clock.schedule_once(self._hide_toast, 3.2)

    def _hide_toast(self, dt):
        self._toast.opacity = 0

    def dialog(self, title, text, buttons):
        mv = ModalView(size_hint=(.9, None), height=dp(260), auto_dismiss=False,
                       background="", background_color=(0, 0, 0, .65))
        card = Card(orientation="vertical", padding=dp(18), spacing=dp(10), size_hint=(1, None))
        card.bind(minimum_height=card.setter("height"))
        card.bind(height=lambda w, h: setattr(mv, "height", h))
        card.add_widget(WLabel(text=title, bold=True, font_size=sp(18)))
        card.add_widget(WLabel(text=text, color=MUTED, font_size=sp(13)))
        for label, kind, cb in buttons:
            b = RBtn(text=label, kind=kind)

            def pressed(*_, cb=cb):
                mv.dismiss()
                if cb:
                    Clock.schedule_once(lambda dt: cb(), 0.05)
            b.bind(on_release=pressed)
            card.add_widget(b)
        mv.add_widget(card)
        mv.open()

    # ---- dữ liệu ----
    def persist(self):
        core.save_config(self.cfg)
        core.send_cmd("reload")
        self.dash.rebuild()
        self.groups.rebuild()
        self.logs.refresh_filter()

    def is_running(self, gid):
        return bool(self.alive and ((self.status or {}).get("groups", {}).get(gid, {}).get("running")))

    def add_group(self):
        groups = self.cfg["groups"]
        base = groups[-1] if groups else {}
        g = core.make_group(name=f"NEW GROUP {len(groups) + 1}", token_file=base.get("token_file", ""), quality="default")
        groups.append(g)
        self.persist()
        self.open_group(g["id"])
        self.toast("Đã thêm nhóm — điền TikTok username rồi Lưu", AMBER)

    # ---- dịch vụ nền ----
    def ensure_service(self):
        st = core.read_status()
        if not core.service_alive(st):
            try:
                droid.start_service()
            except Exception as e:
                self.toast(f"Không bật được dịch vụ: {e}", RED)

    def start_service_now(self):
        self.ensure_service()
        self.toast("Đang bật dịch vụ nền…", AMBER)

    def shutdown_service(self):
        def do():
            core.send_cmd("shutdown", kill=True)
            Clock.schedule_once(lambda dt: droid.stop_service(), 4)
            self.toast("Đã gửi lệnh tắt dịch vụ", AMBER)
        self.dialog("Tắt dịch vụ nền", "Dừng toàn bộ nhóm và tắt luôn tiến trình nền?",
                    [("Tắt dịch vụ", "danger", do), ("Huỷ", "ghost", None)])

    def ask_battery(self):
        if droid.is_ignoring_battery():
            self.toast("Đã cho phép chạy nền rồi", GREEN)
        else:
            droid.request_ignore_battery()

    # ---- điều khiển nhóm ----
    def _need_service(self):
        if not core.service_alive():
            droid.start_service()
            self.toast("Đang bật dịch vụ nền — lệnh sẽ chạy ngay khi sẵn sàng", AMBER)

    def start_all(self):
        self._need_service()
        core.send_cmd("start_all")

    def _any_live(self, gids):
        gs = (self.status or {}).get("groups", {})
        return any(gs.get(g, {}).get("state") == core.STATE_LIVE and self.is_running(g) for g in gids)

    def _stop_dialog(self, gids, title, do_stop):
        if not self._any_live(gids):
            do_stop(False)
            return
        self.dialog(title, "Đang có nhóm LIVE.\n\nTắt luôn stream: broadcast giữ nguyên, lần sau chạy lại sẽ tự nối tiếp.",
                    [("Tắt luôn stream", "danger", lambda: do_stop(True)),
                     ("Chỉ dừng giám sát", "ghost", lambda: do_stop(False)),
                     ("Huỷ", "ghost", None)])

    def stop_all(self):
        gids = [g["id"] for g in self.cfg["groups"] if self.is_running(g["id"])]
        if gids:
            self._stop_dialog(gids, "Dừng tất cả", lambda kill: core.send_cmd("stop_all", kill=kill))

    def toggle_group(self, gid):
        if self.is_running(gid):
            self._stop_dialog([gid], "Dừng nhóm", lambda kill: core.send_cmd("stop", gid=gid, kill=kill))
        else:
            self._need_service()
            core.send_cmd("start", gid=gid)

    def open_live(self, gid):
        bid = (self.status or {}).get("groups", {}).get(gid, {}).get("bid")
        if bid:
            droid.open_url(f"https://www.youtube.com/watch?v={bid}")

    # ---- vòng cập nhật ----
    def tick(self, dt):
        try:
            self.status = core.read_status()
            self.alive = core.service_alive(self.status)
            self.dash.update_view(self.status, self.alive)
            self.logs.poll()
        except Exception:
            pass


if __name__ == "__main__":
    NWApp().run()

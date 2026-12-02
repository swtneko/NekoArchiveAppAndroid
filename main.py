# -*- coding: utf-8 -*-
"""
main.py — điểm vào của app (buildozer luôn chạy file này trước).

Toàn bộ phần khởi động được bọc trong try/except: nếu có lỗi (kể cả thiếu
module, lỗi import, lỗi dựng giao diện) thì app KHÔNG tự tắt về màn hình
chính nữa, mà hiện nguyên traceback lên màn hình và copy sẵn vào clipboard
để gửi lại. Traceback cũng được ghi vào crash.log và in ra logcat.
"""

import os
import sys
import time
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)


def _home():
    base = os.environ.get("NWLIVE_HOME")
    if not base:
        private = os.environ.get("ANDROID_PRIVATE")
        base = os.path.join(private, "nwlive") if private else os.path.expanduser("~/.nwautolive")
    return base


def _save(tb):
    """In traceback ra logcat và ghi vào crash.log (cạnh config.json)."""
    try:
        print(tb, flush=True)
    except Exception:
        pass
    try:
        d = _home()
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "crash.log"), "a", encoding="utf-8") as f:
            f.write("\n===== %s =====\n%s" % (time.strftime("%Y-%m-%d %H:%M:%S"), tb))
    except Exception:
        pass


def _show(tb):
    """Hiện traceback trên một màn hình tối giản."""
    try:
        from kivy.app import App
        from kivy.core.clipboard import Clipboard
        from kivy.core.window import Window
        from kivy.metrics import dp, sp
        from kivy.uix.boxlayout import BoxLayout
        from kivy.uix.button import Button
        from kivy.uix.label import Label
        from kivy.uix.scrollview import ScrollView

        try:
            Clipboard.copy(tb)
        except Exception:
            pass

        class CrashApp(App):
            title = "NW Auto Live — lỗi khởi động"

            def build(self):
                Window.clearcolor = (0.047, 0.059, 0.086, 1)
                root = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
                root.add_widget(Label(
                    text="App không khởi động được.\n"
                         "Chụp màn hình này gửi lại (lỗi đã được copy sẵn vào clipboard).",
                    size_hint_y=None, height=dp(76), font_size=sp(14),
                    color=(1, 0.85, 0.4, 1)))
                sv = ScrollView(do_scroll_x=False)
                lbl = Label(text=tb, size_hint_y=None, halign="left", valign="top",
                            font_size=sp(10), color=(1, 1, 1, 1))
                lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
                lbl.bind(texture_size=lambda w, v: setattr(w, "height", v[1]))
                sv.add_widget(lbl)
                root.add_widget(sv)
                b = Button(text="Copy lỗi", size_hint_y=None, height=dp(46))
                b.bind(on_release=lambda *_: Clipboard.copy(tb))
                root.add_widget(b)
                return root

        CrashApp().run()
    except Exception:
        traceback.print_exc()


def run():
    try:
        import ui
        ui.NWApp().run()
    except BaseException:
        tb = traceback.format_exc()
        _save(tb)
        _show(tb)


if __name__ == "__main__":
    run()

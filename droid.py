# -*- coding: utf-8 -*-
"""droid.py — các lệnh Android (pyjnius). Trên PC các hàm này trả về giá trị rỗng/giả."""
import os

from kivy.clock import Clock
from kivy.utils import platform

IS_ANDROID = platform == "android"
_PICK_CODE = 4711


def _activity():
    from jnius import autoclass
    return autoclass("org.kivy.android.PythonActivity").mActivity


def _service_cls():
    from jnius import autoclass
    act = _activity()
    return autoclass(act.getPackageName() + ".ServiceNgsvc"), act


def start_service():
    """Bật foreground service (kèm thông báo cố định)."""
    if not IS_ANDROID:
        return False
    cls, act = _service_cls()
    try:
        cls.start(act, "icon", "NW Auto Live", "Đang chạy nền — theo dõi TikTok", "")
    except Exception:
        cls.start(act, "")
    return True


def stop_service():
    if not IS_ANDROID:
        return
    try:
        cls, act = _service_cls()
        cls.stop(act)
    except Exception:
        pass


def is_ignoring_battery():
    if not IS_ANDROID:
        return True
    try:
        from jnius import autoclass
        act = _activity()
        pm = act.getSystemService(autoclass("android.content.Context").POWER_SERVICE)
        return bool(pm.isIgnoringBatteryOptimizations(act.getPackageName()))
    except Exception:
        return False


def request_ignore_battery():
    if not IS_ANDROID:
        return
    from jnius import autoclass
    Intent, Settings, Uri = (autoclass("android.content.Intent"), autoclass("android.provider.Settings"),
                             autoclass("android.net.Uri"))
    act = _activity()
    try:
        i = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS)
        i.setData(Uri.parse("package:" + act.getPackageName()))
        act.startActivity(i)
    except Exception:
        act.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))


def open_url(url):
    try:
        if IS_ANDROID:
            from jnius import autoclass
            Intent, Uri = autoclass("android.content.Intent"), autoclass("android.net.Uri")
            _activity().startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        else:
            import webbrowser
            webbrowser.open(url)
    except Exception:
        pass


def pick_file(on_done, mime="*/*"):
    """Mở bộ chọn file của Android. on_done((tên_file, bytes)) hoặc on_done(None), chạy trên luồng Kivy."""
    if not IS_ANDROID:
        on_done(None)
        return
    from android import activity
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
    intent.addCategory(Intent.CATEGORY_OPENABLE)
    intent.setType(mime)

    def handler(request, result, data):
        if request != _PICK_CODE:
            return
        activity.unbind(on_activity_result=handler)
        out = None
        try:
            if result == -1 and data is not None:
                uri = data.getData()
                resolver = _activity().getContentResolver()
                name = "file"
                cur = resolver.query(uri, None, None, None, None)
                if cur is not None:
                    try:
                        if cur.moveToFirst():
                            idx = cur.getColumnIndex("_display_name")
                            if idx >= 0:
                                name = cur.getString(idx) or name
                    finally:
                        cur.close()
                pfd = resolver.openFileDescriptor(uri, "r")
                fd = pfd.detachFd()
                with os.fdopen(fd, "rb") as f:
                    out = (name, f.read())
        except Exception:
            out = None
        Clock.schedule_once(lambda dt: on_done(out), 0)

    activity.bind(on_activity_result=handler)
    _activity().startActivityForResult(intent, _PICK_CODE)

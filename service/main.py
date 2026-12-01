# -*- coding: utf-8 -*-
"""Entry của foreground service: giữ wake lock rồi chạy engine."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ngcore as core  # noqa: E402


def _hold_locks():
    try:
        from jnius import autoclass
        ctx = autoclass("org.kivy.android.PythonService").mService
        Context = autoclass("android.content.Context")
        pm = ctx.getSystemService(Context.POWER_SERVICE)
        wl = pm.newWakeLock(1, "nwautolive:cpu")          # PARTIAL_WAKE_LOCK
        wl.setReferenceCounted(False)
        wl.acquire()
        wm = ctx.getApplicationContext().getSystemService(Context.WIFI_SERVICE)
        wf = wm.createWifiLock(3, "nwautolive:wifi")      # FULL_HIGH_PERF
        wf.setReferenceCounted(False)
        wf.acquire()
        core.log("dịch vụ", "Đã giữ WakeLock + WifiLock")
        return wl, wf
    except Exception as e:
        core.log("dịch vụ", f"Cảnh báo: không giữ được WakeLock: {e}", "warn")
        return None, None


if __name__ == "__main__":
    locks = _hold_locks()
    try:
        core.service_main()
    finally:
        for lk in locks:
            try:
                if lk is not None:
                    lk.release()
            except Exception:
                pass

[app]
title = NW Auto Live
package.name = nwautolive
package.domain = org.nwlive
source.dir = .
source.include_exts = py,png,kv,json,bin
source.exclude_dirs = .github,scripts,tests,.buildozer
version = 1.0.0

# Ghim python-for-android: buildozer 1.5.0 mặc định kéo p4a "master" (luôn đổi) nên
# build có thể hỏng bất cứ lúc nào. v2024.01.21 là bản release mới nhất vẫn đi với
# NDK 25b + target API 28 như cấu hình bên dưới.
p4a.branch = v2024.01.21

# pure-python deps (không dùng google-api-python-client: gọi REST trực tiếp bằng requests)
requirements = python3,openssl,kivy==2.3.0,pyjnius,android,requests==2.31.0,urllib3==1.26.18,idna,charset-normalizer,certifi

orientation = portrait
fullscreen = 0
icon.filename = %(source.dir)s/icon.png
presplash.filename = %(source.dir)s/icon.png
presplash.color = #0c0f16

# Dịch vụ chạy nền: foreground + sticky (Android tự bật lại nếu bị kill)
services = ngsvc:service/main.py:foreground:sticky

android.permissions = INTERNET,ACCESS_NETWORK_STATE,ACCESS_WIFI_STATE,WAKE_LOCK,FOREGROUND_SERVICE,REQUEST_IGNORE_BATTERY_OPTIMIZATIONS

# targetSdk 28: bắt buộc để app được phép chạy file ffmpeg đã giải nén trong thư mục dữ liệu
# (Android 10+ chặn exec với targetSdk >= 29 — Termux cũng dùng cách này). Chỉ dùng để cài thủ công (APK), không lên Play Store.
android.api = 28
android.minapi = 26
android.ndk = 25b
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = False
android.logcat_filters = *:S python:D

[buildozer]
log_level = 2
warn_on_root = 1

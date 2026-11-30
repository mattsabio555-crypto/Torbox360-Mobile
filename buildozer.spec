[app]
title = Torbox360 Mobile
package.name = torbox360mobile
package.domain = com.tutormer
source.dir = .
source.include_exts = py,png,jpg,jpeg,webp,bmp,kv,atlas,json,mp3,ogg,wav,ttf,txt,md
version = 1.0

requirements = python3==3.10.12,hostpython3==3.10.12,pygame,pyjnius

orientation = landscape
fullscreen = 1

android.permissions = INTERNET,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,QUERY_ALL_PACKAGES,REQUEST_INSTALL_PACKAGES,MANAGE_EXTERNAL_STORAGE
android.archs = arm64-v8a
android.allow_backup = True

android.api = 33
android.minapi = 24
android.ndk = 25b
android.ndk_api = 24
android.accept_sdk_license = True

p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 1

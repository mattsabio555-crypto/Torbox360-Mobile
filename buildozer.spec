[app]
title = Torbox360 Mobile
package.name = torbox360mobile
package.domain = com.tutormer
source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,mp3,ogg,wav,ttf,txt,md
version = 1.0
requirements = python3,pygame
orientation = landscape
fullscreen = 1
android.permissions = INTERNET,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE
android.archs = arm64-v8a
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1

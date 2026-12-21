[app]

title = Nornix
package.name = nornix
package.domain = se.cavemanix
source.dir = .
source.include_exts = py,kv,png,jpg,jpeg,json
version = 0.1.0
requirements = python3,kivy==2.3.2,requests,pyjnius
orientation = portrait
fullscreen = 0

android.permissions = INTERNET
android.api = 36
android.minapi = 24
android.ndk = 28c
android.archs = arm64-v8a,armeabi-v7a
android.accept_sdk_license = True

[buildozer]

log_level = 2
warn_on_root = 1

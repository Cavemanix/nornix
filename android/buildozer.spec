[app]

title = Nornix
package.name = nornix
package.domain = se.cavemanix
source.dir = .
source.include_exts = py,kv,png,jpg,jpeg,json
version = 0.4.3
requirements = python3,kivy==2.3.2,requests,beautifulsoup4,pyjnius
orientation = portrait
fullscreen = 0

android.permissions = INTERNET, WRITE_EXTERNAL_STORAGE
android.api = 36
android.minapi = 24
android.ndk = 28c
android.archs = arm64-v8a,armeabi-v7a
android.accept_sdk_license = True

# Use the upstream p4a implementation that installs Android-specific PyPI wheels.
p4a.branch = develop
p4a.commit = 9205f9f4ba8596f55dd2842750b42f3b5729ca2f

[buildozer]

log_level = 2
warn_on_root = 1

# Nornix for Android — prototype

**Status: experimental proof of concept. Not a replacement for the Windows desktop app.**

This folder contains a separate Android UI built with Kivy. The desktop application uses Tkinter/CustomTkinter, so its existing interface cannot simply be packaged for Android. The Android app is intentionally isolated from the desktop files.

## Current prototype

- Search recent Swedish vacancies through Arbetsförmedlingen's public JobTech JobSearch API.
- Display the title, employer, municipality, publication date and a short description.
- Open the original vacancy in the device browser.
- Save and remove vacancies locally on the Android device.
- No Nornix backend, login or account is used.

The search term is sent directly to the public JobTech API. Saved vacancies are stored in the app's private local data directory.

## Build locally

Buildozer's Android toolchain runs on Linux or macOS. On Windows, use WSL with a supported Linux distribution.

From this directory:

1. Install the system packages required by Buildozer and the Android SDK/NDK.
2. Install Buildozer in a Python virtual environment.
3. Run `buildozer android debug`.

The debug APK is written to `bin/`. See the [Kivy Android packaging guide](https://kivy.org/doc/stable/guide/packaging-android.html) and [Buildozer documentation](https://buildozer.readthedocs.io/en/stable/) for toolchain setup.

## GitHub Actions

The Android prototype workflow runs unit tests and attempts to build a debug APK. When successful, the APK is uploaded as a workflow artifact for device testing. It does not create a release or publish anything to Google Play.

## Current limitations

This is a first vertical slice, not feature parity with Nornix Desktop 1.5. The prototype currently has one search source and a basic saved-jobs list. Location filters, custom career pages, the other job boards, application tracking, search profiles, the market radar, data import/export and desktop settings are not implemented yet.

The next development step is to separate the desktop app's source and matching logic into platform-neutral modules, then reuse those modules in the Android app where their dependencies are supported. The Android UI will remain its own mobile-first interface.

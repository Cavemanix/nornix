# Nornix for Android

**Status: in development.** The Android app is being expanded toward feature parity with Nornix Desktop 1.5, using a separate mobile-first interface.

The Windows desktop app uses Tkinter/CustomTkinter and cannot be packaged directly for Android. The Android app is a separate Kivy application. Development is isolated under this directory and the Android build workflow; the desktop app and published website are not part of the Android build.

## Current working features

- Search recent Swedish vacancies through Arbetsförmedlingen's public JobTech JobSearch API.
- Display the title, employer, municipality, publication date and a short description.
- Open the original vacancy in the device browser.
- Save and remove vacancies locally on the Android device.
- Store data in the app's private local data directory.
- No Nornix backend, login or account is used.

## Feature parity

See [PARITY_ROADMAP.md](PARITY_ROADMAP.md) for the full implementation plan and current status. The roadmap covers the desktop search workspace, all source groups, search profiles, filtering and sorting, matching, tracking, Market Radar, CV tools, settings and data portability.

The Android app will use mobile navigation and native Android interactions rather than copying the desktop window layout or keyboard shortcuts.

## Build locally

Buildozer's Android toolchain runs on Linux or macOS. On Windows, use WSL with a supported Linux distribution.

From this directory:

1. Install the system packages required by Buildozer and the Android SDK/NDK.
2. Install Buildozer in a Python virtual environment.
3. Run `buildozer android debug`.

The debug APK is written to `bin/`. See the [Kivy Android packaging guide](https://kivy.org/doc/stable/guide/packaging-android.html) and [Buildozer documentation](https://buildozer.readthedocs.io/en/stable/) for toolchain setup.

## GitHub Actions

The Android workflow runs unit tests and attempts to build a debug APK. When successful, the APK is uploaded as a workflow artifact for device testing. It does not create a release or publish anything to Google Play.

## Data compatibility

Mobile job and application records are being aligned with the desktop JSON format. This is groundwork for a future import/export feature; direct transfer between desktop and Android is not yet available.

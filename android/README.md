# Nornix for Android

**Status: active development — Android 0.5.0.** This is a separate, mobile-first Kivy application targeting functional parity with Nornix Desktop 1.5. It does not import the desktop Tkinter UI.

The Android project is isolated under `android/` and the Android build workflow. It does not change the desktop application or the published website. There is no Nornix-hosted backend, account, or server.

## Current Android workspace

- Multi-title job searches with a configurable publication window.
- Search profiles for saving and restoring a complete search setup.
- Source selection, concurrent retrieval, progress, cancellation, caching, source warnings, and cross-source de-duplication.
- County and municipality selection using the same 21 counties and 290 municipalities as desktop Nornix.
- Strict title matching, undated-ad option, and optional remote-job inclusion.
- Results filtering and sorting by date, match score, employer, title, followed employers, and application deadline.
- Desktop-style advanced result filters: new ads, public employers, application deadlines, employment type, full-time/part-time, match thresholds, remote/hybrid, source and text filtering; filter choices are saved in search profiles.
- Vacancy details, descriptions, deadlines, employment details, source attribution, and application links when supplied by the source.
- Save and hide vacancies, restore hidden ads, follow employers, and mark new ads.
- Local application tracker with status history and notes.
- Personal keyword matching, exclusion terms, and followed-employer list.
- Market Radar summary of the latest search.
- Local CV keyword comparison: the user pastes text into the app; the analysis is performed locally and the pasted text is not saved.
- Employer career pages and ATS feeds, where a public supported feed is available.
- Private on-device storage for settings, profiles, saved ads, tracker entries, and seen/hidden state.

## Job sources and limitations

The app keeps the same 16 source groups as desktop Nornix. Current adapters include JobTech JobSearch, JobAd Links, Offentligajobb.se, Ledigajobb, public career-page listings for Randstad, Academic Work, StudentConsulting, Lernia and Manpower, and public remote-job feeds.

The "Egna sidor" adapter supports several common public applicant-tracking feeds, including Lever, Greenhouse, Ashby, Workable, SmartRecruiters, Recruitee, Personio, Teamtailor, Varbi, Visma Recruit, Jobylon, Pinpoint and Recright. Support depends on the employer's public feed and URL format. Ordinary HTML career pages only work when job data is present in public HTML, JSON-LD, RSS or a supported feed; JavaScript-only pages and protected content may not be readable.

Jooble requires the user's own API key. Jobbsafari, LinkedIn and Indeed are not automatically scraped by the Android app: their terms or anti-bot restrictions make unattended retrieval unsuitable. Their source groups may still appear in the source list with a status notice.

Remote-job feeds are filtered for broadly Sweden/Europe/worldwide eligibility, but location wording varies by provider. Always check the original posting before applying. Source metadata and application links are retained where supplied; remote-feed providers may have additional attribution requirements.

## Crash reports

Unhandled Python exceptions are exported as a timestamped text file to
`Downloads/Nornix/` on Android 10 and later. The report includes the app
version, Android device/version details, startup stages and traceback, but
does not include saved jobs, CV text or search data. The app also keeps a
private fatal-signal trace and startup breadcrumbs; when the next launch
reaches the Python entry point, it attempts to export evidence from an
unclean previous session. A native crash before Python starts cannot be
captured by this in-app reporter.

## Build and test

The Android GitHub Actions workflow runs the unit tests, checks Python syntax, verifies the pinned python-for-android toolchain and builds a debug APK. The APK is uploaded as a workflow artifact; it is not published to Google Play.

For local builds, use Linux or macOS (or WSL on Windows) with the Buildozer and Android SDK/NDK prerequisites. From this directory run:

```bash
buildozer android debug
```

The debug APK is written to `bin/`.

## Data compatibility and remaining work

The mobile job, profile, settings and application-tracker records preserve desktop-style field names where practical. The current Android app still stores its data in its own private application directory; a tested desktop-to-Android backup/restore flow is not yet included.

See [PARITY_ROADMAP.md](PARITY_ROADMAP.md) for what remains, including backup/restore, CSV/calendar export, CV file import, commute estimates, full bilingual/localized UI and further source verification.

# Android feature-parity roadmap

The Android app will aim for functional parity with the current desktop app (Nornix 1.5), while using a mobile-first layout. It will not try to reproduce desktop window geometry or keyboard shortcuts.

## Baseline

- [x] A separate Kivy application and Android build workflow.
- [x] A debug APK can be built and installed.
- [x] JobTech search, vacancy previews, external ad links and local saved jobs.
- [x] Keep Android work isolated from the desktop app and website.

## Milestone 1 — shared data foundations

- [x] Adopt desktop-compatible job record fields.
- [x] Define desktop-compatible application-tracker records.
- [x] Add a desktop-compatible settings schema and source defaults.
- [x] Use atomic local JSON writes.
- [ ] Add import/export compatibility tests against representative desktop data files.

## Milestone 2 — Search workspace

- [ ] Search profiles and multiple job titles.
- [ ] All 16 desktop source groups, with source warnings and source status.
- [ ] Select all Swedish counties and municipalities.
- [ ] Time window, strict title matching and undated-ad options.
- [ ] Search progress, cancellation, caching, deduplication and cooldowns.

## Milestone 3 — Results and vacancy details

- [ ] Desktop-equivalent filtering and sorting.
- [ ] Match scores, exclusion terms, followed employers and new-ad markers.
- [ ] Rich vacancy details, application links, source attribution and deadlines.
- [ ] Hide/restore ads and maintain seen-ad history.
- [ ] Application-tracker actions from result cards and vacancy details.

## Milestone 4 — Tools

- [ ] Personal matching and followed employers.
- [ ] Application tracker, reminders and notes.
- [ ] CV import and keyword suggestions.
- [ ] Market Radar.
- [ ] CSV and calendar export.
- [ ] Home location, distance and optional public-transport estimates.

## Milestone 5 — Settings and portability

- [ ] Swedish and English.
- [ ] Dark and light appearance.
- [ ] Employer career pages and ATS feed management.
- [ ] Backup and restore of user data.
- [ ] Help, source transparency and diagnostics.
- [ ] Android-native file picking, sharing and update flow where desktop uses OS-specific features.

## Implementation rules

- Keep the desktop app and published website unchanged unless a shared-code change is necessary and separately tested.
- Prefer small, testable platform-neutral modules over importing the desktop Tkinter application.
- Preserve the desktop JSON field names where practical so data migration and import/export remain possible.
- Keep source-specific terms, attribution, rate limits and opt-in warnings intact.
- Build and test a debug APK after each meaningful milestone; do not merge the draft PR automatically.

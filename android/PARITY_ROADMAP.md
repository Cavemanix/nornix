# Android feature-parity roadmap

Target: functional parity with Nornix Desktop 1.5, presented through a mobile-first Android interface. Desktop window geometry and keyboard shortcuts are intentionally not reproduced.

## Baseline and shared data

- [x] Separate Kivy application and Android build workflow.
- [x] Debug APK builds and can be installed.
- [x] Desktop-compatible job records and application-tracker records.
- [x] Desktop-compatible settings schema and 16 source-group defaults.
- [x] Atomic local JSON storage.
- [x] Unit tests for settings, records, search query parsing, locations and source adapters.
- [ ] Desktop-to-Android import/export compatibility tests against real representative data files.

## Search workspace

- [x] Multiple job-title searches.
- [x] Save and restore search profiles.
- [x] Source selection across all 16 desktop source groups.
- [x] Source-specific notices and opt-in behavior for restricted or experimental sources.
- [x] 21 counties and all 290 municipalities.
- [x] Publication time window, strict title matching, general search and undated-ad options.
- [x] Remote-job inclusion.
- [x] Concurrent source retrieval, progress, cancellation, caching and cross-source de-duplication.
- [ ] Live source-health diagnostics and per-provider cooldown controls.
- [ ] Further real-device verification of all source adapters and provider pagination.

## Results and application management

- [x] Result filtering and sorting.
- [x] Desktop-style new-only and public-employer filters.
- [x] Employment type, full-time/part-time, application-deadline and match-threshold filters.
- [x] Remote/hybrid filter, public/source selection, result sorting and filter reset.
- [x] Persist result filters and sorting in search profiles.
- [x] Personal keyword match score and excluded terms.
- [x] Followed employers.
- [x] New-ad markers and hide/restore.
- [x] Vacancy details, source attribution, deadlines and application links where supplied.
- [x] Save vacancies locally.
- [x] Application tracker with stages, notes and status history.
- [ ] User-defined tracker reminders/notifications.
- [ ] Distance and commute filters (planned with home-location/commute phase); employment and hours metadata still varies by source.

## Tools

- [x] Market Radar summary for the current search.
- [x] Local CV keyword comparison using pasted text.
- [ ] Native PDF/DOCX CV import and structured keyword extraction.
- [ ] CSV export.
- [ ] Calendar export and reminders.
- [ ] Home location, distance calculations and optional public-transport estimates.

## Sources and portability

- [x] Public JobTech JobSearch and JobAd Links API adapters.
- [x] Offentligajobb.se and Ledigajobb public listing adapters.
- [x] Public listing adapters for selected employer career pages.
- [x] Public ATS feed adapters for common providers, subject to public access and feed format.
- [x] Remote-job feed adapters with original application links and source metadata where supplied.
- [x] Jooble official API integration when the user supplies their own key.
- [ ] Broader live testing of feeds; adapt parsers when providers change their sites.
- [ ] Safe backup and restore, including desktop/mobile migration.
- [ ] Android-native file picking and share-sheet support.
- [ ] Full Swedish/English UI and dark/light appearance settings.
- [ ] Help, source transparency, diagnostics and update flow.

## Implementation rules

- Keep `main` (desktop) and the published website unchanged unless a shared-code change is necessary and separately tested.
- Prefer small, testable platform-neutral modules over importing the desktop Tkinter application.
- Preserve desktop JSON field names where practical so migration remains possible.
- Keep source-specific terms, attribution, rate limits and opt-in warnings intact.
- A green CI build is not a substitute for real-device and source-by-source testing.
- Do not merge the draft Android pull request automatically.

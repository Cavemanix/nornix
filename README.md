# Nornix

**Find your next opportunity. Without the hassle.**

Nornix is a free desktop application designed to make job searching easier, faster and more organized. Instead of manually browsing multiple job websites, Nornix gathers job listings from different sources and brings them together in one place.

With customizable search profiles, personalized job matching, advanced filters and built-in application tracking, Nornix helps you spend less time searching and more time focusing on the opportunities that matter.

**[🌐 Visit the Nornix Website](https://cavemanix.github.io/nornix/) · [⬇ Download Nornix](https://cavemanix.github.io/nornix/)**

---

## Screenshots

<p align="center">
  <img src="screenshots/main-window.png" width="90%" alt="Nornix main interface">
</p>

<p align="center">
  <em>Nornix main interface</em>
</p>

<p align="center">
  <img src="screenshots/job-details.png" width="48%" alt="Job details">
  <img src="screenshots/application-tracker.png" width="48%" alt="Application tracker">
</p>

<p align="center">
  <img src="screenshots/market-radar.png" width="75%" alt="Nornix market insights">
</p>

---

## Features

- **Multi-source job search** – Gather job listings from multiple sources in one place, including Arbetsförmedlingen, JobAd Links and public employers.
- **Personalized job matching** – Use custom keywords and CV-based keyword extraction to identify relevant opportunities.
- **Advanced filtering** – Narrow down results based on location, employment type, working hours, remote work and other preferences.
- **Nationwide coverage** – Search across all 21 Swedish counties and 290 municipalities.
- **New listing detection** – Identify newly published opportunities and avoid repeatedly browsing listings you've already seen.
- **Application tracking** – Save interesting jobs, manage application statuses, add notes and reminders, and export information to your calendar.
- **Distance and commute information** – Find opportunities based on geographical distance and estimated public transport travel times.
- **Market insights** – Explore job market statistics and discover trends across employers, locations and job categories.
- **Bilingual interface** – Switch between Swedish and English.
- **Light and dark appearance** – Choose the interface style that suits your environment.
- **Collapsible filters** – Hide the filter and sorting toolbar when you want more room for results.

## Installation

Nornix is available as a standalone Windows installer and a macOS application package for both Apple Silicon and Intel Macs.

**System requirements:**
- Windows 10 or Windows 11, or a supported macOS computer
- Internet connection
- No separate Python installation required

### Step 1 – Download

Visit the [official Nornix website](https://cavemanix.github.io/nornix/) for the Windows installer, or the [GitHub Releases page](https://github.com/Cavemanix/nornix/releases) for the macOS package.

### Step 2 – Install

Run the downloaded installer and follow the installation wizard. Simply follow the instructions and click Next to complete the installation.

**Windows SmartScreen warning**

Windows may display a security warning because the installer is not digitally code-signed.

If you trust the download and have verified its source, click **More info** followed by **Run anyway**.

### macOS

Download **Nornix-macOS-AppleSilicon.zip** or **Nornix-macOS-Intel.zip** from [GitHub Releases](https://github.com/Cavemanix/nornix/releases), extract the archive and move **Nornix.app** to Applications.

The macOS builds are not code-signed or notarized yet, so Gatekeeper may show a first-launch warning. The update button opens the release page; download the new package and replace the old app when updating.

### Step 3 – Get started

Launch Nornix. During the initial setup, you'll be guided through configuring your preferred job titles and geographical search area.

Once your preferences are configured, simply press **Search** to start discovering new opportunities.

## Privacy and Data Storage

Privacy is an important part of Nornix.

- Your CV text never leaves your computer.
- Search history, saved applications and settings are stored locally.
- No account or registration is required.
- No advertisements or subscriptions.

Your data is stored locally:

- Windows: `%LOCALAPPDATA%\Nornix`
- macOS app: `~/Library/Application Support/Nornix`
- Linux (running from source): the Nornix project folder

Uninstalling the application does not automatically delete your saved data.

## Job Sources and Responsible Usage

Nornix uses different methods to retrieve job listings, depending on the availability of public APIs.

- **Open APIs:** Arbetsförmedlingen listings are retrieved through its publicly available API. JobAd Links adds metadata and original-ad links from several participating job platforms; the API is CC0 and requires no key.
- **Public websites:** Some sources do not offer open APIs. Nornix uses cautious retrieval practices, caches responses and pauses when a website requests it to stop.
- **Experimental sources:** LinkedIn, Indeed and Jooble are disabled by default due to their restrictions on automated access.

Users are responsible for respecting the terms and conditions of the respective job platforms.

Nornix is an independent project and is not affiliated with Arbetsförmedlingen, LinkedIn, Indeed or any other job platform.

## Other Platforms

The Windows installer supports Windows 10 and 11. Native packages are provided for Apple Silicon and Intel Macs.

Linux users can run Nornix from its source code using Python.

## Links

- **Website:** https://cavemanix.github.io/nornix/
- **Source code:** https://github.com/Cavemanix/nornix

---

*Developed to make job searching a little less complicated.*

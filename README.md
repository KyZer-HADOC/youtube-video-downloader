# KyZer YouBe

A Windows desktop video and audio downloader by **KyZer_HADOC**.

[![Download for Windows](https://img.shields.io/badge/Download-Windows%20Setup-red?logo=windows)](https://github.com/KyZer-HADOC/youtube-video-downloader/releases/latest)
[![GitHub Release](https://img.shields.io/github/v/release/KyZer-HADOC/youtube-video-downloader)](https://github.com/KyZer-HADOC/youtube-video-downloader/releases/latest)
[![GitHub Repo](https://img.shields.io/badge/GitHub-Source%20Code-black?logo=github)](https://github.com/KyZer-HADOC/youtube-video-downloader)

## Download KyZer YouBe (no code or Git required)

**Normal users: you do not need to clone the repository, type commands, create a GitHub account or request access.** Just download the ready-made Windows installer.

1. Open the [KyZer YouBe GitHub repository](https://github.com/KyZer-HADOC/youtube-video-downloader).
2. Find **Releases** on the repository page and open the latest release. You can also [open the latest release directly](https://github.com/KyZer-HADOC/youtube-video-downloader/releases/latest).
3. On the release page, scroll down to the section called **Assets**.
4. Expand **Assets** if it is collapsed.
5. Click **KyZer-YouBe-Setup.exe**. Your browser will start downloading the installer.
6. When the download finishes, open **KyZer-YouBe-Setup.exe** and follow the setup steps.
7. Launch **KyZer YouBe** from the Windows Start Menu.

### One-click download

[**⬇ Download KyZer-YouBe-Setup.exe**](https://github.com/KyZer-HADOC/youtube-video-downloader/releases/latest/download/KyZer-YouBe-Setup.exe)

> **Important:** In the **Assets** section, choose **KyZer-YouBe-Setup.exe**. Do not choose the source-code ZIP or TAR.GZ files if you just want to install the app.

### Lightweight installer and optional engines

The Setup.exe does not include the large media and JavaScript runtimes:

- Node.js is downloaded from the official Node.js server only when a YouTube link needs its JavaScript challenge runtime.
- FFmpeg is downloaded from PyPI only when a download needs separate audio/video merging, MP3 conversion or clip trimming.
- Both downloads are SHA-256 verified and cached locally in `%LOCALAPPDATA%\KyZer YouBe\engines`.
- If FFmpeg cannot be downloaded, ordinary single-file video downloads can still use a progressive format when the source provides one. MP3 conversion and clip trimming require FFmpeg.

These optional engines are not part of the initial installer download.

## Features

- **YouTube, TikTok and Facebook:** download supported public videos and posts.
- **Other DL:** use yt-dlp's supported extractors and generic webpage detection for many additional sites and direct media URLs.
- **Separate video/audio options:** download video, MP3 audio, or both; select video resolution and audio bitrate separately.
- **Download Later:** save links locally and download them another time.
- **Video information and thumbnails:** display available titles, creators, durations, sizes and thumbnails.
- **Preview:** attempt to play an available source stream inside the app.
- **Clip selector:** choose start and end times to download a section.
- **Progress information:** percentage, downloaded size, total size, remaining size, speed and ETA.
- **Extras:** subtitles when available, embedded thumbnails, playlist downloads, queue and download history.
- **Diagnostics:** rotating `log.txt` file for troubleshooting.

No downloader can support literally every website. Private, DRM-protected, encrypted, login-only, CAPTCHA-protected or unsupported players may prevent extraction. Follow the website's rules and only download content you have permission to save.

## WhatsApp Status — important

The WhatsApp tab has a different limitation:

- KyZer YouBe checks whether **WhatsApp Desktop is installed on this PC**.
- WhatsApp Desktop does not provide a public API that lets this app fetch your account's Status updates directly.
- The app can scan a local status-media folder only when that folder actually exists and is accessible on the PC.
- If no such folder is exposed, the app cannot automatically fetch statuses from WhatsApp's servers. You may need to export/copy status files to the PC yourself.

The app does not ask for your WhatsApp password, QR login or private account session.

## TikTok and HTTP 429 errors

KyZer YouBe bundles **curl_cffi browser impersonation support** for TikTok, which is needed when TikTok checks browser/TLS fingerprints. The app logs whether this support loaded; the yt-dlp debug output should list `curl_cffi` under **Request Handlers**.

Some platforms still temporarily limit automated requests or require a browser session.

1. Open the same post in your normal browser and complete any verification prompt.
2. In KyZer YouBe, open **Settings → Browser Session**.
3. Select the browser you used. Cookies are read only when you explicitly select a browser.
4. Retry after a short wait. An HTTP 429 response or TikTok challenge page can be a source-side block, so the app cannot guarantee an immediate fix.

## Diagnostic log

The app writes a rotating log file here:

```text
%LOCALAPPDATA%\\KyZer YouBe\\log.txt
```

Open **Settings → Open log.txt** to inspect errors. The log stays on your PC.

<details>
<summary><strong>For developers: download and run the source code with Git</strong></summary>

This section is optional. You only need it if you want to inspect or modify the project source. For the ready-to-install app, use the **Assets → KyZer-YouBe-Setup.exe** download instructions above.

### 1. Install Git

Open PowerShell or Command Prompt and check whether Git is installed:

```powershell
git --version
```

If Windows says that Git is not recognised, install Git for Windows from [git-scm.com](https://git-scm.com/download/win), then reopen the terminal.

### 2. Clone this public repository

```powershell
git clone --depth 1 https://github.com/KyZer-HADOC/youtube-video-downloader.git
cd youtube-video-downloader
```

No username, password, personal access token or collaborator invitation is required for this public repository.

### 3. Run from source (optional)

Install Python 3.12, then run these commands inside the cloned folder:

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

If PowerShell blocks virtual-environment activation, use Command Prompt instead:

```bat
.venv\\Scripts\\activate.bat
python -m pip install -r requirements.txt
python app.py
```

### 4. Update an existing Git clone

Open a terminal inside the cloned `youtube-video-downloader` folder and run:

```powershell
git pull
```

</details>

## Build the Windows installer (developers)

The GitHub Actions workflow builds the Windows installer automatically whenever changes are pushed to `main`.

To build locally on Windows:

```powershell
python -m pip install -r requirements.txt
python -m pip install pyinstaller pillow
python build_windows.py
```

Then compile `Setup.iss` using [Inno Setup 6](https://jrsoftware.org/isinfo.php).

## Windows security note

The installer is built for per-user installation and does not request administrator access. Unless a trusted Authenticode signing certificate is configured for the build, Windows SmartScreen may show an unrecognised-app warning. Do not bypass security warnings unless you have verified that the installer came from this official repository.

## Links

- **Repository:** https://github.com/KyZer-HADOC/youtube-video-downloader
- **Latest Windows installer:** https://github.com/KyZer-HADOC/youtube-video-downloader/releases/latest
- **Build status:** https://github.com/KyZer-HADOC/youtube-video-downloader/actions

## Responsible use

Respect creators' rights, privacy, copyright law and each source platform's terms of service.

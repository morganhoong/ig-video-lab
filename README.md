# ig-video-lab

Pull **everything the official Instagram API will give you** about your own videos —
metrics, transcripts, and the on-screen "hook" text — into a spreadsheet and a sortable
HTML report.

| part | what it does |
|------|--------------|
| **`ig_analytics`** (CLI) | Logs into the **official Instagram Graph API**, walks **every video / reel** on your account, auto-discovers every available insight metric, downloads each video + thumbnail, OCRs the opening frames for hook text, sends each video to the transcription service, and writes `videos.csv` / `videos.json` / `report.html`. |
| **`transcribe_api`** (local HTTP service) | Give it a **TikTok / Instagram / YouTube link** *or* **upload a video file**; it downloads the audio (yt-dlp), runs speech-to-text (faster-whisper), and returns the transcript + timestamped segments + `.srt`. Async job queue. Usable on its own. |

No username/password — it uses OAuth against the documented API. The one exception is the
search for [1080p copies](#1080p-copies), which reads public Instagram pages (`--no-hd` turns it off). Everything
runs on your machine; nothing is uploaded anywhere. No API costs.

---

## Quick start

```bash
git clone https://github.com/OWNER/ig-video-lab.git
cd ig-video-lab
python3 -m venv .venv && source .venv/bin/activate
pip install -e .                 # installs deps + the `igvid` / `igvid-transcribe-api` commands
cp .env.example .env
```

Then do the [one-time Meta setup](#one-time-meta--instagram-setup), drop your credentials
into `.env`, get a token, and:

```bash
# terminal 1 — the transcription service
igvid-transcribe-api

# terminal 2 — pull your whole catalogue
igvid pull --transcribe
```

Results land in `data/out/` (`report.html`, `videos.csv`, `videos.json`).

> `pip install -e .` gives you the `igvid` command. If you'd rather not install, every
> command also works as `python -m ig_analytics …` and `python -m transcribe_api`.

**ffmpeg is only needed for [1080p copies](#1080p-copies)** — `faster-whisper` (PyAV) and OpenCV both bundle their own.
Some yt-dlp URL downloads for the transcription service may still want a system ffmpeg;
install it (`brew install ffmpeg` / `apt install ffmpeg`) only if a URL download fails.

The first transcription downloads the Whisper model (~500 MB for `small`). On Apple
Silicon it runs on CPU — fine, just not GPU-fast. Set `WHISPER_MODEL=large-v3` in `.env`
for best accuracy when you don't mind the wait.

---

## What you get per video

### Metrics

`pull` **auto-discovers** every media-insight metric your account exposes (Meta renames
these often, so nothing is hard-coded) and gives each its own column.

| metric (API name) | Reels | feed video | notes |
|---|:--:|:--:|---|
| `views` | ✓ | ✓ | unified play/view count (was `plays` / `video_views` pre-v22) |
| `reach` | ✓ | ✓ | accounts reached |
| `likes` `comments` `shares` `saved` | ✓ | ✓ | `saved` = "bookmarks" |
| `total_interactions` | ✓ | ✓ | likes + comments + shares + saves |
| `ig_reels_avg_watch_time` | ✓ | — | **milliseconds** (column shown as `…_ms`) |
| `ig_reels_video_view_total_time` | ✓ | — | **milliseconds** |
| `reels_skip_rate` | ✓ | — | % of viewers who skipped past |
| `navigation` | — | ✓ | swipe-away / forward / back (feed video only) |
| `profile_activity`, `follows`, `profile_visits` | usually **not** for Reels | maybe | the API returns *"not supported for this media product type"* for Reels on current versions; requested anyway and kept if your account returns them |

Whatever comes back is written out. The console prints a `(N metrics)` count per video.

**Also captured** (media object fields): `id`, `timestamp`, `media_type`,
`media_product_type`, `permalink`, `shortcode`, `username`, `is_shared_to_feed`,
`is_comment_enabled`, `caption`.

### Transcript

Every video is downloaded and run through Whisper locally. Columns: `transcript_path`,
`transcript_chars`, `transcript_status` (`ok` / `no_speech` / `failed`). `no_speech` is
normal for music- or text-only reels — the speech filter correctly returns nothing rather
than hallucinating.

### Hook text (opening-frame OCR)

Columns: `hook_text`, `hook_frame_path`, `hook_status` (`ok` / `no_text` / `failed`).
It samples a few frames in the first ~2.5 s, OCRs each (RapidOCR / ONNX — no PyTorch),
and keeps the one with the most text. For a title-card reel that's the hook; for a
talking-head reel with burned-in captions it's the first caption line. The frame image is
saved to `data/frames/<id>.jpg` and shown in `report.html`.

### What is *not* captured (and why)

- **Comment text** — only the count (`comments`). Pulling every comment's words/author is a
  separate endpoint, left off by default.
- **"Follows from one specific video"** — the Instagram app shows it; the API generally
  reports `follows` only at the account level.
- **Account-level trends** (follower growth over time, audience demographics) — not
  per-video metrics, not collected here.
- Some metrics are `null` on old posts or when below Instagram's privacy threshold, and
  Instagram's CDN occasionally serves a corrupt/absent video file for an individual reel
  (that row keeps its metrics; its transcript/hook show `failed`).

---

## Runs are incremental

Re-running `igvid pull` **merges into the existing `data/out/videos.json`** instead of
rebuilding it:

- `--limit N` / `--since DATE` narrow *what's processed* without dropping other rows
- videos already downloaded (and not truncated) are skipped
- transcripts and hooks already done are carried forward; only gaps are redone
- `--retranscribe` / `--rehook` force a redo

So a weekly `igvid pull --transcribe` only does the new posts and refreshes metrics.

| flag | effect |
|------|--------|
| `--limit 20` | process only the 20 most recent |
| `--since 2025-01-01` | process only videos on/after that date |
| `--no-download` | metrics only, don't save video files |
| `--no-hd` | don't look for 1080p copies |
| `--no-hooks` | skip hook-frame OCR |
| `--transcribe` | run transcripts (needs the transcription service running) |
| `--retranscribe` / `--rehook` | redo even if already done |
| `--language en` | transcription language hint (default: auto) |
| `--out DIR` | output directory (default `data/out`) |

### 1080p copies

The official API only gives out one version of each video, usually 720p. So `pull` looks at each
video's public page first and saves the 1080p copy if there is one (as H.264, so it opens
anywhere). The API's copy is used only when there's nothing sharper.

Each video is checked once. The `hd_status` column says how it went: `ok`, `none` (nothing
sharper) or `failed` (tried again on the next pull). After five failures in a row it stops
trying until the next run.

This needs ffmpeg, and uses yt-dlp on public pages rather than the official API, so it can break
or be blocked. Turn it off with `--no-hd`. Your own exports will always be better.

Rebuild just the CSV/HTML from an existing `videos.json`:

```bash
igvid report
```

---

## Output layout

```
data/
├── out/
│   ├── report.html     # sortable table: thumbnail, hook frame + text, every metric, transcript
│   ├── videos.csv      # one row per video — open in Sheets/Excel
│   └── videos.json     # same data, structured
├── videos/<id>.mp4
├── thumbs/<id>.jpg
├── frames/<id>.jpg     # the OCR'd opening frame
└── transcripts/<id>.txt
```

`<id>` is Instagram's media ID — the `id` column in the CSV.

---

## The transcription service on its own

```bash
igvid-transcribe-api        # http://127.0.0.1:8756  (interactive docs at /docs)
```

```bash
# a link
curl -s -XPOST localhost:8756/v1/transcribe \
  -H 'content-type: application/json' \
  -d '{"url":"https://www.tiktok.com/@user/video/1234567890"}'
# -> {"job_id":"ab12…","status":"queued"}

# a local file
curl -s -XPOST localhost:8756/v1/transcribe/upload -F file=@/path/to/clip.mp4

# results
curl -s localhost:8756/v1/jobs/ab12…            # full record
curl -s localhost:8756/v1/jobs/ab12…/text       # plain transcript
curl -s localhost:8756/v1/jobs/ab12…/srt        # subtitles
```

- Private / age-gated links: export a Netscape `cookies.txt` and set
  `YTDLP_COOKIES=/path/to/cookies.txt` in `.env`.
- Exposing it beyond localhost: set `TRANSCRIBE_API_KEY` in `.env`, send it as `X-API-Key:`.
- Outputs also saved to `data/transcripts/<job_id>.{txt,json,srt}`.

---

## One-time Meta / Instagram setup

Your Instagram must be a **Business or Creator** account. ~10 minutes.

**a. Developer account** — <https://developers.facebook.com/> → **Log in** with a Facebook
account. First time: **Get Started** → accept terms → verify email/phone.

**b. Create the app** — **My Apps** → **Create App** → *What do you want to build?* **Other**
→ **Next** → *App type* **Business** → **Next** → name it, add your email → **Create app**.

**c. Add the Instagram product** — on the **Dashboard**, under *Add products to your app*
find **Instagram** → **Set up**. Then left sidebar: **Instagram** →
**API setup with Instagram login** (the flow that needs no Facebook Page).

**d. Credentials** — on that page, *section 1* → **Add account** → log into Instagram in the
popup → authorize. Then *section 3* reveals **Instagram app ID** and **Instagram app
secret** (**Show**). Put them in `.env`:
```
IG_APP_ID=<numeric id>
IG_APP_SECRET=<secret>
```

**e. Redirect URI** (only for `auth --oauth`) — *section 2* → **Business login settings** →
**OAuth redirect URIs** → add exactly `https://localhost:8443/callback` → **Save changes**.

**f. If "Add account" errors with "insufficient developer role"** — left sidebar →
**App roles → Roles** → scroll to **Instagram testers** → **Add people** → your Instagram
**handle** (no `@`) → then accept the invite: Instagram → **Settings → Apps and websites →
Tester invites**. (This is a separate thing from the "Testers" people-role — you can't be
Admin *and* Tester, but the Instagram-tester slot is independent.) If the form won't save,
try a clean Chrome incognito window with no ad blocker.

Permissions used: `instagram_business_basic`, `instagram_business_manage_insights`. While
the app stays in **Development** mode these work for you with **no App Review** — you never
flip it to Live.

### Unified Login (new apps, or if you'd rather switch)

Meta now recommends **Unified Login**, and newly created apps can't set up Instagram login
(steps c–f). Existing Instagram-login apps keep working. `igvid` accepts a token from either
one and works out which it is.

1. The app must be owned by a **business portfolio**, or the tab in step 2 won't appear.
2. **Use cases → Manage messaging & content on Instagram → Customize → API setup with
   Unified login**.
3. **Configure your app → Create new configuration → Edit permissions**: add
   **`instagram_manage_insights`**. It is not on by default, and without it you get videos but
   no metrics. You can remove the ads, comments and publishing permissions; `igvid` only reads.
4. **Generate access tokens → Add account** (accept the tester invite on Instagram) →
   **Generate token**, then `igvid auth --token …` as below.

`--oauth` and auto-refresh are for Instagram login only. Whether a Unified Login token expires
is set in the configuration; when it does, generate a new one.

### Get a token

**Paste (fastest):** *section 1* has a button to generate a token for your connected
account. Copy it, then:

```bash
igvid auth --token PASTE_TOKEN_HERE
```

**Or browser OAuth:**

```bash
igvid auth --oauth      # opens Instagram consent; catches the redirect on a local HTTPS
                        # server (self-signed cert — accept the browser warning once)
```

Check it:

```bash
igvid auth
# Authenticated as @yourhandle (MEDIA_CREATOR) — media_count~214 …
```

The token is stored at `~/.ig-video-lab/token.json` (60-day, auto-refreshed when you run
any `auth` command inside the window).

---

## Layout

```
ig-video-lab/
├── pyproject.toml
├── ig_analytics/
│   ├── cli.py                # auth / pull / report
│   ├── auth.py               # token store, long-lived exchange, OAuth
│   ├── graph.py              # Graph API client + pagination
│   ├── insights.py           # per-media metric auto-discovery
│   ├── hook.py               # opening-frame OCR (OpenCV + RapidOCR)
│   ├── transcribe_client.py  # talks to transcribe_api
│   └── report.py             # csv / json / html writers
└── transcribe_api/
    ├── __main__.py           # `igvid-transcribe-api`
    ├── app.py                # FastAPI endpoints
    ├── worker.py             # queue worker + faster-whisper
    ├── download.py           # yt-dlp wrapper
    ├── store.py              # SQLite job store
    └── config.py
```

---

## Status

A personal tool, shared as-is. Instagram's API names and behaviour change often; the
metric discovery is built to degrade gracefully, but if something breaks it's usually a
one-line list edit in `ig_analytics/insights.py`. PRs welcome.

## License

MIT — see [LICENSE](LICENSE).

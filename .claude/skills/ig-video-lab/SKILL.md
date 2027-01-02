---
name: ig-video-lab
description: Update and explore the user's own Instagram video library (ig-video-lab) - stats, captions, 1080p video files, opening hooks and transcripts for every reel, in one spreadsheet and report. Use this whenever they want to update, refresh or pull their Instagram videos or reels, add what they've posted since last time, see how a post did or which videos perform best, look up a caption, hook or transcript of theirs, or fix an expired Instagram/Meta token - even if they don't name ig-video-lab.
---

# ig-video-lab

Everything about the user's Instagram videos, kept on their own computer. The project is the
folder four levels above this skill's `scripts/` folder; the scripts find it themselves, even
when the skill is reached through a link in `~/.claude/skills`. Below, `SKILL` is this skill's
folder and `PROJECT` is that project folder.

If there's no `PROJECT/.venv` or no `.env`, it hasn't been set up yet: see "First-time setup".

## Update the library

```bash
python3 SKILL/scripts/update.py
```

Run it in the background: a few new videos take a few minutes, a first run on a large account can
take hours. It checks the token, saves the last report to `data/backups/previous`, starts the
transcription service if needed, refreshes stats for every video, and downloads and transcribes
only the new ones. It ends with a summary of what was added. Extra arguments go to `igvid pull`
(`--limit 20`, `--since 2026-12-01`).

Then tell the user, in plain words: how many videos were added, how the new ones did, and anything
in the summary's "Worth checking" list. Link `data/out/report.html` and `data/out/videos.csv`.

Exit codes: `0` done, `2` not set up, `3` token needs renewing (next section), `1` anything else
(read the output).

Good to know:

- **Don't pass `--no-hooks`** on an existing library. It blanks the hooks already saved for every
  video it processes.
- `hd_status`: `ok` has a copy sharper than the official one, `none` means Instagram has nothing
  sharper, `failed` is retried next time. Videos limited to certain audiences always fail,
  because this only reads public pages. Don't try to get around that.
- `transcript_status`: `no_speech` is normal for music-only reels. `failed` with "tuple index out
  of range" means the file has no audio track, so there is nothing to transcribe.
- Redo transcripts after changing `WHISPER_MODEL` in `.env`: `update.py --retranscribe`.

## Answer questions about their videos

Read `PROJECT/data/out/videos.json` (one object per video) rather than running an update, unless
they want current numbers. Say how old the numbers are, from the file's modified time. Useful
fields: `timestamp`, `permalink`, `caption`, `hook_text`, `views`, `reach`, `likes`, `comments`,
`shares`, `saved`, `ig_reels_avg_watch_time_ms`, `reels_skip_rate`, `transcript_path`,
`video_path`. Newer posts have had less time to collect views, so say so when comparing them with
older ones.

## Renew the token

Needed when `update.py` exits with `3`. Only the user can do this, because it means signing in to
Meta. They should never paste the token into the chat, since it gives access to their account.

1. Start the prompt in a terminal the user can see and type in (the app's Terminal panel if there
   is one; otherwise give them the command to run). It hides what they paste, checks the token
   can read stats, and asks again if not:
   ```bash
   cd PROJECT && .venv/bin/python SKILL/scripts/paste_token.py
   ```
2. Open <https://developers.facebook.com/apps/> for them and give these steps:
   - Open their app, then **Instagram → API setup with Unified login** (in some apps: **Use cases →
     Manage messaging & content on Instagram → Customize** first).
   - Under **2. Generate access tokens**, click **Generate token** next to their account, approve
     it, and copy the token. It's shown once.
   - Paste it into the terminal prompt and press Enter.
3. When it says "All set", run the update.

If the prompt says `instagram_manage_insights` is missing: on the same page, click **Preview** on
the blue configuration box (**Edit permissions** is hidden until then), add that permission, save,
and generate another token. A token made before the change won't pick it up.

Older apps may use **API setup with Instagram login** instead. Those tokens work too.

## First-time setup

Follow `PROJECT/README.md`: Quick start, then the Meta setup, using its "Unified Login" section for
a new app. They need an Instagram Business or Creator account, and ffmpeg for 1080p copies. Do the
installing yourself, leave the Meta sign-in and the token to them as above, then run the update.
For more accurate transcripts, suggest `WHISPER_MODEL=large-v3-turbo` in `.env` (about a 1.6 GB
download).

# Jabari Video Editor

Free, in-browser video maker. Paste a Spanish script (add `| English subtitle` after each line), optionally add a voiceover MP3, pick backgrounds, and record a finished video. Nothing is uploaded and there are no running costs.

## Features
- **Auto-sync:** listens to the pauses in the voiceover and places every line. Edit any line in "Check line timing". Tap-sync is still there as a backup.
- **Background playlist:** pick several animated backgrounds, add your own photos and videos, change every N seconds with a crossfade, and reshuffle when the list runs out.
- Works offline after the first visit and installs to the home screen.

## Use it
- Open the hosted page, then in Chrome on Android choose **Add to Home screen**.
- Recording runs in real time and needs the screen on. Record 10 to 20 minutes, upload it, and loop it in your playout playlist.

## Deploy (free)
Static files only, no build step: GitHub Pages, Vercel, Cloudflare Pages or Netlify (publish directory `/`).

## Files
- `index.html` the whole app
- `manifest.webmanifest`, `icon-*.png`, `icon.svg` install as an app
- `sw.js` offline cache

## Long-Video Factory (cloud, 1 to 120 minutes)
Makes a full Spanish motivational video in GitHub's cloud. Your phone only presses **Run**: no downloads, no uploads.

1. Groq, OpenRouter or Gemini (whichever keys you add; tried in that order, falling back if one is busy) writes the script chapter by chapter, with an English translation of every sentence.
2. A free Microsoft Edge neural voice (Dalia, Paloma, Elvira, Salomé or Elena) reads it, sentence by sentence, so captions stay in sync.
3. Free HD stock footage from Pixabay (and Pexels, if you have a key) is matched to each paragraph. Without a footage key, it uses animated gradients.
4. ffmpeg renders 720p with Spanish captions and English subtitles about 70% down the frame.
5. The video is published as a GitHub Release, and the job summary shows a direct `.mp4` link for your playout service.

**One-time setup:** Settings → Secrets and variables → Actions → New repository secret
- At least one script writer: `GROQ_API_KEY` (free from console.groq.com/keys), `OPENROUTER_API_KEY` (free from openrouter.ai/keys) or `GEMINI_API_KEY` (free from aistudio.google.com/apikey). Adding two gives a backup.
- `PIXABAY_API_KEY` for footage (free: sign up at pixabay.com, then copy your key from pixabay.com/api/docs). `PEXELS_API_KEY` is optional if you already have one.

**Make a video:** Actions → **Make long video** → Run workflow → enter the topic and minutes. Expect about 1 hour of cloud time per hour of video. Try 2 minutes first.

Files: `factory/make_video.py` (pipeline), `.github/workflows/long-video.yml` (Run button). Local test without internet: `python factory/make_video.py --topic Prueba --minutes 1 --offline-test`.

### Test voice
Actions → **Test voice** → Run workflow. It makes a ~20-second Spanish sample with an OpenRouter speech model (default: free Fish Audio S3 Pro, needs `OPENROUTER_API_KEY`) plus the current Edge Dalia voice for comparison. The run page shows tap-to-listen links (a few hundred KB each) and the voices the model reports.

### Free-only safety
- The code only ever uses OpenRouter models ending in `:free`; anything else is skipped.
- OpenRouter: never add credits, and set the API key's credit limit to 0. With no balance, paid models cannot run.
- Groq: stay on the Free plan (no card added). Gemini: don't enable billing on the Google project. Free tiers just stop with "rate limit" errors when used up; they don't charge.
- Edge voices, Pixabay, Pexels and GitHub Actions on this public repo are free.

### Google Drive setup (for playout services that don't accept GitHub links)
The factory uploads each video to a "Jabari Long Videos" folder in your Drive, shares it as "anyone with the link", and shows the Drive link on the run page. One-time setup (free):
1. console.cloud.google.com → create a project → APIs & Services → Library → enable **Google Drive API**.
2. Google Auth Platform (OAuth consent screen) → Get started → app name, External, your email. Then Audience → **Publish app** (In production), otherwise the login expires after 7 days.
3. Clients → Create client → **Web application** → Authorized redirect URI: `https://developers.google.com/oauthplayground` → copy the Client ID and Client secret.
4. developers.google.com/oauthplayground → gear icon → tick "Use your own OAuth credentials" → paste both. In Step 1 type `https://www.googleapis.com/auth/drive.file` → Authorize APIs → sign in (if Google warns the app is unverified: Advanced → continue). Step 2 → Exchange authorization code for tokens → copy the **Refresh token**.
5. Add repo secrets `GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`.

To send an existing video: Actions → **Send video to Drive** → Run (empty box = newest video). The `drive.file` permission only lets the factory see files it created, not the rest of your Drive.

### Long video tab in the app
The editor app has a **Long video (cloud)** tab: type a topic and minutes, tap Start, and later tap **Copy link** to get the Google Drive link. It needs a one-time fine-grained GitHub token (this repo only, Actions: Read and write), which is stored only in that phone's browser.

**Editing style:** *Classic* is calm narration over long shots. *Dynamic* is high-energy: short punchy lines, a new shot every 2–4 seconds (confident women in different places), bold italic captions with the key word bigger and gold, glitch transitions, push-in zooms, a cinematic colour grade with film grain, and a SUSCRÍBETE end card. Dynamic takes roughly twice as long to make.

**Long videos come in parts:** many playout services refuse files over 1 hour, so any video longer than 58 minutes is split into Part 1, Part 2... (cut during a pause in the speech, no re-encoding) and each part gets its own Drive link. To change the limit, add a repository variable `MAX_PART_MINUTES` (Settings → Secrets and variables → Actions → Variables). Older long videos show a **Split into parts** button in the app.

**Deleting old videos:** each finished video in the list has a **Delete** button, and under the list you can clear out everything older than 3, 7 or 30 days. It removes the file from Google Drive, the GitHub release and the run page. Videos still being made are never touched. Without the app: Actions → **Delete old videos** → enter run numbers (`12,15`), `old:7` or `all`.

### Your own clips instead of stock footage
Choose **Backgrounds: own** (only your clips) or **mix** (alternates your clips and stock footage). Put your videos/photos in a Google Drive folder shared as "Anyone with the link" and paste the folder link. One-time: in the same Google Cloud project, APIs & Services → Credentials → Create credentials → **API key** (restrict it to Google Drive API) → save it as repo secret `GDRIVE_API_KEY`. The cloud downloads your clips from Drive itself, so your phone uses no data for this.

### Vertical videos
Pick **Format: vertical** for 9:16 videos (720x1280) for Shorts, TikTok and Reels. Captions are resized for the narrow frame, stock footage prefers upright clips, and the Drive file name ends in "vertical". YouTube Shorts must be 3 minutes or less.

### Languages, subtitles and text size
- **Narration language:** Spanish, English, French, Portuguese, German or Italian, each with free female Edge voices (for example Dalia, Jenny, Ezinne from Nigeria, Denise).
- **Second subtitle line:** any of those languages, or none.
- **Text size:** normal (now bigger than the first version), large or extra large. Caption line length adjusts automatically, and the opening title shrinks if needed so it never touches the captions.
- Every format (including vertical) can be 1 to 120 minutes, so it works for livestreams too.

## Live chat assistant

An AI that answers viewers in your YouTube live chat while you stream: it welcomes new people (once each), answers questions and requests, and thanks Super Chats and new members. It skips spam and links, never starts conversations by itself, and says it is an AI. Free: it runs on GitHub Actions and uses the same free AI keys as the video factory.

**One-time setup (about 10 minutes):**
1. *(Recommended)* Make a Brand Account for the assistant: YouTube → your picture → Settings → **Add or manage your channel(s)** → **Create a channel**, name it e.g. `Asistente 🤖`. Then, in YouTube Studio of your main channel → Settings → Community, add it as a **moderator**. (You can skip this and let it post as your own channel; replies then start with 🤖.)
2. In Google Cloud (the same project as the Drive setup) → APIs & Services → Library → **YouTube Data API v3** → Enable.
3. Open the [OAuth Playground](https://developers.google.com/oauthplayground), tap the gear, tick **Use your own OAuth credentials** and paste the same client ID and secret you used for Drive. In Step 1 type `https://www.googleapis.com/auth/youtube.force-ssl` → Authorize APIs → sign in and **pick the assistant channel** (or your own) → if Google says the app isn't verified, tap Advanced → Continue. Step 2 → **Exchange authorization code for tokens** → copy the **Refresh token**.
4. Add it as a repository secret named `YT_REFRESH_TOKEN`.

**Use it:** app → Long video tab → **Live chat assistant** → paste your stream link (or your channel @handle) → **Start chat assistant** once the stream is live. **Test replies** shows what it would say to sample messages, without touching YouTube. It stops by itself when the stream ends or after the hours you set (max 5.5), or tap **Stop**.

**Several channels:** add the assistant account as a moderator on each channel, then start it once per stream with that stream's link. Each runs separately with its own Stop button; starting the same stream again restarts only that one.

**Free limits:** YouTube gives 10,000 API units a day (reading the chat costs 5 per check, a reply costs 20). A 3-hour stream uses roughly 4,000–7,000, leaving room for 100+ replies. The limit is shared by everything using your Google Cloud project, so two long streams on the same day can run it out; for more, make a second Google Cloud project with its own client and token. The limit resets at midnight Pacific time (9am in Nigeria).

## Quiz and tutorial videos (drawn by code)

In the app's Long video tab, pick **What to make**:

- **Quiz**: a word in the narration language, a countdown (2-15 s, with ticks), then the answer is revealed in the answer language, spoken twice (the second time slowly) with an example sentence, plus a review round and an end card. Choose any two languages, level, countdown and number of words.
- **Tutorial**: step-by-step how-to. With no screenshots each step is an animated drawn screen (phone or browser, moving cursor, highlight, toggles, typing). With a Drive folder of screenshots (named 1, 2, 3 ..., shared as "Anyone with the link"), a free vision AI (Gemini, then Groq) reads each screenshot, writes the narration in your language and the video spotlights the part being explained. Optional notes: `1: tap the green button; 3: type your name`.

No stock footage is used. Files: `factory/make_lesson.py`; it runs from the same **Make long video** workflow (the `lesson` input is filled in by the app). Local test: `python factory/make_lesson.py --mode quiz --topic Casa --words 4 --offline-test`.
Languages: es, en, fr, pt, de, it, ja, ko, zh, ar, hi, ru, tr, id, nl, sw, pl, vi, th (free Edge voices). Yoruba, Igbo and Hausa have no free voice.

## Drafts (edit the script before the video is made)

Tick "Write a draft first so I can edit it" in the app (on by default) for long, quiz and tutorial videos. The AI writes only the text, a draft appears in "Your videos" with an Edit button, you fix it, then press "Make the video from this draft". Long-video draft format: `TITLE:`, `TITLE_SUB:`, `DESCRIPTION:`, then chapters starting `== 1: Title`, each paragraph begins with a `~ english footage words` line followed by one sentence per line as `spoken sentence | caption translation`. The video length follows the edited text (about 135 words per minute). Long drafts are sent gzip-compressed to fit GitHub's input limit.

## Speech in the main editor

Step 2 of the Editor has "Make the voice here". It reads the script lines (the part before `|`) with the same free Edge voices as the long videos, in the cloud (`speech.yml`, about a minute), then loads the MP3 as the voiceover with every line already timed. The temporary release is deleted after download. Needs the GitHub token saved in the Long video tab.

## Post to YouTube from the app

Each finished video has **Post to YouTube** (title and description filled in, you can edit them, choose Private / Unlisted / Public). The upload runs in the cloud (`youtube-upload.yml`), so it uses none of the phone's data, and the YouTube link appears under the video.
One-time setup: in the same Google Cloud project used for Drive, open APIs & Services → Library → enable **YouTube Data API v3**. Then in the OAuth Playground (gear icon → "Use your own OAuth credentials", same client ID and secret) authorize the scope `https://www.googleapis.com/auth/youtube.upload`, signing in with the Google account that owns the channel to post to (pick the channel if asked), exchange the code and copy the **Refresh token**. Save it as repo secret `YT_UPLOAD_REFRESH_TOKEN`. (Optional: `YT_UPLOAD_CLIENT_ID` and `YT_UPLOAD_CLIENT_SECRET`; if missing, the Drive client is reused.) If the Google app is in "Testing" mode, tokens expire after 7 days: in the Google Cloud console, OAuth consent screen → Publish app, so the token keeps working. Channels that are not phone-verified can only upload videos up to 15 minutes. Default limit: 100 uploads a day.

More channels: repeat the Playground steps signed in as that channel's Google account and save the token as `YT_UPLOAD_REFRESH_TOKEN_2` or `YT_UPLOAD_REFRESH_TOKEN_3`. The Post to YouTube box has a channel picker (Rename channels sets the names, saved on the phone).

## App layout

A bottom bar switches between **Editor**, **Create** (make quiz, tutorial or long videos; rare options sit under "More options"), **My videos** (filter All / Videos / Drafts / Failed; Save to phone, Copy link, Post to YouTube, Delete) and **Live** (chat assistant). After you start a video the app jumps to My videos, and a dot on that button shows while something is being made.

## Shorts from your videos

Under each finished video, **Make a Short (vertical clip)**: type where it starts (minutes:seconds) and the length (5 to 180 s). The cloud (`make-short.yml`) cuts a 9:16 clip (whole picture on a blurred background, or fill-the-screen crop), saves it to Drive (Save to phone) and, if you tick the box, posts it to the channel you choose. The description of a posted Short links to the full video when that video is on YouTube. The API cannot set YouTube's "Related video" link, so add it once in YouTube Studio: Content, the Short, Details, Related video (https://support.google.com/youtube/answer/14075157).

## Robots mode (English page, vertical)
In the app: **Create** tab, **What to make** = **Robots**. Two egg-shaped robots, Red and Blue, act out a story on a night rooftop while one narrator voice (free Edge voice, default Jenny) reads everything. Vertical or horizontal, Minutes (1 to 10, used when the app writes the story), text size, channel name, speaker picture and Subscribe button work like the other modes; tick "Write the story for me" to get an editable AI draft first. Captions are English with a colored label such as "Blue replied:". The story box is pre-filled with a 1-minute sample, edit it freely. One line = one narrated line; start it with `[beat]` to direct the robots (`idle talk excuses think sad far lift climb light cheer`), `Red said:` / `Blue replied:` for labels, `MESSAGE:` for the big closing line.

It runs through the same **Make long video** workflow as everything else (it only takes a different branch inside it), so the finished video, Drive link and "My videos" list work as before. The Spanish series is untouched.

Files: `factory/make_robots.py` (drawing, timing, voice, encoding), `scripts/robots-the-day-he-stopped-making-excuses.txt` (sample story). Local test without internet: `python factory/make_robots.py --script-file scripts/robots-the-day-he-stopped-making-excuses.txt --offline-test`.

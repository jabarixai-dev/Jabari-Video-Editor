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

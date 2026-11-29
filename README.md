# Jabari Video Editor

Free, in-browser video maker. Paste a Spanish script (add `| English subtitle` after each line), optionally add a voiceover MP3, pick a look, and record a finished video. Nothing is uploaded and there are no running costs.

## Use it
- Open the hosted page (GitHub Pages), then in Chrome on Android choose **Add to Home screen** to install it like an app.
- Recording runs in real time and needs the screen on. Record 10 to 20 minutes, upload it, and loop it in your playout playlist for longer streams.

## Deploy (free)
Static files only, no build step.
- **GitHub Pages:** Settings → Pages → Deploy from branch → `main` / root.
- **Netlify or Cloudflare Pages:** connect the repo, leave build command empty, publish directory `/`.

## Files
- `index.html` the whole app
- `manifest.webmanifest`, `icon-*.png`, `icon.svg` install as an app
- `sw.js` offline cache

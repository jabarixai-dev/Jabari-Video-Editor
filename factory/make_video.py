#!/usr/bin/env python3
"""
Jabari Long-Video Factory
=========================
Makes a long (1 to 120 minute) Spanish motivational video completely in the
cloud, with no work on the phone:

  1. Script   - Groq, OpenRouter or Gemini (free APIs) write the Spanish script chapter by chapter,
                with an English translation of every sentence.
  2. Voice    - Microsoft Edge neural voices (free, no character limit),
                generated sentence by sentence so subtitles are frame-accurate.
  3. Visuals  - Free HD stock footage from Pixabay and/or Pexels, matched to each paragraph.
                Falls back to animated gradients if Pexels is unavailable.
  4. Render   - ffmpeg: 1280x720, Spanish captions + English subtitles,
                captions sit about 70% down (bottom 25% kept clear).
  5. Output   - out/video.mp4, out/subtitles_es.srt, out/subtitles_en.srt,
                out/youtube.txt (title + description).

Environment variables:
  GROQ_API_KEY       free key from console.groq.com (tried first)
  OPENROUTER_API_KEY free key from openrouter.ai (tried second)
  GEMINI_API_KEY     free key from aistudio.google.com (tried third)
                     At least one of the three is required.
  PIXABAY_API_KEY  free key from pixabay.com/api/docs (stock footage)
  PEXELS_API_KEY   optional second footage source (pexels.com/api)

Run `python make_video.py --help` for options.
"""

import argparse
import asyncio
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

W, H, FPS = 1280, 720, 30
VERTICAL = False
CAP = {"es": 50, "en": 30, "title": 64, "title_en": 34, "words": 7, "chars": 44, "side": 60,
       "title_y": 0.30, "title_en_y": 0.42}


def set_format(vertical):
    """Switch between 16:9 (1280x720) and 9:16 (720x1280)."""
    global W, H, VERTICAL
    VERTICAL = vertical
    if vertical:
        W, H = 720, 1280
        CAP.update({"es": 50, "en": 34, "title": 56, "title_en": 32, "words": 5, "chars": 22, "side": 40,
                    "title_y": 0.26, "title_en_y": 0.40})
SAMPLE_RATE = 24000
SENTENCE_GAP = 0.35   # seconds of silence after each sentence
PARAGRAPH_GAP = 0.9   # extra silence at the end of each paragraph
CHAPTER_MINUTES = 5   # length of one generated chapter
WORDS_PER_MINUTE = 135  # rough Edge-TTS Spanish pace incl. pauses

def _env_models(name, defaults):
    custom = [m.strip() for m in os.environ.get(name, "").split(",") if m.strip()]
    return custom + [m for m in defaults if m not in custom]


GROQ_MODELS = _env_models("GROQ_MODEL", ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b"])
OPENROUTER_MODELS = _env_models("OPENROUTER_MODEL", [
    "meta-llama/llama-3.3-70b-instruct:free", "openai/gpt-oss-120b:free",
    "qwen/qwen3-235b-a22b:free", "deepseek/deepseek-chat-v3-0324:free"])
# Free-only guard: OpenRouter models must be ":free" variants, so a typo or a
# changed default can never pick a paid model.
OPENROUTER_MODELS = [m for m in OPENROUTER_MODELS if m.endswith(":free")]
GEMINI_MODELS = _env_models("GEMINI_MODEL", ["gemini-flash-latest", "gemini-2.5-flash", "gemini-2.5-flash-lite"])

VOICES = {
    "dalia": "es-MX-DaliaNeural",
    "elvira": "es-ES-ElviraNeural",
    "paloma": "es-US-PalomaNeural",
    "salome": "es-CO-SalomeNeural",
    "elena": "es-AR-ElenaNeural",
}


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run(cmd, quiet=True):
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        sys.stderr.write(res.stderr[-3000:])
        raise RuntimeError(f"Command failed: {' '.join(cmd[:6])} ...")
    return res.stdout


# --------------------------------------------------------------------------
# 1. SCRIPT (Gemini)
# --------------------------------------------------------------------------

def parse_json_text(text):
    text = re.sub(r"^```(json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        a, b = text.find("{"), text.rfind("}")
        if a >= 0 and b > a:
            return json.loads(text[a:b + 1])
        raise


def _retry_wait(r, attempt):
    try:
        return min(90, max(3, float(r.headers.get("retry-after", 0))))
    except Exception:
        return min(60, 10 * (attempt + 1))


def _call_openai_style(url, key, models, prompt, temperature, provider, extra_headers=None, json_mode=True):
    import requests
    last_err = None
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", **(extra_headers or {})}
    for model in models:
        body = {"model": model, "temperature": temperature, "max_tokens": 6000,
                "messages": [
                    {"role": "system", "content": "You are a professional Spanish scriptwriter. Reply with valid JSON only."},
                    {"role": "user", "content": prompt}]}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if "gpt-oss" in model:
            body["reasoning_effort"] = "low"
        for attempt in range(4):
            try:
                r = requests.post(url, headers=headers, json=body, timeout=240)
            except Exception as e:
                last_err = f"{provider} {model}: {e}"
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                last_err = f"{provider} {model}: HTTP {r.status_code}"
                wait = _retry_wait(r, attempt)
                log(f"  {last_err}, waiting {wait:.0f}s")
                time.sleep(wait)
                continue
            if r.status_code != 200:
                last_err = f"{provider} {model}: HTTP {r.status_code} {r.text[:200]}"
                break  # model missing or not allowed: try the next one
            try:
                return parse_json_text(r.json()["choices"][0]["message"]["content"])
            except Exception as e:
                last_err = f"{provider} {model}: bad JSON ({e})"
                time.sleep(2)
                continue
        log(f"  {last_err}")
    raise RuntimeError(last_err or f"{provider} failed")


def _call_gemini(key, prompt, temperature):
    import requests
    last_err = None
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": temperature, "responseMimeType": "application/json",
                                     "maxOutputTokens": 8192}}
        for attempt in range(4):
            try:
                r = requests.post(url, params={"key": key}, json=body, timeout=180)
            except Exception as e:
                last_err = f"gemini {model}: {e}"
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code in (429, 500, 503):
                last_err = f"gemini {model}: HTTP {r.status_code}"
                time.sleep(_retry_wait(r, attempt))
                continue
            if r.status_code != 200:
                last_err = f"gemini {model}: HTTP {r.status_code} {r.text[:200]}"
                break
            try:
                return parse_json_text(r.json()["candidates"][0]["content"]["parts"][0]["text"])
            except Exception as e:
                last_err = f"gemini {model}: bad JSON ({e})"
                time.sleep(2)
        log(f"  {last_err}")
    raise RuntimeError(last_err or "gemini failed")


def available_writers():
    """Script writers in order of preference, based on which free keys are set."""
    order = [p.strip().lower() for p in os.environ.get("AI_ORDER", "groq,openrouter,gemini").split(",")]
    keys = {"groq": os.environ.get("GROQ_API_KEY", "").strip(),
            "openrouter": os.environ.get("OPENROUTER_API_KEY", "").strip(),
            "gemini": os.environ.get("GEMINI_API_KEY", "").strip()}
    return [(p, keys[p]) for p in order if keys.get(p)]


def ai_json(prompt, temperature=0.9):
    errors = []
    for provider, key in available_writers():
        try:
            if provider == "groq":
                return _call_openai_style("https://api.groq.com/openai/v1/chat/completions", key,
                                          GROQ_MODELS, prompt, temperature, "groq")
            if provider == "openrouter":
                return _call_openai_style("https://openrouter.ai/api/v1/chat/completions", key,
                                          OPENROUTER_MODELS, prompt, temperature, "openrouter",
                                          {"HTTP-Referer": "https://github.com/jabarixai-dev/jabari-video-editor",
                                           "X-Title": "Jabari Long-Video Factory"}, json_mode=False)
            if provider == "gemini":
                return _call_gemini(key, prompt, temperature)
        except Exception as e:
            errors.append(str(e))
            log(f"  {provider} unavailable, trying the next writer")
    raise RuntimeError("All script writers failed: " + " | ".join(errors))


STYLE = (
    "Estilo: motivacional, cálido, cercano, en segunda persona (tú), español "
    "latinoamericano neutro, frases claras de 8 a 22 palabras, ritmo pausado "
    "para escuchar. Nada de emojis, listas, títulos ni acotaciones. Sin "
    "promesas médicas ni financieras."
)


def make_outline(topic, n_chapters):
    prompt = f"""Eres guionista de un canal de YouTube motivacional en español.
Tema del video: "{topic}".
Crea el plan de un video largo con {n_chapters} capítulos (cada uno de unos {CHAPTER_MINUTES} minutos narrados).
Devuelve SOLO JSON con esta forma:
{{"title_es": "título atractivo para YouTube (máx 90 caracteres)",
  "title_en": "English translation of the title",
  "description_es": "descripción de YouTube de 3 a 5 frases con 5 hashtags al final",
  "chapters": [{{"title_es": "...", "idea": "qué cubre este capítulo, en una frase"}}]}}
Los capítulos deben avanzar como un viaje: del dolor o la duda, a la comprensión, a la acción y a la esperanza. {STYLE}"""
    data = ai_json(prompt)
    chapters = data.get("chapters") or []
    if not chapters:
        raise RuntimeError("Gemini returned an empty outline")
    return data


def make_chapter(topic, outline, index, total, done_titles, words):
    ch = outline["chapters"][index] if index < len(outline["chapters"]) else None
    if ch:
        focus = f'Capítulo {index + 1} de {total}: "{ch["title_es"]}" — {ch.get("idea", "")}'
    else:
        focus = (f"Capítulo extra {index + 1}: una reflexión nueva sobre el tema, "
                 f"distinta de los capítulos ya escritos.")
    is_first = index == 0
    is_last = index >= total - 1
    prompt = f"""Eres guionista de un canal de YouTube motivacional en español.
Tema del video: "{topic}". Título: "{outline.get('title_es', topic)}".
Capítulos ya escritos: {json.dumps(done_titles, ensure_ascii=False)}.
Escribe ahora el {focus}
Longitud: unas {words} palabras en español, repartidas en 5 a 7 párrafos de 4 a 7 frases.
{"Empieza con un gancho fuerte en la primera frase que haga quedarse al espectador." if is_first else "Continúa de forma natural, sin saludar otra vez y sin repetir ideas anteriores."}
{"Termina con un cierre poderoso, una bendición o deseo de esperanza e invita a suscribirse y escribir AMÉN o SÍ PUEDO en los comentarios." if is_last else "No te despidas todavía."}
{STYLE}
Para cada párrafo da también "search": 2 a 4 palabras EN INGLÉS describiendo una toma de video de stock que encaje (paisajes, personas, naturaleza, ciudad, luz; nada de texto ni logos), por ejemplo "sunrise over mountains", "woman walking on beach", "rain on window".
Devuelve SOLO JSON:
{{"paragraphs": [{{"search": "...", "sentences": [{{"es": "frase en español", "en": "natural English translation"}}]}}]}}"""
    data = ai_json(prompt)
    paras = []
    for p in data.get("paragraphs", []):
        sents = [s for s in p.get("sentences", []) if s.get("es", "").strip()]
        if sents:
            paras.append({"search": (p.get("search") or "inspiring nature").strip(),
                          "sentences": [{"es": s["es"].strip(), "en": (s.get("en") or "").strip()} for s in sents]})
    if not paras:
        raise RuntimeError(f"The AI returned no paragraphs for chapter {index + 1}")
    return trim_to_words(paras, words)


def count_words(paras):
    return sum(len(x["es"].split()) for p in paras for x in p["sentences"])


def trim_to_words(paras, words):
    """AI models often write too much. Drop middle paragraphs (keeping the
    opening hook and the closing paragraph), then trim sentences, so the video
    stays close to the requested length."""
    limit = words * 1.15
    while count_words(paras) > limit and len(paras) > 2:
        paras.pop(-2)
    if count_words(paras) > limit:
        first = paras[0]["sentences"]
        while count_words(paras) > limit and len(first) > 2:
            first.pop(-1)
    if count_words(paras) > limit and len(paras) > 1:
        last = paras[-1]["sentences"]
        while count_words(paras) > limit and len(last) > 2:
            last.pop(-2)  # keep the final sentence (closing / call to action)
    return paras


# --------------------------------------------------------------------------
# 2. VOICE (Edge TTS), sentence by sentence
# --------------------------------------------------------------------------

async def _tts_one(text, voice, rate, out_mp3, sem):
    import edge_tts
    async with sem:
        for attempt in range(6):
            try:
                comm = edge_tts.Communicate(text, voice, rate=rate)
                await comm.save(str(out_mp3))
                if out_mp3.exists() and out_mp3.stat().st_size > 500:
                    return
            except Exception as e:
                log(f"  TTS retry {attempt + 1}: {e}")
            await asyncio.sleep(2 * (attempt + 1))
        raise RuntimeError(f"Edge TTS failed for: {text[:60]}")


def mp3_to_pcm(mp3, wav):
    run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SAMPLE_RATE),
         "-sample_fmt", "s16", str(wav)])


def synth_tone_wav(text, wav):
    """Offline test stand-in for TTS: quiet tone lasting as long as speech would."""
    dur = max(1.2, len(text.split()) / 2.4)
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"sine=frequency=220:sample_rate={SAMPLE_RATE}:duration={dur:.2f}",
         "-af", "volume=0.05", "-ac", "1", "-sample_fmt", "s16", str(wav)])


def voice_paragraphs(paras, work, voice, rate, offline, tag):
    """Creates one WAV per paragraph and returns timing for every sentence."""
    sent_dir = work / "sent"
    sent_dir.mkdir(exist_ok=True)
    jobs = []
    for pi, p in enumerate(paras):
        for si, s in enumerate(p["sentences"]):
            jobs.append((pi, si, s["es"], sent_dir / f"{tag}_{pi:02d}_{si:02d}"))

    if offline:
        for _, _, text, base in jobs:
            synth_tone_wav(text, base.with_suffix(".wav"))
    else:
        async def go():
            sem = asyncio.Semaphore(4)
            await asyncio.gather(*[_tts_one(t, voice, rate, b.with_suffix(".mp3"), sem) for _, _, t, b in jobs])
        asyncio.run(go())
        for _, _, _, base in jobs:
            mp3_to_pcm(base.with_suffix(".mp3"), base.with_suffix(".wav"))
            base.with_suffix(".mp3").unlink(missing_ok=True)

    results = []
    for pi, p in enumerate(paras):
        pcm = bytearray()
        timings = []
        for si, s in enumerate(p["sentences"]):
            wav_path = (sent_dir / f"{tag}_{pi:02d}_{si:02d}").with_suffix(".wav")
            with wave.open(str(wav_path), "rb") as wf:
                frames = wf.readframes(wf.getnframes())
            start = len(pcm) / 2 / SAMPLE_RATE
            pcm += frames
            end = len(pcm) / 2 / SAMPLE_RATE
            timings.append({"es": s["es"], "en": s["en"], "start": start, "end": end})
            gap = SENTENCE_GAP + (PARAGRAPH_GAP if si == len(p["sentences"]) - 1 else 0)
            pcm += b"\x00\x00" * int(gap * SAMPLE_RATE)
            wav_path.unlink(missing_ok=True)
        out = work / f"{tag}_p{pi:02d}.wav"
        with wave.open(str(out), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(bytes(pcm))
        results.append({"wav": out, "duration": len(pcm) / 2 / SAMPLE_RATE,
                        "search": p["search"], "lines": timings})
    return results


# --------------------------------------------------------------------------
# 3. VISUALS (Pexels)
# --------------------------------------------------------------------------

class StockFootage:
    """Free stock video from Pixabay and/or Pexels (whichever keys are set)."""

    def __init__(self, cache_dir, pixabay_key="", pexels_key=""):
        self.sources = []
        if pixabay_key:
            self.sources.append(("pixabay", pixabay_key))
        if pexels_key:
            self.sources.append(("pexels", pexels_key))
        self.cache = cache_dir
        self.cache.mkdir(exist_ok=True)
        self.used = set()
        self.search_cache = {}
        self.last_call = {}

    def __bool__(self):
        return bool(self.sources)

    def names(self):
        return ", ".join(n for n, _ in self.sources)

    def _get(self, name, url, **kw):
        import requests
        wait = 1.0 - (time.time() - self.last_call.get(name, 0))
        if wait > 0:
            time.sleep(wait)
        for _ in range(4):
            self.last_call[name] = time.time()
            try:
                r = requests.get(url, timeout=60, **kw)
            except Exception as e:
                log(f"  {name} search error: {e}")
                time.sleep(5)
                continue
            if r.status_code == 429:
                log(f"  {name} rate limit, waiting 60s")
                time.sleep(60)
                continue
            return r if r.status_code == 200 else None
        return None

    def _search(self, name, key, query, page):
        k = (name, query, page)
        if k in self.search_cache:
            return self.search_cache[k]
        items = []
        if name == "pixabay":
            r = self._get(name, "https://pixabay.com/api/videos/",
                          params={"key": key, "q": query[:100], "video_type": "film", "safesearch": "true",
                                  "per_page": 50, "page": page})
            for v in (r.json().get("hits", []) if r else []):
                files = v.get("videos", {})
                pick = None
                for size in (("medium", "large", "small") if VERTICAL else ("small", "medium", "tiny")):
                    f = files.get(size) or {}
                    if f.get("url") and min(f.get("width") or 0, f.get("height") or 0) >= (1000 if VERTICAL else 700):
                        pick = f["url"]
                        break
                pick = pick or (files.get("medium") or {}).get("url")
                if pick:
                    m = (files.get("medium") or files.get("small") or {})
                    portrait = (m.get("height") or 0) > (m.get("width") or 0)
                    items.append({"id": f"pb{v['id']}", "duration": v.get("duration") or 0, "link": pick,
                                  "fit": portrait == VERTICAL})
        else:
            r = self._get(name, "https://api.pexels.com/videos/search", headers={"Authorization": key},
                          params={"query": query, "orientation": "portrait" if VERTICAL else "landscape", "size": "medium",
                                  "per_page": 40, "page": page})
            for v in (r.json().get("videos", []) if r else []):
                files = [f for f in v.get("video_files", []) if f.get("width") and f.get("link")
                         and f.get("file_type", "").endswith("mp4")]
                if not files:
                    continue
                good = [f for f in files if 1200 <= max(f["width"], f.get("height") or 0) <= 1920]
                pick = min(good or files, key=lambda f: abs(max(f["width"], f.get("height") or 0) - 1280))["link"]
                items.append({"id": f"px{v['id']}", "duration": v.get("duration") or 0, "link": pick, "fit": True})
        self.search_cache[k] = items
        return items

    def clips_for(self, query, seconds):
        """Returns [(path, use_seconds)] covering `seconds`, never reusing a clip."""
        import requests
        plan, total = [], 0.0
        queries = [query, " ".join(query.split()[:2]), "nature light", "sunrise", "ocean waves"]
        for q in queries:
            for page in (1, 2):
                items = []
                for name, key in self.sources:
                    items += self._search(name, key, q, page)
                random.shuffle(items)
                items.sort(key=lambda v: not v.get("fit", True))  # matching orientation first
                for v in items:
                    if total >= seconds:
                        return plan
                    if v["id"] in self.used or float(v["duration"]) < 5:
                        continue
                    path = self.cache / f"{v['id']}.mp4"
                    try:
                        if not path.exists():
                            with requests.get(v["link"], stream=True, timeout=120) as resp:
                                resp.raise_for_status()
                                with open(path, "wb") as fh:
                                    for chunk in resp.iter_content(1 << 20):
                                        fh.write(chunk)
                    except Exception as e:
                        log(f"  clip download failed: {e}")
                        path.unlink(missing_ok=True)
                        continue
                    self.used.add(v["id"])
                    use = min(float(v["duration"]) - 0.5, random.uniform(7, 11), seconds - total + 0.5)
                    use = max(use, 3.0)
                    plan.append((path, use))
                    total += use
                if total >= seconds:
                    return plan
        return plan


class OwnClips:
    """The user's own background videos and photos, from a public Google Drive
    folder (needs GDRIVE_API_KEY) or a local folder (for testing). Clips are
    downloaded once and reused; each use starts at a random point."""

    VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".3gp")
    IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")

    def __init__(self, cache_dir, folder_link="", api_key="", local_dir=""):
        self.cache = cache_dir
        self.cache.mkdir(parents=True, exist_ok=True)
        self.items = []      # dicts: name, kind, path or id
        self.durations = {}
        self.api_key = api_key
        self.order = []
        self.last = None
        if local_dir:
            for f in sorted(Path(local_dir).iterdir()):
                kind = self._kind(f.name, "")
                if kind:
                    self.items.append({"name": f.name, "kind": kind, "path": f})
        elif folder_link and api_key:
            fid = self._folder_id(folder_link)
            if fid:
                self._list_drive(fid)
        log(f"Own clips: {len(self.items)} file(s) found")

    def __bool__(self):
        return bool(self.items)

    @classmethod
    def _kind(cls, name, mime):
        n = name.lower()
        if mime.startswith("video/") or n.endswith(cls.VIDEO_EXT):
            return "video"
        if mime.startswith("image/") or n.endswith(cls.IMAGE_EXT):
            return "image"
        return None

    @staticmethod
    def _folder_id(link):
        m = re.search(r"/folders/([A-Za-z0-9_-]{10,})", link) or re.search(r"[?&]id=([A-Za-z0-9_-]{10,})", link)
        if m:
            return m.group(1)
        return link.strip() if re.fullmatch(r"[A-Za-z0-9_-]{10,}", link.strip()) else None

    def _list_drive(self, folder_id):
        import requests
        token = None
        while True:
            params = {"q": f"'{folder_id}' in parents and trashed=false", "pageSize": 1000,
                      "fields": "nextPageToken,files(id,name,mimeType,size)", "key": self.api_key,
                      "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
            if token:
                params["pageToken"] = token
            r = requests.get("https://www.googleapis.com/drive/v3/files", params=params, timeout=60)
            if r.status_code != 200:
                log(f"  Could not read your Drive folder ({r.status_code}): {r.text[:300]}")
                log("  Check the folder is shared as 'Anyone with the link' and GDRIVE_API_KEY is correct.")
                return
            data = r.json()
            for f in data.get("files", []):
                kind = self._kind(f.get("name", ""), f.get("mimeType", ""))
                if kind:
                    self.items.append({"name": f["name"], "kind": kind, "id": f["id"]})
            token = data.get("nextPageToken")
            if not token:
                return

    def _fetch(self, item):
        if "path" in item:
            return item["path"]
        import requests
        ext = Path(item["name"]).suffix.lower() or (".mp4" if item["kind"] == "video" else ".jpg")
        path = self.cache / f"{item['id']}{ext}"
        if not path.exists():
            log(f"  downloading your clip '{item['name']}'")
            with requests.get(f"https://www.googleapis.com/drive/v3/files/{item['id']}",
                              params={"alt": "media", "key": self.api_key, "acknowledgeAbuse": "true",
                                      "supportsAllDrives": "true"},
                              stream=True, timeout=300) as r:
                r.raise_for_status()
                with open(path, "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
        item["path"] = path
        return path

    def _duration(self, path):
        if path not in self.durations:
            try:
                out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
                self.durations[path] = float(out.strip() or 0)
            except Exception:
                self.durations[path] = 0.0
        return self.durations[path]

    def _next(self):
        if not self.order:
            self.order = list(range(len(self.items)))
            random.shuffle(self.order)
            if len(self.order) > 1 and self.order[0] == self.last:
                self.order.append(self.order.pop(0))
        i = self.order.pop(0)
        self.last = i
        return self.items[i]

    def clips_for(self, query, seconds):
        """Returns [(path, use_seconds, start, is_image)] covering `seconds`."""
        plan, total, tries = [], 0.0, 0
        while total < seconds and tries < len(self.items) * 3 + 5:
            tries += 1
            item = self._next()
            try:
                path = self._fetch(item)
            except Exception as e:
                log(f"  could not download '{item['name']}': {e}")
                continue
            remaining = seconds - total + 0.5
            if item["kind"] == "image":
                use = min(random.uniform(6, 9), remaining)
                plan.append((path, max(use, 2.0), 0.0, True))
            else:
                d = self._duration(path)
                if d < 1.5:
                    continue
                use = min(random.uniform(7, 11), remaining, max(d - 0.3, 1.5))
                start = random.uniform(0, max(0.0, d - use - 0.2))
                plan.append((path, max(use, 1.5), start, False))
            total += plan[-1][1]
        return plan


GRADIENTS = [
    ("0x0f2027", "0x2c5364"), ("0x41295a", "0x2f0743"), ("0x1e3c72", "0x2a5298"),
    ("0x3a1c71", "0xd76d77"), ("0x134e5e", "0x71b280"), ("0x232526", "0x414345"),
]


# --------------------------------------------------------------------------
# 4. SUBTITLES (ASS) + RENDER
# --------------------------------------------------------------------------

def ass_time(t):
    t = max(0.0, t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def ass_text(s):
    return s.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def chunk_words(text, max_words=None, max_chars=None):
    max_words = max_words or CAP["words"]
    max_chars = max_chars or CAP["chars"]
    words = text.split()
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or len(" ".join(cur + [w])) > max_chars):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[,;:.!?]$", w) and len(cur) >= 4:
            chunks.append(cur)
            cur = []
    if cur:
        if chunks and len(cur) <= 2 and len(" ".join(chunks[-1] + cur)) <= max_chars + 6:
            chunks[-1] += cur
        else:
            chunks.append(cur)
    return [" ".join(c) for c in chunks]


def split_into(text, n):
    words = text.split()
    if n <= 1 or len(words) <= 1:
        return [text] + [""] * (n - 1)
    out, i = [], 0
    for k in range(n):
        j = round(len(words) * (k + 1) / n)
        out.append(" ".join(words[i:j]))
        i = j
    return out


def caption_cues(lines):
    """Splits each sentence into short on-screen cues timed by character share."""
    cues = []
    for ln in lines:
        es_chunks = chunk_words(ln["es"])
        en_chunks = split_into(ln["en"], len(es_chunks)) if ln["en"] else [""] * len(es_chunks)
        total_chars = sum(len(c) for c in es_chunks) or 1
        t = ln["start"]
        span = ln["end"] - ln["start"]
        for es, en in zip(es_chunks, en_chunks):
            d = span * len(es) / total_chars
            cues.append({"start": t, "end": t + d, "es": es, "en": en})
            t += d
    return cues


def write_ass(path, cues, english, font, channel, title=None, scene_end=None):
    # Captions sit ~70% down; English line ends at 75% (bottom 25% clear).
    es_margin = int(H * 0.25) + (46 if english else 0)
    en_margin = int(H * 0.25)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ES,{font},{CAP["es"]},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,3.4,1.5,2,{CAP["side"]},{CAP["side"]},{es_margin},1
Style: EN,{font},{CAP["en"]},&H0080E6FF,&H0080E6FF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,1,2.4,1,2,{CAP["side"] + 20},{CAP["side"] + 20},{en_margin},1
Style: TITLE,{font},{CAP["title"]},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4,2,5,{CAP["side"] + 20},{CAP["side"] + 20},0,1
Style: TITLEEN,{font},{CAP["title_en"]},&H0080E6FF,&H0080E6FF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,1,2.5,1,5,80,80,0,1
Style: BRAND,{font},24,&H50FFFFFF,&H50FFFFFF,&H64000000,&H00000000,-1,0,0,0,100,100,1,0,1,1.5,0,7,36,36,28,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    end_all = max([c["end"] for c in cues] + [scene_end or 1])
    if channel:
        ev.append(f"Dialogue: 2,{ass_time(0)},{ass_time(end_all + 5)},BRAND,,0,0,0,,{ass_text(channel)}")
    if title:
        es_t, en_t = title
        usable = W - 2 * (CAP["side"] + 20)
        es_lines = max(1, math.ceil(len(es_t) * CAP["title"] * 0.56 / usable))
        en_lines = max(1, math.ceil(len(en_t or "") * CAP["title_en"] * 0.52 / usable))
        es_y = int(H * CAP["title_y"])
        en_y = es_y + int(es_lines * CAP["title"] * 1.2 / 2 + en_lines * CAP["title_en"] * 1.2 / 2 + 24)
        ev.append(f"Dialogue: 3,{ass_time(0.2)},{ass_time(5.0)},TITLE,,0,0,0,,"
                  f"{{\\fad(600,500)\\pos({W // 2},{es_y})}}{ass_text(es_t)}")
        if english and en_t and en_t.strip().lower() != es_t.strip().lower():
            ev.append(f"Dialogue: 3,{ass_time(0.6)},{ass_time(5.0)},TITLEEN,,0,0,0,,"
                      f"{{\\fad(600,500)\\pos({W // 2},{en_y})}}{ass_text(en_t)}")
    for c in cues:
        ev.append(f"Dialogue: 1,{ass_time(c['start'])},{ass_time(c['end'])},ES,,0,0,0,,"
                  f"{{\\fad(120,80)}}{ass_text(c['es'])}")
        if english and c["en"]:
            ev.append(f"Dialogue: 1,{ass_time(c['start'])},{ass_time(c['end'])},EN,,0,0,0,,"
                      f"{{\\fad(120,80)}}{ass_text(c['en'])}")
    Path(path).write_text(head + "\n".join(ev) + "\n", encoding="utf-8")


def render_scene(scene, clips, out_mp4, ass_path, gradient, fontsdir):
    dur = scene["duration"]
    cmd = ["ffmpeg", "-y", "-v", "error"]
    filters = []
    if clips:
        for i, clip in enumerate(clips):
            path, use = clip[0], clip[1]
            start = clip[2] if len(clip) > 2 else 0.0
            is_image = clip[3] if len(clip) > 3 else False
            if is_image:
                frames = int(use * FPS) + 6
                cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{use + 0.2:.2f}", "-i", str(path)]
                filters.append(
                    f"[{i}:v]scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
                    f"zoompan=z='min(zoom+0.0006,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d={frames}:s={W}x{H}:fps={FPS},setsar=1,trim=0:{use:.3f},setpts=PTS-STARTPTS[v{i}]")
            else:
                if start > 0:
                    cmd += ["-ss", f"{start:.2f}"]
                cmd += ["-stream_loop", "-1", "-t", f"{use + 0.2:.2f}", "-i", str(path)]
                filters.append(
                    f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                    f"fps={FPS},setsar=1,trim=0:{use:.3f},setpts=PTS-STARTPTS[v{i}]")
        n = len(clips)
        filters.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[bgraw]")
        filters.append(f"[bgraw]tpad=stop_mode=clone:stop_duration={dur + 1:.2f},trim=0:{dur:.3f},"
                       f"setpts=PTS-STARTPTS[bg]")
        a_idx = n
    else:
        c0, c1 = gradient
        cmd += ["-f", "lavfi", "-i",
                f"gradients=s={W}x{H}:r={FPS}:c0={c0}:c1={c1}:speed=0.008:d={dur + 0.5:.2f}"]
        filters.append(f"[0:v]trim=0:{dur:.3f},setpts=PTS-STARTPTS,setsar=1[bg]")
        a_idx = 1
    cmd += ["-i", str(scene["wav"])]
    ass_esc = str(ass_path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    fd = str(fontsdir).replace(":", "\\:")
    shade = "eq=brightness=-0.06:saturation=0.92,drawbox=x=0:y=0:w=iw:h=ih:color=black@0.28:t=fill," if clips else ""
    filters.append(f"[bg]{shade}"
                   f"subtitles='{ass_esc}':fontsdir='{fd}',format=yuv420p[vout]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "[vout]", "-map", f"{a_idx}:a",
            "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-maxrate", "1500k", "-bufsize", "3000k", "-r", str(FPS), "-g", str(FPS * 2),
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
            "-video_track_timescale", "15360", str(out_mp4)]
    run(cmd)


# --------------------------------------------------------------------------
# 5. OUTPUT HELPERS
# --------------------------------------------------------------------------

def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"


def write_srt(path, cues, key):
    out, n = [], 0
    for c in cues:
        if not c[key]:
            continue
        n += 1
        out.append(f"{n}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c[key]}\n")
    Path(path).write_text("\n".join(out), encoding="utf-8")


def offline_chapter(index):
    base = [
        ("Hoy quiero hablarte directamente a ti, a la persona que sigue de pie a pesar de todo.",
         "Today I want to speak directly to you, the person still standing despite everything."),
        ("Sé que has cargado con más de lo que cualquiera imagina.",
         "I know you have carried more than anyone imagines."),
        ("Pero escucha bien: cada paso pequeño también cuenta, y hoy puedes dar uno más.",
         "But listen closely: every small step counts too, and today you can take one more."),
        ("Respira profundo, levanta la mirada y recuerda por qué empezaste.",
         "Breathe deeply, lift your eyes and remember why you started."),
    ]
    return [{"search": q, "sentences": [{"es": es, "en": en} for es, en in base]}
            for q in ("sunrise mountains", "woman walking beach")]


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Make a long Spanish motivational video in the cloud.")
    ap.add_argument("--topic", required=True)
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--voice", default="dalia", help="dalia, elvira, paloma, salome, elena or a full Edge voice name")
    ap.add_argument("--rate", default="-6%", help="speaking speed, e.g. -6%% (calmer) or +0%%")
    ap.add_argument("--english", default="true", help="burn English subtitles under the Spanish (true/false)")
    ap.add_argument("--backgrounds", default="stock", choices=["stock", "own", "mix"],
                    help="stock footage, your own clips (Drive folder), or a mix of both")
    ap.add_argument("--clips-folder", default="", help="link to a Google Drive folder shared as 'anyone with the link'")
    ap.add_argument("--clips-dir", default="", help="local folder of your own clips (testing)")
    ap.add_argument("--channel", default="", help="channel name shown small in the top-left corner")
    ap.add_argument("--format", default="horizontal", choices=["horizontal", "vertical"],
                    help="horizontal 16:9 (YouTube) or vertical 9:16 (Shorts, TikTok, Reels)")
    ap.add_argument("--font", default="Montserrat")
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--offline-test", action="store_true",
                    help="no internet: canned script, tone audio, gradient backgrounds")
    args = ap.parse_args()

    set_format(args.format == "vertical")
    english = str(args.english).lower() in ("1", "true", "yes", "y", "si", "sí")
    voice = VOICES.get(args.voice.lower(), args.voice)
    target = max(0.5, min(args.minutes, 180)) * 60
    out, work = Path(args.out), Path(args.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    scenes_dir = work / "scenes"
    scenes_dir.mkdir(exist_ok=True)
    fontsdir = Path(__file__).parent / "fonts"
    fontsdir.mkdir(exist_ok=True)

    pexels_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not args.offline_test and not available_writers():
        sys.exit("No script-writer key found. Add GROQ_API_KEY, OPENROUTER_API_KEY or GEMINI_API_KEY "
                 "under Settings > Secrets and variables > Actions.")
    if not args.offline_test:
        log("Script writers: " + ", ".join(p for p, _ in available_writers()))
    pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    pexels = None
    if args.backgrounds in ("stock", "mix") and not args.offline_test:
        pexels = StockFootage(work / "clips", pixabay_key, pexels_key) or None
    own = None
    if args.backgrounds in ("own", "mix"):
        own = OwnClips(work / "own", args.clips_folder or os.environ.get("CLIPS_FOLDER", ""),
                       os.environ.get("GDRIVE_API_KEY", "").strip(), args.clips_dir) or None
        if not own:
            log("Your clips folder is empty or unreadable" + (", using stock footage instead." if pexels or not args.offline_test else "."))
            if not pexels and not args.offline_test:
                pexels = StockFootage(work / "clips", pixabay_key, pexels_key) or None
    if pexels:
        log("Stock footage from: " + pexels.names())
    if not pexels and not own:
        log("No footage source: using animated gradient backgrounds.")

    n_planned = max(1, math.ceil(target / 60 / CHAPTER_MINUTES))
    if args.offline_test:
        outline = {"title_es": args.topic, "title_en": args.topic, "description_es": args.topic,
                   "chapters": [{"title_es": f"Capítulo {i + 1}"} for i in range(n_planned)]}
    else:
        log(f"Writing outline: {n_planned} chapters for {target / 60:.0f} minutes")
        outline = make_outline(args.topic, n_planned)
    log(f"Title: {outline.get('title_es')}")

    chapter_words = int(min(CHAPTER_MINUTES, target / 60) * WORDS_PER_MINUTE)
    scene_files, all_cues = [], []
    elapsed, ch_index, done_titles = 0.0, 0, []
    while elapsed < target * 0.97 and ch_index < n_planned + 6:
        remaining_min = (target - elapsed) / 60
        words = int(min(chapter_words, max(remaining_min, 0.6) * WORDS_PER_MINUTE))
        total_chapters = max(n_planned, ch_index + 1)
        if args.offline_test:
            paras = offline_chapter(ch_index)
        else:
            log(f"Chapter {ch_index + 1}: writing ~{words} words")
            paras = make_chapter(args.topic, outline, ch_index, total_chapters, done_titles, words)
            time.sleep(8)  # stay inside free-tier per-minute limits
        title_ch = (outline["chapters"][ch_index]["title_es"]
                    if ch_index < len(outline["chapters"]) else f"Extra {ch_index + 1}")
        done_titles.append(title_ch)

        log(f"Chapter {ch_index + 1}: voicing {sum(len(p['sentences']) for p in paras)} sentences")
        scenes = voice_paragraphs(paras, work, voice, args.rate, args.offline_test, f"c{ch_index:03d}")

        for si, sc in enumerate(scenes):
            idx = len(scene_files)
            source = None
            if own and pexels:
                source = own if idx % 2 == 0 else pexels
            else:
                source = own or pexels
            clips = source.clips_for(sc["search"], sc["duration"]) if source else []
            if source and not clips:
                log(f"  no footage for '{sc['search']}', using gradient")
            cues = caption_cues(sc["lines"])
            ass = work / f"scene_{idx:04d}.ass"
            title = (outline.get("title_es", args.topic), outline.get("title_en", "")) if idx == 0 else None
            write_ass(ass, cues, english, args.font, args.channel, title, sc["duration"])
            mp4 = scenes_dir / f"scene_{idx:04d}.mp4"
            render_scene(sc, clips, mp4, ass, GRADIENTS[idx % len(GRADIENTS)], fontsdir)
            scene_files.append(mp4)
            for c in cues:
                all_cues.append({**c, "start": c["start"] + elapsed, "end": c["end"] + elapsed})
            elapsed += sc["duration"]
            sc["wav"].unlink(missing_ok=True)
            ass.unlink(missing_ok=True)
            if source is pexels:
                for clip in clips:  # free disk space; stock clips are never reused
                    clip[0].unlink(missing_ok=True)
            log(f"  scene {idx + 1} done ({sc['duration']:.0f}s) - total {elapsed / 60:.1f} / {target / 60:.0f} min")
        ch_index += 1

    log("Joining scenes")
    lst = work / "scenes.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in scene_files))
    final = out / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-c", "copy", "-movflags", "+faststart", str(final)])
    for p in scene_files:
        p.unlink(missing_ok=True)

    write_srt(out / "subtitles_es.srt", all_cues, "es")
    write_srt(out / "subtitles_en.srt", all_cues, "en")
    (out / "youtube.txt").write_text(
        f"TITLE (ES): {outline.get('title_es', '')}\nTITLE (EN): {outline.get('title_en', '')}\n\n"
        f"DESCRIPTION:\n{outline.get('description_es', '')}\n", encoding="utf-8")
    size_mb = final.stat().st_size / 1e6
    log(f"Done: {final} - {elapsed / 60:.1f} min, {size_mb:.0f} MB")
    summary = {"title_es": outline.get("title_es"), "title_en": outline.get("title_en"),
               "format": args.format,
               "minutes": round(elapsed / 60, 1), "size_mb": round(size_mb)}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

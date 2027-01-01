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
import queue
import threading
from concurrent.futures import ThreadPoolExecutor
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
# Caption sizes (main language line, subtitle line, title). Bigger than before;
# --text-size scales them further.
CAP = {"es": 58, "en": 40, "title": 66, "title_en": 38, "words": 7, "chars": 40, "side": 60,
       "title_y": 0.28, "title_en_y": 0.42}
TEXT_SCALES = {"normal": 1.0, "large": 1.2, "xlarge": 1.4}
# "classic": calm narration over 7-11 s clips. "dynamic": punchy lines, a new
# shot every 2-4 s, glitch transitions, kinetic text and a cinematic grade.
STYLE = {"dynamic": False}


def plain(s):
    """Text without the *key word* markers used by the dynamic style."""
    return re.sub(r"\s+", " ", (s or "").replace("*", "")).strip()


def set_format(vertical, text_size="normal"):
    """Switch between 16:9 (1280x720) and 9:16 (720x1280) and apply the text size."""
    global W, H, VERTICAL
    VERTICAL = vertical
    if vertical:
        W, H = 720, 1280
        CAP.update({"es": 52, "en": 38, "title": 58, "title_en": 34, "words": 5, "chars": 22, "side": 40,
                    "title_y": 0.24, "title_en_y": 0.40})
    k = TEXT_SCALES.get(text_size, 1.0)
    for key in ("es", "en"):
        CAP[key] = int(round(CAP[key] * k))
    for key in ("title", "title_en"):  # titles grow less, they are already big
        CAP[key] = int(round(CAP[key] * (1 + (k - 1) / 2)))
    # how many characters fit on one caption line at this size (bold font ~0.6 x size per char)
    usable = W - 2 * CAP["side"]
    CAP["chars"] = max(12, min(40, int(usable / (CAP["es"] * 0.62))))
    CAP["words"] = max(3, min(7, CAP["chars"] // 4))


SAMPLE_RATE = 24000
SESSION_GAPS = {}
ENC = {"crf": "24", "maxrate": "1500k", "bufsize": "3000k"}  # video quality; config keys crf/maxrate/bufsize can lower it (small files)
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

LANGUAGES = {
    "es": "Spanish (neutral Latin American)", "en": "English", "fr": "French",
    "pt": "Portuguese (Brazilian)", "de": "German", "it": "Italian",
}
# Free Edge neural voices (female), first one per language is the default.
VOICES = {
    "dalia": "es-MX-DaliaNeural", "paloma": "es-US-PalomaNeural", "elvira": "es-ES-ElviraNeural",
    "salome": "es-CO-SalomeNeural", "elena": "es-AR-ElenaNeural",
    "jenny": "en-US-JennyNeural", "aria": "en-US-AriaNeural", "sonia": "en-GB-SoniaNeural",
    "ezinne": "en-NG-EzinneNeural", "natasha": "en-AU-NatashaNeural",
    "denise": "fr-FR-DeniseNeural", "sylvie": "fr-CA-SylvieNeural",
    "francisca": "pt-BR-FranciscaNeural", "raquel": "pt-PT-RaquelNeural",
    "katja": "de-DE-KatjaNeural", "elsa": "it-IT-ElsaNeural",
}
DEFAULT_VOICE = {"es": "dalia", "en": "jenny", "fr": "denise", "pt": "francisca", "de": "katja", "it": "elsa"}

# More languages (free Edge neural voices), also used by make_lesson.py
LANGUAGES.update({
    "ja": "Japanese", "ko": "Korean", "zh": "Chinese (Mandarin)", "ar": "Arabic", "hi": "Hindi",
    "ru": "Russian", "tr": "Turkish", "id": "Indonesian", "nl": "Dutch", "sw": "Swahili",
    "pl": "Polish", "vi": "Vietnamese", "th": "Thai",
})
VOICES.update({
    "nanami": "ja-JP-NanamiNeural", "sunhi": "ko-KR-SunHiNeural", "xiaoxiao": "zh-CN-XiaoxiaoNeural",
    "zariyah": "ar-SA-ZariyahNeural", "swara": "hi-IN-SwaraNeural", "svetlana": "ru-RU-SvetlanaNeural",
    "emel": "tr-TR-EmelNeural", "gadis": "id-ID-GadisNeural", "colette": "nl-NL-ColetteNeural",
    "zuri": "sw-KE-ZuriNeural", "zofia": "pl-PL-ZofiaNeural", "hoaimy": "vi-VN-HoaiMyNeural",
    "premwadee": "th-TH-PremwadeeNeural",
})
DEFAULT_VOICE.update({"ja": "nanami", "ko": "sunhi", "zh": "xiaoxiao", "ar": "zariyah", "hi": "swara",
                      "ru": "svetlana", "tr": "emel", "id": "gadis", "nl": "colette", "sw": "zuri",
                      "pl": "zofia", "vi": "hoaimy", "th": "premwadee"})
# Male voices (free Edge neural voices)
VOICES.update({
    "jorge": "es-MX-JorgeNeural", "alonso": "es-US-AlonsoNeural", "alvaro": "es-ES-AlvaroNeural",
    "gonzalo": "es-CO-GonzaloNeural", "tomas": "es-AR-TomasNeural",
    "guy": "en-US-GuyNeural", "andrew": "en-US-AndrewNeural", "ryan": "en-GB-RyanNeural",
    "abeo": "en-NG-AbeoNeural", "william": "en-AU-WilliamNeural",
    "henri": "fr-FR-HenriNeural", "antoine": "fr-CA-AntoineNeural",
    "antonio": "pt-BR-AntonioNeural", "duarte": "pt-PT-DuarteNeural",
    "conrad": "de-DE-ConradNeural", "diego": "it-IT-DiegoNeural",
    "keita": "ja-JP-KeitaNeural", "injoon": "ko-KR-InJoonNeural", "yunxi": "zh-CN-YunxiNeural",
    "hamed": "ar-SA-HamedNeural", "madhur": "hi-IN-MadhurNeural", "dmitry": "ru-RU-DmitryNeural",
    "ahmet": "tr-TR-AhmetNeural", "ardi": "id-ID-ArdiNeural", "maarten": "nl-NL-MaartenNeural",
    "rafiki": "sw-KE-RafikiNeural", "marek": "pl-PL-MarekNeural", "namminh": "vi-VN-NamMinhNeural",
    "niwat": "th-TH-NiwatNeural",
})
LANG = {"main": "es", "sub": "en"}  # set in main()


def lang_name(code):
    return LANGUAGES.get(code, code)


def pick_voice(choice, lang):
    choice = (choice or "").strip()
    if not choice or choice.lower() == "auto":
        return VOICES[DEFAULT_VOICE.get(lang, "jenny")]
    full = VOICES.get(choice.lower(), choice)
    if not full.lower().startswith(lang + "-"):
        log(f"Voice '{choice}' does not speak {lang_name(lang)}; using {DEFAULT_VOICE.get(lang)} instead.")
        return VOICES[DEFAULT_VOICE.get(lang, "jenny")]
    return full


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run(cmd, quiet=True, timeout=600):
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Command took too long (over {timeout // 60} min): {' '.join(cmd[:6])} ...")
    if res.returncode != 0:
        tail = (res.stderr or "").strip()[-600:]
        log(f"ffmpeg stopped with code {res.returncode}. {tail or '(no message: the machine may have run out of memory)'}")
        raise RuntimeError(f"Command failed (code {res.returncode}): {' '.join(cmd[:6])} ...")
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


def style():
    if STYLE["dynamic"]:
        return (f"Write in {lang_name(LANG['main'])}. Style: high-energy motivational speech, like a coach talking "
                "straight to the viewer (second person, informal). Short punchy sentences of 4 to 12 words, many "
                "of them commands or bold statements (e.g. 'You are a lion.' 'Stop hiding your strength.'). Vary "
                "the rhythm, repeat key phrases for power. In every sentence wrap the ONE most powerful word (or "
                "two-word phrase) in *asterisks*, e.g. 'Eres una *leona*.' No emojis, lists, headings or stage "
                "directions. No medical or financial promises.")
    return (f"Write in {lang_name(LANG['main'])}. Style: motivational, warm, personal, speaking directly to "
            "the viewer (second person, informal), clear sentences of 8 to 22 words, calm rhythm made for "
            "listening. No emojis, lists, headings or stage directions. No medical or financial promises.")


def sub_rule():
    if LANG["sub"] and LANG["sub"] != LANG["main"]:
        return f'"sub" is a natural {lang_name(LANG["sub"])} translation of "text".'
    return '"sub" must be an empty string.'


def make_outline(topic, n_chapters):
    prompt = f"""You are the scriptwriter for a motivational YouTube channel. The video is in {lang_name(LANG['main'])}.
Video topic: "{topic}".
Plan a long video with {n_chapters} chapters (about {CHAPTER_MINUTES} narrated minutes each).
Return ONLY JSON in this shape:
{{"title": "catchy YouTube title in {lang_name(LANG['main'])} (max 90 characters)",
  "title_sub": "the title translated to {lang_name(LANG['sub'] or LANG['main'])}",
  "description": "YouTube description in {lang_name(LANG['main'])}, 3 to 5 sentences, 5 hashtags at the end",
  "chapters": [{{"title": "...", "idea": "what this chapter covers, one sentence"}}]}}
The chapters should move like a journey: from pain or doubt, to understanding, to action, to hope. {style()}"""
    data = ai_json(prompt)
    chapters = data.get("chapters") or []
    if not chapters:
        raise RuntimeError("The AI returned an empty outline")
    return {"title_es": data.get("title") or data.get("title_es") or topic,
            "title_en": data.get("title_sub") or data.get("title_en") or "",
            "description_es": data.get("description") or data.get("description_es") or "",
            "chapters": [{"title_es": c.get("title") or c.get("title_es") or f"Chapter {i + 1}",
                          "idea": c.get("idea", "")} for i, c in enumerate(chapters)]}


def make_chapter(topic, outline, index, total, done_titles, words):
    ch = outline["chapters"][index] if index < len(outline["chapters"]) else None
    if ch:
        focus = f'chapter {index + 1} of {total}: "{ch["title_es"]}" - {ch.get("idea", "")}'
    else:
        focus = f"bonus chapter {index + 1}: a fresh reflection on the topic, different from the chapters already written."
    is_first = index == 0
    is_last = index >= total - 1
    prompt = f"""You are the scriptwriter for a motivational YouTube channel. The narration is in {lang_name(LANG['main'])}.
Video topic: "{topic}". Title: "{outline.get('title_es', topic)}".
Chapters already written: {json.dumps(done_titles, ensure_ascii=False)}.
Now write {focus}
Length: about {words} words of narration, in {"6 to 9 paragraphs of 6 to 10 short sentences" if STYLE["dynamic"] else "5 to 7 paragraphs of 4 to 7 sentences"}. Do not write more than that.
{"Open with a strong hook in the first sentence that makes the viewer stay." if is_first else "Continue naturally: do not greet again and do not repeat earlier ideas."}
{"End with a powerful close, a blessing or wish of hope, and invite viewers to subscribe and to write AMEN or I CAN (in the narration language) in the comments." if is_last else "Do not say goodbye yet."}
{style()}
For each paragraph also give "search": 2 to 4 ENGLISH words describing a matching stock video shot ({"a confident woman: portrait, close-up, city at night, gym, beach, office, running" if STYLE["dynamic"] else "landscapes, people, nature, city, light"}; no text or logos), e.g. {'"confident woman portrait", "woman city night", "woman workout gym"' if STYLE["dynamic"] else '"sunrise over mountains", "woman walking on beach", "rain on window"'}.
{sub_rule()}
Return ONLY JSON:
{{"paragraphs": [{{"search": "...", "sentences": [{{"text": "sentence in {lang_name(LANG['main'])}", "sub": "..."}}]}}]}}"""
    data = ai_json(prompt)
    paras = []
    for p in (data.get("paragraphs") or [] if isinstance(data, dict) else []):
        sents = []
        if not isinstance(p, dict):
            continue
        for x in p.get("sentences") or []:
            if isinstance(x, str):
                x = {"text": x}
            if not isinstance(x, dict):
                continue
            text = as_text(x.get("text") or x.get("es"))
            sub = plain(as_text(x.get("sub") or x.get("en")))
            if text:
                sents.append({"es": text, "en": sub if LANG["sub"] and LANG["sub"] != LANG["main"] else ""})
        if sents:
            paras.append({"search": as_text(p.get("search")) or "inspiring nature", "sentences": sents})
    if not paras:
        raise RuntimeError(f"The AI returned no paragraphs for chapter {index + 1}")
    return trim_to_words(paras, words)


def as_text(v):
    """AI models sometimes return a list or number where a string is expected."""
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return " ".join(as_text(x) for x in v).strip()
    if isinstance(v, dict):
        return " ".join(as_text(x) for x in v.values()).strip()
    return str(v).strip()


def count_words(paras):
    return sum(len(plain(x["es"]).split()) for p in paras for x in p["sentences"])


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
# Drafts: the written script as editable text (the app lets the user fix it first)
# --------------------------------------------------------------------------

def unpack_text(t):
    """The app sends long drafts gzip+base64 compressed as 'gz:<data>'."""
    if isinstance(t, str) and t.startswith("gz:"):
        import base64
        import gzip
        return gzip.decompress(base64.b64decode(t[3:])).decode("utf-8")
    if isinstance(t, str) and t.startswith("repo:"):   # long scripts live in the repository
        return Path(t[5:]).read_text(encoding="utf-8")
    return t



def _ts(sec):
    sec = int(round(sec)); h, m, sc = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{sc:02d}" if h else f"{m}:{sc:02d}"


def build_description(outline, chapter_titles, starts, channel):
    """Full YouTube description in the user's standard style (Spanish): emoji headline, intro, what you will learn,
    call to comment/like/subscribe, timestamped chapters (real times), closing paragraph, hashtags, tags line."""
    title = str(outline.get("title_es", "")).strip() or "God & I"
    intro = " ".join(str(outline.get("description_es", "")).split())
    chan = (channel or "God & I").strip()
    emo = ["🎯", "💡", "🔥", "🌅", "🙌", "🕊️", "💪", "✨"]
    words = [w for w in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{5,}", title)]
    tags = ["motivación", "superación personal", "motivación en español", "crecimiento personal", "reflexión", "mentalidad",
            "vida", "Motívate y Avanza"]
    seen, tg = set(), []
    for t in tags:
        if t.lower() not in seen:
            seen.add(t.lower()); tg.append(t)
    hashtags = ["#MotívateyAvanza", "#Motivación", "#SuperaciónPersonal", "#MotivaciónDiaria", "#Reflexión"]
    L = [f"🔥 {title.upper()} 🔥", ""]
    L.append(intro or f"Un mensaje para ti, de parte de {chan}.")
    L.append("Quédate hasta el final, porque hay algo aquí que puede cambiar tu forma de ver este momento de tu vida.")
    L.append("")
    if chapter_titles:
        L.append("📌 En este video descubrirás:")
        for t in chapter_titles[:8]:
            L.append(f"✅ {t}")
        L.append("")
    L += [f"💬 Cuéntame en los comentarios: ¿qué parte de este mensaje necesitabas escuchar hoy?",
          "👍 Dale like si te ayudó y compártelo con alguien que lo necesite.",
          f"🔔 Subscribe to {chan} and be amongst the Saved. Turn on the bell so you never miss the next video.", ""]
    if len(chapter_titles) >= 3 and len(starts) == len(chapter_titles) and all(b - a >= 10 for a, b in zip(starts, starts[1:])):
        L.append("⏱️ CAPÍTULOS")
        for i, (t, st) in enumerate(zip(chapter_titles, starts)):
            L.append(f"{_ts(0 if i == 0 else st)} {emo[i % len(emo)]} {t}")
        L.append("")
    L += ["No estás solo ni sola en este camino. Cada día que decides seguir adelante es una victoria, aunque nadie la vea.",
          "Gracias por dedicarme estos minutos. Nos vemos en el próximo video. ¡Sigue avanzando!", "",
          " ".join(hashtags), "", "Etiquetas: " + ", ".join(tg[:14])]
    return "\n".join(L)


def draft_to_text(outline, chapters):
    L = ["# Edit anything. Each chapter has paragraphs. The ~ line gives 2-4 ENGLISH words for the footage of that paragraph.",
         "# Each sentence is one line:  spoken sentence | translated caption  (the part after | is the second subtitle line).",
         f"TITLE: {outline.get('title_es', '')}", f"TITLE_SUB: {outline.get('title_en', '')}",
         f"DESCRIPTION: {' '.join(str(outline.get('description_es', '')).split())}", ""]
    for i, (title, paras) in enumerate(chapters, 1):
        L.append(f"== {i}: {title}")
        for p in paras:
            L.append(f"~ {p['search']}")
            for x in p["sentences"]:
                L.append(f"{x['es']} | {x['en']}".rstrip(" |") if x.get("en") else x["es"])
            L.append("")
    return "\n".join(L).strip() + "\n"


def text_to_draft(text):
    outline = {"title_es": "", "title_en": "", "description_es": "", "chapters": []}
    chapters, cur, para = [], None, None
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#"):
            para = None if not ln else para
            continue
        m = re.match(r"^==\s*\d*\s*[:.)]?\s*(.*)", ln)
        if m:
            cur = (m.group(1).strip() or f"Chapter {len(chapters) + 1}", [])
            chapters.append(cur)
            para = None
            continue
        if cur is None:
            k, _, v = ln.partition(":")
            k = k.strip().upper()
            if k == "TITLE":
                outline["title_es"] = v.strip()
            elif k == "TITLE_SUB":
                outline["title_en"] = v.strip()
            elif k == "DESCRIPTION":
                outline["description_es"] = v.strip()
            elif k == "THUMB":   # THUMB: small top words | BIG HEADLINE (use / to break lines) | optional tag
                outline["thumb"] = v.strip()
            continue
        if ln.startswith("~"):
            para = {"search": ln[1:].strip() or "inspiring nature", "sentences": []}
            cur[1].append(para)
            continue
        if para is None:
            para = {"search": "inspiring nature", "sentences": []}
            cur[1].append(para)
        a, _, b = ln.partition(" | ")
        para["sentences"].append({"es": a.strip(), "en": b.strip() if LANG["sub"] and LANG["sub"] != LANG["main"] else ""})
    chapters = [(t, [p for p in ps if p["sentences"]]) for t, ps in chapters]
    chapters = [(t, ps) for t, ps in chapters if ps]
    if not chapters:
        raise RuntimeError("the draft has no chapters (each chapter starts with a line like: == 1: Title)")
    outline["chapters"] = [{"title_es": t, "idea": ""} for t, _ in chapters]
    return outline, chapters


# --------------------------------------------------------------------------
# 2. VOICE (Edge TTS), sentence by sentence
# --------------------------------------------------------------------------

async def _tts_one(text, voice, rate, out_mp3, sem, words_json=None):
    import edge_tts
    async with sem:
        for attempt in range(6):
            try:
                try:
                    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
                except TypeError:
                    comm = edge_tts.Communicate(text, voice, rate=rate)
                audio, events = bytearray(), []
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        audio += chunk["data"]
                    elif chunk["type"] == "WordBoundary":
                        events.append([chunk.get("text", ""), chunk["offset"] / 1e7, (chunk["offset"] + chunk["duration"]) / 1e7])
                if len(audio) > 500:
                    Path(out_mp3).write_bytes(bytes(audio))
                    if words_json is not None:
                        Path(words_json).write_text(json.dumps(events), encoding="utf-8")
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
            jobs.append((pi, si, plain(s["es"]), sent_dir / f"{tag}_{pi:02d}_{si:02d}"))

    if offline:
        for _, _, text, base in jobs:
            synth_tone_wav(text, base.with_suffix(".wav"))
    else:
        async def go():
            sem = asyncio.Semaphore(6)
            await asyncio.gather(*[_tts_one(t, voice, rate, b.with_suffix(".mp3"), sem, b.with_suffix(".words.json")) for _, _, t, b in jobs])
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
            wj = wav_path.with_suffix(".words.json")
            try:
                wev = json.loads(wj.read_text(encoding="utf-8")) if wj.exists() else []
            except Exception:
                wev = []
            wj.unlink(missing_ok=True)
            timings.append({"es": s["es"], "en": s["en"], "start": start, "end": end,
                            "wordev": [[w, start + a, start + b] for w, a, b in wev]})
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
            params = {"key": key, "q": query[:100], "video_type": "film", "safesearch": "true",
                      "per_page": 50, "page": page}
            if query in self.POOL_QUERIES:
                params["category"] = "people"  # keeps the dynamic pool on people, not animals or plants
            r = self._get(name, "https://pixabay.com/api/videos/", params=params)
            for v in (r.json().get("hits", []) if r else []):
                files = v.get("videos", {})
                pick = None
                sizes = ("small", "medium", "tiny") if (STYLE["dynamic"] or not VERTICAL) else ("medium", "large", "small")
                need = 700 if (STYLE["dynamic"] or not VERTICAL) else 1000
                for size in sizes:
                    f = files.get(size) or {}
                    if f.get("url") and min(f.get("width") or 0, f.get("height") or 0) >= need:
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


    # ---- dynamic style: a reusable pool of shots, many short cuts from each clip
    POOL_QUERIES = [
        "confident woman portrait", "woman looking at camera", "woman close up face", "businesswoman city night",
        "woman city night", "woman gym workout", "woman boxing training", "woman running sunrise",
        "woman beach sunset", "woman walking city", "strong woman", "woman smiling portrait",
        "african woman portrait", "latina woman portrait", "woman mountain top", "woman office confident",
        "woman wind hair", "woman rain city", "athlete woman", "woman portrait night",
    ]
    POOL_MAX = 140

    def _pool_grow(self, n):
        import requests
        if not hasattr(self, "pool"):
            self.pool, self.pool_q, self.pool_page, self.recent = [], 0, {}, []
        added, tries = 0, 0
        while added < n and len(self.pool) < self.POOL_MAX and tries < 12:
            tries += 1
            q = self.POOL_QUERIES[self.pool_q % len(self.POOL_QUERIES)]
            self.pool_q += 1
            page = self.pool_page.get(q, 1)
            items = []
            for name, key in self.sources:
                items += self._search(name, key, q, page)
            if self.pool_q % len(self.POOL_QUERIES) == 0:
                for k in list(self.pool_page):
                    self.pool_page[k] = self.pool_page[k] % 3 + 1
            random.shuffle(items)
            items.sort(key=lambda v: not v.get("fit", True))
            got = 0
            for v in items:
                if got >= 2 or added >= n:
                    break
                if v["id"] in self.used or float(v["duration"]) < 4 or not v.get("fit", True):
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
                self.pool.append((path, float(v["duration"])))
                added += 1
                got += 1
        return added

    def shot(self, seconds, query=""):
        """(path, start, seconds, is_image) for one short cut; the pool keeps growing early on."""
        if not hasattr(self, "pool") or len(self.pool) < 24:
            self._pool_grow(6)
        elif len(self.pool) < self.POOL_MAX and random.random() < 0.18:
            self._pool_grow(1)
        if not self.pool:
            return None
        recent = set(self.recent[-min(len(self.pool) - 1, 18):]) if len(self.pool) > 1 else set()
        choices = [i for i in range(len(self.pool)) if i not in recent] or list(range(len(self.pool)))
        i = random.choice(choices)
        self.recent.append(i)
        path, dur = self.pool[i]
        use = min(seconds, max(dur - 0.4, 1.0))
        start = random.uniform(0, max(0.0, dur - use - 0.3))
        return (path, start, use, False)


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

    @staticmethod
    def _words(text):
        return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1}

    def _match(self, query):
        """Items whose file name shares words with the paragraph's footage words (best overlap first).
        Name a screenshot 'league-table.png' and tag a paragraph '~ league table' to show exactly that one."""
        q = self._words(query or "")
        if not q:
            return None
        best, top = [], 0
        for it in self.items:
            n = len(q & self._words(Path(it["name"]).stem))
            if n > top:
                best, top = [it], n
            elif n == top and n > 0:
                best.append(it)
        return random.choice(best) if best else None

    def _next(self, query=""):
        m = self._match(query)
        if m is not None:
            self.last = self.items.index(m)
            return m
        if not self.order:
            self.order = list(range(len(self.items)))
            random.shuffle(self.order)
            if len(self.order) > 1 and self.order[0] == self.last:
                self.order.append(self.order.pop(0))
        i = self.order.pop(0)
        self.last = i
        return self.items[i]

    def shot(self, seconds, query=""):
        for _ in range(len(self.items) + 2):
            item = self._next(query)
            try:
                path = self._fetch(item)
            except Exception as e:
                log(f"  could not download '{item['name']}': {e}")
                continue
            if item["kind"] == "image":
                return (path, 0.0, seconds, True)
            d = self._duration(path)
            if d < 1.0:
                continue
            use = min(seconds, max(d - 0.3, 1.0))
            return (path, random.uniform(0, max(0.0, d - use - 0.2)), use, False)
        return None

    def clips_for(self, query, seconds):
        """Returns [(path, use_seconds, start, is_image)] covering `seconds`."""
        plan, total, tries = [], 0.0, 0
        while total < seconds and tries < len(self.items) * 3 + 5:
            tries += 1
            item = self._next(query)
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
        es_chunks = chunk_words(plain(ln["es"]))
        en_chunks = split_into(ln["en"], len(es_chunks)) if ln["en"] else [""] * len(es_chunks)
        total_chars = sum(len(c) for c in es_chunks) or 1
        t = ln["start"]
        span = ln["end"] - ln["start"]
        for es, en in zip(es_chunks, en_chunks):
            d = span * len(es) / total_chars
            cues.append({"start": t, "end": t + d, "es": es, "en": en})
            t += d
    return cues



# --------------------------------------------------------------------------
# Standard "split" layout: portrait left, word-by-word karaoke subtitles right
# --------------------------------------------------------------------------
KARA_YELLOW = "&H0000DDFF&"
KARA_CYAN = "&H00FFE500&"


def split_geometry():
    """(portrait box, text box) as (x, y, w, h) for the current format."""
    if VERTICAL:
        return (0, int(H * 0.18), int(W * 0.46), int(H * 0.58)), (int(W * 0.47), int(H * 0.20), int(W * 0.51), int(H * 0.55))
    return (0, 0, int(W * 0.40), H), (int(W * 0.44), int(H * 0.14), int(W * 0.53), int(H * 0.72))


def kara_words(ln, use_en):
    """Words of one sentence with start/end times (and key flag). Timing comes from the voice's word marks
    when the shown text is the spoken text; otherwise it is spread by character share."""
    spoken = plain(ln["es"])
    shown = ln["en"] if (use_en and ln["en"]) else ln["es"]
    toks = shown.split()
    if not toks:
        return []
    flags = [bool(re.match(r"^\W*\*.+?\*\W*$", t)) for t in toks]
    clean = [t.replace("*", "") for t in toks]
    t0, t1 = ln["start"], ln["end"]
    ev = ln.get("wordev") or []
    same = clean and plain(" ".join(clean)).split() == spoken.split()
    out = []
    if same and ev:
        # character position of each event inside the spoken text
        pos, marks = 0, []
        low = spoken.lower()
        for w, a, b in ev:
            k = low.find(str(w).lower().strip(), pos) if str(w).strip() else -1
            if k < 0:
                continue
            marks.append((k, k + len(str(w).strip()), a, b))
            pos = k + len(str(w).strip())
        if marks:
            cur = 0
            for tk, fl, raw in zip(clean, flags, toks):
                a_ch = spoken.find(tk, cur) if tk else cur
                if a_ch < 0:
                    a_ch = cur
                cur = a_ch + len(tk)
                st = None
                for ms, me, a, b in marks:
                    if me > a_ch:
                        st = a if a_ch <= ms else a + (b - a) * (a_ch - ms) / max(1, me - ms)
                        break
                out.append([tk, st if st is not None else t1, None, fl])
            if all(o[1] is not None for o in out):
                for i, o in enumerate(out):
                    o[2] = out[i + 1][1] if i + 1 < len(out) else min(t1 + 0.1, o[1] + 1.2)
                return [tuple(o) for o in out]
    starts = [e[1] for e in ev if str(e[0]).strip()] if ev else []
    if len(starts) >= 2:   # different language shown: follow the spoken words' rhythm by position
        n, m = len(clean), len(starts)
        ts = []
        for j in range(n):
            pos = j * m / n
            i0 = min(int(pos), m - 1)
            i1 = min(i0 + 1, m - 1)
            fr = pos - i0
            ts.append(starts[i0] + fr * (starts[i1] - starts[i0]) if i1 != i0 else starts[i0])
        for j, (tk, fl) in enumerate(zip(clean, flags)):
            en_t = ts[j + 1] if j + 1 < n else min(t1 + 0.1, ts[j] + 1.2)
            out.append((tk, ts[j], en_t, fl))
        return out
    total = sum(len(t) + 1 for t in clean)
    t = t0
    for tk, fl in zip(clean, flags):
        d = (t1 - t0) * (len(tk) + 1) / total
        out.append((tk, t, t + d, fl))
        t += d
    return out


def write_ass_karaoke(path, lines, font, channel, scene_end, use_en, title=None):
    """One ASS event per word: the whole chunk stays on screen, the spoken word is yellow (key words cyan)."""
    (px, py, pw, ph), (tx, ty, tw, th) = split_geometry()
    fs = int(tw / (5.6 if VERTICAL else 7.0))
    fs = max(30, min(fs, 96))
    per_line = max(2, int(tw / (fs * 0.55)))
    max_chunk_chars = per_line * (4 if VERTICAL else 3)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: KARA,{font},{fs},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,4,2,4,{tx},{W - tx - tw},0,1
Style: BRAND,{font},24,&H50FFFFFF,&H50FFFFFF,&H64000000,&H00000000,-1,0,0,0,100,100,1,0,1,1.5,0,7,36,36,28,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if channel:
        ev.append(f"Dialogue: 2,{ass_time(0)},{ass_time(scene_end + 5)},BRAND,,0,0,0,,{ass_text(channel)}")
    words = []
    for ln in lines:
        words += kara_words(ln, use_en)
    # group into chunks: break at sentence-ish punctuation or when the box is full
    chunks, cur, chars = [], [], 0
    for w in words:
        cur.append(w)
        chars += len(w[0]) + 1
        if chars >= max_chunk_chars or re.search(r"[.!?]$", w[0]) or (chars > max_chunk_chars * 0.6 and re.search(r"[,;:]$", w[0])):
            chunks.append(cur)
            cur, chars = [], 0
    if cur:
        chunks.append(cur)
    cy = ty + th // 2
    for ci, ch in enumerate(chunks):
        for wi, (tk, st, en, fl) in enumerate(ch):
            end = ch[wi + 1][1] if wi + 1 < len(ch) else min(en + 0.35, chunks[ci + 1][0][1] if ci + 1 < len(chunks) else en + 0.35)
            if end <= st:
                end = st + 0.05
            parts = []
            for wj, (t2, _, _, f2) in enumerate(ch):
                if wj == wi:
                    col = KARA_CYAN if f2 else KARA_YELLOW
                    parts.append(f"{{\\c{col}}}{ass_text(t2)}{{\\c&H00FFFFFF&}}")
                else:
                    parts.append(ass_text(t2))
            ev.append(f"Dialogue: 1,{ass_time(st)},{ass_time(end)},KARA,,0,0,0,,{{\\an4\\q0\\pos({tx},{cy})}}" + " ".join(parts))
    Path(path).write_text(head + "\n".join(ev) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# "prayer" layout: calm footage, title on top, prayer text in a rounded panel
# --------------------------------------------------------------------------
PRAYER_FONT = "DejaVu Serif"


def prayer_geometry():
    """panel (x, y, w, h), title y, icon centre y, icon size, brand y"""
    if VERTICAL:
        return (int(W * 0.07), int(H * 0.27), int(W * 0.86), int(H * 0.42)), int(H * 0.225), int(H * 0.115), int(W * 0.17), int(H * 0.935)
    return (int(W * 0.08), int(H * 0.26), int(W * 0.84), int(H * 0.46)), int(H * 0.12), int(H * 0.84), int(H * 0.15), int(H * 0.955)


def make_prayer_icon(photo, out_png):
    """Small round picture under the text panel (transparent full-frame overlay)."""
    from PIL import Image, ImageDraw
    _, _, cy, size, _ = prayer_geometry()
    img = Image.open(photo).convert("RGBA")
    r = max(size / img.width, size / img.height)
    img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
    img = img.crop(((img.width - size) // 2, (img.height - size) // 2, (img.width - size) // 2 + size, (img.height - size) // 2 + size))
    big = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(big).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    mask = big.resize((size, size), Image.LANCZOS)
    ring = Image.new("RGBA", (size + 8, size + 8), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse((0, 0, size + 7, size + 7), fill=(255, 255, 255, 235))
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.alpha_composite(ring, (W // 2 - size // 2 - 4, cy - size // 2 - 4))
    canvas.paste(img.convert("RGB"), (W // 2 - size // 2, cy - size // 2), mask)
    canvas.save(out_png)


def write_ass_prayer(path, lines, channel, scene_end, use_en, title=None):
    (bx, by, bw, bh), title_y, icon_y, icon_size, brand_y = prayer_geometry()
    pad = int(bw * 0.06)
    fs = int((bw - 2 * pad) / (13.5 if VERTICAL else 22))
    fs = max(26, fs)
    per_line = max(8, int((bw - 2 * pad) / (fs * 0.56)))
    max_lines = max(3, int((bh - 2 * pad) / (fs * 1.35)))
    max_chars = per_line * max_lines
    tfs = int(fs * (0.95 if VERTICAL else 0.9))
    r = int(min(bw, bh) * 0.08)
    x0, y0, x1, y1 = bx, by, bx + bw, by + bh
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: PRAY,{PRAYER_FONT},{fs},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,-1,0,0,100,100,0,0,1,3,2,5,{bx + pad},{W - bx - bw + pad},0,1
Style: TITLE,{PRAYER_FONT},{tfs},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,-1,0,0,100,100,0,0,1,3,2,5,{int(W * 0.06)},{int(W * 0.06)},0,1
Style: ENSUB,{PRAYER_FONT},{int(fs * 0.62)},&H0000E6FF,&H00FFFFFF,&H00000000,&H96000000,-1,-1,0,0,100,100,0,0,1,3,2,8,{int(W * 0.08)},{int(W * 0.08)},0,1
Style: BRAND,{PRAYER_FONT},{int(fs * 0.5)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,-1,0,0,100,100,0,0,1,1.5,1,5,20,20,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    end_all = ass_time(scene_end + 5)
    ev = []
    # soft overall dark tint, then the rounded panel
    ev.append(f"Dialogue: 0,{ass_time(0)},{end_all},PRAY,,0,0,0,,{{\\p1\\an7\\pos(0,0)\\1c&H000000&\\1a&HF4&\\bord0\\shad0}}m 0 0 l {W} 0 {W} {H} 0 {H}{{\\p0}}")
    path_d = (f"m {x0 + r} {y0} l {x1 - r} {y0} b {x1} {y0} {x1} {y0} {x1} {y0 + r} l {x1} {y1 - r} "
              f"b {x1} {y1} {x1} {y1} {x1 - r} {y1} l {x0 + r} {y1} b {x0} {y1} {x0} {y1} {x0} {y1 - r} "
              f"l {x0} {y0 + r} b {x0} {y0} {x0} {y0} {x0 + r} {y0}")
    ev.append(f"Dialogue: 1,{ass_time(0)},{end_all},PRAY,,0,0,0,,{{\\p1\\an7\\pos(0,0)\\1c&H000000&\\1a&H78&\\3c&HFFFFFF&\\3a&HC0&\\bord2\\shad0}}{path_d}{{\\p0}}")
    if isinstance(title, (tuple, list)):
        title = title[0] if title else ""
    if title:
        ev.append(f"Dialogue: 2,{ass_time(0)},{end_all},TITLE,,0,0,0,,{{\\an5\\move({W // 2},{title_y - 34},{W // 2},{title_y},0,700)\\fscx85\\fscy85\\t(0,700,\\fscx100\\fscy100)\\fad(700,0)}}{ass_text(str(title))}")
    if channel:
        ev.append(f"Dialogue: 2,{ass_time(0)},{end_all},BRAND,,0,0,0,,{{\\an5\\pos({W // 2},{brand_y})\\fad(900,0)}}{ass_text(channel)}")
    # soft golden light motes drifting upward all through the prayer
    rnd = random.Random(7)
    for k in range(16):
        r_ = rnd.randint(3, 7)
        circ = f"m 0 {-r_} b {r_} {-r_} {r_} {r_} 0 {r_} b {-r_} {r_} {-r_} {-r_} 0 {-r_}"
        x_ = rnd.randint(int(W * 0.06), int(W * 0.94))
        drift = rnd.randint(-int(W * 0.06), int(W * 0.06))
        per = rnd.uniform(8.0, 13.0)
        t_ = rnd.uniform(0, per)
        while t_ < scene_end + 1:
            ev.append(f"Dialogue: 1,{ass_time(t_)},{ass_time(t_ + per)},PRAY,,0,0,0,,{{\\an5\\p1\\bord0\\shad0\\1c&H8CE6FF&\\1a&HB4&"
                      f"\\move({x_},{int(H * 0.97)},{x_ + drift},{int(H * 0.12)},0,{int(per * 1000)})\\fad(1500,1500)\\blur2}}{circ}{{\\p0}}")
            t_ += per
    words = []
    for ln in lines:
        words += kara_words(ln, use_en)
    chunks, cur, chars = [], [], 0
    for w in words:
        cur.append(w)
        chars += len(w[0]) + 1
        if chars >= max_chars * 0.9 or (re.search(r"[.!?]$", w[0]) and chars > max_chars * 0.35) or (re.search(r"[,;:]$", w[0]) and chars > max_chars * 0.7):
            chunks.append(cur)
            cur, chars = [], 0
    if cur:
        chunks.append(cur)
    cx, cy = x0 + bw // 2, y0 + bh // 2
    # second-language (English) subtitle line under the panel, one sentence at a time
    if not use_en and OVERLAY.get("caption_lang") != "es":
        for li, ln in enumerate(lines):
            if not ln.get("en") or plain(ln["en"]) == plain(ln["es"]):
                continue
            en_end = lines[li + 1]["start"] if li + 1 < len(lines) else ln["end"] + 0.6
            en_end = max(ln["start"] + 0.5, min(en_end, ln["end"] + 1.0))
            ev.append(f"Dialogue: 3,{ass_time(ln['start'])},{ass_time(en_end)},ENSUB,,0,0,0,,{{\\an8\\move({W // 2},{int(y1 + H * 0.015) + 16},{W // 2},{int(y1 + H * 0.015)},0,260)\\fad(200,140)}}{ass_text(ln['en'].replace('*', ''))}")
    for ci, ch in enumerate(chunks):
        st = ch[0][1]
        nxt = chunks[ci + 1][0][1] if ci + 1 < len(chunks) else ch[-1][2] + 0.5
        en = max(st + 0.3, min(nxt, ch[-1][2] + 1.2) if ci + 1 < len(chunks) else nxt)
        txt = " ".join(ass_text(t[0]) for t in ch)
        ev.append(f"Dialogue: 2,{ass_time(st)},{ass_time(en)},PRAY,,0,0,0,,{{\\an5\\q0\\move({cx},{cy + 22},{cx},{cy},0,300)\\fscx93\\fscy93\\t(0,300,\\fscx100\\fscy100)\\fad(240,160)}}{txt}")
    Path(path).write_text(head + "\n".join(ev) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# closing banner (end of a livestream block): calm footage + thank-you text
# --------------------------------------------------------------------------
OUTRO = {"on": False, "minutes": 10.0, "time_text": "6:00 a. m. (hora de México)",
         "time_spoken": "a las seis de la mañana, hora de México"}
OUTRO_SEARCHES = ["calm sky clouds sunrise", "gentle ocean waves", "peaceful mountain lake", "golden wheat field sunrise",
                  "misty forest morning light", "calm river sunrise", "quiet green valley", "soft clouds over mountains",
                  "sun rays through trees", "peaceful sunset sky"]


def write_ass_banner(path, channel, scene_end, title, first=False):
    """Same calm panel as the prayer layout, but the panel shows the thank-you banner for the whole scene."""
    write_ass_prayer(path, [], channel, scene_end, False, title)
    (bx, by, bw, bh), _, _, _, _ = prayer_geometry()
    pad = int(bw * 0.06)
    fs = max(26, int((bw - 2 * pad) / (13.5 if VERTICAL else 22)))
    big, mid = int(fs * 1.25), int(fs * 1.0)
    cx, cy = bx + bw // 2, by + bh // 2
    fade = "\\fad(900,0)" if first else ""
    txt = (f"{{\\fs{big}\\b1}}Gracias por acompañarnos\\N\\N"
           f"{{\\fs{mid}\\b0}}Vuelve mañana a esta misma hora\\N\\N"
           f"{{\\fs{int(mid * 1.1)}\\b1\\c{GOLD}}}{ass_text(OUTRO['time_text'])}")
    txt = txt.replace("Gracias por acompañarnos", ass_text("Gracias por acompañarnos"))
    ev = (f"Dialogue: 3,{ass_time(0)},{ass_time(scene_end + 5)},PRAY,,0,0,0,,"
          f"{{\\an5\\q0\\pos({cx},{cy}){fade}}}{txt}\n")
    with open(path, "a", encoding="utf-8") as f:
        f.write(ev)


def _write_padded_wav(src, dst, dur):
    pcm = b""
    if src:
        with wave.open(str(src), "rb") as wf:
            pcm = wf.readframes(wf.getnframes())
    need = int(dur * SAMPLE_RATE) * 2
    pcm = pcm[:need] + b"\x00\x00" * max(0, (need - len(pcm)) // 2)
    with wave.open(str(dst), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm)


def make_outro_scenes(work, voice, rate, offline):
    """~10 one-minute scenes of calm footage; the thanks is spoken at the start and again at the halfway point."""
    spoken = ["Gracias por acompañarnos en esta oración.",
              "Que Dios te bendiga y te guarde durante todo este día.",
              f"Vuelve mañana a esta misma hora, {OUTRO['time_spoken']}."]
    paras = [{"sentences": [{"es": s, "en": ""} for s in spoken], "search": OUTRO_SEARCHES[0]}]
    thanks = voice_paragraphs(paras, work, voice, rate, offline, "outro")[0]
    total = max(30.0, OUTRO["minutes"] * 60)
    n = max(1, round(total / 60))
    per = total / n
    scenes = []
    for i in range(n):
        wav = work / f"outro_scene_{i:02d}.wav"
        speaks = (i == 0 or i == n // 2)
        _write_padded_wav(thanks["wav"] if speaks else None, wav, per)
        scenes.append({"wav": wav, "duration": per, "search": OUTRO_SEARCHES[i % len(OUTRO_SEARCHES)],
                       "lines": thanks["lines"] if speaks else [], "banner": True, "banner_first": i == 0})
    Path(thanks["wav"]).unlink(missing_ok=True)
    return scenes


def _key_markup(text, size, bold_first=False):
    """ASS text where *word* marks become bigger key words: gold, or white on a purple box."""
    out = []
    for tok in text.split():
        m = re.match(r"^(\W*)\*(.+?)\*(\W*)$", tok)
        if m:
            pre, w, post = m.groups()
            big = int(size * 1.22)
            if OVERLAY.get("highlight") == "purple":
                on, off = f"{{\\fs{big}\\c&H00FFFFFF&\\3c&H00B0206E&\\bord14\\shad0}}", f"{{\\fs{size}\\3c&H00000000&\\bord3.4\\shad1.5}}"
            else:
                on, off = f"{{\\fs{big}\\c{GOLD}}}", f"{{\\fs{size}\\c&H00FFFFFF&}}"
            out.append(ass_text(pre) + on + ass_text(w) + off + ass_text(post))
        else:
            out.append(ass_text(tok.replace("*", "")))
    return " ".join(out)


def write_ass(path, cues, english, font, channel, title=None, scene_end=None):
    # Captions sit ~70% down; English line ends at 75% (bottom 25% clear).
    es_margin = int(H * (1 - OVERLAY.get("caption_y", 0.75))) + (int(CAP["en"] * 1.3) + 6 if english else 0)
    en_margin = int(H * (1 - OVERLAY.get("caption_y", 0.75)))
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
        has_en = bool(english and en_t and en_t.strip().lower() != es_t.strip().lower())
        fs_es, fs_en = CAP["title"], CAP["title_en"]
        cap_top = H - es_margin - CAP["es"] * 1.25 - 20   # where the captions start
        bottom = min(H * 0.58, cap_top)
        area = bottom - H * 0.08
        # shrink the title until the whole block fits between 8% and 58% of the height
        for _ in range(30):
            es_lines = max(1, math.ceil(len(es_t) * fs_es * 0.56 / usable))
            en_lines = max(1, math.ceil(len(en_t or "") * fs_en * 0.52 / usable))
            es_h = es_lines * fs_es * 1.2
            en_h = (en_lines * fs_en * 1.2 + 24) if has_en else 0
            if es_h + en_h <= area or fs_es < 22:
                break
            fs_es, fs_en = int(fs_es * 0.93), int(fs_en * 0.93)
        top = max(H * 0.08, min(H * CAP["title_y"] - es_h / 2, bottom - es_h - en_h))
        es_y = int(top + es_h / 2)
        en_y = int(top + es_h + 24 + (en_h - 24) / 2)
        ev.append(f"Dialogue: 3,{ass_time(0.2)},{ass_time(5.0)},TITLE,,0,0,0,,"
                  f"{{\\fad(600,500)\\fscx80\\fscy80\\t(0,600,\\fscx100\\fscy100)\\fs{fs_es}\\pos({W // 2},{es_y})}}{ass_text(es_t)}")
        if has_en:
            ev.append(f"Dialogue: 3,{ass_time(0.6)},{ass_time(5.0)},TITLEEN,,0,0,0,,"
                      f"{{\\fad(600,500)\\fs{fs_en}\\pos({W // 2},{en_y})}}{ass_text(en_t)}")
    en_only = english and OVERLAY.get("caption_lang") == "en"
    for c in cues:
        if en_only:
            if c["en"]:  # only the English line, in the big style, with key words highlighted
                ev.append(f"Dialogue: 1,{ass_time(c['start'])},{ass_time(c['end'])},ES,,0,0,{en_margin},,"
                          f"{{\\fad(120,80)\\fscx90\\fscy90\\t(0,200,\\fscx100\\fscy100)\\fs{int(CAP['es'] * 1.2)}}}{_key_markup(c['en'], int(CAP['es'] * 1.2))}")
            continue
        ev.append(f"Dialogue: 1,{ass_time(c['start'])},{ass_time(c['end'])},ES,,0,0,0,,"
                  f"{{\\fad(120,80)\\fscx90\\fscy90\\t(0,200,\\fscx100\\fscy100)}}{ass_text(c['es'])}")
        if english and c["en"]:
            ev.append(f"Dialogue: 1,{ass_time(c['start'])},{ass_time(c['end'])},EN,,0,0,0,,"
                      f"{{\\fad(120,80)\\fscx90\\fscy90\\t(0,200,\\fscx100\\fscy100)}}{ass_text(plain(c['en']))}")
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
            "-c:v", "libx264", "-preset", "superfast", "-crf", ENC["crf"], "-maxrate", ENC["maxrate"], "-bufsize", ENC["bufsize"], "-r", str(FPS), "-g", str(FPS * 2),
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
            "-video_track_timescale", "15360", str(out_mp4)]
    run(cmd)



# --------------------------------------------------------------------------
# 4b. DYNAMIC STYLE: kinetic captions, fast cuts, glitch, grade, end card
# --------------------------------------------------------------------------

GOLD = "&H0037D7FF"
XFADES = ["hblur", "smoothleft", "smoothright", "zoomin", "slideup", "fade", "hblur", "smoothup"]


SMALL_WORDS = {"la", "el", "los", "las", "un", "una", "de", "del", "tu", "tus", "mi", "mis", "su", "sus", "y", "o",
               "a", "al", "en", "que", "con", "por", "para", "lo", "se", "te", "no", "es", "the", "a", "an", "of",
               "to", "your", "my", "and", "in", "on", "le", "les", "des", "du", "et", "o", "os", "as", "um", "uma",
               "der", "die", "das", "und", "il", "lo", "gli", "di", "e", "per"}


def dyn_words(text):
    """[(word, is_key)] from 'Eres una *leona*.' Markers may span several words."""
    out, key = [], False
    for w in text.split():
        starts, ends = w.startswith("*"), w.rstrip(".,;:!?¡¿\"'»)").endswith("*") and len(w.strip("*")) > 0
        word = w.replace("*", "")
        if not word:
            key = not key
            continue
        is_key = key or starts
        if starts and not ends:
            key = True
        if ends:
            key = False
        out.append((word, is_key))
    if not any(k for _, k in out) and out:  # no marker: emphasise the longest word
        i = max(range(len(out)), key=lambda j: len(out[j][0].strip(".,;:!?¡¿")))
        out[i] = (out[i][0], True)
    return out


def dyn_cues(lines):
    """Short punchy cues (up to ~4 words) timed by character share inside each sentence."""
    cues = []
    max_chars = max(10, int(CAP["chars"] * 1.1))
    max_words = 3 if VERTICAL else 4
    for ln in lines:
        words = dyn_words(ln["es"])
        chunks, cur = [], []
        for w in words:
            if cur and (len(cur) >= max_words or len(" ".join(x for x, _ in cur + [w])) > max_chars):
                chunks.append(cur)
                cur = []
            cur.append(w)
            if re.search(r"[,;:.!?]$", w[0]) and len(cur) >= 2:
                chunks.append(cur)
                cur = []
        # never end a cue on a small word like "la", "de", "tu": move it to the next cue
        for i in range(len(chunks) - 1):
            while len(chunks[i]) > 1 and chunks[i][-1][0].lower().strip("¡¿") in SMALL_WORDS:
                chunks[i + 1].insert(0, chunks[i].pop())
        if cur and chunks:
            while len(chunks[-1]) > 1 and chunks[-1][-1][0].lower().strip("¡¿") in SMALL_WORDS:
                cur.insert(0, chunks[-1].pop())
        if cur:
            if chunks and len(cur) == 1 and len(chunks[-1]) <= 3:
                chunks[-1] += cur
            else:
                chunks.append(cur)
        en_chunks = split_into(ln["en"], len(chunks)) if ln["en"] else [""] * len(chunks)
        total = sum(len(" ".join(x for x, _ in c)) for c in chunks) or 1
        t, span = ln["start"], ln["end"] - ln["start"]
        for c, en in zip(chunks, en_chunks):
            text = " ".join(x for x, _ in c)
            d = span * len(text) / total
            wt, pos = [], 0  # when each word appears, by its share of the characters
            for x, _ in c:
                wt.append(d * pos / max(1, len(text)))
                pos += len(x) + 1
            cues.append({"start": t, "end": t + d, "words": c, "wt": wt, "es": text, "en": en})
            t += d
    return cues


DYN_BIG = 1.6      # main caption size vs. the classic caption size
DYN_KEY = 1.3      # key word size vs. the main caption
DYN_SUB = 1.35     # second-language line size vs. the classic subtitle size


def _ass_head(font):
    big = int(CAP["es"] * DYN_BIG)
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: DYN,{font},{big},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,-1,0,0,100,100,0,0,1,4,3,2,{CAP["side"]},{CAP["side"]},0,1
Style: GHOST,{font},{big},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,-1,0,0,100,100,0,0,1,0,0,2,{CAP["side"]},{CAP["side"]},0,1
Style: SUB,{font},{int(CAP["en"] * DYN_SUB)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,-1,0,0,100,100,0,0,1,3.2,2,2,{CAP["side"] + 20},{CAP["side"] + 20},0,1
Style: TITLE,{font},{CAP["title"]},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,-1,0,0,100,100,0,0,1,5,3,5,{CAP["side"] + 10},{CAP["side"] + 10},0,1
Style: BRAND,{font},24,&H50FFFFFF,&H50FFFFFF,&H64000000,&H00000000,-1,0,0,0,100,100,1,0,1,1.5,0,7,36,36,28,1
Style: END,{font},{int(CAP["title"] * 1.9)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,-1,0,0,100,100,2,0,1,0,4,5,20,20,0,1
Style: ENDSUB,{font},{int(CAP["title"] * 0.9)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,6,0,1,0,2,5,20,20,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def write_ass_dynamic(path, cues, english, font, channel, title=None, scene_end=None):
    """Kinetic captions about 70% down (bottom 25% kept clear): bold italic capitals,
    the key word bigger and gold, glitch ghosts and a slide/scale pop on entry."""
    x = W // 2
    sub_y = int(H * OVERLAY.get("caption_y", 0.75))
    main_y = sub_y - (int(CAP["en"] * DYN_SUB * 1.3) + 10 if english else 0)
    ev = []
    end_all = max([c["end"] for c in cues] + [scene_end or 1])
    if channel:
        ev.append(f"Dialogue: 2,{ass_time(0)},{ass_time(end_all + 5)},BRAND,,0,0,0,,{ass_text(channel)}")
    if title:
        es_t = plain(title[0]).upper()
        fs = CAP["title"]
        usable = W - 2 * (CAP["side"] + 10)
        while math.ceil(len(es_t) * fs * 0.62 / usable) * fs * 1.2 > H * 0.30 and fs > 24:
            fs = int(fs * 0.92)
        ty = int(H * 0.30)
        for col, dx, lay in (("&H000000FF", -10, 3), ("&H00FFFF00", 10, 3)):
            ev.append(f"Dialogue: {lay},{ass_time(0.15)},{ass_time(0.55)},TITLE,,0,0,0,,"
                      f"{{\\fs{fs}\\bord0\\shad0\\1c{col}\\alpha&H60&\\move({x + dx},{ty},{x},{ty},0,300)\\t(0,350,\\alpha&HFF&)}}{ass_text(es_t)}")
        ev.append(f"Dialogue: 4,{ass_time(0.15)},{ass_time(4.6)},TITLE,,0,0,0,,"
                  f"{{\\fs{fs}\\pos({x},{ty})\\fad(0,400)\\fscx130\\fscy130\\blur6\\t(0,250,\\fscx100\\fscy100\\blur0)}}{ass_text(es_t)}")
    base = int(CAP["es"] * DYN_BIG)
    usable = W - 2 * CAP["side"]
    for c in cues:
        st, en_t = ass_time(c["start"]), ass_time(c["end"])
        # shrink this cue if its longest word would not fit on one line
        widest = max(len(w) * (DYN_KEY if k else 1.0) for w, k in c["words"])
        big = int(base * min(1.0, usable / max(1.0, widest * base * 0.66)))
        key = int(big * DYN_KEY)
        main, ghost = [], []
        for (w, k), wt in zip(c["words"], c.get("wt") or [0.0] * len(c["words"])):
            w = ass_text(w.upper())
            ms = int(wt * 1000)
            size = f"\\fs{key}" if k else f"\\fs{big}"
            color = f"\\c{GOLD}" if k else "\\c&H00FFFFFF&"
            if k and OVERLAY.get("highlight") == "purple":  # white word on a chunky purple box
                color = "\\c&H00FFFFFF&\\3c&H00B0206E&\\bord14\\shad0"
            elif OVERLAY.get("highlight") == "purple":
                color = "\\c&H00FFFFFF&\\3c&H00000000&\\bord4\\shad3"
            # word-by-word reveal: each word snaps in at its own moment, key words glow then settle
            glow = f"\\blur6\\t({ms},{ms + 220},\\blur0)" if k else ""
            main.append(f"{{{size}{color}\\alpha&HFF&\\t({ms},{ms + 50},\\alpha&H00&){glow}}}{w}")
            seen = ms <= 90
            ghost.append(f"{{{size}" + ("\\alpha&H50&\\t(60,220,\\alpha&HFF&)" if seen else "\\alpha&HFF&") + f"}}{w}")
        pop = "\\fscx116\\fscy116\\t(0,170,\\fscx100\\fscy100)"
        ev.append(f"Dialogue: 6,{st},{en_t},DYN,,0,0,0,,{{\\move({x - 30},{main_y},{x},{main_y},0,140)\\fad(0,90){pop}}}" + " ".join(main))
        for col, dx in (("&H000000FF", -10), ("&H00FFFF00", 10)):  # chromatic glitch ghosts on entry
            ghost_end = ass_time(min(c["end"], c["start"] + 0.24))
            ev.append(f"Dialogue: 5,{st},{ghost_end},GHOST,,0,0,0,,"
                      f"{{\\1c{col}\\move({x - 30 + dx},{main_y},{x + dx // 3},{main_y},0,180)}}" + " ".join(ghost))
        if english and c["en"]:
            ev.append(f"Dialogue: 6,{st},{en_t},SUB,,0,0,0,,"
                      f"{{\\move({x},{sub_y + 14},{x},{sub_y},0,160)\\fad(90,80)}}{ass_text(plain(c['en']))}")
    Path(path).write_text(_ass_head(font) + "\n".join(ev) + "\n", encoding="utf-8")


SFX = {}


def make_sfx(work):
    """Synthesised sound effects (no downloads, no copyright): whoosh, glitch, boom."""
    if SFX:
        return SFX
    import array
    sr = SAMPLE_RATE
    recipes = {
        "whoosh": ["-f", "lavfi", "-i", f"anoisesrc=color=pink:duration=0.6:amplitude=1:sample_rate={sr}",
                   "-af", "highpass=f=250,lowpass=f=5500,afade=t=in:d=0.4:curve=exp,afade=t=out:st=0.4:d=0.2:curve=exp,volume=0.55"],
        "whoosh2": ["-f", "lavfi", "-i", f"anoisesrc=color=white:duration=0.45:amplitude=1:sample_rate={sr}",
                    "-af", "bandpass=f=1800:width_type=o:w=2.5,afade=t=in:d=0.3:curve=exp,afade=t=out:st=0.3:d=0.15,volume=0.6"],
        "glitch": ["-f", "lavfi", "-i", f"aevalsrc='0.5*sgn(sin(2*PI*(700+900*floor(mod(t*37,3)))*t))*lt(mod(t,0.06),0.035)':s={sr}:d=0.28",
                   "-af", "highpass=f=400,volume=0.35"],
        "boom": ["-f", "lavfi", "-i", f"aevalsrc='0.95*sin(2*PI*(42+90*exp(-10*t))*t)*exp(-2.6*t)+0.25*(random(0)-0.5)*exp(-40*t)':s={sr}:d=1.5",
                 "-af", "lowpass=f=1200,volume=0.9"],
    }
    for name, args in recipes.items():
        out = work / f"sfx_{name}.wav"
        run(["ffmpeg", "-y", "-v", "error"] + args + ["-ac", "1", "-ar", str(sr), "-sample_fmt", "s16", str(out)])
        with wave.open(str(out), "rb") as wf:
            SFX[name] = array.array("h", wf.readframes(wf.getnframes()))
    return SFX


def mix_sfx(wav_path, events):
    """Adds [(time, name, gain)] sound effects into a mono 16-bit voice WAV, in place."""
    import array
    with wave.open(str(wav_path), "rb") as wf:
        params = wf.getparams()
        pcm = array.array("h", wf.readframes(wf.getnframes()))
    n = len(pcm)
    for t, name, gain in events:
        fx = SFX.get(name)
        if not fx:
            continue
        i0 = int(max(0.0, t) * SAMPLE_RATE)
        for j in range(min(len(fx), n - i0)):
            v = pcm[i0 + j] + int(fx[j] * gain)
            pcm[i0 + j] = 32767 if v > 32767 else (-32768 if v < -32768 else v)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setparams(params)
        wf.writeframes(pcm.tobytes())


def sfx_events(shot_lengths, cues, first_scene=False):
    """Whoosh (or glitch) on every cut, a deep boom on key words (not more than every ~3.5 s)."""
    ev, t = [], 0.0
    for d in shot_lengths[:-1]:
        t += d
        if random.random() < 0.25:
            ev.append((t - 0.08, "glitch", 0.5))
        else:
            ev.append((t - 0.36, random.choice(("whoosh", "whoosh2")), 0.32))
    last_boom = -10.0
    if first_scene:
        ev.append((0.12, "boom", 0.55))
        last_boom = 0.12
    for c in cues:
        for (w, k), wt in zip(c["words"], c.get("wt") or []):
            at = c["start"] + wt
            if k and at - last_boom >= 3.5 and at > 0.4:
                ev.append((at - 0.02, "boom", 0.42))
                last_boom = at
    return ev


def shot_plan(scene, min_len=1.3, max_len=3.6):
    """Cut points follow the speech: a new shot at each sentence, long sentences split."""
    dur = scene["duration"]
    points = sorted({0.0} | {round(ln["start"], 3) for ln in scene["lines"] if 0.3 < ln["start"] < dur - 0.6})
    bounds = points + [dur]
    shots = []
    for a, b in zip(bounds, bounds[1:]):
        n = max(1, math.ceil((b - a) / max_len))
        for k in range(n):
            shots.append((b - a) / n)
    merged = []
    for d in shots:
        if merged and (d < min_len or merged[-1] < min_len):
            merged[-1] += d
        else:
            merged.append(d)
    return merged or [dur]


def grade_filter():
    return ("eq=contrast=1.12:saturation=1.12:brightness=-0.035,"
            "colorbalance=rs=-0.04:gs=-0.01:bs=0.06:rh=0.06:gh=0.02:bh=-0.05,"
            "vignette=angle=PI/4.3,noise=alls=5:allf=t")


def render_scene_dynamic(scene, shots, out_mp4, ass_path, fontsdir, T=0.22):
    """shots: [(path, start, seconds, is_image)]; seconds already include nothing extra."""
    dur = scene["duration"]
    n = len(shots)
    cmd = ["ffmpeg", "-y", "-v", "error"]
    filters = []
    for i, (path, start, use, is_image) in enumerate(shots):
        L = use + (T if i < n - 1 else 0) + 0.1
        zoom_in = random.random() < 0.7
        z0, z1 = (1.0, 1.13) if zoom_in else (1.13, 1.0)
        if is_image:  # screenshots: only a gentle push so no row near the edge is cut
            z0, z1 = (1.0, 1.05) if zoom_in else (1.05, 1.0)
        flip = ",hflip" if (random.random() < 0.35 and not is_image) else ""
        if is_image:
            cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{L:.2f}", "-i", str(path)]
        else:
            if start > 0:
                cmd += ["-ss", f"{start:.2f}"]
            cmd += ["-stream_loop", "-1", "-t", f"{L:.2f}", "-i", str(path)]
        if is_image:
            # screenshots: the whole picture, sharp, over a blurred copy (nothing cut off, text never mirrored)
            src = (f"[{i}:v]fps={FPS},split=2[bg{i}][fg{i}];"
                   f"[bg{i}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=28:4[b{i}];"
                   f"[fg{i}]scale={W}:{H}:force_original_aspect_ratio=decrease[f{i}];"
                   f"[b{i}][f{i}]overlay=(W-w)/2:(H-h)/2")
        else:
            src = (f"[{i}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}{flip}")
        filters.append(
            f"{src},"
            f"scale=w='2*trunc({W}*({z0}+({z1 - z0})*t/{L:.3f})/2)':h=-2:eval=frame,crop={W}:{H},"
            f"setsar=1,format=yuv420p,trim=0:{L:.3f},setpts=PTS-STARTPTS[s{i}]")
    last, offset, cuts = "s0", 0.0, []
    for i in range(1, n):
        offset += shots[i - 1][2]
        tr = random.choice(XFADES)
        filters.append(f"[{last}][s{i}]xfade=transition={tr}:duration={T}:offset={offset:.3f}[x{i}]")
        last = f"x{i}"
        cuts.append(offset + T / 2)
    glitch = "+".join(f"between(t,{c - 0.06:.2f},{c + 0.1:.2f})" for c in cuts)
    gl = f",rgbashift=rh=-10:bh=10:enable='{glitch}'" if cuts else ""
    ass_esc = str(ass_path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    fd = str(fontsdir).replace(":", "\\:")
    filters.append(f"[{last}]tpad=stop_mode=clone:stop_duration=1,trim=0:{dur:.3f},setpts=PTS-STARTPTS,"
                   f"{grade_filter()}{gl},subtitles='{ass_esc}':fontsdir='{fd}',format=yuv420p[vout]")
    cmd += ["-i", str(scene["wav"])]
    cmd += ["-filter_complex", ";".join(filters), "-map", "[vout]", "-map", f"{n}:a",
            "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "superfast", "-crf", ENC["crf"], "-maxrate", ENC["maxrate"], "-bufsize", ENC["bufsize"],
            "-r", str(FPS), "-g", str(FPS * 2),
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
            "-video_track_timescale", "15360", str(out_mp4)]
    run(cmd)


ENDCARD = {"es": "SUSCRÍBETE", "en": "SUBSCRIBE", "fr": "ABONNE-TOI", "pt": "INSCREVA-SE",
           "de": "ABONNIEREN", "it": "ISCRIVITI"}


def render_endcard(out_mp4, ass_path, font, fontsdir, seconds=5.0):
    """'SUSCRÍBETE / SUBSCRIBE' on a dark animated background with sparkles and a light sweep."""
    x, y = W // 2, int(H * 0.48)
    main = "SUBSCRIBE"  # always English now (channel is God & I)
    second = "Be amongst the Saved"
    ev = [f"Dialogue: 3,{ass_time(0.1)},{ass_time(seconds)},END,,0,0,0,,"
          f"{{\\pos({x},{y})\\fscx160\\fscy160\\blur8\\alpha&HFF&\\t(0,450,\\fscx100\\fscy100\\blur0\\alpha&H00&)}}{main}",
          f"Dialogue: 4,{ass_time(0.9)},{ass_time(2.6)},END,,0,0,0,,"
          f"{{\\pos({x},{y})\\1c&H00FFFFFF&\\bord0\\shad0\\blur3\\alpha&H40&"
          f"\\clip({x - W},0,{x - W + 90},{H})\\t(0,1600,\\clip({x + W},0,{x + W + 90},{H}))}}{main}"]
    if second:
        ev.append(f"Dialogue: 3,{ass_time(0.5)},{ass_time(seconds)},ENDSUB,,0,0,0,,"
                  f"{{\\pos({x},{y + int(CAP['title'] * 1.6)})\\fad(400,0)}}{second}")
    for _ in range(46):  # sparkles drifting up
        sx, sy = random.randint(0, W), random.randint(int(H * 0.2), H)
        t0 = random.uniform(0, seconds - 1.2)
        r = random.choice((2, 2, 3, 4))
        ev.append(f"Dialogue: 1,{ass_time(t0)},{ass_time(min(seconds, t0 + random.uniform(1.2, 2.6)))},GHOST,,0,0,0,,"
                  f"{{\\an7\\bord0\\shad0\\blur1.5\\1c&H00A8E6FF&\\move({sx},{sy},{sx + random.randint(-20, 20)},{sy - random.randint(60, 180)})"
                  f"\\fad(300,400)\\p1}}m 0 0 b {r} 0 {r} {r} 0 {r} b {-r} {r} {-r} 0 0 0{{\\p0}}")
    Path(ass_path).write_text(_ass_head(font) + "\n".join(ev) + "\n", encoding="utf-8")
    ass_esc = str(ass_path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    fd = str(fontsdir).replace(":", "\\:")
    run(["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", f"gradients=s={W}x{H}:r={FPS}:c0=0x05060a:c1=0x1a1d26:speed=0.02:d={seconds + 0.5:.2f}",
         "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo",
         "-filter_complex", f"[0:v]trim=0:{seconds:.2f},setpts=PTS-STARTPTS,setsar=1,vignette=angle=PI/3.5,"
                            f"noise=alls=4:allf=t,subtitles='{ass_esc}':fontsdir='{fd}',format=yuv420p[v]",
         "-map", "[v]", "-map", "1:a", "-t", f"{seconds:.2f}",
         "-c:v", "libx264", "-preset", "superfast", "-crf", ENC["crf"], "-maxrate", ENC["maxrate"], "-bufsize", ENC["bufsize"],
         "-r", str(FPS), "-g", str(FPS * 2), "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
         "-video_track_timescale", "15360", str(out_mp4)])

def render_titlecard(out_mp4, ass_path, font, fontsdir, title, subtitle, channel, thumb_jpg, seconds=2.0):
    """A clean opening card: the title big and centred on a dark background with a gold bar.
    One frame of it is saved as thumbnail.jpg so the same design can be used as the YouTube thumbnail."""
    x, y = W // 2, int(H * 0.46)
    usable = W - 2 * (CAP["side"] + 10)
    t = plain(title).upper()
    fs = int(CAP["title"] * 2.4)
    while math.ceil(len(t) * fs * 0.62 / usable) * fs * 1.15 > H * 0.52 and fs > 26:
        fs = int(fs * 0.92)
    lines = math.ceil(len(t) * fs * 0.62 / usable)
    block = lines * fs * 1.15
    bar_y = int(y + block / 2 + fs * 0.35)
    ev = [f"Dialogue: 3,{ass_time(0)},{ass_time(seconds)},TITLE,,0,0,0,,{{\\fs{fs}\\pos({x},{y})\\fad(200,0)\\bord6\\shad3}}{ass_text(t)}",
          f"Dialogue: 2,{ass_time(0)},{ass_time(seconds)},GHOST,,0,0,0,,{{\\an7\\bord0\\shad0\\1c{GOLD}\\p1\\pos({x - 130},{bar_y})\\fad(200,0)}}m 0 0 l 260 0 260 10 0 10{{\\p0}}"]
    sub = plain(subtitle or "")
    if sub:
        ev.append(f"Dialogue: 3,{ass_time(0)},{ass_time(seconds)},TITLE,,0,0,0,,"
                  f"{{\\fs{int(CAP["title_en"] * 1.5)}\\pos({x},{bar_y + int(CAP['title_en'] * 1.9)})\\1c{GOLD}\\bord3\\shad1\\fad(200,0)}}{ass_text(sub)}")
    if channel:
        ev.append(f"Dialogue: 3,{ass_time(0)},{ass_time(seconds)},BRAND,,0,0,0,,{ass_text(channel)}")
    Path(ass_path).write_text(_ass_head(font) + "\n".join(ev) + "\n", encoding="utf-8")
    ass_esc = str(ass_path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    fd = str(fontsdir).replace(":", "\\:")
    run(["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", f"gradients=s={W}x{H}:r={FPS}:c0=0x080a12:c1=0x2b2208:speed=0.01:d={seconds + 0.5:.2f}",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
         "-filter_complex", f"[0:v]trim=0:{seconds:.2f},setpts=PTS-STARTPTS,setsar=1,vignette=angle=PI/3.5,"
                            f"subtitles='{ass_esc}':fontsdir='{fd}',format=yuv420p[v]",
         "-map", "[v]", "-map", "1:a", "-t", f"{seconds:.2f}",
         "-c:v", "libx264", "-preset", "superfast", "-crf", "20",
         "-r", str(FPS), "-g", str(FPS * 2), "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
         "-video_track_timescale", "15360", str(out_mp4)])
    try:
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(seconds - 0.1, 1.0):.2f}", "-i", str(out_mp4), "-frames:v", "1", "-q:v", "2", str(thumb_jpg)])
    except Exception as e:
        log(f"  thumbnail not saved: {e}")


# --------------------------------------------------------------------------
# Speaker picture (pulses with the voice) and animated SUBSCRIBE button
# --------------------------------------------------------------------------
OVERLAY = {"layout": "classic", "photo": None, "subscribe": False, "highlight": "gold", "caption_y": 0.75, "caption_lang": "both"}
SUBSCRIBE_WORD = {"es": "SUSCRÍBETE", "en": "SUBSCRIBE", "fr": "ABONNE-TOI", "pt": "INSCREVA-SE", "de": "ABONNIEREN", "it": "ISCRIVITI"}
SUBSCRIBED_WORD = {"es": "SUSCRITO", "en": "SUBSCRIBED", "fr": "ABONNÉ", "pt": "INSCRITO", "de": "ABONNIERT", "it": "ISCRITTO"}


def overlay_whole_video(video, work, spec_photo, subscribe, font, fontsdir):
    """Quiz and tutorial videos: one pass over the finished video (speaker picture + SUBSCRIBE every minute)."""
    OVERLAY["photo"] = load_speaker_photo(spec_photo, work)
    OVERLAY["subscribe"] = str(subscribe).lower() in ("yes", "true", "1", "on")
    if not OVERLAY["photo"] and not OVERLAY["subscribe"]:
        return
    dur = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)]).strip() or 0)
    wav = Path(work) / "final_audio.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav)])
    starts = [3.5 + 60 * k for k in range(int(max(0, dur - 10) // 60) + 1) if 3.5 + 60 * k + 6.5 < dur]
    add_overlays(video, wav, dur, 0, Path(work), font, fontsdir, starts=starts or [3.5])
    wav.unlink(missing_ok=True)


def load_speaker_photo(spec, work):
    """'repo:path' or a Google Drive link (shared with 'anyone with the link') -> local image path, or None."""
    spec = (spec or "").strip()
    if not spec:
        return None
    try:
        import requests
        from PIL import Image
        if spec.startswith("repo:"):
            path = Path(spec[5:])
            if path.is_dir():   # a folder of portraits: a different one for every video
                import random
                pics = sorted(x for x in path.iterdir() if x.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
                path = random.choice(pics)
                log(f"  portrait for this video: {path.name}")
        else:
            m = re.search(r"/d/([\w-]+)|[?&]id=([\w-]+)", spec)
            if not m:
                raise ValueError("this is not a Google Drive link to a picture")
            fid = m.group(1) or m.group(2)
            r = requests.get("https://drive.google.com/uc", params={"export": "download", "id": fid}, timeout=60)
            r.raise_for_status()
            path = work / "speaker_photo.img"
            path.write_bytes(r.content)
        Image.open(path).convert("RGB")
        return path
    except Exception as e:
        log(f"Speaker picture skipped: {e}. Check the link is shared with 'anyone with the link' and is a picture.")
        return None


def _envelope(wav_path, fps, frames):
    """Loudness per video frame, 0..1, with a fast attack and a slow release (looks like a speaker)."""
    import array
    import wave
    with wave.open(str(wav_path), "rb") as w:
        sr, nch = w.getframerate(), w.getnchannels()
        data = array.array("h")
        data.frombytes(w.readframes(w.getnframes()))
    if nch > 1:
        data = data[::nch]
    per = max(1, int(sr / fps))
    raw = []
    for i in range(frames):
        seg = data[i * per:(i + 1) * per]
        raw.append((sum(v * v for v in seg) / len(seg)) ** 0.5 if seg else 0.0)
    top = sorted(raw)[int(len(raw) * 0.95)] if raw else 1.0
    top = max(top, 1.0)
    env, prev = [], 0.0
    for r in raw:
        e = min(1.0, r / top)
        prev = e if e > prev else prev * 0.82 + e * 0.18
        env.append(prev)
    return env


def _subscribe_ass(path, seconds, font, starts=(3.5,), dur=6.5):
    """Red SUBSCRIBE pill that pops in at the bottom right, gets 'clicked' (turns grey, SUBSCRIBED) and fades."""
    ph = int(min(W, H) * 0.11)
    pw = int(ph * 3.9)
    r = ph / 2
    cx, cy = W - 34 - pw // 2, int(H * 0.86)
    word = "SUBSCRIBE"  # always English
    done = "SUBSCRIBED"
    k = 0.5523
    def circ(ox):
        return (f"m {ox:.0f} {r:.0f} b {ox:.0f} {r * (1 - k):.0f} {ox + r * (1 - k):.0f} 0 {ox + r:.0f} 0 "
                f"b {ox + r * (1 + k):.0f} 0 {ox + 2 * r:.0f} {r * (1 - k):.0f} {ox + 2 * r:.0f} {r:.0f} "
                f"b {ox + 2 * r:.0f} {r * (1 + k):.0f} {ox + r * (1 + k):.0f} {2 * r:.0f} {ox + r:.0f} {2 * r:.0f} "
                f"b {ox + r * (1 - k):.0f} {2 * r:.0f} {ox:.0f} {r * (1 + k):.0f} {ox:.0f} {r:.0f}")
    pill = f"{circ(0)} {circ(pw - 2 * r)} m {r:.0f} 0 l {pw - r:.0f} 0 {pw - r:.0f} {ph} {r:.0f} {ph}"
    ev = []
    for start in starts:
        ev += _subscribe_events(start, dur, cx, cy, ph, pill, word, done)
    Path(path).write_text(_ass_head(font) + "\n".join(ev) + "\n", encoding="utf-8")


def _subscribe_events(start, dur, cx, cy, ph, pill, word, done):
    t0, t1, tc = ass_time(start), ass_time(start + dur), 3.0 * 1000
    pop = "\\fscx40\\fscy40\\t(0,260,\\fscx112\\fscy112)\\t(260,420,\\fscx100\\fscy100)"
    press = f"\\t({int(tc)},{int(tc) + 120},\\fscx92\\fscy92)\\t({int(tc) + 120},{int(tc) + 260},\\fscx100\\fscy100)"
    ev = [
        f"Dialogue: 6,{t0},{t1},GHOST,,0,0,0,,{{\\an5\\pos({cx},{cy})\\bord0\\shad0\\1c&H001010E0&\\fad(0,350){pop}{press}"
        f"\\t({int(tc)},{int(tc) + 160},\\1c&H00404040&)\\p1}}{pill}{{\\p0}}",
        f"Dialogue: 7,{t0},{ass_time(start + 3.0)},TITLE,,0,0,0,,{{\\an5\\pos({cx},{cy})\\fs{int(ph * 0.46)}\\bord0\\shad0\\fad(120,0)"
        f"\\fscx40\\fscy40\\t(0,260,\\fscx112\\fscy112)\\t(260,420,\\fscx100\\fscy100)}}{word}",
        f"Dialogue: 7,{ass_time(start + 3.0)},{t1},TITLE,,0,0,0,,{{\\an5\\pos({cx},{cy})\\fs{int(ph * 0.42)}\\bord0\\shad0\\fad(80,350)}}{done}",
        # click ripple
        f"Dialogue: 5,{ass_time(start + 3.0)},{ass_time(start + 3.5)},GHOST,,0,0,0,,{{\\an5\\pos({cx},{cy})\\bord3\\3c&H00FFFFFF&\\1a&HFF&\\shad0"
        f"\\fscx100\\fscy100\\t(0,500,\\fscx135\\fscy150\\3a&HFF&)\\p1}}{pill}{{\\p0}}",
    ]
    return ev


def _cutout(photo, work_png):
    """Person without background (free rembg model). Returns RGBA image or None."""
    from PIL import Image, ImageFilter
    try:
        if Path(work_png).exists():
            return Image.open(work_png).convert("RGBA")
        src = Image.open(photo)
        if src.mode in ("RGBA", "LA") or "transparency" in src.info:   # already cut out by hand
            import numpy as np
            out = src.convert("RGBA")
            arr = np.asarray(out).copy()
            al = arr[..., 3].astype(np.float32)
            al = np.clip((al - 60) / (235 - 60), 0, 1) * 255          # drop the faint halo / specks around the edge
            arr[..., 3] = al.astype(np.uint8)
            out = Image.fromarray(arr, "RGBA")
            core = out.getchannel("A").point(lambda v: 255 if v > 200 else 0).filter(ImageFilter.MinFilter(9))
            bbox = core.getbbox()
            if bbox:
                out = out.crop((max(0, bbox[0] - 6), max(0, bbox[1] - 6), min(out.width, bbox[2] + 6), min(out.height, bbox[3] + 6)))
                out.save(work_png)
                return out
        from rembg import remove, new_session
        img = Image.open(photo).convert("RGB")
        side = 1024
        r = side / max(img.size)
        img = img.resize((int(img.width * r), int(img.height * r)), Image.LANCZOS)
        try:
            out = remove(img, session=new_session("isnet-general-use")).convert("RGBA")
        except Exception:
            out = remove(img, session=new_session("u2net_human_seg")).convert("RGBA")
        bbox = out.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
        if not bbox:
            return None
        out = out.crop(bbox)
        al = out.getchannel("A").filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
        out.putalpha(al)
        out.save(work_png)
        return out
    except Exception as e:
        log(f"  background removal not available ({str(e)[:120]}); using soft-edged portrait")
        return None


def make_split_portrait(photo, out_png):
    """Full-frame overlay: soft dark shade behind the subtitle side + the person (background removed,
    big, bottom-left, bleeding off the edges). Falls back to a soft-edged picture if cutout is impossible."""
    from PIL import Image
    import numpy as np
    (px, py, pw, ph), (tx, ty, tw, th) = split_geometry()
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # shade behind the text (left edge fades out so it blends with the person)
    xs = np.clip((np.arange(W) - (tx - W * 0.30)) / (W * 0.40), 0, 1)
    xs = xs * xs * (3 - 2 * xs)
    shade = np.zeros((H, W, 4), dtype=np.uint8)
    shade[..., 3] = (xs[None, :] * 85).astype(np.uint8)
    pass  # (no shade: it would dim the burned-in subtitles)
    cut = _cutout(photo, Path(out_png).with_name("cutout.png"))
    if cut is not None:
        ph2 = int(H * (0.86 if VERTICAL else 0.98))
        pw2 = int(cut.width * ph2 / cut.height)
        maxw = int(W * (0.50 if VERTICAL else 0.42))
        if pw2 > maxw:   # keep the person clear of the subtitle side
            ph2, pw2 = int(ph2 * maxw / pw2), maxw
        cut = cut.resize((pw2, ph2), Image.LANCZOS)
        x = int(W * (0.235 if VERTICAL else 0.21)) - pw2 // 2
        if x < 0:
            cut = cut.crop((-x, 0, pw2, ph2))
            x = 0
        cut_full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        cut_full.paste(cut, (x, H - ph2))
        canvas = Image.alpha_composite(canvas, cut_full)
    else:
        img = Image.open(photo).convert("RGB")
        r = max(pw / img.width, ph / img.height)
        img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
        img = img.crop(((img.width - pw) // 2, (img.height - ph) // 2, (img.width - pw) // 2 + pw, (img.height - ph) // 2 + ph))
        a = np.ones((ph, pw), dtype=np.float32)
        a *= np.clip(np.arange(pw)[::-1] / max(8, int(pw * 0.22)), 0, 1)[None, :]
        fy = max(8, int(ph * 0.08))
        a *= np.clip(np.minimum(np.arange(ph), np.arange(ph)[::-1]) / fy, 0, 1)[:, None]
        a = a * a * (3 - 2 * a)
        tile = Image.fromarray(np.dstack([np.asarray(img), (a * 255).astype(np.uint8)]), "RGBA")
        canvas.alpha_composite(tile, (px, py))
    canvas.save(out_png)


def add_overlays(mp4, wav, duration, scene_no, work, font, fontsdir, starts=None):
    """Second pass on a finished scene: pulsing speaker picture (top right) and/or the SUBSCRIBE animation."""
    photo = OVERLAY["photo"]
    split = OVERLAY.get("layout") == "split" and bool(photo)
    pray = OVERLAY.get("layout") == "prayer" and bool(photo)
    sub = OVERLAY["subscribe"] and (bool(starts) or (scene_no % 3 == 1 and duration >= 11))
    if not photo and not sub:
        return
    mp4 = Path(mp4)
    tmp = mp4.with_suffix(".fx.mp4")
    inputs = ["-i", str(mp4)]
    chain, last = [], "0:v"
    size = int(prayer_geometry()[3] * 1.62) if pray else int(min(W, H) * 0.30)
    frames = int(duration * FPS) + 2
    if split:
        png = work / "portrait_split.png"
        if not png.exists():
            (make_prayer_icon if OVERLAY.get("layout") == "prayer" else make_split_portrait)(photo, png)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(png)]
        chain.append("[0:v][1:v]overlay=x=0:y=0:shortest=1[o]")
        last = "o"
    elif photo:
        inputs += ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{size}x{size}", "-r", str(FPS), "-i", "-"]
        if pray:   # pulsing round picture on top of the text panel
            ox, oy = W // 2 - size // 2, prayer_geometry()[2] - size // 2
        else:
            ox, oy = W - size - int(W * 0.03), int(H * 0.06)
        chain.append(f"[0:v][1:v]overlay=x={ox}:y={oy}:shortest=1[o]")
        last = "o"
    if sub:
        ass = work / f"fx_{scene_no:04d}.ass"
        _subscribe_ass(ass, duration, font, tuple(starts) if starts else (3.5,))
        ass_esc = str(ass).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        fd = str(fontsdir).replace(":", "\\:")
        chain.append(f"[{last}]subtitles='{ass_esc}':fontsdir='{fd}'[o2]")
        last = "o2"
    chain.append(f"[{last}]format=yuv420p[vout]")
    cmd = (["ffmpeg", "-y", "-v", "error"] + inputs + ["-filter_complex", ";".join(chain), "-map", "[vout]", "-map", "0:a",
           "-c:v", "libx264", "-preset", "superfast", "-crf", ENC["crf"], "-maxrate", ENC["maxrate"], "-bufsize", ENC["bufsize"],
           "-r", str(FPS), "-g", str(FPS * 2), "-c:a", "copy", "-video_track_timescale", "15360"] + (["-movflags", "+faststart"] if starts is not None else []) + [str(tmp)])
    if not photo or split:
        run(cmd)
    else:
        from PIL import Image, ImageDraw
        base = Image.open(photo).convert("RGB")
        side = min(base.size)
        base = base.crop(((base.width - side) // 2, (base.height - side) // 2, (base.width + side) // 2, (base.height + side) // 2))
        d0 = int(size * 0.74)
        base = base.resize((d0, d0), Image.LANCZOS)
        mask = Image.new("L", (d0, d0), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, d0 - 1, d0 - 1), fill=255)
        circle = Image.new("RGBA", (d0, d0), (0, 0, 0, 0))
        circle.paste(base, (0, 0), mask)
        env = _envelope(wav, FPS, frames)
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for i in range(frames):
                e = env[i] if i < len(env) else 0.0
                sc_ = 1.0 + 0.16 * e
                dd = int(d0 * sc_)
                frame = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                dr = ImageDraw.Draw(frame)
                cxy = size // 2
                ring_r = d0 / 2 * (1.12 + 0.30 * e)  # pulse ring grows with the voice
                dr.ellipse((cxy - ring_r, cxy - ring_r, cxy + ring_r, cxy + ring_r), outline=(255, 215, 55, int(60 + 170 * e)), width=max(3, size // 45))
                pic = circle.resize((dd, dd), Image.BILINEAR)
                rim = ImageDraw.Draw(pic)
                rim.ellipse((0, 0, dd - 1, dd - 1), outline=(255, 255, 255, 255), width=max(3, size // 60))
                frame.alpha_composite(pic, (cxy - dd // 2, cxy - dd // 2))
                proc.stdin.write(frame.tobytes())
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass
        err = proc.stderr.read().decode("utf-8", "ignore")
        if proc.wait() != 0:
            raise RuntimeError(f"speaker picture pass failed: {err[-400:]}")
    tmp.replace(mp4)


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
        out.append(f"{n}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{plain(c[key])}\n")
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
    ap.add_argument("--language", default="es", help="narration language: " + ", ".join(LANGUAGES))
    ap.add_argument("--voice", default="auto", help="auto, a short name (" + ", ".join(VOICES) + ") or a full Edge voice name")
    ap.add_argument("--rate", default="-6%", help="speaking speed, e.g. -6%% (calmer) or +0%%")
    ap.add_argument("--subtitles", default="en", help="second subtitle line language code, or 'none'")
    ap.add_argument("--english", default=None, help=argparse.SUPPRESS)  # old name: true/false
    ap.add_argument("--text-size", default="normal", choices=list(TEXT_SCALES))
    ap.add_argument("--backgrounds", default="stock", choices=["stock", "own", "mix"],
                    help="stock footage, your own clips (Drive folder), or a mix of both")
    ap.add_argument("--speaker-photo", default="", help="Google Drive link (anyone with the link) or repo:path of a picture shown in a small circle that pulses with the voice")
    ap.add_argument("--subscribe-button", default="no", help="yes = animated SUBSCRIBE button every few scenes")
    ap.add_argument("--caption-y", default="0.75", help="how far down the captions sit (0.75 = low, 0.5 = middle, 0.38 = upper third)")
    ap.add_argument("--caption-lang", default="both", choices=["both", "en"],
                    help="both = narration + second language lines, en = only the second language line, bigger, with key words highlighted")
    ap.add_argument("--layout", default="split", choices=["split", "classic", "prayer"],
                    help="prayer = text box over calm footage (title on top, prayer text in a rounded panel); split = standard look: portrait on the left, word-by-word karaoke subtitles on the right; classic = old centred captions")
    ap.add_argument("--highlight", default="gold", help="key word look: gold or purple (a purple box behind the word)")
    ap.add_argument("--title-card", default="yes", help="yes = open with a 2 second title card (also saved as thumbnail.jpg), thumb = no title in the video, only thumbnail.jpg, no = nothing")
    ap.add_argument("--clips-folder", default="", help="link to a Google Drive folder shared as 'anyone with the link'")
    ap.add_argument("--clips-dir", default="", help="local folder of your own clips (testing)")
    ap.add_argument("--channel", default="", help="channel name shown small in the top-left corner")
    ap.add_argument("--format", default="horizontal", choices=["horizontal", "vertical"],
                    help="horizontal 16:9 (YouTube) or vertical 9:16 (Shorts, TikTok, Reels)")
    ap.add_argument("--style", default="classic", choices=["classic", "dynamic"],
                    help="classic: calm, long clips. dynamic: punchy lines, fast cuts, glitch text, cinematic look")
    ap.add_argument("--font", default="Montserrat")
    ap.add_argument("--out", default="out")
    ap.add_argument("--work", default="work")
    ap.add_argument("--config", default="", help="JSON from the app (draft_only, draft_text)")
    ap.add_argument("--draft-only", type=lambda v: str(v).lower() in ("1", "true", "yes"), default=False)
    ap.add_argument("--draft-text", default="")
    ap.add_argument("--offline-test", action="store_true",
                    help="no internet: canned script, tone audio, gradient backgrounds")
    args = ap.parse_args()
    if args.config.strip():
        for k, v in json.loads(args.config).items():
            if k in ("draft_only", "draft_text", "title_card", "rate", "speaker_photo", "subscribe_button", "highlight", "caption_y", "caption_lang", "layout") and v not in ("", None):
                setattr(args, k, (str(v).lower() in ("1", "true", "yes")) if k == "draft_only" else v)
            elif k in ("crf", "maxrate", "bufsize") and v not in ("", None):
                ENC[k] = str(v)
            elif k in ("sentence_gap", "paragraph_gap") and v not in ("", None):
                SESSION_GAPS[k] = float(v)
            elif k == "outro_banner":
                OUTRO["on"] = str(v).lower() in ("1", "true", "yes", "on")
            elif k == "outro_minutes" and v not in ("", None):
                OUTRO["minutes"] = float(v)
            elif k == "outro_time_text" and v:
                OUTRO["time_text"] = str(v)
            elif k == "outro_time_spoken" and v:
                OUTRO["time_spoken"] = str(v)
    args.draft_text = unpack_text(args.draft_text)

    set_format(args.format == "vertical", args.text_size)
    STYLE["dynamic"] = args.style == "dynamic" and str(args.layout).lower() != "split"
    if STYLE["dynamic"]:
        args.rate = "+0%" if args.rate == "-6%" else args.rate  # a bit more energy
        log("Style: dynamic (fast cuts, kinetic text, cinematic grade)")
    if str(args.layout).lower() == "prayer":  # livelier pace, shorter pauses after full stops
        if args.rate == "-6%":
            args.rate = "+8%"
        globals()["SENTENCE_GAP"] = SESSION_GAPS.get("sentence_gap", 0.12)
        globals()["PARAGRAPH_GAP"] = SESSION_GAPS.get("paragraph_gap", 0.35)
    if SESSION_GAPS:  # long calm sessions: explicit pauses between lines
        globals()["SENTENCE_GAP"] = SESSION_GAPS.get("sentence_gap", SENTENCE_GAP)
        globals()["PARAGRAPH_GAP"] = SESSION_GAPS.get("paragraph_gap", PARAGRAPH_GAP)
    LANG["main"] = args.language.lower().strip() or "es"
    sub = args.subtitles.lower().strip()
    if args.english is not None and str(args.english).lower() in ("0", "false", "no", "n"):
        sub = "none"
    LANG["sub"] = "" if sub in ("", "none", "off", LANG["main"]) else sub
    english = bool(LANG["sub"])
    voice = pick_voice(args.voice, LANG["main"])
    log(f"Language: {lang_name(LANG['main'])}, subtitles: {lang_name(LANG['sub']) if LANG['sub'] else 'none'}, voice: {voice}")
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
                       os.environ.get("GDRIVE_API_KEY", "").strip(),
                       args.clips_dir or (args.clips_folder[5:] if args.clips_folder.startswith("repo:") else "")) or None
        if not own:
            log("Your clips folder is empty or unreadable" + (", using stock footage instead." if pexels or not args.offline_test else "."))
            if not pexels and not args.offline_test:
                pexels = StockFootage(work / "clips", pixabay_key, pexels_key) or None
    if pexels:
        log("Stock footage from: " + pexels.names())
    if not pexels and not own:
        log("No footage source: using animated gradient backgrounds.")

    n_planned = max(1, math.ceil(target / 60 / CHAPTER_MINUTES))
    draft_chapters = None
    if args.draft_text:
        outline, draft_chapters = text_to_draft(args.draft_text)
        n_planned = len(draft_chapters)
        target = sum(count_words(ps) for _, ps in draft_chapters) / WORDS_PER_MINUTE * 60
        log(f"Making the video from your edited draft: {n_planned} chapters, about {target / 60:.0f} minutes")
    elif args.offline_test:
        outline = {"title_es": args.topic, "title_en": args.topic, "description_es": args.topic,
                   "chapters": [{"title_es": f"Capítulo {i + 1}"} for i in range(n_planned)]}
    else:
        log(f"Writing outline: {n_planned} chapters for {target / 60:.0f} minutes")
        outline = make_outline(args.topic, n_planned)
    log(f"Title: {outline.get('title_es')}")

    if args.draft_only:
        words_total = int(target / 60 * WORDS_PER_MINUTE)
        chapters, written, ci, fails = [], 0, 0, 0
        while written < words_total * 0.97 and ci < n_planned * 3 + 6:
            words = int(min(CHAPTER_MINUTES * WORDS_PER_MINUTE, max(words_total - written, 150)))
            if args.offline_test:
                paras = offline_chapter(ci)
            else:
                paras = None
                for attempt in range(3):
                    try:
                        log(f"Chapter {ci + 1}: writing ~{words} words")
                        paras = make_chapter(args.topic, outline, ci, max(n_planned, ci + 1), [c[0] for c in chapters], words)
                        break
                    except Exception as e:
                        log(f"  chapter {ci + 1} problem: {e}")
                        time.sleep(15)
                time.sleep(6)
            if paras:
                title_ch = outline["chapters"][ci]["title_es"] if ci < len(outline["chapters"]) else f"Extra {ci + 1}"
                chapters.append((title_ch, paras))
                written += count_words(paras)
                fails = 0
            else:
                fails += 1
                if fails >= 4:
                    raise RuntimeError("the script writer kept failing (free limit reached?)")
            ci += 1
        (out / "draft.txt").write_text(draft_to_text(outline, chapters), encoding="utf-8")
        log(f"Draft written: {len(chapters)} chapters, {written} words. No video made.")
        return

    chapter_words = int(min(CHAPTER_MINUTES, target / 60) * WORDS_PER_MINUTE)
    stop_at = target - max(15.0, target * 0.03)  # within 15 s (or 3%) of the target is close enough
    max_chapters = n_planned * 3 + 6

    # Writer + voice run in a background thread one chapter ahead, while this
    # thread renders, so the slow parts overlap.
    chapters_q = queue.Queue(maxsize=1)

    def producer():
        voiced, ch_index, done_titles, failures = 0.0, 0, [], 0
        try:
            if draft_chapters is not None:
                for ci, (title_ch, paras) in enumerate(draft_chapters):
                    log(f"Chapter {ci + 1}: voicing {sum(len(p['sentences']) for p in paras)} sentences")
                    scenes = voice_paragraphs(paras, work, voice, args.rate, args.offline_test, f"c{ci:03d}")
                    chapters_q.put(("chapter", scenes))
                if OUTRO["on"]:
                    log(f"Closing banner: {OUTRO['minutes']:.0f} minutes")
                    chapters_q.put(("chapter", make_outro_scenes(work, voice, args.rate, args.offline_test)))
                chapters_q.put(("end", None))
                return
            while voiced < stop_at and ch_index < max_chapters:
                remaining_min = (target - voiced) / 60
                words = int(min(chapter_words, max(remaining_min, 0.25) * WORDS_PER_MINUTE))
                total_chapters = max(n_planned, ch_index + 1)
                paras = None
                if args.offline_test:
                    paras = offline_chapter(ch_index)
                else:
                    for attempt in range(3):
                        try:
                            log(f"Chapter {ch_index + 1}: writing ~{words} words" + (f" (retry {attempt})" if attempt else ""))
                            paras = make_chapter(args.topic, outline, ch_index, total_chapters, done_titles, words)
                            break
                        except Exception as e:
                            log(f"  chapter {ch_index + 1} problem: {e}")
                            time.sleep(15)
                    time.sleep(6)  # stay inside free-tier per-minute limits
                title_ch = (outline["chapters"][ch_index]["title_es"]
                            if ch_index < len(outline["chapters"]) else f"Extra {ch_index + 1}")
                if not paras:
                    failures += 1
                    log(f"  skipping chapter {ch_index + 1}")
                    if failures >= 4:
                        raise RuntimeError("the script writer kept failing (free limit reached?)")
                    ch_index += 1
                    continue
                failures = 0
                done_titles.append(title_ch)
                log(f"Chapter {ch_index + 1}: voicing {sum(len(p['sentences']) for p in paras)} sentences")
                scenes = voice_paragraphs(paras, work, voice, args.rate, args.offline_test, f"c{ch_index:03d}")
                voiced += sum(sc["duration"] for sc in scenes)
                chapters_q.put(("chapter", scenes))
                ch_index += 1
        except Exception as e:
            chapters_q.put(("error", e))
        chapters_q.put(("end", None))

    threading.Thread(target=producer, daemon=True).start()

    scene_files, all_cues = [], []
    if outline.get("thumb"):
        (out / "thumbnail.txt").write_text(outline["thumb"], encoding="utf-8")
    chapter_starts = []
    elapsed = 0.0
    problem = None
    card_mode = str(args.title_card).lower()
    use_card = card_mode not in ("no", "false", "0", "off", "thumb", "thumbnail")
    if card_mode in ("thumb", "thumbnail"):
        # no title at all in the video: only make the thumbnail picture
        try:
            render_titlecard(work / "title_unused.mp4", work / "title.ass", args.font, fontsdir, outline.get("title_es", args.topic),
                             outline.get("title_en", ""), args.channel, out / "thumbnail.jpg")
        except Exception as e:
            log(f"  thumbnail not made: {e}")
        title_free = True
    else:
        title_free = False
    if use_card:
        try:
            card = scenes_dir / "scene_title.mp4"
            render_titlecard(card, work / "title.ass", args.font, fontsdir, outline.get("title_es", args.topic),
                             outline.get("title_en", ""), args.channel, out / "thumbnail.jpg")
            scene_files.append(card)
            elapsed += 2.0
        except Exception as e:
            log(f"  title card skipped: {e}")
            use_card = False
    OVERLAY["layout"] = str(args.layout).lower()
    if OVERLAY["layout"] in ("split", "prayer") and not str(args.speaker_photo).strip():
        args.speaker_photo = "repo:assets/host-jabari.jpg"     # the channel's face (God & I)
    OVERLAY["photo"] = load_speaker_photo(args.speaker_photo, work)
    if OVERLAY["layout"] == "prayer":
        STYLE["dynamic"] = False
    if OVERLAY["layout"] == "split" and not OVERLAY["photo"]:
        OVERLAY["layout"] = "classic"
        log("  split layout needs a portrait; none found, using classic captions")
    OVERLAY["subscribe"] = str(args.subscribe_button).lower() in ("yes", "true", "1", "on")
    OVERLAY["highlight"] = str(args.highlight).lower()
    OVERLAY["caption_lang"] = str(args.caption_lang).lower()
    try:
        OVERLAY["caption_y"] = min(0.8, max(0.3, float(args.caption_y)))
    except Exception:
        OVERLAY["caption_y"] = 0.75

    def render_job(fn, fargs, sc_, mp4_, scene_no):
        fn(*fargs)
        try:
            add_overlays(mp4_, sc_["wav"], sc_["duration"], scene_no, work, args.font, fontsdir)
        except Exception as e:  # the plain scene is still good
            log(f"  picture/subscribe overlay skipped on scene {scene_no}: {e}")

    pool = ThreadPoolExecutor(max_workers=2)
    try:
        while True:
            kind, payload = chapters_q.get()
            if kind == "end":
                break
            if kind == "error":
                problem = payload
                continue
            chapter_starts.append(elapsed)
            # pick footage in order (keeps clip choices unique), then render two scenes at a time
            jobs = []
            for sc in payload:
                idx = len(scene_files) + len(jobs)
                if own and pexels:
                    source = own if idx % 2 == 0 else pexels
                else:
                    source = own or pexels
                ass = work / f"scene_{idx:04d}.ass"
                title = (outline.get("title_es", args.topic), outline.get("title_en", "")) if (idx == 0 and not use_card and not title_free) else None
                mp4 = scenes_dir / f"scene_{idx:04d}.mp4"
                shots = []
                if STYLE["dynamic"] and source:
                    for d in shot_plan(sc):
                        if own and pexels:  # mix: alternate sources shot by shot
                            src = own if random.random() < 0.5 else pexels
                        else:
                            src = source
                        sh = src.shot(d, sc["search"]) or (pexels.shot(d) if pexels and src is not pexels else None)
                        if not sh:
                            break
                        shots.append((sh[0], sh[1], d, sh[3]))
                if shots:
                    clips = []
                    cues = dyn_cues(sc["lines"])
                    try:
                        make_sfx(work)
                        mix_sfx(sc["wav"], sfx_events([x[2] for x in shots], cues, idx == (1 if use_card else 0)))
                    except Exception as e:
                        log(f"  sound effects skipped: {e}")
                    write_ass_dynamic(ass, cues, english, args.font, args.channel, title, sc["duration"])
                    fut = pool.submit(render_job, render_scene_dynamic, (sc, shots, mp4, ass, fontsdir), sc, mp4, idx)
                else:
                    clips = source.clips_for(sc["search"], sc["duration"]) if source else []
                    if source and not clips:
                        log(f"  no footage for '{sc['search']}', using gradient")
                    if STYLE["dynamic"]:
                        cues = dyn_cues(sc["lines"])
                        write_ass_dynamic(ass, cues, english, args.font, args.channel, title, sc["duration"])
                    else:
                        cues = caption_cues(sc["lines"])
                        if sc.get("banner"):
                            write_ass_banner(ass, args.channel, sc["duration"], outline.get("title_es", ""), sc.get("banner_first", False))
                        elif OVERLAY["layout"] == "prayer":
                            write_ass_prayer(ass, sc["lines"], args.channel, sc["duration"],
                                             english and OVERLAY["caption_lang"] == "en", outline.get("title_es", ""))
                        elif OVERLAY["layout"] == "split":
                            write_ass_karaoke(ass, sc["lines"], args.font, args.channel, sc["duration"],
                                              english and OVERLAY["caption_lang"] == "en")
                        else:
                            write_ass(ass, cues, english, args.font, args.channel, title, sc["duration"])
                    fut = pool.submit(render_job, render_scene, (sc, clips, mp4, ass, GRADIENTS[idx % len(GRADIENTS)], fontsdir), sc, mp4, idx)
                jobs.append((fut, sc, clips, source, cues, ass, mp4, shots))
            for fut, sc, clips, source, cues, ass, mp4, shots in jobs:
                try:
                    fut.result()
                except Exception as first_err:
                    # one bad clip must not end the whole video: try again with different footage
                    done_ok = False
                    for attempt in (1, 2):
                        log(f"  scene {len(scene_files) + 1} failed ({first_err}); retry {attempt} with other footage")
                        try:
                            mp4.unlink(missing_ok=True)
                            if shots:
                                alt = pexels or source
                                new = []
                                for d in shot_plan(sc):
                                    sh = alt.shot(d)
                                    if not sh:
                                        break
                                    new.append((sh[0], sh[1], d, sh[3]))
                                render_scene_dynamic(sc, new or shots, mp4, ass, fontsdir)
                            else:
                                idx2 = len(scene_files)
                                nclips = source.clips_for(sc["search"], sc["duration"]) if source else []
                                render_scene(sc, nclips, mp4, ass, GRADIENTS[idx2 % len(GRADIENTS)], fontsdir)
                            try:
                                add_overlays(mp4, sc["wav"], sc["duration"], len(scene_files), work, args.font, fontsdir)
                            except Exception as e3:
                                log(f"  overlay skipped: {e3}")
                            done_ok = True
                            break
                        except Exception as e2:
                            first_err = e2
                    if not done_ok:
                        raise first_err
                scene_files.append(mp4)
                for c in cues:
                    all_cues.append({**c, "start": c["start"] + elapsed, "end": c["end"] + elapsed})
                elapsed += sc["duration"]
                sc["wav"].unlink(missing_ok=True)
                ass.unlink(missing_ok=True)
                if source is pexels and not STYLE["dynamic"]:
                    for clip in clips:  # free disk space; stock clips are never reused
                        clip[0].unlink(missing_ok=True)
                log(f"  scene {len(scene_files)} done ({sc['duration']:.0f}s) - total {elapsed / 60:.1f} / {target / 60:.0f} min")
    except Exception as e:
        problem = e
    pool.shutdown(wait=True)

    if problem is not None:
        log(f"PROBLEM: {problem}")
        if not scene_files:
            raise RuntimeError(f"No video could be made: {problem}")
        log(f"Saving the {elapsed / 60:.1f} minutes made so far instead of losing them.")

    if STYLE["dynamic"] and scene_files:
        try:
            end_mp4 = scenes_dir / "scene_end.mp4"
            render_endcard(end_mp4, work / "end.ass", args.font, fontsdir)
            scene_files.append(end_mp4)
            elapsed += 5.0
        except Exception as e:
            log(f"  end card skipped: {e}")
    log("Joining scenes")
    lst = work / "scenes.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in scene_files))
    final = out / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-c", "copy", "-movflags", "+faststart", str(final)])
    for p in scene_files:
        p.unlink(missing_ok=True)

    write_srt(out / f"subtitles_{LANG['main']}.srt", all_cues, "es")
    if LANG["sub"]:
        write_srt(out / f"subtitles_{LANG['sub']}.srt", all_cues, "en")
    desc_text = outline.get("description_es", "")
    try:
        if LANG["main"] == "es":
            titles_ch = [c["title_es"] for c in outline.get("chapters", [])]
            if len(titles_ch) > len(chapter_starts):
                titles_ch = titles_ch[:len(chapter_starts)]
            desc_text = build_description(outline, titles_ch, chapter_starts[:len(titles_ch)], args.channel)
    except Exception as e:
        log(f"  full description skipped: {e}")
    (out / "youtube.txt").write_text(
        f"TITLE: {outline.get('title_es', '')}\nTITLE ({LANG['sub'] or '-'}): {outline.get('title_en', '')}\n\n"
        f"DESCRIPTION:\n{desc_text}\n", encoding="utf-8")
    size_mb = final.stat().st_size / 1e6
    log(f"Done: {final} - {elapsed / 60:.1f} min, {size_mb:.0f} MB")
    summary = {"title_es": outline.get("title_es"), "title_en": outline.get("title_en"),
               "format": args.format,
               "minutes": round(elapsed / 60, 1), "size_mb": round(size_mb),
               "requested_minutes": round(target / 60, 1),
               "problem": str(problem) if problem is not None else ""}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

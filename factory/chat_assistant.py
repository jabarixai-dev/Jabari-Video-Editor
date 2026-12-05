#!/usr/bin/env python3
"""
Live chat assistant for YouTube livestreams.

Reads the live chat every 10-20 seconds and, with a free AI (Groq, then
OpenRouter :free, then Gemini), posts short, warm replies:
  - welcomes new viewers (once each)
  - answers questions and requests
  - thanks Super Chats and new members
It skips spam, links and its own messages, never starts conversations on its
own, and says clearly that it is an AI assistant.

Env:
  YT_REFRESH_TOKEN   refresh token for the account that posts (a Brand Account
                     like "Asistente 🤖", or your own channel)
  GDRIVE_CLIENT_ID / GDRIVE_CLIENT_SECRET   the same Google OAuth client as Drive
  GROQ_API_KEY / OPENROUTER_API_KEY / GEMINI_API_KEY   (same as the video factory)

Usage:
  chat_assistant.py --stream <link | video id | @handle | empty> [--language es] [--hours 3]
  chat_assistant.py --test      (no YouTube: shows replies to sample messages)
"""

import argparse
import os
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from make_video import ai_json, available_writers, lang_name, log  # noqa: E402

YT = "https://www.googleapis.com/youtube/v3"
QUOTA = {"list": 5, "insert": 20, "search": 100, "small": 1}
DAILY_LIMIT = 10000
RESERVE = 400            # never spend the last units of the day
MAX_LEN = 200            # YouTube chat message limit
URL_RE = re.compile(r"(https?://\S+|www\.\S+|\b\S+\.(com|net|org|io|me|ly|gg|tv)\b\S*)", re.I)

INTRO_NAMED = {
    "es": "¡Hola! Soy {n}, la asistente con IA de este canal 🤖 Escribe tus preguntas o peticiones y te respondo. Bienvenidos 💛",
    "en": "Hi! I'm {n}, this channel's AI assistant 🤖 Type your questions or requests and I'll reply. Welcome 💛",
    "fr": "Bonjour ! Je suis {n}, l'assistante IA de cette chaîne 🤖 Écrivez vos questions et je vous réponds. Bienvenue 💛",
    "pt": "Olá! Sou {n}, a assistente com IA deste canal 🤖 Escreva suas perguntas e eu respondo. Bem-vindos 💛",
    "de": "Hallo! Ich bin {n}, die KI-Assistentin dieses Kanals 🤖 Schreibt eure Fragen, ich antworte. Willkommen 💛",
    "it": "Ciao! Sono {n}, l'assistente IA di questo canale 🤖 Scrivete le vostre domande e vi rispondo. Benvenuti 💛",
}


def short_name(title):
    """'Luna 🤖' -> 'Luna', 'Esperanza IA' -> 'Esperanza'."""
    n = re.sub(r"[^\w\s'.-]", "", title or "", flags=re.U)
    n = re.sub(r"\b(IA|AI|bot|asistente|assistant)\b", "", n, flags=re.I)
    return re.sub(r"\s+", " ", n).strip(" -.'")[:30]


INTRO = {
    "es": "¡Hola! Soy el asistente con IA de este canal 🤖 Escribe tus preguntas o peticiones y te respondo. Bienvenidos 💛",
    "en": "Hi! I'm this channel's AI assistant 🤖 Type your questions or requests and I'll reply. Welcome 💛",
    "fr": "Bonjour ! Je suis l'assistant IA de cette chaîne 🤖 Écrivez vos questions et je vous réponds. Bienvenue 💛",
    "pt": "Olá! Sou o assistente com IA deste canal 🤖 Escreva suas perguntas e eu respondo. Bem-vindos 💛",
    "de": "Hallo! Ich bin der KI-Assistent dieses Kanals 🤖 Schreibt eure Fragen, ich antworte. Willkommen 💛",
    "it": "Ciao! Sono l'assistente IA di questo canale 🤖 Scrivete le vostre domande e vi rispondo. Benvenuti 💛",
}


class Quota:
    def __init__(self):
        self.used = 0

    def spend(self, kind):
        self.used += QUOTA[kind]

    def left(self):
        return DAILY_LIMIT - RESERVE - self.used


class YouTube:
    def __init__(self, quota):
        self.quota = quota
        self.token, self.expires = None, 0

    def auth(self):
        if self.token and time.time() < self.expires - 120:
            return self.token
        cid = (os.environ.get("YT_CLIENT_ID") or os.environ.get("GDRIVE_CLIENT_ID", "")).strip()
        sec = (os.environ.get("YT_CLIENT_SECRET") or os.environ.get("GDRIVE_CLIENT_SECRET", "")).strip()
        ref = os.environ.get("YT_REFRESH_TOKEN", "").strip()
        if not (cid and sec and ref):
            sys.exit("YT_REFRESH_TOKEN (and the Google client id/secret) secrets are missing. See README: Live chat assistant.")
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": cid, "client_secret": sec, "refresh_token": ref, "grant_type": "refresh_token"}, timeout=60)
        if r.status_code != 200:
            sys.exit(f"Google sign-in failed ({r.status_code}): {r.text[:300]}\n"
                     "If it says invalid_grant or invalid_scope, make a new YT_REFRESH_TOKEN with the "
                     "https://www.googleapis.com/auth/youtube.force-ssl scope.")
        j = r.json()
        self.token, self.expires = j["access_token"], time.time() + int(j.get("expires_in", 3600))
        return self.token

    def call(self, method, path, kind, params=None, body=None):
        self.quota.spend(kind)
        for attempt in range(4):
            try:
                r = requests.request(method, f"{YT}/{path}", params=params, json=body, timeout=60,
                                     headers={"Authorization": f"Bearer {self.auth()}"})
            except Exception as e:
                log(f"  network problem: {e}")
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code >= 500:
                time.sleep(5 * (attempt + 1))
                continue
            return r
        raise RuntimeError(f"YouTube {path} kept failing")


def hint(r):
    t = r.text
    if "accessNotConfigured" in t or "has not been used" in t or "is disabled" in t:
        return ("Turn on 'YouTube Data API v3' in the same Google Cloud project as your OAuth client "
                "(APIs & Services > Library), wait 2 minutes, try again.")
    if "insufficientPermissions" in t or "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in t:
        return "The YT_REFRESH_TOKEN was made without the youtube.force-ssl scope. Make a new one."
    if "quotaExceeded" in t:
        return "YouTube's free daily limit is used up. It resets at midnight Pacific time (9am Nigeria time)."
    if "liveChatEnded" in t:
        return "The live chat has ended."
    if "liveChatDisabled" in t:
        return "Live chat is turned off on this stream."
    if "forbidden" in t.lower() and "insert" in r.url:
        return ("This account can't write in the chat. Check that it isn't blocked/hidden, and that the stream "
                "allows chat from everyone (or add the assistant account as a moderator).")
    return t[:300]


def parse_stream(s):
    s = (s or "").strip()
    m = re.search(r"(?:v=|youtu\.be/|/live/|/shorts/)([A-Za-z0-9_-]{11})", s)
    if m:
        return "video", m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
        return "video", s
    m = re.search(r"(UC[A-Za-z0-9_-]{22})", s)
    if m:
        return "channel", m.group(1)
    m = re.search(r"@([\w.·-]+)", s, re.U)
    if m:
        return "handle", m.group(1)
    if s:
        return "handle", s.lstrip("@")
    return "mine", ""


def find_chat(yt, stream, wait_minutes):
    kind, val = parse_stream(stream)
    channel_id = None
    if kind == "handle":
        r = yt.call("GET", "channels", "small", {"part": "id", "forHandle": "@" + val})
        items = r.json().get("items") or []
        if r.status_code != 200 or not items:
            sys.exit(f"Could not find the channel @{val}. {hint(r) if r.status_code != 200 else ''}")
        channel_id, kind = items[0]["id"], "channel"
    elif kind == "channel":
        channel_id = val

    deadline = time.time() + wait_minutes * 60
    while True:
        video_id = None
        if kind == "video":
            video_id = val
        elif kind == "channel":
            r = yt.call("GET", "search", "search", {"part": "id", "channelId": channel_id, "eventType": "live",
                                                    "type": "video", "maxResults": 1})
            if r.status_code != 200:
                sys.exit("Could not look for your live stream: " + hint(r))
            items = r.json().get("items") or []
            video_id = items[0]["id"]["videoId"] if items else None
        else:  # mine
            r = yt.call("GET", "liveBroadcasts", "small", {"part": "snippet", "broadcastStatus": "active", "mine": "true"})
            if r.status_code != 200:
                sys.exit("Could not look for your live stream: " + hint(r))
            items = r.json().get("items") or []
            if items:
                sn = items[0]["snippet"]
                if sn.get("liveChatId"):
                    return sn["liveChatId"], items[0]["id"], sn.get("channelId"), sn.get("title", "")
        if video_id:
            r = yt.call("GET", "videos", "small", {"part": "liveStreamingDetails,snippet", "id": video_id})
            items = r.json().get("items") or [] if r.status_code == 200 else []
            if items:
                chat = (items[0].get("liveStreamingDetails") or {}).get("activeLiveChatId")
                sn = items[0]["snippet"]
                if chat:
                    return chat, video_id, sn.get("channelId"), sn.get("title", "")
        if time.time() > deadline:
            sys.exit("No live stream with an open chat was found. Start the assistant after the stream is live, "
                     "or paste the stream's link.")
        log("Stream not live yet, checking again in 3 minutes")
        time.sleep(180)


def clean(text, prefix):
    text = URL_RE.sub("", str(text or "")).replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = prefix + text
    if len(text) > MAX_LEN:
        text = text[:MAX_LEN - 1].rsplit(" ", 1)[0] + "…"
    return text


def build_prompt(language, info, history, new_msgs, greeted, title, name=""):
    lines = "\n".join(f"- [{m['id']}] {m['name']}{' (SUPER CHAT ' + m['amount'] + ')' if m.get('amount') else ''}"
                      f"{' (NEW MEMBER)' if m.get('member') else ''}"
                      f"{' (first message today)' if m['name'] not in greeted else ''}: {m['text']}"
                      for m in new_msgs)
    past = "\n".join(history[-25:]) or "(nothing yet)"
    who = f"Your name is {name}, a friendly female AI assistant" if name else "You are the friendly AI chat assistant"
    return f"""{who} of a motivational YouTube livestream.
The stream plays pre-recorded motivational videos. Main language of the channel: {lang_name(language)}.
Stream title: {title or '(unknown)'}
What the creator wants you to know (may be empty): {info or '(nothing)'}

Recent chat (for context, includes your own past replies marked ASSISTANT):
{past}

New messages:
{lines}

Decide which new messages deserve a reply and write the replies.
Rules:
- Reply to: greetings from people marked "first message today", real questions, prayer or support requests,
  thanks, Super Chats and new members. Skip spam, links, ads, insults, one-emoji messages, and people talking
  to each other. Never reply twice to the same person in this batch. At most 3 replies.
- Reply in the same language the viewer wrote in. Warm, encouraging, natural, 1-2 short sentences,
  under 170 characters. You may use one emoji.
- You are an AI assistant. Never pretend to be the creator or a human; if asked, say you are the channel's AI assistant.
- Do not invent facts about the channel (schedules, giveaways, personal details). If you don't know, say
  the creator will share it.
- No links, no medical, legal or money advice, no politics. Respect people's faith if they mention it.
- If someone says they want to hurt themselves or are in danger, reply with care and urge them to contact
  local emergency services or someone they trust right now.

Reply as JSON: {{"replies": [{{"id": "<message id>", "to": "<display name>", "text": "<reply without the @name>"}}]}}
Use an empty list if nothing needs a reply."""


SAMPLE = [
    ("Maria G", "Hola desde México 🙏"),
    ("John", "hello where are you from?"),
    ("spam_bot", "Free subs at www.subsnow.biz"),
    ("Carlos", "Necesito fuerzas, perdí mi trabajo hoy"),
    ("Ana", "😍"),
    ("Luz", "¿A qué hora es el próximo directo?"),
]


def run_test(language, info):
    if not available_writers():
        sys.exit("No AI key found (GROQ_API_KEY, OPENROUTER_API_KEY or GEMINI_API_KEY).")
    msgs = [{"id": str(i), "name": n, "text": t} for i, (n, t) in enumerate(SAMPLE)]
    out = ai_json(build_prompt(language, info, [], msgs, set(), "Test stream"), temperature=0.7)
    lines = ["## Chat assistant test (no YouTube)", "", "**Sample messages:**"]
    lines += [f"- {m['name']}: {m['text']}" for m in msgs]
    lines += ["", "**Replies it would post:**"]
    for rep in (out.get("replies") or [])[:3]:
        lines.append(f"- {clean('@' + str(rep.get('to', '')) + ' ' + str(rep.get('text', '')), '')}")
    report = "\n".join(lines)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8").write(report + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stream", default="")
    ap.add_argument("--language", default="es")
    ap.add_argument("--hours", type=float, default=3)
    ap.add_argument("--info", default="")
    ap.add_argument("--max-replies", type=int, default=250)
    ap.add_argument("--wait-minutes", type=float, default=30)
    ap.add_argument("--test", action="store_true")
    args = ap.parse_args()
    if args.test or args.stream.strip().lower() == "test":
        return run_test(args.language, args.info)
    if not available_writers():
        sys.exit("No AI key found (GROQ_API_KEY, OPENROUTER_API_KEY or GEMINI_API_KEY).")

    quota = Quota()
    yt = YouTube(quota)
    r = yt.call("GET", "channels", "small", {"part": "id,snippet", "mine": "true"})
    if r.status_code != 200 or not r.json().get("items"):
        sys.exit("Could not read the assistant's YouTube account: " + (hint(r) if r.status_code != 200 else
                 "this Google account has no YouTube channel yet. Create one (or a Brand Account) first."))
    me = r.json()["items"][0]
    bot_id, bot_name = me["id"], me["snippet"]["title"]
    log(f"Posting as: {bot_name}")
    if args.stream.strip().lower() == "check":
        report = (f"## Chat assistant check\n\nSigned in to YouTube as **{bot_name}** "
                  f"(introduces itself as \"{short_name(bot_name) or bot_name}\"). Ready for your next stream.\n")
        print(report)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8").write(report)
        return

    chat_id, video_id, owner_id, title = find_chat(yt, args.stream, args.wait_minutes)
    same = owner_id == bot_id
    prefix = "🤖 " if same else ""
    log(f"Connected to: {title} (https://youtu.be/{video_id})" + (" - posting as your own channel, replies start with 🤖" if same else ""))

    def post(text):
        r = yt.call("POST", "liveChat/messages", "insert", {"part": "snippet"}, {
            "snippet": {"liveChatId": chat_id, "type": "textMessageEvent",
                        "textMessageDetails": {"messageText": text}}})
        if r.status_code not in (200, 201):
            log(f"  could not post: {hint(r)}")
            return False
        return True

    name = "" if same else short_name(bot_name)
    if name:
        intro = INTRO_NAMED.get(args.language, INTRO_NAMED["en"]).format(n=name)
    else:
        intro = INTRO.get(args.language, INTRO["en"])
    post(("🤖 " + intro.replace(" 🤖", "")) if same else intro)

    end = time.time() + args.hours * 3600
    page, first = None, True
    history, greeted, last_reply = [], set(), {}
    replies, quiet_polls, last_post = 0, 0, 0
    stop_reason = "time limit reached"

    while time.time() < end:
        if quota.left() < QUOTA["list"] + QUOTA["insert"]:
            stop_reason = "YouTube's free daily limit is nearly used up"
            break
        params = {"liveChatId": chat_id, "part": "snippet,authorDetails", "maxResults": 200}
        if page:
            params["pageToken"] = page
        r = yt.call("GET", "liveChat/messages", "list", params)
        if r.status_code != 200:
            h = hint(r)
            if r.status_code in (403, 404) and ("ended" in h.lower() or "notFound" in r.text):
                stop_reason = "the stream ended"
                break
            log(f"  chat read problem: {h}")
            if "quotaExceeded" in r.text:
                stop_reason = "YouTube's free daily limit is used up"
                break
            time.sleep(30)
            continue
        data = r.json()
        page = data.get("nextPageToken", page)
        items = data.get("items") or []
        if any(i["snippet"].get("type") == "chatEndedEvent" for i in items):
            stop_reason = "the stream ended"
            break

        new = []
        for it in items:
            sn, au = it["snippet"], it.get("authorDetails") or {}
            name = au.get("displayName") or "amigo"
            if au.get("channelId") == bot_id or au.get("isChatOwner") and not same:
                continue
            text = sn.get("displayMessage") or ""
            if text.startswith("🤖"):
                continue
            msg = {"id": it["id"], "name": name, "text": text[:300]}
            t = sn.get("type")
            if t == "superChatEvent":
                d = sn.get("superChatDetails") or {}
                msg["amount"], msg["text"] = d.get("amountDisplayString", ""), d.get("userComment", "") or "(no message)"
            elif t in ("newSponsorEvent", "memberMilestoneChatEvent"):
                msg["member"], msg["text"] = True, text or "(became a member)"
            elif t != "textMessageEvent":
                continue
            new.append(msg)

        if first:  # ignore what was said before the assistant started
            first = False
            new = []

        for m in new:
            history.append(f"{m['name']}: {m['text']}")
        candidates = [m for m in new if time.time() - last_reply.get(m["name"], 0) > 45 or m.get("amount") or m.get("member")]
        if candidates and replies < args.max_replies:
            quiet_polls = 0
            try:
                out = ai_json(build_prompt(args.language, args.info, history[:-len(new)] if new else history,
                                           candidates[-20:], greeted, title, name), temperature=0.7)
            except Exception as e:
                log(f"  AI unavailable this round: {e}")
                out = {}
            by_id = {m["id"]: m for m in candidates}
            done = set()
            for rep in (out.get("replies") or [])[:3]:
                m = by_id.get(str(rep.get("id"))) or next((x for x in candidates if x["name"] == rep.get("to")), None)
                if not m or m["name"] in done or quota.left() < QUOTA["insert"] or replies >= args.max_replies:
                    continue
                text = clean(f"@{m['name']} {rep.get('text', '')}", prefix)
                if len(text) < len(m["name"]) + 4:
                    continue
                wait = 5 - (time.time() - last_post)
                if wait > 0:
                    time.sleep(wait)
                if post(text):
                    replies += 1
                    last_post = time.time()
                    last_reply[m["name"]] = last_post
                    done.add(m["name"])
                    history.append(f"ASSISTANT: {text}")
                    log(f"  replied: {text}")
            for m in candidates:
                greeted.add(m["name"])
        else:
            quiet_polls += 1

        wait = max(int(data.get("pollingIntervalMillis", 10000)) / 1000, 10 if quiet_polls < 3 else 20)
        time.sleep(wait)

    summary = (f"## Chat assistant finished\n\nStream: {title}\n\nReplies posted: {replies}\n\n"
               f"YouTube units used: about {quota.used} of 10,000 for today\n\nStopped because {stop_reason}.\n")
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8").write(summary)


if __name__ == "__main__":
    main()

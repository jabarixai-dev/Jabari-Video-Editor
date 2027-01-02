"""Finish a daily prayer SESSION video (run after make_video.py, in the cloud).
 - adds soft background music (made here, no copyright) under the whole video, ducked under the voice
 - appends a static call-to-action card for N minutes (default 15)
 - a voice-over starts `offset` seconds (default 60) after the card appears and ends before the card does
usage: session_finish.py out/video.mp4 '<lesson json>'
lesson keys: session_outro (repo:path of voice-over text), session_voice (edge voice, default en-NG-AbeoNeural),
 session_card {small, headline, tag}, session_card_minutes, session_offset, session_music (yes/no), maxrate, crf, bufsize"""
import asyncio, json, math, os, subprocess, sys, wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
SR = 48000

def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(map(str, cmd[:4])) + "\n" + r.stderr[-1500:])
    return r.stdout

def probe(path):
    j = json.loads(sh(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    n, d = v["r_frame_rate"].split("/")
    return float(j["format"]["duration"]), int(v["width"]), int(v["height"]), float(n) / float(d)

def read_text(ref):
    ref = str(ref)
    p = ROOT / ref[5:] if ref.startswith("repo:") else Path(ref)
    return p.read_text(encoding="utf-8")

# ---------------------------------------------------------------- music
def make_music(out, minutes=2.0):
    """Warm slow pad: sines + soft harmonics, slow attack chords, a little reverb. Loops seamlessly."""
    rng = np.random.default_rng(7)
    note = lambda n: 440.0 * 2 ** ((n - 69) / 12)
    chords = [[48, 55, 59, 62, 64], [45, 52, 55, 59, 64], [41, 48, 52, 55, 60], [43, 50, 55, 57, 62]]  # Cmaj9, Am9, Fmaj9, G6
    per = minutes * 60 / len(chords)
    N = int(per * SR); t = np.arange(N) / SR
    env = np.minimum(1, np.minimum(t / 6.0, (per - t) / 6.0)).clip(0, 1) ** 1.5
    tracks = []
    for ch in range(2):
        seg = []
        for c in chords:
            y = np.zeros(N)
            for i, m in enumerate(c):
                f = note(m) * (1 + (0.0025 if ch else -0.0025))
                lfo = 0.75 + 0.25 * np.sin(2 * np.pi * (0.05 + 0.013 * i) * t + rng.uniform(0, 6))
                y += lfo * (np.sin(2 * np.pi * f * t) + 0.32 * np.sin(2 * np.pi * 2 * f * t) + 0.1 * np.sin(2 * np.pi * 3 * f * t)) / (1 + i * 0.15)
            seg.append(y * env)
        # overlap chords by 6 s
        ov = int(6 * SR); full = np.zeros(sum(len(s) for s in seg) - ov * (len(seg) - 1)); pos = 0
        for s in seg:
            full[pos:pos + len(s)] += s; pos += len(s) - ov
        tracks.append(full)
    y = np.stack(tracks, 1)
    # cheap reverb: convolve with decaying noise (FFT)
    L = int(2.2 * SR); ir = rng.standard_normal(L) * np.exp(-np.arange(L) / (0.7 * SR))
    n = 1 << int(math.ceil(math.log2(len(y) + L)))
    wet = np.stack([np.fft.irfft(np.fft.rfft(y[:, c], n) * np.fft.rfft(ir, n), n)[:len(y)] for c in range(2)], 1)
    y = 0.6 * y + 0.4 * wet / (np.abs(wet).max() + 1e-9) * np.abs(y).max()
    y = y[ov // 2: -(ov // 2)]                      # trim the quiet tail so the loop joins softly
    k = int(3 * SR); y[:k] *= np.linspace(0, 1, k)[:, None]; y[-k:] *= np.linspace(1, 0, k)[:, None]
    y = y / (np.abs(y).max() + 1e-9) * 0.5
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((y * 32767).astype("<i2").tobytes())

# ---------------------------------------------------------------- voice-over
async def _tts(text, voice, rate, mp3):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(str(mp3))

def make_voiceover(text, voice, work, out_wav, offline=False):
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    parts = []
    for i, l in enumerate(lines):
        mp3 = work / f"vo{i:03d}.mp3"
        if offline:
            sh(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=220:duration={max(1.0, len(l.split()) / 2.5):.2f}", str(mp3)])
        else:
            for a in range(4):
                try:
                    asyncio.run(_tts(l, voice, "-4%", mp3)); break
                except Exception:
                    if a == 3: raise
        wav = work / f"vo{i:03d}.wav"
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "2", "-ar", str(SR), str(wav)])
        parts.append(wav)
    lst = work / "vo.txt"; sil = work / "sil.wav"
    sh(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo", "-t", "0.8", str(sil)])
    lst.write_text("".join(f"file '{p}'\nfile '{sil}'\n" for p in parts), encoding="utf-8")
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out_wav)])
    with wave.open(str(out_wav)) as w:
        return w.getnframes() / w.getframerate()

# ---------------------------------------------------------------- main
def main():
    video = Path(sys.argv[1]).resolve(); cfg = json.loads(sys.argv[2] or "{}")
    work = video.parent / "session_work"; work.mkdir(exist_ok=True)
    offline = os.environ.get("SESSION_OFFLINE") == "1"
    D, W, H, fps = probe(video)
    card_s = float(cfg.get("session_card_minutes", 15)) * 60
    if cfg.get("session_total_minutes"):   # the card fills whatever is left until the total (e.g. exactly 120 min)
        card_s = max(float(cfg["session_total_minutes"]) * 60 - D, 180.0)
    off = float(cfg.get("session_offset", 60))
    voice = cfg.get("session_voice", "en-NG-AbeoNeural")
    print(f"prayer video is {D/60:.1f} min ({W}x{H} @ {fps:.2f}); card {card_s/60:.0f} min, voice-over at +{off:.0f}s", flush=True)

    # 1. voice-over
    vo = work / "outro.wav"
    vo_len = make_voiceover(read_text(cfg["session_outro"]), voice, work, vo, offline)
    if off + vo_len > card_s - 20:
        raise SystemExit(f"Voice-over ({vo_len:.0f}s) does not finish before the card ends ({card_s:.0f}s)")
    print(f"voice-over is {vo_len:.0f}s, ends {off + vo_len:.0f}s into the card", flush=True)

    # 2. call-to-action card (same look as the thumbnails, your face)
    import thumb_poster
    c = cfg.get("session_card", {})
    card = work / "card.jpg"
    thumb_poster.make(card, c.get("headline", "Join us/tomorrow at/6 AM"), small=c.get("small", "see you again"),
                      tag=c.get("tag", "6 AM to 8 AM|Subscribe and be amongst the Saved"), style=int(c.get("style", 1)), upper=True)
    enc = ["-c:v", "libx264", "-preset", "superfast", "-crf", str(cfg.get("crf", "24")), "-maxrate", str(cfg.get("maxrate", "1500k")),
           "-bufsize", str(cfg.get("bufsize", "3000k")), "-r", f"{fps:g}", "-g", str(int(round(fps)) * 2), "-pix_fmt", "yuv420p", "-video_track_timescale", "15360"]
    cta = work / "cta.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", f"{fps:g}", "-i", str(card), "-t", f"{card_s:.2f}",
        "-vf", f"scale={W}:{H},setsar=1,format=yuv420p"] + enc + ["-an", str(cta)])
    lst = work / "v.txt"; lst.write_text(f"file '{video.resolve()}'\nfile '{cta.resolve()}'\n")
    vid_only = work / "video_only.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-an", str(vid_only)])
    total = D + card_s

    # 3. audio: prayer voice, then the voice-over, with music under everything
    music = work / "music.wav"
    use_music = str(cfg.get("session_music", "yes")).lower() in ("yes", "1", "true", "on")
    if use_music:
        make_music(music)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(vo)]
    fc = [f"[0:a]aformat=sample_rates={SR}:channel_layouts=stereo,apad=whole_dur={total:.2f}[p]",
          f"[1:a]aformat=sample_rates={SR}:channel_layouts=stereo,adelay={int((D + off) * 1000)}:all=1[o]",
          "[p][o]amix=inputs=2:normalize=0:duration=first[vox]"]
    if use_music:
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        vol = float(cfg.get("session_music_volume", 0.2))
        fc += ["[vox]asplit[v1][v2]",
               f"[2:a]atrim=0:{total:.2f},asetpts=N/SR/TB,volume={vol},afade=t=in:d=4,afade=t=out:st={total - 8:.2f}:d=8[m]",
               "[m][v1]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=900[md]",
               "[v2][md]amix=inputs=2:normalize=0:duration=first[a]"]
    else:
        fc += ["[vox]anull[a]"]
    cmd += ["-filter_complex", ";".join(fc), "-map", "[a]", "-t", f"{total:.2f}", "-c:a", "aac", "-b:a", "96k", "-ar", str(SR), str(work / "audio.m4a")]
    sh(cmd)

    final = work / "final.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-i", str(vid_only), "-i", str(work / "audio.m4a"), "-map", "0:v", "-map", "1:a", "-c", "copy",
        "-movflags", "+faststart", str(final)])
    # check the join decodes cleanly
    chk = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, D - 6):.2f}", "-t", "12", "-i", str(final), "-f", "null", "-"], capture_output=True, text=True)
    print("join check:", "clean" if not chk.stderr.strip() else chk.stderr[-300:], flush=True)
    final.replace(video)
    # keep the chapter file/summary minutes honest
    sj = video.parent / "summary.json"
    if sj.exists():
        d = json.loads(sj.read_text(encoding="utf-8")); d["minutes"] = round(total / 60, 1); d["prayer_minutes"] = round(D / 60, 1)
        sj.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    print(f"done: {total/60:.1f} min total", flush=True)

if __name__ == "__main__":
    main()

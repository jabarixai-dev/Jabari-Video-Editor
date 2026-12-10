#!/usr/bin/env python3
"""
Cuts a vertical 9:16 Short out of a finished video.
  make_short.py video.mp4 --start 12:30 --length 45 --mode fit --out short.mp4
mode fit  : the whole picture, centred, on a blurred copy of itself (nothing is cut off, captions stay readable)
mode crop : fills the screen (cuts the sides of a horizontal video)
A video that is already vertical is only cut.
"""
import argparse
import json
import subprocess
import sys


def secs(t):
    t = str(t).strip()
    if not t:
        return 0.0
    parts = [float(x) for x in t.split(":")]
    out = 0.0
    for x in parts:
        out = out * 60 + x
    return out


def probe(path):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
                                  check=True, capture_output=True, text=True).stdout)
    v = [s for s in j["streams"] if s["codec_type"] == "video"][0]
    return int(v["width"]), int(v["height"]), float(j["format"]["duration"]), any(s["codec_type"] == "audio" for s in j["streams"])


def ass_time(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def make_ass(audio, path, language=None):
    """Listens to the clip and writes big captions (3 to 4 words at a time) low on the screen."""
    import transcribe as tr
    cues, lang = tr.whisper(audio, language=language, words=True)
    words = [w for c in cues for w in c.get("words", [])]
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 720\nPlayResY: 1280\nWrapStyle: 2\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
            "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            "Style: Cap,Noto Sans,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,5,1,5,40,40,0,1\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    lines, i = [], 0
    while i < len(words):
        grp = [words[i]]
        i += 1
        while i < len(words) and len(grp) < 4 and len(" ".join(x["w"] for x in grp)) < 18 \
                and words[i]["s"] - grp[-1]["e"] < 0.6 and not grp[-1]["w"].endswith((".", "?", "!")):
            grp.append(words[i])
            i += 1
        end = grp[-1]["e"] if i >= len(words) else max(grp[-1]["e"], min(words[i]["s"], grp[-1]["e"] + 0.4))
        text = " ".join(x["w"] for x in grp).replace("{", "").replace("}", "")
        lines.append(f"Dialogue: 0,{ass_time(grp[0]['s'])},{ass_time(end)},Cap,,0,0,0,,{{\\pos(360,930)}}{text}")
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
    return len(lines), lang


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", default="0")
    ap.add_argument("--length", type=float, default=45)
    ap.add_argument("--mode", default="fit", choices=["fit", "crop"])
    ap.add_argument("--out", default="short.mp4")
    ap.add_argument("--captions", default="no", help="yes = listen to the clip and burn big captions in")
    a = ap.parse_args()
    w, h, dur, has_audio = probe(a.video)
    start = secs(a.start)
    if start >= dur - 1:
        sys.exit(f"The start time {a.start} is after the end of the video ({int(dur // 60)}:{int(dur % 60):02d}).")
    length = max(3.0, min(a.length, 180.0, dur - start))
    if h >= w:
        vf = "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"
    elif a.mode == "crop":
        vf = "scale=-2:1280,crop=720:1280,setsar=1"
    else:
        vf = ("split[a][b];[a]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=24:3,eq=brightness=-0.12[bg];"
              "[b]scale=720:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1")
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-i", a.video, "-t", f"{length:.2f}", "-vf", vf,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", "30"]
    if has_audio:
        cmd += ["-af", f"afade=t=in:d=0.25,afade=t=out:st={max(length - 0.4, 0):.2f}:d=0.4", "-c:a", "aac", "-b:a", "96k"]
    want = str(a.captions).lower() in ("yes", "true", "1") and has_audio
    out = a.out
    if want:
        out = a.out + ".plain.mp4"
    cmd += ["-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)
    if want:
        from pathlib import Path
        import transcribe as tr
        wav = Path(a.out + ".wav")
        ass = Path(a.out + ".ass")
        tr.extract_audio(out, wav)
        try:
            n, lang = make_ass(wav, ass)
        except Exception as e:
            print(f"Captions skipped ({e}); keeping the Short without them")
            n = 0
        if n:
            c2 = ["ffmpeg", "-y", "-v", "error", "-i", out, "-vf", f"ass=filename='{ass.resolve()}'", "-c:v", "libx264", "-preset", "veryfast",
                  "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", a.out]
            subprocess.run(c2, check=True)
            print(f"Captions burned in ({n} lines, {lang})")
        else:
            Path(out).replace(a.out)
        for f in (wav, ass, Path(out)):
            f.unlink(missing_ok=True)
    print(f"Short ready: {length:.0f} s from {a.start}")


if __name__ == "__main__":
    main()

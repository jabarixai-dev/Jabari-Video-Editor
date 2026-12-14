#!/usr/bin/env python3
"""
Makes N separate 60-second vertical marble-race videos with a Spanish voice-over,
the speaker photo (pulses with the voice) and a SUBSCRIBE animation.
Every video is different: other course, other level number, other lines.

  python games/make_game_videos.py --out out --count 5 --photo "<drive link>" --start-seed 101
  python games/make_game_videos.py --out out --count 1 --offline   (no internet: tone instead of voice)
"""
import argparse
import asyncio
import json
import random
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "factory"))
import marble_race as mr          # noqa: E402
import mahjong as mj              # noqa: E402
import make_video as mv           # noqa: E402

DURATION = 60.0
TARGET_FIRST = 45.0               # first marble should finish around here

# Spanish lines per phase. {w} = winner name, {lv} = level number.
LINES = {
    "intro": [
        "Nivel {lv}. Diez canicas, una sola meta. ¿Quién llegará primero?",
        "Bienvenido al nivel {lv}. Elige tu canica favorita y respira hondo.",
        "Nivel {lv}. Que empiece la carrera. Tú también estás en ella.",
        "Atención, nivel {lv}. Elige una canica. ¡Vamos!",
    ],
    "pegs": [
        "Al principio todo es caos. Y está bien.",
        "Cada golpe te empuja, pero también te dirige.",
        "No importa cómo empiezas. Importa que sigas rodando.",
        "Los primeros pasos nunca son perfectos.",
    ],
    "ramps": [
        "Cuando el camino cambia de dirección, no te detengas.",
        "Una rampa no es un castigo. Es impulso.",
        "Si el camino se tuerce, adáptate y continúa.",
        "A veces bajar también es avanzar.",
    ],
    "bars": [
        "Los obstáculos giran, pero tú eres más constante.",
        "Espera el momento justo y avanza.",
        "La paciencia también es una forma de velocidad.",
        "Lo que parece un muro solo es una puerta que gira.",
    ],
    "bumpers": [
        "Los rebotes no te alejan. Te enseñan.",
        "Cada rebote te da una nueva oportunidad.",
        "Caer y rebotar sigue siendo moverse.",
        "Lo que te golpea hoy, mañana te impulsa.",
    ],
    "funnel": [
        "Ya casi. La meta se acerca. No aflojes ahora.",
        "Último tramo. Aquí se gana con constancia.",
        "Respira. Estás muy cerca de lograrlo.",
        "Todo el esfuerzo valió la pena. ¡Un poco más!",
    ],
    "finish": [
        "¡Y gana {w}! La constancia siempre llega.",
        "¡{w} cruza la meta primero! Nunca dejó de rodar.",
        "¡Ganó {w}! Quien no se rinde, llega.",
        "¡Meta! {w} lo logró. Tú también puedes.",
    ],
    "outro": [
        "Suscríbete para más motivación. Y no te rindas.",
        "Si esto te dio energía, suscríbete. Nos vemos en el siguiente nivel.",
        "Suscríbete y sigue avanzando. Tu meta también te espera.",
        "Comparte esto con alguien que no debe rendirse. Suscríbete.",
    ],
}
EXTRA = [
    "Cada intento te acerca un poco más.",
    "Tu mente decide hasta dónde llegas.",
    "Sigue rodando. El ritmo lo pones tú.",
    "Lo importante no es la velocidad, es no parar.",
    "Hoy es un buen día para no rendirte.",
    "Confía en el proceso. Todo avanza.",
]

MORE = {
    "intro": [
        "Nivel {lv}. Respira, mira la pantalla y recuerda por qué empezaste.",
        "Esto es el nivel {lv}. Diez canicas, una meta, ninguna se rinde.",
        "Nivel {lv}. Hoy también vas a avanzar. Mira la carrera.",
        "Bienvenido. Nivel {lv}. Elige tu canica y confía en ella.",
        "Nivel {lv}. Una carrera corta, una lección grande.",
        "Empieza el nivel {lv}. Que tu mente descanse y tu meta siga firme.",
        "Nivel {lv}. Cada canica sale desde cero, igual que tú cada mañana.",
        "Aquí vamos con el nivel {lv}. Ninguna carrera se gana sin empezar.",
    ],
    "pegs": [
        "Si todo se mueve a tu alrededor, tú sigue cayendo hacia adelante.",
        "Los golpes del inicio no definen tu final.",
        "Aunque parezca un laberinto, siempre hay un camino hacia abajo.",
        "Mira cómo se abren paso. Tú también puedes.",
        "El comienzo es la parte más difícil. Ya lo estás haciendo.",
        "Cada obstáculo cambia tu dirección, no tu destino.",
        "No compares tu inicio con el de nadie.",
        "Un paso torpe sigue siendo un paso.",
    ],
    "ramps": [
        "Hay caminos largos que parecen no terminar. Termínalos igual.",
        "Cuando todo se inclina, usa esa fuerza a tu favor.",
        "Este tramo es lento, pero cada giro te acerca.",
        "Gira, aprende y sigue. Eso es avanzar.",
        "No siempre se avanza en línea recta. Y no pasa nada.",
        "Las curvas del camino también hacen fuerte tu carácter.",
        "Confía: la pendiente te lleva a donde quieres ir.",
        "Cambiar de rumbo no es fracasar, es continuar.",
    ],
    "bars": [
        "Los problemas giran. Observa, espera y atraviesa.",
        "No temas a lo que se mueve. Aprende su ritmo.",
        "Todo obstáculo tiene un hueco por donde pasar.",
        "Mantén la calma. El momento correcto llega.",
        "Lo que gira hoy te abrirá paso mañana.",
        "Respira. Los retos se superan uno a la vez.",
        "A veces solo necesitas esperar el siguiente giro.",
        "Tu calma es tu mayor ventaja.",
    ],
    "bumpers": [
        "Un golpe fuerte también puede lanzarte más lejos.",
        "No eres débil por rebotar. Eres fuerte por seguir.",
        "Cada rebote cuenta una historia de resistencia.",
        "Si te empujan hacia atrás, vuelve con más fuerza.",
        "Las caídas no te detienen. Te redirigen.",
        "Rebota, ajusta y continúa.",
        "Hoy un tropiezo, mañana una lección.",
        "Lo que te sacude te despierta.",
    ],
    "funnel": [
        "La meta ya se ve. Sigue, no mires atrás.",
        "Aquí todo se junta. Un último esfuerzo.",
        "Estás en el tramo final. Esto es lo que importa.",
        "Falta poco. Tu constancia te trajo hasta aquí.",
        "Respira hondo. La línea de meta te espera.",
        "Todo lo que hiciste cuenta, hasta este momento.",
        "Que nada te frene ahora. Estás por lograrlo.",
        "Un último empujón y llegas.",
    ],
    "finish": [
        "¡{w} lo consigue! Se puede, cuando no te detienes.",
        "¡Meta para {w}! La disciplina siempre gana.",
        "¡Gana {w}! Otro día más sin rendirse.",
        "¡{w} llegó primero! Y todos avanzaron un poco.",
        "¡Ganador: {w}! Sigue creyendo en tu camino.",
        "¡{w} cruza la línea! Paso a paso se llega lejos.",
        "¡Increíble! {w} gana este nivel.",
        "¡Y {w} lo logra! Tu turno también llegará.",
    ],
    "outro": [
        "Suscríbete y recibe una dosis de motivación cada día.",
        "Si hoy necesitabas un empujón, suscríbete y vuelve mañana.",
        "Suscríbete, comparte este video y no te rindas.",
        "Gracias por mirar. Suscríbete para el próximo nivel.",
        "Suscríbete y sigue avanzando. Nos vemos pronto.",
        "Suscríbete. Tu mejor versión se construye cada día.",
        "Esto fue el nivel. Suscríbete y sigue con nosotros.",
        "Comparte esta energía. Suscríbete y no pares.",
    ],
}
for _k, _v in MORE.items():
    LINES[_k].extend(_v)

EXTRA_MORE = [
    "Lo que haces hoy construye tu mañana.",
    "No necesitas ir rápido. Necesitas no parar.",
    "Eres más fuerte de lo que crees.",
    "Los grandes cambios empiezan con pequeños pasos.",
    "Quien insiste, encuentra el camino.",
    "Tu esfuerzo de hoy es tu orgullo de mañana.",
    "Mira cómo avanza sin rendirse. Haz lo mismo.",
    "El único fracaso real es dejar de intentarlo.",
    "Cree en ti. Aunque nadie más lo haga todavía.",
    "Un día difícil no es una vida difícil.",
    "Todo esfuerzo suma, aunque no lo veas.",
    "Hazlo con miedo, pero hazlo.",
    "La disciplina te lleva donde la motivación no llega.",
    "Respira, enfócate y continúa.",
    "Cada día es una nueva oportunidad.",
    "Lo mejor está del otro lado del esfuerzo.",
]
EXTRA.extend(EXTRA_MORE)


MJ_LINES = {
    "intro": [
        "Nivel {lv}. Respira hondo y mira cómo se ordena el tablero.",
        "Bienvenido al nivel {lv}. Cada pieza tiene su pareja, igual que cada problema tiene su solución.",
        "Nivel {lv}. Paso a paso, pareja por pareja.",
        "Empieza el nivel {lv}. La calma también es una estrategia.",
        "Nivel {lv}. Mira con atención. Todo encaja cuando no te apuras.",
        "Aquí vamos con el nivel {lv}. Un tablero lleno, una mente tranquila.",
    ],
    "pegs": [
        "No intentes resolverlo todo. Solo la siguiente pareja.",
        "Mira cómo todo parece complicado, hasta que empiezas.",
        "Cada pareja que se va te acerca a la meta.",
        "Paciencia. Lo grande se resuelve en pasos pequeños.",
        "Observa, elige y avanza. Así de simple.",
        "El primer movimiento siempre es el más importante.",
    ],
    "ramps": [
        "Lo que estaba tapado empieza a quedar libre.",
        "Cuando quitas lo que sobra, aparece lo importante.",
        "Cada pieza que se va abre un camino nuevo.",
        "Poco a poco, el desorden se vuelve claridad.",
        "Sigue así. Vas mejor de lo que crees.",
        "A veces avanzar es solo dejar ir lo que ya cumplió.",
    ],
    "bars": [
        "Mitad del camino. Tu constancia está funcionando.",
        "No mires lo que falta. Mira lo que ya lograste.",
        "Un buen jugador no se apura. Se concentra.",
        "Respira. Estás justo donde debes estar.",
        "Tu mente ordenada vale más que mil prisas.",
        "Cada día que no te rindes, el tablero se aclara.",
    ],
    "bumpers": [
        "Cada vez hay menos obstáculos. Sigue.",
        "Lo difícil ya pasó. Ahora viene lo bonito.",
        "Mira qué claro se ve todo ahora.",
        "Tu esfuerzo de hoy se nota en cada pareja.",
        "La constancia siempre limpia el camino.",
        "Poco a poco, todo se acomoda.",
    ],
    "funnel": [
        "Quedan pocas piezas. No aflojes ahora.",
        "Ya casi. El final se ve cerca.",
        "Último tramo. Aquí se demuestra la paciencia.",
        "Falta muy poco. Tú puedes con esto.",
        "Respira. La última pareja te espera.",
        "Todo lo que empezaste, hoy lo terminas.",
    ],
    "finish": [
        "¡Nivel completado! Todo tiene solución cuando no te rindes.",
        "¡Lo lograste! Pareja por pareja, se resuelve todo.",
        "¡Tablero limpio! La paciencia siempre gana.",
        "¡Completado! Sigue así, vas muy bien.",
        "¡Excelente! Lo que parecía un caos, ya está resuelto.",
        "¡Nivel superado! Cree en tu proceso.",
    ],
}

ORDER = ["intro", "pegs", "ramps", "bars", "bumpers", "funnel", "finish", "outro"]


def first_time_at(frames, y):
    for pos, t in frames:
        if pos[:, 1].max() >= y:
            return t
    return None


def tune(seed, level):
    """Find a gravity scale so the first finish lands near TARGET_FIRST seconds."""
    g = 0.9
    best = None
    for _ in range(4):
        course, frames, ev, fin = mr.simulate(seed, level, gscale=g, drag=0.9, stop_first=True, max_frames=int(75 * mr.FPS))
        t = min(fin.values()) if fin else 75.0
        if best is None or abs(t - TARGET_FIRST) < abs(best[1] - TARGET_FIRST):
            best = (g, t)
        if abs(t - TARGET_FIRST) < 2.0:
            break
        g = max(0.35, min(2.0, g * (t / TARGET_FIRST) ** 1.5))
    return best


def pcm_read(path):
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0, sr


def tts_lines(texts, voice, rate, work, offline):
    """-> list of float arrays at mv.SAMPLE_RATE"""
    outs = []
    if offline:
        for i, tx in enumerate(texts):
            wav = work / f"l{i}.wav"
            mv.synth_tone_wav(tx, wav)
            outs.append(pcm_read(wav)[0])
        return outs

    async def go():
        sem = asyncio.Semaphore(3)
        await asyncio.gather(*[mv._tts_one(tx, voice, rate, work / f"l{i}.mp3", sem) for i, tx in enumerate(texts)])
    asyncio.run(go())
    for i in range(len(texts)):
        wav = work / f"l{i}.wav"
        mv.mp3_to_pcm(work / f"l{i}.mp3", wav)
        outs.append(pcm_read(wav)[0])
    return outs


def make_one(idx, seed, a, photo, voice, work_root):
    level = a.start_level + idx
    rnd = random.Random(seed)
    work = work_root / f"v{idx + 1}"
    work.mkdir(parents=True, exist_ok=True)
    mahjong = a.game == "mahjong"
    if mahjong:
        game = mj.Game(seed, level)
        first_t, wname = game.first_t, ""
        when = dict(game.times)
        bank = {k: list(v) for k, v in MJ_LINES.items()}
        bank["outro"] = LINES["outro"]
        print(f"[{idx + 1}] mahjong seed {seed} level {level} cleared at {first_t:.1f}s", flush=True)
    else:
        g, t_first = tune(seed, level)
        print(f"[{idx + 1}] seed {seed} level {level} gscale {g:.2f} first finish ~{t_first:.1f}s", flush=True)
        course, frames, events, finished = mr.simulate(seed, level, gscale=g, drag=0.9, min_t=DURATION, max_frames=int(DURATION * mr.FPS) + 5)
        frames = frames[: int(DURATION * mr.FPS)]
        first_t = min(finished.values()) if finished else None
        if first_t is None or first_t > DURATION - 5:
            raise SystemExit(f"seed {seed}: nobody finished in time ({first_t})")
        winner = min(finished, key=finished.get)
        wname = mr.NAMES[winner].title()
        bank = LINES
        when = {"intro": 0.4}
        for ph in ("pegs", "ramps", "bars", "bumpers", "funnel"):
            tt = first_time_at(frames, course.phases[ph] - 250)
            when[ph] = max(1.0, tt if tt is not None else 0)
    when["finish"] = first_t - 0.3
    when["outro"] = first_t + 4.2
    order = list(ORDER)
    extras = rnd.sample(EXTRA, len(EXTRA))
    base = sorted(order, key=lambda p: when[p])
    for a_, b_ in zip(base, base[1:]):          # fill long silences with one more line
        if when[b_] - when[a_] > 13 and extras:
            name = f"x_{a_}"
            when[name] = (when[a_] + when[b_]) / 2 - 1.0
            bank[name] = [extras.pop()]
            order.append(name)
    order.sort(key=lambda p: when[p])
    texts = [rnd.choice(bank[ph]).format(w=wname, lv=level) for ph in order]
    clips = tts_lines(texts, voice, a.rate, work, a.offline)

    sr = mv.SAMPLE_RATE
    total = int(DURATION * sr)
    vo = np.zeros(total, dtype=np.float32)
    cursor = 0.0
    placed = []
    for ph, clip in zip(order, clips):
        st = max(when[ph], cursor)
        end = st + len(clip) / sr
        if end > DURATION - 0.3:
            st = max(0.0, DURATION - 0.3 - len(clip) / sr)
            end = st + len(clip) / sr
        vo[int(st * sr): int(st * sr) + len(clip)] += clip
        cursor = end + 0.35
        placed.append((ph, round(st, 1), round(end, 1)))
    print("   voice:", placed, flush=True)
    sub_start = max(0.5, placed[-1][1] - 0.3)

    # game sound ducked under the voice
    audio, gsr = game.audio() if mahjong else mr.synth_audio(events, finished, DURATION)
    gamesnd = np.interp(np.linspace(0, len(audio) / gsr, total, endpoint=False), np.arange(len(audio)) / gsr, audio).astype(np.float32)[:total]
    env = np.abs(vo)
    k = int(0.12 * sr)
    env = np.convolve(env, np.ones(k) / k, mode="same")
    duck = 1.0 - 0.65 * np.clip(env / 0.08, 0, 1)
    duck = np.convolve(duck, np.ones(int(0.2 * sr)) / int(0.2 * sr), mode="same")
    mix = np.tanh((gamesnd * duck * 0.8 + vo * 1.15)) * 0.95
    vo_wav, mix_wav = work / "voice.wav", work / "mix.wav"
    mr.write_wav(vo_wav, vo, sr)
    mr.write_wav(mix_wav, mix, sr)

    raw = work / "race.mp4"
    if mahjong:
        game.render(raw, mix_wav, level, seed)
    else:
        mr.render(course, frames, finished, raw, mix_wav, level, seed, compact=True)

    # speaker circle + SUBSCRIBE
    mv.set_format(True)
    mv.LANG["main"] = "es"
    mv.OVERLAY["photo"] = photo
    mv.OVERLAY["subscribe"] = True
    mv.add_overlays(raw, vo_wav, DURATION, 0, work, "Montserrat", HERE.parent / "factory" / "fonts", starts=[sub_start])
    out = Path(a.out) / (f"mahjong-nivel-{level}.mp4" if mahjong else f"canicas-nivel-{level}.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    mv.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-c:v", "libx264", "-preset", "veryfast", "-crf", "27",
            "-maxrate", "800k", "-bufsize", "1600k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart", str(out)])
    meta = {"file": out.name, "level": level, "seed": seed, "winner": wname, "lines": texts,
            "size_mb": round(out.stat().st_size / 1e6, 2)}
    print("   ->", meta, flush=True)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--start-seed", type=int, default=101)
    ap.add_argument("--start-level", type=int, default=1)
    ap.add_argument("--photo", default="")
    ap.add_argument("--voice", default="auto")
    ap.add_argument("--rate", default="+5%")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--game", default="marble", choices=["marble", "mahjong"])
    a = ap.parse_args()
    work_root = Path(a.out) / "_work"
    work_root.mkdir(parents=True, exist_ok=True)
    mv.set_format(True)
    photo = mv.load_speaker_photo(a.photo, work_root) if a.photo else None
    if a.photo and not photo:
        print("WARNING: speaker photo could not be loaded; continuing without it", flush=True)
    voice = mv.pick_voice("auto", "es") if a.voice == "auto" else a.voice
    metas = []
    for i in range(a.count):
        metas.append(make_one(i, a.start_seed + i * 7, a, photo, voice, work_root))
    (Path(a.out) / "videos.json").write_text(json.dumps(metas, ensure_ascii=False, indent=1))
    print("done", len(metas))


if __name__ == "__main__":
    main()

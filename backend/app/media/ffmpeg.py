"""Wrappers FFmpeg/ffprobe (subprocess, sem shell)."""
import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import RenderError, UserInputError

SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]
CAPTION_STYLES = {
    "bold": "Fontname=DejaVu Sans,Fontsize=16,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,Alignment=2,MarginV=60",
    "minimal": "Fontname=DejaVu Sans,Fontsize=12,PrimaryColour=&H00FFFFFF,BorderStyle=3,BackColour=&H80000000,Alignment=2,MarginV=50",
    "karaoke": "Fontname=DejaVu Sans,Fontsize=18,Bold=1,PrimaryColour=&H00FDB5C4,SecondaryColour=&H00FFFFFF,OutlineColour=&H00ED3A7C,BorderStyle=1,Outline=3,Alignment=2,MarginV=70",
}


def available() -> bool:
    s = get_settings()
    return not s.FFMPEG_DISABLED and bool(shutil.which(s.FFMPEG_BIN)) and bool(shutil.which(s.FFPROBE_BIN))


def _run(args: list[str], timeout: int = 3600) -> subprocess.CompletedProcess:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        raise RenderError("FFmpeg não encontrado no servidor") from e
    except subprocess.TimeoutExpired as e:
        raise RenderError("FFmpeg excedeu o tempo limite") from e
    if p.returncode != 0:
        raise RenderError(f"FFmpeg falhou: {p.stderr[-800:]}")
    return p


def probe(path: str) -> dict:
    s = get_settings()
    try:
        p = subprocess.run(
            [s.FFPROBE_BIN, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
            capture_output=True, text=True, timeout=120,
        )
    except FileNotFoundError as e:
        raise RenderError("ffprobe não encontrado no servidor") from e
    if p.returncode != 0:
        raise UserInputError("Arquivo de vídeo inválido ou corrompido", code="invalid_media")
    d = json.loads(p.stdout or "{}")
    v = next((st for st in d.get("streams", []) if st.get("codec_type") == "video"), None)
    if not v:
        raise UserInputError("O arquivo não contém trilha de vídeo", code="invalid_media")
    dur = float(d.get("format", {}).get("duration") or v.get("duration") or 0)
    return {
        "duration": dur,
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "has_audio": any(st.get("codec_type") == "audio" for st in d.get("streams", [])),
    }


def _font() -> str | None:
    return next((f for f in FONT_CANDIDATES if os.path.exists(f)), None)


def _esc_filter_path(path: str) -> str:
    return str(Path(path).resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _fmt_ts(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(segments: list[dict], path: str) -> None:
    lines = []
    for i, seg in enumerate(segments, 1):
        text = "\n".join(textwrap.wrap(seg["text"], 32)) or " "
        lines.append(f"{i}\n{_fmt_ts(seg['start'])} --> {_fmt_ts(seg['end'])}\n{text}\n")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def _fmt_ass_ts(t: float) -> str:
    cs = int(round(max(0.0, t) * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_text(text: str) -> str:
    return text.replace("\\", "").replace("{", "").replace("}", "").replace("\n", " ").strip()


def write_ass_karaoke(segments: list[dict], path: str, max_chars: int = 32) -> None:
    """Legenda karaokê (ASS, tag \\k): cada palavra acende no instante em que é falada.
    segments: [{start, end, text, words: [{start, end, text}]}] (tempos relativos ao corte)."""
    events = []
    for seg in segments:
        words = [w for w in seg.get("words") or [] if _ass_text(w.get("text", ""))]
        lines, cur = [], []
        for w in words:
            if cur and len(" ".join(_ass_text(x["text"]) for x in cur + [w])) > max_chars:
                lines.append(cur)
                cur = []
            cur.append(w)
        if cur:
            lines.append(cur)
        for line in lines:
            start, end = line[0]["start"], max(line[-1]["end"], line[0]["start"] + 0.2)
            parts = []
            for i, w in enumerate(line):
                nxt = line[i + 1]["start"] if i + 1 < len(line) else end
                parts.append(f"{{\\k{max(1, round((nxt - w['start']) * 100))}}}{_ass_text(w['text'])}")
            events.append(f"Dialogue: 0,{_fmt_ass_ts(start)},{_fmt_ass_ts(end)},Default,,0,0,0,,{' '.join(parts)}")
    Path(path).write_text("\n".join([
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 384", "PlayResY: 288", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
        "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Default,DejaVu Sans,18,&H00FDB5C4,&H00FFFFFF,&H00ED3A7C,&H00000000,-1,0,0,0,100,100,0,0,1,3,0,2,10,10,70,1", "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", *events, "",
    ]), encoding="utf-8")


def extract_audio(src: str, out: str) -> None:
    """Somente a trilha de áudio, mono 16 kHz MP3: arquivo pequeno para envio à transcrição."""
    _run([get_settings().FFMPEG_BIN, "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "48k", out])


def _crop_scale(aspect: str, reframe_x: float) -> str:
    tw, th = SIZES[aspect]
    r = tw / th
    rx = max(0.0, min(1.0, reframe_x))
    return (
        f"crop=w='min(iw,ih*{r:.6f})':h='min(ih,iw/{r:.6f})':x='(iw-ow)*{rx:.4f}':y='(ih-oh)/2',"
        f"scale={tw}:{th}:flags=lanczos,setsar=1"
    )


def cut_clip(src: str, out: str, start: float, end: float, aspect: str, reframe_x: float = 0.5,
             srt_path: str | None = None, caption_style: str = "bold", watermark: str | None = None) -> None:
    vf = _crop_scale(aspect, reframe_x)
    if srt_path:
        style = CAPTION_STYLES.get(caption_style, CAPTION_STYLES["bold"])
        vf += f",subtitles=filename='{_esc_filter_path(srt_path)}':force_style='{style}'"
    if watermark:
        vf += _drawtext_inline(watermark, "x=30:y=30", 42)
    _run([
        get_settings().FFMPEG_BIN, "-y", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", src,
        "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out,
    ])


def _drawtext_inline(text: str, pos: str, size: int) -> str:
    font = _font()
    ff = f"fontfile='{_esc_filter_path(font)}':" if font else ""
    safe = text.replace("\\", "").replace("'", "").replace(":", " ").replace("%", "")
    return f",drawtext={ff}text='{safe}':{pos}:fontsize={size}:fontcolor=white@0.85:box=1:boxcolor=0x7C3AED@0.55:boxborderw=12"


def render_story(scenes: list[dict], out: str, aspect: str, work_dir: str, watermark: str | None = None,
                 burn_captions: bool = True) -> None:
    """scenes: [{image, video|None, duration, caption, audio|None}] → MP4 (animação do provedor ou zoom suave na imagem),
    legendas e concat."""
    tw, th = SIZES[aspect]
    fps = 25
    font = _font()
    ff = f"fontfile='{_esc_filter_path(font)}':" if font else ""
    segs = []
    for i, sc in enumerate(scenes):
        frames = max(1, int(sc["duration"] * fps))
        if sc.get("video"):
            # segmento da animação: o último quadro fica congelado até o fim da cena (sem reiniciar o clipe)
            vf = (f"scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},fps={fps},"
                  f"tpad=stop_mode=clone:stop_duration={sc['duration']:.3f}")
            visual = ["-i", sc["video"]]
        else:
            vf = (
                f"scale={tw * 2}:{th * 2}:force_original_aspect_ratio=increase,crop={tw * 2}:{th * 2},"
                f"zoompan=z='min(zoom+0.0007,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={tw}x{th}:fps={fps}"
            )
            visual = ["-i", sc["image"]]
        if burn_captions and sc.get("caption"):
            tf = os.path.join(work_dir, f"cap_{i}.txt")
            Path(tf).write_text("\n".join(textwrap.wrap(sc["caption"], 30)[:5]), encoding="utf-8")
            vf += (
                f",drawtext={ff}textfile='{_esc_filter_path(tf)}':x=(w-text_w)/2:y=h-text_h-h*0.12:"
                f"fontsize={int(th * 0.03)}:fontcolor=white:line_spacing=12:box=1:boxcolor=black@0.45:boxborderw=18"
            )
        if watermark:
            vf += _drawtext_inline(watermark, "x=30:y=30", int(th * 0.025))
        seg = os.path.join(work_dir, f"seg_{i:03d}.mp4")
        audio = ["-i", sc["audio"]] if sc.get("audio") else ["-f", "lavfi", "-t", f"{sc['duration']:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
        _run([
            # -map explícito: a narração (entrada 1) vale mesmo se o MP4 da animação trouxer áudio próprio
            get_settings().FFMPEG_BIN, "-y", *visual, *audio, "-vf", vf, "-map", "0:v:0", "-map", "1:a:0",
            "-t", f"{sc['duration']:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-r", str(fps), "-c:a", "aac", "-ar", "44100", "-ac", "2", "-shortest", seg,
        ])
        segs.append(seg)
    lst = os.path.join(work_dir, "concat.txt")
    Path(lst).write_text("".join(f"file '{Path(s).resolve().as_posix()}'\n" for s in segs), encoding="utf-8")
    _run([get_settings().FFMPEG_BIN, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", out])


def thumbnail(src: str, out: str, at: float = 1.0) -> None:
    _run([get_settings().FFMPEG_BIN, "-y", "-ss", f"{at:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=480:-2", out], timeout=120)


# ---------- Estúdio YouTube ----------
def probe_audio(path: str) -> float:
    """Duração (s) de um arquivo de áudio; erro de usuário se não houver trilha de áudio."""
    s = get_settings()
    try:
        p = subprocess.run([s.FFPROBE_BIN, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                           capture_output=True, text=True, timeout=120)
    except FileNotFoundError as e:
        raise RenderError("ffprobe não encontrado no servidor") from e
    if p.returncode != 0:
        raise UserInputError("Arquivo de áudio inválido ou corrompido", code="invalid_media")
    d = json.loads(p.stdout or "{}")
    if not any(st.get("codec_type") == "audio" for st in d.get("streams", [])):
        raise UserInputError("O arquivo não contém trilha de áudio", code="invalid_media")
    return float(d.get("format", {}).get("duration") or 0)


def _hex_ff(color: str, alpha: float = 1.0) -> str:
    c = (color or "#FFFFFF").lstrip("#")
    return f"0x{c[:6] if len(c) >= 6 else 'FFFFFF'}@{alpha:.2f}"


def _atempo(rate: float) -> str:
    rate = max(0.5, min(2.0, float(rate or 1.0)))
    return f"atempo={rate:.3f}"


def youtube_size(aspect: str, height: int) -> tuple[int, int]:
    """Resolução de exportação: altura (720/1080) aplicada ao lado menor do formato."""
    base = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}[aspect]
    short = 1080 if height >= 1080 else 720
    if base[0] >= base[1]:
        w = int(short * base[0] / base[1])
        return w - w % 2, short
    h = int(short * base[1] / base[0])
    return short, h - h % 2


def render_youtube(scenes: list[dict], out: str, *, aspect: str, height: int, fps: int, quality: str, work_dir: str,
                   captions: dict | None, speech_rate: float = 1.0, watermark_image: str | None = None,
                   watermark_position: str = "inferior_direito", watermark_opacity: int = 70,
                   music: dict | None = None, mock_label: str | None = None) -> None:
    """scenes: [{image|video, duration, caption, audio|None, transition}] → MP4.

    Legendas no estilo do molde, transições (fade/zoom) por cena, narração com velocidade ajustável,
    marca d'água em imagem e trilha própria com volume e fade in/out, tudo processado no servidor.
    """
    tw, th = youtube_size(aspect, height)
    crf = "18" if quality == "high" else "23"
    font = _font()
    ff = f"fontfile='{_esc_filter_path(font)}':" if font else ""
    cap = captions or {}
    size = {"pequena": 0.035, "media": 0.045, "grande": 0.06}.get(cap.get("size"), 0.045)
    ypos = {"superior": "h*0.10", "centro": "(h-text_h)/2"}.get(cap.get("position"), "h-text_h-h*0.10")
    box = ":box=1:boxcolor=black@0.6:boxborderw=16" if cap.get("style") == "caixa" else ":borderw=3:bordercolor=black@0.85"
    segs = []
    for i, sc in enumerate(scenes):
        dur = max(1.0, float(sc["duration"]))
        frames = max(1, int(dur * fps))
        zoom = "min(zoom+0.0016,1.25)" if sc.get("transition") == "zoom" else "min(zoom+0.0006,1.10)"
        if sc.get("video"):
            vf = (f"scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},fps={fps},"
                  f"tpad=stop_mode=clone:stop_duration={dur:.3f}")
            inputs = ["-i", sc["video"]]
        else:
            vf = (f"scale={tw * 2}:{th * 2}:force_original_aspect_ratio=increase,crop={tw * 2}:{th * 2},"
                  f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={tw}x{th}:fps={fps}")
            inputs = ["-loop", "1", "-i", sc["image"]]
        if cap.get("enabled", True) and sc.get("caption"):
            text = sc["caption"].upper() if cap.get("uppercase") else sc["caption"]
            tf = os.path.join(work_dir, f"ytcap_{i}.txt")
            Path(tf).write_text("\n".join(textwrap.wrap(text, 34 if tw > th else 22)[:4]), encoding="utf-8")
            vf += (f",drawtext={ff}textfile='{_esc_filter_path(tf)}':x=(w-text_w)/2:y={ypos}:"
                   f"fontsize={int(min(tw, th) * size)}:fontcolor={_hex_ff(cap.get('color', '#FFFFFF'))}:line_spacing=10{box}")
        if sc.get("transition") in ("fade", "dinamicas", "deslize", "whip_pan", "glitch"):
            fd = min(0.4, dur / 4)
            vf += f",fade=t=in:st=0:d={fd:.2f},fade=t=out:st={dur - fd:.2f}:d={fd:.2f}"
        if mock_label:
            vf += _drawtext_inline(mock_label, "x=30:y=30", int(th * 0.025))
        if sc.get("audio"):
            audio = ["-i", sc["audio"]]
            af = ["-af", f"{_atempo(speech_rate)},apad"]
        else:
            audio = ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
            af = []
        seg = os.path.join(work_dir, f"ytseg_{i:03d}.mp4")
        _run([get_settings().FFMPEG_BIN, "-y", *inputs, *audio, "-vf", vf, *af, "-t", f"{dur:.3f}",
              "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", "veryfast", "-crf", crf, "-pix_fmt", "yuv420p",
              "-r", str(fps), "-c:a", "aac", "-ar", "44100", "-ac", "2", seg])
        segs.append(seg)
    lst = os.path.join(work_dir, "ytconcat.txt")
    Path(lst).write_text("".join(f"file '{Path(s).resolve().as_posix()}'\n" for s in segs), encoding="utf-8")
    joined = os.path.join(work_dir, "ytjoined.mp4") if (watermark_image or music) else out
    _run([get_settings().FFMPEG_BIN, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", joined])
    if joined == out:
        return
    total = sum(max(1.0, float(s["duration"])) for s in scenes)
    args = [get_settings().FFMPEG_BIN, "-y", "-i", joined]
    vchain, achain, vmap, amap = [], [], "0:v", "0:a"
    idx = 1
    if watermark_image:
        args += ["-i", watermark_image]
        wm_w = int(min(tw, th) * 0.14)
        m = int(min(tw, th) * 0.03)
        pos = {"superior_esquerdo": f"{m}:{m}", "superior_direito": f"W-w-{m}:{m}",
               "inferior_esquerdo": f"{m}:H-h-{m}"}.get(watermark_position, f"W-w-{m}:H-h-{m}")
        op = max(0.1, min(1.0, watermark_opacity / 100))
        vchain.append(f"[{idx}:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa={op:.2f}[wm];[0:v][wm]overlay={pos}[vout]")
        vmap = "[vout]"
        idx += 1
    if music:
        args += ["-stream_loop", "-1", "-i", music["path"]]
        vol = max(0.0, min(1.0, music.get("volume", 20) / 100))
        fin, fout = float(music.get("fade_in", 2)), float(music.get("fade_out", 3))
        mus = f"[{idx}:a]atrim=0:{total:.3f},volume={vol:.2f}"
        if fin > 0:
            mus += f",afade=t=in:st=0:d={fin:.2f}"
        if fout > 0:
            mus += f",afade=t=out:st={max(0.0, total - fout):.2f}:d={fout:.2f}"
        achain.append(mus + "[mus];[0:a][mus]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]")
        amap = "[aout]"
    args += ["-filter_complex", ";".join(vchain + achain), "-map", vmap, "-map", amap,
             "-c:v", "libx264" if vchain else "copy", *(["-preset", "veryfast", "-crf", crf, "-pix_fmt", "yuv420p"] if vchain else []),
             "-c:a", "aac", "-ar", "44100", "-movflags", "+faststart", "-t", f"{total:.3f}", out]
    _run(args)

"""Importadores de vídeo por link (YouTube / clipes da Twitch).

- ytdlp: baixa somente conteúdo público, sem login, sem burlar DRM, sem lives em andamento.
- mock: apenas desenvolvimento/testes (bloqueado em produção pelo create_job); gera vídeo de teste marcado.
- none: importação indisponível (sem simular sucesso).
"""
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field

from app.core.config import get_settings
from app.core.errors import TechnicalError, UserInputError
from app.media import ffmpeg
from app.providers.base import Provider

Progress = Callable[[float], None]


@dataclass
class ImportedFile:
    path: str
    ext: str
    title: str | None = None
    duration: float | None = None
    meta: dict = field(default_factory=dict)


class MediaImporter(Provider):
    def download(self, url: str, platform: str, dest_dir: str, *, max_bytes: int, max_seconds: int,
                 on_progress: Progress | None = None) -> ImportedFile:
        raise NotImplementedError


class NoImporter(MediaImporter):
    name = "none"

    def configured(self) -> bool:
        return False


# Mensagens do yt-dlp → motivo claro para o usuário (falha do usuário/conteúdo, sem reembolso a fazer: custo zero).
_USER_ERRORS = [
    (("private video", "is private"), "Este vídeo é privado. Somente vídeos públicos ou não listados podem ser importados."),
    (("sign in to confirm your age", "age-restricted", "age restricted"), "Vídeo com restrição de idade exige login e não pode ser importado."),
    (("members-only", "join this channel", "subscriber"), "Conteúdo exclusivo para membros/assinantes não pode ser importado."),
    (("not available in your country", "geo restrict", "geo-restrict"), "O vídeo não está disponível na região do servidor."),
    (("drm",), "O vídeo é protegido por DRM e não pode ser importado."),
    (("premiere", "will begin", "is upcoming", "this live event"), "O vídeo ainda não foi publicado (estreia ou live agendada)."),
    (("video unavailable", "has been removed", "does not exist", "clip not found", "404"), "Vídeo indisponível ou removido."),
    (("sign in to confirm you", "confirm you’re not a bot", "confirm you're not a bot"),
     "A plataforma bloqueou o acesso automático a este vídeo no momento. Tente mais tarde ou envie o arquivo pelo computador."),
]


def _user_message(err: str) -> str | None:
    low = err.lower()
    for keys, msg in _USER_ERRORS:
        if any(k in low for k in keys):
            return msg
    return None


class YtDlpImporter(MediaImporter):
    name = "yt-dlp"

    def configured(self) -> bool:
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            return False
        return True

    def _base_opts(self) -> dict:
        return {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 30, "retries": 3,
                "cachedir": False, "noprogress": True}

    def download(self, url, platform, dest_dir, *, max_bytes, max_seconds, on_progress=None):
        import yt_dlp

        try:
            with yt_dlp.YoutubeDL(self._base_opts()) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as e:
            msg = _user_message(str(e))
            if msg:
                raise UserInputError(msg, code="import_unavailable") from e
            raise TechnicalError(f"Falha ao consultar o vídeo: {str(e)[-300:]}", code="import_failed", provider=self.name,
                                 stage="validate") from e
        if not info or info.get("_type") == "playlist":
            raise UserInputError("O link não aponta para um único vídeo.", code="import_unsupported")
        if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
            raise UserInputError("Transmissões ao vivo não podem ser importadas. Aguarde o fim da live e o processamento do vídeo.",
                                 code="import_live")
        availability = info.get("availability")
        if availability and availability not in ("public", "unlisted"):
            raise UserInputError("Somente vídeos públicos ou não listados podem ser importados.", code="import_unavailable")
        if (info.get("age_limit") or 0) >= 18:
            raise UserInputError("Vídeo com restrição de idade exige login e não pode ser importado.", code="import_unavailable")
        if info.get("has_drm"):
            raise UserInputError("O vídeo é protegido por DRM e não pode ser importado.", code="import_unavailable")
        duration = float(info.get("duration") or 0)
        if duration and duration > max_seconds:
            raise UserInputError(f"Vídeo excede {max_seconds // 60} minutos.", code="too_long")

        def hook(d: dict) -> None:
            if d.get("status") == "downloading" and on_progress:
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                if total:
                    on_progress(min(1.0, d.get("downloaded_bytes", 0) / total))

        can_merge = ffmpeg.available()
        fmt = ("bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b[height<=1080]/b"
               if can_merge else "b[height<=1080][ext=mp4]/b[ext=mp4]/b")
        opts = {
            **self._base_opts(),
            "format": fmt,
            "outtmpl": os.path.join(dest_dir, "source.%(ext)s"),
            "max_filesize": max_bytes,
            "progress_hooks": [hook],
            "restrictfilenames": True,
        }
        if can_merge:
            opts["merge_output_format"] = "mp4"
            if os.path.dirname(get_settings().FFMPEG_BIN):
                opts["ffmpeg_location"] = os.path.dirname(get_settings().FFMPEG_BIN)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([info.get("webpage_url") or url])
        except yt_dlp.utils.DownloadError as e:
            msg = _user_message(str(e))
            if msg:
                raise UserInputError(msg, code="import_unavailable") from e
            raise TechnicalError(f"Falha no download: {str(e)[-300:]}", code="import_failed", provider=self.name, stage="download") from e
        files = [f for f in os.listdir(dest_dir) if f.startswith("source.") and not f.endswith((".part", ".ytdl"))]
        if not files:
            # max_filesize faz o yt-dlp pular o download sem erro
            raise UserInputError(f"O vídeo excede {max_bytes // (1024 * 1024)} MB.", code="file_too_large")
        path = os.path.join(dest_dir, files[0])
        return ImportedFile(path=path, ext=os.path.splitext(path)[1].lower(), title=info.get("title"), duration=duration or None,
                            meta={"uploader": info.get("uploader") or info.get("channel"), "extractor": info.get("extractor_key")})


class MockImporter(MediaImporter):
    """Somente dev/teste: não acessa a plataforma; gera um vídeo sintético identificado como MOCK."""

    name = "mock"
    is_mock = True

    def download(self, url, platform, dest_dir, *, max_bytes, max_seconds, on_progress=None):
        path = os.path.join(dest_dir, "source.mp4")
        duration = 60.0
        if ffmpeg.available():
            s = get_settings()
            subprocess.run(
                [s.FFMPEG_BIN, "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={duration}",
                 "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}", "-shortest", "-c:v", "libx264", "-preset",
                 "ultrafast", "-c:a", "aac", path],
                check=True, capture_output=True, timeout=300,
            )
        else:
            # sem FFmpeg (modo mock) o pipeline não lê o arquivo; grava um contêiner MP4 mínimo
            with open(path, "wb") as f:
                f.write(b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom")
        if on_progress:
            on_progress(1.0)
        return ImportedFile(path=path, ext=".mp4", title=f"Vídeo de teste ({platform})", duration=duration,
                            meta={"uploader": None, "extractor": "mock"})

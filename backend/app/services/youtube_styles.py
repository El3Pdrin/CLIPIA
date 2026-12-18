"""Biblioteca de estilos de edição do Estúdio YouTube.

Cada estilo é uma configuração real de produção (paleta, tipografia, legendas, animações, transições, composição,
elementos gráficos, texturas, efeitos, câmera, ritmo e trilha), consumida pelos moldes e pela produção (Fase 7).
Estilos personalizados nascem de uma referência enviada pelo usuário e analisada por IA (job cobrado da carteira).
"""
import io
import os
import tempfile
import uuid
from collections import Counter

from fastapi import UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import DomainError, NotFound, ProviderNotConfigured, UserInputError
from app.models import GenerationJob, User, VideoAsset, YoutubeStyle, YoutubeTemplate, utcnow
from app.providers import registry
from app.services import pricing
from app.services.jobs import add_cost, create_job, set_stage

HEX = r"^#[0-9A-Fa-f]{6}$"
MAX_CUSTOM = 30
MAX_IMAGE_MB = 10
MAX_VIDEO_MB = 200
FRAMES = 6
CAPTION_STYLES = ("classica", "destaque_palavra", "karaoke", "caixa", "minimalista")
TRANSITIONS = ("corte_seco", "fade", "zoom", "deslize", "glitch", "whip_pan", "dinamicas")
MOODS = ("epica", "misteriosa", "calma", "energetica", "tensa", "inspiradora", "divertida", "corporativa")
VISUALS = ("realista", "cinematografico", "ilustrado", "anime", "3d", "minimalista", "colagem", "pixel_art")


def _s(label, description, characteristics, *, palette, fonts, captions, animations, transition, transitions, composition,
       graphics, textures, effects, camera, cuts, pace, mood, volume, visual):
    cap_style, cap_pos, cap_size, cap_color, cap_hl, upper = captions
    return {
        "label": label, "description": description, "characteristics": characteristics,
        "config": {
            "palette": palette, "typography": {"heading": fonts[0], "body": fonts[1]},
            "captions": {"enabled": True, "style": cap_style, "position": cap_pos, "size": cap_size, "color": cap_color,
                         "highlight_color": cap_hl, "uppercase": upper},
            "animations": animations, "transition": transition, "transitions": transitions, "composition": composition,
            "graphic_elements": graphics, "textures": textures, "effects": effects, "camera_movements": camera,
            "pace": {"cuts_per_minute": cuts, "label": pace}, "music": {"enabled": True, "mood": mood, "volume": volume},
            "visual_style": visual,
        },
    }


STYLES: dict[str, dict] = {
    "dinamico": _s("Dinâmico", "Cortes rápidos, zooms de impacto e legendas que acompanham cada palavra. Ideal para retenção alta.",
                   ["Ritmo acelerado", "Zoom punch nos destaques", "Legendas palavra a palavra"],
                   palette=["#0B0B0F", "#FFD400", "#FF3D57", "#FFFFFF"], fonts=("Montserrat", "Inter"),
                   captions=("destaque_palavra", "centro", "grande", "#FFFFFF", "#FFD400", True),
                   animations=["zoom punch", "shake leve", "pop-in de texto"], transition="whip_pan",
                   transitions=["whip pan", "zoom in", "corte seco"], composition="Assunto centralizado, enquadramento fechado",
                   graphics=["setas", "círculos de destaque", "emojis"], textures=[], effects=["flash branco", "motion blur"],
                   camera=["zoom in rápido", "push-in"], cuts=36, pace="Muito rápido", mood="energetica", volume=25, visual="realista"),
    "colagem": _s("Colagem", "Recortes de papel, fotos sobrepostas e movimentos stop-motion com aspecto artesanal.",
                  ["Recortes com bordas brancas", "Camadas sobrepostas", "Movimento quadro a quadro"],
                  palette=["#F4EBDD", "#E4572E", "#29335C", "#F3A712", "#111111"], fonts=("Bebas Neue", "Courier Prime"),
                  captions=("caixa", "inferior", "media", "#111111", "#E4572E", True),
                  animations=["stop-motion 12 fps", "recortes deslizando", "fitas adesivas surgindo"], transition="deslize",
                  transitions=["papel rasgado", "deslize", "sobreposição"], composition="Camadas assimétricas com recortes",
                  graphics=["fita adesiva", "rabiscos", "selos"], textures=["papel", "meio-tom", "grão"],
                  effects=["sombra projetada", "bordas recortadas"], camera=["pan lento sobre a mesa"], cuts=18, pace="Moderado",
                  mood="divertida", volume=22, visual="colagem"),
    "sticker": _s("Sticker", "Elementos com contorno branco grosso, cores vivas e entradas elásticas como figurinhas.",
                  ["Contorno branco espesso", "Cores saturadas", "Animações elásticas"],
                  palette=["#FF5DA2", "#3DDCFF", "#FFE45C", "#7B5CFF", "#FFFFFF"], fonts=("Baloo 2", "Nunito"),
                  captions=("caixa", "inferior", "grande", "#FFFFFF", "#FF5DA2", False),
                  animations=["bounce", "squash and stretch", "wiggle"], transition="zoom",
                  transitions=["pop", "zoom", "giro rápido"], composition="Elementos destacados sobre fundo limpo",
                  graphics=["figurinhas", "balões", "estrelas"], textures=[], effects=["contorno branco", "sombra dura"],
                  camera=["estático com elementos em movimento"], cuts=26, pace="Rápido", mood="divertida", volume=24, visual="ilustrado"),
    "3d": _s("3D", "Cenas tridimensionais com profundidade, iluminação volumétrica e movimentos de câmera suaves.",
             ["Profundidade real", "Iluminação volumétrica", "Câmera orbital"],
             palette=["#0A0F1F", "#3A86FF", "#8338EC", "#E0E7FF"], fonts=("Space Grotesk", "Inter"),
             captions=("minimalista", "inferior", "media", "#FFFFFF", "#3A86FF", False),
             animations=["órbita", "extrusão de texto", "partículas"], transition="zoom",
             transitions=["dolly através do objeto", "zoom", "fade"], composition="Profundidade com primeiro plano e fundo",
             graphics=["objetos 3D", "texto extrudado"], textures=["materiais PBR"], effects=["profundidade de campo", "bloom"],
             camera=["órbita", "dolly in", "travelling"], cuts=14, pace="Moderado", mood="epica", volume=28, visual="3d"),
    "aurora": _s("Aurora", "Gradientes fluidos em tons frios, brilho suave e transições etéreas.",
                 ["Gradientes animados", "Brilho suave", "Clima contemplativo"],
                 palette=["#050816", "#00F5D4", "#7B2FF7", "#F15BB5", "#E0FBFC"], fonts=("Sora", "Inter"),
                 captions=("minimalista", "inferior", "media", "#E0FBFC", "#00F5D4", False),
                 animations=["ondas de gradiente", "fade de partículas"], transition="fade",
                 transitions=["dissolve", "fade", "luz varrendo"], composition="Espaço negativo amplo e texto centralizado",
                 graphics=["formas orgânicas", "linhas de luz"], textures=["névoa"], effects=["glow", "blur gaussiano"],
                 camera=["drift lento"], cuts=10, pace="Lento", mood="calma", volume=30, visual="minimalista"),
    "glass": _s("Glass", "Painéis translúcidos com desfoque de fundo, reflexos e interface moderna.",
                ["Glassmorphism", "Reflexos sutis", "Interface limpa"],
                palette=["#0F172A", "#94A3B8", "#38BDF8", "#F8FAFC"], fonts=("Plus Jakarta Sans", "Inter"),
                captions=("caixa", "inferior", "media", "#F8FAFC", "#38BDF8", False),
                animations=["painéis deslizando", "brilho percorrendo bordas"], transition="deslize",
                transitions=["deslize com blur", "fade"], composition="Cartões flutuantes em grade",
                graphics=["cartões translúcidos", "ícones lineares"], textures=["vidro fosco"], effects=["backdrop blur", "reflexo especular"],
                camera=["parallax suave"], cuts=16, pace="Moderado", mood="corporativa", volume=20, visual="minimalista"),
    "quadro_a_quadro": _s("Quadro a quadro", "Animação tradicional desenhada à mão, com leve tremor de traço entre quadros.",
                          ["Traço à mão", "Boiling lines", "12 quadros por segundo"],
                          palette=["#FFF8E7", "#222222", "#E76F51", "#2A9D8F"], fonts=("Patrick Hand", "Nunito"),
                          captions=("classica", "inferior", "media", "#222222", "#E76F51", False),
                          animations=["boiling lines", "on twos (12 fps)", "morph desenhado"], transition="corte_seco",
                          transitions=["desenho se formando", "corte seco"], composition="Ilustração plana centralizada",
                          graphics=["rabiscos", "setas desenhadas"], textures=["papel", "lápis"], effects=["tremor de traço"],
                          camera=["estático"], cuts=12, pace="Moderado", mood="inspiradora", volume=22, visual="ilustrado"),
    "pixel": _s("Pixel", "Visual retrô em pixel art, paleta limitada e transições em blocos.",
                ["Pixel art", "Paleta limitada", "Sons 8-bit"],
                palette=["#1A1C2C", "#5D275D", "#B13E53", "#EF7D57", "#FFCD75", "#41A6F6"], fonts=("Press Start 2P", "VT323"),
                captions=("caixa", "inferior", "pequena", "#FFFFFF", "#FFCD75", True),
                animations=["sprites 8 fps", "texto digitado"], transition="corte_seco",
                transitions=["dissolve em pixels", "wipe em blocos"], composition="Cenário em grade, personagens em sprite",
                graphics=["sprites", "barras de vida", "moedas"], textures=["pixelado"], effects=["scanlines", "dithering"],
                camera=["scroll lateral"], cuts=20, pace="Rápido", mood="divertida", volume=26, visual="pixel_art"),
    "rpg": _s("RPG", "Caixas de diálogo, menus e mapas inspirados em jogos de aventura, narrativa em missões.",
              ["Caixas de diálogo", "Interface de jogo", "Narrativa em missões"],
              palette=["#1B1F3B", "#C9A227", "#6A994E", "#F2E8CF", "#BC4749"], fonts=("Cinzel", "Lora"),
              captions=("caixa", "inferior", "media", "#F2E8CF", "#C9A227", False),
              animations=["texto letra a letra", "ícones de conquista"], transition="fade",
              transitions=["fade para preto", "abertura de mapa"], composition="Cena com interface sobreposta",
              graphics=["caixa de diálogo", "barra de XP", "mapa"], textures=["pergaminho"], effects=["vinheta", "brilho de item"],
              camera=["pan sobre mapa", "zoom em pontos de interesse"], cuts=14, pace="Moderado", mood="epica", volume=28, visual="ilustrado"),
    "cartoon": _s("Cartoon", "Personagens expressivos, cores chapadas e exageros cômicos.",
                  ["Cores chapadas", "Expressões exageradas", "Onomatopeias"],
                  palette=["#FFB703", "#FB8500", "#219EBC", "#023047", "#FFFFFF"], fonts=("Luckiest Guy", "Nunito"),
                  captions=("destaque_palavra", "inferior", "grande", "#FFFFFF", "#FFB703", True),
                  animations=["squash and stretch", "smear frames", "onomatopeias"], transition="zoom",
                  transitions=["íris", "zoom", "giro"], composition="Personagem em destaque, fundo simples",
                  graphics=["onomatopeias", "linhas de ação"], textures=[], effects=["contorno preto", "sombra chapada"],
                  camera=["zoom cômico", "tremor"], cuts=24, pace="Rápido", mood="divertida", volume=26, visual="ilustrado"),
    "anos_1930": _s("Anos 1930", "Preto e branco granulado, cartelas de texto e animação de borracha clássica.",
                    ["Preto e branco", "Grão de película", "Cartelas de texto"],
                    palette=["#0D0D0D", "#5C5C5C", "#BDBDBD", "#F2F2F2"], fonts=("Playfair Display", "Libre Baskerville"),
                    captions=("classica", "inferior", "media", "#F2F2F2", "#BDBDBD", False),
                    animations=["rubber hose", "piscar de projetor"], transition="fade",
                    transitions=["íris circular", "fade para preto"], composition="Enquadramento 4:3 com moldura",
                    graphics=["cartelas ornamentadas", "molduras art déco"], textures=["grão de filme", "arranhões"],
                    effects=["flicker", "vinheta forte"], camera=["estático"], cuts=10, pace="Lento", mood="divertida", volume=30,
                    visual="ilustrado"),
    "sitcom": _s("Sitcom", "Cenas em ambientes fixos, cortes de reação e cartelas coloridas de abertura.",
                 ["Cortes de reação", "Cartelas de abertura", "Iluminação clara"],
                 palette=["#FFF3E0", "#FF6F61", "#6B5B95", "#88B04B", "#222222"], fonts=("Fredoka", "Nunito"),
                 captions=("classica", "inferior", "media", "#FFFFFF", "#FF6F61", False),
                 animations=["freeze frame com texto", "entrada de cartela"], transition="corte_seco",
                 transitions=["corte seco", "cartela colorida"], composition="Plano médio em cenário fixo",
                 graphics=["cartelas com título", "setas de comentário"], textures=[], effects=["freeze frame"],
                 camera=["plano fixo", "corte para reação"], cuts=18, pace="Moderado", mood="divertida", volume=22, visual="realista"),
    "sci_fi": _s("Sci-fi", "Interfaces holográficas, neon e glitches tecnológicos.",
                 ["HUD holográfico", "Neon", "Glitch digital"],
                 palette=["#03045E", "#00F0FF", "#FF00E5", "#0B0C10", "#E0FFFF"], fonts=("Orbitron", "Rajdhani"),
                 captions=("minimalista", "inferior", "media", "#E0FFFF", "#00F0FF", True),
                 animations=["HUD surgindo", "linhas de varredura", "texto decodificando"], transition="glitch",
                 transitions=["glitch", "scan", "zoom digital"], composition="Assunto central com HUD nas bordas",
                 graphics=["HUD", "grades", "radar"], textures=["scanlines"], effects=["aberração cromática", "glow neon"],
                 camera=["dolly lento", "rotação sutil"], cuts=20, pace="Rápido", mood="tensa", volume=28, visual="cinematografico"),
    "livro_pop_up": _s("Livro Pop-up", "Páginas que se abrem e elementos de papel que se erguem em camadas.",
                       ["Camadas de papel", "Páginas virando", "Profundidade artesanal"],
                       palette=["#FDF6EC", "#8C5E58", "#4F772D", "#E9C46A", "#264653"], fonts=("Fraunces", "Lora"),
                       captions=("classica", "inferior", "media", "#264653", "#8C5E58", False),
                       animations=["dobra se erguendo", "página virando"], transition="deslize",
                       transitions=["virar página", "dobra"], composition="Cena em camadas sobre páginas abertas",
                       graphics=["dobraduras", "abas de papel"], textures=["papel cartão", "fibra"], effects=["sombra suave entre camadas"],
                       camera=["leve inclinação", "push-in"], cuts=10, pace="Lento", mood="inspiradora", volume=26, visual="ilustrado"),
    "keynote": _s("Keynote", "Apresentação limpa: tipografia grande, um conceito por tela e números em destaque.",
                  ["Uma ideia por tela", "Tipografia grande", "Gráficos simples"],
                  palette=["#FFFFFF", "#111111", "#0A84FF", "#8E8E93"], fonts=("Inter", "Inter"),
                  captions=("minimalista", "inferior", "media", "#111111", "#0A84FF", False),
                  animations=["build de elementos", "contadores numéricos"], transition="fade",
                  transitions=["dissolve", "magic move"], composition="Espaço em branco amplo, hierarquia clara",
                  graphics=["gráficos de barra", "ícones", "números grandes"], textures=[], effects=[],
                  camera=["estático"], cuts=8, pace="Lento", mood="corporativa", volume=18, visual="minimalista"),
    "screencast": _s("Screencast", "Gravação de tela com zoom no cursor, destaques e passos numerados.",
                     ["Zoom no cursor", "Passos numerados", "Destaques de interface"],
                     palette=["#F5F7FA", "#1F2937", "#22C55E", "#F59E0B"], fonts=("Inter", "JetBrains Mono"),
                     captions=("caixa", "inferior", "media", "#FFFFFF", "#22C55E", False),
                     animations=["zoom no cursor", "realce de clique"], transition="zoom",
                     transitions=["zoom", "corte seco"], composition="Tela inteira com webcam no canto",
                     graphics=["numeração de passos", "caixas de destaque", "atalhos de teclado"], textures=[],
                     effects=["spotlight", "desfoque de fundo"], camera=["zoom digital acompanhando o cursor"], cuts=12,
                     pace="Moderado", mood="corporativa", volume=12, visual="minimalista"),
    "terminal_ascii": _s("Terminal ASCII", "Texto monoespaçado verde sobre preto, arte ASCII e efeito de digitação.",
                         ["Fonte monoespaçada", "Arte ASCII", "Digitação"],
                         palette=["#000000", "#00FF41", "#008F11", "#D1FFD6"], fonts=("JetBrains Mono", "IBM Plex Mono"),
                         captions=("minimalista", "inferior", "media", "#00FF41", "#D1FFD6", False),
                         animations=["digitação com cursor", "rolagem de terminal"], transition="corte_seco",
                         transitions=["limpar tela", "glitch"], composition="Texto alinhado à esquerda em janela de terminal",
                         graphics=["arte ASCII", "prompt de comando"], textures=["scanlines"], effects=["brilho de fósforo", "flicker"],
                         camera=["estático"], cuts=14, pace="Moderado", mood="tensa", volume=22, visual="minimalista"),
    "backrooms": _s("Backrooms", "Ambientes liminares amarelados, câmera na mão e tensão silenciosa.",
                    ["Espaços liminares", "Câmera na mão", "Iluminação fluorescente"],
                    palette=["#C8B560", "#8A7F3E", "#E8DFA6", "#2B2A1E"], fonts=("Special Elite", "Courier Prime"),
                    captions=("classica", "inferior", "pequena", "#E8DFA6", "#C8B560", False),
                    animations=["estática VHS", "data e hora na tela"], transition="glitch",
                    transitions=["estática", "corte seco"], composition="Corredores em ponto de fuga central",
                    graphics=["timestamp VHS", "REC"], textures=["VHS", "ruído"], effects=["aberração cromática", "vinheta", "ruído"],
                    camera=["câmera na mão", "caminhada lenta"], cuts=8, pace="Lento", mood="misteriosa", volume=18,
                    visual="realista"),
}


# ---------- validação dos estilos personalizados ----------
class StyleCaptions(BaseModel):
    enabled: bool = True
    style: str = "destaque_palavra"
    position: str = "inferior"
    size: str = "media"
    color: str = Field("#FFFFFF", pattern=HEX)
    highlight_color: str = Field("#963FFF", pattern=HEX)
    uppercase: bool = False

    @field_validator("style")
    @classmethod
    def _st(cls, v):
        if v not in CAPTION_STYLES:
            raise ValueError("Estilo de legenda inválido")
        return v

    @field_validator("position")
    @classmethod
    def _pos(cls, v):
        if v not in ("inferior", "centro", "superior"):
            raise ValueError("Posição inválida")
        return v

    @field_validator("size")
    @classmethod
    def _size(cls, v):
        if v not in ("pequena", "media", "grande"):
            raise ValueError("Tamanho inválido")
        return v


def _texts(n: int):
    return Field(default_factory=list, max_length=n)


class StyleConfig(BaseModel):
    palette: list[str] = Field(default_factory=list, max_length=8)
    typography: dict = Field(default_factory=lambda: {"heading": "Inter", "body": "Inter"})
    captions: StyleCaptions = Field(default_factory=StyleCaptions)
    animations: list[str] = _texts(8)
    transition: str = "dinamicas"
    transitions: list[str] = _texts(8)
    composition: str = Field("", max_length=300)
    graphic_elements: list[str] = _texts(10)
    textures: list[str] = _texts(8)
    effects: list[str] = _texts(8)
    camera_movements: list[str] = _texts(8)
    pace: dict = Field(default_factory=lambda: {"cuts_per_minute": 15, "label": "Moderado"})
    music: dict = Field(default_factory=lambda: {"enabled": True, "mood": "calma", "volume": 20})
    visual_style: str = "cinematografico"

    @field_validator("palette")
    @classmethod
    def _pal(cls, v):
        import re

        if any(not re.fullmatch(HEX, c) for c in v):
            raise ValueError("Cores devem estar no formato #RRGGBB")
        return [c.upper() for c in v]

    @field_validator("animations", "transitions", "graphic_elements", "textures", "effects", "camera_movements")
    @classmethod
    def _clean(cls, v):
        return [str(x).strip()[:80] for x in v if str(x).strip()]

    @field_validator("typography")
    @classmethod
    def _typo(cls, v):
        return {"heading": str(v.get("heading") or "Inter")[:60], "body": str(v.get("body") or "Inter")[:60]}

    @field_validator("transition")
    @classmethod
    def _tr(cls, v):
        if v not in TRANSITIONS:
            raise ValueError("Transição inválida")
        return v

    @field_validator("pace")
    @classmethod
    def _pace(cls, v):
        try:
            cuts = int(v.get("cuts_per_minute", 15))
        except (TypeError, ValueError):
            raise ValueError("Ritmo inválido") from None
        return {"cuts_per_minute": max(1, min(120, cuts)), "label": str(v.get("label") or "")[:40]}

    @field_validator("music")
    @classmethod
    def _music(cls, v):
        mood = v.get("mood", "calma")
        if mood not in MOODS:
            raise ValueError("Clima de trilha inválido")
        try:
            vol = int(v.get("volume", 20))
        except (TypeError, ValueError):
            raise ValueError("Volume inválido") from None
        return {"enabled": bool(v.get("enabled", True)), "mood": mood, "volume": max(0, min(100, vol))}

    @field_validator("visual_style")
    @classmethod
    def _vis(cls, v):
        if v not in VISUALS:
            raise ValueError("Estilo visual inválido")
        return v


# os estilos embutidos também passam pela validação (garante que a biblioteca é aplicável)
for _k, _v in STYLES.items():
    StyleConfig(**_v["config"])


def catalog() -> list[dict]:
    return [{"key": k, "label": v["label"], "description": v["description"], "characteristics": v["characteristics"],
             "config": v["config"], "builtin": True} for k, v in STYLES.items()]


# ---------- estilos personalizados ----------
def get_custom(db: Session, user_id, style_id: uuid.UUID) -> YoutubeStyle:
    st = db.get(YoutubeStyle, style_id)
    if st is None or st.user_id != user_id or st.deleted_at is not None:
        raise NotFound("Estilo não encontrado")
    return st


def resolve(db: Session, user_id, key: str) -> dict:
    """Configuração aplicável de um estilo embutido (`chave`) ou personalizado (`custom:<uuid>`)."""
    if key in STYLES:
        return {"key": key, "label": STYLES[key]["label"], "config": STYLES[key]["config"]}
    if key.startswith("custom:"):
        try:
            sid = uuid.UUID(key.split(":", 1)[1])
        except ValueError:
            raise NotFound("Estilo não encontrado") from None
        st = get_custom(db, user_id, sid)
        if st.status != "ready":
            raise UserInputError("Este estilo ainda não foi analisado.", code="style_not_ready")
        return {"key": key, "label": st.name, "config": st.config}
    raise NotFound("Estilo não encontrado")


def _palette(images: list) -> list[str]:
    """Cores predominantes medidas nos quadros (quantização), sem IA."""
    counter: Counter = Counter()
    for img in images:
        small = img.convert("RGB").resize((64, 64))
        q = small.quantize(colors=6, method=2)
        pal = q.getpalette()[: 6 * 3]
        for count, idx in q.getcolors() or []:
            r, g, b = pal[idx * 3: idx * 3 + 3]
            counter[(r // 16 * 16, g // 16 * 16, b // 16 * 16)] += count
    return [f"#{r:02X}{g:02X}{b:02X}" for (r, g, b), _ in counter.most_common(6)]


def _store_jpeg(db: Session, user_id, img, idx: int) -> VideoAsset:
    img = img.convert("RGB")
    img.thumbnail((1024, 1024))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    data = buf.getvalue()
    key = f"style_refs/{user_id}/{uuid.uuid4().hex}.jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
        tmp.write(data)
        path = tmp.name
    try:
        registry.get_storage().put_file(path, key, "image/jpeg")
    finally:
        os.unlink(path)
    a = VideoAsset(user_id=user_id, kind="style_ref", storage_key=key, content_type="image/jpeg", size_bytes=len(data),
                   width=img.width, height=img.height, meta={"frame": idx})
    db.add(a)
    db.flush()
    return a


def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    data = io.BytesIO()
    while chunk := file.file.read(1024 * 1024):
        data.write(chunk)
        if data.tell() > max_bytes:
            raise UserInputError(f"Arquivo muito grande (máx. {max_bytes // (1024 * 1024)} MB).", code="file_too_large")
    raw = data.getvalue()
    if not raw:
        raise UserInputError("Arquivo vazio.", code="empty_file")
    return raw


def _frames_from_video(raw: bytes) -> list:
    from PIL import Image

    from app.media import ffmpeg

    if not ffmpeg.available():
        raise ProviderNotConfigured("Análise de vídeo indisponível (FFmpeg não configurado). Envie imagens da referência.")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "ref.bin")
        with open(src, "wb") as f:
            f.write(raw)
        try:
            info = ffmpeg.probe(src)
        except Exception:
            raise UserInputError("Não foi possível ler o vídeo enviado.", code="bad_video") from None
        dur = float(info.get("duration") or 0)
        if dur <= 0:
            raise UserInputError("Não foi possível ler o vídeo enviado.", code="bad_video")
        frames = []
        for i in range(FRAMES):
            out = os.path.join(tmp, f"f{i}.jpg")
            try:
                ffmpeg.thumbnail(src, out, at=dur * (i + 0.5) / FRAMES)
                with Image.open(out) as im:
                    frames.append(im.copy())
            except Exception:  # noqa: S112 - quadro ilegível é ignorado
                continue
    if not frames:
        raise UserInputError("Não foi possível extrair quadros do vídeo.", code="bad_video")
    return frames


def create_from_reference(db: Session, user: User, files: list[UploadFile], name: str, notes: str) -> YoutubeStyle:
    from PIL import Image, UnidentifiedImageError

    n = db.query(YoutubeStyle).filter(YoutubeStyle.user_id == user.id, YoutubeStyle.deleted_at.is_(None)).count()
    if n >= MAX_CUSTOM:
        raise UserInputError(f"Limite de {MAX_CUSTOM} estilos personalizados atingido.", code="styles_limit")
    if not files or len(files) > FRAMES:
        raise UserInputError(f"Envie um vídeo ou de 1 a {FRAMES} imagens da referência.", code="bad_reference")
    images, kind = [], "images"
    Image.MAX_IMAGE_PIXELS = 40_000_000
    for f in files:
        ctype = (f.content_type or "").lower()
        if ctype.startswith("video/"):
            if len(files) > 1:
                raise UserInputError("Envie apenas um vídeo por referência.", code="bad_reference")
            images, kind = _frames_from_video(_read_upload(f, MAX_VIDEO_MB * 1024 * 1024)), "video"
            break
        raw = _read_upload(f, MAX_IMAGE_MB * 1024 * 1024)
        try:
            with Image.open(io.BytesIO(raw)) as probe:
                probe.verify()
            img = Image.open(io.BytesIO(raw))
            if img.format not in ("PNG", "JPEG", "WEBP"):
                raise UserInputError("Formato não suportado. Envie PNG, JPG, WEBP ou um vídeo.", code="bad_image")
            img.load()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError):
            raise UserInputError("Formato não suportado. Envie PNG, JPG, WEBP ou um vídeo.", code="bad_image") from None
        images.append(img)
    assets = [_store_jpeg(db, user.id, im, i) for i, im in enumerate(images)]
    st = YoutubeStyle(user_id=user.id, name=(name.strip() or "Estilo personalizado")[:120], description="", status="pending",
                      reference={"kind": kind, "frame_asset_ids": [str(a.id) for a in assets], "extracted_palette": _palette(images),
                                 "notes": notes.strip()[:1000]})
    db.add(st)
    db.flush()
    return st


def analysis_cost() -> int:
    return int(pricing.value("PRICE_YT_STYLE_ANALYSIS"))


def start_analysis(db: Session, user: User, st: YoutubeStyle, idem_key: str) -> tuple[GenerationJob, bool]:
    if not st.reference.get("frame_asset_ids"):
        raise UserInputError("Este estilo não tem referência para analisar.", code="no_reference")
    registry.assert_enabled(db, "llm")
    llm = registry.get_llm()
    if not llm.configured():
        raise ProviderNotConfigured("Análise por IA aguardando configuração")
    running = db.scalar(select(GenerationJob.id).where(GenerationJob.user_id == user.id, GenerationJob.type == "yt_style_analysis",
                                                       GenerationJob.status.in_(("queued", "running")),
                                                       GenerationJob.params["style_id"].as_string() == str(st.id)))
    if running:
        raise DomainError("Uma análise deste estilo já está em andamento.", code="analysis_running")
    return create_job(db, user=user, project=None, type_="yt_style_analysis", cost=analysis_cost(),
                      params={"style_id": str(st.id)}, idem_key=idem_key, is_mock=llm.is_mock)


def handle_analysis(db: Session, job: GenerationJob) -> None:
    st = db.get(YoutubeStyle, uuid.UUID(job.params["style_id"]))
    if st is None or st.user_id != job.user_id or st.deleted_at is not None:
        raise UserInputError("O estilo foi removido antes da análise.", code="style_missing")
    st.status = "analyzing"
    set_stage(db, job, "analyzing", 30, "Analisando a referência")
    storage = registry.get_storage()
    frames = []
    with tempfile.TemporaryDirectory() as tmp:
        for aid in st.reference.get("frame_asset_ids", []):
            a = db.get(VideoAsset, uuid.UUID(aid))
            if a is None or a.user_id != st.user_id:
                continue
            path = os.path.join(tmp, f"{a.id}.jpg")
            storage.get_file(a.storage_key, path)
            with open(path, "rb") as f:
                frames.append(f.read())
    if not frames:
        raise UserInputError("Os quadros da referência não estão mais disponíveis.", code="frames_missing")
    r = registry.get_llm().analyze_style_reference(frames=frames, extracted_palette=st.reference.get("extracted_palette", []),
                                                   notes=st.reference.get("notes", ""), language="pt-BR")
    add_cost(job, r)
    out = r.data["style"]
    import re

    palette = [c.upper() for c in out.get("palette", []) if re.fullmatch(HEX, str(c))][:8] or st.reference.get("extracted_palette", [])[:6]
    hl = palette[1] if len(palette) > 1 else "#963FFF"
    config = StyleConfig(
        palette=palette, typography={"heading": out.get("heading_font"), "body": out.get("body_font")},
        captions=StyleCaptions(style=out.get("captions_style", "destaque_palavra"), position=out.get("captions_position", "inferior"),
                               highlight_color=hl if re.fullmatch(HEX, hl) else "#963FFF"),
        animations=out.get("animations", []), transition=out.get("transition", "dinamicas"),
        transitions=out.get("transitions_detail", []), composition=str(out.get("composition", ""))[:300],
        graphic_elements=out.get("graphic_elements", []), textures=out.get("textures", []), effects=out.get("effects", []),
        camera_movements=out.get("camera_movements", []),
        pace={"cuts_per_minute": out.get("pace_cuts_per_minute", 15), "label": out.get("pace_label", "")},
        music={"enabled": True, "mood": out.get("music_mood", "calma"), "volume": 22}, visual_style=out.get("visual_style", "cinematografico"),
    )
    if st.name in ("", "Estilo personalizado"):
        st.name = str(out.get("name") or st.name)[:120]
    st.description = str(out.get("description", ""))[:2000]
    st.characteristics = [str(c)[:120] for c in out.get("characteristics", [])][:8]
    st.config = config.model_dump(mode="json")
    st.status = "ready"
    st.is_mock = r.is_mock
    job.result = {"style_id": str(st.id)}
    db.flush()


def mark_failed(db: Session, style_id) -> None:
    st = db.get(YoutubeStyle, uuid.UUID(str(style_id)))
    if st is not None and st.status in ("pending", "analyzing"):
        st.status = "failed"


def delete_custom(db: Session, user_id, st: YoutubeStyle) -> None:
    st.deleted_at = utcnow()
    key = f"custom:{st.id}"
    for t in db.scalars(select(YoutubeTemplate).where(YoutubeTemplate.user_id == user_id, YoutubeTemplate.deleted_at.is_(None))):
        if (t.settings or {}).get("editing_style") == key:
            t.settings = {**t.settings, "editing_style": None}
    db.flush()


# ---------- aplicar a um molde ----------
def apply_to_template(db: Session, user_id, key: str, template: YoutubeTemplate, merge: bool) -> YoutubeTemplate:
    style = resolve(db, user_id, key)
    s = dict(template.settings or {})
    s["editing_style"] = key
    if merge:
        c = style["config"]
        if c.get("palette"):
            s["palette"] = c["palette"][:8]
        s["typography"] = c["typography"]
        s["captions"] = {**(s.get("captions") or {}), **c["captions"]}
        s["transitions"] = c["transition"]
        s["music"] = c["music"]
        s["visual_style"] = c["visual_style"]
    template.settings = s
    db.flush()
    return template


# ---------- serialização ----------
def serialize_custom(db: Session, st: YoutubeStyle) -> dict:
    storage = registry.get_storage()
    ttl = get_settings().SIGNED_URL_TTL_SECONDS
    frames = []
    for aid in (st.reference or {}).get("frame_asset_ids", [])[:FRAMES]:
        a = db.get(VideoAsset, uuid.UUID(aid))
        if a is not None:
            frames.append(storage.signed_url(a.storage_key, ttl))
    return {
        "key": f"custom:{st.id}", "id": str(st.id), "label": st.name, "description": st.description, "status": st.status,
        "characteristics": st.characteristics, "config": st.config if st.status == "ready" else None, "builtin": False,
        "is_mock": st.is_mock, "reference": {"kind": st.reference.get("kind"), "frames": frames,
                                             "extracted_palette": st.reference.get("extracted_palette", [])},
        "created_at": st.created_at.isoformat() if st.created_at else None,
    }

"""Tabela de preços/consumo. O backend é a única fonte do custo.

Valores padrão vêm do ambiente; o painel administrativo pode sobrescrevê-los (tabela app_settings).
Cache em memória de curta duração (OVERRIDE_TTL) e invalidação imediata no processo que salvou.
"""
import json
import math
import threading
import time

from app.core.config import get_settings

EDITABLE = {
    # chave: (rótulo, grupo, mínimo, máximo)
    "PRICE_STORY_30S": ("História de 30 s", "Vídeo 3D", 0, 10_000),
    "PRICE_STORY_60S": ("História de 1 min", "Vídeo 3D", 0, 10_000),
    "PRICE_STORY_120S": ("História de 2 min", "Vídeo 3D", 0, 10_000),
    "PRICE_STORY_300S": ("História de 5 min", "Vídeo 3D", 0, 10_000),
    "PRICE_SCENE_CHANGE": ("Troca de imagem de cena", "Edições", 0, 1_000),
    "PRICE_TEXT_EDIT": ("Edição de texto", "Edições", 0, 1_000),
    "PRICE_CAPTION_EDIT": ("Edição de legenda", "Edições", 0, 1_000),
    "PRICE_MUSIC_EDIT": ("Troca de música", "Edições", 0, 1_000),
    "PRICE_CLIPS_PER_SOURCE_MINUTE": ("Clipes: análise do vídeo-fonte (por minuto)", "Clipes", 0, 1_000),
    "PRICE_CLIPS_MINIMUM": ("Clipes: custo mínimo", "Clipes", 0, 10_000),
    "PRICE_CLIPS_PER_CUT": ("Clipes: geração de corte (por corte)", "Clipes", 0, 1_000),
    "PRICE_CLIPS_CAPTIONS_PER_MINUTE": ("Clipes: legendas automáticas (por minuto de corte)", "Clipes", 0, 1_000),
    "PRICE_CLIPS_CUSTOM_CAPTIONS": ("Clipes: legendas personalizadas (adicional por corte)", "Clipes", 0, 1_000),
    "PRICE_CLIPS_RESIZE_PER_CUT": ("Clipes: redimensionamento (por corte)", "Clipes", 0, 1_000),
    "PRICE_SUBTITLES_PER_MINUTE": ("Legendas (por minuto)", "Complementares", 0, 1_000),
    "PRICE_SUBTITLE_TRANSLATION_PER_MINUTE": ("Tradução de legendas (por minuto)", "Complementares", 0, 1_000),
    "WELCOME_CREDITS": ("Créditos de boas-vindas (uma vez por conta)", "Créditos", 0, 10_000),
    "WELCOME_CREDITS_VALID_DAYS": ("Validade dos créditos de boas-vindas (dias; 0 = não expiram)", "Créditos", 0, 3_650),
    "ADDON_CREDITS_VALID_DAYS": ("Validade dos créditos adicionais (dias; 0 = não expiram)", "Créditos", 0, 3_650),
    "SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END": ("Créditos de assinatura após o fim do plano (dias; 0 = continuam válidos)", "Créditos", 0, 3_650),
    "ADDON_REQUIRES_SUBSCRIPTION": ("Pacotes adicionais só para assinantes (1 = sim, 0 = não)", "Créditos", 0, 1),
    "PLAN_ACCESS_ENFORCED": ("Aplicar permissões por plano (1 = sim, 0 = não)", "Planos", 0, 1),
    "SUBSCRIPTION_GRACE_DAYS": ("Tolerância após o vencimento (dias corridos)", "Planos", 0, 30),
    "UPGRADE_MIN_CHARGE_CENTS": ("Valor mínimo da cobrança de upgrade (centavos)", "Planos", 100, 100_000),
    "TARGET_MARGIN_PERCENT": ("Meta de margem bruta (%)", "Financeiro", 0, 95),
    "REVENUE_PER_CREDIT_OVERRIDE_MILLICENTS": ("Receita por crédito (milésimos de centavo; 0 = automático)", "Financeiro", 0, 10_000_000),
    "PRICE_CLIP_RERENDER_TRIM": ("Clipes: novo corte/render", "Clipes", 0, 1_000),
    "PRICE_YT_SCRIPT": ("Roteiro", "Estúdio YouTube", 0, 10_000),
    "PRICE_YT_SCRIPT_TOOL": ("Ferramenta de roteiro (expandir, resumir, revisar...)", "Estúdio YouTube", 0, 10_000),
    "PRICE_YT_IDEA_ANALYSIS": ("Análise de ideia/referência", "Estúdio YouTube", 0, 10_000),
    "PRICE_YT_STYLE_ANALYSIS": ("Análise de referência de estilo", "Estúdio YouTube", 0, 10_000),
    "PRICE_YT_VOICE_PER_MINUTE": ("Narração: por minuto", "Estúdio YouTube", 0, 10_000),
    "PRICE_YT_IMAGE_SCENE": ("Imagem por cena", "Estúdio YouTube", 0, 10_000),
    "PRICE_ANIMATION_PER_SECOND": ("Animação com IA (por segundo animado)", "Vídeo 3D", 0, 1_000),
    "PRICE_YT_RENDER_PER_MINUTE": ("Renderização: por minuto", "Estúdio YouTube", 0, 10_000),
    "PRICE_YT_THUMBNAIL": ("Thumbnail", "Estúdio YouTube", 0, 10_000),
    "PRICE_YT_METADATA": ("Título, descrição e tags", "Estúdio YouTube", 0, 10_000),
    "FREE_SCRIPT_GENERATIONS_PER_PROJECT": ("Roteiros gratuitos por projeto", "Vídeo 3D", 0, 100),
    "CREDIT_BASE_PACK_CREDITS": ("Referência: créditos do pacote base", "Referência comercial", 1, 100_000),
    "CREDIT_BASE_PACK_PRICE_CENTS": ("Referência: preço do pacote base (centavos)", "Referência comercial", 1, 10_000_000),
}
# Planos comerciais antigos: sem ferramentas configuradas, mantêm acesso total (assinantes preservados).
LEGACY_PLAN_IDS = frozenset({"creator", "pro", "studio", "agency"})
OVERRIDE_TTL = 15
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "data": None}


def _overrides() -> dict:
    with _lock:
        if _cache["data"] is not None and time.monotonic() - _cache["at"] < OVERRIDE_TTL:
            return _cache["data"]
    from app.core.db import engine

    try:
        # Leitura fora de transação ORM: não disputa o lock de escrita da requisição em andamento (SQLite).
        raw = engine.raw_connection()
        try:
            cur = raw.cursor()
            cur.execute("SELECT key, value FROM app_settings")
            # SQLite devolve o JSON como texto; o PostgreSQL já devolve o valor decodificado (inclusive strings simples).
            raw_json = engine.dialect.name == "sqlite"
            data = {k: (json.loads(v) if raw_json and isinstance(v, str) else v) for k, v in cur.fetchall()}
            cur.close()
        finally:
            raw.close()
    except Exception:  # tabela ausente (antes da migration) ou banco indisponível: usa padrões
        data = _cache["data"] or {}
    with _lock:
        _cache.update(at=time.monotonic(), data=data)
    return data


def invalidate() -> None:
    with _lock:
        _cache.update(at=0.0, data=None)


def value(key: str) -> int:
    v = _overrides().get(key)
    return int(v) if isinstance(v, int) and not isinstance(v, bool) else int(getattr(get_settings(), key))


def default_packages() -> list[dict]:
    return json.loads(get_settings().PACKAGES_JSON)


def default_plans() -> list[dict]:
    return json.loads(get_settings().PLANS_JSON)


def free_plan() -> dict:
    p = dict(_overrides().get("FREE_PLAN") or json.loads(get_settings().FREE_PLAN_JSON))
    p.setdefault("pending", [])
    p["monthly_credits"] = 0
    p["welcome_credits"] = value("WELCOME_CREDITS")
    p["tools"] = [t.strip() for t in get_settings().FREE_PLAN_TOOLS.split(",") if t.strip()]
    p["price_label"] = brl(0)
    return p


class PricingError(ValueError):
    pass


def brl(cents: int) -> str:
    return f"R$ {cents // 100:,}".replace(",", ".") + f",{cents % 100:02d}"


def packages(include_inactive: bool = False) -> list[dict]:
    data = [dict(p) for p in (_overrides().get("PACKAGES") or default_packages())]
    for p in data:
        p.setdefault("active", True)
        p["price_label"] = brl(p["price_cents"])
        p["price_per_credit_cents"] = round(p["price_cents"] / p["credits"], 2)
    return data if include_inactive else [p for p in data if p["active"]]


def get_package(package_id: str) -> dict:
    for p in packages():
        if p["id"] == package_id:
            return p
    raise PricingError("Pacote inválido")


def plans(include_inactive: bool = False) -> list[dict]:
    data = [dict(p) for p in (_overrides().get("PLANS") or default_plans())]
    for p in data:
        p.setdefault("active", True)
        p.setdefault("features", [])
        p.setdefault("pending", [])
        p.setdefault("recommended", False)
        p.setdefault("tools", [])
        p.setdefault("legacy", p["id"] in LEGACY_PLAN_IDS and not p["tools"])
        p["price_label"] = brl(p["price_cents"])
        p["price_per_credit_cents"] = round(p["price_cents"] / p["monthly_credits"], 2)
        annual = p.get("annual_price_cents")
        if annual:
            p["annual_price_label"] = brl(annual)
            p["annual_monthly_equivalent_cents"] = round(annual / 12)
            p["annual_monthly_equivalent_label"] = brl(round(annual / 12))
            p["annual_savings_cents"] = p["price_cents"] * 12 - annual
            p["annual_discount_percent"] = round(100 * (1 - annual / (p["price_cents"] * 12)), 1)
    return data if include_inactive else [p for p in data if p["active"]]


def get_plan(plan_id: str, include_inactive: bool = False) -> dict:
    for p in plans(include_inactive=include_inactive):
        if p["id"] == plan_id:
            return p
    raise PricingError("Plano inválido")


def plan_name(plan_id: str) -> str:
    try:
        return get_plan(plan_id, include_inactive=True)["name"]
    except PricingError:
        return plan_id


def plan_charge(plan: dict, cycle: str) -> int:
    """Valor cobrado no ciclo escolhido (centavos)."""
    if cycle == "annual":
        if not plan.get("annual_price_cents"):
            raise PricingError("Este plano não tem cobrança anual")
        return int(plan["annual_price_cents"])
    return int(plan["price_cents"])


def story_prices() -> dict[str, int]:
    return {"30": value("PRICE_STORY_30S"), "60": value("PRICE_STORY_60S"), "120": value("PRICE_STORY_120S"),
            "300": value("PRICE_STORY_300S")}


def story_cost(duration_seconds: int) -> int:
    table = story_prices()
    key = str(int(duration_seconds))
    if key not in table:
        raise PricingError("Duração não suportada")
    return table[key]


def edit_prices() -> dict[str, int]:
    return {
        "text": value("PRICE_TEXT_EDIT"),
        "caption": value("PRICE_CAPTION_EDIT"),
        "music": value("PRICE_MUSIC_EDIT"),
        "scene_image": value("PRICE_SCENE_CHANGE"),
        "clip_trim": value("PRICE_CLIP_RERENDER_TRIM"),
    }


def clips_cost(source_duration_seconds: float | None) -> int:
    """Somente a análise do vídeo-fonte (mantido para compatibilidade)."""
    minutes = math.ceil((source_duration_seconds or 60) / 60)
    return max(value("PRICE_CLIPS_MINIMUM"), minutes * value("PRICE_CLIPS_PER_SOURCE_MINUTE"))


def _aspect_of(width: int | None, height: int | None) -> str | None:
    if not width or not height:
        return None
    r = width / height
    return "9:16" if r < 0.8 else "1:1" if r < 1.25 else "16:9"


def clips_breakdown(*, source_seconds: float | None, clip_count: int, cut_seconds: list[float] | None = None,
                    max_seconds: int = 60, captions: bool = True, aspect: str | None = None,
                    source_width: int | None = None, source_height: int | None = None,
                    custom_captions: bool = False) -> list[dict]:
    """Itens de cobrança do AI Clips. Sem `cut_seconds` estima pelo pior caso (cada corte com `max_seconds`);
    com `cut_seconds` calcula o valor final pelos cortes realmente gerados. Exportação simples é gratuita."""
    items = []
    minutes = math.ceil((source_seconds or 60) / 60)
    analysis = max(value("PRICE_CLIPS_MINIMUM"), minutes * value("PRICE_CLIPS_PER_SOURCE_MINUTE"))
    items.append({"key": "analysis", "item": f"Análise do vídeo-fonte ({minutes} min)", "credits": analysis})
    n = len(cut_seconds) if cut_seconds is not None else clip_count
    if n:
        items.append({"key": "cuts", "item": f"Geração de {n} corte(s)", "credits": n * value("PRICE_CLIPS_PER_CUT")})
        if captions:
            cap_min = math.ceil(sum(cut_seconds) / 60) if cut_seconds is not None else math.ceil(n * max_seconds / 60)
            items.append({"key": "captions", "item": f"Legendas automáticas ({cap_min} min de corte)",
                          "credits": cap_min * value("PRICE_CLIPS_CAPTIONS_PER_MINUTE")})
            if custom_captions:
                items.append({"key": "custom_captions", "item": f"Legendas personalizadas ({n} corte(s))",
                              "credits": n * value("PRICE_CLIPS_CUSTOM_CAPTIONS")})
        src_aspect = _aspect_of(source_width, source_height)
        if aspect and src_aspect and aspect != src_aspect:
            items.append({"key": "resize", "item": f"Redimensionamento para {aspect} ({n} corte(s))",
                          "credits": n * value("PRICE_CLIPS_RESIZE_PER_CUT")})
    items.append({"key": "export", "item": "Exportação simples", "credits": 0})
    return items


def pricing_table() -> dict:
    return {
        "base_pack": {
            "credits": value("CREDIT_BASE_PACK_CREDITS"),
            "price_cents": value("CREDIT_BASE_PACK_PRICE_CENTS"),
            "price_label": brl(value("CREDIT_BASE_PACK_PRICE_CENTS")),
        },
        "story": story_prices(),
        "animation_per_second": value("PRICE_ANIMATION_PER_SECOND"),
        "edits": edit_prices() | {"full": -1},
        "clips": {"per_source_minute": value("PRICE_CLIPS_PER_SOURCE_MINUTE"), "minimum": value("PRICE_CLIPS_MINIMUM"),
                  "per_cut": value("PRICE_CLIPS_PER_CUT"), "captions_per_minute": value("PRICE_CLIPS_CAPTIONS_PER_MINUTE"),
                  "custom_captions_per_cut": value("PRICE_CLIPS_CUSTOM_CAPTIONS"), "resize_per_cut": value("PRICE_CLIPS_RESIZE_PER_CUT"),
                  "export": 0},
        "subtitles": {"per_minute": value("PRICE_SUBTITLES_PER_MINUTE"),
                      "translation_per_minute": value("PRICE_SUBTITLE_TRANSLATION_PER_MINUTE")},
        "youtube": {k.removeprefix("PRICE_YT_").lower(): value(k) for k in (
            "PRICE_YT_SCRIPT", "PRICE_YT_SCRIPT_TOOL", "PRICE_YT_IDEA_ANALYSIS", "PRICE_YT_STYLE_ANALYSIS", "PRICE_YT_VOICE_PER_MINUTE",
            "PRICE_YT_IMAGE_SCENE", "PRICE_YT_RENDER_PER_MINUTE", "PRICE_YT_THUMBNAIL", "PRICE_YT_METADATA")},
        "free_script_generations_per_project": value("FREE_SCRIPT_GENERATIONS_PER_PROJECT"),
    }

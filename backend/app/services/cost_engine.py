"""Cálculo centralizado de créditos a partir do custo real configurado de cada provedor/modelo.

Fórmula: créditos = custo direto / (receita efetiva por crédito × (1 − meta de margem)).
Com meta de 60%: custo / (receita × 0,40). A meta é configurável e não garante lucro.

Nenhum custo de API é presumido: sem custos configurados pelo administrador, o cálculo fica
"pendente" e a cobrança usa a tabela fixa vigente (PRICE_STORY_*), como antes.
"""
import math

from app.services import pricing

MODEL_FIELDS = {
    # campo: (rótulo, unidade)
    "image_cents": ("Imagem por cena", "centavos/imagem"),
    "animation_second_cents": ("Animação por segundo", "centavos/s"),
    "tts_minute_cents": ("Narração por minuto", "centavos/min"),
    "render_minute_cents": ("Renderização por minuto", "centavos/min"),
    "fixed_cents": ("Custo fixo por geração", "centavos"),
}


def model_costs() -> list[dict]:
    out = []
    for m in pricing._overrides().get("MODEL_COSTS") or []:
        m = dict(m)
        m.setdefault("active", True)
        m.setdefault("retry_factor", 1.0)
        m.setdefault("input_mtok_cents", 0)
        m.setdefault("output_mtok_cents", 0)
        out.append(m)
    return out


def llm_cost_cents(usage: dict | None) -> float:
    """Custo de uma chamada ao LLM pelos tokens usados e pela tabela do administrador (modelo ativo com o mesmo
    nome). Sem preço cadastrado para o modelo: 0 (o relatório mostra a operação como pendente)."""
    if not usage or not usage.get("model"):
        return 0.0
    name = str(usage["model"])
    for m in model_costs():
        if m.get("active") and (m.get("input_mtok_cents") or m.get("output_mtok_cents")) and (
                m.get("model") == name or name.startswith(f"{m.get('model')}-")):
            return (float(usage.get("input_tokens") or 0) * float(m.get("input_mtok_cents") or 0)
                    + float(usage.get("output_tokens") or 0) * float(m.get("output_mtok_cents") or 0)) / 1_000_000
    return 0.0


def selected_story_model() -> dict | None:
    sel = pricing._overrides().get("STORY_COST_MODEL")
    for m in model_costs():
        if m["id"] == sel and m["active"]:
            return m
    return None


def revenue_sources() -> list[dict]:
    """Receita efetiva por crédito de cada forma de compra (centavos por crédito)."""
    out = []
    for p in pricing.plans():
        out.append({"label": f"{p['name']} mensal", "cents_per_credit": p["price_cents"] / p["monthly_credits"]})
        if p.get("annual_price_cents"):
            out.append({"label": f"{p['name']} anual", "cents_per_credit": p["annual_price_cents"] / 12 / p["monthly_credits"]})
    for k in pricing.packages():
        out.append({"label": f"Pacote {k['name']}", "cents_per_credit": k["price_cents"] / k["credits"]})
    return [dict(r, cents_per_credit=round(r["cents_per_credit"], 4)) for r in out]


def revenue_per_credit_cents() -> float:
    """Conservador: a MENOR receita efetiva por crédito entre planos (mensal/anual) e pacotes, salvo ajuste manual."""
    override = pricing.value("REVENUE_PER_CREDIT_OVERRIDE_MILLICENTS")
    if override > 0:
        return override / 1000
    src = revenue_sources()
    return min(r["cents_per_credit"] for r in src) if src else 0.0


def margin() -> float:
    return pricing.value("TARGET_MARGIN_PERCENT") / 100


def credits_for_cost(cost_cents: float) -> int:
    rev = revenue_per_credit_cents()
    if cost_cents <= 0 or rev <= 0:
        return 0
    return math.ceil(cost_cents / (rev * (1 - margin())))


def story_cost_cents(model: dict, *, duration_seconds: int, scenes: int, with_audio: bool = True) -> float:
    minutes = duration_seconds / 60
    base = (scenes * model.get("image_cents", 0) + duration_seconds * model.get("animation_second_cents", 0)
            + (minutes * model.get("tts_minute_cents", 0) if with_audio else 0)
            + minutes * model.get("render_minute_cents", 0) + model.get("fixed_cents", 0))
    return base * float(model.get("retry_factor") or 1.0)


def story_estimate(*, duration_seconds: int, scenes: int, include_animation: bool = True) -> dict:
    """Orçamento do AI Video 3D. mode='variable' usa o custo real configurado; 'table' usa a tabela fixa (pendente)."""
    model = selected_story_model()
    table = pricing.story_cost(duration_seconds)
    if model:
        if not include_animation:  # Vídeo 3D: animação cobrada como adicional por segundo das cenas marcadas
            model = {**model, "animation_second_cents": 0}
        cost = story_cost_cents(model, duration_seconds=duration_seconds, scenes=scenes)
        cr = credits_for_cost(cost)
        if cr > 0:
            return {"mode": "variable", "credits": cr, "model": {"id": model["id"], "label": model.get("label") or model["id"]},
                    "estimated_cost_cents": round(cost, 2)}
    return {"mode": "table", "credits": table, "model": None, "estimated_cost_cents": None,
            "pending_reason": "Custos do provedor ainda não configurados: usando a tabela de preços vigente."}


def final_credits(*, mode: str, reserved: int, provider_cost_cents: int) -> int | None:
    """Ajuste após a geração: nunca acima do orçamento aprovado; devolve a diferença se o custo real for menor.
    Sem custo real informado pelo provedor, mantém o valor reservado (None)."""
    if mode != "variable" or provider_cost_cents <= 0:
        return None
    return min(reserved, credits_for_cost(provider_cost_cents))


# ---------------------------------------------------------------- AI Video Factory (orçamento consolidado)

FACTORY_STEPS = {
    "script": "Roteiro com IA",
    "metadata": "Título e descrição",
    "thumbnail": "Thumbnail com IA",
    "narration": "Narração com IA",
    "images": "Imagens das cenas",
    "subtitles": "Legendas",
    "subtitle_translation": "Tradução de legendas",
    "video_3d": "Vídeo 3D",
    "clips": "Cortes (AI Clips)",
}


def factory_quote(steps: list[dict]) -> dict:
    """Soma o consumo de cada etapa escolhida usando a mesma tabela das ferramentas (sem taxa adicional).
    Etapas marcadas como já existentes (`reuse`) não são cobradas novamente."""
    items, total = [], 0
    for st in steps:
        key = st["key"]
        if key not in FACTORY_STEPS:
            raise pricing.PricingError(f"Etapa inválida: {key}")
        minutes = math.ceil(max(0, st.get("minutes") or 0))
        qty = max(0, int(st.get("quantity") or 0))
        if st.get("reuse"):
            items.append({"key": key, "item": FACTORY_STEPS[key], "credits": 0, "note": "Já existe: reaproveitado"})
            continue
        note = None
        if key == "script":
            cr = pricing.value("PRICE_YT_SCRIPT")
        elif key == "metadata":
            cr = pricing.value("PRICE_YT_METADATA")
        elif key == "thumbnail":
            cr = max(1, qty) * pricing.value("PRICE_YT_THUMBNAIL")
        elif key == "narration":
            cr = minutes * pricing.value("PRICE_YT_VOICE_PER_MINUTE")
        elif key == "images":
            cr = qty * pricing.value("PRICE_YT_IMAGE_SCENE")
        elif key == "subtitles":
            cr = minutes * pricing.value("PRICE_SUBTITLES_PER_MINUTE")
        elif key == "subtitle_translation":
            cr = minutes * pricing.value("PRICE_SUBTITLE_TRANSLATION_PER_MINUTE")
        elif key == "video_3d":
            est = story_estimate(duration_seconds=int(st.get("duration_seconds") or 60), scenes=max(1, qty or 6))
            cr, note = est["credits"], est.get("pending_reason")
        else:  # clips
            cr = sum(i["credits"] for i in pricing.clips_breakdown(
                source_seconds=float(st.get("source_seconds") or 60), clip_count=max(1, qty or 3),
                max_seconds=int(st.get("max_seconds") or 60), captions=bool(st.get("captions", True))))
        items.append({"key": key, "item": FACTORY_STEPS[key], "credits": int(cr), **({"note": note} if note else {})})
        total += int(cr)
    return {"items": items, "total": total}

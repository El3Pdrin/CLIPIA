"""LLMProvider: Claude (Anthropic SDK oficial) e Mock."""
import json

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfigured, UserInputError
from app.providers.base import LLMProvider, ProviderResult

_SCENE_SCHEMA = {
    "type": "object",
    "properties": {
        "index": {"type": "integer"},
        "title": {"type": "string"},
        "narration": {"type": "string"},
        "visual_prompt": {"type": "string"},
        "duration_seconds": {"type": "number"},
        "character_names": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["index", "title", "narration", "visual_prompt", "duration_seconds", "character_names"],
    "additionalProperties": False,
}
STORY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "logline": {"type": "string"},
        "scenes": {"type": "array", "items": _SCENE_SCHEMA},
    },
    "required": ["title", "logline", "scenes"],
    "additionalProperties": False,
}
MOMENTS_SCHEMA = {
    "type": "object",
    "properties": {
        "moments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "title": {"type": "string"},
                    "score": {"type": "number"},
                },
                "required": ["start", "end", "title", "score"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["moments"],
    "additionalProperties": False,
}

_STR = {"type": "string"}
_STRS = {"type": "array", "items": {"type": "string"}}
ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "central_subject": _STR,
        "proposal": _STR,
        "target_audience": _STR,
        "title_hook": _STR,
        "narrative_structure": _STR,
        "performance_reasons": _STRS,
        "format": _STR,
        "original_approach": _STR,
        "related_topics": _STRS,
        "new_ideas": {"type": "array", "items": {
            "type": "object",
            "properties": {"title": _STR, "angle": _STR},
            "required": ["title", "angle"],
            "additionalProperties": False,
        }},
    },
    "required": ["central_subject", "proposal", "target_audience", "title_hook", "narrative_structure",
                 "performance_reasons", "format", "original_approach", "related_topics", "new_ideas"],
    "additionalProperties": False,
}

ANALYSIS_SYSTEM = (
    "Você é estrategista de conteúdo para YouTube. Analise o vídeo de referência apenas a partir dos dados públicos "
    "fornecidos (título, descrição, métricas). Não invente fatos sobre o vídeo; quando algo não puder ser inferido, "
    "diga que é uma hipótese. Nunca copie ou reescreva o roteiro original: proponha abordagens e ideias novas e "
    "originais. Não prometa resultados nem use 'viral' como garantia. Responda em português do Brasil."
)

STORY_SYSTEM = (
    "Você é roteirista de vídeos curtos verticais. Escreva roteiros originais, envolventes e visuais. "
    "Cada cena tem narração falada (curta, natural) e um visual_prompt detalhado em inglês para gerar imagem "
    "(enquadramento, luz, estilo, personagens com traços consistentes). A soma de duration_seconds deve ficar "
    "próxima da duração pedida. Use apenas personagens fornecidos ou genéricos; nunca use pessoas reais, marcas "
    "ou propriedades intelectuais de terceiros. Transforme o assunto em uma HISTÓRIA com começo, meio e fim "
    "(apresentação, conflito ou descoberta, desenvolvimento, clímax e desfecho). Cada cena deve avançar a trama "
    "com um acontecimento novo: a narração de uma cena nunca repete a de outra, e cada visual_prompt descreve "
    "uma ação, lugar, enquadramento e momento diferentes. Não copie o pedido do usuário como narração."
)


STYLE_ENUMS = {
    "captions_style": ["classica", "destaque_palavra", "karaoke", "caixa", "minimalista"],
    "captions_position": ["inferior", "centro", "superior"],
    "transition": ["corte_seco", "fade", "zoom", "deslize", "glitch", "whip_pan", "dinamicas"],
    "music_mood": ["epica", "misteriosa", "calma", "energetica", "tensa", "inspiradora", "divertida", "corporativa"],
    "visual_style": ["realista", "cinematografico", "ilustrado", "anime", "3d", "minimalista", "colagem", "pixel_art"],
}
_STR_LIST = {"type": "array", "items": {"type": "string"}}
STYLE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["name", "description", "characteristics", "palette", "heading_font", "body_font", "pace_cuts_per_minute",
                 "pace_label", "transition", "transitions_detail", "captions_style", "captions_position", "composition",
                 "graphic_elements", "textures", "effects", "animations", "camera_movements", "music_mood", "visual_style"],
    "properties": {
        "name": {"type": "string"}, "description": {"type": "string"}, "characteristics": _STR_LIST,
        "palette": _STR_LIST, "heading_font": {"type": "string"}, "body_font": {"type": "string"},
        "pace_cuts_per_minute": {"type": "integer"}, "pace_label": {"type": "string"},
        "transition": {"type": "string", "enum": STYLE_ENUMS["transition"]}, "transitions_detail": _STR_LIST,
        "captions_style": {"type": "string", "enum": STYLE_ENUMS["captions_style"]},
        "captions_position": {"type": "string", "enum": STYLE_ENUMS["captions_position"]},
        "composition": {"type": "string"}, "graphic_elements": _STR_LIST, "textures": _STR_LIST, "effects": _STR_LIST,
        "animations": _STR_LIST, "camera_movements": _STR_LIST,
        "music_mood": {"type": "string", "enum": STYLE_ENUMS["music_mood"]},
        "visual_style": {"type": "string", "enum": STYLE_ENUMS["visual_style"]},
    },
}
STYLE_SYSTEM = (
    "Você é diretor de arte e editor de vídeo. Analise os quadros de uma referência audiovisual e descreva um preset de edição "
    "ORIGINAL inspirado apenas em características genéricas (ritmo, paleta, composição, tipografia aproximada, transições, legendas). "
    "Nunca reproduza nem cite marcas, logotipos, personagens, obras, pessoas reais ou elementos protegidos; não use o nome da fonte "
    "original como nome do estilo. Use fontes do Google Fonts como aproximação. Cores no formato #RRGGBB (4 a 6 cores). "
    "pace_cuts_per_minute entre 4 e 60. Escreva no idioma pedido."
)

_SECTION_KEYS = ["hook", "intro", "context", "development", "retention", "transitions", "conclusion", "cta"]
YT_SCRIPT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "summary", "sections", "scenes", "quality"],
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "sections": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["key", "text"],
            "properties": {"key": {"type": "string", "enum": _SECTION_KEYS}, "text": {"type": "string"}}}},
        "scenes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["title", "narration", "visual_prompt", "duration_seconds", "media_type", "transition", "character_names"],
            "properties": {
                "title": {"type": "string"}, "narration": {"type": "string"}, "visual_prompt": {"type": "string"},
                "duration_seconds": {"type": "number"},
                "media_type": {"type": "string", "enum": ["image", "video", "character", "environment", "graphic", "animated_text"]},
                "transition": {"type": "string", "enum": ["corte_seco", "fade", "zoom", "deslize", "glitch", "whip_pan", "dinamicas"]},
                "character_names": {"type": "array", "items": {"type": "string"}}}}},
        "quality": {"type": "object", "additionalProperties": False, "required": ["checks", "factual_claims"],
                    "properties": {
                        "checks": {"type": "array", "items": {
                            "type": "object", "additionalProperties": False, "required": ["key", "ok", "note"],
                            "properties": {"key": {"type": "string", "enum": ["coherence", "repetition", "continuity", "clarity", "duration", "structure", "template"]},
                                           "ok": {"type": "boolean"}, "note": {"type": "string"}}}},
                        "factual_claims": {"type": "array", "items": {"type": "string"}}}},
    },
}
YT_SCRIPT_SYSTEM = (
    "Você é roteirista profissional de vídeos para YouTube. Escreva roteiros originais, envolventes e fiéis ao molde do canal. "
    "Estrutura obrigatória: gancho inicial, introdução, contextualização, desenvolvimento, momentos de retenção, transições, "
    "conclusão e CTA (seções desativadas no molde podem ficar curtas). Respeite a duração: a soma das cenas deve ficar próxima "
    "da duração pedida (cerca de 2,4 palavras por segundo de narração). Divida em exatamente o número de cenas pedido; cada cena "
    "tem narração, prompt visual detalhado em inglês (estilo visual, iluminação, paleta, personagens recorrentes descritos sempre "
    "da mesma forma para manter consistência), tipo de mídia e transição. Nunca invente fatos, estatísticas, citações ou fontes: "
    "quando uma afirmação factual exigir verificação, liste-a em quality.factual_claims para o criador conferir. "
    "Faça a verificação de qualidade (coerência, repetições, continuidade, clareza, duração, estrutura, consistência com o molde) "
    "de forma honesta. Não copie conteúdo de terceiros."
)
YT_TOOLS = {
    "regenerate": "Reescreva o roteiro inteiro com uma nova abordagem, mantendo tema e molde.",
    "expand": "Expanda o trecho indicado com mais detalhes, sem repetir informações.",
    "summarize": "Resuma o roteiro deixando-o mais direto, mantendo a estrutura.",
    "change_tone": "Reescreva o roteiro no tom indicado.",
    "change_language": "Traduza e adapte o roteiro para o idioma indicado.",
    "change_duration": "Ajuste o roteiro para a nova duração indicada (em segundos), redistribuindo as cenas.",
    "improve_intro": "Melhore o gancho e a introdução para aumentar a retenção nos primeiros segundos.",
    "new_hooks": "Crie um novo gancho inicial mais forte (substitua a seção hook e a primeira cena).",
    "create_cta": "Crie um novo CTA alinhado ao canal (substitua a seção cta e a última cena).",
    "check_repetitions": "Remova repetições de ideias e palavras ao longo do roteiro.",
    "grammar": "Revise gramática, ortografia e pontuação sem mudar o sentido.",
    "adapt_audience": "Adapte linguagem e exemplos para o público indicado.",
}
YT_META_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["titles", "description_intro", "description_summary", "key_points", "cta", "hashtags", "tags"],
    "properties": {
        "titles": {"type": "array", "items": {"type": "string"}},
        "description_intro": {"type": "string"}, "description_summary": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}}, "cta": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}}, "tags": {"type": "array", "items": {"type": "string"}},
    },
}
YT_META_SYSTEM = (
    "Você é especialista em SEO para YouTube. Gere 5 títulos (até 100 caracteres, claros, relevantes, com curiosidade e a "
    "palavra-chave principal), uma descrição (introdução, resumo, pontos principais e CTA), até 5 hashtags e até 15 tags. "
    "Use apenas informações presentes no roteiro; não prometa resultados, posicionamento ou alcance."
)


def _brief_text(brief: dict) -> str:
    keys = [("niche", "Nicho"), ("subniche", "Subnicho"), ("audience", "Público-alvo"), ("tone", "Tom"),
            ("narrative_style", "Estilo narrativo"), ("visual_style", "Estilo visual"), ("format", "Formato"),
            ("editing_style_label", "Estilo de edição"), ("cta", "CTA do canal"), ("notes", "Observações do molde"),
            ("extra", "Parâmetros adicionais")]
    lines = [f"{label}: {brief[k]}" for k, label in keys if brief.get(k)]
    steps = [f"- {s['key']}: {'ativa' if s.get('enabled', True) else 'desativada'}" + (f" — {s['instructions']}" if s.get("instructions") else "")
             for s in brief.get("script_structure", [])]
    if steps:
        lines.append("Estrutura do molde:\n" + "\n".join(steps))
    chars = [f"- {c['name']}: {c.get('visual_traits') or c.get('description') or ''}" for c in brief.get("characters", [])]
    if chars:
        lines.append("Personagens recorrentes:\n" + "\n".join(chars))
    return "\n".join(lines)


class AnthropicLLM(LLMProvider):
    name = "anthropic"

    def configured(self) -> bool:
        return bool(get_settings().ANTHROPIC_API_KEY)

    def _client(self):
        if not self.configured():
            raise ProviderNotConfigured("LLM (Claude) aguardando configuração: defina ANTHROPIC_API_KEY")
        import anthropic

        return anthropic.Anthropic(api_key=get_settings().ANTHROPIC_API_KEY, max_retries=2, timeout=300)

    def _json_call(self, system: str, user: str | list, schema: dict, max_tokens: int = 16000) -> tuple[dict, dict]:
        import anthropic

        s = get_settings()
        try:
            resp = self._client().beta.messages.create(
                model=s.ANTHROPIC_MODEL,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],  # str ou blocos (texto + imagens)
                output_config={"effort": s.ANTHROPIC_EFFORT, "format": {"type": "json_schema", "schema": schema}},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.RateLimitError as e:
            raise ProviderError(f"Claude: limite de requisições ({e.status_code})", provider=self.name) from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Claude: erro HTTP {e.status_code}", provider=self.name) from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("Claude: falha de conexão", provider=self.name) from e
        usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens, "model": resp.model}
        if resp.stop_reason == "refusal":
            raise UserInputError("O pedido foi recusado pela política de conteúdo. Ajuste o prompt.", code="llm_refusal")
        if resp.stop_reason == "max_tokens":
            raise ProviderError("Claude: resposta truncada (max_tokens)", provider=self.name)
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if not text:
            raise ProviderError("Claude: resposta sem conteúdo", provider=self.name)
        try:
            return json.loads(text), usage
        except json.JSONDecodeError as e:
            raise ProviderError("Claude: JSON inválido", provider=self.name) from e

    def generate_story_script(self, *, prompt, duration_seconds, style, language, characters):
        chars = "\n".join(f"- {c['name']}: {c.get('description','')} | visual: {c.get('visual_traits','')}" for c in characters) or "(nenhum)"
        n_scenes = max(3, min(30, round(duration_seconds / 6)))
        user = (
            f"Idioma da narração: {language}\nEstilo visual: {style}\nDuração total: {duration_seconds}s\n"
            f"Número aproximado de cenas: {n_scenes}\nPersonagens disponíveis:\n{chars}\n\nIdeia do usuário:\n{prompt}"
        )
        data, usage = self._json_call(STORY_SYSTEM, user, STORY_SCHEMA)
        return ProviderResult(provider=self.name, is_mock=False, data={"script": data, "usage": usage})

    def detect_moments(self, *, transcript, clip_count, min_seconds, max_seconds, language):
        lines = "\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in transcript)[:400_000]
        system = (
            "Você é editor de vídeos curtos. Escolha os trechos com maior potencial viral (gancho forte, "
            "ideia completa, emoção). Use somente tempos que existem na transcrição."
        )
        user = (
            f"Escolha até {clip_count} trechos entre {min_seconds}s e {max_seconds}s. Idioma: {language}. "
            f"score de 0 a 100. Títulos curtos.\nTranscrição:\n{lines}"
        )
        data, usage = self._json_call(system, user, MOMENTS_SCHEMA, max_tokens=8000)
        return ProviderResult(provider=self.name, is_mock=False, data={"moments": data["moments"], "usage": usage})

    def analyze_youtube_reference(self, *, reference, niche, language):
        r = reference
        fields = [
            ("Nicho do criador", niche or "não informado"), ("Idioma de saída", language),
            ("Título", r.get("title", "")), ("Canal", r.get("channel_title", "")),
            ("Publicado em", r.get("published_at", "")), ("Duração (s)", r.get("duration_seconds")),
            ("Visualizações", r.get("views")), ("Curtidas", r.get("likes")), ("Comentários", r.get("comments")),
            ("Inscritos do canal", r.get("channel_subscribers")),
        ]
        user = "\n".join(f"{k}: {v if v is not None else 'indisponível'}" for k, v in fields)
        user += f"\nDescrição:\n{(r.get('description') or '')[:3000]}\n\nProponha de 3 a 5 novas ideias originais."
        data, usage = self._json_call(ANALYSIS_SYSTEM, user, ANALYSIS_SCHEMA, max_tokens=6000)
        return ProviderResult(provider=self.name, is_mock=False, data={"analysis": data, "usage": usage})

    def analyze_style_reference(self, *, frames, extracted_palette, notes, language):
        import base64

        blocks: list = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(f).decode()}}
                        for f in frames[:6]]
        blocks.append({"type": "text", "text": (
            f"Idioma: {language}\n"
            f"Cores predominantes medidas nos quadros: {', '.join(extracted_palette) or 'indisponível'}\n"
            f"Observações do criador: {(notes or 'nenhuma')[:1000]}\n"
            "Crie o preset original."
        )})
        data, usage = self._json_call(STYLE_SYSTEM, blocks, STYLE_SCHEMA, max_tokens=6000)
        return ProviderResult(provider=self.name, is_mock=False, data={"style": data, "usage": usage})
    def generate_youtube_script(self, *, theme, brief, scene_count, language):
        user = (f"Tema: {theme}\nIdioma: {language}\nDuração desejada: {brief.get('duration_seconds')}s\n"
                f"Número de cenas: {scene_count}\n{_brief_text(brief)}")
        data, usage = self._json_call(YT_SCRIPT_SYSTEM, user, YT_SCRIPT_SCHEMA)
        return ProviderResult(provider=self.name, is_mock=False, data={"script": data, "usage": usage})

    def revise_youtube_script(self, *, script, action, instruction, brief, language):
        user = (f"Ferramenta: {YT_TOOLS[action]}\nInstrução do criador: {instruction or 'nenhuma'}\nIdioma: {language}\n"
                f"Duração desejada: {brief.get('duration_seconds')}s\n{_brief_text(brief)}\n\nRoteiro atual (JSON):\n"
                f"{json.dumps(script, ensure_ascii=False)[:60000]}")
        data, usage = self._json_call(YT_SCRIPT_SYSTEM, user, YT_SCRIPT_SCHEMA)
        return ProviderResult(provider=self.name, is_mock=False, data={"script": data, "usage": usage})

    def generate_youtube_metadata(self, *, script, brief, language):
        user = (f"Idioma: {language}\n{_brief_text(brief)}\n\nTítulo provisório: {script.get('title')}\n"
                f"Resumo: {script.get('summary')}\nNarração:\n" + "\n".join(s.get("narration", "") for s in script.get("scenes", []))[:30000])
        data, usage = self._json_call(YT_META_SYSTEM, user, YT_META_SCHEMA, max_tokens=4000)
        return ProviderResult(provider=self.name, is_mock=False, data={"metadata": data, "usage": usage})


class MockLLM(LLMProvider):
    """Mock determinístico. Conteúdo marcado com [MOCK]."""

    name = "mock-llm"
    is_mock = True

    # Arco narrativo usado no modo demonstração: cada cena é um momento diferente da história.
    _BEATS = [
        ("O começo", "Tudo começa em um dia comum para {hero}, até que {topic} aparece pela primeira vez.",
         "wide establishing shot, {hero} in their everyday place, calm morning light, first hint of {topic}"),
        ("A descoberta", "Curioso, {hero} se aproxima e descobre que {topic} esconde algo surpreendente.",
         "medium shot, {hero} leaning closer with wide curious eyes, mysterious glow revealing {topic}"),
        ("O desafio", "Mas nada é tão simples: um problema inesperado coloca tudo em risco.",
         "dramatic low angle, dark clouds and tension, {hero} facing an obstacle related to {topic}"),
        ("A jornada", "{hero} decide seguir em frente e parte em busca de uma solução.",
         "dynamic tracking shot, {hero} walking through a changing landscape, determined expression"),
        ("Um aliado", "No caminho, {hero} encontra ajuda e aprende algo importante sobre {topic}.",
         "two-shot, {hero} and a friendly companion sharing a moment, warm golden light"),
        ("A queda", "Quando parecia perto, tudo dá errado e {hero} quase desiste.",
         "close-up, {hero} looking down, rain and cold blue tones, quiet sadness"),
        ("A virada", "Então {hero} lembra do que aprendeu e tem uma ideia brilhante.",
         "extreme close-up of {hero}'s eyes lighting up, sparks of light, hopeful atmosphere"),
        ("O clímax", "Com coragem, {hero} enfrenta o desafio de frente no momento decisivo.",
         "epic wide shot, {hero} in heroic pose at the peak of the action, intense backlight, {topic}"),
        ("A vitória", "O plano funciona, e todos comemoram a conquista de {hero}.",
         "joyful medium shot, celebration, confetti and bright colors around {hero}"),
        ("O desfecho", "No fim, {hero} percebe que {topic} mudou sua vida para sempre.",
         "calm sunset wide shot, {hero} looking at the horizon, peaceful ending"),
    ]

    def generate_story_script(self, *, prompt, duration_seconds, style, language, characters):
        n = max(3, min(10, round(duration_seconds / 10)))
        per = round(duration_seconds / n, 1)
        names = [c["name"] for c in characters][:2]
        idea = prompt.strip().split("\n")[0][:80].rstrip(" .!?")
        topic = idea[:1].lower() + idea[1:] if idea else "uma aventura"
        hero = names[0] if names else "nosso herói"
        # escolhe n momentos do arco preservando a ordem (sempre começo e desfecho)
        picks = [round(k * (len(self._BEATS) - 1) / (n - 1)) for k in range(n)]
        scenes = []
        for i, b in enumerate(picks):
            title, narration, visual = self._BEATS[b]
            fmt = {"hero": hero, "topic": topic}
            scenes.append({
                "index": i,
                "title": title,
                "narration": narration.format(**fmt),
                "visual_prompt": f"{style} style, " + visual.format(**fmt),
                "duration_seconds": per,
                "character_names": names,
            })
        script = {"title": f"[MOCK] {idea[:60]}", "logline": f"[MOCK] Roteiro de demonstração: a história de {hero} e {topic}.",
                  "scenes": scenes}
        return ProviderResult(provider=self.name, is_mock=True, data={"script": script})

    def detect_moments(self, *, transcript, clip_count, min_seconds, max_seconds, language):
        total = transcript[-1]["end"] if transcript else 60
        length = max(min_seconds, min(max_seconds, total / max(clip_count, 1)))
        moments, t, i = [], 0.0, 0
        while t + min_seconds <= total and i < clip_count:
            end = min(total, t + length)
            moments.append({"start": round(t, 2), "end": round(end, 2), "title": f"[MOCK] Momento {i + 1}", "score": 90 - i * 5})
            t, i = end, i + 1
        if not moments:
            moments = [{"start": 0.0, "end": round(total, 2), "title": "[MOCK] Momento 1", "score": 80}]
        return ProviderResult(provider=self.name, is_mock=True, data={"moments": moments})

    def analyze_youtube_reference(self, *, reference, niche, language):
        t = (reference.get("title") or "vídeo")[:80]
        a = {
            "central_subject": f"[MOCK] Assunto central de: {t}",
            "proposal": "[MOCK] Proposta de demonstração.",
            "target_audience": "[MOCK] Público de demonstração.",
            "title_hook": "[MOCK] Gancho de demonstração.",
            "narrative_structure": "[MOCK] Estrutura de demonstração.",
            "performance_reasons": ["[MOCK] Hipótese 1", "[MOCK] Hipótese 2"],
            "format": "[MOCK] Formato de demonstração.",
            "original_approach": "[MOCK] Abordagem original de demonstração.",
            "related_topics": ["[MOCK] Tema relacionado"],
            "new_ideas": [{"title": f"[MOCK] Nova ideia sobre {t}", "angle": "[MOCK] Ângulo"}],
        }
        return ProviderResult(provider=self.name, is_mock=True, data={"analysis": a})


    def analyze_style_reference(self, *, frames, extracted_palette, notes, language):
        pal = (extracted_palette or ["#101010", "#7628D9", "#FFFFFF"])[:5]
        st = {
            "name": "[MOCK] Estilo personalizado", "description": "[MOCK] Preset de demonstração gerado sem IA real.",
            "characteristics": ["[MOCK] Paleta extraída dos quadros enviados"], "palette": pal,
            "heading_font": "Inter", "body_font": "Inter", "pace_cuts_per_minute": 20, "pace_label": "[MOCK] Moderado",
            "transition": "fade", "transitions_detail": ["[MOCK] Fade"], "captions_style": "destaque_palavra",
            "captions_position": "inferior", "composition": "[MOCK] Composição centralizada", "graphic_elements": [],
            "textures": [], "effects": [], "animations": [], "camera_movements": [], "music_mood": "calma",
            "visual_style": "cinematografico",
        }
        return ProviderResult(provider=self.name, is_mock=True, data={"style": st})


    def _mock_yt_script(self, theme, brief, scene_count, tag=""):
        dur = int(brief.get("duration_seconds") or 60)
        per = round(max(2.0, dur / max(1, scene_count)), 1)
        t = theme.strip()[:80]
        keys = ["hook", "intro", "context", "development", "retention", "transitions", "conclusion", "cta"]
        trans = ["corte_seco", "fade", "zoom", "deslize"]
        return {
            "title": f"[MOCK]{tag} {t}", "summary": f"[MOCK] Roteiro de demonstração sobre {t}.",
            "sections": [{"key": k, "text": f"[MOCK] Seção {k} sobre {t}."} for k in keys],
            "scenes": [{"title": f"[MOCK] Cena {i + 1}", "narration": f"[MOCK]{tag} Narração da cena {i + 1} sobre {t}.",
                        "visual_prompt": f"[MOCK] cinematic shot {i + 1} about {t}", "duration_seconds": per,
                        "media_type": "image", "transition": trans[i % 4], "character_names": []} for i in range(scene_count)],
            "quality": {"checks": [{"key": k, "ok": True, "note": "[MOCK] Verificação de demonstração."}
                                   for k in ["coherence", "repetition", "continuity", "clarity", "duration", "structure", "template"]],
                        "factual_claims": []},
        }

    def generate_youtube_script(self, *, theme, brief, scene_count, language):
        return ProviderResult(provider=self.name, is_mock=True, data={"script": self._mock_yt_script(theme, brief, scene_count)})

    def revise_youtube_script(self, *, script, action, instruction, brief, language):
        n = len(script.get("scenes", [])) or 3
        base = self._mock_yt_script(script.get("title", "").replace("[MOCK]", "").strip() or "tema", brief, n, tag=f" ({action})")
        return ProviderResult(provider=self.name, is_mock=True, data={"script": base})

    def generate_youtube_metadata(self, *, script, brief, language):
        t = (script.get("title") or "vídeo").replace("[MOCK]", "").strip()[:60]
        m = {"titles": [f"[MOCK] {t} — opção {i}" for i in range(1, 6)], "description_intro": f"[MOCK] Neste vídeo: {t}.",
             "description_summary": "[MOCK] Resumo de demonstração.", "key_points": ["[MOCK] Ponto 1", "[MOCK] Ponto 2"],
             "cta": "[MOCK] Inscreva-se no canal.", "hashtags": ["#mock"], "tags": ["mock", t.lower()]}
        return ProviderResult(provider=self.name, is_mock=True, data={"metadata": m})

"""Interfaces dos adaptadores de provedores.

Regras: mocks são claramente identificados (is_mock=True / marca "MOCK"), não
fingem vídeo real e não cobram dinheiro real. Implementações reais só usam APIs
documentadas oficialmente; quando não há implementação/chave, o provedor fica
"aguardando configuração" (ProviderNotConfigured) e nada é cobrado.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ProviderResult:
    provider: str
    is_mock: bool
    data: dict = field(default_factory=dict)
    cost_cents: int = 0


class Provider(ABC):
    name: str = "base"
    is_mock: bool = False

    def configured(self) -> bool:
        return True


class LLMProvider(Provider):
    @abstractmethod
    def generate_story_script(self, *, prompt: str, duration_seconds: int, style: str, language: str, characters: list[dict]) -> ProviderResult:
        """data = {"script": dict} (validado depois por Pydantic)."""

    @abstractmethod
    def detect_moments(self, *, transcript: list[dict], clip_count: int, min_seconds: int, max_seconds: int, language: str) -> ProviderResult:
        """data = {"moments": [{start,end,title,score}]}"""

    @abstractmethod
    def analyze_youtube_reference(self, *, reference: dict, niche: str, language: str) -> ProviderResult:
        """data = {"analysis": dict} (Estúdio YouTube: análise de vídeo de referência, sem copiar conteúdo)."""

    @abstractmethod
    def analyze_style_reference(self, *, frames: list[bytes], extracted_palette: list[str], notes: str, language: str) -> ProviderResult:
        """data = {"style": dict}: preset original de edição inferido de quadros JPEG de uma referência."""

    @abstractmethod
    def generate_youtube_script(self, *, theme: str, brief: dict, scene_count: int, language: str) -> ProviderResult:
        """data = {"script": dict} no formato YT_SCRIPT_SCHEMA (roteiro estruturado + cenas + verificação de qualidade)."""

    @abstractmethod
    def revise_youtube_script(self, *, script: dict, action: str, instruction: str, brief: dict, language: str) -> ProviderResult:
        """data = {"script": dict}: aplica uma ferramenta (expandir, resumir, alterar tom...) mantendo o formato."""

    @abstractmethod
    def generate_youtube_metadata(self, *, script: dict, brief: dict, language: str) -> ProviderResult:
        """data = {"metadata": dict}: títulos, descrição, hashtags e tags."""


class TranscriptionProvider(Provider):
    @abstractmethod
    def transcribe(self, *, media_path: str, duration_seconds: float, language: str) -> ProviderResult:
        """data = {"segments": [{start,end,text}]}"""


class ImageProvider(Provider):
    @abstractmethod
    def generate_image(self, *, prompt: str, aspect: str, out_path: str, label: str,
                       references: list[tuple[str, str]] | None = None) -> ProviderResult:
        """Escreve PNG em out_path. references = [(nome do personagem, caminho local da imagem de referência)]."""


class AnimationProvider(Provider):
    @abstractmethod
    def animate(self, *, image_path: str, duration_seconds: float, aspect: str, out_path: str, prompt: str | None = None,
                seed: int | None = None, on_task=None) -> ProviderResult:
        """Escreve MP4 em out_path. prompt = movimento da cena; on_task(id) recebe o id da tarefa assíncrona do provedor
        antes da espera (permite retomar após queda). Mock: data={"strategy": "kenburns"} e o render faz zoom simples."""

    def resume(self, *, task_id: str, duration_seconds: float, out_path: str) -> ProviderResult:
        """Retoma uma tarefa já criada (provedores assíncronos)."""
        raise NotImplementedError


class TTSProvider(Provider):
    @abstractmethod
    def synthesize(self, *, text: str, voice: str | None, language: str, out_path: str, duration_hint: float) -> ProviderResult:
        """Escreve áudio em out_path ou data={"silent": True} no mock."""

    def supports_language(self, language: str | None) -> bool:
        return True

    def voices(self, language: str | None) -> list[dict]:
        """Catálogo [{id, name, gender}] do idioma; vazio = provedor sem catálogo (voz descrita em texto livre)."""
        return []


class StorageProvider(Provider):
    @abstractmethod
    def put_file(self, local_path: str, key: str, content_type: str) -> None: ...

    @abstractmethod
    def get_file(self, key: str, local_path: str) -> None: ...

    @abstractmethod
    def signed_url(self, key: str, expires: int) -> str: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...


class PaymentProvider(Provider):
    needs_customer: bool = False  # gateway exige cliente cadastrado (CPF/CNPJ) antes de cobrar
    is_test: bool = False  # ambiente de testes do gateway (ex.: Asaas Sandbox): nunca é receita real

    @abstractmethod
    def create_checkout(self, *, payment, package: dict, payer_email: str) -> dict:
        """Retorna {provider_payment_id?, preference_id?, checkout_url?, pix_qr_code?, pix_qr_code_base64?}."""

    @abstractmethod
    def get_payment(self, provider_payment_id: str) -> dict:
        """Retorna {id, status, external_reference, transaction_amount}."""

    @abstractmethod
    def verify_webhook(self, *, headers: dict, query: dict) -> bool: ...

    # Assinaturas (cobrança recorrente mensal ou anual)
    def create_subscription(self, *, subscription, plan: dict, payer_email: str, amount_cents: int | None = None,
                            frequency_months: int = 1) -> dict:
        """Retorna {provider_subscription_id, checkout_url?, provider_status}."""
        raise NotImplementedError

    def update_subscription_amount(self, provider_subscription_id: str, amount_cents: int, reason: str) -> None:
        """Altera o valor das próximas cobranças (troca de plano vale a partir da próxima cobrança)."""
        raise NotImplementedError

    def get_subscription(self, provider_subscription_id: str) -> dict:
        """Retorna {id, status, external_reference, next_payment_date?}."""
        raise NotImplementedError

    def cancel_subscription(self, provider_subscription_id: str) -> None:
        raise NotImplementedError

    # Devolução de valores (somente onde o gateway documenta a operação; sem suporte = revisão manual)
    def refund_payment(self, provider_payment_id: str, description: str) -> dict:
        """Estorno TOTAL de uma cobrança paga. Retorna {id, provider_status}. O resultado final chega pelo webhook."""
        raise NotImplementedError

    def delete_payment(self, provider_payment_id: str) -> bool:
        """Remove uma cobrança AINDA NÃO PAGA (não é estorno). Retorna True se o gateway confirmou a remoção."""
        raise NotImplementedError

    def get_subscription_charge(self, charge_id: str) -> dict:
        """Retorna {id, subscription_id, status (approved|pending|rejected|refunded), transaction_amount}."""
        raise NotImplementedError

    # Recuperação e reconciliação (gateways que permitem busca pela referência do CLIPIA).
    # Padrão None/[]: o gateway não oferece busca e nada muda no fluxo.
    def find_payment_by_reference(self, reference: str) -> dict | None:
        """Cobrança já criada com externalReference=reference (mesmo formato de create_checkout) ou None."""
        return None

    def find_subscription_by_reference(self, reference: str, created_since=None) -> dict | None:
        """Assinatura ativa com externalReference=reference criada a partir de created_since
        ({provider_subscription_id, amount, cycle, ...}), {"ambiguous": True, "ids": [...]} ou None."""
        return None

    def list_subscription_charges(self, provider_subscription_id: str) -> list[dict]:
        """Cobranças da assinatura no formato de get_subscription_charge."""
        return []

    # Complementos buscados DEPOIS da criação (o id externo já está gravado): falha não desfaz nada.
    def checkout_extras(self, provider_payment_id: str, billing_type: str | None) -> dict:
        """{pix_qr_code, pix_qr_code_base64} quando o gateway entrega o QR Code em consulta separada."""
        return {}

    def subscription_invoice(self, provider_subscription_id: str) -> str | None:
        """Link de pagamento da primeira cobrança da assinatura, quando consultado em separado."""
        return None

    def list_active_subscriptions_by_reference(self, reference: str) -> list[dict]:
        """[{id, date_created, amount, cycle}] das assinaturas ativas com esta referência (varredura de órfãs)."""
        return []

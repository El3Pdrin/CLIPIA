"""Erros de domínio. TechnicalError => falha técnica comprovada (reembolsável)."""


class DomainError(Exception):
    status_code = 400
    code = "domain_error"

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class NotFound(DomainError):
    status_code = 404
    code = "not_found"


class Forbidden(DomainError):
    status_code = 403
    code = "forbidden"


class Conflict(DomainError):
    status_code = 409
    code = "conflict"


class InsufficientCredits(DomainError):
    status_code = 402
    code = "insufficient_credits"

    def __init__(self, message: str, code: str | None = None, *, required: int | None = None, balance: int | None = None):
        super().__init__(message, code)
        self.extra = {k: v for k, v in (("required", required), ("balance", balance)) if v is not None}


class ProviderNotConfigured(DomainError):
    status_code = 503
    code = "provider_not_configured"


class UserInputError(DomainError):
    """Falha causada pela entrada do usuário (não reembolsável)."""

    status_code = 422
    code = "user_input_error"


class TechnicalError(Exception):
    """Falha técnica (provedor, render, storage, entrega). Gera reembolso automático."""

    code = "technical_error"

    def __init__(self, message: str, code: str | None = None, provider: str | None = None, stage: str | None = None):
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.stage = stage
        if code:
            self.code = code


class ProviderError(TechnicalError):
    code = "provider_error"


class RenderError(TechnicalError):
    code = "render_error"


class StorageError(TechnicalError):
    code = "storage_error"

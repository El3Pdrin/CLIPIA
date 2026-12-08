"""StorageProvider: local (dev) e Cloudflare R2 (API compatível com S3, URLs assinadas)."""
import os
import shutil
import time
from pathlib import Path
from urllib.parse import urlencode

from app.core.config import get_settings
from app.core.errors import ProviderNotConfigured, StorageError
from app.core.security import sign
from app.providers.base import StorageProvider


def _safe_key(key: str) -> str:
    if ".." in key or key.startswith(("/", "\\")):
        raise StorageError("Chave de storage inválida")
    return key


class LocalStorage(StorageProvider):
    name = "local"

    def __init__(self):
        self.root = Path(get_settings().STORAGE_LOCAL_DIR).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path:
        p = (self.root / _safe_key(key)).resolve()
        if self.root not in p.parents:
            raise StorageError("Chave de storage inválida")
        return p

    def put_file(self, local_path, key, content_type):
        dest = self.path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copyfile(local_path, dest)
        except OSError as e:
            raise StorageError(f"Falha ao gravar arquivo: {e}") from e

    def get_file(self, key, local_path):
        try:
            shutil.copyfile(self.path(key), local_path)
        except OSError as e:
            raise StorageError(f"Falha ao ler arquivo: {e}") from e

    def signed_url(self, key, expires):
        exp = int(time.time()) + expires
        sig = sign(f"{key}:{exp}")
        base = get_settings().API_PUBLIC_URL.rstrip("/")
        return f"{base}/api/v1/files/local?{urlencode({'key': key, 'exp': exp, 'sig': sig})}"

    def delete(self, key):
        try:
            os.remove(self.path(key))
        except FileNotFoundError:
            pass


class R2Storage(StorageProvider):
    """Cloudflare R2 via endpoint S3: https://<ACCOUNT_ID>.r2.cloudflarestorage.com"""

    name = "r2"

    def configured(self) -> bool:
        s = get_settings()
        return all([s.R2_ACCOUNT_ID, s.R2_ACCESS_KEY_ID, s.R2_SECRET_ACCESS_KEY, s.R2_BUCKET])

    def _client(self):
        if not self.configured():
            raise ProviderNotConfigured("Storage R2 aguardando configuração")
        import boto3
        from botocore.config import Config

        s = get_settings()
        return boto3.client(
            "s3",
            endpoint_url=f"https://{s.R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
            aws_access_key_id=s.R2_ACCESS_KEY_ID,
            aws_secret_access_key=s.R2_SECRET_ACCESS_KEY,
            region_name="auto",
            config=Config(signature_version="s3v4"),
        )

    def put_file(self, local_path, key, content_type):
        try:
            self._client().upload_file(local_path, get_settings().R2_BUCKET, _safe_key(key), ExtraArgs={"ContentType": content_type})
        except ProviderNotConfigured:
            raise
        except Exception as e:
            raise StorageError(f"R2 upload falhou: {e}") from e

    def get_file(self, key, local_path):
        try:
            self._client().download_file(get_settings().R2_BUCKET, _safe_key(key), local_path)
        except ProviderNotConfigured:
            raise
        except Exception as e:
            raise StorageError(f"R2 download falhou: {e}") from e

    def signed_url(self, key, expires):
        return self._client().generate_presigned_url(
            "get_object", Params={"Bucket": get_settings().R2_BUCKET, "Key": _safe_key(key)}, ExpiresIn=expires
        )

    def delete(self, key):
        try:
            self._client().delete_object(Bucket=get_settings().R2_BUCKET, Key=_safe_key(key))
        except Exception as e:  # pragma: no cover
            raise StorageError(f"R2 delete falhou: {e}") from e

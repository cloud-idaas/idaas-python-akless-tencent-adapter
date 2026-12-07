"""IDaaS PAM Tencent Cloud COS credentials provider.

Wraps :class:`IDaaSPamTencentCloudCredentialsProvider` to supply credentials
compatible with the ``cos-python-sdk-v5`` COS SDK, with automatic refresh.
"""

import logging
from datetime import datetime, timezone
from sys import _getframe
from typing import Optional

from qcloud_cos import CosConfig, CosS3Client
from qcloud_cos.cos_auth import CosS3Auth

from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
    _PamCredential,
)
from cloud_idaas.core.exceptions import CredentialException


def _keep_signer_log(record: logging.LogRecord) -> bool:
    return record.levelno > logging.DEBUG


class _CosCredentialInstanceAdapter:
    """Adapt :class:`IDaaSPamTencentCloudCredentialsProvider` to the
    ``CredentialInstance`` interface expected by ``CosConfig``.

    CosS3Auth reads the ID and key separately. Bind the chosen credential to
    that signer so the same snapshot can also supply the request token.
    """

    def __init__(self, credentials_provider: IDaaSPamTencentCloudCredentialsProvider) -> None:
        self._credentials_provider = credentials_provider

    @property
    def secret_id(self) -> str:
        snapshot = self._credentials_provider.get_credentials()
        signer = _getframe(1).f_locals.get("self")
        if isinstance(signer, CosS3Auth):
            signer._idaas_credential_snapshot = snapshot
        return snapshot.secretId

    @property
    def secret_key(self) -> str:
        signer = _getframe(1).f_locals.get("self")
        snapshot = getattr(signer, "_idaas_credential_snapshot", None)
        if snapshot is None:
            snapshot = self._credentials_provider.get_credentials()
        return snapshot.secretKey

    @property
    def token(self) -> Optional[str]:
        return self.get_token()

    def get_token(self, signer=None) -> Optional[str]:
        snapshot = getattr(signer, "_idaas_credential_snapshot", None)
        if snapshot is None:
            snapshot = self._credentials_provider.get_credentials()
        if isinstance(snapshot, _PamCredential) and datetime.now(timezone.utc) >= snapshot.pam_expires_at:
            raise CredentialException(error_message="COS signing credential has expired")
        return snapshot.token


class _RefreshableCosConfig(CosConfig):
    """Supply the token corresponding to the signer used by the COS request.

    CosConfig has no request hook carrying the signer. Read the signer from
    the SDK's send_request frame to support existing CosS3Client(config)
    callers. A read outside send_request, such as the CreateSession preflight,
    uses the current provider credential.
    """

    @property  # type: ignore[override]
    def _token(self):
        inst = getattr(self, "_credential_inst", None)
        if inst is not None:
            caller = _getframe(1)
            # Match the running SDK method even when instrumentation wraps it
            # before this adapter is imported.
            if caller.f_code.co_name == "send_request":
                arguments = caller.f_locals
                client = arguments.get("self")
                request_options = arguments.get("kwargs")
                if isinstance(client, CosS3Client) and client._conf is self and isinstance(request_options, dict):
                    signer = request_options.get("auth")
                    if isinstance(signer, CosS3Auth):
                        return inst.get_token(signer)
            return inst.token
        # Fall back to the value stored by the parent __init__
        return self.__dict__.get("_token_value")

    @_token.setter
    def _token(self, value):
        # Parent __init__ assigns ``self._token = to_unicode(Token)``;
        # stash it so we can fall back when no CredentialInstance is set.
        self.__dict__["_token_value"] = value


class IDaaSPamTencentCloudCOSCredentialsProvider:
    """Credentials provider adapter for the Tencent Cloud COS Python SDK.

    Wraps :class:`IDaaSPamTencentCloudCredentialsProvider` and produces a
    ``CosConfig`` that resolves credentials when signing requests. The underlying
    cache refreshes on access; reuse the same ``CosS3Client`` while the provider is open.

    Args:
        credentials_provider: The underlying provider that talks to the PAM API.
    """

    def __init__(self, credentials_provider: IDaaSPamTencentCloudCredentialsProvider) -> None:
        self._credentials_provider = credentials_provider

    def get_cos_config(self, region: str, **kwargs) -> CosConfig:
        """Build a ``CosConfig`` for constructing a ``CosS3Client``.

        The COS client reads the current credentials for request signing.
        Building this config filters DEBUG records from the COS signer logger
        in this process.

        Args:
            region: Tencent Cloud region, e.g. ``"ap-guangzhou"``.
            **kwargs: Extra keyword arguments forwarded to ``CosConfig``.
        """
        config = _RefreshableCosConfig(
            Region=region,
            CredentialInstance=_CosCredentialInstanceAdapter(self._credentials_provider),
            **kwargs,
        )
        # COS logs signing material at DEBUG and offers no per-client log hook.
        logging.getLogger(CosS3Auth.__module__).addFilter(_keep_signer_log)
        return config

    def close(self) -> None:
        """Close the underlying credentials provider and release resources."""
        self._credentials_provider.close()

    def __enter__(self):
        """Use this wrapper as a context manager for its underlying provider."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

"""IDaaS PAM Tencent Cloud COS credentials provider.

Wraps :class:`IDaaSPamTencentCloudCredentialsProvider` to supply credentials
compatible with the ``cos-python-sdk-v5`` COS SDK, with automatic refresh.
"""

from qcloud_cos import CosConfig

from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
)

class _CosCredentialInstanceAdapter:
    """Adapt :class:`IDaaSPamTencentCloudCredentialsProvider` to the
    ``CredentialInstance`` interface expected by ``CosConfig``.

    ``CosConfig`` checks ``hasattr(inst, "secret_id")`` etc., and
    ``CosS3Auth`` reads the attributes **per-request**, so exposing them
    as properties that call ``get_credentials()`` gives us automatic
    credential refresh for free (the underlying provider caches & refreshes).
    """

    def __init__(self, credentials_provider: IDaaSPamTencentCloudCredentialsProvider) -> None:
        self._credentials_provider = credentials_provider

    @property
    def secret_id(self) -> str:
        return self._credentials_provider.get_credentials().secretId

    @property
    def secret_key(self) -> str:
        return self._credentials_provider.get_credentials().secretKey

    @property
    def token(self) -> str:
        return self._credentials_provider.get_credentials().token


class _RefreshableCosConfig(CosConfig):
    """``CosConfig`` subclass that makes ``_token`` a data-descriptor.

    ``CosS3Client.send_request`` reads ``self._conf._token`` to set the
    ``x-cos-security-token`` header.  In the base class this is a plain
    instance attribute set once to ``None`` when a ``CredentialInstance``
    is used, so the token header is never sent.

    By turning ``_token`` into a property we intercept every read and
    delegate to ``_credential_inst.token``, ensuring the latest
    (auto-refreshed) token is always used.
    """

    @property  # type: ignore[override]
    def _token(self):
        inst = getattr(self, "_credential_inst", None)
        if inst is not None:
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
    ``CosConfig`` whose credentials **refresh automatically** before
    expiration — no need to recreate the ``CosS3Client``.

    Args:
        credentials_provider: The underlying provider that talks to the PAM API.
    """

    def __init__(self, credentials_provider: IDaaSPamTencentCloudCredentialsProvider) -> None:
        self._credentials_provider = credentials_provider

    def get_cos_config(self, region: str, **kwargs) -> CosConfig:
        """Build a ``CosConfig`` for constructing a ``CosS3Client``.

        The returned config uses ``CredentialInstance`` internally so that
        ``secret_id``, ``secret_key`` and ``token`` are all refreshed
        automatically on every COS request.

        Args:
            region: Tencent Cloud region, e.g. ``"ap-guangzhou"``.
            **kwargs: Extra keyword arguments forwarded to ``CosConfig``.
        """
        credential_instance = _CosCredentialInstanceAdapter(self._credentials_provider)
        return _RefreshableCosConfig(
            Region=region,
            CredentialInstance=credential_instance,
            **kwargs,
        )

    def close(self) -> None:
        """Close the underlying credentials provider and release resources."""
        self._credentials_provider.close()

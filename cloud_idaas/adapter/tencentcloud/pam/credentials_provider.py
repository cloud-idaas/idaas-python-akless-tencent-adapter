"""IDaaS PAM Tencent Cloud credentials provider.

Obtains STS temporary credentials from the IDaaS PAM Developer API and
caches them with automatic refresh before expiration.
"""

import os
from datetime import datetime, timezone
from typing import Optional

from cloud_idaas.adapter.tencentcloud.domain.constants import (
    CLOUD_ACCOUNT_ROLE_DURATION_SECONDS,
    CLOUD_ACCOUNT_ROLE_EXTERNAL_ID,
    OBTAIN_ACCESS_CREDENTIAL_PATH,
    TENCENT_CLOUD_EXPIRATION,
    TENCENT_CLOUD_SECRET_ID,
    TENCENT_CLOUD_SECRET_KEY,
    TENCENT_CLOUD_STS_TOKEN,
    TENCENT_CLOUD_TOKEN,
)
from cloud_idaas.adapter.tencentcloud.pam._pam_response import (
    PamHttpClient,
    get_cached_credential,
    https_endpoint,
    invalid_response,
    read_sts,
)
from cloud_idaas.core import (
    CredentialException,
    HttpConstants,
    HttpMethod,
    HttpRequest,
    RefreshResult,
    RequestUtil,
)
from cloud_idaas.core.cache.stale_value_behavior import StaleValueBehavior
from cloud_idaas.core.http.http_client import HttpClient
from cloud_idaas.core.implementation.abstract_refreshed_credential_provider import AbstractRefreshedCredentialProvider
from cloud_idaas.core.implementation.authentication.oidc.file_oidc_token_provider import FileOidcTokenProvider
from cloud_idaas.core.provider.oidc_token_provider import OidcTokenProvider
from tencentcloud.common.credential import Credential

_ENVIRONMENT_ROLE_ARN_KEY = "TENCENT_CLOUD_ROLE_ARN"
_ENVIRONMENT_OIDC_TOKEN_FILE_KEY = "TENCENT_CLOUD_OIDC_TOKEN_FILE"

PROVIDER_NAME = "oidc_role_arn"


class _PamCredential(Credential):
    """A Tencent SDK credential with its matching PAM hard deadline."""

    def __init__(self, secret_id: str, secret_key: str, token: str, expires_at: datetime):
        super().__init__(secret_id, secret_key, token)
        self.pam_expires_at = expires_at


class _SdkCredential(Credential):
    """Resolve one credential generation for every official SDK request."""

    def __init__(self, provider):
        self._provider = provider

    @property
    def secret_id(self):
        return self.get_credential_info()[0]

    @property
    def secret_key(self):
        return self.get_credential_info()[1]

    @property
    def token(self):
        return self.get_credential_info()[2]

    def get_credential_info(self):
        snapshot = self._provider.get_credentials()
        return snapshot.secretId, snapshot.secretKey, snapshot.token


class IDaaSPamTencentCloudCredentialsProvider(AbstractRefreshedCredentialProvider[Credential]):
    """IDaaS PAM Tencent Cloud credentials provider.

    Requests STS temporary credentials from the PAM Developer API using an
    OIDC Token, with automatic caching and expiration-based refresh.

    Args:
        developer_api_endpoint: PAM Developer API endpoint.
        idaas_instance_id: IDaaS instance ID.
        role_arn: ARN of the role to assume. Falls back to the
            ``TENCENT_CLOUD_ROLE_ARN`` environment variable when not provided.
        oidc_token_provider: OIDC Token provider. Falls back to
            ``FileOidcTokenProvider`` when not provided.
        duration_seconds: Optional requested STS lifetime (900 to 43200 seconds).
        connect_timeout: Connection timeout in milliseconds. Defaults to 5000.
        read_timeout: Read timeout in milliseconds. Defaults to 10000.
        async_credential_update_enabled: Run prefetch in the background (defaults to True).

    Attributes:
        role_arn: ARN of the role to assume.
        oidc_token_provider: OIDC Token provider instance.
        connect_timeout: Connection timeout in milliseconds.
        read_timeout: Read timeout in milliseconds.
        idaas_instance_id: IDaaS instance ID.
        developer_api_endpoint: PAM Developer API endpoint.
        developer_api_path: PAM Developer API path.

    Raises:
        ValueError: If parameter validation fails.
    """

    def __init__(
        self,
        *,
        developer_api_endpoint: str,
        idaas_instance_id: str,
        role_arn: Optional[str] = None,
        oidc_token_provider: Optional[OidcTokenProvider] = None,
        connect_timeout: Optional[int] = None,
        read_timeout: Optional[int] = None,
        duration_seconds: Optional[int] = None,
        async_credential_update_enabled: bool = True,
        stale_value_behavior: StaleValueBehavior = StaleValueBehavior.LENIENT,
    ) -> None:
        super().__init__(
            async_credential_update_enabled=async_credential_update_enabled,
            stale_value_behavior=stale_value_behavior,
            share_refresh=True,
        )

        if duration_seconds is not None and (
            not isinstance(duration_seconds, int) or not 900 <= duration_seconds <= 43200
        ):
            raise ValueError("Session duration must be an integer between 900 and 43200 seconds.")
        self._duration_seconds = duration_seconds

        self.role_arn: str = (role_arn if role_arn else os.environ.get(_ENVIRONMENT_ROLE_ARN_KEY, ""))
        if not self.role_arn:
            raise ValueError("role_arn or environment variable TENCENT_CLOUD_ROLE_ARN cannot be empty.")

        if oidc_token_provider is not None:
            self._oidc_token_provider = oidc_token_provider
        else:
            oidc_token_file = os.environ.get(_ENVIRONMENT_OIDC_TOKEN_FILE_KEY)
            if oidc_token_file:
                self._oidc_token_provider = FileOidcTokenProvider(oidc_token_file)
            else:
                raise ValueError(
                    "oidc_token_provider or environment variable TENCENT_CLOUD_OIDC_TOKEN_FILE cannot be empty."
                )

        self.connect_timeout: int = connect_timeout if connect_timeout is not None else 5000
        self.read_timeout: int = read_timeout if read_timeout is not None else 10000

        if not isinstance(idaas_instance_id, str) or not idaas_instance_id.strip():
            raise ValueError("idaas_instance_id cannot be empty.")
        self.idaas_instance_id: str = idaas_instance_id

        https_endpoint(developer_api_endpoint)
        self.developer_api_endpoint: str = developer_api_endpoint
        self.developer_api_path: str = OBTAIN_ACCESS_CREDENTIAL_PATH % self.idaas_instance_id

        self._oidc_token: Optional[str] = None
        self._expiration: Optional[datetime] = None

    def get_credentials(self) -> Credential:
        """Return the current credential snapshot."""
        return get_cached_credential(self.get_cached_result_supplier())

    def get_sdk_credential(self) -> Credential:
        """Return a credential for a long-lived Tencent Cloud client."""
        return _SdkCredential(self)

    @property
    def oidc_token(self) -> Optional[str]:
        """The OIDC token used in the most recent credential refresh."""
        return self._oidc_token

    @property
    def expiration(self) -> Optional[datetime]:
        """UTC expiration time of the current STS credential."""
        return self._expiration

    @property
    def provider_name(self) -> str:
        """Canonical name of this provider type."""
        return PROVIDER_NAME

    def _refresh_credential(self) -> RefreshResult[Credential]:
        """Called by the cache supplier to obtain fresh credentials."""
        client = PamHttpClient(
            connect_timeout=self.connect_timeout,
            read_timeout=self.read_timeout,
        )
        return self._get_new_session_credentials(client)

    def _get_new_session_credentials(self, client: HttpClient) -> RefreshResult[Credential]:
        """Call the PAM API and return a ``RefreshResult`` wrapping a ``Credential``."""
        endpoint = https_endpoint(self.developer_api_endpoint)
        token = self._oidc_token_provider.get_oidc_token()
        if not isinstance(token, str) or not token.strip() or not token.isprintable():
            raise CredentialException("InvalidTokenResponse", "Credential provider did not return a valid Bearer token")
        self._oidc_token = token

        queries = {CLOUD_ACCOUNT_ROLE_EXTERNAL_ID: self.role_arn}
        if self._duration_seconds is not None:
            queries[CLOUD_ACCOUNT_ROLE_DURATION_SECONDS] = str(self._duration_seconds)

        url = RequestUtil.compose_url(endpoint, self.developer_api_path, queries, "https")

        headers = {
            HttpConstants.AUTHORIZATION_HEADER: [f"{HttpConstants.BEARER}{HttpConstants.SPACE}{token}"],
        }

        http_request = (
            HttpRequest.builder()
            .http_method(HttpMethod.GET)
            .url(url)
            .headers(headers)
            .build()
        )

        response = client.send(http_request)
        data, access_credential, sts_token = read_sts(
            response, token, TENCENT_CLOUD_STS_TOKEN,
            (TENCENT_CLOUD_SECRET_ID, TENCENT_CLOUD_SECRET_KEY, TENCENT_CLOUD_TOKEN, TENCENT_CLOUD_EXPIRATION),
        )
        try:
            expiration_dt = RequestUtil.get_pam_sts_expiration(sts_token[TENCENT_CLOUD_EXPIRATION], access_credential)
            nested_expiry = sts_token.get("expiredTime")
            if nested_expiry is not None:
                nested = RequestUtil.get_pam_sts_expiration(sts_token[TENCENT_CLOUD_EXPIRATION], {
                    "accessCredentialExpiresAt": nested_expiry,
                })
                expiration_dt = min(expiration_dt, nested)
        except (CredentialException, TypeError, ValueError, OverflowError):
            expiration_dt = None
        if expiration_dt is None:
            raise invalid_response(response, "Invalid STS expiration", token, data, code="InvalidExpiration")

        credential = _PamCredential(
            sts_token[TENCENT_CLOUD_SECRET_ID],
            sts_token[TENCENT_CLOUD_SECRET_KEY],
            sts_token[TENCENT_CLOUD_TOKEN],
            expiration_dt,
        )

        now = datetime.now(timezone.utc)
        if expiration_dt <= now:
            raise invalid_response(
                response, "PAM returned an expired credential", token, data, code="ExpiredCredential",
            )
        refresh_result = RefreshResult.from_expiration(credential, now, expiration_dt)
        self._expiration = expiration_dt
        return refresh_result

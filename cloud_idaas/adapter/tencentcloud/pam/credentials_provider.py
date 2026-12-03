"""IDaaS PAM Tencent Cloud credentials provider.

Obtains STS temporary credentials from the IDaaS PAM Developer API and
caches them with automatic refresh before expiration.
"""

import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from urllib.parse import urlparse

from tencentcloud.common.credential import Credential

from cloud_idaas.core import (
    CredentialException,
    HttpConstants,
    HttpMethod,
    HttpRequest,
    RefreshResult,
    RequestUtil,
)
from cloud_idaas.core.http.default_http_client import DefaultHttpClient
from cloud_idaas.core.http.http_client import HttpClient
from cloud_idaas.core.implementation.abstract_refreshed_credential_provider import AbstractRefreshedCredentialProvider
from cloud_idaas.core.implementation.authentication.oidc.file_oidc_token_provider import FileOidcTokenProvider
from cloud_idaas.core.provider.oidc_token_provider import OidcTokenProvider

from cloud_idaas.adapter.tencentcloud.domain.constants import (
    CLOUD_ACCOUNT_ROLE_ACCESS_CREDENTIAL,
    CLOUD_ACCOUNT_ROLE_DURATION_SECONDS,
    CLOUD_ACCOUNT_ROLE_EXTERNAL_ID,
    OBTAIN_ACCESS_CREDENTIAL_PATH,
    TENCENT_CLOUD_EXPIRATION,
    TENCENT_CLOUD_SECRET_ID,
    TENCENT_CLOUD_SECRET_KEY,
    TENCENT_CLOUD_TOKEN,
    TENCENT_CLOUD_STS_TOKEN,
)

_ENVIRONMENT_ROLE_ARN_KEY = "TENCENT_CLOUD_ROLE_ARN"
_ENVIRONMENT_OIDC_TOKEN_FILE_KEY = "TENCENT_CLOUD_OIDC_TOKEN_FILE"

PROVIDER_NAME = "oidc_role_arn"


class _PamCredential(Credential):
    """A Tencent SDK credential with its matching PAM hard deadline."""

    def __init__(self, secret_id: str, secret_key: str, token: str, expires_at: datetime):
        super().__init__(secret_id, secret_key, token)
        self.pam_expires_at = expires_at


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
    ) -> None:
        super().__init__(async_credential_update_enabled=async_credential_update_enabled)

        if duration_seconds is not None and (
            not isinstance(duration_seconds, int) or not 900 <= duration_seconds <= 43200
        ):
            raise ValueError("Session duration must be an integer between 900 and 43200 seconds.")
        self._duration_seconds = duration_seconds
        if not developer_api_endpoint:
            raise ValueError("developer_api_endpoint cannot be empty.")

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
                raise ValueError("oidc_token_provider or environment variable TENCENT_CLOUD_OIDC_TOKEN_FILE cannot be empty.")

        self.connect_timeout: int = connect_timeout if connect_timeout is not None else 5000
        self.read_timeout: int = read_timeout if read_timeout is not None else 10000

        if not idaas_instance_id:
            raise ValueError("idaas_instance_id cannot be empty.")
        self.idaas_instance_id: str = idaas_instance_id

        self.developer_api_endpoint: str = developer_api_endpoint
        self.developer_api_path: str = OBTAIN_ACCESS_CREDENTIAL_PATH % self.idaas_instance_id

        self._oidc_token: Optional[str] = None
        self._expiration: Optional[datetime] = None

    def get_credentials(self) -> Credential:
        """Return a cached Tencent Cloud ``Credential``, refreshing if needed."""
        return self.get_cached_result_supplier().get()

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
        client = DefaultHttpClient(
            connect_timeout=self.connect_timeout,
            read_timeout=self.read_timeout,
        )
        return self._get_new_session_credentials(client)

    def _get_new_session_credentials(self, client: HttpClient) -> RefreshResult[Credential]:
        """Call the PAM API and return a ``RefreshResult`` wrapping a ``Credential``."""
        token = self._oidc_token_provider.get_oidc_token()
        self._oidc_token = token

        queries = {CLOUD_ACCOUNT_ROLE_EXTERNAL_ID: self.role_arn}
        if self._duration_seconds is not None:
            queries[CLOUD_ACCOUNT_ROLE_DURATION_SECONDS] = str(self._duration_seconds)

        parsed = urlparse(self.developer_api_endpoint)
        protocol = parsed.scheme or "https"
        endpoint = parsed.netloc or self.developer_api_endpoint

        url = RequestUtil.compose_url(endpoint, self.developer_api_path, queries, protocol)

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

        http_response = client.send(http_request)
        response_body = http_response.body

        try:
            # Preserve fractional timestamps so the Core parser can reject them without rounding.
            data = json.loads(response_body, parse_float=Decimal)
        except (json.JSONDecodeError, TypeError) as e:
            raise CredentialException(
                error_message=f"Error parsing PAM response: {response_body}."
            ) from e

        if not data or CLOUD_ACCOUNT_ROLE_ACCESS_CREDENTIAL not in data:
            raise CredentialException(
                error_message=f"Error retrieving credentials from PAM result: {response_body}."
            )

        result = data[CLOUD_ACCOUNT_ROLE_ACCESS_CREDENTIAL]
        if not result or TENCENT_CLOUD_STS_TOKEN not in result:
            raise CredentialException(
                error_message=f"Error retrieving credentials from PAM result: {response_body}."
            )

        sts_result = result[TENCENT_CLOUD_STS_TOKEN]
        if (
            not sts_result
            or TENCENT_CLOUD_SECRET_ID not in sts_result
            or TENCENT_CLOUD_SECRET_KEY not in sts_result
            or TENCENT_CLOUD_TOKEN not in sts_result
        ):
            raise CredentialException(
                error_message=f"Error retrieving credentials from PAM result: {response_body}."
            )

        vendor_expiration = sts_result.get(TENCENT_CLOUD_EXPIRATION)
        if not isinstance(vendor_expiration, str) or not vendor_expiration:
            raise CredentialException(error_message="Missing or invalid Tencent Cloud STS expiration")
        expiration_dt = RequestUtil.get_pam_sts_expiration(vendor_expiration, result)

        credential = _PamCredential(
            sts_result[TENCENT_CLOUD_SECRET_ID],
            sts_result[TENCENT_CLOUD_SECRET_KEY],
            sts_result[TENCENT_CLOUD_TOKEN],
            expiration_dt,
        )

        refresh_result = RefreshResult.from_expiration(credential, datetime.now(timezone.utc), expiration_dt)
        self._expiration = expiration_dt
        return refresh_result

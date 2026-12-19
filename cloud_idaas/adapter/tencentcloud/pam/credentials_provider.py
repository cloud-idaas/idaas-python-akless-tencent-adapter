"""IDaaS PAM Tencent Cloud credentials provider.

Obtains STS temporary credentials from the IDaaS PAM Developer API and
caches them with automatic refresh before expiration.
"""

import logging
import os
import threading
from dataclasses import dataclass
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
    ConfigException,
    CredentialException,
    HttpConstants,
    HttpMethod,
    HttpRequest,
    RefreshResult,
    RequestUtil,
)
from cloud_idaas.core.cache.stale_value_behavior import StaleValueBehavior
from cloud_idaas.core.config.http_configuration import HttpConfiguration
from cloud_idaas.core.config.user_agent_config import UserAgentConfig
from cloud_idaas.core.http._diagnostics import call_external, read_credential_source
from cloud_idaas.core.http._environment_proxy import resolve_proxies
from cloud_idaas.core.http.http_client import HttpClient
from cloud_idaas.core.implementation.abstract_refreshed_credential_provider import AbstractRefreshedCredentialProvider
from cloud_idaas.core.implementation.authentication.oidc.file_oidc_token_provider import FileOidcTokenProvider
from cloud_idaas.core.provider.oidc_token_provider import OidcTokenProvider
from cloud_idaas.core.util.cloud_credential_util import CloudCredentialUtil
from cloud_idaas.core.util.validator_util import ValidatorUtil
from tencentcloud.common.credential import Credential

_ENVIRONMENT_ROLE_ARN_KEY = "TENCENT_CLOUD_ROLE_ARN"
_ENVIRONMENT_OIDC_TOKEN_FILE_KEY = "TENCENT_CLOUD_OIDC_TOKEN_FILE"

PROVIDER_NAME = "oidc_role_arn"
logger = logging.getLogger(__name__)


@dataclass
class _PamTransport:
    client: HttpClient
    configuration: HttpConfiguration
    owned: bool
    active_requests: int = 0
    retired: bool = False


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
    IDaaS access token, with caching and access-triggered refresh.

    Refresh thresholds use the actual remaining lifetime at retrieval: access
    after two thirds triggers prefetch; access after four fifths triggers
    synchronous refresh. Idle providers do not request new credentials, and
    expired credentials are never delivered.

    Args:
        developer_api_endpoint: PAM Developer API endpoint.
        idaas_instance_id: IDaaS instance ID.
        role_arn: ARN of the role to assume. Falls back to the
            ``TENCENT_CLOUD_ROLE_ARN`` environment variable when not provided.
        oidc_token_provider: Caller-owned IDaaS access-token source. When omitted,
            requires ``TENCENT_CLOUD_OIDC_TOKEN_FILE`` and uses ``FileOidcTokenProvider``.
        duration_seconds: Optional requested STS lifetime (900 to 43200 seconds).
        connect_timeout: Override in milliseconds (2000–60000); otherwise use the HTTP
            configuration value, or 5000 without a configuration.
        read_timeout: Override in milliseconds (2000–60000); otherwise use the HTTP
            configuration value, or 10000 without a configuration.
        async_credential_update_enabled: Run access-triggered prefetch in the background (default True).
        stale_value_behavior: Synchronous refresh failure policy. LENIENT (default) may reuse
            unexpired cached credentials; STRICT raises the refresh error.
        http_configuration: Independent snapshot of HTTP and User-Agent settings.
        http_client: Caller-owned transport implementing send(HttpRequest).
            Configure its timeouts, TLS and proxy directly on that client.

    Attributes:
        role_arn: ARN of the role to assume.
        connect_timeout: Connection timeout in milliseconds.
        read_timeout: Read timeout in milliseconds.
        idaas_instance_id: IDaaS instance ID.
        developer_api_endpoint: PAM Developer API endpoint.
        developer_api_path: PAM Developer API path.

    Raises:
        ValueError: Missing identity or token source, invalid endpoint or invalid duration.
        ConfigException: Invalid HTTP configuration or client, or injected-client timeout conflicts.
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
        http_configuration: Optional[HttpConfiguration] = None,
        http_client: Optional[HttpClient] = None,
        _proxy_configuration: Optional[HttpConfiguration] = None,
    ) -> None:
        super().__init__(
            async_credential_update_enabled=async_credential_update_enabled,
            stale_value_behavior=stale_value_behavior,
            share_refresh=True,
        )
        enable_backoff = getattr(self._cached_result_supplier, "_enable_failure_backoff", None)
        if enable_backoff is not None:
            if hasattr(self._cached_result_supplier, "_cold_start_throttling_retry"):
                enable_backoff(cold_start_throttling_retry=True)
            else:
                enable_backoff()

        if duration_seconds is not None and (
            not isinstance(duration_seconds, int) or not 900 <= duration_seconds <= 43200
        ):
            raise ValueError("Session duration must be an integer between 900 and 43200 seconds.")
        self._duration_seconds = duration_seconds

        self.role_arn = role_arn if role_arn else os.environ.get(_ENVIRONMENT_ROLE_ARN_KEY, "")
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

        if http_configuration is not None and not isinstance(http_configuration, HttpConfiguration):
            raise ConfigException("InvalidHttpConfiguration", "Expected HttpConfiguration")
        if http_client is not None:
            if not callable(getattr(http_client, "send", None)):
                raise ConfigException("InvalidHttpClient", "HTTP client must implement send")
            if connect_timeout is not None or read_timeout is not None:
                raise ConfigException("ConflictingHttpConfiguration", "Configure timeouts on the injected HTTP client")
        self._http_configuration = HttpConfiguration.copy(http_configuration) or HttpConfiguration()
        if connect_timeout is not None:
            self._http_configuration.connect_timeout = connect_timeout
        if read_timeout is not None:
            self._http_configuration.read_timeout = read_timeout
        ValidatorUtil.validate_http_config(self._http_configuration)
        self._http_client = http_client
        self._transport: Optional[_PamTransport] = None
        self._lifecycle_lock = threading.Lock()
        self._closed = False

        if not isinstance(idaas_instance_id, str) or not idaas_instance_id.strip():
            raise ValueError("idaas_instance_id cannot be empty.")
        self.idaas_instance_id: str = idaas_instance_id

        https_endpoint(developer_api_endpoint)
        self.developer_api_endpoint: str = developer_api_endpoint
        self.developer_api_path: str = OBTAIN_ACCESS_CREDENTIAL_PATH % self.idaas_instance_id

        self._proxy_configuration: Optional[HttpConfiguration] = None
        if http_client is None:
            routing = _proxy_configuration if _proxy_configuration is not None else self._http_configuration
            proxy_url = resolve_proxies(routing, use_env_proxy=None).get("https")
            # A fresh configuration records a direct route without JSON environment fallback.
            self._proxy_configuration = HttpConfiguration()
            self._proxy_configuration.use_https_proxy = bool(proxy_url)
            self._proxy_configuration.https_proxy = proxy_url or None

        self._oidc_token: Optional[str] = None
        self._expiration: Optional[datetime] = None

    @property
    def role_arn(self) -> str:
        return self._role_arn

    @role_arn.setter
    def role_arn(self, value: str) -> None:
        self._set_pam_identity("_role_arn", value)

    def _set_pam_identity(self, name: str, value: object) -> None:
        cache = getattr(self, "_cached_result_supplier", None)
        replace_identity = getattr(cache, "_replace_refresh_identity", None)
        state = vars(self)
        if name not in state or replace_identity is None:
            state[name] = value
            return

        retired: tuple[object, ...] = ()

        def update() -> bool:
            nonlocal retired
            previous = state[name]
            if previous is value:
                return False
            same_role = (
                name == "_role_arn"
                and isinstance(previous, str)
                and isinstance(value, str)
                and str.__eq__(previous, value)
            )
            retired = (previous, state.get("_oidc_token"), state.get("_expiration"))
            state[name] = value
            if same_role:
                return False
            state.update(_oidc_token=None, _expiration=None)
            return True

        replace_identity(update)
        # Releasing a caller-owned source can run its finalizer outside the cache lock.
        del retired

    def get_credentials(self) -> Credential:
        """Return the current snapshot; later refreshes do not update it.

        Use ``get_sdk_credential()`` for a long-lived Tencent Cloud SDK client.
        """
        with self._lifecycle_lock:
            self._ensure_open()
        credential = get_cached_credential(self.get_cached_result_supplier())
        with self._lifecycle_lock:
            self._ensure_open()
            # The snapshot can expire while waiting to reacquire the lifecycle lock.
            if isinstance(credential, _PamCredential) and datetime.now(timezone.utc) >= credential.pam_expires_at:
                raise CredentialException("ExpiredCredential", "Cached credential has expired")
            return credential

    @property
    def connect_timeout(self) -> int:
        with self._lifecycle_lock:
            return self._http_configuration.connect_timeout

    @connect_timeout.setter
    def connect_timeout(self, value: int) -> None:
        self._set_timeout("connect_timeout", value)

    @property
    def read_timeout(self) -> int:
        with self._lifecycle_lock:
            return self._http_configuration.read_timeout

    @read_timeout.setter
    def read_timeout(self, value: int) -> None:
        self._set_timeout("read_timeout", value)

    def _set_timeout(self, name: str, value: int) -> None:
        with self._lifecycle_lock:
            self._ensure_open()
            if self._http_client is not None:
                raise ConfigException("ConflictingHttpConfiguration", "Configure timeouts on the injected HTTP client")
            configuration = HttpConfiguration.copy(self._http_configuration)
            setattr(configuration, name, value)
            ValidatorUtil.validate_http_config(configuration)
            self._http_configuration = configuration

    def _ensure_open(self) -> None:
        if self._closed:
            raise CredentialException("CredentialProviderClosed", "Credential provider is closed")

    @staticmethod
    def _dispose_transport(transport: Optional[_PamTransport]) -> None:
        if transport is not None and transport.owned:
            try:
                transport.client.close()
            except Exception:
                logger.warning("Unable to release PAM HTTP resources", extra={"event": "pam_transport_close_failed"})

    def _acquire_transport(self, configuration: HttpConfiguration) -> _PamTransport:
        retired = None
        with self._lifecycle_lock:
            self._ensure_open()
            transport = self._transport
            if transport is None or transport.configuration != configuration:
                selected = self._http_client
                if selected is None:
                    selected = PamHttpClient(
                        connect_timeout=configuration.connect_timeout,
                        read_timeout=configuration.read_timeout,
                        unsafe_ignore_ssl_cert=configuration.unsafe_ignore_ssl_cert,
                        proxy_configuration=self._proxy_configuration,
                    )
                updated = _PamTransport(selected, configuration, owned=self._http_client is None)
                if transport is not None:
                    transport.retired = True
                    if transport.active_requests == 0:
                        retired = transport
                self._transport = transport = updated
            transport.active_requests += 1
        self._dispose_transport(retired)
        return transport

    def _release_transport(self, transport: _PamTransport) -> None:
        with self._lifecycle_lock:
            transport.active_requests -= 1
            dispose = transport.retired and transport.active_requests == 0
        if dispose:
            self._dispose_transport(transport)

    def close(self) -> None:
        """Stop credential delivery and release owned clients after their last request.

        Already admitted requests may finish after this method returns. Injected
        HTTP clients and OIDC sources remain caller-owned. Cleanup failures emit
        a fixed warning without exposing transport diagnostics.
        """
        with self._lifecycle_lock:
            if self._closed:
                return
            self._closed = True
            transport = self._transport
            self._transport = None
            self._http_client = None
            self._oidc_token = None
            self._expiration = None
            if transport is not None:
                transport.retired = True
                if transport.active_requests:
                    transport = None
        try:
            super().close()
        finally:
            self._dispose_transport(transport)

    def get_sdk_credential(self) -> Credential:
        """Return a credential for a long-lived Tencent Cloud client."""
        return _SdkCredential(self)

    @property
    def oidc_token(self) -> Optional[str]:
        """The OIDC token used in the most recent credential refresh."""
        return self._oidc_token

    @property
    def expiration(self) -> Optional[datetime]:
        """UTC deadline from the most recent successful PAM refresh response.

        Background refresh can update this before the new snapshot is published
        to the cache. For a snapshot returned by ``get_credentials()``, use its
        ``pam_expires_at`` attribute to read that snapshot's own deadline.
        """
        return self._expiration

    @property
    def provider_name(self) -> str:
        """Canonical name of this provider type."""
        return PROVIDER_NAME

    def _refresh_credential(self) -> RefreshResult[Credential]:
        """Called by the cache supplier to obtain fresh credentials."""
        return self._get_new_session_credentials()

    def _get_new_session_credentials(self) -> RefreshResult[Credential]:
        """Call the PAM API and return a ``RefreshResult`` wrapping a ``Credential``."""
        with self._lifecycle_lock:
            self._ensure_open()
            configuration = HttpConfiguration.copy(self._http_configuration)
        user_agent = UserAgentConfig.get_user_agent_message(
            configuration,
            primary_component=UserAgentConfig.component(
                "idaas-python-akless-tencent-adapter", "cloud-idaas-akless-tencent-adapter"
            ),
        )
        endpoint = https_endpoint(self.developer_api_endpoint)
        snapshot = getattr(self._cached_result_supplier, "_snapshot_refresh_source", lambda read: read())
        role_arn, source = self.role_arn, self._oidc_token_provider
        snapshot(lambda: None)
        state = vars(self)

        def read_token() -> str:
            token = source.get_oidc_token()
            if not isinstance(token, str) or not token.strip() or not token.isprintable():
                raise CredentialException(
                    "InvalidTokenResponse", "Credential provider did not return a valid Bearer token"
                )
            return token

        token = read_credential_source(read_token)
        with self._lifecycle_lock:
            self._ensure_open()
            snapshot(lambda: None)

        queries = {CLOUD_ACCOUNT_ROLE_EXTERNAL_ID: role_arn}
        if self._duration_seconds is not None:
            queries[CLOUD_ACCOUNT_ROLE_DURATION_SECONDS] = str(self._duration_seconds)

        url = RequestUtil.compose_url(endpoint, self.developer_api_path, queries, "https")

        headers = {
            HttpConstants.AUTHORIZATION_HEADER: [f"{HttpConstants.BEARER}{HttpConstants.SPACE}{token}"],
            "User-Agent": [user_agent],
        }

        http_request = HttpRequest.builder().http_method(HttpMethod.GET).url(url).headers(headers).build()

        transport = self._acquire_transport(configuration)
        try:
            snapshot(lambda: None)
            response = call_external(lambda: transport.client.send(http_request), secrets=(token,))
        finally:
            self._release_transport(transport)
        with self._lifecycle_lock:
            self._ensure_open()
        data, access_credential, sts_token = read_sts(
            response,
            token,
            TENCENT_CLOUD_STS_TOKEN,
            (TENCENT_CLOUD_SECRET_ID, TENCENT_CLOUD_SECRET_KEY, TENCENT_CLOUD_TOKEN, TENCENT_CLOUD_EXPIRATION),
        )
        expiration_error = None
        try:
            _, expiration_dt = CloudCredentialUtil.validate_credential(access_credential, "tencent")
        except (CredentialException, TypeError, ValueError, OverflowError) as error:
            expiration_dt = None
            expiration_error = error
        if expiration_dt is None:
            expired = (
                isinstance(expiration_error, CredentialException) and expiration_error.error_code == "ExpiredCredential"
            )
            raise invalid_response(
                response,
                "PAM returned an expired credential" if expired else "Invalid STS expiration",
                token,
                data,
                code="ExpiredCredential" if expired else "InvalidExpiration",
            )

        credential = _PamCredential(
            sts_token[TENCENT_CLOUD_SECRET_ID],
            sts_token[TENCENT_CLOUD_SECRET_KEY],
            sts_token[TENCENT_CLOUD_TOKEN],
            expiration_dt,
        )

        now = datetime.now(timezone.utc)
        if expiration_dt <= now:
            raise invalid_response(
                response,
                "PAM returned an expired credential",
                token,
                data,
                code="ExpiredCredential",
            )
        refresh_result = RefreshResult.from_expiration(credential, now, expiration_dt)
        with self._lifecycle_lock:
            self._ensure_open()
            def publish() -> None:
                state.update(_oidc_token=token, _expiration=expiration_dt)

            if hasattr(refresh_result, "_on_commit"):
                refresh_result._on_commit = publish
            else:
                snapshot(publish)
            return refresh_result

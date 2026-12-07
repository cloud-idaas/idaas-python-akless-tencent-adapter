"""IDaaS PAM AKless credential factory for Tencent Cloud.

Provides convenience static methods to create Tencent Cloud credentials
providers using configuration from :class:`IDaaSCredentialProviderFactory`.
"""

from typing import Optional

from cloud_idaas.adapter.tencentcloud import pam
from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
)
from cloud_idaas.core.cache import StaleValueBehavior
from cloud_idaas.core.config.http_configuration import HttpConfiguration
from cloud_idaas.core.constants import ErrorCode
from cloud_idaas.core.exceptions import ConfigException
from cloud_idaas.core.factory.idaas_credential_provider_factory import IDaaSCredentialProviderFactory
from cloud_idaas.core.http.default_http_client import HttpClientFactory
from cloud_idaas.core.http.http_client import HttpClient
from cloud_idaas.core.provider.oidc_token_provider import OidcTokenProvider


class IDaaSPamAklessCredentialFactory:
    """Factory for creating Tencent Cloud credential providers backed by IDaaS PAM."""

    @staticmethod
    def _create_base_provider(
        role_arn: Optional[str] = None,
        *,
        duration_seconds: Optional[int] = None,
        async_credential_update_enabled: bool = True,
        stale_value_behavior: StaleValueBehavior = StaleValueBehavior.LENIENT,
        developer_api_endpoint: Optional[str] = None,
        idaas_instance_id: Optional[str] = None,
        oidc_token_provider: Optional[OidcTokenProvider] = None,
        http_configuration: Optional[HttpConfiguration] = None,
        http_client: Optional[HttpClient] = None,
        connect_timeout: Optional[int] = None,
        read_timeout: Optional[int] = None,
    ) -> IDaaSPamTencentCloudCredentialsProvider:
        """Create the base credentials provider using the global IDaaS configuration."""
        needs_defaults = developer_api_endpoint is None or idaas_instance_id is None or oidc_token_provider is None
        config = None
        if needs_defaults or http_configuration is None:
            try:
                config = IDaaSCredentialProviderFactory.get_client_config()
            except ConfigException as error:
                code = getattr(error.error_code, "value", error.error_code)
                if needs_defaults or code != ErrorCode.IDAAS_CREDENTIAL_PROVIDER_FACTORY_NOT_INIT.value:
                    raise
        if developer_api_endpoint is None:
            developer_api_endpoint = config.developer_api_endpoint
        if idaas_instance_id is None:
            idaas_instance_id = config.idaas_instance_id
        if oidc_token_provider is None:
            oidc_token_provider = IDaaSCredentialProviderFactory.get_idaas_credential_provider()
        proxy_configuration = None
        if http_configuration is None and config is not None:
            http_configuration = config.http_configuration
            if http_client is None:
                proxy_configuration = HttpClientFactory.get_proxy_configuration()
        return IDaaSPamTencentCloudCredentialsProvider(
            oidc_token_provider=oidc_token_provider,
            developer_api_endpoint=developer_api_endpoint,
            idaas_instance_id=idaas_instance_id,
            role_arn=role_arn,
            duration_seconds=duration_seconds,
            async_credential_update_enabled=async_credential_update_enabled,
            stale_value_behavior=stale_value_behavior,
            http_configuration=http_configuration,
            http_client=http_client,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
            _proxy_configuration=proxy_configuration,
        )

    @staticmethod
    def get_tencent_cloud_credentials_provider(
        role_arn: Optional[str] = None,
        *,
        duration_seconds: Optional[int] = None,
        async_credential_update_enabled: bool = True,
        stale_value_behavior: StaleValueBehavior = StaleValueBehavior.LENIENT,
        developer_api_endpoint: Optional[str] = None,
        idaas_instance_id: Optional[str] = None,
        oidc_token_provider: Optional[OidcTokenProvider] = None,
        http_configuration: Optional[HttpConfiguration] = None,
        http_client: Optional[HttpClient] = None,
        connect_timeout: Optional[int] = None,
        read_timeout: Optional[int] = None,
    ) -> IDaaSPamTencentCloudCredentialsProvider:
        """Create a Tencent Cloud credentials provider.

        Args:
            role_arn: External ID of the cloud-account role to assume.
                Falls back to the ``TENCENT_CLOUD_ROLE_ARN`` environment variable.
            duration_seconds: Requested STS lifetime (900–43200 seconds).
                Omit it or pass ``None`` to use the PAM default.
            async_credential_update_enabled: Run access-triggered prefetch in the background (default True).
            stale_value_behavior: Synchronous refresh failure policy. LENIENT (default) may reuse
                unexpired cached credentials; STRICT raises the refresh error.
            developer_api_endpoint: PAM endpoint; defaults to the Core factory setting.
            idaas_instance_id: IDaaS instance ID; defaults to the Core factory setting.
            oidc_token_provider: Caller-owned IDaaS access-token source; defaults to the Core provider.
            http_configuration: HTTP configuration snapshot; defaults to the Core factory configuration.
            http_client: Caller-owned transport implementing send(HttpRequest).
            connect_timeout: Owned transport connect timeout override, in milliseconds.
            read_timeout: Owned transport read timeout override, in milliseconds.

        Returns:
            An ``IDaaSPamTencentCloudCredentialsProvider`` instance.
        """
        return IDaaSPamAklessCredentialFactory._create_base_provider(
            role_arn,
            duration_seconds=duration_seconds,
            async_credential_update_enabled=async_credential_update_enabled,
            stale_value_behavior=stale_value_behavior,
            developer_api_endpoint=developer_api_endpoint,
            idaas_instance_id=idaas_instance_id,
            oidc_token_provider=oidc_token_provider,
            http_configuration=http_configuration,
            http_client=http_client,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
        )

    @staticmethod
    def get_cos_credential_provider(
        role_arn: Optional[str] = None,
        *,
        duration_seconds: Optional[int] = None,
        async_credential_update_enabled: bool = True,
        stale_value_behavior: StaleValueBehavior = StaleValueBehavior.LENIENT,
        developer_api_endpoint: Optional[str] = None,
        idaas_instance_id: Optional[str] = None,
        oidc_token_provider: Optional[OidcTokenProvider] = None,
        http_configuration: Optional[HttpConfiguration] = None,
        http_client: Optional[HttpClient] = None,
        connect_timeout: Optional[int] = None,
        read_timeout: Optional[int] = None,
    ) -> "pam.IDaaSPamTencentCloudCOSCredentialsProvider":
        """Create a COS SDK credentials provider.

        Args:
            role_arn: External ID of the cloud-account role to assume.
                Falls back to the ``TENCENT_CLOUD_ROLE_ARN`` environment variable.
            duration_seconds: Requested STS lifetime (900–43200 seconds).
                Omit it or pass ``None`` to use the PAM default.
            async_credential_update_enabled: Run access-triggered prefetch in the background (default True).
            stale_value_behavior: Synchronous refresh failure policy. LENIENT (default) may reuse
                unexpired cached credentials; STRICT raises the refresh error.
            developer_api_endpoint: PAM endpoint; defaults to the Core factory setting.
            idaas_instance_id: IDaaS instance ID; defaults to the Core factory setting.
            oidc_token_provider: Caller-owned IDaaS access-token source; defaults to the Core provider.
            http_configuration: HTTP configuration snapshot; defaults to the Core factory configuration.
            http_client: Caller-owned transport implementing send(HttpRequest).
            connect_timeout: Owned transport connect timeout override, in milliseconds.
            read_timeout: Owned transport read timeout override, in milliseconds.

        Returns:
            An ``IDaaSPamTencentCloudCOSCredentialsProvider`` instance.
        """
        provider = IDaaSPamAklessCredentialFactory._create_base_provider(
            role_arn,
            duration_seconds=duration_seconds,
            async_credential_update_enabled=async_credential_update_enabled,
            stale_value_behavior=stale_value_behavior,
            developer_api_endpoint=developer_api_endpoint,
            idaas_instance_id=idaas_instance_id,
            oidc_token_provider=oidc_token_provider,
            http_configuration=http_configuration,
            http_client=http_client,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
        )
        try:
            from .cos_credentials_provider import IDaaSPamTencentCloudCOSCredentialsProvider

            return IDaaSPamTencentCloudCOSCredentialsProvider(provider)
        except BaseException:
            provider.close()
            raise

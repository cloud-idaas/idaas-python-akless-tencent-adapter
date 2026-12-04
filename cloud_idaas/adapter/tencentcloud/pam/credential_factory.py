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
from cloud_idaas.core.factory.idaas_credential_provider_factory import IDaaSCredentialProviderFactory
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
    ) -> IDaaSPamTencentCloudCredentialsProvider:
        """Create the base credentials provider using the global IDaaS configuration."""
        if developer_api_endpoint is None:
            developer_api_endpoint = IDaaSCredentialProviderFactory.get_developer_api_endpoint()
        if idaas_instance_id is None:
            idaas_instance_id = IDaaSCredentialProviderFactory.get_idaas_instance_id()
        if oidc_token_provider is None:
            oidc_token_provider = IDaaSCredentialProviderFactory.get_idaas_credential_provider()
        return IDaaSPamTencentCloudCredentialsProvider(
            oidc_token_provider=oidc_token_provider,
            developer_api_endpoint=developer_api_endpoint,
            idaas_instance_id=idaas_instance_id,
            role_arn=role_arn,
            duration_seconds=duration_seconds,
            async_credential_update_enabled=async_credential_update_enabled,
            stale_value_behavior=stale_value_behavior,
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
    ) -> IDaaSPamTencentCloudCredentialsProvider:
        """Create a Tencent Cloud credentials provider.

        Args:
            role_arn: External ID of the cloud-account role to assume.
                Falls back to the ``TENCENT_CLOUD_ROLE_ARN`` environment variable.
            duration_seconds: Requested STS lifetime (900–43200 seconds).
                Omit it or pass ``None`` to use the PAM default.
            async_credential_update_enabled: Run prefetch in the background when true.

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
    ) -> "pam.IDaaSPamTencentCloudCOSCredentialsProvider":
        """Create a COS SDK credentials provider.

        Args:
            role_arn: External ID of the cloud-account role to assume.
                Falls back to the ``TENCENT_CLOUD_ROLE_ARN`` environment variable.
            duration_seconds: Requested STS lifetime (900–43200 seconds).
                Omit it or pass ``None`` to use the PAM default.
            async_credential_update_enabled: Run prefetch in the background when true.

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
        )
        from .cos_credentials_provider import IDaaSPamTencentCloudCOSCredentialsProvider

        return IDaaSPamTencentCloudCOSCredentialsProvider(provider)

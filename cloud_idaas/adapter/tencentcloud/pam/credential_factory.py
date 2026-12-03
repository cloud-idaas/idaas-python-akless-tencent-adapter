"""IDaaS PAM AKless credential factory for Tencent Cloud.

Provides convenience static methods to create Tencent Cloud credentials
providers using configuration from :class:`IDaaSCredentialProviderFactory`.
"""

from typing import Optional

from cloud_idaas.core.factory.idaas_credential_provider_factory import IDaaSCredentialProviderFactory

from cloud_idaas.adapter.tencentcloud.pam.cos_credentials_provider import (
    IDaaSPamTencentCloudCOSCredentialsProvider,
)
from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
)


class IDaaSPamAklessCredentialFactory:
    """Factory for creating Tencent Cloud credential providers backed by IDaaS PAM."""

    @staticmethod
    def _create_base_provider(
        role_arn: Optional[str] = None,
        *,
        duration_seconds: Optional[int] = None,
        async_credential_update_enabled: bool = True,
    ) -> IDaaSPamTencentCloudCredentialsProvider:
        """Create the base credentials provider using the global IDaaS configuration."""
        return IDaaSPamTencentCloudCredentialsProvider(
            oidc_token_provider=IDaaSCredentialProviderFactory.get_idaas_credential_provider(),
            developer_api_endpoint=IDaaSCredentialProviderFactory.get_developer_api_endpoint(),
            idaas_instance_id=IDaaSCredentialProviderFactory.get_idaas_instance_id(),
            role_arn=role_arn,
            duration_seconds=duration_seconds,
            async_credential_update_enabled=async_credential_update_enabled,
        )

    @staticmethod
    def get_tencent_cloud_credentials_provider(
        role_arn: Optional[str] = None,
        *,
        duration_seconds: Optional[int] = None,
        async_credential_update_enabled: bool = True,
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
        )

    @staticmethod
    def get_cos_credential_provider(
        role_arn: Optional[str] = None,
        *,
        duration_seconds: Optional[int] = None,
        async_credential_update_enabled: bool = True,
    ) -> IDaaSPamTencentCloudCOSCredentialsProvider:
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
        )
        return IDaaSPamTencentCloudCOSCredentialsProvider(provider)

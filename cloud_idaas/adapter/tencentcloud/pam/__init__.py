"""IDaaS AKless Tencent Cloud Adapter — PAM credential providers."""

from cloud_idaas.adapter.tencentcloud.pam.cos_credentials_provider import (
    IDaaSPamTencentCloudCOSCredentialsProvider,
)
from cloud_idaas.adapter.tencentcloud.pam.credential_factory import IDaaSPamAklessCredentialFactory
from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
)

__all__ = [
    "IDaaSPamAklessCredentialFactory",
    "IDaaSPamTencentCloudCOSCredentialsProvider",
    "IDaaSPamTencentCloudCredentialsProvider",
]

"""IDaaS AKless Tencent Cloud Adapter — PAM credential providers."""

from importlib import import_module

from cloud_idaas.adapter.tencentcloud.pam.credential_factory import IDaaSPamAklessCredentialFactory
from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
)

__all__ = [
    "IDaaSPamAklessCredentialFactory",
    "IDaaSPamTencentCloudCOSCredentialsProvider",
    "IDaaSPamTencentCloudCredentialsProvider",
]

_OPTIONAL_PROVIDERS = {
    "IDaaSPamTencentCloudCOSCredentialsProvider": "cos_credentials_provider",
}


def __getattr__(name):
    module = _OPTIONAL_PROVIDERS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    provider = getattr(import_module(f".{module}", __name__), name)
    globals()[name] = provider
    return provider

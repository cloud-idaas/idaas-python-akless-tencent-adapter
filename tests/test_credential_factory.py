"""Tests for IDaaSPamAklessCredentialFactory."""

from unittest.mock import MagicMock, patch

from cloud_idaas.adapter.tencentcloud.pam.cos_credentials_provider import (
    IDaaSPamTencentCloudCOSCredentialsProvider,
)
from cloud_idaas.adapter.tencentcloud.pam.credential_factory import (
    IDaaSPamAklessCredentialFactory,
)
from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
)
from cloud_idaas.core.config.idaas_client_config import IDaaSClientConfig

FACTORY_MODULE = "cloud_idaas.adapter.tencentcloud.pam.credential_factory"


def _patch_factory_dependencies():
    """Patch IDaaSCredentialProviderFactory static methods used by the factory."""
    configuration = IDaaSClientConfig()
    configuration.developer_api_endpoint = "https://pam.example.com"
    configuration.idaas_instance_id = "test-instance-id"
    return [
        patch(
            f"{FACTORY_MODULE}.IDaaSCredentialProviderFactory.get_idaas_credential_provider",
            return_value=MagicMock(),
        ),
        patch(
            f"{FACTORY_MODULE}.IDaaSCredentialProviderFactory.get_client_config",
            return_value=configuration,
        ),
    ]


def test_factory_can_select_foreground_prefetch():
    patches = _patch_factory_dependencies()
    for patcher in patches:
        patcher.start()
    try:
        provider = IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
            "role",
            duration_seconds=3600,
            async_credential_update_enabled=False,
        )
        assert not provider.is_async_credential_update_enabled()
    finally:
        for patcher in patches:
            patcher.stop()


class TestCredentialFactory:
    """Tests for factory method return types."""

    def test_get_tencent_cloud_credentials_provider_returns_correct_type(self):
        patches = _patch_factory_dependencies()
        for patcher in patches:
            patcher.start()
        try:
            provider = IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(role_arn="test-role-arn")
            assert isinstance(provider, IDaaSPamTencentCloudCredentialsProvider)
        finally:
            for patcher in patches:
                patcher.stop()

    def test_get_cos_credential_provider_returns_correct_type(self):
        patches = _patch_factory_dependencies()
        for patcher in patches:
            patcher.start()
        try:
            provider = IDaaSPamAklessCredentialFactory.get_cos_credential_provider(role_arn="test-role-arn")
            assert isinstance(provider, IDaaSPamTencentCloudCOSCredentialsProvider)
        finally:
            for patcher in patches:
                patcher.stop()


def test_general_adapter_imports_without_optional_service_sdks():
    import subprocess
    import sys

    script = """
from importlib.abc import MetaPathFinder
import sys

class WithoutServiceSDKs(MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname.split(".")[0] in {"qcloud_cos"}:
            raise ModuleNotFoundError(fullname)

sys.meta_path.insert(0, WithoutServiceSDKs())
from cloud_idaas.adapter.tencentcloud import IDaaSPamTencentCloudCredentialsProvider
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=10)

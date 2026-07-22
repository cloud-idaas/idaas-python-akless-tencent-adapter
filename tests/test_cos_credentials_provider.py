"""Tests for IDaaSPamTencentCloudCOSCredentialsProvider."""

from unittest.mock import MagicMock

from cloud_idaas.adapter.tencentcloud.pam.cos_credentials_provider import (
    IDaaSPamTencentCloudCOSCredentialsProvider,
)
from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
)
from tests.conftest import (
    SAMPLE_SECRET_ID,
    SAMPLE_SECRET_KEY,
    SAMPLE_TOKEN,
)


class TestCOSCredentialsProvider:
    """Tests for COS adapter auto-refresh via get_cos_config."""

    def test_get_cos_config_uses_credential_instance(self):
        """get_cos_config should return a config backed by CredentialInstance,
        not static SecretId/SecretKey/Token."""
        mock_core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        mock_credential = MagicMock()
        mock_credential.secretId = SAMPLE_SECRET_ID
        mock_credential.secretKey = SAMPLE_SECRET_KEY
        mock_credential.token = SAMPLE_TOKEN
        mock_core.get_credentials.return_value = mock_credential

        cos_provider = IDaaSPamTencentCloudCOSCredentialsProvider(mock_core)
        config = cos_provider.get_cos_config(region="ap-guangzhou")

        # Static fields should be None (delegated to CredentialInstance)
        assert config._secret_id is None
        assert config._secret_key is None
        # CredentialInstance should be set
        assert config._credential_inst is not None

    def test_cos_config_token_reads_from_credential_instance(self):
        """config._token should dynamically read from CredentialInstance.token."""
        mock_core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        mock_credential = MagicMock()
        mock_credential.secretId = SAMPLE_SECRET_ID
        mock_credential.secretKey = SAMPLE_SECRET_KEY
        mock_credential.token = SAMPLE_TOKEN
        mock_core.get_credentials.return_value = mock_credential

        cos_provider = IDaaSPamTencentCloudCOSCredentialsProvider(mock_core)
        config = cos_provider.get_cos_config(region="ap-guangzhou")

        assert config._token == SAMPLE_TOKEN

    def test_cos_config_credential_auto_refresh(self):
        """When the underlying provider refreshes, the config should
        transparently pick up the new credentials."""
        mock_core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)

        cred_v1 = MagicMock()
        cred_v1.secretId = "id-v1"
        cred_v1.secretKey = "key-v1"
        cred_v1.token = "token-v1"

        cred_v2 = MagicMock()
        cred_v2.secretId = "id-v2"
        cred_v2.secretKey = "key-v2"
        cred_v2.token = "token-v2"

        mock_core.get_credentials.return_value = cred_v1

        cos_provider = IDaaSPamTencentCloudCOSCredentialsProvider(mock_core)
        config = cos_provider.get_cos_config(region="ap-guangzhou")

        # First read — v1
        assert config._credential_inst.secret_id == "id-v1"
        assert config._credential_inst.secret_key == "key-v1"
        assert config._token == "token-v1"

        # Simulate credential refresh
        mock_core.get_credentials.return_value = cred_v2

        # Second read — v2 (auto-refreshed, no new config needed)
        assert config._credential_inst.secret_id == "id-v2"
        assert config._credential_inst.secret_key == "key-v2"
        assert config._token == "token-v2"

    def test_close_delegates_to_base_provider(self):
        mock_core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        cos_provider = IDaaSPamTencentCloudCOSCredentialsProvider(mock_core)
        cos_provider.close()
        mock_core.close.assert_called_once()

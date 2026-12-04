"""Tests for IDaaSPamTencentCloudCOSCredentialsProvider."""

from datetime import datetime, timedelta, timezone
from functools import wraps
from importlib.util import module_from_spec, spec_from_file_location
from logging import getLogger
from unittest.mock import MagicMock, patch

import pytest
from qcloud_cos import CosS3Client
from qcloud_cos.cos_auth import CosS3Auth
from requests import Request
from tencentcloud.common.credential import Credential

from cloud_idaas.adapter.tencentcloud.pam import cos_credentials_provider
from cloud_idaas.adapter.tencentcloud.pam.cos_credentials_provider import (
    IDaaSPamTencentCloudCOSCredentialsProvider,
)
from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
    _PamCredential,
)
from cloud_idaas.core.exceptions import CredentialException
from tests.conftest import (
    SAMPLE_SECRET_ID,
    SAMPLE_SECRET_KEY,
    SAMPLE_TOKEN,
)


def pam_credential(secret_id, secret_key, token):
    return _PamCredential(secret_id, secret_key, token, datetime.now(timezone.utc) + timedelta(minutes=5))


class TestCOSCredentialsProvider:
    """Tests for COS adapter auto-refresh via get_cos_config."""

    def test_get_cos_config_uses_credential_instance(self):
        """get_cos_config should return a config backed by CredentialInstance,
        not static SecretId/SecretKey/Token."""
        mock_core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        mock_credential = pam_credential(SAMPLE_SECRET_ID, SAMPLE_SECRET_KEY, SAMPLE_TOKEN)
        mock_core.get_credentials.return_value = mock_credential

        cos_provider = IDaaSPamTencentCloudCOSCredentialsProvider(mock_core)
        config = cos_provider.get_cos_config(region="ap-guangzhou")

        # Static fields should be None (delegated to CredentialInstance)
        assert config._secret_id is None
        assert config._secret_key is None
        # CredentialInstance should be set
        assert config._credential_inst is not None

    def test_cos_signing_does_not_emit_wire_debug(self, caplog):
        core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        core.get_credentials.return_value = pam_credential("sample-id", "sample-key", "sample-token")
        config = IDaaSPamTencentCloudCOSCredentialsProvider(core).get_cos_config("ap-guangzhou")
        with caplog.at_level("DEBUG", logger="qcloud_cos.cos_auth"):
            request = Request("GET", "https://cos.example/", auth=CosS3Auth(config)).prepare()
            getLogger("qcloud_cos.cos_auth").info("ordinary signer diagnostic")

        assert "Authorization" in request.headers
        assert caplog.messages == ["ordinary signer diagnostic"]

    def test_cos_config_token_reads_from_credential_instance(self):
        """config._token should dynamically read from CredentialInstance.token."""
        mock_core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        mock_credential = pam_credential(SAMPLE_SECRET_ID, SAMPLE_SECRET_KEY, SAMPLE_TOKEN)
        mock_core.get_credentials.return_value = mock_credential

        cos_provider = IDaaSPamTencentCloudCOSCredentialsProvider(mock_core)
        config = cos_provider.get_cos_config(region="ap-guangzhou")

        assert config._token == SAMPLE_TOKEN

    def test_cos_config_credential_auto_refresh(self):
        """When the underlying provider refreshes, the config should
        transparently pick up the new credentials."""
        mock_core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)

        cred_v1 = pam_credential("id-v1", "key-v1", "token-v1")
        cred_v2 = pam_credential("id-v2", "key-v2", "token-v2")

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

    def test_cos_accepts_standard_tencent_credential(self):
        class CustomCredentialsProvider(IDaaSPamTencentCloudCredentialsProvider):
            def __init__(self):
                pass

            def get_credentials(self) -> Credential:
                return Credential("custom-id", "custom-key", "custom-token")

        config = IDaaSPamTencentCloudCOSCredentialsProvider(CustomCredentialsProvider()).get_cos_config("ap-guangzhou")
        client = CosS3Client(config)
        response = MagicMock(status_code=200, content=b"<ListAllMyBucketsResult><Buckets/></ListAllMyBucketsResult>")
        with patch("requests.sessions.Session.request", return_value=response) as send:
            client.list_buckets()

        request = send.call_args.kwargs
        assert request["auth"]._secret_id == "custom-id"
        assert request["auth"]._secret_key == "custom-key"
        assert request["headers"]["x-cos-security-token"] == b"custom-token"

    def test_list_buckets_binds_signer_and_header_to_one_credential_generation(self):
        core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        first = pam_credential("id-v1", "key-v1", "token-v1")
        second = pam_credential("id-v2", "key-v2", "token-v2")
        core.get_credentials.return_value = first
        config = IDaaSPamTencentCloudCOSCredentialsProvider(core).get_cos_config("ap-guangzhou")
        client = CosS3Client(config)
        core.get_credentials.reset_mock()
        core.get_credentials.side_effect = [first, second]

        observed = []

        def send(method, url, **kwargs):
            auth = kwargs["auth"]
            token = kwargs["headers"]["x-cos-security-token"]
            if isinstance(token, bytes):
                token = token.decode()
            observed.append((auth._secret_id, auth._secret_key, token))
            return MagicMock(status_code=200, content=b"<ListAllMyBucketsResult><Buckets/></ListAllMyBucketsResult>")

        with patch("requests.sessions.Session.request", side_effect=send):
            client.list_buckets()
            client.list_buckets()
        assert observed == [("id-v1", "key-v1", "token-v1"), ("id-v2", "key-v2", "token-v2")]
        assert core.get_credentials.call_count == 2

    @pytest.mark.parametrize("preserve_wrapped", [True, False])
    def test_cos_keeps_signer_credentials_when_send_request_was_decorated_before_import(self, preserve_wrapped):
        original_send_request = CosS3Client.send_request

        def monitored_send_request(*args, **kwargs):
            return original_send_request(*args, **kwargs)

        if preserve_wrapped:
            monitored_send_request = wraps(original_send_request)(monitored_send_request)

        core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        first = pam_credential("id-v1", "key-v1", "token-v1")
        second = pam_credential("id-v2", "key-v2", "token-v2")
        core.get_credentials.return_value = first
        response = MagicMock(status_code=200, content=b"<ListAllMyBucketsResult><Buckets/></ListAllMyBucketsResult>")
        with patch.object(CosS3Client, "send_request", monitored_send_request):
            # Load a fresh copy while the method is wrapped without altering
            # the module shared by the rest of the test suite.
            spec = spec_from_file_location("monitored_cos_provider", cos_credentials_provider.__file__)
            adapter = module_from_spec(spec)
            spec.loader.exec_module(adapter)
            config = adapter.IDaaSPamTencentCloudCOSCredentialsProvider(core).get_cos_config("ap-guangzhou")
            client = CosS3Client(config)
            core.get_credentials.reset_mock()
            core.get_credentials.side_effect = [first, second, second]
            with patch("requests.sessions.Session.request", return_value=response) as send:
                client.list_buckets()

        request = send.call_args.kwargs
        assert request["auth"]._secret_id == "id-v1"
        assert request["auth"]._secret_key == "key-v1"
        assert request["headers"]["x-cos-security-token"] == b"token-v1"
        core.get_credentials.assert_called_once_with()

    def test_cos_client_override_can_read_current_token_before_sending(self):
        class CustomCosClient(CosS3Client):
            def send_request(self, *args, **options):
                self.preflight_token = self._conf._token
                return super().send_request(*args, **options)

        core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        first = pam_credential("id-v1", "key-v1", "token-v1")
        second = pam_credential("id-v2", "key-v2", "token-v2")
        core.get_credentials.return_value = first
        config = IDaaSPamTencentCloudCOSCredentialsProvider(core).get_cos_config("ap-guangzhou")
        client = CustomCosClient(config)
        core.get_credentials.reset_mock()
        core.get_credentials.side_effect = [first, second]
        response = MagicMock(status_code=200, content=b"<ListAllMyBucketsResult><Buckets/></ListAllMyBucketsResult>")

        with patch("requests.sessions.Session.request", return_value=response) as send:
            client.list_buckets()

        assert client.preflight_token == "token-v2"
        send.assert_called_once()
        request = send.call_args.kwargs
        assert request["auth"]._secret_id == "id-v1"
        assert request["auth"]._secret_key == "key-v1"
        assert request["headers"]["x-cos-security-token"] == b"token-v1"
        assert core.get_credentials.call_count == 2

    def test_cos_drops_snapshot_that_expires_before_header_is_built(self):
        core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        snapshot = pam_credential("old-id", "old-key", "old-token")
        core.get_credentials.return_value = snapshot
        config = IDaaSPamTencentCloudCOSCredentialsProvider(core).get_cos_config("ap-guangzhou")
        client = CosS3Client(config)
        signer = CosS3Auth(config)
        snapshot.pam_expires_at -= timedelta(minutes=10)
        core.get_credentials.return_value = pam_credential("new-id", "new-key", "new-token")

        with patch("requests.sessions.Session.request") as send:
            with pytest.raises(CredentialException, match="COS signing credential has expired"):
                client.send_request("GET", config.uri(), bucket=None, headers={}, auth=signer)
        send.assert_not_called()
        assert config._token == "new-token"

    @pytest.mark.skipif(not hasattr(CosS3Client, "create_session"), reason="COS SDK is older than CreateSession")
    def test_create_session_uses_fresh_signer_after_previous_request_expires(self):
        core = MagicMock(spec=IDaaSPamTencentCloudCredentialsProvider)
        first = pam_credential("id-v1", "key-v1", "token-v1")
        core.get_credentials.return_value = first
        config = IDaaSPamTencentCloudCOSCredentialsProvider(core).get_cos_config("ap-guangzhou")
        client = CosS3Client(config)
        list_response = MagicMock(
            status_code=200, content=b"<ListAllMyBucketsResult><Buckets/></ListAllMyBucketsResult>",
        )
        session_response = MagicMock(status_code=200, content=(
            b"<CreateSessionResult><Credentials><AccessKeyId>session-id</AccessKeyId>"
            b"<SecretAccessKey>session-key</SecretAccessKey><SessionToken>session-token</SessionToken>"
            b"<Expiration>2099-01-01T00:00:00Z</Expiration></Credentials></CreateSessionResult>"
        ))

        with patch("requests.sessions.Session.request", side_effect=[list_response, session_response]) as send:
            client.list_buckets()
            first.pam_expires_at -= timedelta(minutes=10)
            core.get_credentials.return_value = pam_credential("id-v2", "key-v2", "token-v2")
            session = client.create_session("demo-x--1250000000")

        assert session["Credentials"]["AccessKeyId"] == "session-id"
        request = send.call_args.kwargs
        assert request["auth"]._secret_id == "id-v2"
        assert request["auth"]._secret_key == "key-v2"
        assert request["headers"]["x-cos-security-token"] == b"token-v2"

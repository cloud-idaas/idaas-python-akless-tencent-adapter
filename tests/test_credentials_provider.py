"""Tests for IDaaSPamTencentCloudCredentialsProvider."""

import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest

from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import (
    IDaaSPamTencentCloudCredentialsProvider,
)
from cloud_idaas.core import ClientException, CredentialException, ServerException
from cloud_idaas.core.http.http_response import HttpResponse
from tests.conftest import (
    SAMPLE_EXPIRATION_DATETIME,
    SAMPLE_EXPIRATION_STR,
    SAMPLE_OIDC_TOKEN,
    SAMPLE_SECRET_ID,
    SAMPLE_SECRET_KEY,
    SAMPLE_TOKEN,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_provider(
    *,
    oidc_token_provider=None,
    developer_api_endpoint="https://pam.example.com",
    idaas_instance_id="test-instance-id",
    role_arn="test-role-arn",
    connect_timeout=None,
    read_timeout=None,
    duration_seconds=None,
    http_client=None,
):
    """Create a provider with sensible defaults for testing."""
    if oidc_token_provider is None:
        oidc_token_provider = MagicMock()
        oidc_token_provider.get_oidc_token.return_value = SAMPLE_OIDC_TOKEN
    return IDaaSPamTencentCloudCredentialsProvider(
        developer_api_endpoint=developer_api_endpoint,
        idaas_instance_id=idaas_instance_id,
        role_arn=role_arn,
        oidc_token_provider=oidc_token_provider,
        connect_timeout=connect_timeout,
        read_timeout=read_timeout,
        duration_seconds=duration_seconds,
        http_client=http_client,
    )


# ===========================================================================
# __init__ parameter validation tests
# ===========================================================================


@pytest.mark.parametrize("duration", [None, 900, 3600, 43200])
def test_duration_query(duration, sample_sts_response):
    client = MagicMock()
    provider = _build_provider(duration_seconds=duration, http_client=client)
    assert provider.is_async_credential_update_enabled()
    client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))
    provider._get_new_session_credentials()
    query = parse_qs(urlsplit(client.send.call_args.args[0].url).query)
    assert query["cloudAccountRoleExternalId"] == [provider.role_arn]
    assert query.get("durationSeconds") == (None if duration is None else [str(duration)])


@pytest.mark.parametrize("duration", [899, 43201, True, 900.5, "900"])
def test_invalid_duration(duration):
    with pytest.raises(ValueError, match="Session duration"):
        _build_provider(duration_seconds=duration)


def test_already_expired_pam_response_is_rejected(sample_sts_response):
    client = MagicMock()
    provider = _build_provider(http_client=client)
    credential = sample_sts_response["cloudAccountRoleAccessCredential"]
    credential["tencentCloudStsToken"]["expiration"] = "2000-01-01T00:00:00Z"
    client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))
    with pytest.raises(CredentialException, match="expired"):
        provider._get_new_session_credentials()
    assert provider.expiration is None


def test_envelope_expiry_drives_all_refresh_points(sample_sts_response):
    client = MagicMock()
    provider = _build_provider(http_client=client)
    now = datetime.now(timezone.utc)
    earlier = int((now + timedelta(minutes=15)).timestamp())
    sample_sts_response["cloudAccountRoleAccessCredential"]["accessCredentialExpiresAt"] = earlier
    client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))
    result = provider._get_new_session_credentials()
    expected = datetime.fromtimestamp(earlier, timezone.utc)
    assert result.expires_at == expected
    assert provider.expiration is None  # A fetch alone has not committed a credential.
    # Both points derive from the envelope even though the vendor timestamp is years away.
    assert abs(result.prefetch_time - (expected - (expected - now) / 3)) < timedelta(seconds=1)
    assert abs(result.stale_time - (expected - (expected - now) / 5)) < timedelta(seconds=1)


class TestCredentialsProviderInit:
    """Tests for __init__ parameter validation and defaults."""

    def test_empty_developer_api_endpoint_raises(self):
        with pytest.raises(ValueError, match="developer_api_endpoint"):
            _build_provider(developer_api_endpoint="")

    def test_empty_idaas_instance_id_raises(self):
        with pytest.raises(ValueError, match="idaas_instance_id"):
            _build_provider(idaas_instance_id="")

    def test_none_oidc_token_provider_without_env_raises(self):
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ValueError, match="oidc_token_provider"):
                IDaaSPamTencentCloudCredentialsProvider(
                    developer_api_endpoint="https://pam.example.com",
                    idaas_instance_id="inst-123",
                    oidc_token_provider=None,
                    role_arn="role-123",
                )

    def test_empty_role_arn_without_env_raises(self):
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ValueError, match="role_arn"):
                _build_provider(role_arn="")

    def test_keyword_only_params(self):
        """Constructor must use keyword-only arguments (bare ``*``)."""
        with pytest.raises(TypeError):
            IDaaSPamTencentCloudCredentialsProvider(
                "https://pam.example.com",
                "inst-123",
                MagicMock(),
                "role-123",
            )

    def test_role_arn_falls_back_to_environment_variable(self):
        with patch.dict(os.environ, {"TENCENT_CLOUD_ROLE_ARN": "env-role"}):
            provider = IDaaSPamTencentCloudCredentialsProvider(
                developer_api_endpoint="https://pam.example.com",
                idaas_instance_id="inst-123",
                oidc_token_provider=MagicMock(),
            )
            assert provider.role_arn == "env-role"

    def test_explicit_role_arn_takes_precedence(self):
        with patch.dict(os.environ, {"TENCENT_CLOUD_ROLE_ARN": "env-role"}):
            provider = _build_provider(role_arn="explicit-role")
            assert provider.role_arn == "explicit-role"

    def test_default_connect_timeout(self):
        provider = _build_provider()
        assert provider.connect_timeout == 5000

    def test_default_read_timeout(self):
        provider = _build_provider()
        assert provider.read_timeout == 10000

    def test_custom_timeouts(self):
        provider = _build_provider(connect_timeout=3000, read_timeout=6000)
        assert provider.connect_timeout == 3000
        assert provider.read_timeout == 6000

    @patch("cloud_idaas.adapter.tencentcloud.pam.credentials_provider.FileOidcTokenProvider")
    def test_oidc_token_provider_falls_back_to_file_provider(self, mock_file_provider_cls):
        with patch.dict(os.environ, {"TENCENT_CLOUD_OIDC_TOKEN_FILE": "/tmp/token"}):
            IDaaSPamTencentCloudCredentialsProvider(
                developer_api_endpoint="https://pam.example.com",
                idaas_instance_id="inst-123",
                role_arn="role-123",
            )
            mock_file_provider_cls.assert_called_once_with("/tmp/token")

    def test_developer_api_path_contains_instance_id(self):
        provider = _build_provider(idaas_instance_id="my-instance")
        assert "my-instance" in provider.developer_api_path


# ===========================================================================
# _get_new_session_credentials success path tests
# ===========================================================================


class TestCredentialsProviderSuccessPath:
    """Tests for successful STS credential retrieval."""

    def test_successful_credential_retrieval(self, mock_oidc_token_provider, sample_sts_response):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))

        result = provider._get_new_session_credentials()

        assert result.value.secretId == SAMPLE_SECRET_ID
        assert result.value.secretKey == SAMPLE_SECRET_KEY
        assert result.value.token == SAMPLE_TOKEN

    def test_stale_and_prefetch_time(self, mock_oidc_token_provider, sample_sts_response):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))

        result = provider._get_new_session_credentials()

        assert result.stale_time is not None
        assert result.prefetch_time is not None
        assert result.prefetch_time < result.stale_time
        assert result.stale_time < SAMPLE_EXPIRATION_DATETIME

    def test_oidc_token_is_sent_in_authorization_header(self, mock_oidc_token_provider, sample_sts_response):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))

        provider._get_new_session_credentials()

        sent_request = mock_client.send.call_args[0][0]
        auth_header = sent_request.headers.get("Authorization", [""])[0]
        assert SAMPLE_OIDC_TOKEN in auth_header
        assert auth_header.startswith("Bearer ")

    def test_request_url_contains_instance_id_and_role_arn(self, mock_oidc_token_provider, sample_sts_response):
        mock_client = MagicMock()
        provider = _build_provider(
            oidc_token_provider=mock_oidc_token_provider,
            idaas_instance_id="inst-123",
            role_arn="role-456",
            http_client=mock_client,
        )
        mock_client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))

        provider._get_new_session_credentials()

        sent_request = mock_client.send.call_args[0][0]
        assert "inst-123" in sent_request.url
        assert "cloudAccountRoleExternalId" in sent_request.url
        assert "role-456" in sent_request.url

    def test_url_with_https_endpoint(self, mock_oidc_token_provider, sample_sts_response):
        mock_client = MagicMock()
        provider = _build_provider(
            oidc_token_provider=mock_oidc_token_provider,
            developer_api_endpoint="https://api.example.com",
            http_client=mock_client,
        )
        mock_client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))

        provider._get_new_session_credentials()

        sent_request = mock_client.send.call_args[0][0]
        assert sent_request.url.startswith("https://api.example.com")
        assert "https://https://" not in sent_request.url

    def test_url_with_bare_endpoint(self, mock_oidc_token_provider, sample_sts_response):
        mock_client = MagicMock()
        provider = _build_provider(
            oidc_token_provider=mock_oidc_token_provider,
            developer_api_endpoint="api.example.com",
            http_client=mock_client,
        )
        mock_client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))

        provider._get_new_session_credentials()

        sent_request = mock_client.send.call_args[0][0]
        assert sent_request.url.startswith("https://api.example.com")


# ===========================================================================
# _get_new_session_credentials error path tests
# ===========================================================================


class TestCredentialsProviderErrorPaths:
    """Tests for error handling in credential retrieval."""

    def test_non_json_response_raises_credential_exception(self, mock_oidc_token_provider):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(body="not-valid-json")

        with pytest.raises(CredentialException):
            provider._get_new_session_credentials()

    def test_missing_top_level_key_raises_credential_exception(self, mock_oidc_token_provider):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(body=json.dumps({"someOtherKey": {}}))

        with pytest.raises(CredentialException):
            provider._get_new_session_credentials()

    def test_missing_sts_token_key_raises_credential_exception(self, mock_oidc_token_provider):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(
            body=json.dumps({"cloudAccountRoleAccessCredential": {"otherField": "value"}})
        )

        with pytest.raises(CredentialException):
            provider._get_new_session_credentials()

    def test_missing_secret_id_raises_credential_exception(self, mock_oidc_token_provider):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        response_data = {
            "cloudAccountRoleAccessCredential": {
                "tencentCloudStsToken": {
                    "tmpSecretKey": "secret",
                    "token": "token",
                    "expiration": SAMPLE_EXPIRATION_STR,
                }
            }
        }
        mock_client.send.return_value = MagicMock(body=json.dumps(response_data))

        with pytest.raises(CredentialException):
            provider._get_new_session_credentials()

    def test_missing_secret_key_raises_credential_exception(self, mock_oidc_token_provider):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        response_data = {
            "cloudAccountRoleAccessCredential": {
                "tencentCloudStsToken": {
                    "tmpSecretId": "key-id",
                    "token": "token",
                    "expiration": SAMPLE_EXPIRATION_STR,
                }
            }
        }
        mock_client.send.return_value = MagicMock(body=json.dumps(response_data))

        with pytest.raises(CredentialException):
            provider._get_new_session_credentials()

    def test_missing_token_raises_credential_exception(self, mock_oidc_token_provider):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        response_data = {
            "cloudAccountRoleAccessCredential": {
                "tencentCloudStsToken": {
                    "tmpSecretId": "key-id",
                    "tmpSecretKey": "secret",
                    "expiration": SAMPLE_EXPIRATION_STR,
                }
            }
        }
        mock_client.send.return_value = MagicMock(body=json.dumps(response_data))

        with pytest.raises(CredentialException):
            provider._get_new_session_credentials()

    def test_empty_response_body_raises_credential_exception(self, mock_oidc_token_provider):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(body="")

        with pytest.raises(CredentialException):
            provider._get_new_session_credentials()

    def test_null_response_map_raises_credential_exception(self, mock_oidc_token_provider):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(body="null")

        with pytest.raises(CredentialException):
            provider._get_new_session_credentials()


# ===========================================================================
# Provider properties tests
# ===========================================================================


class TestCredentialsProviderProperties:
    """Tests for provider property accessors."""

    def test_provider_name_returns_oidc_role_arn(self):
        provider = _build_provider()
        assert provider.provider_name == "oidc_role_arn"

    def test_oidc_token_updated_after_retrieval(self, mock_oidc_token_provider, sample_sts_response):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))

        assert provider.oidc_token is None
        cache = provider.get_cached_result_supplier()
        cache._value_supplier = lambda: provider._get_new_session_credentials()
        provider.get_credentials()
        assert provider.oidc_token == SAMPLE_OIDC_TOKEN

    def test_expiration_updated_after_retrieval(self, mock_oidc_token_provider, sample_sts_response):
        mock_client = MagicMock()
        provider = _build_provider(oidc_token_provider=mock_oidc_token_provider, http_client=mock_client)
        mock_client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))

        assert provider.expiration is None
        cache = provider.get_cached_result_supplier()
        cache._value_supplier = lambda: provider._get_new_session_credentials()
        provider.get_credentials()
        assert provider.expiration == SAMPLE_EXPIRATION_DATETIME


def test_existing_tencent_cloud_client_signs_each_request_with_one_credential_generation():
    from tencentcloud.common.common_client import CommonClient
    from tencentcloud.common.credential import Credential
    from tencentcloud.common.http.request import RequestInternal

    def sign(client):
        request = RequestInternal(method="POST", uri="/")
        with patch("tencentcloud.common.abstract_client.time.time", return_value=1800000000):
            client._build_req_inter("DescribeInstances", {}, request)
        return request.header["Authorization"], request.header["X-TC-Token"]

    provider = _build_provider()
    first = Credential("first-id", "first-key", "first-token")
    second = Credential("second-id", "second-key", "second-token")
    client = CommonClient("cvm", "2017-03-12", provider.get_sdk_credential(), "ap-guangzhou")
    with patch.object(provider, "get_credentials", side_effect=[first, second, second, second, second]) as get:
        for generation, snapshot in enumerate((first, second), start=1):
            expected = CommonClient("cvm", "2017-03-12", snapshot, "ap-guangzhou")
            assert sign(client) == sign(expected)
            assert get.call_count == generation


def test_nested_tencent_expiration_can_be_the_earliest(sample_sts_response):
    payload = sample_sts_response["cloudAccountRoleAccessCredential"]
    payload["accessCredentialExpiresAt"] = int(SAMPLE_EXPIRATION_DATETIME.timestamp()) - 10
    timestamp = int(SAMPLE_EXPIRATION_DATETIME.timestamp()) - 20
    payload["tencentCloudStsToken"]["expiredTime"] = timestamp
    client = MagicMock()
    client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))
    refreshed = _build_provider(http_client=client)._get_new_session_credentials()
    assert refreshed.expires_at == datetime.fromtimestamp(timestamp, timezone.utc)


@pytest.mark.parametrize("injected", [False, True])
@pytest.mark.parametrize(
    "status, body, expected_type, expected_code",
    [(400, b"", ClientException, "HTTP_400"), (502, b"synthetic opaque response", ServerException, "HTTP_502")],
)
def test_http_error_without_business_code_preserves_metadata(
    status, body, expected_type, expected_code, injected, monkeypatch
):
    headers = {"X-Acs-RequestId": "req-text-failure", "Content-Type": "text/plain; charset=utf-8"}
    if injected:
        client = MagicMock()
        response = HttpResponse(status, body)
        response.headers = headers
        client.send.return_value = response
    else:
        raw_response = MagicMock(status=status, headers=headers, data=body)
        monkeypatch.setattr("urllib3.PoolManager.request", MagicMock(return_value=raw_response))
        client = None

    with _build_provider(http_client=client) as provider, pytest.raises(expected_type) as caught:
        provider.get_credentials()

    error = caught.value
    assert (error.status_code, error.error_code, error.request_id) == (
        status,
        expected_code,
        "req-text-failure",
    )
    assert "synthetic opaque response" not in str(error)
    assert error.cause is error.__cause__
    assert error.__context__ is None


@pytest.mark.parametrize("status,exception_type", [(403, ClientException), (503, ServerException)])
def test_public_error_preserves_service_diagnostics(status, exception_type, monkeypatch):
    from cloud_idaas.adapter.tencentcloud.pam._pam_response import PamHttpClient
    _retry_hint = pytest.importorskip("cloud_idaas.core.http._retry_hint")

    monkeypatch.setattr(_retry_hint.time, "monotonic", lambda: 100.0)

    provider = _build_provider()
    client = PamHttpClient()
    raw_response = MagicMock(
        status=status,
        headers={"X-Acs-RequestId": "req-role-failure", "Retry-After": "120"},
        data=json.dumps(
            {
                "errorCode": "RoleUnavailable",
                "errorDescription": "Cloud role temporarily unavailable, tmpSecretKey=offline-example",
            }
        ).encode(),
    )
    monkeypatch.setattr(client._http, "request", MagicMock(return_value=raw_response))
    monkeypatch.setattr("cloud_idaas.adapter.tencentcloud.pam.credentials_provider.PamHttpClient", lambda **_: client)
    with pytest.raises(exception_type) as caught:
        provider.get_credentials()
    error = caught.value
    if status == 503:
        assert error._retry_hint.not_before == 220
        assert error._cooling_down.until == 160
    else:
        assert not hasattr(error, "_retry_hint")
    assert (error.status_code, error.error_code, error.request_id) == (
        status,
        "RoleUnavailable",
        "req-role-failure",
    )
    assert "Cloud role temporarily unavailable" in error.error_message
    assert "offline-example" not in error.error_message
    assert error.cause is error.__cause__
    assert error.__context__ is None


def test_invalid_credential_keeps_body_request_id_and_omits_response(sample_sts_response):
    client = MagicMock()
    provider = _build_provider(http_client=client)
    sample_sts_response["requestId"] = "req-invalid-credential"
    credential = sample_sts_response["cloudAccountRoleAccessCredential"]
    vendor_sts = next(value for value in credential.values() if isinstance(value, dict))
    vendor_sts["expiration"] = "invalid"
    vendor_sts["extra"] = "offline-private-response"
    client.send.return_value = MagicMock(status_code=200, body=json.dumps(sample_sts_response))
    with pytest.raises(CredentialException) as caught:
        provider._get_new_session_credentials()
    error = caught.value
    assert (error.status_code, error.error_code, error.request_id) == (
        200,
        "InvalidExpiration",
        "req-invalid-credential",
    )
    assert "offline-private-response" not in str(error)


def test_factory_accepts_explicit_config_and_strict_refresh(monkeypatch):
    from cloud_idaas.adapter.tencentcloud.pam.credential_factory import IDaaSPamAklessCredentialFactory
    from cloud_idaas.core import IDaaSCredentialProviderFactory
    from cloud_idaas.core.cache import StaleValueBehavior

    factory_reads = MagicMock(side_effect=AssertionError("unexpected use of global configuration"))
    for getter in ("get_developer_api_endpoint", "get_idaas_instance_id", "get_idaas_credential_provider"):
        monkeypatch.setattr(IDaaSCredentialProviderFactory, getter, factory_reads)
    source = MagicMock()
    create = IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider
    with pytest.raises(ValueError, match="HTTPS"):
        create(
            "role",
            developer_api_endpoint="http://pam.example.com",
            idaas_instance_id="test-instance",
            oidc_token_provider=source,
        )
    provider = create(
        "role",
        developer_api_endpoint="https://pam.example.com",
        idaas_instance_id="test-instance",
        oidc_token_provider=source,
        stale_value_behavior=StaleValueBehavior.STRICT,
    )
    supplier = provider.get_cached_result_supplier()
    assert supplier._stale_value_behavior is StaleValueBehavior.STRICT
    assert supplier._share_refresh
    factory_reads.assert_not_called()
    source.get_oidc_token.assert_not_called()

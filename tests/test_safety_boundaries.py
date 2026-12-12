"""Synthetic regressions for untrusted PAM boundaries and hard deadlines."""

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from cloud_idaas.core import ConcurrentOperationException, CredentialException, IDaaSException, RefreshResult
from tests.test_credentials_provider import _build_provider


@pytest.mark.parametrize(
    "endpoint, prefix",
    [
        ("pam.validation.invalid:8443", "https://pam.validation.invalid:8443/"),
        ("https://pam.validation.invalid:8443/", "https://pam.validation.invalid:8443/"),
    ],
)
def test_endpoint_forms_preserve_scheme_and_port(endpoint, prefix, sample_sts_response):
    client = MagicMock()
    provider = _build_provider(developer_api_endpoint=endpoint, http_client=client)
    client.send.return_value.status_code = 200
    client.send.return_value.body = json.dumps(sample_sts_response)
    provider._get_new_session_credentials()
    assert client.send.call_args.args[0].url.startswith(prefix + "v2/")


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://pam.validation.invalid/",
        "ftp://pam.invalid",
        "https://pam.invalid/path",
        "https://u:p@pam.invalid",
        "pam.invalid?x=1",
    ],
)
def test_invalid_endpoint_is_rejected_before_transport(endpoint):
    with pytest.raises(ValueError):
        _build_provider(developer_api_endpoint=endpoint)


@pytest.mark.parametrize("token", [None, "", "  ", 7])
def test_nonblank_oidc_required_before_send(token):
    client = MagicMock()
    provider = _build_provider(http_client=client)
    provider._oidc_token_provider.get_oidc_token.return_value = token
    with pytest.raises(IDaaSException) as failure:
        provider._get_new_session_credentials()
    assert failure.value.__cause__ is None and failure.value.__context__ is None
    client.send.assert_not_called()


@pytest.mark.parametrize("field", ["tmpSecretId", "tmpSecretKey", "token"])
@pytest.mark.parametrize("value", [None, "", " ", 7])
def test_nonblank_sts_fields_required(field, value, sample_sts_response):
    sample_sts_response["cloudAccountRoleAccessCredential"]["tencentCloudStsToken"][field] = value
    client = MagicMock()
    client.send.return_value.status_code = 200
    client.send.return_value.body = json.dumps(sample_sts_response)
    with pytest.raises(CredentialException):
        _build_provider(http_client=client)._get_new_session_credentials()


@pytest.mark.parametrize(
    "body", ["private-invalid-json", "null", "[]", "7", '{"cloudAccountRoleAccessCredential": "private-body"}']
)
def test_raw_response_errors_do_not_retain_context_or_payload(body, caplog):
    client = MagicMock()
    client.send.return_value.status_code = 200
    client.send.return_value.body = body
    with pytest.raises(CredentialException) as failure:
        _build_provider(http_client=client)._get_new_session_credentials()
    assert "private" not in str(failure.value) + caplog.text
    assert failure.value.__cause__ is None and failure.value.__context__ is None


@pytest.mark.parametrize("source", ["transport", "oidc"])
def test_transport_and_token_provider_errors_are_sanitized(source, caplog):
    client = MagicMock()
    provider = _build_provider(http_client=client)
    target = client.send if source == "transport" else provider._oidc_token_provider.get_oidc_token
    target.side_effect = OSError("offline-private-secret")
    with pytest.raises(IDaaSException) as failure:
        provider._get_new_session_credentials()
    assert "offline-private-secret" not in str(failure.value) + caplog.text
    assert failure.value.__cause__ is None and failure.value.__context__ is None


@pytest.mark.parametrize("earliest", ["outer", "unix", "iso"])
def test_earliest_deadline_is_bound_to_same_cache_item(earliest, sample_sts_response):
    now = datetime.now(timezone.utc)
    first = int((now + timedelta(hours=1)).timestamp())
    later = first + 3600
    value = sample_sts_response["cloudAccountRoleAccessCredential"]
    value["accessCredentialExpiresAt"] = first if earliest == "outer" else later
    value["tencentCloudStsToken"]["expiredTime"] = first if earliest == "unix" else later
    value["tencentCloudStsToken"]["expiration"] = datetime.fromtimestamp(
        first if earliest == "iso" else later, timezone.utc
    ).isoformat()
    client = MagicMock()
    client.send.return_value.status_code = 200
    client.send.return_value.body = json.dumps(sample_sts_response)
    result = _build_provider(http_client=client)._get_new_session_credentials()
    assert result.expires_at == datetime.fromtimestamp(first, timezone.utc)
    assert now < result.prefetch_time < result.stale_time < result.expires_at


@pytest.mark.parametrize("source", ["outer", "unix", "iso"])
@pytest.mark.parametrize("deadline", [0, -1, True, None, "invalid", 946684800])
def test_any_explicit_invalid_or_expired_deadline_fails(source, deadline, sample_sts_response):
    value = sample_sts_response["cloudAccountRoleAccessCredential"]
    if source == "outer":
        value["accessCredentialExpiresAt"] = deadline
    else:
        value["tencentCloudStsToken"]["expiredTime" if source == "unix" else "expiration"] = deadline
    client = MagicMock()
    client.send.return_value.status_code = 200
    client.send.return_value.body = json.dumps(sample_sts_response)
    with pytest.raises(CredentialException):
        _build_provider(http_client=client)._get_new_session_credentials()


def test_unix_only_deadline_does_not_require_optional_iso(sample_sts_response):
    value = sample_sts_response["cloudAccountRoleAccessCredential"]["tencentCloudStsToken"]
    del value["expiration"]
    value["expiredTime"] = 4070908800
    client = MagicMock()
    client.send.return_value.status_code = 200
    client.send.return_value.body = json.dumps(sample_sts_response)
    with pytest.raises(CredentialException):
        _build_provider(http_client=client)._get_new_session_credentials()


def test_credential_without_any_deadline_fails(sample_sts_response):
    del sample_sts_response["cloudAccountRoleAccessCredential"]["tencentCloudStsToken"]["expiration"]
    client = MagicMock()
    client.send.return_value.status_code = 200
    client.send.return_value.body = json.dumps(sample_sts_response)
    with pytest.raises(CredentialException):
        _build_provider(http_client=client)._get_new_session_credentials()


def test_public_get_credentials_uses_real_refresh_and_hard_deadline(sample_sts_response):
    provider = _build_provider()
    client = MagicMock()
    client.send.return_value.status_code = 200
    client.send.return_value.body = json.dumps(sample_sts_response)
    with patch("cloud_idaas.adapter.tencentcloud.pam.credentials_provider.PamHttpClient", return_value=client):
        first = provider.get_credentials()
        assert provider.get_credentials() is first
    assert client.send.call_count == 1
    assert provider.get_cached_result_supplier()._cached_value.expires_at == provider.expiration


def test_public_get_rejects_hard_expiry_after_follower_timeout(mock_credential):
    from concurrent.futures import Future

    provider = _build_provider()
    cache = provider.get_cached_result_supplier()
    now = datetime.now(timezone.utc)
    deadline = now + timedelta(seconds=1)
    cache._clock = lambda: now
    cache._cached_value = RefreshResult(mock_credential, deadline, deadline, deadline)
    assert provider.get_credentials() is mock_credential
    # A newer mutable informational field cannot extend the old cache snapshot.
    provider._expiration = deadline + timedelta(days=1)
    now = deadline
    flight = Future()
    refresh = getattr(cache, "_refresh_coordinator", None) or cache
    refresh._flight = flight
    cache._shared_refresh_wait = timedelta(0)
    with pytest.raises(CredentialException) as failure:
        provider.get_credentials()
    assert not flight.done()
    assert isinstance(failure.value.cause, ConcurrentOperationException)
    assert failure.value.cause.error_code == "RefreshTimeout"
    assert failure.value.__cause__ is failure.value.cause
    assert failure.value.__context__ is None and failure.value.cause.__context__ is None


def test_public_cache_refresh_failure_has_safe_context():
    provider = _build_provider()
    provider.get_cached_result_supplier()._value_supplier = MagicMock(side_effect=OSError("private-cache-secret"))
    with pytest.raises(CredentialException) as failure:
        provider.get_credentials()
    assert "private-cache-secret" not in str(failure.value)
    assert failure.value.__cause__ is None and failure.value.__context__ is None

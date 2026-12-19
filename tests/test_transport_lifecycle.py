"""HTTP configuration, request admission, and owned transport lifetime contracts."""

import json
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from cloud_idaas.adapter.tencentcloud.pam._pam_response import PamHttpClient
from cloud_idaas.adapter.tencentcloud.pam.cos_credentials_provider import IDaaSPamTencentCloudCOSCredentialsProvider
from cloud_idaas.adapter.tencentcloud.pam.credential_factory import IDaaSPamAklessCredentialFactory
from cloud_idaas.adapter.tencentcloud.pam.credentials_provider import IDaaSPamTencentCloudCredentialsProvider
from cloud_idaas.core import (
    ClientException,
    ConcurrentOperationException,
    ConfigException,
    CredentialException,
    HttpException,
    IDaaSCredentialProviderFactory,
    ServerException,
)
from cloud_idaas.core.config.http_configuration import HttpConfiguration
from cloud_idaas.core.config.idaas_client_config import IDaaSClientConfig
from cloud_idaas.core.constants import ErrorCode
from cloud_idaas.core.http.default_http_client import HttpClientFactory
from cloud_idaas.core.http.http_request import HttpRequest
from cloud_idaas.core.http.http_response import HttpResponse

PROVIDER_MODULE = "cloud_idaas.adapter.tencentcloud.pam.credentials_provider"


@pytest.fixture(autouse=True)
def isolated_proxy_environment(monkeypatch):
    for key in (
        "IDAAS_USE_HTTPS_PROXY",
        "idaas_use_https_proxy",
        "USE_HTTPS_PROXY",
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
    ):
        monkeypatch.delenv(key, raising=False)
    HttpClientFactory.reset()
    yield
    HttpClientFactory.reset()


def make_provider(**options):
    source = Mock()
    source.get_oidc_token.return_value = "synthetic-oidc-token"
    parameters = {
        "developer_api_endpoint": "https://pam.example.invalid",
        "idaas_instance_id": "idaas-test",
        "role_arn": "test-role",
        "oidc_token_provider": source,
        "async_credential_update_enabled": False,
    }
    parameters.update(options)
    return IDaaSPamTencentCloudCredentialsProvider(**parameters)


@pytest.fixture
def transport(sample_sts_response):
    client = Mock(spec=["send", "close"])
    client.send.return_value = HttpResponse(200, json.dumps(sample_sts_response))
    return client


def test_owned_transport_is_lazy_reused_and_closed_once(monkeypatch, transport):
    create = Mock(return_value=transport)
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", create)
    provider = make_provider()
    create.assert_not_called()
    with provider:
        provider._refresh_credential()
        provider._refresh_credential()
        assert transport.send.call_count == 2
        create.assert_called_once()
        assert create.call_args.kwargs["connect_timeout"] == 5000
        assert create.call_args.kwargs["read_timeout"] == 10000
        assert create.call_args.kwargs["unsafe_ignore_ssl_cert"] is False
    provider.close()
    transport.close.assert_called_once_with()
    with pytest.raises(CredentialException, match="CredentialProviderClosed"):
        provider.get_credentials()


def test_configuration_is_copied_and_explicit_timeout_wins(monkeypatch, transport):
    configuration = HttpConfiguration()
    configuration.connect_timeout = 2500
    configuration.read_timeout = 3500
    configuration.unsafe_ignore_ssl_cert = True
    configuration.use_https_proxy = True
    configuration.https_proxy = "http://proxy.example.invalid:3128"
    configuration.user_agent_application_name = "tencent-app"
    create = Mock(return_value=transport)
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", create)
    with make_provider(http_configuration=configuration, read_timeout=4000) as provider:
        configuration.connect_timeout = 6000
        configuration.user_agent_application_name = "changed-app"
        provider.get_credentials()
        create.assert_called_once()
        assert create.call_args.kwargs["connect_timeout"] == 2500
        assert create.call_args.kwargs["read_timeout"] == 4000
        assert create.call_args.kwargs["unsafe_ignore_ssl_cert"] is True
        user_agent = transport.send.call_args.args[0].headers["User-Agent"][0]
        assert user_agent.startswith("idaas-python-akless-tencent-adapter/")
        assert " idaas-python-core-sdk/" in user_agent
        assert "app/tencent-app" in user_agent
        assert "changed-app" not in user_agent


def test_timeout_changes_replace_transport_on_next_refresh(monkeypatch, transport):
    replacement = Mock(spec=["send", "close"])
    replacement.send.return_value = transport.send.return_value
    create = Mock(side_effect=[transport, replacement])
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", create)
    with make_provider() as provider:
        provider._refresh_credential()
        provider.connect_timeout = 2500
        provider.read_timeout = 3500
        transport.close.assert_not_called()
        provider._refresh_credential()
        transport.close.assert_called_once_with()
        assert create.call_args.kwargs["connect_timeout"] == 2500
        assert create.call_args.kwargs["read_timeout"] == 3500
        provider._refresh_credential()
        assert create.call_count == 2
    replacement.close.assert_called_once_with()


def test_failed_replacement_keeps_old_transport_owned_until_close(monkeypatch, transport):
    create = Mock(side_effect=[transport, ConfigException("InvalidHttpConfiguration", "synthetic build failure")])
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", create)
    provider = make_provider()
    provider._refresh_credential()
    provider.connect_timeout = 2500
    with pytest.raises(ConfigException):
        provider._refresh_credential()
    assert transport.send.call_count == 1
    transport.close.assert_not_called()
    provider.close()
    transport.close.assert_called_once_with()


def test_injected_transport_and_source_remain_caller_owned(transport):
    source = Mock()
    source.get_oidc_token.return_value = "synthetic-oidc-token"
    with make_provider(http_client=transport, oidc_token_provider=source) as provider:
        provider.get_credentials()
    transport.close.assert_not_called()
    source.close.assert_not_called()
    user_agent = transport.send.call_args.args[0].headers["User-Agent"][0]
    assert user_agent.startswith("idaas-python-akless-tencent-adapter/")
    assert " idaas-python-core-sdk/" in user_agent


@pytest.mark.parametrize("field", ["connect_timeout", "read_timeout"])
def test_injected_transport_rejects_explicit_timeout_overrides(transport, field):
    with pytest.raises(ConfigException, match="ConflictingHttpConfiguration"):
        make_provider(http_client=transport, **{field: 2500})
    with make_provider(http_client=transport) as provider:
        with pytest.raises(ConfigException, match="ConflictingHttpConfiguration"):
            setattr(provider, field, 2500)


@pytest.mark.parametrize("options", [{"http_configuration": {}}, {"http_client": object()}])
def test_invalid_transport_configuration_is_rejected(options):
    with pytest.raises(ConfigException):
        make_provider(**options)


def test_invalid_timeout_update_keeps_previous_configuration():
    with make_provider() as provider:
        with pytest.raises(ConfigException):
            provider.connect_timeout = 1
        assert provider.connect_timeout == 5000
    with pytest.raises(CredentialException, match="CredentialProviderClosed"):
        provider.read_timeout = 3500


def test_close_during_token_acquisition_prevents_pam_admission(transport):
    entered = threading.Event()
    resume = threading.Event()
    source = Mock()

    def read_token():
        entered.set()
        assert resume.wait(5)
        return "synthetic-oidc-token"

    source.get_oidc_token.side_effect = read_token
    provider = make_provider(http_client=transport, oidc_token_provider=source)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(provider.get_credentials)
        try:
            assert entered.wait(5)
            provider.close()
        finally:
            resume.set()
        with pytest.raises(CredentialException, match="CredentialProviderClosed"):
            future.result(timeout=5)
    transport.send.assert_not_called()
    transport.close.assert_not_called()
    assert provider.oidc_token is None


@pytest.mark.parametrize("fails", [False, True])
def test_close_during_owned_send_defers_release_and_rejects_result(monkeypatch, transport, fails):
    entered = threading.Event()
    resume = threading.Event()
    response = transport.send.return_value

    def send(request):
        entered.set()
        assert resume.wait(5)
        if fails:
            raise OSError("synthetic-private-transport-detail")
        return response

    transport.send.side_effect = send
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", Mock(return_value=transport))
    provider = make_provider()
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(provider.get_credentials)
        try:
            assert entered.wait(5)
            provider.close()
            provider.close()
            transport.close.assert_not_called()
        finally:
            resume.set()
        with pytest.raises(CredentialException, match="CredentialProviderClosed"):
            future.result(timeout=5)
    transport.close.assert_called_once_with()
    assert provider.expiration is None


def test_timeout_rotation_keeps_inflight_pool_alive(monkeypatch, transport):
    entered = threading.Event()
    resume = threading.Event()
    replacement = Mock(spec=["send", "close"])
    response = replacement.send.return_value = transport.send.return_value

    def send(request):
        entered.set()
        assert resume.wait(5)
        return response

    transport.send.side_effect = send
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", Mock(side_effect=[transport, replacement]))
    with make_provider() as provider:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first = executor.submit(provider._refresh_credential)
            try:
                assert entered.wait(5)
                provider.read_timeout = 3500
                second = provider._refresh_credential()
                assert second.value.secretId
                transport.close.assert_not_called()
            finally:
                resume.set()
            assert first.result(timeout=5).value.secretId
        transport.close.assert_called_once_with()
        replacement.close.assert_not_called()
    replacement.close.assert_called_once_with()


def test_close_after_cache_read_rejects_delivery(monkeypatch, transport):
    provider = make_provider(http_client=transport)
    credential = provider.get_credentials()

    def cached(cache):
        provider.close()
        return credential

    monkeypatch.setattr(f"{PROVIDER_MODULE}.get_cached_credential", cached)
    with pytest.raises(CredentialException, match="CredentialProviderClosed"):
        provider.get_credentials()


@pytest.mark.parametrize("delivery_offset_ms", [-1, 0, 1])
def test_public_delivery_rechecks_hard_expiry_after_waiting_for_lifecycle_lock(
    monkeypatch, transport, sample_sts_response, delivery_offset_ms
):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    deadline = now + timedelta(minutes=15)
    sample_sts_response["cloudAccountRoleAccessCredential"]["tencentCloudStsToken"]["expiration"] = deadline.isoformat()
    transport.send.side_effect = [HttpResponse(200, json.dumps(sample_sts_response)), HttpResponse(503, "{}")]
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", Mock(return_value=transport))
    clock = Mock(wraps=datetime)
    clock.now.side_effect = lambda tz: now
    monkeypatch.setattr(f"{PROVIDER_MODULE}.datetime", clock)
    cache_checked = threading.Event()
    resume_reader = threading.Event()
    delivery_waiting = threading.Event()

    with make_provider() as provider, ThreadPoolExecutor(max_workers=1) as executor:
        cache = provider.get_cached_result_supplier()
        monkeypatch.setattr(cache, "_clock", lambda: now)
        original = provider.get_credentials()
        assert original.pam_expires_at == deadline
        now = deadline - timedelta(milliseconds=10)
        read_cache = cache.get
        lifecycle_lock = provider._lifecycle_lock

        def pause_after_cache_read():
            snapshot = read_cache()
            assert snapshot is original and now < snapshot.pam_expires_at
            cache_checked.set()
            assert resume_reader.wait(5)
            return snapshot

        class ObservedLifecycleLock:
            def __enter__(self):
                if cache_checked.is_set():
                    delivery_waiting.set()
                lifecycle_lock.acquire()

            def __exit__(self, *args):
                lifecycle_lock.release()

        monkeypatch.setattr(cache, "get", pause_after_cache_read)
        monkeypatch.setattr(provider, "_lifecycle_lock", ObservedLifecycleLock())
        future = executor.submit(provider.get_credentials)
        try:
            assert cache_checked.wait(5)
            with lifecycle_lock:
                resume_reader.set()
                assert delivery_waiting.wait(5)
                assert not future.done()
                now = deadline + timedelta(milliseconds=delivery_offset_ms)
        finally:
            resume_reader.set()

        if delivery_offset_ms < 0:
            assert future.result(timeout=5) is original
        else:
            with pytest.raises(CredentialException) as caught:
                future.result(timeout=5)
            assert caught.value.error_code == "ExpiredCredential"

    assert transport.send.call_count == 2


def test_background_prefetch_releases_owned_transport_after_close(monkeypatch, transport):
    entered = threading.Event()
    resume = threading.Event()
    released = threading.Event()
    response = transport.send.return_value
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", Mock(return_value=transport))
    provider = make_provider(async_credential_update_enabled=True)
    cached = provider.get_credentials()
    cache = provider.get_cached_result_supplier()
    prefetch = cache._cached_value.prefetch_time + timedelta(seconds=1)
    cache._clock = lambda: prefetch

    def send(request):
        entered.set()
        assert resume.wait(5)
        return response

    transport.send.side_effect = send
    transport.close.side_effect = released.set
    try:
        assert provider.get_credentials() is cached
        assert entered.wait(5)
        provider.close()
        transport.close.assert_not_called()
    finally:
        resume.set()
        provider.close()
    assert released.wait(5)
    transport.close.assert_called_once_with()
    with pytest.raises(CredentialException, match="CredentialProviderClosed"):
        provider.get_credentials()


def test_providers_keep_transport_configuration_and_lifetime_independent(monkeypatch, transport):
    other = Mock(spec=["send", "close"])
    other.send.return_value = transport.send.return_value
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", Mock(side_effect=[transport, other]))
    first_configuration = HttpConfiguration()
    first_configuration.user_agent_application_name = "first-app"
    second_configuration = HttpConfiguration()
    second_configuration.user_agent_application_name = "second-app"
    first = make_provider(http_configuration=first_configuration)
    with make_provider(http_configuration=second_configuration, connect_timeout=2500) as second:
        first.get_credentials()
        second.get_credentials()
        first.close()
        first.close()
        transport.close.assert_called_once_with()
        other.close.assert_not_called()
        second._refresh_credential()
        assert second.connect_timeout == 2500
        assert "app/first-app" in transport.send.call_args.args[0].headers["User-Agent"][0]
        assert "app/second-app" in other.send.call_args.args[0].headers["User-Agent"][0]
    other.close.assert_called_once_with()


def test_source_failure_leaves_transport_uncreated(monkeypatch):
    create = Mock()
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", create)
    source = Mock()
    source.get_oidc_token.side_effect = OSError("synthetic-private-source-detail")
    with make_provider(oidc_token_provider=source) as provider:
        with pytest.raises(CredentialException) as caught:
            provider.get_credentials()
        assert "synthetic-private" not in str(caught.value)
    create.assert_not_called()


def test_close_failure_is_reported_without_private_diagnostics(monkeypatch, transport, caplog):
    transport.close.side_effect = OSError("synthetic-private-close-detail")
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", Mock(return_value=transport))
    with make_provider() as provider:
        provider.get_credentials()
    assert "Unable to release PAM HTTP resources" in caplog.text
    assert "synthetic-private" not in caplog.text
    provider.close()
    transport.close.assert_called_once_with()


def test_owned_client_closes_direct_and_proxy_pools_once(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://user:synthetic-password@proxy.example.invalid:3128")
    monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "true")
    client = PamHttpClient()
    proxy = client._get_http("https://pam.example.invalid")
    assert proxy is not client._http
    direct_clear = Mock(wraps=client._http.clear)
    proxy_clear = Mock(wraps=proxy.clear)
    monkeypatch.setattr(client._http, "clear", direct_clear)
    monkeypatch.setattr(proxy, "clear", proxy_clear)
    client.close()
    client.close()
    direct_clear.assert_called_once_with()
    proxy_clear.assert_called_once_with()
    assert client._proxy_clients == {}


@pytest.mark.parametrize("failed_pool", ["direct", "proxy"])
def test_pool_cleanup_attempts_all_pools_and_sanitizes_failure(monkeypatch, failed_pool):
    client = PamHttpClient()
    proxy = Mock()
    other_proxy = Mock()
    client._proxy_clients["synthetic-proxy"] = proxy
    client._proxy_clients["other-proxy"] = other_proxy
    direct_clear = Mock()
    monkeypatch.setattr(client._http, "clear", direct_clear)
    failing_clear = direct_clear if failed_pool == "direct" else proxy.clear
    failing_clear.side_effect = OSError("synthetic-private-pool-detail")
    with pytest.raises(HttpException, match="Unable to release") as caught:
        client.close()
    direct_clear.assert_called_once_with()
    proxy.clear.assert_called_once_with()
    other_proxy.clear.assert_called_once_with()
    assert client._proxy_clients == {}
    assert caught.value.__context__ is None
    assert caught.value.__cause__ is None
    assert "synthetic-private" not in str(caught.value)
    client.close()
    direct_clear.assert_called_once_with()
    proxy.clear.assert_called_once_with()
    other_proxy.clear.assert_called_once_with()
    with pytest.raises(ConfigException, match="HttpClientClosed"):
        client.send(HttpRequest.builder().url("https://pam.example.invalid").build())


def test_real_client_defers_cleanup_until_all_requests_finish(monkeypatch):
    client = PamHttpClient(use_env_proxy=False)
    admitted = threading.Barrier(3)
    resume = [threading.Event(), threading.Event()]
    clear = Mock(wraps=client._http.clear)
    monkeypatch.setattr(client._http, "clear", clear)

    def request(*, url, **options):
        index = int(url.rsplit("/", 1)[-1])
        admitted.wait(timeout=5)
        assert resume[index].wait(5)
        return Mock(status=200, data=b"{}", headers={})

    send = Mock(side_effect=request)
    monkeypatch.setattr(client._http, "request", send)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(client.send, HttpRequest.builder().url(f"https://pam.example.invalid/{index}").build())
            for index in range(2)
        ]
        try:
            admitted.wait(timeout=5)
            with ThreadPoolExecutor(max_workers=4) as closers:
                for future in [closers.submit(client.close) for _ in range(8)]:
                    future.result(timeout=5)
            clear.assert_not_called()
            with pytest.raises(ConfigException, match="HttpClientClosed"):
                client.send(HttpRequest.builder().url("https://pam.example.invalid/2").build())
            assert send.call_count == 2
            resume[0].set()
            assert futures[0].result(timeout=5).status_code == 200
            clear.assert_not_called()
        finally:
            for event in resume:
                event.set()
        assert futures[1].result(timeout=5).status_code == 200
    clear.assert_called_once_with()
    client.close()
    clear.assert_called_once_with()


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_provider_closes_real_owned_client_and_sanitizes_cleanup(
    monkeypatch, sample_sts_response, caplog, cleanup_fails
):
    response = Mock(status=200, data=json.dumps(sample_sts_response).encode(), headers={})
    monkeypatch.setattr("urllib3.PoolManager.request", Mock(return_value=response))
    provider = make_provider()
    try:
        assert provider.get_credentials().secretId == "test-secret-id"
        client = provider._transport.client
        assert isinstance(client, PamHttpClient)
        clear = Mock(wraps=client._http.clear)
        if cleanup_fails:
            clear.side_effect = OSError("synthetic-private-pool-detail")
        monkeypatch.setattr(client._http, "clear", clear)
        provider.close()
        provider.close()
        clear.assert_called_once_with()
        with pytest.raises(ConfigException, match="HttpClientClosed"):
            client.send(HttpRequest.builder().url("https://pam.example.invalid").build())
        with pytest.raises(CredentialException, match="CredentialProviderClosed"):
            provider.get_credentials()
        warnings = [
            record for record in caplog.records if getattr(record, "event", None) == "pam_transport_close_failed"
        ]
        assert len(warnings) == int(cleanup_fails)
        assert "synthetic-private" not in caplog.text
    finally:
        provider.close()


def test_timeout_rotation_releases_real_old_client_after_inflight_request(monkeypatch, sample_sts_response):
    entered = threading.Event()
    resume = threading.Event()
    pools = []
    clears = []

    def request(pool, **options):
        if pool not in pools:
            pools.append(pool)
            clears.append(Mock(wraps=pool.clear))
            monkeypatch.setattr(pool, "clear", clears[-1])
        if pool is pools[0]:
            entered.set()
            assert resume.wait(5)
        return Mock(status=200, data=json.dumps(sample_sts_response).encode(), headers={})

    monkeypatch.setattr("urllib3.PoolManager.request", request)
    with make_provider() as provider:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first = executor.submit(provider._refresh_credential)
            try:
                assert entered.wait(5)
                provider.read_timeout = 3500
                assert provider._refresh_credential().value.secretId == "test-secret-id"
                assert len(pools) == 2
                for clear in clears:
                    clear.assert_not_called()
            finally:
                resume.set()
            assert first.result(timeout=5).value.secretId == "test-secret-id"
        clears[0].assert_called_once_with()
        clears[1].assert_not_called()
    for clear in clears:
        clear.assert_called_once_with()


def test_core_transport_contract_preserves_timeout_tls_and_proxy(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.invalid:3128")
    monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "true")
    with_client = PamHttpClient(connect_timeout=2500, read_timeout=3500)
    try:
        proxy = with_client._get_http("https://pam.example.invalid")
        assert proxy is not with_client._http
        assert proxy.connection_pool_kw["timeout"].connect_timeout == 2.5
        assert proxy.connection_pool_kw["timeout"].read_timeout == 3.5
        assert proxy.connection_pool_kw["cert_reqs"] == ssl.CERT_REQUIRED
        assert proxy.connection_pool_kw["retries"].total is False
        assert with_client._get_http("http://169.254.169.254") is with_client._http
    finally:
        with_client.close()


@pytest.mark.parametrize("cos", [False, True])
def test_factory_inherits_core_snapshot_and_overrides_timeouts(monkeypatch, transport, cos):
    configuration = IDaaSClientConfig()
    configuration.developer_api_endpoint = "https://pam.example.invalid"
    configuration.idaas_instance_id = "idaas-test"
    configuration.http_configuration.connect_timeout = 2500
    configuration.http_configuration.read_timeout = 3500
    configuration.http_configuration.use_https_proxy = True
    configuration.http_configuration.https_proxy = "http://proxy.example.invalid:3128"
    HttpClientFactory.configure(configuration.http_configuration)
    read_config = Mock(return_value=configuration)
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", read_config)
    source = Mock()
    source.get_oidc_token.return_value = "synthetic-token"
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_idaas_credential_provider", Mock(return_value=source))
    create_transport = Mock(return_value=transport)
    monkeypatch.setattr(f"{PROVIDER_MODULE}.PamHttpClient", create_transport)
    factory = IDaaSPamAklessCredentialFactory
    create = factory.get_cos_credential_provider if cos else factory.get_tencent_cloud_credentials_provider
    with create("test-role", read_timeout=4000) as result:
        provider = result._credentials_provider if cos else result
        configuration.http_configuration.connect_timeout = 6000
        provider.get_credentials()
        assert provider.connect_timeout == 2500
        assert provider.read_timeout == 4000
        assert create_transport.call_args.kwargs["proxy_configuration"].use_https_proxy is True
    read_config.assert_called_once_with()
    transport.close.assert_called_once_with()


def test_explicit_factory_configuration_avoids_global_reads(monkeypatch, transport):
    read_config = Mock(side_effect=AssertionError("unexpected global configuration read"))
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", read_config)
    monkeypatch.setattr(HttpClientFactory, "get_proxy_configuration", read_config)
    configuration = HttpConfiguration()
    configuration.user_agent = "custom-client/1.0"
    with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
        "test-role",
        developer_api_endpoint="https://pam.example.invalid",
        idaas_instance_id="idaas-test",
        oidc_token_provider=make_provider()._oidc_token_provider,
        http_configuration=configuration,
        http_client=transport,
    ) as provider:
        provider.get_credentials()
    read_config.assert_not_called()
    assert transport.send.call_args.args[0].headers["User-Agent"] == ["custom-client/1.0"]


@pytest.mark.parametrize("needs_defaults", [False, True])
def test_factory_only_allows_uninitialized_core_for_explicit_identity(monkeypatch, needs_defaults):
    error = ConfigException(ErrorCode.IDAAS_CREDENTIAL_PROVIDER_FACTORY_NOT_INIT, "not initialized")
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", Mock(side_effect=error))
    options = (
        {}
        if needs_defaults
        else {
            "developer_api_endpoint": "https://pam.example.invalid",
            "idaas_instance_id": "idaas-test",
            "oidc_token_provider": Mock(),
        }
    )
    if needs_defaults:
        with pytest.raises(ConfigException) as caught:
            IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider("test-role", **options)
        assert caught.value is error
    else:
        with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider("test-role", **options) as provider:
            assert provider.connect_timeout == 5000


def test_factory_propagates_configuration_errors(monkeypatch):
    error = ConfigException("InvalidConfiguration", "synthetic invalid configuration")
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", Mock(side_effect=error))
    with pytest.raises(ConfigException) as caught:
        IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
            "test-role",
            developer_api_endpoint="https://pam.example.invalid",
            idaas_instance_id="idaas-test",
            oidc_token_provider=Mock(),
        )
    assert caught.value is error


def test_cos_wrapper_failure_closes_created_provider(monkeypatch):
    provider = Mock()
    monkeypatch.setattr(IDaaSPamAklessCredentialFactory, "_create_base_provider", Mock(return_value=provider))
    monkeypatch.setattr(
        "cloud_idaas.adapter.tencentcloud.pam.cos_credentials_provider.IDaaSPamTencentCloudCOSCredentialsProvider",
        Mock(side_effect=RuntimeError("synthetic wrapper failure")),
    )
    with pytest.raises(RuntimeError, match="wrapper failure"):
        IDaaSPamAklessCredentialFactory.get_cos_credential_provider("test-role")
    provider.close.assert_called_once_with()


def test_cos_context_manager_closes_on_exception():
    provider = Mock()
    with pytest.raises(RuntimeError, match="consumer failure"):
        with IDaaSPamTencentCloudCOSCredentialsProvider(provider) as wrapper:
            assert wrapper._credentials_provider is provider
            raise RuntimeError("consumer failure")
    provider.close.assert_called_once_with()


def test_public_transport_failure_keeps_only_safe_cause(transport):
    transport.send.side_effect = HttpException("Proxy password=synthetic-private-password")
    with make_provider(http_client=transport) as provider:
        with pytest.raises(CredentialException, match="PamTransportError") as caught:
            provider.get_credentials()
    error = caught.value
    assert isinstance(error.__cause__, HttpException)
    assert error.cause is error.__cause__
    assert error.__cause__.__context__ is None
    assert "synthetic-private-password" not in str(error) + str(error.__cause__)


@pytest.mark.parametrize("cos", [False, True])
@pytest.mark.parametrize("case", ["explicit", "environment", "disabled", "direct"])
def test_factory_pam_requests_follow_core_proxy_configuration(monkeypatch, transport, cos, case):
    configuration = IDaaSClientConfig()
    configuration.developer_api_endpoint = "https://pam.example.invalid"
    configuration.idaas_instance_id = "idaas-test"
    http = configuration.http_configuration
    proxy_url = "http://proxy.example.invalid:3128"
    if case == "explicit":
        http.use_https_proxy = True
        http.https_proxy = proxy_url
    elif case == "environment":
        monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "true")
        monkeypatch.setenv("HTTPS_PROXY", proxy_url)
    elif case == "disabled":
        http.use_https_proxy = False
        monkeypatch.setenv("HTTPS_PROXY", proxy_url)
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", Mock(return_value=configuration))
    source = Mock()
    source.get_oidc_token.return_value = "synthetic-oidc-token"
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_idaas_credential_provider", Mock(return_value=source))
    monkeypatch.setattr(PamHttpClient, "send", transport.send)
    HttpClientFactory.configure(http)
    factory = IDaaSPamAklessCredentialFactory
    create = factory.get_cos_credential_provider if cos else factory.get_tencent_cloud_credentials_provider
    with create("test-role", async_credential_update_enabled=False) as result:
        provider = result._credentials_provider if cos else result
        provider.get_credentials()
        client = provider._transport.client
        selected = client._get_http(transport.send.call_args.args[0].url)
        assert (selected is client._http) is (case in ("disabled", "direct"))
        if case in ("explicit", "environment"):
            proxy = client._get_http("https://other.example.invalid")
            assert proxy is not client._http
            assert proxy.proxy.host == "proxy.example.invalid"
    transport.send.assert_called_once()


@pytest.mark.parametrize("cos", [False, True])
@pytest.mark.parametrize("routing", ["proxy", "direct", "json-direct"])
@pytest.mark.parametrize("override", [None, "proxy", "direct"])
def test_factory_freezes_core_proxy_routing_and_respects_explicit_overrides(
    monkeypatch, transport, cos, routing, override
):
    configuration = IDaaSClientConfig()
    configuration.developer_api_endpoint = "https://pam.example.invalid"
    configuration.idaas_instance_id = "idaas-test"
    if routing == "json-direct":
        configuration.http_configuration = HttpConfiguration.from_dict({"useHttpsProxy": False})
    configuration.http_configuration.connect_timeout = 2500
    monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "true" if routing == "proxy" else "false")
    monkeypatch.setenv("HTTPS_PROXY", "http://core-proxy.example.invalid:3128")
    HttpClientFactory.configure(configuration.http_configuration)
    core_client = HttpClientFactory.get_default_http_client()
    source = Mock()
    source.get_oidc_token.return_value = "synthetic-oidc-token"
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", Mock(return_value=configuration))
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_idaas_credential_provider", Mock(return_value=source))
    monkeypatch.setattr(PamHttpClient, "send", transport.send)
    explicit = None
    if override is not None:
        explicit = HttpConfiguration()
        explicit.use_https_proxy = override == "proxy"
        explicit.https_proxy = "http://explicit-proxy.example.invalid:3128"
    create = (
        IDaaSPamAklessCredentialFactory.get_cos_credential_provider
        if cos
        else IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider
    )
    with create("test-role", http_configuration=explicit, async_credential_update_enabled=False) as result:
        provider = result._credentials_provider if cos else result
        monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "true")
        monkeypatch.setenv("HTTPS_PROXY", "http://changed-proxy.example.invalid:3128")
        provider.get_credentials()
        assert provider.connect_timeout == (2500 if override is None else 5000)
        for timeout in (None, 3500):
            if timeout is not None:
                provider.connect_timeout = timeout
                provider._refresh_credential()
            client = provider._transport.client
            selected = client._get_http("https://pam.example.invalid")
            direct = override == "direct" or (override is None and routing != "proxy")
            assert (selected is client._http) is direct
            if not direct:
                expected_host = (
                    "explicit-proxy.example.invalid" if override == "proxy" else "core-proxy.example.invalid"
                )
                assert selected.proxy.host == expected_host
    expected_switch = False if routing == "json-direct" else None
    assert configuration.http_configuration.use_https_proxy is expected_switch
    assert configuration.http_configuration.https_proxy is None
    assert core_client._proxies.get("https") == (
        "http://core-proxy.example.invalid:3128" if routing == "proxy" else None
    )


@pytest.mark.parametrize("entry", ["constructor", "factory", "cos"])
@pytest.mark.parametrize("enabled", [False, True])
def test_standalone_provider_freezes_environment_proxy_before_first_request(monkeypatch, transport, entry, enabled):
    monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "true" if enabled else "false")
    monkeypatch.setenv("HTTPS_PROXY", "http://initial-proxy.example.invalid:3128")
    monkeypatch.setattr(PamHttpClient, "send", transport.send)
    not_initialized = ConfigException(ErrorCode.IDAAS_CREDENTIAL_PROVIDER_FACTORY_NOT_INIT, "not initialized")
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", Mock(side_effect=not_initialized))
    create = {
        "constructor": IDaaSPamTencentCloudCredentialsProvider,
        "factory": IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider,
        "cos": IDaaSPamAklessCredentialFactory.get_cos_credential_provider,
    }[entry]
    source = Mock()
    source.get_oidc_token.return_value = "synthetic-oidc-token"
    with create(
        role_arn="test-role",
        developer_api_endpoint="https://pam.example.invalid",
        idaas_instance_id="idaas-test",
        oidc_token_provider=source,
        async_credential_update_enabled=False,
    ) as result:
        provider = result._credentials_provider if entry == "cos" else result
        monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "true")
        monkeypatch.setenv("HTTPS_PROXY", "http://before-first-request.example.invalid:3128")
        provider.get_credentials()
        original_client = provider._transport.client

        monkeypatch.setenv("HTTPS_PROXY", "http://before-timeout-change.example.invalid:3128")
        provider.connect_timeout = 2500
        provider._refresh_credential()
        replacement = provider._transport.client
        assert replacement is not original_client

        expected = {"https": "http://initial-proxy.example.invalid:3128"} if enabled else {}
        assert original_client._proxies == replacement._proxies == expected


def test_factory_with_injected_client_skips_proxy_resolution(monkeypatch, transport):
    configuration = IDaaSClientConfig()
    configuration.developer_api_endpoint = "https://pam.example.invalid"
    configuration.idaas_instance_id = "idaas-test"
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", Mock(return_value=configuration))
    read_proxy = Mock(side_effect=AssertionError("unexpected proxy lookup for borrowed HTTP client"))
    monkeypatch.setattr(HttpClientFactory, "get_proxy_configuration", read_proxy)
    monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "invalid")
    source = Mock()
    source.get_oidc_token.return_value = "synthetic-oidc-token"
    with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
        "test-role", oidc_token_provider=source, http_client=transport
    ) as provider:
        provider.get_credentials()
    read_proxy.assert_not_called()
    transport.send.assert_called_once()
    transport.close.assert_not_called()


@pytest.mark.parametrize("has_http_config", [False, True])
def test_factory_handles_absent_core_proxy_snapshot(monkeypatch, transport, has_http_config):
    configuration = IDaaSClientConfig()
    configuration.developer_api_endpoint = "https://pam.example.invalid"
    configuration.idaas_instance_id = "idaas-test"
    if not has_http_config:
        configuration.http_configuration = None
    monkeypatch.setattr(IDaaSCredentialProviderFactory, "get_client_config", Mock(return_value=configuration))
    read_proxy = Mock(return_value=None)
    monkeypatch.setattr(HttpClientFactory, "get_proxy_configuration", read_proxy)
    monkeypatch.setattr(PamHttpClient, "send", transport.send)
    monkeypatch.setenv("IDAAS_USE_HTTPS_PROXY", "true")
    monkeypatch.setenv("HTTPS_PROXY", "http://fallback-proxy.example.invalid:3128")
    with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
        "test-role",
        oidc_token_provider=make_provider()._oidc_token_provider,
        async_credential_update_enabled=False,
    ) as provider:
        monkeypatch.delenv("HTTPS_PROXY")
        provider.get_credentials()
        assert provider.connect_timeout == 5000 and provider.read_timeout == 10000
        assert provider._transport.client._proxies == {"https": "http://fallback-proxy.example.invalid:3128"}
    read_proxy.assert_called_once_with()


@pytest.mark.parametrize("kind", ["timeout", "http", "server", "credential"])
def test_expired_cache_keeps_sanitized_refresh_cause(transport, kind):
    failures = {
        "timeout": ClientException("ConnectTimeOut", "Connect Timeout"),
        "http": HttpException("Proxy password=synthetic-private-password"),
        "server": ServerException("ServiceUnavailable", "password=synthetic-private-password", "request-safe", 503),
        "credential": CredentialException("InvalidCredentialResponse", "password=synthetic-private-password"),
    }
    original = failures[kind]
    original.__cause__ = RuntimeError("synthetic-private-password")
    with make_provider(http_client=transport) as provider:
        provider.get_credentials()
        cache = provider.get_cached_result_supplier()
        expired_at = cache._cached_value.expires_at
        cache._clock = lambda: expired_at + timedelta(seconds=1)
        transport.send.side_effect = original
        with pytest.raises(CredentialException, match="ExpiredCredential") as caught:
            provider.get_credentials()
    failure = caught.value
    cause = failure.cause
    if kind == "http":
        assert cause.error_code == "PamTransportError"
        assert cause.cause is cause.__cause__
        cause = cause.cause
    assert isinstance(cause, type(original))
    assert failure.cause is failure.__cause__ and cause is not original
    assert cause.__cause__ is None and cause.__context__ is None and cause.__traceback__ is None
    assert failure.__context__ is None
    assert "synthetic-private-password" not in str(failure) + str(cause)
    assert getattr(cause, "error_code", None) == getattr(original, "error_code", None)
    if kind == "server":
        assert failure.request_id == cause.request_id == "request-safe"
        assert failure.status_code == cause.status_code == 503


@pytest.mark.parametrize("category,status", [(ClientException, 403), (ServerException, 503)])
def test_public_http_failure_has_no_duplicate_cause(transport, category, status):
    transport.send.side_effect = category(
        "PamRequestFailed", "password=synthetic-private-password", "request-safe", status
    )
    with make_provider(http_client=transport) as provider:
        with pytest.raises(category) as caught:
            provider.get_credentials()
    failure = caught.value
    assert failure.error_code == "PamRequestFailed"
    assert failure.request_id == "request-safe" and failure.status_code == status
    assert failure.cause is None and failure.__cause__ is None and failure.__context__ is None
    assert "synthetic-private-password" not in str(failure)


@pytest.mark.parametrize("status,category", [(403, ClientException), (503, ServerException)])
@pytest.mark.parametrize("cached_expired", [False, True])
def test_upstream_expired_error_preserves_http_classification(transport, status, category, cached_expired):
    with make_provider(http_client=transport) as provider:
        if cached_expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            deadline = cache._cached_value.expires_at
            cache._clock = lambda: deadline + timedelta(seconds=1)
        transport.send.return_value = HttpResponse(
            status,
            json.dumps(
                {
                    "Code": "ExpiredCredential",
                    "Message": "Upstream credential expired, tmpSecretKey=test-key",
                    "RequestId": "request-upstream-expired",
                }
            ),
        )
        with pytest.raises(CredentialException if cached_expired else category) as caught:
            provider.get_credentials()
    error = caught.value
    if cached_expired:
        assert type(error) is CredentialException
        assert error.error_message == "Cached credential has expired"
        upstream = error.cause
        assert error.__cause__ is upstream
    else:
        upstream = error
        assert upstream.cause is None and upstream.__cause__ is None
    assert type(upstream) is category
    assert upstream.error_message.startswith("Upstream credential expired")
    for failure in (error, upstream):
        assert failure.error_code == "ExpiredCredential"
        assert failure.status_code == status
        assert failure.request_id == "request-upstream-expired"
        assert failure.__context__ is None
        assert "test-key" not in str(failure)


@pytest.mark.parametrize("field", ["expiration", "expiredTime", "accessCredentialExpiresAt"])
@pytest.mark.parametrize("expired", [False, True])
def test_sts_deadline_errors_distinguish_expiry_from_invalid_format(transport, sample_sts_response, field, expired):
    credential = sample_sts_response["cloudAccountRoleAccessCredential"]
    target = credential if field == "accessCredentialExpiresAt" else credential["tencentCloudStsToken"]
    target[field] = ("2000-01-01T00:00:00Z" if field == "expiration" else 946684800) if expired else "invalid"
    sample_sts_response["requestId"] = "request-sts-deadline"
    sample_sts_response["extra"] = "synthetic-private-response"
    transport.send.return_value = HttpResponse(200, json.dumps(sample_sts_response))
    with make_provider(http_client=transport) as provider:
        with pytest.raises(CredentialException) as caught:
            provider.get_credentials()
        assert provider.expiration is None
        assert provider.get_cached_result_supplier()._cached_value is None
    error = caught.value
    assert error.error_code == ("ExpiredCredential" if expired else "InvalidExpiration")
    assert error.error_message != "Cached credential has expired"
    assert error.status_code == 200 and error.request_id == "request-sts-deadline"
    assert error.cause is None and error.__cause__ is None and error.__context__ is None
    assert "synthetic-private-response" not in str(error)


def test_expired_cache_retains_upstream_sts_expiry(transport, sample_sts_response):
    with make_provider(http_client=transport) as provider:
        provider.get_credentials()
        cache = provider.get_cached_result_supplier()
        deadline = cache._cached_value.expires_at
        cache._clock = lambda: deadline + timedelta(seconds=1)
        sample_sts_response["cloudAccountRoleAccessCredential"]["tencentCloudStsToken"]["expiration"] = (
            "2000-01-01T00:00:00Z"
        )
        transport.send.return_value = HttpResponse(200, json.dumps(sample_sts_response))
        with pytest.raises(CredentialException) as caught:
            provider.get_credentials()
    error = caught.value
    assert error.error_code == "ExpiredCredential" and error.error_message == "Cached credential has expired"
    assert error.cause is error.__cause__
    assert error.cause.error_code == "ExpiredCredential"
    assert error.cause.error_message == "PAM returned an expired credential"
    assert error.__context__ is None and error.cause.__context__ is None


@pytest.mark.parametrize("origin", ["source", "transport"])
@pytest.mark.parametrize("expired", [False, True])
def test_expired_cache_preserves_business_error_and_its_http_cause(transport, origin, expired):
    with make_provider(http_client=transport) as provider:
        if expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            deadline = cache._cached_value.expires_at
            cache._clock = lambda: deadline + timedelta(seconds=1)
        root = ServerException("UpstreamUnavailable", "Upstream temporarily unavailable", "req-upstream", 503)
        root.__cause__ = RuntimeError("synthetic-private-detail")
        original = CredentialException(
            "FederationRejected", "Federation policy rejected the credential", cause=root, request_id="req-federation"
        )
        target = transport.send if origin == "transport" else provider._oidc_token_provider.get_oidc_token
        target.side_effect = original
        with pytest.raises(CredentialException) as caught:
            provider.get_credentials()
    error = caught.value
    if expired:
        assert error.error_code == "ExpiredCredential"
        assert error.request_id == "req-federation" and error.status_code == 503
        assert error.cause is error.__cause__
        error = error.cause
        assert error.__traceback__ is None
    assert error is not original
    assert error.error_code == "FederationRejected"
    assert error.error_message == "Federation policy rejected the credential"
    assert error.request_id == "req-federation" and error.status_code == 503
    assert error.cause is error.__cause__
    assert error.cause is not root
    assert type(error.cause) is ServerException
    assert error.cause.error_code == "UpstreamUnavailable"
    assert error.cause.error_message == "Upstream temporarily unavailable"
    assert error.cause.request_id == "req-upstream" and error.cause.status_code == 503
    assert error.__context__ is None and error.cause.__context__ is None
    assert error.cause.cause is None and error.cause.__cause__ is None and error.cause.__traceback__ is None


@pytest.mark.parametrize("expired", [False, True])
def test_transport_wrapper_retains_complete_safe_chain(transport, expired):
    with make_provider(http_client=transport) as provider:
        if expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            deadline = cache._cached_value.expires_at
            cache._clock = lambda: deadline + timedelta(seconds=1)
        root = ServerException("ProxyUnavailable", "Proxy is unavailable", "req-proxy", 503)
        root.__cause__ = RuntimeError("synthetic-private-detail")
        transport.send.side_effect = HttpException("PAM transport failed", root)
        with pytest.raises(CredentialException) as caught:
            provider.get_credentials()
    error = caught.value
    if expired:
        assert error.error_code == "ExpiredCredential"
        assert error.cause is error.__cause__
        error = error.cause
    assert error.error_code == "PamTransportError"
    assert error.cause is error.__cause__
    transport_error = error.cause
    assert type(transport_error) is HttpException
    assert transport_error.message == "PAM transport failed"
    assert transport_error.cause is transport_error.__cause__
    http_error = transport_error.cause
    assert type(http_error) is ServerException and http_error is not root
    assert (http_error.error_code, http_error.error_message, http_error.request_id, http_error.status_code) == (
        "ProxyUnavailable",
        "Proxy is unavailable",
        "req-proxy",
        503,
    )
    assert http_error.cause is None and http_error.__cause__ is None
    for item in (error, transport_error, http_error):
        assert item.__context__ is None
        assert "synthetic-private-detail" not in str(item)


@pytest.mark.parametrize("expired", [False, True])
def test_wrapped_credential_failure_keeps_classified_cause(transport, expired):
    with make_provider(http_client=transport) as provider:
        if expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            expired_at = cache._cached_value.expires_at
            cache._clock = lambda: expired_at + timedelta(seconds=1)
        root = ServerException("ServiceUnavailable", "password=synthetic-private-password", "request-safe", 503)
        root.__cause__ = RuntimeError("synthetic-private-password")
        transport.send.side_effect = CredentialException("CredentialSourceFailed", "Source failed", cause=root)
        with pytest.raises(CredentialException) as caught:
            provider.get_credentials()
    failure = caught.value
    assert failure.error_code == ("ExpiredCredential" if expired else "CredentialSourceFailed")
    business = failure.cause if expired else failure
    assert business.error_code == "CredentialSourceFailed"
    assert failure.cause is failure.__cause__
    cause = business.cause
    assert isinstance(cause, ServerException) and cause is business.__cause__ and cause is not root
    assert cause.error_code == "ServiceUnavailable" and cause.request_id == "request-safe" and cause.status_code == 503
    assert cause.cause is None and cause.__cause__ is None and cause.__context__ is None
    assert "synthetic-private-password" not in str(failure) + str(cause)


@pytest.mark.parametrize(
    "field", ["tmpSecretKey", "secret_access_key", "jwt_value", "derived_short_token", "access_token_value"]
)
@pytest.mark.parametrize("origin", ["source", "transport", "nested"])
@pytest.mark.parametrize("expired", [False, True])
def test_public_refresh_diagnostics_redact_credential_aliases(transport, field, origin, expired):
    with make_provider(http_client=transport) as provider:
        if expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            expired_at = cache._cached_value.expires_at
            cache._clock = lambda: expired_at + timedelta(seconds=1)
        error = ServerException("PamRequestFailed", field + "=synthetic-alias-secret", "request-safe", 503)
        if origin == "source":
            provider._oidc_token_provider.get_oidc_token.side_effect = error
        elif origin == "nested":
            transport.send.side_effect = CredentialException("CredentialSourceFailed", "Source failed", cause=error)
        else:
            transport.send.side_effect = error
        with pytest.raises((ServerException, CredentialException)) as caught:
            provider.get_credentials()
    current = caught.value
    messages = []
    while current is not None:
        messages.append(current.error_message or "")
        assert "synthetic-alias-secret" not in messages[-1]
        assert "synthetic-alias-secret" not in str(current)
        assert field + "=" not in str(current)
        assert "synthetic-alias-secret" not in str(current.message)
        assert "synthetic-alias-secret" not in repr(current.args)
        current = current.__cause__
    assert any("<redacted>" in message for message in messages)


@pytest.mark.parametrize("kind", ["concurrent", "client", "server", "credential"])
@pytest.mark.parametrize("expired", [False, True])
def test_normal_refresh_diagnostics_are_preserved_exactly(transport, kind, expired):
    message = "PAM 请求暂时失败，tmpSecretKey 尚未配置；retry after 3 seconds."
    request_id = "reqpre_tmpSecretKey-ABC_123"
    errors = {
        "concurrent": ConcurrentOperationException("RefreshTimeout", message),
        "client": ClientException("Role.NotAuthorized", message, request_id, 403),
        "server": ServerException("ServiceUnavailable", message, request_id, 503),
        "credential": CredentialException("InvalidCredentialResponse", message, request_id=request_id),
    }
    original = errors[kind]
    with make_provider(http_client=transport) as provider:
        if expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            deadline = cache._cached_value.expires_at
            cache._clock = lambda: deadline + timedelta(seconds=1)
        transport.send.side_effect = original
        with pytest.raises(CredentialException if expired else type(original)) as caught:
            provider.get_credentials()
    failure = caught.value.cause if expired else caught.value
    assert type(failure) is type(original)
    assert failure.error_code == original.error_code
    assert failure.error_message == message
    assert failure.request_id == original.request_id
    assert failure.status_code == original.status_code
    if expired:
        assert caught.value.request_id == original.request_id
        assert caught.value.status_code == original.status_code


@pytest.mark.parametrize("field", ["tmpSecretKey", "jwt_value"])
@pytest.mark.parametrize("origin", ["transport", "source"])
@pytest.mark.parametrize("expired", [False, True])
def test_concurrent_failure_redacts_only_sensitive_values(transport, field, origin, expired):
    with make_provider(http_client=transport) as provider:
        if expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            deadline = cache._cached_value.expires_at
            cache._clock = lambda: deadline + timedelta(seconds=1)
        error = ConcurrentOperationException(
            "RefreshTimeout", f"等待 PAM 响应超时，{field}=synthetic-private-value，请稍后重试。"
        )
        target = transport.send if origin == "transport" else provider._oidc_token_provider.get_oidc_token
        target.side_effect = error
        with pytest.raises(CredentialException if expired else ConcurrentOperationException) as caught:
            provider.get_credentials()
    failure = caught.value.cause if expired else caught.value
    assert type(failure) is ConcurrentOperationException
    assert failure.error_code == "RefreshTimeout"
    assert failure.error_message == f"等待 PAM 响应超时，{field}=<redacted>，请稍后重试。"
    assert failure.__context__ is None and failure.__cause__ is None
    assert "synthetic-private-value" not in str(caught.value) + str(failure)


@pytest.mark.parametrize(
    "origin,expected_id",
    [
        ("body_priority", "reqpre_header-123"),
        ("body_normal", "reqpre_safe-body-123"),
        ("header", None),
        ("transport", None),
        ("nested", None),
        ("source", None),
    ],
)
@pytest.mark.parametrize("expired", [False, True])
def test_unbounded_request_ids_are_dropped(transport, origin, expected_id, expired):
    message = "PAM service temporarily unavailable; retry later."
    diagnostic_id = "tmpSecretKey=diagnostic-marker"
    with make_provider(http_client=transport) as provider:
        if expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            deadline = cache._cached_value.expires_at
            cache._clock = lambda: deadline + timedelta(seconds=1)
        if origin in ("transport", "nested", "source"):
            error = ServerException("ServiceUnavailable", message, diagnostic_id, 503)
            if origin == "source":
                provider._oidc_token_provider.get_oidc_token.side_effect = error
            elif origin == "nested":
                transport.send.side_effect = CredentialException("CredentialSourceFailed", "Source failed", cause=error)
            else:
                transport.send.side_effect = error
        else:
            body = {"Code": "ServiceUnavailable", "Message": message}
            response = HttpResponse(503, "")
            if origin == "body_priority":
                body["RequestId"] = diagnostic_id
                response.headers = {"X-Acs-RequestId": "reqpre_header-123"}
            else:
                if origin == "body_normal":
                    body["RequestId"] = expected_id
                response.headers = {"X-Acs-RequestId": diagnostic_id}
            response.body = json.dumps(body)
            transport.send.return_value = response
        with pytest.raises((CredentialException, ServerException)) as caught:
            provider.get_credentials()
    failure = caught.value
    while failure is not None:
        assert failure.request_id == expected_id
        assert failure.status_code == 503
        assert failure.__context__ is None
        last = failure
        failure = failure.__cause__
    assert type(last) is ServerException
    assert last.error_code == "ServiceUnavailable"
    assert last.error_message == message


@pytest.mark.parametrize("category", [ConcurrentOperationException, CredentialException])
@pytest.mark.parametrize("expired", [False, True])
def test_error_codes_are_not_filtered_by_message_alias_rules(transport, category, expired):
    message = "PAM request failed; check the role configuration."
    with make_provider(http_client=transport) as provider:
        if expired:
            provider.get_credentials()
            cache = provider.get_cached_result_supplier()
            deadline = cache._cached_value.expires_at
            cache._clock = lambda: deadline + timedelta(seconds=1)
        transport.send.side_effect = category("tmpSecretKey=DiagnosticMarker", message)
        with pytest.raises(CredentialException if expired else category) as caught:
            provider.get_credentials()
    failure = caught.value.cause if expired else caught.value
    assert failure.error_code == "tmpSecretKey=DiagnosticMarker"
    assert failure.error_message == message

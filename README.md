# idaas-python-akless-tencent-adapter

[![Python Version](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache%202.0-green.svg)](LICENSE)
[![Development Status](https://img.shields.io/badge/status-Beta-orange)](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter)
[![PyPI version](https://img.shields.io/pypi/v/cloud-idaas-akless-tencent-adapter?label=PyPI)](https://pypi.org/project/cloud-idaas-akless-tencent-adapter/)

English | [简体中文](README_zh.md)

Obtain Tencent Cloud STS credentials through IDaaS PAM and use them with the Tencent Cloud Python SDK or COS SDK, without configuring a long-term Tencent Cloud SecretKey in your application.

Credential flow: application identity → Core obtains an IDaaS access token → PAM obtains Tencent Cloud STS credentials → Tencent Cloud SDK calls a service API.

[Install](#install) · [Quick start](#quick-start) · [Examples](#examples) · [Advanced configuration and troubleshooting](#advanced-configuration-and-troubleshooting) · [More documentation](#more-documentation)

## Capabilities and use cases

### Use cases

- **Applications accessing Tencent Cloud resources**: obtain STS credentials for a cloud-account role managed by IDaaS, then use a Tencent Cloud SDK to call authorized service APIs.
- **Long-running services or jobs**: reuse clients and dynamic credential providers, refreshing credentials on access instead of fixing a single STS snapshot to a client.
- **Applications with an existing IDaaS token source**: supply a file or custom credential source and exchange its token for Tencent Cloud STS credentials through PAM.

### Capabilities and scope

| Capability | Description |
| --- | --- |
| General Tencent Cloud SDK integration | Dynamic `Credential` for product clients accepting the common Tencent Cloud credential interface; install service SDKs separately |
| COS SDK integration | Refreshable credentials through `CosConfig`; requires the `[cos]` extra |
| Credential caching and refresh | Caches STS credentials and triggers prefetch or synchronous refresh on access; supports requested session duration and refresh failure policies |
| Credential sources and networking | Uses Core by default or an explicit token source; supports PAM timeouts, proxies and custom HTTP clients |

The adapter connects PAM-issued STS credentials to Tencent Cloud SDKs. Core or a custom source handles identity authentication, IDaaS PAM manages role access grants, and Tencent Cloud SDKs and Tencent Cloud handle service calls and cloud permissions. The STS, CLS and COS examples demonstrate integration patterns rather than limiting the supported service operations.

## Install

Python 3.9 or later is required.

This guide describes the repository source; install from source to use all examples and configuration options shown here. For a PyPI release, consult the documentation for that version.

### Install from source

After obtaining the source, run from the repository root:

```bash
python -m pip install -e .
python -m pip install "tencentcloud-sdk-python-sts>=3.0.1450"
```

For COS, use `python -m pip install -e ".[cos]"` to install the source and COS dependencies.

### Install a release

For the general Tencent Cloud SDK:

```bash
pip install cloud-idaas-akless-tencent-adapter
# Install the target service SDK; the first-call example below uses STS
pip install "tencentcloud-sdk-python-sts>=3.0.1450"
```

The adapter installs `tencentcloud-sdk-python-common>=3.0.1450` automatically. Install other service SDKs as needed.

For COS, install the extra:

```bash
pip install "cloud-idaas-akless-tencent-adapter[cos]"
```

For standard COS buckets, the adapter accepts `cos-python-sdk-v5>=1.9.21,<1.10`. Rapid Bucket object operations require a COS SDK that provides `CosS3Client.create_session()` and meets the [Tencent Cloud Rapid Bucket SDK requirements](https://cloud.tencent.com/document/product/436/139721). The adapter tests standard bucket signing and rotation with `1.9.21` and verifies `CreateSession` signing with a simulated response on `1.9.46`.

## Quick start

For a first integration, use Core to manage the IDaaS identity and follow the configuration and identity query steps below. If you already have an IDaaS access token or custom credential source, use the [independent source configuration](#use-an-existing-token-or-a-custom-credential-source).

### Prerequisites

Prepare the following resources and access grants:

| Configuration | Purpose |
| --- | --- |
| IDaaS instance and application | Configure application authentication so Core can obtain an access token |
| Cloud account and role | Configure the Tencent Cloud account, role and access grants in IDaaS PAM |
| `role_arn` | Use the cloud-account role's external identifier configured in IDaaS; the adapter parameter is named `role_arn` |
| PAM scope | Authorize the application to request `urn:cloud:idaas:pam\|cloud_account_role:obtain_access_credential` |
| Network and Tencent Cloud permissions | Reach the token endpoint, PAM Developer API and target Tencent Cloud API; grant the role permission to call the target API |

See the [Core integration guide](https://github.com/cloud-idaas/idaas-python-core-sdk/blob/main/README.md) for identity authentication. The adapter directly depends on `cloud-idaas-core>=0.0.10b0`; no separate PAM Client SDK installation is required.

### Configure the IDaaS identity

1. Copy [samples/cloud_idaas.json](samples/cloud_idaas.json) to a local configuration file. Replace the instance ID, application ID, authentication settings and endpoints. Set `tokenEndpoint` and `developerApiEndpoint` for your environment: the former obtains IDaaS tokens; the latter calls PAM. Set `developerApiEndpoint` to the HTTPS service address, optionally including a port, without an API path, query or embedded credentials.
2. Set `scope` to `urn:cloud:idaas:pam|cloud_account_role:obtain_access_credential`.
3. The template uses `CLIENT_SECRET_POST` and reads the application secret from `IDAAS_CLIENT_SECRET`. Configure this variable in the process environment before running. For other authentication methods, follow the Core guide.
4. Set the configuration file path:

```bash
export CLOUD_IDAAS_CONFIG_PATH="/absolute/path/to/cloud_idaas.json"
```

The following examples call `IDaaSCredentialProviderFactory.init()` to load this file and initialize Core. Alternatively, pass `init(config_path="/absolute/path/to/cloud_idaas.json")`. Use endpoints and credentials from the same environment. Keep secrets and tokens out of source code and version control.

### First call

Replace `your-role-arn` with the role's external identifier configured in IDaaS:

```python
from tencentcloud.sts.v20180813 import models, sts_client
from cloud_idaas.core import IDaaSCredentialProviderFactory
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

IDaaSCredentialProviderFactory.init()

with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
    role_arn="your-role-arn",
) as provider:
    client = sts_client.StsClient(provider.get_sdk_credential(), "ap-guangzhou")
    response = client.GetCallerIdentity(models.GetCallerIdentityRequest())
    print(response.to_json_string())
```

The [STS identity query script](samples/get_caller_identity.py) provides the same call flow. Complete the configuration above, replace `your-role-arn` in the script with the actual role identifier, then run from the repository root:

```bash
python samples/get_caller_identity.py
```

### Check the result

After a successful call, check that identity fields such as `AccountId` and `Arn` match the expected account and role. Success confirms that the credentials work for this call; it does not establish permission to call other service APIs.

## Examples

### Query CLS topics

To call another Tencent Cloud product, install its service SDK and pass `provider.get_sdk_credential()` to its client. The [CLS topic query sample](samples/list_cls_topics.py) requires this additional package:

```bash
pip install "tencentcloud-sdk-python-cls>=3.0.1450"
```

Complete the identity configuration in the quick start, replace the role identifier in the sample script, then run from the repository root:

```bash
python samples/list_cls_topics.py
```

### List COS buckets

After configuring IDaaS and installing `[cos]`, create the COS configuration through the COS factory method:

```python
from qcloud_cos import CosS3Client
from cloud_idaas.core import IDaaSCredentialProviderFactory
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

IDaaSCredentialProviderFactory.init()

provider = IDaaSPamAklessCredentialFactory.get_cos_credential_provider(
    role_arn="your-role-arn",
)
try:
    client = CosS3Client(provider.get_cos_config(region="ap-guangzhou"))
    response = client.list_buckets()
    print(response)
finally:
    provider.close()
```

See the [COS bucket listing sample](samples/list_cos_buckets.py) for output handling. `get_cos_config(region, **kwargs)` accepts additional `CosConfig` options. Calling this method filters `DEBUG` records from `qcloud_cos.cos_auth` in the current process.

## Usage and compatibility

### Long-running clients and credential refresh

| Method | Use |
| --- | --- |
| `provider.get_sdk_credential()` | General Tencent Cloud SDK clients; resolves current credentials for each request so the client can be reused |
| `provider.get_cos_config(region)` | COS clients; resolves credentials during signing so the client can be reused |
| `provider.get_credentials()` | Current STS snapshot; an earlier object does not update when the provider refreshes, so avoid fixing it to a long-running client |

Reuse the provider and keep it open while clients are active. Call `close()` at application shutdown; for short tasks, use `with` or `try/finally` as shown above. Closing stops credential delivery. PAM requests already started may finish, after which owned HTTP clients are released. Repeated closure is safe. Injected HTTP clients and credential sources remain caller-owned.

Refresh is triggered by access: credentials are prefetched or refreshed synchronously as they approach expiry. No PAM requests are made while idle, and expired credentials are not delivered.

Common optional parameters for both factory methods:

| Parameter | Default and purpose |
| --- | --- |
| `duration_seconds` | Omit for the PAM default; request 900–43200 seconds if needed. The response determines the actual lifetime |
| `async_credential_update_enabled` | `True`: background prefetch; `False`: access-triggered prefetch runs on the calling thread |

### Upgrading to 0.0.6b0

Use `cloud-idaas-core>=0.0.10b0`. A validated PAM `error_code` such as `InvalidParameter.OverLimit` can replace the fallback `HTTP_500`. For HTTP checks use `status_code` or inspect the cause (`ClientException` for 4xx, `ServerException` for 5xx). A POP 200 with `code=401` and no role credential maps to a 401 client error. Log the available `request_id`, including values from `X-IDaaS-Request-Id`.

Import `classify_error` from `cloud_idaas.core` and pass the caught exception to inspect `kind`, `is_throttling` and `is_retryable`. A 500 `InvalidParameter.OverLimit` is throttling. A 500 `UnauthorizedOperation` is an authorization denial and cannot be retried.

- **First fetch or expired STS credential.** Concurrent callers share a refresh. Only throttling triggers up to three retries. The 2-second budget limits scheduled backoffs. A late wake-up counts against future waits. The scheduled retry still runs if the 3500 ms budget (including network time) and caller deadline allow it. An in-flight request keeps its original timeout and can still succeed later. Avoid adding HTTP retries.
- **Renewal.** There are no blocking retries while the credential is valid. Ordinary failures, including HTTP 401/403, preserve it. After failed prefetch, both modes can use it until the stale threshold. From that threshold, only `LENIENT` (default) can fall back on failure or during cooldown. Set the provider's `stale_value_behavior` to `StaleValueBehavior.STRICT` to receive the error.
- **Cooldown.** A failed first fetch has no local cooldown. Failed renewals use 1, 2, 4, 8 and then 10 seconds plus up to 20% jitter. Expiry resets the local delay once, preserving eligible `Retry-After` limits of up to 60 seconds. The first unrestricted call refreshes immediately. If it fails, cooldown restarts at 1 second. No requests run during cooldown and neither mode returns expired credentials.

### Changing identity

With Core 0.0.10b0, changing `role_arn` on `IDaaSPamTencentCloudCredentialsProvider` clears the prior identity's STS cache and cooldown. Subsequent access fetches credentials for the new identity. Callers retain previously returned STS snapshots, subject to their original expiration and cloud permissions.

To switch the IDaaS application or token source, pass the new `oidc_token_provider` when creating a provider and configure the client to use it. For COS, use `get_cos_credential_provider()` with the new role or token source and build the COS client with the new provider's configuration.

PAM STS refresh policies are independent of Core identity configuration. See the [factory API documentation](cloud_idaas/adapter/tencentcloud/pam/credential_factory.py) for the complete optional parameters.

## Advanced configuration and troubleshooting

### Use an existing token or a custom credential source

If you already have an IDaaS access token authorized for the PAM scope above, supply the endpoint, instance ID and credential source explicitly to skip Core factory initialization:

```python
from cloud_idaas.core import FileOidcTokenProvider
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

source = FileOidcTokenProvider("/path/to/idaas-access-token")
with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
    role_arn="your-role-arn",
    developer_api_endpoint="https://pam.example.com",
    idaas_instance_id="your-idaas-instance-id",
    oidc_token_provider=source,
) as provider:
    credential = provider.get_credentials()
```

The file must contain only the token. Update it before expiry. The parameter name `oidc_token_provider` identifies the source interface; supply the IDaaS access token required by PAM here. A custom source must implement `get_oidc_token()`.

If any of `developer_api_endpoint`, `idaas_instance_id` or `oidc_token_provider` is omitted, the factory obtains defaults from initialized Core. Both factory methods accept these three parameters.

| Environment variable | Purpose |
| --- | --- |
| `CLOUD_IDAAS_CONFIG_PATH` | Core configuration file path |
| `TENCENT_CLOUD_ROLE_ARN` | Role identifier when `role_arn` is omitted |
| `TENCENT_CLOUD_OIDC_TOKEN_FILE` | Read only when constructing `IDaaSPamTencentCloudCredentialsProvider` directly without a source; with factories, pass the file source explicitly as above |

### Timeouts, proxies and HTTP clients

By default, factories copy Core's HTTP configuration and resolved proxy settings. If all identity parameters are explicit and Core is not initialized, HTTP defaults apply. Supply `http_configuration` to configure PAM independently. This example assumes Core is already initialized:

```python
from cloud_idaas.core.config.http_configuration import HttpConfiguration
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

http = HttpConfiguration()
http.connect_timeout = 5000
http.read_timeout = 10000
http.use_https_proxy = False

with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
    role_arn="your-role-arn", http_configuration=http,
) as provider:
    credential = provider.get_credentials()
```

- `connect_timeout` and `read_timeout` use milliseconds, from 2000 to 60000. Without an HTTP configuration they default to 5000 and 10000, respectively. Factory keyword arguments with these names override configuration values.
- Set `http.use_https_proxy=True` and `http.https_proxy="http://proxy.example.com:3128"` to use a proxy; `False` selects a direct connection. When inheriting Core settings, its proxy is configured through `useHttpsProxy` / `httpsProxy` in the configuration or `IDAAS_USE_HTTPS_PROXY` / `HTTPS_PROXY` in the environment.
- Later changes to the original configuration or environment do not affect an existing provider. Changes to provider timeout properties apply on the next refresh.
- The HTTP client is created on demand, reuses connection pools and disables retries by default. `http_configuration.user_agent` replaces the complete default header.
- An injected `http_client` must implement `send(HttpRequest)` and manage its own timeouts, TLS and proxy. Do not combine it with explicit timeout arguments or changes to provider timeout properties.

These settings apply only to PAM requests. Configure IDaaS token requests in Core or the credential source, and Tencent Cloud service requests on the Tencent Cloud client.

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| `IDaaSCredentialProviderFactoryNotInit` | Initialize Core first, or explicitly supply the endpoint, instance ID and credential source |
| Token retrieval fails or PAM returns `invalid_access_token` | Check the environment, token endpoint, authentication method, expiry and PAM scope grants; ensure file tokens are updated |
| PAM refuses role credentials | Check `role_arn`, the cloud-account role configuration and IDaaS access grants |
| Tencent Cloud service API denies access | Check the role's Tencent Cloud permissions, API region and service configuration |
| `ExpiredCredential` / `InvalidExpiration` | The former means credentials expired; if refresh failed, inspect its cause in the exception chain. The latter means the PAM response contains an invalid deadline format |
| `ConflictingHttpConfiguration` | Configure timeouts on the injected HTTP client |
| `CredentialProviderClosed` | Close the provider after its clients stop using it |

There is no cached fallback when the first retrieval fails. After cache expiry, refresh failure raises `ExpiredCredential` regardless of the configured refresh policy.

PAM errors retain available `error_code`, `request_id` and `status_code`. Use validated diagnostic identifiers to correlate failures and avoid logging raw responses. Inspect `cause` / `__cause__` for sanitized underlying causes. Identify whether the failure comes from Core token retrieval, PAM or the Tencent Cloud service API before changing configuration.

## More documentation

- [Core integration guide](https://github.com/cloud-idaas/idaas-python-core-sdk/blob/main/README.md): identity authentication and Core configuration.
- [Configuration template](samples/cloud_idaas.json): the identity configuration used by the quick start.
- [STS identity query](samples/get_caller_identity.py), [CLS topic query](samples/list_cls_topics.py) and [COS bucket listing](samples/list_cos_buckets.py): complete runnable examples.
- [Changelog](CHANGELOG.md): version changes and upgrade requirements.
- [Contributing](CONTRIBUTING.md): development setup, tests and contribution guidance.
- [Release maintenance](RELEASING.md): publishing steps for maintainers.

## Feedback and license

- Report issues through [GitHub Issues](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/issues) or cloudidaas@list.alibaba-inc.com.
- Include the adapter, Core, Tencent Cloud SDK and Python versions, minimal reproduction steps, and available error codes, request IDs and status codes. Do not submit keys, tokens or complete credential responses.
- License: [Apache License 2.0](LICENSE).

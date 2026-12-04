# idaas-python-akless-tencent-adapter

[![Python Version](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache%202.0-green.svg)](LICENSE)
[![Development Status](https://img.shields.io/badge/status-Beta-orange)](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter)
[![Version](https://img.shields.io/badge/version-0.0.3b0-blue)](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter)

English | [简体中文](README_zh.md)

Python SDK for the IDaaS (Identity as a Service) AKless Adapter — obtain STS temporary credentials through IDaaS PAM (Privileged Access Management) to access Tencent Cloud services without SecretKey.

## STS session duration

This adapter requires `cloud-idaas-core` 0.0.7b0 or later. To run prefetch on the calling thread, pass `async_credential_update_enabled=False` to the provider or factory.

The provider constructor and credential factory methods accept the optional keyword `duration_seconds` (900 to 43200). Omitting it leaves the requested duration up to PAM. The provider uses the expiration returned by PAM to start background prefetch at two thirds of the remaining lifetime and synchronous refresh at four fifths.

## Features

- **AK-Free Authentication**: No long-term SecretKey required. Uses OIDC Token to obtain STS temporary credentials via IDaaS PAM, reducing the risk of credential leakage
- **Multi-SDK Adaptation**: Provides credential provider adapters for multiple Tencent Cloud official SDKs, including Tencent Cloud SDK and COS SDK
- **Auto Credential Refresh**: Built-in credential caching and expiration-based auto-refresh mechanism to ensure seamless credential rotation
- **Easy Integration**: Factory class provides one-line credential provider creation, minimizing integration cost

## Requirements

- Python >= 3.9
- Dependencies:
  - cloud-idaas-core >= 0.0.7b0
  - tencentcloud-sdk-python-common >= 3.0.1450

## Installation

```bash
pip install cloud-idaas-akless-tencent-adapter
# COS
pip install "cloud-idaas-akless-tencent-adapter[cos]"
```

PAM failures expose `error_code`, `request_id` and `status_code` when available. Credential values are redacted from the diagnostic message. Use `stale_value_behavior` to select the refresh policy. `LENIENT` is the default; it can reuse a cached credential only before its expiration.

## Prerequisites

This SDK depends on [cloud-idaas-core](https://pypi.org/project/cloud-idaas-core/). You need to complete the IDaaS Core SDK initialization before using this adapter.

1. Install and configure `cloud-idaas-core`. See [cloud-idaas-core README](https://github.com/cloud-idaas/idaas-python-core-sdk/blob/main/README.md) for details.

2. In the configuration file, set the `scope` to the IDaaS PAM built-in scope:

   ```json
   {
       "scope": "urn:cloud:idaas:pam|cloud_account_role:obtain_access_credential"
   }
   ```

3. Complete the IDaaS Core SDK initialization:

   ```python
   from cloud_idaas.core import IDaaSCredentialProviderFactory

   IDaaSCredentialProviderFactory.init()
   ```

## Quick Start

The simplest way to use this SDK is through the `IDaaSPamAklessCredentialFactory` factory class:

```python
from cloud_idaas.core import IDaaSCredentialProviderFactory
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

# 1. Initialize IDaaS Core SDK
IDaaSCredentialProviderFactory.init()

# 2. Create Tencent Cloud credentials provider
credentials_provider = IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
    role_arn="your-role-arn",
    duration_seconds=1800,
)

# 3. Get credentials
credential = credentials_provider.get_credentials()
```

## Usage Examples

### Tencent Cloud CVM

Install the CVM service SDK for this example.

```bash
pip install "tencentcloud-sdk-python-cvm>=3.0.1450"
```

```python
from tencentcloud.cvm.v20170312 import cvm_client
from cloud_idaas.core import IDaaSCredentialProviderFactory
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

# Initialize
IDaaSCredentialProviderFactory.init()

# Create Tencent Cloud credentials provider
credentials_provider = IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
    role_arn="your-role-arn",
    duration_seconds=1800,
)

# Get credentials and use with Tencent Cloud SDK
credential = credentials_provider.get_sdk_credential()
client = cvm_client.CvmClient(credential, "ap-guangzhou")
```

### COS (cos-python-sdk-v5)

COS credential rotation supports `cos-python-sdk-v5>=1.9.21,<1.10`. Calling `get_cos_config()` filters `DEBUG` records from `qcloud_cos.cos_auth` in the current process.

```python
from qcloud_cos import CosS3Client
from cloud_idaas.core import IDaaSCredentialProviderFactory
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

# Initialize
IDaaSCredentialProviderFactory.init()

# Create COS credentials provider
cos_provider = IDaaSPamAklessCredentialFactory.get_cos_credential_provider(
    role_arn="your-role-arn",
    duration_seconds=1800,
)

# Use with COS SDK
cos_config = cos_provider.get_cos_config(region="ap-guangzhou")
cos_client = CosS3Client(cos_config)
```

## API Reference

### IDaaSPamAklessCredentialFactory

Factory class providing static methods to create credential providers.

| Method | Return Type | Description |
|--------|-------------|-------------|
| `get_tencent_cloud_credentials_provider(role_arn)` | `IDaaSPamTencentCloudCredentialsProvider` | Create a Tencent Cloud credentials provider |
| `get_cos_credential_provider(role_arn)` | `IDaaSPamTencentCloudCOSCredentialsProvider` | Create a COS SDK credentials provider |

### Environment Variables

| Variable | Description |
|----------|-------------|
| `CLOUD_IDAAS_CONFIG_PATH` | IDaaS configuration file path |
| `TENCENT_CLOUD_ROLE_ARN` | Fallback for the cloud-account role ARN |
| `TENCENT_CLOUD_OIDC_TOKEN_FILE` | Path to an OIDC token file (used when no `oidc_token_provider` is given) |

## Support & Feedback

- **Email**: cloudidaas@list.alibaba-inc.com
- **Issues**: For questions or suggestions, please submit an [Issue](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/issues)

## Maintainers

See [Releasing](RELEASING.md) for the GitHub and PyPI release steps.

## License

This project is licensed under the [Apache License 2.0](LICENSE).

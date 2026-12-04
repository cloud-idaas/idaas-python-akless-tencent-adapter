# idaas-python-akless-tencent-adapter

[![Python Version](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache%202.0-green.svg)](LICENSE)
[![Development Status](https://img.shields.io/badge/status-Beta-orange)](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter)
[![Version](https://img.shields.io/badge/version-0.0.3b0-blue)](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter)

简体中文 | [English](README.md)

IDaaS（身份即服务）AKless 适配器的 Python SDK —— 通过 IDaaS PAM（特权访问管理）获取 STS 临时凭证，实现无 SecretKey 访问腾讯云服务。

## STS 有效期

此适配器要求 `cloud-idaas-core` 0.0.7b0 或更新版本。若要在调用线程执行预取，可向 Provider 或工厂传入 `async_credential_update_enabled=False`。

Provider 构造函数和凭证工厂方法支持可选关键字参数 `duration_seconds`，范围为 900 到 43200 秒。省略该参数时，请求沿用 PAM 的默认有效期。SDK 按响应中的实际剩余寿命计算刷新点，达到 2/3 后取凭证触发后台预取，达到 4/5 后取凭证同步刷新。

## 功能特性

- **无 AK 认证**：无需长期 SecretKey，使用 OIDC Token 通过 IDaaS PAM 获取 STS 临时凭证，降低凭证泄露风险
- **多 SDK 适配**：为多个腾讯云官方 SDK 提供凭证提供器适配，包括腾讯云 SDK 和 COS SDK
- **自动凭证刷新**：内置凭证缓存和基于过期时间的自动刷新机制，确保凭证无缝轮转
- **简单集成**：工厂类提供一行代码创建凭证提供器，最大程度降低集成成本

## 环境要求

- Python >= 3.9
- 依赖：
  - cloud-idaas-core >= 0.0.7b0
  - tencentcloud-sdk-python-common >= 3.0.1450

## 安装

```bash
pip install cloud-idaas-akless-tencent-adapter
# COS
pip install "cloud-idaas-akless-tencent-adapter[cos]"
```

PAM 异常保留可用的 `error_code`、`request_id` 和 `status_code`，并对消息中的凭据脱敏。可通过 `stale_value_behavior` 设置刷新策略，默认 `LENIENT`，仅在凭据仍有效时允许复用缓存。

## 前置准备

在 IDaaS EIAM 中创建云账号及云角色，详情请参见：[云身份管理](https://help.aliyun.com/zh/idaas/eiam/user-guide/cloud-identity-management?spm=a2c4g.11186623.help-menu-111120.d_2_4_0.23185878G5pLzG)

本 SDK 依赖 [cloud-idaas-core](https://pypi.org/project/cloud-idaas-core/)，使用本适配器前需要先完成 IDaaS Core SDK 的初始化。

1. 安装并配置 `cloud-idaas-core`，详情参见 [cloud-idaas-core README](https://github.com/cloud-idaas/idaas-python-core-sdk/blob/main/README_zh.md)。

2. 在配置文件中，将 `scope` 设置为 IDaaS PAM 内置 scope：

   ```json
   {
       "scope": "urn:cloud:idaas:pam|cloud_account_role:obtain_access_credential"
   }
   ```

3. 完成 IDaaS Core SDK 初始化：

   ```python
   from cloud_idaas.core import IDaaSCredentialProviderFactory

   IDaaSCredentialProviderFactory.init()
   ```

## 快速开始

最简单的使用方式是通过 `IDaaSPamAklessCredentialFactory` 工厂类：

```python
from cloud_idaas.core import IDaaSCredentialProviderFactory
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

# 1. 初始化 IDaaS Core SDK
IDaaSCredentialProviderFactory.init()

# 2. 创建腾讯云凭证提供器
credentials_provider = IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
    role_arn="your-role-arn",
    duration_seconds=1800,
)

# 3. 获取凭证
credential = credentials_provider.get_credentials()
```

## 使用示例

### 腾讯云 CVM

运行以下示例需要安装 CVM 服务 SDK。

```bash
pip install "tencentcloud-sdk-python-cvm>=3.0.1450"
```

```python
from tencentcloud.cvm.v20170312 import cvm_client
from cloud_idaas.core import IDaaSCredentialProviderFactory
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

# 初始化
IDaaSCredentialProviderFactory.init()

# 创建腾讯云凭证提供器
credentials_provider = IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
    role_arn="your-role-arn",
    duration_seconds=1800,
)

# 获取凭证并配合腾讯云 SDK 使用
credential = credentials_provider.get_sdk_credential()
client = cvm_client.CvmClient(credential, "ap-guangzhou")
```

### COS (cos-python-sdk-v5)

COS 凭证轮转支持 `cos-python-sdk-v5>=1.9.21,<1.10`。调用 `get_cos_config()` 后，当前进程的 `qcloud_cos.cos_auth` 日志记录器会过滤 `DEBUG` 日志。

```python
from qcloud_cos import CosS3Client
from cloud_idaas.core import IDaaSCredentialProviderFactory
from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory

# 初始化
IDaaSCredentialProviderFactory.init()

# 创建 COS 凭证提供器
cos_provider = IDaaSPamAklessCredentialFactory.get_cos_credential_provider(
    role_arn="your-role-arn",
    duration_seconds=1800,
)

# 配合 COS SDK 使用
cos_config = cos_provider.get_cos_config(region="ap-guangzhou")
cos_client = CosS3Client(cos_config)
```

## API 参考

### IDaaSPamAklessCredentialFactory

工厂类，提供静态方法创建凭证提供器。

| 方法 | 返回类型 | 描述 |
|------|----------|------|
| `get_tencent_cloud_credentials_provider(role_arn)` | `IDaaSPamTencentCloudCredentialsProvider` | 创建腾讯云凭证提供器 |
| `get_cos_credential_provider(role_arn)` | `IDaaSPamTencentCloudCOSCredentialsProvider` | 创建 COS SDK 凭证提供器 |

### 环境变量

| 变量名 | 描述 |
|--------|------|
| `CLOUD_IDAAS_CONFIG_PATH` | IDaaS 配置文件路径 |
| `TENCENT_CLOUD_ROLE_ARN` | 云账号角色 ARN 的回退值 |
| `TENCENT_CLOUD_OIDC_TOKEN_FILE` | OIDC Token 文件路径（未提供 `oidc_token_provider` 时使用） |

## 支持与反馈

- **邮箱**：cloudidaas@list.alibaba-inc.com
- **问题反馈**：如有问题或建议，请提交 [Issue](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/issues)

## 维护者

GitHub 和 PyPI 的发布步骤见[发布说明](RELEASING.md)。

## 许可证

本项目基于 [Apache License 2.0](LICENSE) 许可证授权。

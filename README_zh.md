# idaas-python-akless-tencent-adapter

[![Python Version](https://img.shields.io/badge/python-3.9%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-Apache%202.0-green.svg)](LICENSE)
[![Development Status](https://img.shields.io/badge/status-Beta-orange)](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter)
[![PyPI 已发布版本](https://img.shields.io/pypi/v/cloud-idaas-akless-tencent-adapter?label=PyPI)](https://pypi.org/project/cloud-idaas-akless-tencent-adapter/)

简体中文 | [English](README.md)

通过 IDaaS PAM 获取腾讯云 STS 临时凭据，接入腾讯云 Python SDK 和 COS SDK，无需在应用中配置腾讯云长期 SecretKey。

凭据链路：应用身份 → Core 获取 IDaaS Access Token → PAM 换取腾讯云 STS → 腾讯云 SDK 调用业务 API。

[安装](#安装) · [快速开始](#快速开始) · [使用示例](#使用示例) · [高级配置与排错](#高级配置与排错) · [更多文档](#更多文档)

## 主要能力与适用场景

### 适用场景

- **应用访问腾讯云资源**：通过 IDaaS 管理的云账号角色获取 STS 临时凭据，交给腾讯云 SDK 调用已授权的业务 API。
- **长期运行的服务或任务**：复用客户端和动态凭据 Provider，在访问时刷新凭据，避免将一次获取的 STS 固定在客户端中。
- **使用已有 IDaaS Token**：应用已有 Token 获取方式时，可接入文件或自定义凭据源，再通过 PAM 换取腾讯云 STS。

### 支持能力与边界

| 能力 | 说明 |
| --- | --- |
| 通用腾讯云 SDK 接入 | 提供动态 `Credential`，用于接受腾讯云通用凭据接口的产品客户端；各产品服务 SDK 需另行安装 |
| COS SDK 接入 | 提供可刷新凭据的 `CosConfig`；需安装 `[cos]` 额外依赖 |
| 凭据缓存与刷新 | 缓存 STS，访问时按有效期触发预取或同步刷新；支持请求会话时长和配置刷新失败策略 |
| 凭据源与网络配置 | 默认使用 Core，也可显式传入 Token 源；支持 PAM 请求超时、代理和自定义 HTTP 客户端 |

Adapter 负责将 PAM 获取的 STS 接入腾讯云 SDK。身份认证由 Core 或自定义凭据源完成，角色访问授权由 IDaaS PAM 管理，业务 API 调用及云侧权限由腾讯云 SDK 和腾讯云控制。本文中的 STS、CLS 和 COS 示例用于演示接入方式，不代表仅支持这些业务操作。

## 安装

需要 Python 3.9 或更新版本。

本文说明仓库源码的能力；使用本文完整示例与配置时，请从源码安装。通过 PyPI 安装发行版时，请参阅对应版本文档。

### 从源码安装

获取源码后，在仓库根目录执行：

```bash
python -m pip install -e .
python -m pip install "tencentcloud-sdk-python-sts>=3.0.1450"
```

COS 场景使用 `python -m pip install -e ".[cos]"` 安装源码及 COS 依赖。

### 安装发行版

通用腾讯云 SDK 接入：

```bash
pip install cloud-idaas-akless-tencent-adapter
# 安装所调用产品的服务 SDK；下面的首次调用示例使用 STS
pip install "tencentcloud-sdk-python-sts>=3.0.1450"
```

通用凭据桥接依赖 `tencentcloud-sdk-python-common>=3.0.1450`，随 Adapter 自动安装；其他产品的服务 SDK 按需安装。

COS 接入使用额外依赖：

```bash
pip install "cloud-idaas-akless-tencent-adapter[cos]"
```

普通 COS 桶接入支持 `cos-python-sdk-v5>=1.9.21,<1.10`。高性能桶的对象操作需要提供 `CosS3Client.create_session()` 且满足[腾讯云高性能桶 SDK 接入要求](https://cloud.tencent.com/document/product/436/139721)的 COS SDK。本仓使用 `1.9.21` 验证普通桶签名和凭据轮转，使用 `1.9.46` 和模拟响应验证 `CreateSession` 签名。

## 快速开始

首次接入推荐使用 Core 管理 IDaaS 身份，按以下步骤完成配置和身份查询。已有 IDaaS Access Token 或自定义凭据源时，可使用[独立凭据源配置](#使用已有-token-或自定义凭据源)。

### 必要准备

准备以下资源与授权：

| 配置 | 获取方式与用途 |
| --- | --- |
| IDaaS 实例与应用 | 在 IDaaS 中配置应用认证方式，供 Core 获取 Access Token |
| 云账号与云角色 | 在 IDaaS PAM 中配置腾讯云账号、角色及访问授权 |
| `role_arn` | 使用 IDaaS 中云账号角色的外部标识；本仓参数名为 `role_arn` |
| PAM scope | 应用需获准申请 `urn:cloud:idaas:pam\|cloud_account_role:obtain_access_credential` |
| 网络与腾讯云权限 | 应用可访问 Token 端点、PAM Developer API 和目标腾讯云 API；角色具备所调用 API 的权限 |

身份认证配置见 [Core 接入指南](https://github.com/cloud-idaas/idaas-python-core-sdk/blob/main/README_zh.md)。Adapter 直接依赖 `cloud-idaas-core>=0.0.10b0`，无需单独安装 PAM Client SDK。

### 配置 IDaaS 身份

1. 以 [samples/cloud_idaas.json](samples/cloud_idaas.json) 为模板创建本机配置文件，替换实例 ID、应用 ID、认证信息和端点。按实际环境分别填写 `tokenEndpoint` 与 `developerApiEndpoint`；前者获取 IDaaS Token，后者调用 PAM。`developerApiEndpoint` 填写 HTTPS 服务地址（可含端口），不要附加 API 路径、查询参数或认证信息。
2. 将 `scope` 设置为 `urn:cloud:idaas:pam|cloud_account_role:obtain_access_credential`。
3. 模板使用 `CLIENT_SECRET_POST`，从 `IDAAS_CLIENT_SECRET` 环境变量读取应用密钥；运行前在进程环境中配置该变量。其他身份认证方式按 Core 指南配置。
4. 设置配置文件路径：

```bash
export CLOUD_IDAAS_CONFIG_PATH="/absolute/path/to/cloud_idaas.json"
```

后续示例调用 `IDaaSCredentialProviderFactory.init()` 加载配置并初始化 Core。也可用 `init(config_path="/absolute/path/to/cloud_idaas.json")` 显式指定文件。配置中的端点和凭据必须属于同一环境；密钥和 Token 不应写入代码或提交到仓库。

### 首次调用

将 `your-role-arn` 替换为 IDaaS 云角色的外部标识，然后运行：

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

可直接运行同一调用流程的 [STS 身份查询脚本](samples/get_caller_identity.py)。完成上述配置，并将脚本中的 `your-role-arn` 替换为实际角色标识后，在仓库根目录执行：

```bash
python samples/get_caller_identity.py
```

### 结果判定

调用成功后，核对返回的 `AccountId`、`Arn` 等身份信息是否符合预期账号和角色。身份查询成功表示该凭据可用于此次调用，不代表拥有其他业务 API 的权限。

## 使用示例

### CLS 主题查询

调用其他腾讯云产品时，安装对应服务 SDK，并将 `provider.get_sdk_credential()` 传给其客户端。[CLS 主题查询示例](samples/list_cls_topics.py) 需额外安装：

```bash
pip install "tencentcloud-sdk-python-cls>=3.0.1450"
```

完成快速开始中的身份配置，并替换示例脚本中的角色标识后，在仓库根目录执行：

```bash
python samples/list_cls_topics.py
```

### COS 列桶

完成上述 IDaaS 配置并安装 `[cos]` 后，使用 COS 工厂方法创建配置：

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

更多输出处理见 [COS 列桶示例](samples/list_cos_buckets.py)。`get_cos_config(region, **kwargs)` 可传入其他 `CosConfig` 配置项。调用该方法后，当前进程的 `qcloud_cos.cos_auth` 日志记录器会过滤 `DEBUG` 日志。

## 使用与兼容说明

### 长期运行与凭据刷新

| 接入方式 | 使用场景 |
| --- | --- |
| `provider.get_sdk_credential()` | 通用腾讯云客户端；每次请求读取当前凭据，可长期复用客户端 |
| `provider.get_cos_config(region)` | COS 客户端；签名时读取凭据，可长期复用客户端 |
| `provider.get_credentials()` | 获取当前 STS 快照；已返回的对象不会随 Provider 刷新，不宜固定用于长期运行的客户端 |

在客户端使用期间复用并保持 Provider 开启，应用结束时调用 `close()`；短任务使用示例中的 `with` 或 `try/finally`。关闭后拒绝凭据交付，已开始的 PAM 请求可继续完成，自建 HTTP 客户端在请求结束后释放。重复关闭安全；注入的 HTTP 客户端和凭据源仍由调用方管理。

刷新由访问触发：凭据临近过期时进行预取或同步刷新，空闲时不主动请求 PAM，过期凭据不会继续交付。

两个工厂方法的常用可选参数：

| 参数 | 默认行为与用途 |
| --- | --- |
| `duration_seconds` | 省略时使用 PAM 默认有效期；可请求 900–43200 秒，实际有效期以响应为准 |
| `async_credential_update_enabled` | `True`：后台预取；`False`：访问触发的预取在调用线程执行 |

### 升级到 0.0.6b0

请搭配 `cloud-idaas-core>=0.0.10b0`。PAM 的 `error_code` 可能从兜底值 `HTTP_500` 变为 `InvalidParameter.OverLimit` 等合法服务端错误码。判断 HTTP 状态请使用 `status_code` 或查看异常链中的类型（4xx 为 `ClientException`，5xx 为 `ServerException`）。POP 返回 HTTP 200、`code=401` 且无角色凭据时，按 401 客户端错误处理。可记录 `request_id` 关联排查，包括来自 `X-IDaaS-Request-Id` 的值。

从 `cloud_idaas.core` 导入 `classify_error`，传入捕获的异常即可查看 `kind`、`is_throttling` 和 `is_retryable`。500 `InvalidParameter.OverLimit` 表示限流，500 `UnauthorizedOperation` 属于权限拒绝，不可重试。

- **首次获取或 STS 硬过期**。并发调用共享一次刷新，仅限流时最多重试 3 次。2 秒预算限制可安排的退避。延迟唤醒会消耗后续等待额度，已安排的重试仍可在 3500 毫秒软预算（含网络耗时）和调用期限内发起。已发出的请求沿用原超时，超出软预算后返回的有效结果仍可使用。请勿在 HTTP 层叠加重试。
- **续期**。有效期内不做阻塞重试，普通失败（包括 401/403）保留有效凭据。预取失败后至 `stale` 前两种模式均可返回有效值。进入 `stale` 后，刷新失败或冷却期间只有默认的 `LENIENT` 可回退。需要此时报错可将 Provider 的 `stale_value_behavior` 设为 `StaleValueBehavior.STRICT`。
- **冷却**。首次获取失败没有本地冷却。续期失败的冷却基准依次为 1、2、4、8、10 秒，之后保持 10 秒，另加最多 20% 抖动。硬过期时仅重置一次本地冷却，保留有效的 `Retry-After` 限制（最长 60 秒）。无限制时首个调用立即刷新，失败后从 1 秒起重新冷却。冷却中不发请求，两种模式均不交付过期凭据。

### 身份切换

搭配 Core 0.0.10b0 时，在 `IDaaSPamTencentCloudCredentialsProvider` 上修改 `role_arn` 会清除旧身份的 STS 缓存和冷却状态，后续访问按新身份获取凭据。已返回的 STS 快照由调用方持有，仍受原有效期和云服务权限约束。

切换 IDaaS 应用或令牌来源时，请创建 Provider 并传入新的 `oidc_token_provider`，再让客户端使用它。COS 场景下，请将新角色或令牌来源传给 `get_cos_credential_provider()`，再用新 Provider 的配置创建 COS 客户端。

PAM STS 刷新策略独立于 Core 身份配置。完整可选参数见[工厂 API 注释](cloud_idaas/adapter/tencentcloud/pam/credential_factory.py)。

## 高级配置与排错

### 使用已有 Token 或自定义凭据源

已有具有上述 PAM scope 授权的 IDaaS Access Token 时，可显式提供端点、实例 ID 和凭据源，跳过 Core 工厂初始化：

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

文件应只包含 Token 内容，调用方负责在到期前更新。参数名 `oidc_token_provider` 是凭据源接口名称，此处提供的是调用 PAM 所需的 IDaaS Access Token。自定义源需实现 `get_oidc_token()`。

工厂未显式收到 `developer_api_endpoint`、`idaas_instance_id`、`oidc_token_provider` 中任一项时，会从已初始化的 Core 取得默认值。两个工厂方法均支持这三项参数。

| 环境变量 | 用途 |
| --- | --- |
| `CLOUD_IDAAS_CONFIG_PATH` | Core 配置文件路径 |
| `TENCENT_CLOUD_ROLE_ARN` | 未传 `role_arn` 时使用的角色标识 |
| `TENCENT_CLOUD_OIDC_TOKEN_FILE` | 仅直接构造 `IDaaSPamTencentCloudCredentialsProvider` 且未传凭据源时读取；工厂接入文件源使用上述显式写法 |

### 超时、代理与 HTTP 客户端

默认情况下，工厂复制 Core 的 HTTP 配置及已解析的代理设置。全部身份参数显式提供且 Core 未初始化时，使用默认 HTTP 配置。可通过 `http_configuration` 为 PAM 请求指定独立配置；以下示例接续已初始化的 Core：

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

- `connect_timeout`、`read_timeout` 单位为毫秒，范围为 2000–60000；未提供 HTTP 配置时默认分别为 5000、10000。工厂的同名关键字参数可覆盖配置中的超时。
- 代理使用 `http.use_https_proxy=True` 和 `http.https_proxy="http://proxy.example.com:3128"`；`False` 表示直连。沿用 Core 时，其代理可由配置文件的 `useHttpsProxy` / `httpsProxy` 或环境变量 `IDAAS_USE_HTTPS_PROXY` / `HTTPS_PROXY` 配置。
- Provider 创建后不会跟随原配置或环境变量变化。修改 Provider 的超时属性会在下次刷新时生效。
- 默认按需创建 HTTP 客户端、复用连接池且不重试。`http_configuration.user_agent` 可完整覆盖默认请求头。
- 注入 `http_client` 时需实现 `send(HttpRequest)`，其超时、TLS 和代理由调用方配置；此时不可再传独立超时参数或修改 Provider 超时属性。

上述配置仅作用于 PAM 请求。获取 IDaaS Token 和调用腾讯云业务 API 的网络配置，分别由 Core/凭据源和腾讯云客户端管理。

### 排查接入问题

| 现象 | 检查方向 |
| --- | --- |
| `IDaaSCredentialProviderFactoryNotInit` | 先完成 Core 初始化，或显式提供端点、实例 ID 和凭据源三项参数 |
| Token 获取失败或 PAM 返回 `invalid_access_token` | 核对环境、Token 端点、认证方式、有效期及 PAM scope 授权；文件源确认已及时更新 |
| PAM 拒绝获取角色凭据 | 核对 `role_arn`、云账号角色配置和 IDaaS 访问授权 |
| 腾讯云业务 API 拒绝访问 | 核对角色的腾讯云权限、API 地域及产品配置 |
| `ExpiredCredential` / `InvalidExpiration` | 前者表示凭据已过期；若刷新失败，从异常链查看原因。后者表示 PAM 响应期限格式非法 |
| `ConflictingHttpConfiguration` | 注入 HTTP 客户端时，在该客户端上配置超时 |
| `CredentialProviderClosed` | Provider 已关闭，应在客户端停止使用后再关闭 |

首次获取凭据失败时没有缓存可回退。缓存过期后刷新失败会报 `ExpiredCredential`，不受刷新失败策略影响。

PAM 异常保留可用的 `error_code`、`request_id` 和 `status_code`。使用通过校验的标识符关联排查，不要记录原始响应。通过 `cause` / `__cause__` 查看脱敏后的底层原因。区分 Core Token、PAM 和腾讯云业务 API 的报错位置，再检查对应配置。

## 更多文档

- [Core 接入指南](https://github.com/cloud-idaas/idaas-python-core-sdk/blob/main/README_zh.md)：身份认证与 Core 配置。
- [配置模板](samples/cloud_idaas.json)：快速开始使用的身份配置。
- [STS 身份查询](samples/get_caller_identity.py)、[CLS 主题查询](samples/list_cls_topics.py)、[COS 列桶](samples/list_cos_buckets.py)：完整可运行示例。
- [变更记录](CHANGELOG.md)：版本变化与升级条件。
- [贡献指南](CONTRIBUTING_zh.md)：开发环境、测试与贡献说明。
- [发布维护说明](RELEASING.md)：面向维护者的发布步骤。

## 反馈与许可证

- 问题反馈：[GitHub Issues](https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/issues)，或邮件联系 cloudidaas@list.alibaba-inc.com。
- 提交问题时，请提供 Adapter、Core、腾讯云 SDK 和 Python 版本、最小复现步骤，以及可用的错误码、请求 ID 和状态码；不要提交密钥、Token 或完整凭据响应。
- 许可证：[Apache License 2.0](LICENSE)。

# 贡献指南

简体中文 | [English](CONTRIBUTING.md)

本文面向修改 SDK 代码或文档的贡献者。集成 SDK 的安装与调用方式见 [README](README_zh.md)。

## 开发环境与测试

在仓库根目录、已激活的独立 Python 环境中执行以下命令。推荐使用 Python 3.11，与 CI 的默认依赖测试环境一致：

```bash
python -m pip install ".[dev]"
python -m pytest --import-mode=importlib -o pythonpath= -o addopts= -q
```

`[dev]` 安装 pytest、覆盖率工具及 COS 测试依赖。本仓 pytest 用于离线单元和回归验证，不证明真实 IDaaS/PAM 或腾讯云环境连通。真实环境调用使用 [README 中的示例](README_zh.md#使用示例)，并单独配置身份、授权和网络。

CI 另使用 Python 3.9 验证最低依赖组合，版本固定参数见[测试工作流](.github/workflows/test.yml)。发布步骤见[发布维护说明](RELEASING.md)。

## 提交问题与改动

说明问题或改动目的，并提供相关版本、最小复现步骤和适用的验证结果。不要提交密钥、Token 或完整凭据响应。代码风格保持与项目一致；修改公开接口时同步相关文档和示例。

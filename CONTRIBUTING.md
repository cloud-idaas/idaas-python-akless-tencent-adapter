# Contributing

English | [简体中文](CONTRIBUTING_zh.md)

This guide is for contributors changing SDK code or documentation. For SDK installation and API usage, see the [README](README.md).

## Development setup and tests

Run the following commands from the repository root in an activated, isolated Python environment. Python 3.11 is recommended to match CI's default-dependency test environment:

```bash
python -m pip install ".[dev]"
python -m pytest --import-mode=importlib -o pythonpath= -o addopts= -q
```

The `[dev]` extra installs pytest, coverage tooling and COS test dependencies. The repository's pytest suite provides offline unit and regression checks; it does not establish connectivity to real IDaaS/PAM or Tencent Cloud environments. Use the [README examples](README.md#examples) for real calls, with identity, permissions and network settings configured separately.

CI also tests the minimum dependency combination on Python 3.9; see the pinned versions in the [test workflow](.github/workflows/test.yml). Publishing steps are in [release maintenance](RELEASING.md).

## Reporting issues and contributing changes

Explain the problem or purpose of the change and include relevant versions, minimal reproduction steps and applicable validation results. Do not submit keys, tokens or complete credential responses. Follow the existing project style and update related documentation and examples when public interfaces change.

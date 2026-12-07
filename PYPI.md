# IDaaS Akless Adapter for Tencent Cloud

Obtain Tencent Cloud STS credentials through IDaaS PAM and use them with Tencent Cloud service clients or the COS SDK. The adapter caches the credentials and refreshes them on access.

## Install

Requires Python 3.9 or later.

```bash
python -m pip install cloud-idaas-akless-tencent-adapter
```

Install the Tencent Cloud SDK for the service you call. For COS, install the optional dependency with `python -m pip install "cloud-idaas-akless-tencent-adapter[cos]"`.

## Documentation and examples for 0.0.4b0

- [English guide][guide-en] and [简体中文指南][guide-zh]
- [IDaaS configuration template][config]
- [STS caller identity][sts], [CLS topic listing][cls], and [COS bucket listing][cos]
- [Changelog][changelog]

[guide-en]: https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/blob/v0.0.4b0/README.md
[guide-zh]: https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/blob/v0.0.4b0/README_zh.md
[config]: https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/blob/v0.0.4b0/samples/cloud_idaas.json
[sts]: https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/blob/v0.0.4b0/samples/get_caller_identity.py
[cls]: https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/blob/v0.0.4b0/samples/list_cls_topics.py
[cos]: https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/blob/v0.0.4b0/samples/list_cos_buckets.py
[changelog]: https://github.com/cloud-idaas/idaas-python-akless-tencent-adapter/blob/v0.0.4b0/CHANGELOG.md

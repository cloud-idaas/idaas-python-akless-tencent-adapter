"""IDaaS AKless Tencent Cloud Adapter.

Provides AKless authentication for Tencent Cloud services via IDaaS PAM
STS temporary credentials.
"""

from cloud_idaas.adapter.tencentcloud.domain import (
    CLOUD_ACCOUNT_ROLE_ACCESS_CREDENTIAL,
    CLOUD_ACCOUNT_ROLE_EXTERNAL_ID,
    OBTAIN_ACCESS_CREDENTIAL_PATH,
    TENCENT_CLOUD_EXPIRATION,
    TENCENT_CLOUD_SECRET_ID,
    TENCENT_CLOUD_SECRET_KEY,
    TENCENT_CLOUD_STS_TOKEN,
    TENCENT_CLOUD_TOKEN,
)
from cloud_idaas.adapter.tencentcloud.pam import (
    IDaaSPamAklessCredentialFactory,
    IDaaSPamTencentCloudCOSCredentialsProvider,
    IDaaSPamTencentCloudCredentialsProvider,
)

from importlib import metadata  # isort: skip

try:
    __version__ = metadata.version(__package__)
except metadata.PackageNotFoundError:
    __version__ = ""
del metadata

__author__ = "AlibabaCloud IDaaS Team"

__all__ = [
    "CLOUD_ACCOUNT_ROLE_ACCESS_CREDENTIAL",
    "CLOUD_ACCOUNT_ROLE_EXTERNAL_ID",
    "OBTAIN_ACCESS_CREDENTIAL_PATH",
    "TENCENT_CLOUD_EXPIRATION",
    "TENCENT_CLOUD_SECRET_ID",
    "TENCENT_CLOUD_SECRET_KEY",
    "TENCENT_CLOUD_STS_TOKEN",
    "TENCENT_CLOUD_TOKEN",
    "IDaaSPamAklessCredentialFactory",
    "IDaaSPamTencentCloudCOSCredentialsProvider",
    "IDaaSPamTencentCloudCredentialsProvider",
]

"""Query Tencent Cloud identity after configuring IDaaS and replacing the role identifier.

Install the service SDK: pip install "tencentcloud-sdk-python-sts>=3.0.1450".
"""

from tencentcloud.sts.v20180813 import models, sts_client

from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory
from cloud_idaas.core import IDaaSCredentialProviderFactory


def main():
    IDaaSCredentialProviderFactory.init()

    with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
        role_arn="your-role-arn",
    ) as provider:
        client = sts_client.StsClient(provider.get_sdk_credential(), "ap-guangzhou")
        response = client.GetCallerIdentity(models.GetCallerIdentityRequest())
        print(response.to_json_string())


if __name__ == "__main__":
    main()

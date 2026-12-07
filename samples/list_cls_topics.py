"""List CLS topics after configuring IDaaS and replacing the role identifier.

Install the service SDK: pip install "tencentcloud-sdk-python-cls>=3.0.1450".
"""

from tencentcloud.cls.v20201016 import cls_client, models

from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory
from cloud_idaas.core import IDaaSCredentialProviderFactory


def main():
    IDaaSCredentialProviderFactory.init()

    with IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
        role_arn="your-role-arn",
        duration_seconds=1800,
    ) as provider:
        credential = provider.get_sdk_credential()

        region = "ap-guangzhou"
        client = cls_client.ClsClient(credential, region)

        request = models.DescribeTopicsRequest()
        response = client.DescribeTopics(request)
        for topic in response.Topics:
            print(f"TopicId: {topic.TopicId} | TopicName: {topic.TopicName} | LogsetId: {topic.LogsetId}")


if __name__ == "__main__":
    main()

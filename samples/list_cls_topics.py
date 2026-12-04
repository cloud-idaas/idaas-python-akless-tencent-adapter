from tencentcloud.cls.v20201016 import cls_client, models

from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory
from cloud_idaas.core import IDaaSCredentialProviderFactory


def main():
    # 1.Initialize IDaaS Core SDK
    IDaaSCredentialProviderFactory.init()

    # 2. Create TencentCloud credential via factory
    #    roleArn: the Cloud Account Role external identifier configured in IDaaS
    provider = IDaaSPamAklessCredentialFactory.get_tencent_cloud_credentials_provider(
        role_arn="your-role-arn",
        # Optional: request 1800 seconds (allowed range: 900–43200).
        # Without this option, PAM uses the default duration.
        duration_seconds=1800,
    )
    credential = provider.get_sdk_credential()

    # 3. Use TencentCloud credential to create TencentCloud client
    region = "ap-guangzhou"
    client = cls_client.ClsClient(credential, region)

    # 4. Use TencentCloud client to call TencentCloud API
    #    DescribeTopics: list CLS topics
    request = models.DescribeTopicsRequest()
    response = client.DescribeTopics(request)
    for topic in response.Topics:
        print(f"TopicId: {topic.TopicId} | TopicName: {topic.TopicName} | LogsetId: {topic.LogsetId}")


if __name__ == "__main__":
    main()

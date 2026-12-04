from qcloud_cos import CosS3Client

from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory
from cloud_idaas.core import IDaaSCredentialProviderFactory


def main():
    # 1.Initialize IDaaS Core SDK
    IDaaSCredentialProviderFactory.init()

    # 2. Create TencentCloud COS credential provider via factory
    #    roleArn: the Cloud Account Role external identifier configured in IDaaS
    cos_provider = IDaaSPamAklessCredentialFactory.get_cos_credential_provider(
        role_arn="your-role-arn",
        # Optional: request 1800 seconds (allowed range: 900–43200).
        # Without this option, PAM uses the default duration.
        duration_seconds=1800,
    )

    # 3. Create TencentCloud COS client via credential provider
    region = "ap-guangzhou"
    cos_config = cos_provider.get_cos_config(region=region)
    cos_client = CosS3Client(cos_config)

    # 4. Use TencentCloud COS client to call TencentCloud API
    #    listBuckets: list COS buckets
    response = cos_client.list_buckets()
    for bucket in response.get("Buckets", {}).get("Bucket", []):
        print(f"Bucket: {bucket['Name']} | Region: {bucket['Location']} | CreateDate: {bucket['CreationDate']}")


if __name__ == "__main__":
    main()

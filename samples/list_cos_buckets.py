from qcloud_cos import CosS3Client

from cloud_idaas.adapter.tencentcloud.pam import IDaaSPamAklessCredentialFactory
from cloud_idaas.core import IDaaSCredentialProviderFactory


def main():
    IDaaSCredentialProviderFactory.init()

    cos_provider = IDaaSPamAklessCredentialFactory.get_cos_credential_provider(
        role_arn="your-role-arn",
        duration_seconds=1800,
    )
    try:
        region = "ap-guangzhou"
        cos_config = cos_provider.get_cos_config(region=region)
        cos_client = CosS3Client(cos_config)

        response = cos_client.list_buckets()
        buckets = (response.get("Buckets") or {}).get("Bucket") or []
        if not buckets:
            print("No buckets found.")
            return
        for bucket in buckets:
            print(f"Bucket: {bucket['Name']} | Region: {bucket['Location']} | CreateDate: {bucket['CreationDate']}")
    finally:
        cos_provider.close()


if __name__ == "__main__":
    main()

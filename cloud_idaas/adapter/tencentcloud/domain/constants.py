"""IDaaS AKless Adapter constants.

Defines credential field keys and PAM Developer API request constants.
"""

# ── Credential Constants ──────────────────────────────────────────────

CLOUD_ACCOUNT_ROLE_ACCESS_CREDENTIAL = "cloudAccountRoleAccessCredential"
"""Top-level key in the PAM response that wraps the STS credential."""

TENCENT_CLOUD_STS_TOKEN = "tencentCloudStsToken"
"""Key within the credential wrapper that contains the Tencent Cloud STS token fields."""

TENCENT_CLOUD_SECRET_ID = "tmpSecretId"
"""Temporary SecretId returned by PAM."""

TENCENT_CLOUD_SECRET_KEY = "tmpSecretKey"
"""Temporary SecretKey returned by PAM."""

TENCENT_CLOUD_TOKEN = "token"
"""Session token returned by PAM."""

TENCENT_CLOUD_EXPIRATION = "expiration"
"""ISO-8601 UTC expiration timestamp of the STS credential."""

# ── Request Constants ─────────────────────────────────────────────────

OBTAIN_ACCESS_CREDENTIAL_PATH = "/v2/%s/cloudAccountRoles/_/actions/obtainAccessCredential"
"""PAM Developer API path template; ``%s`` is replaced with the IDaaS instance ID."""

CLOUD_ACCOUNT_ROLE_EXTERNAL_ID = "cloudAccountRoleExternalId"
"""Query-parameter name that identifies which cloud-account role to assume."""

CLOUD_ACCOUNT_ROLE_DURATION_SECONDS = "durationSeconds"
"""Optional query parameter for the requested STS duration in seconds."""

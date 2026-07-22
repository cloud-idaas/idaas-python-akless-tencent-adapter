"""Shared test fixtures for the IDaaS AKless Tencent Cloud adapter tests."""

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from tencentcloud.common.credential import Credential

SAMPLE_SECRET_ID = "test-secret-id"
SAMPLE_SECRET_KEY = "test-secret-key"
SAMPLE_TOKEN = "test-token"
SAMPLE_EXPIRATION_STR = "2099-12-31T23:59:59Z"
SAMPLE_EXPIRATION_DATETIME = datetime(2099, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
SAMPLE_OIDC_TOKEN = "test-oidc-token-value"


@pytest.fixture
def mock_credential():
    """A pre-built Tencent Cloud Credential with sample STS values."""
    return Credential(SAMPLE_SECRET_ID, SAMPLE_SECRET_KEY, SAMPLE_TOKEN)


@pytest.fixture
def mock_oidc_token_provider():
    """A mock OidcTokenProvider that returns a fixed OIDC token."""
    provider = MagicMock()
    provider.get_oidc_token.return_value = SAMPLE_OIDC_TOKEN
    return provider


@pytest.fixture
def sample_sts_response():
    """A sample successful PAM API response dictionary."""
    return {
        "cloudAccountRoleAccessCredential": {
            "tencentCloudStsToken": {
                "tmpSecretId": SAMPLE_SECRET_ID,
                "tmpSecretKey": SAMPLE_SECRET_KEY,
                "token": SAMPLE_TOKEN,
                "expiration": SAMPLE_EXPIRATION_STR,
            }
        }
    }


@pytest.fixture
def sample_sts_response_body(sample_sts_response):
    """The sample PAM API response serialized as a JSON string."""
    return json.dumps(sample_sts_response)

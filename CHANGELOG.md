# Changelog

## 0.0.6b0

- Use `cloud-idaas-core>=0.0.10b0` to classify PAM failures and preserve validated codes and request IDs, including `X-IDaaS-Request-Id`. A POP 200 with `code=401` and no credential payload maps to a 401 client error.
- **Migration** — Use `status_code` or `classify_error(exc)` for routing errors. A service code such as `InvalidParameter.OverLimit` can replace the fallback `HTTP_500`. A 500 `InvalidParameter.OverLimit` is throttling. A 500 `UnauthorizedOperation` is an authorization denial and cannot be retried.
- Share up to three throttling retries on first STS fetch or after expiry. The 2-second sleep allowance and 3500 ms retry start budget leave in-flight timeouts unchanged.
- Preserve valid STS credentials on ordinary renewal errors, including 401/403. After the stale threshold, use `STRICT` to surface a failed refresh. Cooldown starts at a 1-second base after failed renewal or post-expiry refresh. Never return expired credentials.
- Publish token and expiration diagnostics only after a validated cache update.

## 0.0.5b0

- Standardize User-Agent with the initiating SDK first, independent package versions, runtime and OS details, and a 512-byte header budget.
- Require cloud-idaas-core 0.0.10b0 for primary SDK identification.
- Sanitize diagnostic labels and fall back safely for invalid overrides; keep shared Core token requests isolated from downstream components.
- Changing the role on the base provider discards the prior STS cache and cooldown with Core 0.0.9b0.
- With Core 0.0.9b0, preserve refresh cooldown and safe read-timeout diagnostics, and stop cached STS delivery when PAM denies the role.
- Require Core 0.0.9b0 or later.

## 0.0.4b0

- Require Core `>=0.0.8b0` instead of `>=0.0.7b0`.
- Inherit Core HTTP settings in both factories and allow independent PAM HTTP configuration. Resolve the PAM proxy route at provider creation and reuse it when timeouts change. Injected HTTP clients manage their own proxy settings.
- Reuse PAM connections and apply timeout changes on the next refresh. Closing rejects new requests and credential delivery, releases owned clients after active requests finish, and leaves injected clients and token sources caller-owned.
- Support the COS provider as a context manager. Keep signing keys and request tokens on one STS snapshot across refreshes.
- Reject invalid endpoints, blank token fields and invalid or expired STS deadlines. Use the earliest returned deadline and never deliver expired cached credentials.
- Preserve error types, normal descriptions, error codes, request IDs, status codes and nested refresh causes where available, while redacting credential values. Distinguish expired credentials from invalid expiration formats.
- Keep the `HTTP_<status>` error code for HTTP failures without a PAM business error code.
- Include the adapter component in the default User-Agent.
- Verify tests, version tags, distributions and wheel installation before publishing; exclude development materials from distributions.

## 0.0.2-beta

- Accept an optional STS duration and prefetch asynchronously by default.
- Keep the COS signer and request header on the same STS credential generation.

## 0.0.1-beta

- Provides adapters for Tencent Cloud General and COS CredentialsProviders.

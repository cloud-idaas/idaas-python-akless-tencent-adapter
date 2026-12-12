0.0.5b0 (unreleased)
- Changing the role on the base provider discards the prior STS cache and cooldown with Core 0.0.9b0.
- With Core 0.0.9b0, preserve refresh cooldown and safe read-timeout diagnostics, and stop cached STS delivery when PAM denies the role.
- Keep the minimum Core dependency at 0.0.8b0. Upgrade both packages to enable the complete refresh behavior.

0.0.4b0
- Require Core `>=0.0.8b0` instead of `>=0.0.7b0`.
- Inherit Core HTTP settings in both factories and allow independent PAM HTTP configuration. Resolve the PAM proxy route at provider creation and reuse it when timeouts change. Injected HTTP clients manage their own proxy settings.
- Reuse PAM connections and apply timeout changes on the next refresh. Closing rejects new requests and credential delivery, releases owned clients after active requests finish, and leaves injected clients and token sources caller-owned.
- Support the COS provider as a context manager. Keep signing keys and request tokens on one STS snapshot across refreshes.
- Reject invalid endpoints, blank token fields and invalid or expired STS deadlines. Use the earliest returned deadline and never deliver expired cached credentials.
- Preserve error types, normal descriptions, error codes, request IDs, status codes and nested refresh causes where available, while redacting credential values. Distinguish expired credentials from invalid expiration formats.
- Keep the `HTTP_<status>` error code for HTTP failures without a PAM business error code.
- Include the adapter component in the default User-Agent.
- Verify tests, version tags, distributions and wheel installation before publishing; exclude development materials from distributions.

0.0.2-beta
- Accept an optional STS duration and prefetch asynchronously by default.
- Keep the COS signer and request header on the same STS credential generation.

0.0.1-beta
- Provides adapters for Tencent Cloud General and COS CredentialsProviders.

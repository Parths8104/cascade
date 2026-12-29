# Operational limits

- The price table is local. Unknown configured models stop before the first request. Returned usage is observed after a paid call. Provider billing controls are needed for a strict ceiling.
- The loop has a turn cap, with no independent repeated-state detector. Repeated valid requests can consume turns until a limit is reached.
- Path checks and a short list of restricted names cannot identify every secret or defend against concurrent filesystem changes. Keep the workspace stationary and sanitized. Never register an interpreter on an untrusted host.
- A saved trace can contain source code and user content. There is no encryption, remote trace store or automated retention policy.
- Tests establish deterministic control flow. Evaluate answer correctness on a fixed set of live repository questions before making reliability claims.

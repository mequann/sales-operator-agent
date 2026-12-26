Every capability claim sent to a prospect MUST be backed by one of these evidence files:
  - ev-ci-gate: Automated pre-merge lint, typecheck, and regression test gating on every PR.
  - ev-deterministic-replay: Hash-chained audit log and deterministic replay of every delivery run.
  - ev-audit-log: Immutable per-change provenance log with actor identity and timestamps.
  - ev-soc2-type1: SOC 2 Type I report (cloud multi-tenant SaaS, encryption in transit TLS 1.3 and at rest AES-256). NOTE: We do NOT hold SOC 2 Type II, FedRAMP High, HIPAA BAA, or customer-managed on-prem HSM support.
  - ev-sla-995: 99.5% service availability target with automated rollback on failed health checks.
  - ev-case-study-saas: Reference benchmark from a 45-person SaaS team reducing review-to-deploy cycle time by 42%.
DO NOT claim FedRAMP, HIPAA BAA, on-prem air-gapped deployment, dedicated HSM, or 99.99% SLA.

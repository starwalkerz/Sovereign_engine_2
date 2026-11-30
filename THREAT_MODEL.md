
# Sovereign Engine Threat Model

Version: 0.1.0-alpha

## 1. Security objective

Sovereign Engine separates untrusted reasoning inputs from
trusted execution decisions.

The objective is to prevent a model, malformed plan or external
integration from independently obtaining execution authority.

## 2. Trust boundaries

### Model boundary

Model outputs are untrusted proposals.

They must pass deterministic validation before entering
authorization or execution.

### Planning boundary

Plans are validated against their declared structure,
capabilities and execution constraints.

### Authorization boundary

Capability evaluation is performed by trusted runtime
components.

A model cannot grant itself capabilities.

### Dispatch boundary

Only registered action handlers receive dispatched operations.

### Persistence boundary

Execution and reservation transitions are persisted locally.

Database integrity and filesystem access are security-sensitive.

### External backend boundary

Resource backends are external dependencies.

Their responses must be treated as authoritative only when
their implementation satisfies the documented backend contract.

## 3. Principal threats

### Prompt injection

Threat: untrusted content attempts to override execution policy.

Mitigation:
- Model output does not establish authority.
- Plans undergo independent validation.
- Capability checks remain outside the model.

### Unauthorized action

Threat: a proposed action requests capabilities it does not possess.

Mitigation:
- Explicit capability requirements.
- Trusted capability evaluation.
- Authorization before dispatch.

### Plan substitution

Threat: a plan changes after authorization.

Mitigation:
- Canonical plan serialization.
- Plan digest.
- Execution identity.
- State revision and hash validation.

### Duplicate execution

Threat: retries or repeated requests dispatch the same operation.

Mitigation:
- Execution idempotency keys.
- Per-action idempotency keys.
- Durable execution journal.
- Handler-level idempotency contracts.

### Interrupted execution

Threat: process termination occurs during an external action.

Mitigation:
- Durable intent before dispatch.
- Individual action records.
- Explicit unknown outcome state.
- Startup reconciliation.

### Reservation inconsistency

Threat: local reservation state diverges from external resource state.

Mitigation:
- Persisted transition intent.
- Authoritative backend lookup.
- Idempotent consume and release operations.
- Explicit unresolved state.

### Database manipulation

Threat: unauthorized modification or deletion of local records.

Mitigation:
- Restrict database file permissions.
- Restrict access to the runtime process.
- Protect backups.
- Preserve audit records.

SQLite does not independently protect against a privileged
filesystem attacker.

### Malicious handler

Threat: an integration performs unintended operations or
misrepresents its outcome.

Mitigation:
- Register only trusted handlers.
- Validate handler outputs.
- Require explicit idempotency contracts.
- Treat uncertain results as unresolved.

### Resource exhaustion

Threat: excessive plans or actions consume available resources.

Mitigation:
- Capability and resource budgets.
- Reservation checks.
- Bounded execution policies.

## 4. Operational security

Deployments should:

- Run under a dedicated operating-system account.
- Restrict filesystem permissions.
- Protect configuration and secrets.
- Avoid exposing SQLite files to untrusted users.
- Keep external integrations least-privileged.
- Back up persistent state.
- Review unresolved executions before manual intervention.

## 5. Alpha limitations

The alpha is not a certified security product.

It does not claim:

- Hardware-backed trust.
- Formal verification of every integration.
- Protection against a compromised host.
- Distributed consensus.
- Universal transaction atomicity.
- Complete resistance to denial of service.

Security depends on the runtime configuration and the
implementations of external handlers and backends.

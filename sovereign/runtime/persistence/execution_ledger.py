class SQLiteExecutionLedger:
    def claim(
        self,
        *,
        execution_id: str,
        idempotency_key: str,
        plan_digest: str,
        worker_id: str,
        lease_seconds: int,
    ) -> ClaimResult: ...

    def start(self, claim: ExecutionClaim) -> ClaimResult: ...

    def renew(
        self,
        claim: ExecutionClaim,
        *,
        lease_seconds: int,
    ) -> ClaimResult: ...

    def complete(
        self,
        claim: ExecutionClaim,
        *,
        result_digest: str,
    ) -> ClaimResult: ...

    def fail(
        self,
        claim: ExecutionClaim,
        *,
        failure_code: str,
    ) -> ClaimResult: ...

    def mark_unknown_outcome(
        self,
        claim: ExecutionClaim,
        *,
        reason: str,
    ) -> ClaimResult: ...

    def recover_expired(self) -> tuple[ExecutionClaim, ...]: ...

    def get(
        self,
        execution_id: str,
        idempotency_key: str,
    ) -> ExecutionClaim | None: ...

"""Claim verification and evidence-reference validation."""

from __future__ import annotations

from dataclasses import replace

from sovereign.core.errors import Error, ErrorCode
from sovereign.core.result import Err, Ok, Result
from sovereign.evidence.claims import Claim, ClaimStatus
from sovereign.evidence.ledger import EvidenceStore, verify_evidence_record
from sovereign.evidence.verification import (
    VerificationOutcome,
    VerificationRecord,
)


def apply_verification(
    claim: Claim,
    verification: VerificationRecord,
    evidence_store: EvidenceStore,
) -> Result[Claim, Error]:
    """Validate a verification record and return a new claim projection."""

    if verification.claim_id != claim.claim_id:
        return Err(
            Error(
                code=ErrorCode.EVIDENCE_INVALID,
                message="Verification references a different claim.",
            )
        )

    if not set(verification.evidence_ids).issubset(
        set(claim.evidence_ids)
    ):
        return Err(
            Error(
                code=ErrorCode.EVIDENCE_INVALID,
                message=(
                    "Verification references evidence not attached "
                    "to the claim."
                ),
            )
        )

    for evidence_id in verification.evidence_ids:
        found = evidence_store.get(evidence_id)

        if found.is_err():
            return Err(found.unwrap_err())

        integrity = verify_evidence_record(found.unwrap())

        if integrity.is_err():
            return Err(integrity.unwrap_err())

        if not integrity.unwrap():
            return Err(
                Error(
                    code=ErrorCode.VERIFICATION_FAILED,
                    message=f"Evidence integrity failed: {evidence_id}",
                )
            )

    if verification.outcome == VerificationOutcome.SUPPORTED:
        status = ClaimStatus.SUPPORTED
    elif verification.outcome == VerificationOutcome.CONTRADICTED:
        status = ClaimStatus.CONTRADICTED
    elif verification.outcome == VerificationOutcome.INDETERMINATE:
        status = ClaimStatus.INDETERMINATE
    else:
        return Err(
            Error(
                code=ErrorCode.VERIFICATION_FAILED,
                message="Invalid verification cannot update a claim.",
            )
        )

    return Ok(replace(claim, status=status))

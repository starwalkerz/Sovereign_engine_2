
"""Claims and their relationships to evidence."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ClaimOrigin(StrEnum):
    USER = "user"
    MODEL = "model"
    INTEGRATION = "integration"
    DETERMINISTIC_RULE = "deterministic_rule"
    HUMAN_REVIEW = "human_review"


class ClaimStatus(StrEnum):
    PROPOSED = "proposed"
    UNDER_REVIEW = "under_review"
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    VERIFIED = "verified"
    INDETERMINATE = "indeterminate"
    WITHDRAWN = "withdrawn"


@dataclass(frozen=True, slots=True)
class Claim:
    """A proposition with explicit origin and evidence references."""

    claim_id: str
    proposition: str
    origin: ClaimOrigin
    creator: str
    created_at: str
    evidence_ids: tuple[str, ...] = ()
    status: ClaimStatus = ClaimStatus.PROPOSED

    def __post_init__(self) -> None:
        for name, value in (
            ("claim_id", self.claim_id),
            ("proposition", self.proposition),
            ("creator", self.creator),
            ("created_at", self.created_at),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")

        if not isinstance(self.evidence_ids, tuple):
            object.__setattr__(
                self,
                "evidence_ids",
                tuple(self.evidence_ids),
            )

        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must not contain duplicates")

        if any(not item.strip() for item in self.evidence_ids):
            raise ValueError("evidence_ids cannot contain empty values")


from dataclasses import replace

from sovereign.core.errors import Error, ErrorCode
from sovereign.core.result import Err, Ok, Result
from sovereign.evidence.ledger import EvidenceStore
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

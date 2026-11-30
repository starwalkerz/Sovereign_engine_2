
"""Evidence, claims, provenance and verification subsystem."""

from sovereign.evidence.claim_service import apply_verification
from sovereign.evidence.claims import (
    Claim,
    ClaimOrigin,
    ClaimStatus,
)
from sovereign.evidence.contradiction import (
    ClaimRelation,
    ClaimRelationship,
    RelationOrigin,
)
from sovereign.evidence.ledger import (
    EvidenceStore,
    InMemoryEvidenceLedger,
    create_evidence,
    verify_evidence_record,
)
from sovereign.evidence.models import (
    EvidenceClass,
    EvidenceRecord,
)
from sovereign.evidence.verification import (
    VerificationMethod,
    VerificationOutcome,
    VerificationRecord,
)

__all__ = [
    "apply_verification",
    "Claim",
    "ClaimOrigin",
    "ClaimRelation",
    "ClaimRelationship",
    "ClaimStatus",
    "EvidenceClass",
    "EvidenceRecord",
    "EvidenceStore",
    "InMemoryEvidenceLedger",
    "RelationOrigin",
    "VerificationMethod",
    "VerificationOutcome",
    "VerificationRecord",
    "create_evidence",
    "verify_evidence_record",
]

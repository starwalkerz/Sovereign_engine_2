
from sovereign.core.provenance import Provenance, ProvenanceKind
from sovereign.core.types import TrustLevel
from sovereign.evidence.claims import (
    Claim,
    ClaimOrigin,
    ClaimStatus,
)
from sovereign.evidence.claim_service import apply_verification
from sovereign.evidence.ledger import (
    InMemoryEvidenceLedger,
    create_evidence,
)
from sovereign.evidence.models import EvidenceClass
from sovereign.evidence.verification import (
    VerificationMethod,
    VerificationOutcome,
    VerificationRecord,
)


def make_ledger():
    provenance = Provenance(
        kind=ProvenanceKind.FILE,
        source_id="source-1",
        source_name="source.txt",
        collected_at="2026-11-30T12:00:00Z",
        collector="test",
        trust_level=TrustLevel.EXTERNAL,
    )

    evidence = create_evidence(
        evidence_id="evidence-1",
        evidence_class=EvidenceClass.RAW,
        content={"observation": "value is 42"},
        provenance=provenance,
        media_type="application/json",
        description="Observation",
    ).unwrap()

    ledger = InMemoryEvidenceLedger()
    ledger.add(evidence).unwrap()
    return ledger


def make_claim():
    return Claim(
        claim_id="claim-1",
        proposition="The observed value is 42.",
        origin=ClaimOrigin.MODEL,
        creator="local-model",
        created_at="2026-11-30T12:00:00Z",
        evidence_ids=("evidence-1",),
    )


def make_verification(outcome=VerificationOutcome.SUPPORTED):
    return VerificationRecord(
        verification_id="verification-1",
        claim_id="claim-1",
        outcome=outcome,
        method=VerificationMethod.SOURCE_COMPARISON,
        evaluator="verification-service",
        evaluated_at="2026-11-30T12:01:00Z",
        evidence_ids=("evidence-1",),
        rationale="The source contains the stated observation.",
        procedure_version="source-comparison-v1",
    )


def test_claim_starts_as_proposed():
    assert make_claim().status == ClaimStatus.PROPOSED


def test_supported_verification_updates_claim():
    result = apply_verification(
        make_claim(),
        make_verification(),
        make_ledger(),
    )

    assert result.unwrap().status == ClaimStatus.SUPPORTED


def test_contradicted_verification_updates_claim():
    result = apply_verification(
        make_claim(),
        make_verification(VerificationOutcome.CONTRADICTED),
        make_ledger(),
    )

    assert result.unwrap().status == ClaimStatus.CONTRADICTED


def test_indeterminate_verification_updates_claim():
    result = apply_verification(
        make_claim(),
        make_verification(VerificationOutcome.INDETERMINATE),
        make_ledger(),
    )

    assert result.unwrap().status == ClaimStatus.INDETERMINATE


def test_wrong_claim_reference_rejected():
    verification = make_verification()

    from dataclasses import replace
    verification = replace(verification, claim_id="other")

    result = apply_verification(
        make_claim(),
        verification,
        make_ledger(),
    )

    assert result.is_err()


def test_unattached_evidence_reference_rejected():
    verification = make_verification()

    from dataclasses import replace
    verification = replace(
        verification,
        evidence_ids=("unattached-evidence",),
    )

    result = apply_verification(
        make_claim(),
        verification,
        make_ledger(),
    )

    assert result.is_err()


def test_model_assessment_cannot_self_support():
    import pytest

    with pytest.raises(ValueError):
        make_verification(
            VerificationOutcome.SUPPORTED
        ).__class__(
            verification_id="model-verification",
            claim_id="claim-1",
            outcome=VerificationOutcome.SUPPORTED,
            method=VerificationMethod.MODEL_ASSESSMENT,
            evaluator="local-model",
            evaluated_at="2026-11-30T12:01:00Z",
            evidence_ids=("evidence-1",),
            rationale="The model agrees with itself.",
            procedure_version="model-v1",
        )

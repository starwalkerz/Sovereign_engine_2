
from sovereign.core.provenance import Provenance, ProvenanceKind
from sovereign.core.types import TrustLevel
from sovereign.evidence.ledger import (
    InMemoryEvidenceLedger,
    create_evidence,
    verify_evidence_record,
)
from sovereign.evidence.models import EvidenceClass


def provenance():
    return Provenance(
        kind=ProvenanceKind.FILE,
        source_id="file-001",
        source_name="report.txt",
        collected_at="2026-11-30T12:00:00Z",
        collector="filesystem-adapter",
        trust_level=TrustLevel.EXTERNAL,
    )


def make_evidence(evidence_id="evidence-001", content=None):
    return create_evidence(
        evidence_id=evidence_id,
        evidence_class=EvidenceClass.RAW,
        content=content or {"text": "Observed value is 42."},
        provenance=provenance(),
        media_type="application/json",
        description="Test evidence",
    ).unwrap()


def test_evidence_creation():
    record = make_evidence()

    assert record.evidence_id == "evidence-001"
    assert record.content_hash
    assert verify_evidence_record(record).unwrap()


def test_evidence_hash_is_deterministic():
    a = make_evidence(content={"a": 1, "b": 2})
    b = make_evidence(content={"b": 2, "a": 1})

    assert a.content_hash == b.content_hash


def test_evidence_content_change_changes_hash():
    a = make_evidence(content={"value": 1})
    b = make_evidence(content={"value": 2})

    assert a.content_hash != b.content_hash


def test_ledger_add_and_get():
    ledger = InMemoryEvidenceLedger()
    record = make_evidence()

    assert ledger.add(record).is_ok()
    assert ledger.get(record.evidence_id).unwrap() == record


def test_duplicate_identical_registration_is_idempotent():
    ledger = InMemoryEvidenceLedger()
    record = make_evidence()

    ledger.add(record).unwrap()
    second = ledger.add(record)

    assert second.unwrap() == record
    assert ledger.list_ids() == ("evidence-001",)


def test_duplicate_id_with_different_record_rejected():
    ledger = InMemoryEvidenceLedger()

    first = make_evidence(content={"value": 1})
    second = make_evidence(content={"value": 2})

    ledger.add(first).unwrap()

    assert ledger.add(second).is_err()


def test_missing_evidence_returns_error():
    ledger = InMemoryEvidenceLedger()

    assert ledger.get("missing").is_err()


def test_ledger_lists_ids_in_stable_order():
    ledger = InMemoryEvidenceLedger()

    ledger.add(make_evidence("z"))
    ledger.add(make_evidence("a"))

    assert ledger.list_ids() == ("a", "z")


def test_tampered_content_is_detected():
    from dataclasses import replace

    record = make_evidence()
    tampered = replace(record, content={"text": "changed"})

    assert verify_evidence_record(tampered).unwrap() is False


def test_ledger_rejects_tampered_record():
    from dataclasses import replace

    ledger = InMemoryEvidenceLedger()
    record = make_evidence()
    tampered = replace(record, content={"text": "changed"})

    assert ledger.add(tampered).is_err()


def test_derived_evidence_requires_parent():
    from sovereign.evidence.models import EvidenceRecord

    result = create_evidence(
        evidence_id="derived-001",
        evidence_class=EvidenceClass.DERIVED,
        content={"summary": "Derived"},
        provenance=provenance(),
        media_type="application/json",
        description="Derived record without parent",
    )

    assert result.is_err()

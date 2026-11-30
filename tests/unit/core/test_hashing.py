
from sovereign.core.hashing import (
    chain_hash,
    hash_bytes,
    hash_canonical,
    hash_namespaced,
    hash_object,
    validate_hash,
    verify_chain_link,
    verify_hash,
)
from sovereign.core.result import Err, Ok


def test_sha256_known_vector() -> None:
    digest = hash_bytes(b"abc")

    assert digest == (
        "ba7816bf8f01cfea414140de5dae2223"
        "b00361a396177a9cb410ff61f20015ad"
    )


def test_hash_canonical_objects() -> None:
    first = hash_canonical(
        {"a": 1, "b": 2}
    )

    second = hash_canonical(
        {"b": 2, "a": 1}
    )

    assert isinstance(first, Ok)
    assert isinstance(second, Ok)

    assert first.value == second.value


def test_namespaced_hashes_differ() -> None:
    first = hash_namespaced(
        "sovereign.state.v1",
        b"payload",
    )

    second = hash_namespaced(
        "sovereign.event.v1",
        b"payload",
    )

    assert first != second


def test_namespace_hash_is_deterministic() -> None:
    first = hash_namespaced(
        "sovereign.state.v1",
        b"payload",
    )

    second = hash_namespaced(
        "sovereign.state.v1",
        b"payload",
    )

    assert first == second


def test_namespace_must_be_ascii() -> None:
    try:
        hash_namespaced(
            "sövereign",
            b"payload",
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError")


def test_namespace_must_not_contain_nul() -> None:
    try:
        hash_namespaced(
            "sovereign\x00state",
            b"payload",
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError")


def test_validate_hash() -> None:
    digest = hash_bytes(b"test")

    assert validate_hash(digest)
    assert not validate_hash("not-a-hash")
    assert not validate_hash(digest.upper())


def test_verify_hash() -> None:
    digest = hash_bytes(b"test")

    assert verify_hash(
        expected=digest,
        actual=digest,
    )


def test_verify_hash_mismatch() -> None:
    first = hash_bytes(b"first")
    second = hash_bytes(b"second")

    assert not verify_hash(
        expected=first,
        actual=second,
    )


def test_genesis_chain_hash() -> None:
    result = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload={"sequence": 0},
    )

    assert isinstance(result, Ok)
    assert validate_hash(result.value)


def test_chain_hash_deterministic() -> None:
    first = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload={"sequence": 0},
    )

    second = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload={"sequence": 0},
    )

    assert isinstance(first, Ok)
    assert isinstance(second, Ok)

    assert first.value == second.value


def test_chain_link_changes_with_previous_hash() -> None:
    genesis = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload={"sequence": 0},
    )

    assert isinstance(genesis, Ok)

    second = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash=genesis.value,
        payload={"sequence": 1},
    )

    alternate = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload={"sequence": 1},
    )

    assert isinstance(second, Ok)
    assert isinstance(alternate, Ok)

    assert second.value != alternate.value


def test_invalid_previous_hash_rejected() -> None:
    result = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash="invalid",
        payload={"sequence": 1},
    )

    assert isinstance(result, Err)


def test_verify_chain_link() -> None:
    payload = {"sequence": 0}

    generated = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload=payload,
    )

    assert isinstance(generated, Ok)

    verified = verify_chain_link(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload=payload,
        expected_hash=generated.value,
    )

    assert isinstance(verified, Ok)
    assert verified.value is True


def test_chain_link_tampering_detected() -> None:
    original = {"sequence": 0}

    generated = chain_hash(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload=original,
    )

    assert isinstance(generated, Ok)

    verified = verify_chain_link(
        namespace="sovereign.event.v1",
        previous_hash=None,
        payload={"sequence": 1},
        expected_hash=generated.value,
    )

    assert isinstance(verified, Ok)
    assert verified.value is False


def test_object_namespace_separation() -> None:
    state = hash_object(
        "sovereign.state.v1",
        {"value": 1},
    )

    event = hash_object(
        "sovereign.event.v1",
        {"value": 1},
    )

    assert isinstance(state, Ok)
    assert isinstance(event, Ok)

    assert state.value != event.value

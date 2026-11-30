
import math

import pytest

from sovereign.core.canonical import (
    CanonicalLimits,
    canonical_json_bytes,
    canonical_json_text,
    normalize_json,
    parse_json_strict,
    thaw_json,
)
from sovereign.core.result import Err, Ok


def test_canonical_object_key_order() -> None:
    first = {"b": 2, "a": 1}
    second = {"a": 1, "b": 2}

    result_first = canonical_json_bytes(first)
    result_second = canonical_json_bytes(second)

    assert isinstance(result_first, Ok)
    assert isinstance(result_second, Ok)

    assert result_first.value == result_second.value
    assert result_first.value == b'{"a":1,"b":2}'


def test_canonical_whitespace() -> None:
    result = canonical_json_text(
        {"a": [1, 2, 3]}
    )

    assert isinstance(result, Ok)
    assert result.value == '{"a":[1,2,3]}'


def test_unicode_nfc_normalization() -> None:
    composed = "\u00e9"
    decomposed = "e\u0301"

    first = canonical_json_bytes({"value": composed})
    second = canonical_json_bytes({"value": decomposed})

    assert isinstance(first, Ok)
    assert isinstance(second, Ok)

    assert first.value == second.value


def test_unicode_key_collision_rejected() -> None:
    data = {
        "\u00e9": 1,
        "e\u0301": 2,
    }

    result = normalize_json(data)

    assert isinstance(result, Err)


def test_bool_is_not_treated_as_integer() -> None:
    result = normalize_json(True)

    assert isinstance(result, Ok)
    assert result.value is True


def test_float_rejected() -> None:
    result = normalize_json(1.25)

    assert isinstance(result, Err)


@pytest.mark.parametrize(
    "value",
    [
        math.nan,
        math.inf,
        -math.inf,
    ],
)
def test_non_finite_float_rejected(value: float) -> None:
    result = normalize_json(value)

    assert isinstance(result, Err)


def test_integer_range_enforced() -> None:
    result = normalize_json(2**63)

    assert isinstance(result, Err)


def test_nested_data_is_frozen() -> None:
    result = normalize_json(
        {
            "items": [
                {"value": 1},
                {"value": 2},
            ]
        }
    )

    assert isinstance(result, Ok)

    frozen = result.value

    assert isinstance(frozen, dict) is False

    with pytest.raises(TypeError):
        frozen["new"] = 3  # type: ignore[index]


def test_frozen_nested_mapping_is_immutable() -> None:
    result = normalize_json(
        {"nested": {"value": 1}}
    )

    assert isinstance(result, Ok)

    nested = result.value["nested"]

    with pytest.raises(TypeError):
        nested["value"] = 2  # type: ignore[index]


def test_thaw_returns_mutable_json() -> None:
    result = normalize_json(
        {"items": [1, 2, 3]}
    )

    assert isinstance(result, Ok)

    thawed = thaw_json(result.value)

    assert thawed == {"items": [1, 2, 3]}


def test_unsupported_type_rejected() -> None:
    result = normalize_json(object())

    assert isinstance(result, Err)


def test_non_string_keys_rejected() -> None:
    result = normalize_json({1: "value"})

    assert isinstance(result, Err)


def test_max_depth_enforced() -> None:
    limits = CanonicalLimits(max_depth=2)

    result = normalize_json(
        {"a": {"b": {"c": 1}}},
        limits=limits,
    )

    assert isinstance(result, Err)


def test_max_bytes_enforced() -> None:
    limits = CanonicalLimits(max_bytes=8)

    result = canonical_json_bytes(
        {"long": "payload"},
        limits=limits,
    )

    assert isinstance(result, Err)


def test_strict_json_parse() -> None:
    result = parse_json_strict(
        '{"a":1,"b":[true,null,"text"]}'
    )

    assert isinstance(result, Ok)


def test_duplicate_json_keys_rejected() -> None:
    result = parse_json_strict(
        '{"a":1,"a":2}'
    )

    assert isinstance(result, Err)


def test_json_float_rejected() -> None:
    result = parse_json_strict(
        '{"value":1.25}'
    )

    assert isinstance(result, Err)


def test_json_nan_rejected() -> None:
    result = parse_json_strict(
        '{"value":NaN}'
    )

    assert isinstance(result, Err)


def test_json_integer_out_of_range_rejected() -> None:
    result = parse_json_strict(
        '{"value":9223372036854775808}'
    )

    assert isinstance(result, Err)


def test_empty_array_and_object() -> None:
    array_result = normalize_json([])
    object_result = normalize_json({})

    assert isinstance(array_result, Ok)
    assert isinstance(object_result, Ok)

    assert array_result.value == ()
    assert dict(object_result.value) == {}


from sovereign.core.errors import Error, ErrorCode, SovereignError
from sovereign.core.result import Err, Ok


def test_ok_map() -> None:
    result = Ok(2).map(lambda value: value * 3)

    assert result == Ok(6)


def test_ok_bind() -> None:
    result = Ok(2).bind(
        lambda value: Ok(value + 1)
    )

    assert result == Ok(3)


def test_err_map_does_not_evaluate() -> None:
    called = False

    def transform(_: int) -> int:
        nonlocal called
        called = True
        return 10

    result = Err("failure").map(transform)

    assert result == Err("failure")
    assert called is False


def test_err_bind_does_not_evaluate() -> None:
    called = False

    def transform(_: int) -> Ok[int] | Err[str]:
        nonlocal called
        called = True
        return Ok(10)

    result = Err("failure").bind(transform)

    assert result == Err("failure")
    assert called is False


def test_map_error() -> None:
    result = Err("old").map_error(str.upper)

    assert result == Err("OLD")


def test_unwrap_ok() -> None:
    assert Ok(42).unwrap() == 42


def test_unwrap_error_raises_sovereign_error() -> None:
    error = Error(
        code=ErrorCode.INVALID_INPUT,
        message="invalid input",
    )

    try:
        Err(error).unwrap()
    except SovereignError as exc:
        assert exc.code == ErrorCode.INVALID_INPUT
    else:
        raise AssertionError("Expected SovereignError")


def test_unwrap_or() -> None:
    assert Ok(5).unwrap_or(0) == 5
    assert Err("failure").unwrap_or(0) == 0


"""Explicit Result type for deterministic error handling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

from sovereign.core.errors import Error, SovereignError

T = TypeVar("T")
U = TypeVar("U")
E = TypeVar("E")
F = TypeVar("F")


@dataclass(frozen=True, slots=True)
class Ok(Generic[T]):
    """Successful result."""

    value: T

    @property
    def is_ok(self) -> bool:
        return True

    @property
    def is_err(self) -> bool:
        return False

    def map(self, fn: Callable[[T], U]) -> Ok[U]:
        """Transform a successful value."""
        return Ok(fn(self.value))

    def bind(
        self,
        fn: Callable[[T], Ok[U] | Err[E]],
    ) -> Ok[U] | Err[E]:
        """Chain a computation returning Result."""
        return fn(self.value)

    def map_error(self, fn: Callable[[E], F]) -> Ok[T]:
        """Preserve a success without transforming it."""
        return self

    def unwrap(self) -> T:
        """Return the successful value."""
        return self.value

    def unwrap_or(self, default: U) -> T | U:
        """Return the successful value."""
        return self.value


@dataclass(frozen=True, slots=True)
class Err(Generic[E]):
    """Failed result."""

    error: E

    @property
    def is_ok(self) -> bool:
        return False

    @property
    def is_err(self) -> bool:
        return True

    def map(self, fn: Callable[[T], U]) -> Err[E]:
        """Preserve a failure without evaluating the callable."""
        return self

    def bind(
        self,
        fn: Callable[[T], Ok[U] | Err[E]],
    ) -> Err[E]:
        """Preserve a failure without evaluating the callable."""
        return self

    def map_error(self, fn: Callable[[E], F]) -> Err[F]:
        """Transform the contained error."""
        return Err(fn(self.error))

    def unwrap(self) -> T:
        """Raise at an imperative boundary."""
        if isinstance(self.error, Error):
            raise SovereignError(self.error)

        raise RuntimeError(f"Unwrap failed: {self.error!r}")

    def unwrap_or(self, default: U) -> U:
        """Return the supplied fallback."""
        return default


Result = Ok[T] | Err[E]


def is_ok(result: Result[T, E]) -> bool:
    """Check whether a Result contains a successful value."""
    return isinstance(result, Ok)


def is_err(result: Result[T, E]) -> bool:
    """Check whether a Result contains an error."""
    return isinstance(result, Err)

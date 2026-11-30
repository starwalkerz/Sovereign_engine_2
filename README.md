
# Sovereign Engine

**A deterministic execution kernel for bounded, pluggable intelligence.**

Version 0.1.0-alpha

Sovereign Engine separates model reasoning from execution authority.

Models can interpret, analyze and propose actions. The runtime
validates plans, evaluates capabilities, reserves resources,
checks state freshness and coordinates execution through
registered handlers.

The objective is a self-hostable execution foundation with
explicit governance and durable state.

## Design principles

- Deterministic execution decisions.
- Replaceable self-hosted reasoning models.
- Explicit authorization and capability boundaries.
- Immutable execution plans.
- Durable execution journaling.
- Idempotency-aware external integrations.
- SQLite-backed persistence.
- Explicit failure and recovery states.
- No mandatory paid APIs or external runtime services.

## Architecture

    Model / Reasoning Layer
              |
              v
         Plan Proposal
              |
              v
       Plan Validation
              |
              v
         Authorization
              |
              v
      Resource Reservation
              |
              v
       State Freshness
              |
              v
      Durable Execution
              |
              v
       Action Dispatcher
              |
              v
      External Integrations
              |
              v
      Execution Journal

The model does not own execution authority.

See [ARCHITECTURE.md](ARCHITECTURE.md).

## Requirements

- Python 3.11 or later.
- SQLite support through Python's standard library.
- Optional development dependencies for testing and linting.

The core package has no mandatory third-party runtime
dependencies.

## Installation

Clone the repository:

    git clone https://github.com/starwalkerz/Sovereign_engine_2.git
    cd Sovereign_engine_2

Create a virtual environment:

    python -m venv .venv

Activate it:

Linux/macOS:

    source .venv/bin/activate

Windows PowerShell:

    .venv\Scripts\Activate.ps1

Install:

    pip install -e ".[dev]"

## Development

Run tests:

    pytest

Run linting:

    ruff check .

Run type checking:

    mypy sovereign

Build the distribution:

    python -m build

These commands depend on the corresponding development tools
being installed.

## Execution model

The runtime follows a bounded execution sequence:

1. Receive an execution plan.
2. Validate its structure and status.
3. Evaluate capability requirements.
4. Validate the resource reservation.
5. Check expected state freshness.
6. Persist execution intent.
7. Dispatch actions through registered handlers.
8. Persist individual action outcomes.
9. Reconcile resource consumption.
10. Record the final execution result.

Failed validation prevents dispatch.

An uncertain external outcome is never automatically treated
as success.

## Persistence and recovery

SQLite stores execution runs, action outcomes and reservation
transitions.

The execution journal persists intent before dispatch.

The reservation manager persists state transitions before
external backend operations.

Recovery reconciles pending reservations through authoritative
backend lookup.

Uncertain action outcomes require handler-level reconciliation.
They are not blindly replayed.

SQLite provides local durability, not distributed
exactly-once execution.

## Integrations

The engine is designed around replaceable interfaces for:

- Model adapters.
- Planning components.
- Action handlers.
- Capability evaluators.
- Resource backends.
- State freshness guards.
- Execution record sinks.

External integrations must implement the relevant contracts
and idempotency guarantees.

## Documentation

- [Architecture](ARCHITECTURE.md)
- [Specification](SPECIFICATION.md)
- [Threat Model](THREAT_MODEL.md)

## Alpha status

Sovereign Engine is an early development alpha.

The initial objective is a functional, extensible execution
kernel rather than a fully hardened production platform.

The alpha does not claim distributed consensus, universal
exactly-once execution, high availability or unrestricted
autonomous operation.

External integrations require independent testing.

## License

MIT. See [LICENSE](LICENSE).

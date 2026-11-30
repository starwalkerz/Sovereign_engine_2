# Sovereign Engine

**A deterministic execution engine with bounded, self-hosted intelligence.**

Sovereign Engine is a Python framework for building autonomous business workflows without surrendering application state, permissions, or execution authority to a language model.

Its central design principle is simple:

> Intelligence may interpret a request and propose an action. The deterministic runtime decides whether that action is valid, authorized, executable, and complete.

The system combines a deterministic execution kernel with pluggable intelligence, domain skills, structured planning, controlled integrations, and persistent execution records.

The objective is not to build another autonomous agent that delegates its authority to an LLM. It is to build an execution system in which probabilistic intelligence operates within explicit, verifiable boundaries.

---

## Core principles

### 1. Deterministic authority

The execution kernel owns:

- Application state and state transitions.
- Action registration and resolution.
- Permission and capability enforcement.
- Input and output validation.
- Execution plans and their lifecycle.
- Reservation and idempotency controls.
- Persistence and execution records.
- Final execution outcomes.

A model cannot directly modify these components or independently declare an operation successful.

### 2. Bounded intelligence

Language models are interpreters, not state authorities.

A model can:

- Interpret natural-language requests.
- Extract structured information.
- Identify user intent.
- Resolve linguistic ambiguity.
- Apply domain-specific instructions.
- Propose a structured action.
- Generate customer-facing language.

A model cannot independently:

- Execute a transaction.
- Change application state.
- Grant permissions.
- Bypass policy.
- Confirm an external booking.
- Invent an execution result.
- Override the deterministic runtime.

This separation allows intelligence providers to be replaced without redesigning the execution kernel.

### 3. Explicit capabilities

External operations are exposed through registered capabilities and controlled handlers.

The model proposes an action identifier and arguments. The runtime resolves the action against its registered capabilities, validates the proposal, checks authorization, and controls execution.

An instruction in a skill or a model-generated response never constitutes permission to execute an operation.

### 4. Replaceable components

Sovereign is designed around independent subsystems:

- Execution and planning.
- Intelligence providers.
- Domain skills.
- Language handling.
- Persistence.
- External integrations.
- Evaluation and verification.

These components should be replaceable without compromising the authority boundaries of the kernel.

---

## Architecture

```text
                    USER / EXTERNAL REQUEST
                              |
                              v
                    INPUT NORMALIZATION
                              |
                              v
                    LANGUAGE RESOLUTION
                              |
                              v
                     DOMAIN SKILL RESOLUTION
                              |
                              v
                  BOUNDED INTELLIGENCE LAYER
                     (Local Ollama Models)
                               |
                OPTIONAL INTELLIGENCE PROVIDERS
                  (Self-hosted / Configurable)
                               |
                     +---------+---------+
                     |                   |
                     v                   v
                MODEL READY        PROVIDER ABSENT
                     |                   |
                     v                   v
              STRUCTURED PROPOSAL   EXPLICIT UNAVAILABLE
                     |                   |
                     +---------+---------+
                               |
                               v
                       PROPOSAL VALIDATION
                              |
                              v
                    STRUCTURED PROPOSAL
                              |
                              v
                  PROPOSAL VALIDATION
                              |
                              v
                 DETERMINISTIC PLANNER
                              |
                              v
                POLICY / CAPABILITY CHECKS
                              |
                              v
                  EXECUTION DISPATCHER
                              |
                  +-----------+-----------+
                  |                       |
                  v                       v
            EXTERNAL HANDLERS        PERSISTENCE
                  |                       |
                  v                       v
             RESULT VALIDATION     EXECUTION JOURNAL
                  |                       |
                  +-----------+-----------+
                              |
                              v
                    DETERMINISTIC OUTCOME
```

The intelligence layer is replaceable. The deterministic execution boundary is not.

### Architectural layers

| Layer | Responsibility |
|---|---|
| Input | Receive and preserve the original request |
| Language | Normalize text and resolve language |
| Skills | Supply domain-specific instructions |
| Intelligence | Interpret requests and propose structured actions |
| Validation | Reject malformed or unauthorized proposals |
| Planning | Construct and validate execution plans |
| Policy | Enforce capabilities and execution constraints |
| Dispatcher | Resolve and execute authorized actions |
| Persistence | Record execution state and support recovery |
| Evaluation | Measure model and workflow performance |

---

## Intelligence providers

Sovereign is designed to support self-hosted language models through [Ollama](https://ollama.com/).

This allows organizations to operate local inference infrastructure rather than making their execution architecture dependent on a proprietary hosted model.

The model provider is an implementation detail of the intelligence layer.


## Operational independence and configuration

Sovereign must remain operational without configured intelligence providers or external integrations.

The deterministic execution kernel is the mandatory system foundation. Intelligence providers and external services are optional extensions.

### Core operating requirements

The core engine must be capable of:

- Starting without an LLM provider.
- Loading its runtime configuration.
- Discovering and validating installed domain skills.
- Initializing deterministic planning and execution components.
- Initializing persistence and recovery components.
- Running workflows that do not require probabilistic interpretation.
- Reporting subsystem availability and configuration status.

The absence of provider credentials, endpoints, or locally installed models must not prevent core initialization.

### Optional intelligence providers

Model providers are configured by the operator during deployment or setup.

The repository must not require users to supply provider credentials during installation, contain hard-coded credentials, or assume that a particular inference endpoint is available.

Provider configuration must support:

- User-supplied endpoints.
- User-supplied credentials where required.
- Explicit model selection.
- Provider availability checks.
- Configuration validation.
- Clear operational status reporting.

When no provider is configured, model-dependent operations must return an explicit unavailable result.

They must not:

- Crash the core runtime.
- Silently substitute another model.
- Fabricate model-generated interpretations.
- Treat an unavailable provider as a successful operation.
- Change execution policy to compensate for missing intelligence.

A provider becoming unavailable must not invalidate previously persisted execution records or compromise deterministic recovery.

### Optional external integrations

External integrations must follow a separate configuration and authorization process.

By default, external actions remain disabled until:

1. The relevant integration has been configured.
2. Required credentials or connection details have been supplied.
3. The relevant capability has been explicitly registered.
4. The necessary permissions have been granted.
5. The operation has passed deterministic validation and authorization.

Missing integrations must produce explicit unavailable or disabled states rather than uncontrolled exceptions.

No external action may be enabled merely because a model, skill, or user request proposes it.

### Configuration ownership

The operator owns provider and integration configuration.

The repository supplies configuration schemas, validation, initialization logic, and documented setup procedures. It must not embed deployment-specific credentials or require a particular provider to operate the core engine.

Secrets must remain outside source-controlled files, skill instructions, model prompts, and execution records.

### Operational modes

Sovereign should distinguish three operational conditions:

| Subsystem | Without configuration | With configuration |
|---|---|---|
| Deterministic kernel | Operational | Operational |
| Persistence | Operational if dependencies are available | Operational |
| Skills | Load and validate locally | Load and validate locally |
| Intelligence | Explicitly unavailable | Available subject to provider health |
| External integrations | Disabled | Available subject to authorization |
| Deterministic workflows | Operational | Operational |
| Model-dependent workflows | Explicitly unavailable | Operational subject to validation |

The absence of optional services is a supported operating condition, not an initialization failure.


### Model responsibilities

Models may be selected according to:

- Language capability.
- Task-specific evaluation.
- Structured-output reliability.
- Context requirements.
- Inference latency.
- Memory consumption.
- Hardware availability.

The system should not assume that one model is optimal for every language or domain.

A larger model is not automatically a better operational model. Selection should be based on measured performance against the application's own evaluation datasets.

### Model routing

The intended routing architecture evaluates models by language and task.

For example:

| Task | Evaluation dimension |
|---|---|
| Customer-service interpretation | Intent and request understanding |
| E-commerce assistance | Product and order information extraction |
| Travel reservations | Date, location and guest extraction |
| Booking and bid inquiries | Commercial requirements and structured inquiry extraction |
| Translation | Semantic preservation and terminology |
| Response generation | Accuracy, clarity and language quality |

Model-generated proposals must pass the same deterministic validation and authorization process regardless of the model selected.

---

## Multilingual architecture

Language handling is independent of domain logic and model-provider implementation.

Initial supported languages:

| Language | Identifier |
|---|---|
| Finnish | `fi-FI` |
| Swedish | `sv-SE` |
| English | `en` |
| Kiswahili | `sw` |

The language subsystem is designed around several principles:

- Preserve the original user input.
- Use Unicode NFC normalization for a separate normalized representation.
- Avoid destructive compatibility normalization.
- Resolve explicit user language preferences before probabilistic detection.
- Avoid guessing when language detection confidence is insufficient.
- Preserve names, addresses, identifiers and reference numbers.
- Keep translation separate from interpretation and execution.
- Evaluate model capability independently for each language and task.

Language detection is not an authorization mechanism. Language selection cannot change execution permissions or domain policy.

Additional languages can be introduced through the language metadata and evaluation infrastructure without changing the execution kernel.

---

## Domain skills

Skills provide domain-specific instructions and interpretation context.

The intended skill format follows the [Agent Skills convention](https://github.com/janestreet/agent_skills), using a `SKILL.md` file with YAML frontmatter and domain instructions.

A skill describes how the intelligence layer should interpret a particular category of request. It does not grant execution permissions.

### Initial domain catalogue

| Domain | Skill identifier | Purpose |
|---|---|---|
| General customer service | `general-customer-service` | General inquiries, support requests and customer communication |
| E-commerce | `ecommerce-assistance` | Product, order, delivery and return-related requests |
| Travel and hotel reservations | `travel-hotel-reservations` | Accommodation, travel and reservation workflows |
| Booking and bid inquiries | `booking-and-bid-inquiries` | Commercial inquiries, booking requests and bid-related information |

### Skill structure

A skill package can contain:

```text
skills/
└── general-customer-service/
    ├── SKILL.md
    └── references/
```

The manifest provides machine-readable metadata. The instruction file provides domain-specific interpretation guidance.

The skill subsystem is intended to provide:

- Manifest parsing and validation.
- Skill discovery and registration.
- Explicit skill resolution.
- Controlled instruction loading.
- Bounded context construction.
- Structured proposal validation.

The runtime remains responsible for deciding whether any proposed action is permitted.

---

## Execution and planning

Sovereign separates interpretation from execution.

A natural-language request is not an execution plan. A model-generated action is not an authorized operation.

The intended lifecycle is:

1. Receive the request.
2. Resolve the relevant language and domain.
3. Load the applicable skill.
4. Obtain a structured proposal from the intelligence layer.
5. Validate the proposal against the expected schema.
6. Construct an execution plan.
7. Check capabilities and authorization.
8. Dispatch permitted operations.
9. Validate handler results.
10. Persist the outcome.

The planner and dispatcher are deterministic components. They do not delegate their authority to the intelligence provider.

### Execution invariants

The architecture is intended to enforce:

- Exact action resolution.
- Validated payloads.
- Controlled handler invocation.
- Validated handler results.
- Explicit failure states.
- No model-controlled state transitions.
- No implicit permission escalation.
- No false claims of successful external execution.

A successful interpretation is not a successful execution. A successful dispatch is not necessarily confirmation from an external service. The runtime must preserve these distinctions.

---

## Persistence and reliability

Persistent execution records are important for workflows involving reservations, orders, bookings and other operations with external consequences.

The persistence architecture is intended to support:

- Durable execution records.
- Plan identity and digest binding.
- Idempotency controls.
- Reservation lifecycle tracking.
- Backend reconciliation.
- Recovery after process interruption.
- Explicit handling of uncertain external outcomes.

### Reservations and idempotency

Reservation operations require particular care.

A reservation record and an external booking are not the same thing. A local database transaction cannot guarantee that an external provider completed an operation exactly once.

Sovereign therefore treats external execution and reconciliation as separate concerns.

The system should distinguish between:

- Proposed.
- Planned.
- Pending.
- Reserved.
- Executed.
- Confirmed.
- Failed.
- Unknown or awaiting reconciliation.

The exact lifecycle is determined by the relevant runtime contract and external backend.

**Important reliability boundary:** durable records, idempotency keys and reconciliation improve recovery and reduce duplicate operations. They do not independently establish universal exactly-once execution across external systems.

---

## External integrations

External services should be accessed through explicit adapters and registered capabilities.

Examples include:

- E-commerce platforms.
- Booking and reservation providers.
- Hotel and travel systems.
- Customer relationship management systems.
- Business inquiry and bid-management platforms.
- Payment and order-management services.

The integration layer should expose narrow operations with explicit input and output contracts.

An external provider's response must be validated before the runtime treats it as an authoritative result.

A model cannot manufacture an external confirmation.

---

## Security model

Sovereign follows a deny-by-default approach to execution authority.

### Trust boundaries

| Component | Trust level |
|---|---|
| Deterministic kernel | Execution authority |
| Registered capability definitions | Application-controlled |
| Policy and validation | Execution gate |
| Persistence layer | Authoritative for recorded local state |
| External service responses | Untrusted until validated |
| Language model output | Untrusted proposal |
| User-provided content | Untrusted input |
| Skill instructions | Domain guidance, not permissions |

### Security requirements

- Validate all model-generated structured output.
- Treat prompt content as untrusted.
- Keep secrets outside prompts and skill instructions.
- Restrict external operations to registered handlers.
- Apply authorization independently of model output.
- Avoid exposing unrestricted filesystem, database or network access to models.
- Preserve auditability of execution decisions.
- Reject malformed, unexpected or unauthorized proposals.
- Keep policy enforcement outside probabilistic inference.

The model should never become the source of truth for application state.

---

## Technology

| Component | Technology |
|---|---|
| Runtime | Python 3.11+ |
| Packaging | Hatchling |
| Intelligence backend | Ollama-compatible local models |
| Structured data | JSON and validated Python types |
| Persistence | SQLite-backed components |
| Testing | pytest |
| Static analysis | Ruff and mypy |

The core package is designed to keep mandatory runtime dependencies minimal. Optional integrations and extensions may introduce their own dependencies.

---

## Installation

Clone the repository:

```bash
git clone https://github.com/starwalkerz/Sovereign_engine_2.git
cd Sovereign_engine_2
```

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it.

Linux/macOS:

```bash
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Install the package:

```bash
python -m pip install --upgrade pip
python -m pip install -e .
```

For development and testing:

```bash
python -m pip install pytest ruff mypy
```

Install additional dependencies only when required by the relevant optional subsystem.

---

## Local model setup

Install [Ollama](https://ollama.com/) and start the local service.

Pull a model appropriate for the available hardware:

```bash
ollama pull qwen3.5:9b
```

Larger model variants can be evaluated where memory and inference capacity permit.

The model catalogue is a candidate list, not an assertion that every candidate is installed or qualified for production use.

Model availability, licensing and language performance should be checked before deployment.

---

## Testing

Run the test suite:

```bash
python -m pytest
```

Run static analysis:

```bash
ruff check .
```

Run type checking:

```bash
mypy sovereign
```

The project targets a high test-coverage standard. Coverage thresholds should be enforced by the repository's test configuration and CI pipeline rather than inferred from the presence of test files.

Tests should cover both successful operations and failure boundaries, especially:

- Invalid plans.
- Unauthorized capabilities.
- Malformed model proposals.
- Handler exceptions.
- Persistence failures.
- Duplicate requests.
- Reservation reconciliation.
- Language ambiguity.
- Invalid skill metadata.
- Unexpected external responses.

Integration tests should use controlled mocks or test backends. Production external operations must never be invoked accidentally by unit tests.


### Provider-independent startup verification

The test suite must explicitly verify that Sovereign can initialize and execute deterministic workflows without an LLM provider or external integrations.

Required verification scenarios:

- Startup with no provider configuration.
- Startup with missing provider credentials.
- Startup with an unreachable configured provider.
- Explicit unavailable results for model-dependent operations.
- No silent model substitution.
- Successful deterministic workflows without an LLM.
- Skill discovery and validation without an LLM.
- External integrations disabled by default.
- Rejection of unauthorized external actions.
- Successful initialization and recovery of persistence components.
- Clean shutdown when optional subsystems are unavailable.

### Integrated repository verification

A release must not be described as runnable solely because individual modules or persistence components pass isolated tests.

Verification must include:

1. Package imports.
2. CLI startup.
3. Core initialization without a provider.
4. Deterministic workflow execution.
5. Skill validation.
6. Model-unavailable behavior.
7. External integration authorization.
8. Persistence and recovery.
9. Complete test suite.
10. Package build and installation.

Unverified capabilities must be identified explicitly. Documentation must distinguish implemented, tested, and planned functionality.


---

## Repository structure

The intended package organization is:

```text
Sovereign_engine_2/
│
├── sovereign/
│   ├── harness/
│   │   └── planning/
│   │
│   ├── runtime/
│   │   ├── dispatcher.py
│   │   ├── reservations.py
│   │   └── persistence/
│   │
│   ├── skills/
│   │   ├── manifest.py
│   │   ├── registry.py
│   │   ├── resolver.py
│   │   ├── loader.py
│   │   ├── context.py
│   │   └── validation.py
│   │
│   ├── languages/
│   │   ├── metadata.py
│   │   ├── normalization.py
│   │   ├── detection.py
│   │   ├── profiles.py
│   │   ├── terminology.py
│   │   └── evaluation.py
│   │
│   ├── models/
│   │   ├── interpreter.py
│   │   └── ollama/
│   │       ├── client.py
│   │       ├── catalog.py
│   │       └── router.py
│   │
│   └── domains/
│
├── tests/
│   ├── unit/
│   ├── languages/
│   ├── models/
│   └── skills/
│
├── pyproject.toml
├── LICENSE
└── README.md
```

This describes the target organization; individual modules and integrations remain subject to repository integration and verification.

---

## Development roadmap

The project is being developed in stages.

### Stage 1 — Deterministic execution foundation

- Planning and execution contracts.
- Dispatcher and capability resolution.
- Validation and controlled outcomes.
- Persistence and execution records.
- Reservation and idempotency boundaries.

### Stage 2 — Skill infrastructure

- Agent Skills-compatible manifests.
- Skill registry and resolver.
- Instruction loading.
- Context construction.
- Structured proposal validation.

### Stage 3 — Multilingual infrastructure

- Finnish, Swedish, English and Kiswahili.
- Unicode-safe normalization.
- Language resolution and preference handling.
- Terminology management.
- Evaluation datasets and language-specific capability profiles.

### Stage 4 — Local intelligence

- Ollama client.
- Model catalogue.
- Model capability registry.
- Evaluation-based routing.
- Bounded skill interpreter.
- Structured-output validation.

### Stage 5 — Business domain workflows

- General customer service.
- E-commerce assistance.
- Travel and hotel reservations.
- Booking and bid inquiries.

### Stage 6 — Reliability and production hardening

- Dispatcher integration verification.
- Persistent execution recovery.
- External backend reconciliation.
- Security and adversarial testing.
- CI enforcement.
- Performance and multilingual evaluation.

---

## Design philosophy

Sovereign is not intended to maximize the autonomy of a language model.

It is intended to maximize the reliability of a system that uses language models.

There is an important architectural distinction between a system that asks an AI to perform an operation and a system that uses AI to interpret a request before a controlled execution engine decides what can happen.

The first makes the model part of the authority structure.

The second makes the model a replaceable intelligence component.

Sovereign adopts the second approach.

This means that the system can benefit from increasingly capable open-weight models without allowing improvements in probabilistic inference to weaken deterministic guarantees.

The execution kernel remains the foundation. Intelligence is an extension.

---

# Sovereign Engine 2 — Usage Guide

## 1. Overview

Sovereign Engine is a deterministic execution framework with a modular, multilingual, model-assisted architecture.

The engine separates:
- Deterministic execution and state management.
- Model-based interpretation and planning.
- Domain-specific skill selection.
- Authorization and policy enforcement.
- External service integrations.
- Durable execution and reservation records.

Self-hosted language models provide interpretation and recommendations. They do not independently authorize operations or control persistent engine state.

## 2. Architecture

The operational sequence is:

1. Receive a user request.
2. Detect language and interpret the request.
3. Select an appropriate language model.
4. Resolve the relevant domain skill.
5. Produce a structured execution proposal.
6. Validate the proposal against deterministic policies.
7. Obtain the required authorization.
8. Construct and validate an execution plan.
9. Persist execution intent and idempotency records.
10. Dispatch authorized actions.
11. Record action outcomes.
12. Reconcile uncertain external outcomes.
13. Finalize execution and reservation records.

## 3. Model Configuration

Configure the available self-hosted models through the engine's model configuration and routing interfaces.

Recommended operating principles:

- Keep model inference separate from authorization.
- Select models according to language and task requirements.
- Allow deterministic fallback when inference is unavailable.
- Treat model output as untrusted input.
- Never allow a model to bypass policy validation.

Ollama can be used as a local model-serving backend where supported by the configured adapter.

## 4. Domain Skills

Domain skills provide specialized operational instructions.

The intended domains are:

- General customer service.
- E-commerce.
- Travel and hotel reservations.
- Booking and bid inquiries.

Skills should define their capabilities, required information, escalation conditions and permitted operations.

Skill selection does not grant execution privileges.

## 5. Execution and Persistence

Execution records are maintained through SQLite-backed persistence.

The journal tracks:

- Execution identity.
- Idempotency keys.
- Plan identity and digest.
- Reservation identity.
- Individual action status.
- Recorded outputs and errors.
- Execution timestamps.

An interrupted execution must be reconciled before uncertain actions can be considered complete.

SQLite durability does not guarantee exactly-once execution across external systems.

## 6. Reservations

Reservations must be treated as externally confirmed operations.

The engine should distinguish:

- Proposed reservations.
- Authorized reservations.
- Submitted reservations.
- Confirmed reservations.
- Failed reservations.
- Reservations requiring reconciliation.

Never report a reservation as confirmed solely because a request was submitted.

## 7. Security

Operational security principles:

- Explicit authorization before external actions.
- Strict action registry and handler boundaries.
- Input and payload validation.
- Idempotency protection.
- Durable execution journaling.
- External outcome reconciliation.
- Controlled error handling and escalation.

Models and domain skills must never override these controls.

## 8. Deployment

Recommended deployment sequence:

1. Install the project in an isolated Python environment.
2. Install dependencies declared by the project.
3. Configure the SQLite persistence location.
4. Configure the model-serving backend.
5. Register available models and domain skills.
6. Configure external service adapters.
7. Configure authorization policies.
8. Start the engine through its declared application entry point.
9. Monitor execution and reconciliation records.

Use the repository's declared dependency manager and entry points rather than assuming a particular launch command.

## 9. Operational Readiness

Before production deployment, verify:

- Model backend availability.
- Skill discovery and loading.
- Authorization enforcement.
- Persistence durability.
- External service idempotency.
- Interrupted execution reconciliation.
- Reservation backend reconciliation.
- Credential and secret management.

The engine should fail closed when authorization, persistence or required external reconciliation is unavailable.

## 10. Design Principle

Sovereign Engine follows one central principle:

**Intelligence may propose. Deterministic infrastructure decides. Authorized execution changes the world.**

## License

Sovereign Engine is released under the MIT License.

See [LICENSE](LICENSE) for the full license text.

---

**Repository:** [starwalkerz/Sovereign_engine_2](https://github.com/starwalkerz/Sovereign_engine_2)


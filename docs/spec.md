# PSALI AI Validation — Build Specification

## Project Objective

Build a production-minded, integration-ready proof-of-concept service for:

**LLM-assisted normalization and authoritative validation of PS/ALI-style civic location data**

The service is designed to integrate into:
- PS/ALI workflows
- LIS (Location Information Server) workflows
- Other NENA-style location validation systems

The system must:

- Accept messy or ambiguous PS/ALI-style records
- Use an LLM to normalize and interpret ambiguous data
- Validate normalized output against authoritative-style GIS and MSAG reference data
- Return a structured operational decision:
  - `accept`
  - `accept_with_normalization`
  - `needs_review`
  - `reject`

---

## Core Design Principle

Deterministic validation and authoritative data are the source of truth.

The LLM is used to:
- clean up messy inputs
- interpret ambiguity
- propose candidate normalization
- provide explanation and confidence

The LLM is **never authoritative**.

---

## Project Name

`psali-ai-validation`

---

## One-Line Description

LLM-assisted normalization and authoritative validation for PS/ALI-style civic location data.

---

## Functional Requirements

### Input Fields

- FunctionCode
- NPA
- CallingNr
- HouseNumber
- HouseNumberSuffix
- PrefixDir
- StreetName
- StreetSuffix
- PostDir
- CommunityName
- State
- ZipCode
- ZipCodeSuffix
- Location
- CustomerName
- Comments

---

### Deterministic Validation

Implement:

- Required field checks
- Type validation
- Pattern validation
- Length limits
- Allowed values

Examples:

- FunctionCode ∈ {I, C, D, M}
- NPA, CallingNr, ZipCode, ZipCodeSuffix must be digits only
- State must be 2-letter uppercase
- Comments max length 200

Hard failures result in immediate `reject`.

---

### Ambiguity Detection

Detect:

- non-standard suffixes (e.g., "Av")
- typos (e.g., "Seatle")
- directional inconsistencies
- mixed free text in structured fields
- ZIP/community mismatches
- casing anomalies

Output:

- `ambiguity_flags: list[str]`
- `requires_ai_review: bool`

---

### LLM Normalization

For ambiguous records:

- Build structured prompt
- Call provider abstraction
- Parse JSON response
- Validate schema

LLM must return:

- normalized_record
- confidence (low | medium | high)
- summary
- findings
- normalization_applied (bool)
- manual_review_recommended (bool)

---

### Authoritative Validation

#### GIS (mock)
- street existence
- address ranges
- suffix/directional validity
- ZIP/community alignment

#### MSAG (mock)
- canonical naming
- community/street relationships

Return:

- matched
- partial_match
- no_match

---

### Decision Engine

#### accept
- deterministic valid
- authoritative match
- no normalization

#### accept_with_normalization
- ambiguity resolved
- normalized record validates

#### needs_review
- partial validation
- conflicting signals
- low confidence

#### reject
- validation failure
- no authoritative match

---

## Architecture

### High-Level Flow

```text
Raw Input
   ↓
Deterministic Validation
   ↓
Ambiguity Detection
   ↓
LLM Normalization (conditional)
   ↓
Authoritative Validation (GIS / MSAG)
   ↓
Decision Engine
   ↓
Structured Output
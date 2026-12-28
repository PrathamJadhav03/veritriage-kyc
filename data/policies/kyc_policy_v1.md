# VeriTriage Enterprise KYC & AML Triage Policy (`kyc_policy_v1`)

**Version:** 1.0.0  
**Scope:** Automated & Human-in-the-Loop identity verification and sanctions screening for synthetic/test customer onboarding.  
**Data Governance:** 100% synthetic data only. No real PII permitted.

---

## 1. Core Architectural Mandate: Deterministic Override Authority

1. **Deterministic checks execute first and independently of any AI/LLM layer.**
   - ICAO 9303 Machine-Readable Zone (MRZ) check-digit validation and visual/submission cross-checks
   - Document expiration enforcement
   - Image EXIF / container forensic inspection
   - Fuzzy sanctions & PEP screening (`mock_opensanctions.csv`)
2. **An LLM recommendation MUST NEVER downgrade or override a critical deterministic failure.**
   - Even if the Vision/Text LLM reports high authenticity confidence or recommends `AUTO_CLEAR`, any critical deterministic failure unconditionally forces **`ESCALATE_L2`**.
3. **LLM outputs are strictly advisory corroboration** (visual-zone OCR extraction, layout coherence, and analyst summary).

---

## 2. Decision Tiers & Escalation Rules

### Tier 3 — `ESCALATE_L2` (Critical / High-Risk Escalation)
Any single condition below forces `ESCALATE_L2` regardless of all other signals:

| Rule ID | Trigger Condition | Rationale |
| --- | --- | --- |
| `DET-MRZ-01` | Invalid ICAO 9303 check digit (doc number, DOB, expiry, optional, or composite) or unparseable MRZ | Strong indicator of fabricated or altered machine-readable zone |
| `DET-MRZ-02` | Mismatch between MRZ fields and claimed submission fields (name, DOB, doc number, expiry, nationality) | Identity substitution or document page tampering |
| `DET-EXP-01` | Document expiry date is strictly before reference date (`days_until_expiry < 0`) | Expired ID invalid for regulated KYC onboarding |
| `DET-EXIF-01` | Image editing software signature in EXIF/XMP/APP13 (`Photoshop`, `GIMP`, `Lightroom`, `Affinity`, `Canva`, `Pixelmator`, `Illustrator`, `Paint.NET`, `Corel`, `8BIM`) | Direct forensic evidence of post-capture manipulation |
| `DET-SANC-01` | Fuzzy sanctions score >= `88.0` corroborated by matching DOB/ID/nationality, OR exact/near-exact score >= `95.0` without contradicting DOB | High-confidence AML/sanctions/PEP exposure requiring L2 compliance review |

### Tier 2 — `ANALYST_REVIEW` (L1 Human Triage Queue)
Triggered when no `ESCALATE_L2` rule fired, and one or more moderate/ambiguous conditions occur:

| Rule ID | Trigger Condition | Rationale |
| --- | --- | --- |
| `DET-SANC-02` | Fuzzy sanctions match score `75.0`–`87.9`, OR score >= `88.0` with conflicting DOB/country (name collision) | Requires L1 analyst disambiguation of false-positive common/similar names |
| `DET-EXIF-02` | Missing camera EXIF (`Make`/`Model` absent) or suspicious capture/modify timestamp delta without explicit editor software | Possible screenshot, re-compressed messaging image, or stripped metadata |
| `DET-EXP-02` | Document expires within `30` days (`0 <= days_until_expiry <= 30`) | Near-expiry onboarding requires L1 verification |
| `LLM-OCR-01` | LLM-extracted visual-zone text disagrees with MRZ or submission fields | Potential visual-zone tamper not reflected in MRZ |
| `LLM-QUAL-01` | LLM reports severe blur, glare, or unreadable visual fields | Insufficient visual legibility for automated clearance |
| `LLM-SYS-01` | LLM corroboration unavailable, timed out, or unparseable | Deterministic checks passed, but AI visual corroboration missing |

### Tier 1 — `AUTO_CLEAR` (Straight-Through Processing)
Eligible **only** when ALL of the following hold:
- Zero `ESCALATE_L2` triggers
- Zero `ANALYST_REVIEW` triggers
- Valid ICAO 9303 MRZ check digits & MRZ-to-submission exact match
- Non-expired document (`days_until_expiry > 30`)
- Authentic camera EXIF metadata without editor signatures
- Sanctions screening score < `75.0`
- LLM visual corroboration succeeded and confirmed visual fields match MRZ

---

## 3. Human-in-the-Loop (HITL) Override Governance

- **Keyboard Shortcuts:** `A` (Approve), `R` (Reject), `E` (Escalate L2).
- **L1 Analyst Permissions:** May `APPROVE`, `REJECT`, or `ESCALATE` cases in `ANALYST_REVIEW` or `AUTO_CLEAR`.
- **L2 Supervisor Guard:** Approving a case whose automated decision was `ESCALATE_L2` requires `reviewer_role = L2_SUPERVISOR` and a mandatory compliance override note explaining why the deterministic alert was cleared.
- **Immutability:** Every triage run and analyst override writes an immutable audit event with timestamp, actor, role, reason code, and policy rule references.

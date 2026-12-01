# Design

## Context

See `proposal.md` for motivation. Source of truth for this prep work is XMUM AAO Workflow V3 Part A–H plus Part B exam appeal, Part D registration/graduation, and Part G miscellaneous application materials. Current prototype modules (timetable, etc.) do not yet model Finance touchpoints; Barracuda / ePayment remain external systems of record for money movement.

## Goals / Non-Goals

**Goals:**

- Freeze an AAO fee catalog and ownership boundary usable by later module designs.
- Define a single bill handshake and outstanding-gate pattern so each future module does not invent its own Finance story.
- Mark confirmed vs pending amounts explicitly so product/engineering do not hard-code unverified rates.

**Non-Goals:**

- Implementing UI pages, payment UI, or live Finance API adapters in this change.
- Replacing Finance / Barracuda as ledger of truth.
- Redesigning tuition, accommodation, scholarship, or visa products (学工/财务主责).
- Fixing courier commercial rates (AAO form already notes rates may change).

## Decisions

### Decision 1: Split catalog vs touchpoints capabilities

- **Choice:** Two specs — `aao-fee-catalog` (what can be charged / who owns it) and `aao-finance-touchpoints` (when/how AAO talks to Finance and gates actions).
- **Why:** Catalog answers product/finance workshops; touchpoints answer engineers wiring module state machines. Mixing them makes both harder to review.
- **Alternatives:** Single mega-spec — rejected as too dense for progressive module design.

### Decision 2: AAO initiates, Finance owns money state

- **Choice:** AAO emits billable business events; Finance creates invoices and owns paid/cancelled/refunded; AAO only advances academic workflow after paid/cleared signals.
- **Why:** Matches current manual process (Exam Unit → Finance invoice → student ePayment → receipt email → process).
- **Alternatives:** AAO embeds payment gateway — rejected; out of ownership and compliance scope.

### Decision 3: Outstanding gate is consume-only

- **Choice:** AAO treats outstanding as a boolean/status feed from Finance (plus optional amount/display). AAO does not recompute tuition/hostel ledgers.
- **Why:** Workflow already describes Finance sharing outstanding lists and unblocking after payment.
- **Alternatives:** AAO mirrors full student ledger — rejected for duplication risk.

### Decision 4: Amount statuses in catalog

- **Choice:** `confirmed` | `variable` | `pending-finance-confirm`.
- **Confirmed today:** Final exam appeal RM50/course; miscellaneous envelope/courier table (01.01.2024, variable note); robe deposit RM150 and late penalty RM20/day (ceremony FAQ).
- **Pending:** Retake fee unit price; extra credit fee formula; certificate fee amount; any document “additional charges” discretionary amounts.
- **Why:** Prevents false precision in early module designs.

### Decision 5: Fee family codes (proposed, to confirm with Finance)

| Code | Family | Typical trigger |
|------|--------|-----------------|
| `AAO_EXAM_APPEAL` | Final exam appeal | Appeal form accepted |
| `AAO_RETAKE` | Course retake | Retake approved, payment required |
| `AAO_EXTRA_CREDIT` | Extra credit / extra elective | Add beyond plan load requiring payment |
| `AAO_CERT_FEE` | Certificate production | Graduation photo/certificate process |
| `AAO_DOC_MISC` | Misc document additional charge | Case-by-case special request |
| `AAO_POSTAGE` | Envelope + courier | Hardcopy delivery |
| `FIN_ROBE_DEPOSIT` | Robe deposit/penalty | Convocation logistics (Finance counter) |

Codes are design proposals for mapping workshops; Finance chart-of-account codes may differ.

### Decision 6: Reference integration sketch (not implemented now)

```
 Student / Lecturer / AC
          │
          ▼
   AAO Academic Event ──bill request──▶ Finance / ePayment
          │                                │
          │◀──── paid / cancelled ─────────┘
          ▼
   Academic Fulfilment
   (add course / process appeal / ship docs / release cert)
          │
   Outstanding Gate ◀── status feed ── Finance
```

## Risks / Trade-offs

- [Pending amounts] → Hold workshops with Finance before locking UI copy or automated billing formulas; keep catalog status field.
- [Courier rate drift] → Treat postage as variable; store rate table version/date; allow Finance override amount.
- [Mixed ownership at convocation] → Robe deposit is Finance counter; AAO only gates certificate release on outstanding — document in checklists to avoid double invoicing.
- [Manual receipt email today] → Future callback/status sync is preferred; until then, design MUST allow manual receipt verification path.
- [Tuition outstanding vs AAO fees] → Gate consumes aggregate outstanding; do not assume AAO can distinguish every Finance line unless Finance API provides fee family.

## Migration Plan

1. Socialize catalog + touchpoint specs with AAO / Finance / product.
2. Confirm pending amounts and official fee family codes.
3. When a module (registration, appeal, documents, graduation) is designed, reference these specs instead of inventing local rules.
4. No production rollout in this change; rollback is simply not adopting the prep specs.

## Open Questions

- Exact retake / extra-credit pricing formula (per credit? per course? by programme/intake?).
- Exact graduation certificate fee and whether photo fee is bundled.
- Whether Finance will expose line-level outstanding (by fee family) or only aggregate block flag.
- Preferred technical channel: Barracuda sync, ePayment API, file drop, or hybrid — to be decided when first module implements integration.

# Material prototype revision: mandatory Q3 return

Controlled V1, Q4_ENABLED. This correction preserves six gates, four candidate maturities,
four authority bases, ACCEPT/REVISE/REJECT, and Q4 as the sole production canonicalization point.

`classify_prototype_revision(impact, reason)` remains a non-authoritative assessment API.
It does not accept `required_gate`, `resolved`, or Q3 acceptance flags. PRODUCT_MEANING
may strengthen an obligation; PROTOTYPE_EXPRESSION cannot weaken confirmed material facts.
The existing conservative material/expression classifier now reads retained raw revision facts;
its existing Chinese categories also recognize English names and business objects/capabilities.
Unclassified plain REJECT remains conservatively routed until an expression assessment,
provided no confirmed material record exists. This is not a new general semantic classifier.

Formal lifecycle state retains append-only `prototype_revisions` (raw instruction, source,
derived impact, prior candidate identity and Q3 identity, content hash) and assessment history.
Repeated assessments do not replace material evidence. Applied Q4 decision receipts detect
missing or replaced material history. Older V1 state without this index reconstructs material
records from the existing receipts or retained material classification and requires fresh Q3.
Malformed state fails closed; this does not provide protection against arbitrary privileged
rewriting of the entire runtime, journals and trusted evidence store.

A new canonical Human Q3 ACCEPT over a changed candidate identity records reviewed revision
hashes in the runtime-owned accepted definition identity. Existing journal, response, evidence,
packet, candidate and production binding checks remain required. Boolean flags do not satisfy
obligations; Q3 REVISE/REJECT do not create the closing identity. History is retained after ACCEPT.
Q3 ACCEPT invalidates the old prototype; a current generated/verified artifact is required for Q4.

Q4 OPEN and prototype validation use `require_q3_acceptance`, which independently rejects
unresolved material records regardless of `required_gate`. The canonical sink explicitly checks
unresolved material history even with a valid Q4 Human ACCEPT, then verifies Q3 and prototype
bindings. Engineering reuses current Q3 validity and the existing valid Q4 canonical baseline
consumer; there is no separate engineering classifier or obligation engine.

Formal regression: tests/m2/test_material_revision_obligation.py, registered in both full
regression and self-contained native qualification. All Human decisions in these tests are
synthetic platform fixtures. They do not establish Independent Audit or Real Validation.

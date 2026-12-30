# contract-redline-checklist

Deterministic two-version contract commercial-term redline checklist and diff verifier for legal-ops and business teams. Compare two plain-text contract drafts when Word Track Changes is missing to extract renewal notice, payment term, liability cap, breach/termination, and governing-law changes—with mandatory clause numbers, page numbers, and line citations.

> **Legal Disclaimer:** Sample/verification workflow only for pre-counsel review; does not constitute legal advice. All sample contract drafts in `samples/` use 100% synthetic fictional parties and terms.

## Deterministic Redline Checklist vs. Alternatives

| Dimension | Deterministic Clause-Cited Checklist (this repo) | Generic LLM Chat Summary | Manual Eye-Scan / Flat Diff |
|---|---|---|---|
| Works without Word Track Changes | **Yes** (plain-text v1 vs. v2) | Yes | Partial (noisy layout diffs) |
| Guaranteed clause + page + line citations | **Always enforced** (`Section 3.2 [p.2, L17]`) | Prone to omitted or hallucinated pages | Manual cross-checking |
| Resilient to section renumbering | **Yes** (matches commercial clauses by semantics) | Inconsistent | Breaks on renumbered paragraphs |
| Silent numeric edits caught reliably | **Yes** (`Net 45 -> Net 15`, `30d -> 90d`, `$150k -> $25k`) | Can gloss over subtle number swaps | Easy to miss on dense pages |
| Pre-counsel human gate | **Always required** (`requires_counsel_review=true`) | Often gives overconfident "looks fine" advice | Manual |
| Dependencies / privacy | **Python stdlib only** (runs 100% offline/locally) | Requires sending contract text to external API | Local |

## 5 Commercial-Term Change Detectors

Canonical rule definitions live in [`rules/redline_rules.json`](rules/redline_rules.json) with a synced human-readable mirror in [`rules/redline_rules.yaml`](rules/redline_rules.yaml) and JSON output schema in [`schema/redline_finding.schema.json`](schema/redline_finding.schema.json).

| Rule ID | Commercial Term Checked | Key Edits Detected | Mandatory Citations |
|---|---|---|---|
| `renewal_notice_change` | Renewal cycle & auto-renewal opt-out | Opt-out notice tightened (e.g., `30 days -> 90 days`), auto-renewal inserted, renewal length extended (`12 -> 24 months`) | `clause_id`, `page_start/end`, `line_start/end`, excerpt |
| `payment_terms_change` | Payment Net terms & trigger | Shortened payment terms (`Net 45 -> Net 15`), trigger shifted (`written_acceptance -> invoice_date`), higher monthly late fee | `clause_id`, `page_start/end`, `line_start/end`, excerpt |
| `liability_cap_change` | Limitation of liability cap | Fee-cap months reduced (`12 -> 3 months`), dollar floor flipped to lower cap (`$150,000 -> $25,000`), mutual cap narrowed to vendor-only | `clause_id`, `page_start/end`, `line_start/end`, excerpt |
| `breach_termination_change` | Breach cure & unilateral termination | Cure period shortened (`30 -> 10 days`), customer termination for convenience removed, unilateral suspension or fee acceleration added | `clause_id`, `page_start/end`, `line_start/end`, excerpt |
| `governing_law_dispute_change` | Governing law, venue & arbitration | State law changed (`Delaware -> Texas`), court venue replaced with binding AAA arbitration, prevailing-party fee shifting added | `clause_id`, `page_start/end`, `line_start/end`, excerpt |

## Quick Start (Zero Dependencies, Python 3.9+)

Compare the bundled synthetic two-version vendor MSA (`samples/vendor_msa_v1.txt` vs. `samples/vendor_msa_v2.txt`):

```bash
python3 checker/redline_diff.py \
  --v1 samples/vendor_msa_v1.txt \
  --v2 samples/vendor_msa_v2.txt
```

Emit deterministic JSON conforming to `schema/redline_finding.schema.json`:

```bash
python3 checker/redline_diff.py \
  --v1 samples/vendor_msa_v1.txt \
  --v2 samples/vendor_msa_v2.txt \
  --json
```

Use `--strict` in automated pre-counsel triage pipelines to exit with code `2` whenever any commercial-term change is detected:

```bash
python3 checker/redline_diff.py \
  --v1 samples/vendor_msa_v1.txt \
  --v2 samples/vendor_msa_v2.txt \
  --strict
```

Run the full unit test suite (standard library `unittest`, zero pip installs):

```bash
python3 -m unittest discover -s tests -v
```

### Sample Output

```text
=== Deterministic Contract Commercial-Term Redline Report ===
Ruleset v1.0.0 | Clauses parsed: v1=22, v2=22 | Commercial changes detected: 5 / 5 rules
Pre-counsel review gate: ALWAYS REQUIRED (requires_counsel_review=true)
Notice: Sample/verification workflow only for pre-counsel review; does not constitute legal advice.

[RL-001] RENEWAL_NOTICE_CHANGE | risk=high | change=modified
  category : Renewal Term & Auto-Renewal Notice
  v1_ref   : Section 3.2 (Auto-Renewal Notice) [p.2, L17-L17]
  v2_ref   : Section 3.2 (Auto-Renewal Notice) [p.2, L17-L17]
  delta    : renewal_term_months: 12 -> 24; opt_out_notice_days: 30 -> 90

[RL-002] PAYMENT_TERMS_CHANGE | risk=high | change=modified
  category : Payment Terms & Invoicing Trigger
  v1_ref   : Section 4.1 (Invoicing and Payment) [p.2, L20-L20]
  v2_ref   : Section 4.1 (Invoicing and Payment) [p.2, L20-L20]
  delta    : payment_days: 45 -> 15; payment_trigger: written_acceptance -> invoice_date; late_fee_monthly_pct: 1.0 -> 2.0

[RL-003] LIABILITY_CAP_CHANGE | risk=high | change=modified
  category : Limitation of Liability Cap
  v1_ref   : Section 7.1 (Liability Cap) [p.3, L31-L31]
  v2_ref   : Section 7.1 (Liability Cap) [p.3, L31-L31]
  delta    : fee_cap_months: 12 -> 3; dollar_cap: $150,000 -> $25,000; dollar_cap_type: minimum_floor -> maximum_cap; cap_symmetry: mutual -> vendor_only

[RL-004] BREACH_TERMINATION_CHANGE | risk=high | change=modified
  category : Breach Cure & Unilateral Termination
  v1_ref   : Section 8.1 (Termination for Cause and Convenience) [p.3, L34-L34]
  v2_ref   : Section 8.1 (Termination for Cause and Suspension) [p.3, L34-L34]
  delta    : cure_period_days: 30 -> 10; customer_convenience_termination: True -> False; unilateral_vendor_termination: False -> True; accelerated_fees: False -> True

[RL-005] GOVERNING_LAW_DISPUTE_CHANGE | risk=high | change=modified
  category : Governing Law & Dispute Resolution
  v1_ref   : Section 9.1 (Governing Law and Venue) [p.4, L38-L38]
  v2_ref   : Section 9.1 (Governing Law and Dispute Resolution) [p.4, L38-L38]
  delta    : governing_law: State of Delaware -> State of Texas; dispute_forum: courts -> binding_arbitration; venue: Wilmington, Delaware -> Austin, Texas; prevailing_party_fee_shifting: False -> True
```

## Repository Layout

- `rules/redline_rules.json` — Canonical commercial-term rule definitions, keyword matchers, and reviewer prompts.
- `rules/redline_rules.yaml` — Human-readable YAML mirror verified in sync with `redline_rules.json` by unit tests.
- `schema/redline_finding.schema.json` — JSON Schema (draft 2020-12) for structured redline findings with mandatory v1/v2 citations.
- `checker/redline_diff.py` — Zero-dependency Python 3.9+ CLI parser and deterministic commercial-term diff verifier.
- `samples/vendor_msa_v1.txt` & `samples/vendor_msa_v2.txt` — Synthetic 4-page vendor MSA pair containing unchanged boilerplate clauses plus five deliberate high-risk commercial edits (zero real client information).
- `tests/test_redline_diff.py` — Full `unittest` suite covering all five detectors, identical-draft clean pass, renumbered sections, newly inserted clauses, schema parity, and CLI exit codes.

## Honest Limits

1. **Plain-text extraction quality matters:** Export clean digital PDFs/DOCX with explicit page markers (`--- Page N ---` or `[Page N]`) before running; skewed scans, handwritten margin notes, and complex multi-column pricing tables still require manual line-by-line inspection.
2. **Pre-counsel triage only:** Deterministic diffing surfaces where commercial terms moved, but legal interpretation of defined terms, cross-referenced exhibits, IP indemnities, and regulatory compliance must always be performed by qualified legal counsel (`requires_counsel_review` is always forced to `true`).

## Related Workflow Preview

This open-source checklist is published by [GoalfyApp](https://www.goalfyai.com/) as part of our deterministic, source-cited workflow library. View the two-version Contract Redline Diff early-access preview here:

- Early-access preview: [https://www.goalfyai.com/early-access/contract-redline-diff](https://www.goalfyai.com/early-access/contract-redline-diff?utm_source=github&utm_medium=readme&utm_campaign=wave1_github&utm_content=contract_redline_01)
- Platform overview: [https://www.goalfyai.com/](https://www.goalfyai.com/)

## License

MIT License. See [`LICENSE`](LICENSE).

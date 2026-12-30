#!/usr/bin/env python3
"""Deterministic Two-Version Contract Commercial-Term Redline Diff Verifier.

Uses Python 3.9+ standard library only (zero third-party dependencies).
Parses two plain-text contract versions (e.g., exported from PDF/DOCX when Word
Track Changes is unavailable), aligns clauses across versions (even if sections
are renumbered), and deterministically extracts changes across five high-risk
commercial term categories with mandatory clause ID, page, and line citations:
  1. renewal_notice_change       — renewal cycle & auto-renewal opt-out notice
  2. payment_terms_change        — Net days, invoicing trigger, late fee rate
  3. liability_cap_change        — liability cap months, dollar cap, mutuality
  4. breach_termination_change   — breach cure days, convenience & unilateral terms
  5. governing_law_dispute_change — governing state/law, court vs arbitration, venue

Sample/verification workflow only for pre-counsel review; does not constitute
legal advice.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "rules" / "redline_rules.json"

PAGE_MARKER_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*---\s*Page\s+(?P<page>\d+)(?:\s+of\s+\d+)?\s*---\s*$", re.IGNORECASE),
    re.compile(r"^\s*\[Page\s+(?P<page>\d+)\]\s*$", re.IGNORECASE),
    re.compile(r"^\s*Page\s+(?P<page>\d+)\s+of\s+\d+\s*$", re.IGNORECASE),
)

# Matches:
#   Section 3. Term and Renewal
#   3.2 Auto-Renewal Notice. Following the Initial Term...
#   Article 7: Limitation of Liability
#   7.1 Liability Cap
SECTION_HEADING_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^\s*(?:Section|Article|Clause)\s+(?P<id>\d+(?:\.\d+)*)[.:]?\s+"
        r"(?P<title>[^.\n]{2,90}?)(?:\.\s+(?P<rest>.+))?\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?P<id>\d+\.\d+(?:\.\d+)*)[.)]?\s+"
        r"(?P<title>[A-Z][^.\n]{1,80}?)\.\s+(?P<rest>.+)\s*$"
    ),
    re.compile(
        r"^\s*(?P<id>\d+\.\d+(?:\.\d+)*)[.)]?\s+"
        r"(?P<title>[A-Z][^\n]{2,80}?)\s*$"
    ),
    re.compile(
        r"^\s*(?P<id>\d+)\.\s+"
        r"(?P<title>[A-Z][A-Za-z0-9 &/,\-]{2,70}?)\s*$"
    ),
)

WORD_TO_INT: Dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "forty-five": 45,
    "sixty": 60,
    "ninety": 90,
}


@dataclass
class ClauseBlock:
    clause_id: str
    clause_title: str
    page_start: int
    page_end: int
    line_start: int
    line_end: int
    lines: List[Tuple[int, int, str]] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return " ".join(
            re.sub(r"\s+", " ", text.strip())
            for _, _, text in self.lines
            if text.strip()
        )

    @property
    def body_text(self) -> str:
        if len(self.lines) <= 1:
            return self.full_text
        return " ".join(
            re.sub(r"\s+", " ", text.strip())
            for _, _, text in self.lines
            if text.strip()
        )

    def to_citation(self, extracted_terms: Dict[str, Any]) -> Dict[str, Any]:
        excerpt = self.full_text
        if len(excerpt) > 360:
            excerpt = excerpt[:357].rstrip() + "..."
        return {
            "clause_id": f"Section {self.clause_id}",
            "clause_title": self.clause_title,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "extracted_terms": extracted_terms,
            "excerpt": excerpt,
        }


def load_rules(rules_path: Optional[Path] = None) -> Dict[str, Any]:
    path = rules_path or DEFAULT_RULES_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def parse_contract(contract_text: str) -> List[ClauseBlock]:
    """Parse contract text into numbered ClauseBlocks with exact page & 1-based line numbers."""
    clauses: List[ClauseBlock] = []
    current: Optional[ClauseBlock] = None
    current_page = 1

    raw_lines = contract_text.splitlines()
    for line_no, raw_line in enumerate(raw_lines, start=1):
        if "\f" in raw_line:
            current_page += raw_line.count("\f")
            raw_line = raw_line.replace("\f", "")

        stripped = raw_line.strip()
        if not stripped:
            continue

        page_matched = False
        for p_pat in PAGE_MARKER_PATTERNS:
            pm = p_pat.match(stripped)
            if pm:
                current_page = int(pm.group("page"))
                page_matched = True
                break
        if page_matched:
            continue

        heading_match = None
        for h_pat in SECTION_HEADING_PATTERNS:
            hm = h_pat.match(stripped)
            if hm:
                heading_match = hm
                break

        if heading_match:
            if current is not None:
                clauses.append(current)
            clause_id = heading_match.group("id").strip()
            clause_title = heading_match.group("title").strip().rstrip(".:")
            current = ClauseBlock(
                clause_id=clause_id,
                clause_title=clause_title,
                page_start=current_page,
                page_end=current_page,
                line_start=line_no,
                line_end=line_no,
                lines=[(line_no, current_page, stripped)],
            )
        elif current is not None:
            current.lines.append((line_no, current_page, stripped))
            current.line_end = line_no
            current.page_end = current_page

    if current is not None:
        clauses.append(current)

    return clauses


def _parse_int_token(token: Optional[str]) -> Optional[int]:
    if not token:
        return None
    cleaned = token.strip().lower()
    if cleaned.isdigit():
        return int(cleaned)
    return WORD_TO_INT.get(cleaned)


def extract_renewal_terms(text: str) -> Dict[str, Any]:
    norm = normalize_whitespace(text)
    auto_renewal: Optional[bool] = None
    if re.search(
        r"\b(?:shall\s+not\s+automatically\s+renew|no\s+automatic\s+renewal|mutual\s+written\s+(?:agreement|consent)\s+to\s+renew)\b",
        norm,
        re.IGNORECASE,
    ):
        auto_renewal = False
    elif re.search(r"\bauto(?:matic(?:ally)?)?[\s-]?renew(?:al|s)?\b", norm, re.IGNORECASE):
        auto_renewal = True

    renewal_term_months: Optional[int] = None
    m_months = re.search(
        r"\b(?:successive|additional|renewal)\s+(?:terms?|periods?)?\s*(?:of\s+)?(\d+)[\s-]*months?\b",
        norm,
        re.IGNORECASE,
    )
    if m_months:
        renewal_term_months = int(m_months.group(1))
    else:
        m_years = re.search(
            r"\b(?:successive|additional|renewal)\s+(?:terms?|periods?)?\s*(?:of\s+)?(\d+|one|two|three)[\s-]*years?\b",
            norm,
            re.IGNORECASE,
        )
        if m_years:
            yrs = _parse_int_token(m_years.group(1))
            if yrs is not None:
                renewal_term_months = yrs * 12

    opt_out_notice_days: Optional[int] = None
    m_notice = re.search(
        r"(?:at\s+least|not\s+less\s+than|minimum\s+of|upon)?\s*"
        r"(?:[a-z\-]+\s*\()?(\d+)\)?\s*(?:calendar\s+|business\s+)?days(?:'|’)?\s*"
        r"(?:prior\s+)?written\s+notice(?:\s+of\s+non[\s-]?renewal)?",
        norm,
        re.IGNORECASE,
    )
    if m_notice:
        opt_out_notice_days = int(m_notice.group(1))
    else:
        m_notice_alt = re.search(
            r"written\s+notice(?:\s+of\s+non[\s-]?renewal)?\s+(?:at\s+least\s+)?"
            r"(?:[a-z\-]+\s*\()?(\d+)\)?\s*(?:calendar\s+|business\s+)?days",
            norm,
            re.IGNORECASE,
        )
        if m_notice_alt:
            opt_out_notice_days = int(m_notice_alt.group(1))

    return {
        "auto_renewal": auto_renewal,
        "renewal_term_months": renewal_term_months,
        "opt_out_notice_days": opt_out_notice_days,
    }


def extract_payment_terms(text: str) -> Dict[str, Any]:
    norm = normalize_whitespace(text)
    payment_days: Optional[int] = None

    m_net = re.search(r"\bNet[\s-]?(\d+)\b", norm, re.IGNORECASE)
    if m_net:
        payment_days = int(m_net.group(1))
    else:
        m_within = re.search(
            r"\b(?:payable|pay\b[^.]{0,35})\s+within\s+(?:[a-z\-]+\s*\()?(\d+)\)?\s*(?:calendar\s+|business\s+)?days\b",
            norm,
            re.IGNORECASE,
        )
        if m_within:
            payment_days = int(m_within.group(1))

    payment_trigger: Optional[str] = None
    if re.search(
        r"\b(?:following|from|after|upon)\s+(?:Customer(?:'|’)?s\s+)?(?:written\s+)?acceptance\b",
        norm,
        re.IGNORECASE,
    ):
        payment_trigger = "written_acceptance"
    elif re.search(
        r"\b(?:following|from|after|upon)\s+(?:the\s+)?(?:invoice\s+date|date\s+of\s+(?:the\s+)?invoice|receipt\s+of\s+(?:an?\s+)?(?:undisputed\s+)?invoice)\b",
        norm,
        re.IGNORECASE,
    ):
        payment_trigger = "invoice_date"
    elif re.search(
        r"\b(?:following|from|after|upon)\s+(?:the\s+)?delivery\b",
        norm,
        re.IGNORECASE,
    ):
        payment_trigger = "delivery"

    late_fee_monthly_pct: Optional[float] = None
    m_late = re.search(
        r"\b(\d+(?:\.\d+)?)\s*%\s*(?:per\s+month|monthly)\b",
        norm,
        re.IGNORECASE,
    )
    if m_late:
        late_fee_monthly_pct = float(m_late.group(1))

    return {
        "payment_days": payment_days,
        "payment_trigger": payment_trigger,
        "late_fee_monthly_pct": late_fee_monthly_pct,
    }


def extract_liability_cap(text: str) -> Dict[str, Any]:
    norm = normalize_whitespace(text)
    fee_cap_months: Optional[int] = None

    m_months = re.search(
        r"\b(?:preceding|prior|last)\s+(?:[a-z\-]+\s*\()?(\d+)\)?\s*months?\b",
        norm,
        re.IGNORECASE,
    )
    if m_months:
        fee_cap_months = int(m_months.group(1))
    else:
        m_months_alt = re.search(
            r"\b(?:[a-z\-]+\s*\()?(\d+)\)?\s*months?(?:'|’)?\s+(?:of\s+)?fees\b",
            norm,
            re.IGNORECASE,
        )
        if m_months_alt:
            fee_cap_months = int(m_months_alt.group(1))

    dollar_cap: Optional[str] = None
    m_dollar = re.search(r"\$([\d,]+(?:\.\d{2})?)", norm)
    if m_dollar:
        dollar_cap = "$" + m_dollar.group(1)

    dollar_cap_type: Optional[str] = None
    if dollar_cap:
        if re.search(r"\b(?:minimum\s+floor|not\s+less\s+than|at\s+least)\s+(?:of\s+)?" + re.escape(dollar_cap), norm, re.IGNORECASE):
            dollar_cap_type = "minimum_floor"
        elif re.search(r"\b(?:maximum\s+cap|up\s+to\s+a\s+maximum|capped\s+at|not\s+to\s+exceed)\s+(?:of\s+)?" + re.escape(dollar_cap), norm, re.IGNORECASE):
            dollar_cap_type = "maximum_cap"
        else:
            dollar_cap_type = "fixed_amount"

    cap_symmetry: Optional[str] = None
    if re.search(
        r"\b(?:either\s+party(?:'|’)?s|each\s+party(?:'|’)?s|neither\s+party(?:'|’)?s)\s+(?:total\s+|maximum\s+)?aggregate\s+liability\b",
        norm,
        re.IGNORECASE,
    ):
        cap_symmetry = "mutual"
    elif re.search(
        r"\b(?:Vendor(?:'|’)?s|Provider(?:'|’)?s|Supplier(?:'|’)?s)\s+(?:total\s+|maximum\s+)?aggregate\s+liability\b",
        norm,
        re.IGNORECASE,
    ):
        cap_symmetry = "vendor_only"

    return {
        "fee_cap_months": fee_cap_months,
        "dollar_cap": dollar_cap,
        "dollar_cap_type": dollar_cap_type,
        "cap_symmetry": cap_symmetry,
    }


def extract_breach_termination(text: str) -> Dict[str, Any]:
    norm = normalize_whitespace(text)
    cure_period_days: Optional[int] = None

    m_cure = re.search(
        r"\b(?:cure\s+such\s+breach|fail(?:s|ure)\s+to\s+cure[^.]{0,40}?)\s+within\s+"
        r"(?:[a-z\-]+\s*\()?(\d+)\)?\s*(?:calendar\s+|business\s+)?days\b",
        norm,
        re.IGNORECASE,
    )
    if m_cure:
        cure_period_days = int(m_cure.group(1))
    else:
        m_cure_alt = re.search(
            r"\b(?:[a-z\-]+\s*\()?(\d+)\)?\s*(?:calendar\s+|business\s+)?days(?:'|’)?\s*"
            r"(?:prior\s+)?written\s+notice\s+to\s+cure\b",
            norm,
            re.IGNORECASE,
        )
        if m_cure_alt:
            cure_period_days = int(m_cure_alt.group(1))

    customer_convenience_termination: Optional[bool] = None
    if re.search(
        r"\b(?:Customer\s+may\s+not|no\s+right\s+to|without\s+right\s+to)\s+terminate(?:\s+this\s+Agreement)?\s+for\s+convenience\b",
        norm,
        re.IGNORECASE,
    ):
        customer_convenience_termination = False
    elif re.search(
        r"\b(?:Customer|either\s+party)\s+may\s+terminate(?:\s+this\s+Agreement)?\s+for\s+convenience\b",
        norm,
        re.IGNORECASE,
    ):
        customer_convenience_termination = True

    unilateral_vendor_termination = bool(
        re.search(
            r"\bVendor\s+may\s+(?:immediately\s+|unilaterally\s+)?(?:suspend\s+or\s+terminate|terminate|suspend)\b"
            r"[^.]{0,90}\b(?:sole\s+discretion|unilaterally|at\s+any\s+time)\b",
            norm,
            re.IGNORECASE,
        )
    )

    accelerated_fees = bool(
        re.search(
            r"\b(?:all\s+)?remaining\s+(?:unpaid\s+)?fees\b[^.]{0,70}\b(?:immediately\s+due|accelerated|payable\s+in\s+full)\b",
            norm,
            re.IGNORECASE,
        )
    )

    return {
        "cure_period_days": cure_period_days,
        "customer_convenience_termination": customer_convenience_termination,
        "unilateral_vendor_termination": unilateral_vendor_termination,
        "accelerated_fees": accelerated_fees,
    }


def extract_governing_law_dispute(text: str) -> Dict[str, Any]:
    norm = normalize_whitespace(text)
    governing_law: Optional[str] = None
    m_law = re.search(
        r"\blaws?\s+of\s+(?:the\s+)?(?P<jur>State\s+of\s+[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)?|"
        r"Commonwealth\s+of\s+[A-Z][A-Za-z]+|England\s+and\s+Wales|Singapore|Ontario|"
        r"Delaware|New\s+York|California|Texas|Illinois|Massachusetts)\b",
        norm,
    )
    if m_law:
        governing_law = m_law.group("jur").strip()

    dispute_forum: Optional[str] = None
    if re.search(
        r"\b(?:final\s+and\s+)?binding\s+arbitration\b|\badministered\s+by\s+(?:AAA|JAMS|ICC|SIAC)\b",
        norm,
        re.IGNORECASE,
    ):
        dispute_forum = "binding_arbitration"
    elif re.search(
        r"\b(?:state\s+(?:or|and)\s+federal\s+courts|exclusive\s+jurisdiction\s+of\s+the\s+courts|courts\s+located\s+in)\b",
        norm,
        re.IGNORECASE,
    ):
        dispute_forum = "courts"

    venue: Optional[str] = None
    m_venue = re.search(
        r"\b(?:located\s+in|seated\s+in|held\s+in|administered\s+by\s+(?:AAA|JAMS|ICC|SIAC)\s+in)\s+"
        r"(?P<venue>[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2},\s*[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)?)\b",
        norm,
    )
    if m_venue:
        venue = m_venue.group("venue").strip()

    prevailing_party_fee_shifting: Optional[bool] = None
    if re.search(
        r"\bprevailing\s+party\b[^.]{0,80}\b(?:attorneys?(?:'|’)?\s+fees|legal\s+fees)\b",
        norm,
        re.IGNORECASE,
    ):
        prevailing_party_fee_shifting = True
    elif re.search(
        r"\beach\s+party\s+shall\s+bear\s+its\s+own\s+(?:attorneys?(?:'|’)?\s+fees|legal\s+fees)\b",
        norm,
        re.IGNORECASE,
    ):
        prevailing_party_fee_shifting = False

    return {
        "governing_law": governing_law,
        "dispute_forum": dispute_forum,
        "venue": venue,
        "prevailing_party_fee_shifting": prevailing_party_fee_shifting,
    }


EXTRACTORS: Dict[str, Callable[[str], Dict[str, Any]]] = {
    "renewal_notice_change": extract_renewal_terms,
    "payment_terms_change": extract_payment_terms,
    "liability_cap_change": extract_liability_cap,
    "breach_termination_change": extract_breach_termination,
    "governing_law_dispute_change": extract_governing_law_dispute,
}


def select_best_clause(
    clauses: Sequence[ClauseBlock], rule: Dict[str, Any]
) -> Optional[ClauseBlock]:
    """Select the clause that best matches a commercial rule, resilient to renumbering."""
    title_kws = [k.lower() for k in rule.get("title_keywords", [])]
    body_kws = [k.lower() for k in rule.get("body_keywords", [])]

    best_score = 0
    best_clause: Optional[ClauseBlock] = None

    for clause in clauses:
        title_l = clause.clause_title.lower()
        full_l = clause.full_text.lower()

        # Skip pure container headings that have no substantive body text (e.g. "Section 3. Term and Renewal")
        non_heading_body = re.sub(
            r"^(?:Section|Article|Clause)?\s*\d+(?:\.\d+)*[.:]?\s*"
            + re.escape(clause.clause_title)
            + r"[.:]?\s*",
            "",
            clause.full_text,
            flags=re.IGNORECASE,
        ).strip()
        if len(non_heading_body) < 15:
            continue

        title_hits = sum(1 for kw in title_kws if kw in title_l)
        body_hits = sum(1 for kw in body_kws if kw in full_l)
        # Prefer specific subsections (e.g. 3.2) when scores tie
        subsection_bonus = 1 if "." in clause.clause_id else 0
        score = title_hits * 3 + body_hits * 2 + subsection_bonus

        if (title_hits + body_hits) >= 2 and score > best_score:
            best_score = score
            best_clause = clause

    return best_clause


def _build_delta_summary(
    category: str,
    change_type: str,
    deltas: Sequence[Dict[str, Any]],
    v1_clause: Optional[ClauseBlock],
    v2_clause: Optional[ClauseBlock],
) -> str:
    if change_type == "added_in_v2" and v2_clause:
        return (
            f"{category} clause newly added in v2 at Section {v2_clause.clause_id} "
            f"(p.{v2_clause.page_start}, L{v2_clause.line_start}-L{v2_clause.line_end})."
        )
    if change_type == "removed_in_v2" and v1_clause:
        return (
            f"{category} clause present in v1 at Section {v1_clause.clause_id} "
            f"(p.{v1_clause.page_start}, L{v1_clause.line_start}-L{v1_clause.line_end}) "
            f"was removed in v2."
        )

    parts = [f"{d['field']}: {d['v1_value']} -> {d['v2_value']}" for d in deltas]
    return f"{category} changed ({'; '.join(parts)})."


def compare_contracts(
    v1_text: str,
    v2_text: str,
    rules: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Deterministically compare two contract text versions across commercial rules."""
    active_rules = rules if rules is not None else load_rules()
    v1_clauses = parse_contract(v1_text)
    v2_clauses = parse_contract(v2_text)

    findings: List[Dict[str, Any]] = []
    verified_unchanged: List[Dict[str, Any]] = []

    for rule in active_rules.get("rules", []):
        rule_id = rule["rule_id"]
        extractor = EXTRACTORS.get(rule_id)
        if extractor is None:
            continue

        c1 = select_best_clause(v1_clauses, rule)
        c2 = select_best_clause(v2_clauses, rule)

        if c1 is None and c2 is None:
            continue

        if c1 is None and c2 is not None:
            t2 = extractor(c2.full_text)
            deltas = [
                {"field": k, "v1_value": None, "v2_value": v}
                for k, v in t2.items()
                if v is not None
            ] or [{"field": "clause_presence", "v1_value": "absent", "v2_value": "present"}]
            findings.append(
                {
                    "rule_id": rule_id,
                    "category": rule["category"],
                    "risk_level": rule.get("risk_level", "high"),
                    "change_type": "added_in_v2",
                    "summary": _build_delta_summary(
                        rule["category"], "added_in_v2", deltas, None, c2
                    ),
                    "v1_citation": None,
                    "v2_citation": c2.to_citation(t2),
                    "commercial_delta": deltas,
                    "reviewer_prompt": rule["reviewer_prompt"],
                    "requires_counsel_review": True,
                }
            )
            continue

        if c1 is not None and c2 is None:
            t1 = extractor(c1.full_text)
            deltas = [
                {"field": k, "v1_value": v, "v2_value": None}
                for k, v in t1.items()
                if v is not None
            ] or [{"field": "clause_presence", "v1_value": "present", "v2_value": "absent"}]
            findings.append(
                {
                    "rule_id": rule_id,
                    "category": rule["category"],
                    "risk_level": rule.get("risk_level", "high"),
                    "change_type": "removed_in_v2",
                    "summary": _build_delta_summary(
                        rule["category"], "removed_in_v2", deltas, c1, None
                    ),
                    "v1_citation": c1.to_citation(t1),
                    "v2_citation": None,
                    "commercial_delta": deltas,
                    "reviewer_prompt": rule["reviewer_prompt"],
                    "requires_counsel_review": True,
                }
            )
            continue

        assert c1 is not None and c2 is not None
        t1 = extractor(c1.full_text)
        t2 = extractor(c2.full_text)

        deltas: List[Dict[str, Any]] = []
        for key in t1.keys():
            if t1[key] != t2[key]:
                deltas.append(
                    {"field": key, "v1_value": t1[key], "v2_value": t2[key]}
                )

        # Fallback guard: if text changed meaningfully (beyond whitespace/section numbering)
        # even when extracted structured fields matched, still surface it for human review.
        body1 = normalize_whitespace(
            re.sub(r"^(?:Section|Article|Clause)?\s*\d+(?:\.\d+)*[.:]?\s*", "", c1.full_text)
        )
        body2 = normalize_whitespace(
            re.sub(r"^(?:Section|Article|Clause)?\s*\d+(?:\.\d+)*[.:]?\s*", "", c2.full_text)
        )

        if not deltas and body1 != body2:
            deltas.append(
                {
                    "field": "clause_text_modified",
                    "v1_value": "original_wording",
                    "v2_value": "revised_wording",
                }
            )

        if deltas:
            findings.append(
                {
                    "rule_id": rule_id,
                    "category": rule["category"],
                    "risk_level": rule.get("risk_level", "high"),
                    "change_type": "modified",
                    "summary": _build_delta_summary(
                        rule["category"], "modified", deltas, c1, c2
                    ),
                    "v1_citation": c1.to_citation(t1),
                    "v2_citation": c2.to_citation(t2),
                    "commercial_delta": deltas,
                    "reviewer_prompt": rule["reviewer_prompt"],
                    "requires_counsel_review": True,
                }
            )
        else:
            verified_unchanged.append(
                {
                    "rule_id": rule_id,
                    "category": rule["category"],
                    "v1_clause": f"Section {c1.clause_id} (p.{c1.page_start}, L{c1.line_start}-L{c1.line_end})",
                    "v2_clause": f"Section {c2.clause_id} (p.{c2.page_start}, L{c2.line_start}-L{c2.line_end})",
                }
            )

    indexed_findings: List[Dict[str, Any]] = []
    for idx, finding in enumerate(findings, start=1):
        ordered = {"finding_id": f"RL-{idx:03d}"}
        ordered.update(finding)
        indexed_findings.append(ordered)

    return {
        "ruleset_version": active_rules.get("ruleset_version", "1.0.0"),
        "disclaimer": active_rules.get(
            "disclaimer",
            "Sample/verification workflow only for pre-counsel review; does not constitute legal advice.",
        ),
        "summary": {
            "v1_clauses_parsed": len(v1_clauses),
            "v2_clauses_parsed": len(v2_clauses),
            "rules_checked": len(active_rules.get("rules", [])),
            "findings_total": len(indexed_findings),
            "unchanged_checked": len(verified_unchanged),
            "requires_counsel_review": True,
        },
        "findings": indexed_findings,
        "verified_unchanged": verified_unchanged,
    }


def _fmt_cite(cite: Optional[Dict[str, Any]]) -> str:
    if cite is None:
        return "(absent)"
    page_str = (
        f"p.{cite['page_start']}"
        if cite["page_start"] == cite["page_end"]
        else f"p.{cite['page_start']}-{cite['page_end']}"
    )
    return (
        f"{cite['clause_id']} ({cite['clause_title']}) "
        f"[{page_str}, L{cite['line_start']}-L{cite['line_end']}]"
    )


def format_human_report(report: Dict[str, Any], strict: bool = False) -> str:
    s = report["summary"]
    lines: List[str] = [
        "=== Deterministic Contract Commercial-Term Redline Report ===",
        (
            f"Ruleset v{report['ruleset_version']} | "
            f"Clauses parsed: v1={s['v1_clauses_parsed']}, v2={s['v2_clauses_parsed']} | "
            f"Commercial changes detected: {s['findings_total']} / {s['rules_checked']} rules"
        ),
        "Pre-counsel review gate: ALWAYS REQUIRED (requires_counsel_review=true)",
        f"Notice: {report['disclaimer']}",
        "",
    ]

    if not report["findings"]:
        lines.append("No commercial-term changes detected across the checked clauses.")
    else:
        for f in report["findings"]:
            lines.append(
                f"[{f['finding_id']}] {f['rule_id'].upper()} | risk={f['risk_level']} | change={f['change_type']}"
            )
            lines.append(f"  category : {f['category']}")
            lines.append(f"  v1_ref   : {_fmt_cite(f['v1_citation'])}")
            lines.append(f"  v2_ref   : {_fmt_cite(f['v2_citation'])}")
            delta_str = "; ".join(
                f"{d['field']}: {d['v1_value']} -> {d['v2_value']}"
                for d in f["commercial_delta"]
            )
            lines.append(f"  delta    : {delta_str}")
            if f["v1_citation"]:
                lines.append(f"  v1_quote : {f['v1_citation']['excerpt']}")
            if f["v2_citation"]:
                lines.append(f"  v2_quote : {f['v2_citation']['excerpt']}")
            lines.append(f"  prompt   : {f['reviewer_prompt']}")
            lines.append("")

    if report["verified_unchanged"]:
        lines.append("Checked commercial categories with no detected changes:")
        for u in report["verified_unchanged"]:
            lines.append(f"  - {u['category']}: v1={u['v1_clause']} | v2={u['v2_clause']}")
        lines.append("")

    if strict and s["findings_total"] > 0:
        lines.append(
            "STRICT MODE: Exiting with code 2 because commercial-term changes require pre-counsel review."
        )
    elif strict:
        lines.append("STRICT MODE: Passed with 0 commercial-term changes.")

    return "\n".join(lines).rstrip() + "\n"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Deterministic two-version contract commercial-term redline checklist "
            "and diff verifier (Python standard library only)."
        )
    )
    parser.add_argument(
        "--v1",
        required=True,
        help="Path to Version 1 (baseline) contract plain-text file.",
    )
    parser.add_argument(
        "--v2",
        required=True,
        help="Path to Version 2 (counterparty return) contract plain-text file.",
    )
    parser.add_argument(
        "--rules",
        default=str(DEFAULT_RULES_PATH),
        help="Path to redline_rules.json (defaults to bundled rules/redline_rules.json).",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit deterministic machine-readable JSON output.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 2 whenever one or more commercial-term changes are detected.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        v1_text = Path(args.v1).read_text(encoding="utf-8")
        v2_text = Path(args.v2).read_text(encoding="utf-8")
        rules = load_rules(Path(args.rules))
        report = compare_contracts(v1_text, v2_text, rules=rules)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Redline check error: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(format_human_report(report, strict=args.strict), end="")

    if args.strict and report["summary"]["findings_total"] > 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

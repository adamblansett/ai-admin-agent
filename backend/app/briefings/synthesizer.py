import re
from datetime import datetime
from typing import Any

from app.briefings.embeddings import cosine_similarity
from app.db.models import ContextDocument
from app.llm.router import LLMRequest, LLMRouter

_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "into",
    "your",
    "are",
    "was",
    "were",
    "have",
    "has",
    "will",
    "meet",
    "meeting",
    "sync",
    "prep",
    "review",
}

_SENSITIVITY_KEYWORDS = (
    "risk",
    "sensitiv",
    "questioned",
    "concern",
    "blocker",
    "delay",
    "escalation",
    "concentration",
    "redline",
    "attestation",
)


def _tokenize(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
    return {tok for tok in tokens if tok not in _STOPWORDS}


def _best_excerpt(content: str, query_tokens: set[str]) -> str:
    lines = [line.strip() for line in re.split(r"[\n]+", content) if line.strip()]
    if not lines:
        return content[:220]
    best_line = lines[0]
    best_hits = -1
    for line in lines:
        line_tokens = _tokenize(line)
        hits = len(line_tokens & query_tokens)
        if hits > best_hits:
            best_hits = hits
            best_line = line
    return best_line[:240]


def retrieve_relevant_documents(
    docs: list[ContextDocument],
    *,
    meeting_title: str,
    attendee_emails: list[str],
    topic_keywords: list[str],
    query_embedding: list[float] | None = None,
    max_docs: int = 5,
) -> list[tuple[ContextDocument, float, str]]:
    """Score and rank context documents using hybrid dense vector + lexical overlap."""
    query_tokens = _tokenize(meeting_title) | _tokenize(" ".join(topic_keywords))
    normalized_emails = {email.strip().lower() for email in attendee_emails if email.strip()}

    scored: list[tuple[ContextDocument, float, str]] = []
    for doc in docs:
        doc_emails = {email.strip().lower() for email in (doc.attendee_emails_json or [])}
        email_matches = len(normalized_emails & doc_emails)

        doc_tags = {tag.strip().lower() for tag in (doc.tags_json or [])}
        tag_matches = len(query_tokens & doc_tags)

        title_tokens = _tokenize(doc.title)
        body_tokens = _tokenize(doc.content)
        title_hits = len(query_tokens & title_tokens)
        body_hits = len(query_tokens & body_tokens)

        lexical_score = (
            (email_matches * 0.45)
            + (tag_matches * 0.25)
            + (title_hits * 0.22)
            + min(0.35, body_hits * 0.08)
        )

        vector_sim = 0.0
        if query_embedding and doc.embedding_json:
            vector_sim = max(0.0, cosine_similarity(query_embedding, doc.embedding_json))

        # Require either direct metadata/lexical match or strong semantic similarity
        if lexical_score <= 0.0 and vector_sim < 0.18:
            continue

        raw_score = lexical_score + (vector_sim * 0.40)
        normalized_score = round(min(0.99, raw_score), 2)
        excerpt = _best_excerpt(doc.content, query_tokens)
        scored.append((doc, normalized_score, excerpt))

    scored.sort(key=lambda item: (-item[1], item[0].title))
    return scored[:max_docs]


def extract_open_action_items(
    scored_docs: list[tuple[ContextDocument, float, str]],
) -> list[dict[str, Any]]:
    """Parse ACTION:, TODO:, and checkbox items out of cited documents."""
    items: list[dict[str, Any]] = []
    seen_texts: set[str] = set()

    for doc, _score, _excerpt in scored_docs:
        for raw_line in doc.content.splitlines():
            line = raw_line.strip()
            match = re.match(r"^(?:ACTION|TODO)\s*:\s*(.+)$", line, flags=re.IGNORECASE)
            if not match:
                match = re.match(r"^\[\s*\]\s*(.+)$", line)
            if not match:
                continue

            item_text = match.group(1).strip()
            if not item_text or item_text in seen_texts:
                continue
            seen_texts.add(item_text)

            owner = doc.author
            owner_paren = re.search(r"\(Owner:\s*([^)]+)\)", item_text, flags=re.IGNORECASE)
            if owner_paren:
                owner = owner_paren.group(1).strip()
            else:
                lead_owner = re.match(r"^([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+to\s+", item_text)
                if lead_owner:
                    owner = lead_owner.group(1).strip()

            due_date: str | None = None
            due_match = re.search(
                r"\b(?:by|before|due)\s+([A-Za-z0-9 ,/-]+?)(?:\.|$)",
                item_text,
                re.I,
            )
            if due_match:
                due_date = due_match.group(1).strip()

            items.append(
                {
                    "owner": owner,
                    "item": item_text,
                    "due_date": due_date,
                    "status": "open",
                    "source_doc_id": doc.id,
                }
            )
    return items


async def synthesize_briefing(
    llm_router: LLMRouter,
    *,
    meeting_title: str,
    meeting_time_utc: datetime | None,
    attendees: list[dict[str, str]],
    scored_docs: list[tuple[ContextDocument, float, str]],
) -> dict[str, Any]:
    """Synthesize executive briefing dossier, action items, risks, and citations."""
    action_items = extract_open_action_items(scored_docs)
    citations = [
        {
            "document_id": doc.id,
            "title": doc.title,
            "source_uri": doc.source_uri,
            "relevance_score": score,
            "excerpt": excerpt,
        }
        for doc, score, excerpt in scored_docs
    ]

    talking_points: list[str] = []
    risks: list[str] = []
    for doc, _score, excerpt in scored_docs:
        talking_points.append(f"[{doc.title}] {excerpt}")
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", doc.content):
            cleaned = sentence.strip()
            if not cleaned:
                continue
            lowered = cleaned.lower()
            if any(kw in lowered for kw in _SENSITIVITY_KEYWORDS) and cleaned not in risks:
                risks.append(cleaned)

    if action_items:
        talking_points.append(
            f"Confirm {len(action_items)} open commitment(s), starting with: "
            f"{action_items[0]['item']}"
        )
    if not talking_points:
        talking_points.append(
            f"Align attendees on objectives and next-step owners for '{meeting_title}'."
        )
    if not risks:
        risks.append("No elevated sensitivities flagged across matched internal records.")

    doc_snippets = "\n".join(
        f"- {doc.title} ({doc.source_uri}): {excerpt}" for doc, _s, excerpt in scored_docs
    )
    prompt = (
        f"Synthesize an executive pre-meeting summary for '{meeting_title}'"
        + (f" scheduled at {meeting_time_utc.isoformat()}" if meeting_time_utc else "")
        + ".\n"
        f"Attendees: {', '.join(att.get('email', '') for att in attendees)}\n"
        f"Cited internal context:\n{doc_snippets or 'No matching documents found.'}"
    )

    llm_resp = await llm_router.generate(
        LLMRequest(
            task="briefing_summary",
            system_prompt=(
                "You are an executive chief-of-staff briefing synthesizer. Summarize key facts "
                "concisely and cite grounded context only."
            ),
            prompt=prompt,
            context={
                "meeting_title": meeting_title,
                "doc_titles": [doc.title for doc, _s, _e in scored_docs],
                "attendees": [att.get("name") or att.get("email", "") for att in attendees],
                "action_count": len(action_items),
            },
        )
    )

    return {
        "executive_summary": llm_resp.text,
        "talking_points_json": talking_points[:6],
        "open_action_items_json": action_items,
        "risks_and_sensitivities_json": risks[:5],
        "citations_json": citations,
        "llm_provider_used": llm_resp.provider,
        "pii_redacted": llm_resp.pii_redacted,
    }

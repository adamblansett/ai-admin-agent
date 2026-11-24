from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core.time_utils import ensure_utc, validate_iana_timezone
from app.db.models import CalendarEvent, ExecutiveProfile
from app.scheduling.schemas import (
    LocalizedSlotView,
    ScheduleConflictRead,
    SlotSolveRequest,
    SlotSuggestionRead,
)

_DAY_NAMES = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def intervals_overlap(
    a_start: datetime,
    a_end: datetime,
    b_start: datetime,
    b_end: datetime,
) -> bool:
    """Return True if half-open intervals [a_start, a_end) and [b_start, b_end) overlap."""
    return a_start < b_end and b_start < a_end


def expand_protected_blocks(
    profile: ExecutiveProfile,
    window_start_utc: datetime,
    window_end_utc: datetime,
) -> list[tuple[str, datetime, datetime]]:
    """Materialize recurring protected focus blocks into UTC intervals over a window."""
    exec_tz = validate_iana_timezone(profile.timezone)
    local_start = ensure_utc(window_start_utc).astimezone(exec_tz)
    local_end = ensure_utc(window_end_utc).astimezone(exec_tz)

    blocks: list[dict[str, Any]] = list(profile.protected_blocks_json or [])
    if not blocks:
        return []

    materialized: list[tuple[str, datetime, datetime]] = []
    cursor_date = local_start.date() - timedelta(days=1)
    end_date = local_end.date() + timedelta(days=1)

    while cursor_date <= end_date:
        day_name = _DAY_NAMES[cursor_date.weekday()]
        for block in blocks:
            allowed_days = {str(d).strip().lower() for d in block.get("days", [])}
            if day_name not in allowed_days:
                continue
            start_h = int(block.get("start_hour", 9))
            start_m = int(block.get("start_minute", 0))
            end_h = int(block.get("end_hour", 11))
            end_m = int(block.get("end_minute", 0))
            b_local_start = datetime(
                cursor_date.year,
                cursor_date.month,
                cursor_date.day,
                start_h,
                start_m,
                tzinfo=exec_tz,
            )
            b_local_end = datetime(
                cursor_date.year,
                cursor_date.month,
                cursor_date.day,
                end_h,
                end_m,
                tzinfo=exec_tz,
            )
            b_start_utc = b_local_start.astimezone(UTC)
            b_end_utc = b_local_end.astimezone(UTC)
            if intervals_overlap(b_start_utc, b_end_utc, window_start_utc, window_end_utc):
                materialized.append(
                    (str(block.get("label", "Protected Focus Block")), b_start_utc, b_end_utc)
                )
        cursor_date += timedelta(days=1)

    return materialized


def detect_conflicts(
    events: list[CalendarEvent],
    profile: ExecutiveProfile,
) -> list[ScheduleConflictRead]:
    """Identify overlapping events, buffer breaches, and protected block intrusions."""
    active = sorted(
        [ev for ev in events if ev.status != "cancelled"],
        key=lambda item: ensure_utc(item.start_utc),
    )
    conflicts: list[ScheduleConflictRead] = []
    buffer_delta = timedelta(minutes=max(0, profile.buffer_minutes))

    for i, evt_a in enumerate(active):
        a_start = ensure_utc(evt_a.start_utc)
        a_end = ensure_utc(evt_a.end_utc)
        for evt_b in active[i + 1 :]:
            b_start = ensure_utc(evt_b.start_utc)
            b_end = ensure_utc(evt_b.end_utc)
            if b_start < a_end:
                high = (
                    evt_a.is_protected
                    or evt_b.is_protected
                    or evt_a.priority in {"critical", "high", "focus_block"}
                    or evt_b.priority in {"critical", "high", "focus_block"}
                )
                conflicts.append(
                    ScheduleConflictRead(
                        conflict_type="overlap",
                        severity="high" if high else "medium",
                        event_id=evt_a.id,
                        event_title=evt_a.title,
                        conflicting_event_id=evt_b.id,
                        conflicting_title=evt_b.title,
                        start_utc=max(a_start, b_start),
                        end_utc=min(a_end, b_end),
                        message=f"'{evt_a.title}' overlaps with '{evt_b.title}'.",
                    )
                )
            elif buffer_delta > timedelta(0) and (b_start - a_end) < buffer_delta:
                gap_min = int((b_start - a_end).total_seconds() // 60)
                conflicts.append(
                    ScheduleConflictRead(
                        conflict_type="buffer_breach",
                        severity="medium",
                        event_id=evt_a.id,
                        event_title=evt_a.title,
                        conflicting_event_id=evt_b.id,
                        conflicting_title=evt_b.title,
                        start_utc=a_end,
                        end_utc=b_start,
                        message=(
                            f"Only {gap_min}m buffer between '{evt_a.title}' and '{evt_b.title}' "
                            f"(minimum {profile.buffer_minutes}m)."
                        ),
                    )
                )

    if active:
        min_start = min(ensure_utc(ev.start_utc) for ev in active)
        max_end = max(ensure_utc(ev.end_utc) for ev in active)
        protected_windows = expand_protected_blocks(profile, min_start, max_end)
        for evt in active:
            if evt.is_protected or evt.priority == "focus_block":
                continue
            ev_start = ensure_utc(evt.start_utc)
            ev_end = ensure_utc(evt.end_utc)
            for label, b_start, b_end in protected_windows:
                if intervals_overlap(ev_start, ev_end, b_start, b_end):
                    conflicts.append(
                        ScheduleConflictRead(
                            conflict_type="protected_block_intrusion",
                            severity="high",
                            event_id=evt.id,
                            event_title=evt.title,
                            conflicting_event_id=None,
                            conflicting_title=label,
                            start_utc=max(ev_start, b_start),
                            end_utc=min(ev_end, b_end),
                            message=f"'{evt.title}' intrudes into protected block '{label}'.",
                        )
                    )

    return conflicts


def _within_workday(
    start_utc: datetime,
    end_utc: datetime,
    tz: ZoneInfo,
    start_hour: int,
    end_hour: int,
) -> tuple[bool, datetime, datetime, float]:
    local_start = start_utc.astimezone(tz)
    local_end = end_utc.astimezone(tz)
    if local_start.weekday() >= 5 or local_end.weekday() >= 5:
        return False, local_start, local_end, 0.0
    if local_start.date() != local_end.date():
        return False, local_start, local_end, 0.0
    work_start = local_start.replace(hour=start_hour, minute=0, second=0, microsecond=0)
    if end_hour == 24:
        work_end = (local_start + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
    else:
        work_end = local_start.replace(hour=end_hour, minute=0, second=0, microsecond=0)
    ok = local_start >= work_start and local_end <= work_end
    midpoint = local_start + (local_end - local_start) / 2
    mid_hour = midpoint.hour + midpoint.minute / 60.0
    return ok, local_start, local_end, mid_hour


def _align_quarter_hour(dt: datetime) -> datetime:
    utc_dt = ensure_utc(dt).replace(second=0, microsecond=0)
    rem = utc_dt.minute % 15
    if rem != 0:
        utc_dt += timedelta(minutes=15 - rem)
    return utc_dt


def solve_meeting_slots(
    profile: ExecutiveProfile,
    existing_events: list[CalendarEvent],
    req: SlotSolveRequest,
) -> tuple[list[SlotSuggestionRead], int]:
    """Find optimal multi-party meeting slots across IANA timezones and focus blocks."""
    exec_tz = validate_iana_timezone(profile.timezone)
    duration = timedelta(minutes=req.duration_minutes)
    buffer_delta = timedelta(minutes=max(0, profile.buffer_minutes))

    search_start = _align_quarter_hour(req.search_start_utc)
    search_end = ensure_utc(req.search_end_utc)
    active_events = [ev for ev in existing_events if ev.status != "cancelled"]

    protected_windows = (
        expand_protected_blocks(profile, search_start, search_end)
        if req.respect_protected_blocks
        else []
    )

    suggestions: list[SlotSuggestionRead] = []
    evaluated_slots = 0
    cursor = search_start

    while cursor + duration <= search_end:
        evaluated_slots += 1
        cand_start = cursor
        cand_end = cursor + duration
        cursor += timedelta(minutes=15)

        exec_ok, exec_l_start, exec_l_end, exec_mid = _within_workday(
            cand_start,
            cand_end,
            exec_tz,
            profile.workday_start_hour,
            profile.workday_end_hour,
        )
        if not exec_ok:
            continue

        if req.respect_protected_blocks and any(
            intervals_overlap(cand_start, cand_end, b_start, b_end)
            for _, b_start, b_end in protected_windows
        ):
            continue

        conflict_found = False
        min_gap_seconds = 3600.0 * 4
        for ev in active_events:
            ev_start = ensure_utc(ev.start_utc)
            ev_end = ensure_utc(ev.end_utc)
            if ev.is_protected and intervals_overlap(cand_start, cand_end, ev_start, ev_end):
                conflict_found = True
                break
            if intervals_overlap(
                cand_start,
                cand_end,
                ev_start - buffer_delta,
                ev_end + buffer_delta,
            ):
                conflict_found = True
                break
            gap = min(
                abs((cand_start - ev_end).total_seconds()),
                abs((ev_start - cand_end).total_seconds()),
            )
            min_gap_seconds = min(min_gap_seconds, gap)
        if conflict_found:
            continue

        attendee_mids: list[float] = [exec_mid]
        localized_views: list[LocalizedSlotView] = [
            LocalizedSlotView(
                participant=profile.name,
                email=profile.email,
                timezone=exec_tz.key,
                local_start=exec_l_start.strftime("%a %Y-%m-%d %H:%M %Z"),
                local_end=exec_l_end.strftime("%a %Y-%m-%d %H:%M %Z"),
                within_workday=True,
            )
        ]

        attendees_ok = True
        for att in req.attendees:
            if any(
                intervals_overlap(cand_start, cand_end, busy.start_utc, busy.end_utc)
                for busy in att.busy_intervals
            ):
                attendees_ok = False
                break

            att_tz = validate_iana_timezone(att.timezone)
            att_ok, att_l_start, att_l_end, att_mid = _within_workday(
                cand_start,
                cand_end,
                att_tz,
                att.workday_start_hour,
                att.workday_end_hour,
            )
            if not att_ok:
                attendees_ok = False
                break

            attendee_mids.append(att_mid)
            localized_views.append(
                LocalizedSlotView(
                    participant=att.name,
                    email=att.email,
                    timezone=att_tz.key,
                    local_start=att_l_start.strftime("%a %Y-%m-%d %H:%M %Z"),
                    local_end=att_l_end.strftime("%a %Y-%m-%d %H:%M %Z"),
                    within_workday=True,
                )
            )

        if not attendees_ok:
            continue

        comfort_scores = [max(0.0, 1.0 - abs(mid - 12.5) / 6.0) for mid in attendee_mids]
        avg_comfort = sum(comfort_scores) / len(comfort_scores)
        spacing_bonus = 10.0 if min_gap_seconds >= 1800 else 5.0
        total_score = round(min(100.0, 70.0 + (avg_comfort * 20.0) + spacing_bonus), 1)

        tz_count = len({view.timezone for view in localized_views})
        rationale = (
            f"Respects {profile.buffer_minutes}m buffer & protected blocks across "
            f"{tz_count} timezone(s); midday comfort score {total_score}/100."
        )
        suggestions.append(
            SlotSuggestionRead(
                start_utc=cand_start,
                end_utc=cand_end,
                score=total_score,
                rationale=rationale,
                localized_views=localized_views,
            )
        )

    suggestions.sort(key=lambda item: (-item.score, item.start_utc))
    return suggestions[: req.max_suggestions], evaluated_slots

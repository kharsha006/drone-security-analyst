"""Security analyst agent.

Mode "llm": a tool-calling loop (LangChain chat model via the LLMClient adapter) that may only
answer from tool results. Mode "fallback": a deterministic router that calls the SAME tools and
formats their results, used when no LLM is configured, it fails, or it answers without tools.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from .context_manager import ConversationContext, QueryFilters
from .data_source import DataSource
from .llm import LLMClient, LLMUnavailableError
from .time_parser import parse_time_range
from .tools import VEHICLE_CLASSES, SecurityTools, collect_evidence

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a security analyst assistant for a docked drone monitoring a fixed property. "
    "Answer ONLY from tool results; call tools for every factual question. Include timestamps and "
    "frame/event/alert IDs as evidence. If tools return nothing, say the information is unavailable. "
    "Never claim two sightings are the same physical person or vehicle: detections are class-level "
    "and per-frame. Telemetry is simulated. Do not invent events."
)

_CLASS_PATTERNS = [
    (r"\b(people|persons?|men|man|women|woman|pedestrians?)\b", ("person",)),
    (r"\bvehicles?\b", VEHICLE_CLASSES),
    (r"\btrucks?\b", ("truck",)), (r"\bcars?\b", ("car",)), (r"\bbus(es)?\b", ("bus",)),
    (r"\b(motorcycles?|motorbikes?)\b", ("motorcycle",)), (r"\b(bicycles?|bikes?)\b", ("bicycle",)),
]
_FOLLOWUP = re.compile(r"\b(what about|how about|and|those|them|that|there|then|same|also|it)\b")
_ALERT_TYPES = [("restricted", "restricted_zone_entry"), ("night", "night_activity"),
                ("loiter", "loitering"), ("repeated", "repeated_vehicle_observation")]


@dataclass
class AgentAnswer:
    text: str
    mode: str                       # "llm" | "fallback"
    tool_calls: list = field(default_factory=list)
    evidence: dict = field(default_factory=dict)
    note: str | None = None


def _ts(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M:%S")


class SecurityAgent:
    def __init__(self, data_source: DataSource, llm: LLMClient | None = None,
                 context: ConversationContext | None = None, reference_date: date | None = None,
                 known_locations: list[str] | None = None, max_rounds: int = 5):
        self.tools = SecurityTools(data_source)
        self.llm = llm
        self.context = context or ConversationContext("default")
        self.reference_date = reference_date or date.today()
        self.known_locations = known_locations or ["Main Gate", "Parking Area", "Perimeter Fence", "Storage Yard"]
        self.max_rounds = max_rounds

    # ------------------------------------------------------------------ public
    def answer(self, question: str) -> AgentAnswer:
        q = question.strip()
        if not q:
            raise ValueError("question must not be empty")
        self.context.add("user", q)
        ans, note = None, None
        if self.llm is not None:
            try:
                ans = self._llm_answer()
            except LLMUnavailableError as exc:
                logger.warning("LLM unavailable: %s", exc)
                note = f"The external LLM is unavailable ({exc}); this answer comes directly from database records."
        if ans is None:
            ans = self._fallback_answer(q)
            ans.note = note or ans.note
            if note:
                ans.text = f"{note}\n\n{ans.text}"
        self.context.add("assistant", ans.text)
        return ans

    # ----------------------------------------------------------------- LLM mode
    def _llm_answer(self) -> AgentAnswer | None:
        msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + self.context.history(12)
        log, evidence = [], {"frame_ids": [], "event_ids": [], "alert_ids": []}
        for _ in range(self.max_rounds):
            reply = self.llm.complete(msgs, self.tools.openai_schemas())
            if not reply.tool_calls:
                if not log:  # ungrounded answer: refuse it, use the database-backed router
                    logger.warning("LLM answered without calling tools; using fallback")
                    return None
                return AgentAnswer(reply.text, "llm", log, evidence)
            msgs.append({"role": "assistant", "content": reply.text,
                         "tool_calls": [{"id": c.id, "name": c.name, "args": c.args} for c in reply.tool_calls]})
            for c in reply.tool_calls:
                res = self.tools.call(c.name, c.args)
                log.append({"name": c.name, "args": c.args, "ok": res.get("ok")})
                collect_evidence(res, evidence)
                msgs.append({"role": "tool", "tool_call_id": c.id, "name": c.name,
                             "content": json.dumps(res, default=str)})
        logger.warning("LLM exceeded %d tool rounds; using fallback", self.max_rounds)
        return None

    # ------------------------------------------------------------ fallback mode
    def _parse(self, q: str) -> QueryFilters:
        t = q.lower()
        classes: list[str] = []
        for pat, cl in _CLASS_PATTERNS:
            if re.search(pat, t):
                classes += [c for c in cl if c not in classes]
        loc = next((z for z in self.known_locations if z.lower() in t), None)
        tr = parse_time_range(t, self.reference_date)
        if re.search(r"summar|latest.*session", t): intent = "summary"
        elif "alert" in t: intent = "alerts"
        elif re.search(r"telemetry|altitude|coordinates|battery|drone (status|position|location)|where was the drone", t): intent = "telemetry"
        elif re.search(r"how many|number of|\bcount\b|unique tracked", t): intent = "count"
        elif re.search(r"more than once|\bagain\b|repeat|multiple times|twice", t): intent = "repeated"
        elif re.search(r"\bframes?\b|images?|photos?|\bshow\b", t): intent = "frames"
        elif re.search(r"\bvideos?\b", t): intent = "videos"
        elif re.search(r"event|happen|activity|observed|detected|\bseen\b|\bsaw\b|vehicles?|people", t): intent = "events"
        else: intent = None
        return QueryFilters(intent, tuple(classes) or None, loc, tr)

    def _fallback_answer(self, q: str) -> AgentAnswer:
        try:
            f = self._parse(q)
        except ValueError as exc:
            return AgentAnswer(f"I couldn't interpret the time range in your question: {exc}.", "fallback")
        has_filters = bool(f.classes or f.location or f.time_range)
        if _FOLLOWUP.search(q.lower()) or (f.intent is None and has_filters):
            f = self.context.fill_from_last(f)
        if f.intent is None:
            return AgentAnswer("I can answer questions about indexed frames, events, alerts, telemetry and "
                               "summaries, e.g. \"Show all frames containing people\" or \"What happened "
                               "between 09:00 and 12:00?\". I can't answer from general knowledge.", "fallback")
        self.context.remember(f)
        log: list = []
        text = getattr(self, f"_do_{f.intent}")(f, q, log)
        ev = {"frame_ids": [], "event_ids": [], "alert_ids": []}
        for entry in log:
            collect_evidence(entry["result"], ev)
        return AgentAnswer(text, "fallback", [{"name": e["name"], "args": e["args"]} for e in log], ev)

    # helpers
    @staticmethod
    def _class_args(classes):
        if not classes: return [None]
        if set(classes) == set(VEHICLE_CLASSES): return ["vehicle"]
        return list(classes)

    @staticmethod
    def _desc(f: QueryFilters) -> str:
        parts = []
        if f.classes:
            parts.append("vehicles" if set(f.classes) == set(VEHICLE_CLASSES) else "/".join(f.classes))
        if f.location: parts.append(f"near {f.location}")
        if f.time_range: parts.append(f"between {f.time_range.start:%Y-%m-%d %H:%M} and {f.time_range.end:%Y-%m-%d %H:%M}")
        return " ".join(parts) if parts else "for the whole recorded period"

    def _run(self, log, tool, **args):
        args = {k: v for k, v in args.items() if v is not None}
        res = self.tools.call(tool, args)
        log.append({"name": tool, "args": args, "result": res})
        return res

    def _time_args(self, f):
        return {"start": f.time_range.start.isoformat() if f.time_range else None,
                "end": f.time_range.end.isoformat() if f.time_range else None}

    def _gather(self, tool, key, f, log, class_arg):
        merged = {}
        for c in self._class_args(f.classes):
            r = self._run(log, tool, **{class_arg: c}, location=f.location, limit=200, **self._time_args(f))
            if not r["ok"]:
                return None, r["error"]
            for item in r["results"]:
                merged[item[key]] = item
        return sorted(merged.values(), key=lambda x: x.get("timestamp") or x.get("start_time")), None

    # intents
    def _do_frames(self, f, q, log):
        items, err = self._gather("search_frames", "frame_id", f, log, "object_class")
        if err: return f"Search failed: {err}"
        if not items: return f"No indexed frames match {self._desc(f)}."
        lines = [f"Found {len(items)} frame(s) {self._desc(f)}:"]
        for fr in items[:8]:
            cap = fr["caption"] or "no caption available"
            lines.append(f"- {_ts(fr['timestamp'])} | {fr['frame_id']} | {fr.get('location') or 'unknown location'} "
                         f"| {', '.join(fr['detected_objects']) or 'no detections'} | {cap}")
        if len(items) > 8: lines.append(f"...and {len(items) - 8} more.")
        return "\n".join(lines)

    def _events_text(self, f, items, header):
        lines = [header]
        for e in items[:10]:
            where = e.get("location") or "unknown location"
            lines.append(f"- {e['event_id']}: {e['object_category']} near {where}, {_ts(e['start_time'])} to "
                         f"{_ts(e['end_time'])} (frames: {', '.join(e['frame_ids'][:3])}"
                         f"{'...' if len(e['frame_ids']) > 3 else ''})")
        if len(items) > 10: lines.append(f"...and {len(items) - 10} more.")
        veh = [e for e in items if e["object_category"] in VEHICLE_CLASSES]
        cats = {e["object_category"] for e in veh}
        if any(sum(1 for e in veh if e["object_category"] == c) > 1 for c in cats):
            lines.append("Note: these are separate observations of the same vehicle class; the system cannot "
                         "establish whether they are the same physical vehicle without additional "
                         "identification evidence.")
        return "\n".join(lines)

    def _do_events(self, f, q, log):
        items, err = self._gather("search_events", "event_id", f, log, "object_category")
        if err: return f"Search failed: {err}"
        if not items: return f"No events were recorded {self._desc(f)}."
        return self._events_text(f, items, f"{len(items)} event(s) {self._desc(f)}:")

    def _do_repeated(self, f, q, log):
        if not f.classes:
            f = QueryFilters(f.intent, VEHICLE_CLASSES, f.location, f.time_range)
        items, err = self._gather("search_events", "event_id", f, log, "object_category")
        if err: return f"Search failed: {err}"
        if not items: return f"No observations were recorded {self._desc(f)}, so nothing was seen more than once."
        if len(items) == 1:
            return self._events_text(f, items, f"Only one separate observation was recorded {self._desc(f)}:")
        return self._events_text(f, items, f"{len(items)} separate observations were recorded {self._desc(f)}:")

    def _do_videos(self, f, q, log):
        r = self._run(log, "search_videos")
        if not r["ok"]:
            return f"Video lookup failed: {r['error']}"
        if not r["results"]:
            return "No videos have been uploaded or processed yet."
        lines = [f"{len(r['results'])} video(s) in database:"]
        for v in sorted(r["results"], key=lambda x: x.get("detections_count", 0), reverse=True):
            lines.append(
                f"- {v['video_id']} ({v['filename']}): status={v['status']}, "
                f"duration={v['duration_seconds']:.1f}s, frames={v.get('frames_indexed', 0)}, "
                f"detections={v.get('detections_count', 0)}, "
                f"tracked_vehicles={v.get('unique_tracked_vehicles', 0)}, "
                f"events={v.get('events_count', 0)}, alerts={v.get('alerts_count', 0)}, "
                f"location_source={v.get('location_source', 'unknown')}"
            )
        return "\n".join(lines)

    def _do_count(self, f, q, log):
        lines = []
        wants_unique = "unique" in q.lower() or "track" in q.lower()
        for c in self._class_args(f.classes):
            r = self._run(log, "count_detected_objects", object_class=c, location=f.location, **self._time_args(f))
            if not r["ok"]: return f"Count failed: {r['error']}"
            label = c or "all classes"
            tracked = r.get("unique_tracked_objects", 0)
            track_txt = (f" {tracked} unique track ID(s) observed." if tracked
                         else " No tracked IDs are recorded for these frames.") if wants_unique else ""
            lines.append(f"{label}: {r['detections_total']} detection(s) in {r['frames_with_class']} frame(s), "
                         f"at most {r['max_in_single_frame']} in a single frame, {r['events']} event(s).{track_txt}")
        if all("0 detection(s)" in l for l in lines):
            return f"No matching detections were recorded {self._desc(f)}."
        return (f"Counts {self._desc(f)}:\n" + "\n".join(f"- {l}" for l in lines) +
                "\nThese are per-frame detections, not a count of unique people or vehicles.")

    def _do_alerts(self, f, q, log):
        ql = q.lower()
        atype = next((v for k, v in _ALERT_TYPES if k in ql), None)
        sev = next((s for s in ("critical", "high", "medium", "low") if re.search(rf"\b{s}\b", ql)), None)
        r = self._run(log, "get_alerts", alert_type=atype, severity=sev, limit=200, **self._time_args(f))
        if not r["ok"]: return f"Alert lookup failed: {r['error']}"
        label = f"{sev} " if sev else ""
        label += (atype or "security") + " alerts"
        if not r["results"]:
            return f"No {label} were generated in the recorded data."
        lines = [f"{len(r['results'])} {label}:"]
        for a in r["results"]:
            vid = f" | video {a['video_id']}" if a.get("video_id") else ""
            raw_st = a.get("status")
            st_label = (
                raw_st if raw_st in ("acknowledged", "resolved")
                else ("acknowledged" if a["acknowledged"] else "new (unacknowledged)")
            )
            lines.append(f"- [{a['severity']}] {a['alert_type']} at {_ts(a['timestamp'])}, "
                         f"{a.get('location') or 'unknown location'}{vid}: {a['description']} "
                         f"(frames: {', '.join(a['supporting_frame_ids'][:3])}; {st_label})")
        return "\n".join(lines)

    def _do_telemetry(self, f, q, log):
        r = self._run(log, "get_telemetry", limit=10, **self._time_args(f))
        if not r["ok"]: return f"Telemetry lookup failed: {r['error']}"
        if not r["results"]: return "No telemetry records are available for this period."
        lines = [f"{len(r['results'])} telemetry record(s) (SIMULATED data; no real drone is connected):"]
        for t in r["results"]:
            lines.append(f"- {_ts(t['timestamp'])}: {t['location']}, lat {t['latitude']}, lon {t['longitude']}, "
                         f"alt {t['altitude']} m, status {t['drone_status']}")
        return "\n".join(lines)

    def _do_summary(self, f, q, log):
        r = self._run(log, "summarize_activity", location=f.location, **self._time_args(f))
        return r["summary"] if r["ok"] else f"Summary failed: {r['error']}"

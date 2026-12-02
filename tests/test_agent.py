import unittest
from datetime import date, datetime

from agent.context_manager import ConversationContext, InMemoryStore
from agent.llm import LLMReply, LLMUnavailableError, ToolCall
from agent.security_agent import SecurityAgent
from agent.summary import build_summary
from agent.time_parser import parse_time_range
from agent.tools import SecurityTools, normalize_classes
from tests.fakes import InMemoryDataSource

REF = date(2026, 12, 1)


def agent(ds=None, llm=None, ctx=None):
    return SecurityAgent(ds or InMemoryDataSource(), llm=llm, context=ctx, reference_date=REF)


class FakeLLM:
    def __init__(self, replies): self.replies, self.calls = list(replies), []
    def complete(self, messages, tools):
        self.calls.append(messages)
        r = self.replies.pop(0)
        if isinstance(r, Exception): raise r
        return r


class TimeParserTests(unittest.TestCase):
    def test_ranges(self):
        r = parse_time_range("What happened between 09:00 and 12:00?", REF)
        self.assertEqual((r.start, r.end), (datetime(2026, 12, 1, 9), datetime(2026, 12, 1, 12)))
        r = parse_time_range("what happened at midnight", REF)
        self.assertTrue(r.start < datetime(2026, 12, 1, 0, 1) < r.end)
        self.assertEqual(parse_time_range("events today", REF).start, datetime(2026, 12, 1))
        self.assertEqual(parse_time_range("yesterday", REF).start, datetime(2026, 11, 30))
        self.assertEqual(parse_time_range("between 9am and 5pm", REF).end, datetime(2026, 12, 1, 17))
        self.assertIsNone(parse_time_range("show trucks", REF))
        with self.assertRaises(ValueError):
            parse_time_range("between 12:00 and 09:00", REF)
        with self.assertRaises(ValueError):
            parse_time_range("between 25:00 and 26:00", REF)


class ToolTests(unittest.TestCase):  # TC18
    def setUp(self):
        self.t = SecurityTools(InMemoryDataSource())

    def test_search_and_empty_results(self):
        r = self.t.call("search_frames", {"object_class": "trucks"})
        self.assertTrue(r["ok"]); self.assertEqual([x["frame_id"] for x in r["results"]], ["F1", "F3"])
        r = self.t.call("search_frames", {"object_class": "bus"})
        self.assertEqual((r["ok"], r["count"]), (True, 0)); self.assertIn("No matching", r["message"])
        self.assertEqual(self.t.call("search_frames", {"object_class": "vehicle"})["count"], 2)

    def test_validation_errors(self):
        for name, args in [("search_frames", {"object_class": "dragon"}), ("search_frames", {"limit": 0}),
                           ("search_frames", {"limit": "5"}), ("search_frames", {"bogus": 1}),
                           ("search_frames", {"start": "yesterdayish"}),
                           ("search_frames", {"start": "2026-12-02", "end": "2026-12-01"}),
                           ("get_event_details", {}), ("nope", {})]:
            r = self.t.call(name, args)
            self.assertFalse(r["ok"], (name, args)); self.assertIn("error", r)

    def test_counts_are_per_frame_detections(self):
        r = self.t.call("count_detected_objects", {"object_class": "people", "start": "2026-12-01"})
        self.assertEqual((r["detections_total"], r["frames_with_class"], r["max_in_single_frame"]), (3, 2, 2))
        self.assertIn("not a count of unique", r["message"])

    def test_events_alerts_telemetry_history(self):
        ds = InMemoryDataSource()
        evs = self.t.call("search_events", {})["results"]
        self.assertEqual(len(evs), 4)
        d = self.t.call("get_event_details", {"event_id": evs[0]["event_id"]})
        self.assertTrue(d["ok"]); self.assertFalse(self.t.call("get_event_details", {"event_id": "EVT-x"})["ok"])
        self.assertEqual([a["alert_type"] for a in self.t.call("get_alerts", {})["results"]], ["night_activity", "repeated_vehicle_observation"])
        self.assertEqual(self.t.call("get_alerts", {"alert_type": "loitering"})["count"], 0)
        tel = self.t.call("get_telemetry", {})
        self.assertIn("SIMULATED", tel["note"])
        h = self.t.call("get_historical_observations", {"object_class": "person"})
        self.assertEqual([(o["frame_id"], o["object_class"]) for o in h["results"]],
                         [("F4", "person"), ("F2", "person"), ("F2", "person")])
        self.assertEqual(normalize_classes("buses"), ("bus",))


class AgentFallbackTests(unittest.TestCase):
    def test_example_questions(self):
        a = agent()
        r = a.answer("Show all frames containing people")
        self.assertEqual(r.mode, "fallback"); self.assertIn("F2", r.text); self.assertIn("F4", r.text)
        self.assertNotIn("F1", r.text)
        self.assertEqual(sorted(r.evidence["frame_ids"]), ["F2", "F4"])
        r = a.answer("Which vehicles were observed near the main gate?")
        self.assertIn("09:00:00", r.text); self.assertIn("12:00:00", r.text)
        self.assertIn("cannot establish whether they are the same physical vehicle", r.text)
        r = a.answer("Was a truck observed more than once?")
        self.assertIn("2 separate observations", r.text); self.assertIn("cannot establish", r.text)
        r = a.answer("What happened at midnight?")
        self.assertIn("00:01:00", r.text); self.assertNotIn("09:00", r.text)
        r = a.answer("What happened between 09:00 and 12:00?")
        self.assertIn("09:30:00", r.text); self.assertNotIn("00:01:00", r.text)
        r = a.answer("Were any restricted-zone alerts generated?")
        self.assertIn("No restricted_zone_entry alerts", r.text)
        r = a.answer("How many people were detected today?")
        self.assertIn("3 detection(s)", r.text); self.assertIn("not a count of unique", r.text)
        r = a.answer("Show me the alerts")
        self.assertIn("night_activity", r.text); self.assertIn("unacknowledged", r.text)
        r = a.answer("What is the drone altitude?")
        self.assertIn("SIMULATED", r.text)

    def test_empty_database_and_unanswerable(self):
        a = agent(InMemoryDataSource(frames=[]))
        self.assertIn("No events were recorded", a.answer("Which vehicles were observed today?").text)
        self.assertIn("nothing to summarize", a.answer("Summarize all events recorded today").text)
        self.assertIn("No telemetry", a.answer("show telemetry").text)
        r = agent().answer("What is the capital of France?")
        self.assertIn("can't answer from general knowledge", r.text)
        with self.assertRaises(ValueError):
            agent().answer("   ")
        self.assertIn("couldn't interpret", agent().answer("events between 12:00 and 09:00").text)

    # TC19
    def test_followup_uses_context(self):
        a = agent()
        a.answer("Which vehicles were observed near the main gate?")
        r = a.answer("What about the parking area?")
        self.assertIn("vehicles", r.text); self.assertIn("Parking Area", r.text)
        self.assertIn("No events", r.text)  # no vehicles at the parking area
        r = a.answer("And between 09:00 and 10:00?")
        self.assertIn("Parking Area", r.text)  # location still inherited
        a2 = agent()
        a2.answer("Show all frames containing people")
        r = a2.answer("What about near the main gate?")
        self.assertIn("F4", r.text); self.assertNotIn("F2", r.text)
        # an unrelated, self-contained question must not inherit old filters
        r = a2.answer("Show me the alerts")
        self.assertIn("night_activity", r.text)
        # an out-of-scope question after a valid query must still be rejected
        r = a2.answer("What is the capital of France?")
        self.assertIn("can't answer from general knowledge", r.text)
        # summary follow-up with location must scope to that location
        a3 = agent()
        a3.answer("Summarize all events recorded today")
        r = a3.answer("What about near the Storage Yard?")
        self.assertIn("nothing to summarize", r.text)
        self.assertEqual(len(a2.context.messages), 8)

    def test_conversation_persists_through_store(self):
        store = InMemoryStore()
        agent(ctx=ConversationContext("c1", store)).answer("show telemetry")
        self.assertEqual(len(ConversationContext("c1", store).messages), 2)


class AgentLLMTests(unittest.TestCase):
    def test_llm_tool_loop_is_grounded(self):
        llm = FakeLLM([LLMReply("", (ToolCall("1", "search_frames", {"object_class": "truck"}),)),
                       LLMReply("Two truck frames: F1 at 09:00 and F3 at 12:00.")])
        r = agent(llm=llm).answer("Any trucks?")
        self.assertEqual(r.mode, "llm"); self.assertEqual(r.tool_calls[0]["name"], "search_frames")
        self.assertEqual(r.evidence["frame_ids"], ["F1", "F3"])
        tool_msg = [m for m in llm.calls[1] if m["role"] == "tool"][0]
        self.assertIn("F1", tool_msg["content"])

    def test_llm_history_for_followups(self):
        llm = FakeLLM([LLMReply("", (ToolCall("1", "get_alerts", {}),)), LLMReply("One alert."),
                       LLMReply("", (ToolCall("2", "get_alerts", {}),)), LLMReply("Same alert.")])
        a = agent(llm=llm); a.answer("Any alerts?"); a.answer("And what severity?")
        contents = [m["content"] for m in llm.calls[2]]
        self.assertIn("Any alerts?", contents); self.assertIn("One alert.", contents)

    def test_llm_failure_ungrounded_and_bad_tool_args(self):
        r = agent(llm=FakeLLM([LLMUnavailableError("quota exceeded")])).answer("show telemetry")
        self.assertEqual(r.mode, "fallback"); self.assertIn("unavailable", r.text); self.assertIn("SIMULATED", r.text)
        r = agent(llm=FakeLLM([LLMReply("There was a red car at noon.")])).answer("show telemetry")
        self.assertEqual(r.mode, "fallback"); self.assertNotIn("red car", r.text)  # ungrounded answer rejected
        llm = FakeLLM([LLMReply("", (ToolCall("1", "search_frames", {"limit": 9999}),)), LLMReply("Could not search.")])
        r = agent(llm=llm).answer("trucks?")
        self.assertEqual(r.tool_calls[0]["ok"], False)  # validation error reported, not crashed


class SummaryTests(unittest.TestCase):  # TC20
    def test_summary_from_stored_data(self):
        ds = InMemoryDataSource()
        s = build_summary(ds.events, ds.alerts, ds.frames)
        self.assertIn("4 frame(s) indexed, 4 event(s) recorded, 2 alert(s)", s)
        self.assertIn("2 truck events near Main Gate (09:00:00, 12:00:00)", s)
        self.assertIn("1 person event near Parking Area (09:30:00; up to 2 detected at once)", s)
        self.assertIn("night_activity (high) near Main Gate at 00:01:00", s)
        self.assertIn("repeated_vehicle_observation (medium) near Main Gate at 12:00:00", s)
        self.assertIn("not been established", s)
        self.assertNotIn("bus", s)  # nothing invented
        self.assertIn("nothing to summarize", build_summary([], [], []))
        r = agent().answer("Summarize all events recorded today")
        self.assertIn("4 event(s) recorded", r.text)


if __name__ == "__main__":
    unittest.main()

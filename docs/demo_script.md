# Demonstration script (with voiceover)

**Preparation (do before recording):** run the real-model tests once so weights are cached; have a 30-120 s clip with people/vehicles; start the backend (`uvicorn main:app`) and dashboard (`streamlit run app.py`); empty or fresh `data/database/`. Use a recording start time of `00:00:00` so the night rule fires.

| # | On screen | Voiceover |
|---|---|---|
| 1 | **Overview**, all zeros | "This is the Drone Security Analyst. The system is empty, so every number you'll see comes from the video I'm about to process. Nothing here is hardcoded." |
| 2 | **Video Analysis**: upload the clip, set date and start time 00:00:00, zone Main Gate, interval 1 s, click upload | "I upload a property video and tell the system when it was recorded. The drone's telemetry is simulated and labelled that way: there is no real drone hardware attached." |
| 3 | Refresh until status is `completed`; show frame grid | "Frames are sampled once per second and each gets a unique ID. The sampling interval is configurable." |
| 4 | Point at boxes and confidence values | "These boxes come from YOLOv8 running on the frames: person, car, truck and so on, with confidence scores. YOLO gives categories, not vehicle identity." |
| 5 | Point at captions | "BLIP, a vision-language model, writes a description for each frame. If captioning ever fails, the frame is marked failed rather than given an invented caption." |
| 6 | **Telemetry** | "Each frame is linked to the nearest simulated telemetry record: coordinates, altitude, status and monitored zone, clearly flagged as simulated." |
| 7 | **Frame Explorer**: filter object = truck; then location; then a time range | "Every frame is indexed in SQLite, so I can search by object, location, caption text or time. The index survives restarts." |
| 8 | **Event History** | "Individual detections are grouped into events with start and end times and evidence frames. Continuity here is inferred from time proximity, and the description says so." |
| 9 | **Security Alerts**; open one; acknowledge it | "Alerts come from configurable rules: night-time activity, restricted zones, loitering, repeated vehicle sightings. Each links to its supporting frames, and the same event can't alert twice." |
| 10 | **AI Security Assistant**: "Show all frames containing people" | "The assistant answers from the database with tools, and lists the evidence it used." |
| 11 | "What happened at midnight?" then "What about near the main gate?" | "Follow-up questions keep context: it remembers I was asking about midnight activity." |
| 12 | "Was a truck observed more than once?" | "Notice the wording: it reports separate sightings but says it cannot establish whether they're the same physical vehicle." |
| 13 | **Video Analysis** -> video summary; or ask "Summarize all events recorded today" | "The summary is built only from stored events, alerts and captions, so it can't describe things that weren't observed." |
| 14 | Briefly show `docs/verification_report.md` | "Finally, I've documented exactly what was tested, what was mocked, and what remains a limitation." |

**Tips:** if no LLM key is set, the assistant's header shows "offline fallback"; answers still come from the database. Set the sidebar "'Today' means" date to the recording date so "today" questions match your clip.

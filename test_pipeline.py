"""Offline checks (no Gemini, no edge-tts). Run: python -m unittest test_pipeline -v"""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from google.genai import errors

import gemini_retry
import plan_episodes as plan
import review_episodes as review
from make_voice_and_srt import WAV_ARGS, join_segments
from recap_common import (
    BASE_DIR, SAME_SPEAKER_GAP, SPEAKER_SWITCH_GAP, SPEED, assign_voices, build_timeline,
    char_budget, compact_len, get_duration, split_cues, timeline_to_srt, tts_settings,
)
from render_all_parts import FPS, plan_clips

LINE = "ကျွန်တော်က ရွာဟောင်းကို ပြန်လာပြီး အိမ်ကို ပြုပြင်ခဲ့ပါတယ်။"


def transcript(seconds: float, step: float = 5.0) -> list[dict]:
    return [
        {"start": i * step, "end": i * step + 4, "text": f"line {i}"} for i in range(int(seconds / step))
    ]


def script(window: dict, budget: int, dialogue_every: int = 5) -> plan.EpisodeScript:
    count = round(budget / compact_len(LINE))
    size = (window["end"] - window["start"]) / count
    return plan.EpisodeScript(title="t", hook="h", on_screen_text=[], segments=[
        plan.ScriptSegment(
            role="dialogue" if i % dialogue_every == 3 else "narrator",
            speaker=("A", "B")[i // dialogue_every % 2] if i % dialogue_every == 3 else None,
            text=LINE,
            source_start=window["start"] + i * size,
            source_end=window["start"] + (i + 1) * size,
        ) for i in range(count)
    ])


NOTES = plan.WindowNotes(summary="s", beats=[], characters=[])
GUIDE = plan.StoryGuide(synopsis="s", terms=[], characters=[
    plan.Character(source_name="a", burmese_name="A", gender="male", description=""),
    plan.Character(source_name="b", burmese_name="B", gender="female", description=""),
])


class Windows(unittest.TestCase):
    def check(self, segments, target):
        windows = plan.build_windows(segments, target)
        self.assertEqual([s for w in windows for s in w["segments"]], segments)
        self.assertEqual(windows[0]["start"], 0.0)
        self.assertEqual(windows[-1]["end"], segments[-1]["end"])
        for a, b in zip(windows, windows[1:]):
            self.assertEqual(a["end"], b["start"])
        return windows

    def test_55_minutes_is_covered_to_the_end(self):
        windows = self.check(transcript(3300), 300)
        self.assertEqual(len(windows), 11)
        for w in windows:
            self.assertTrue(200 < w["end"] - w["start"] < 400)

    def test_short_and_tiny_transcripts(self):
        self.assertEqual(len(self.check(transcript(60), 300)), 1)
        self.check(transcript(10), 1)

    @unittest.skipUnless((BASE_DIR / "transcript.json").exists(), "no transcript.json")
    def test_real_transcript(self):
        segments = json.loads((BASE_DIR / "transcript.json").read_text(encoding="utf-8"))["segments"]
        self.check([s for s in segments if s["text"].strip()], 300)


class Scripts(unittest.TestCase):
    window = {"start": 300.0, "end": 600.0}

    def problems(self, s, budget):
        return plan.check_segments(plan.normalize_segments(s, self.window, GUIDE), self.window, budget)[1]

    def test_good_script_passes(self):
        self.assertEqual(self.problems(script(self.window, 2000), 2000), [])

    def test_bad_scripts_are_reported(self):
        self.assertIn("Add about", self.problems(script(self.window, 500), 2000)[0])
        self.assertIn("maximum", self.problems(script(self.window, 2000, 4).model_copy(update={
            "segments": [x.model_copy(update={"role": "dialogue", "speaker": "A"}) if i % 2 else x
                         for i, x in enumerate(script(self.window, 2000).segments)]}), 2000)[0])
        early = script({"start": 300.0, "end": 400.0}, 2000)
        self.assertIn("stops", self.problems(early, 2000)[0])

    def test_order_is_kept_and_times_move_forward(self):
        s = script(self.window, 2000)
        s.segments[4].source_start = 10.0
        s.segments[6].source_start = 9999.0
        for i, seg in enumerate(s.segments):
            seg.text = f"line {i}"
        out = plan.normalize_segments(s, self.window, GUIDE)
        self.assertEqual([x["text"] for x in out], [f"line {i}" for i in range(len(out))])
        starts = [x["source_start"] for x in out]
        self.assertEqual(starts, sorted(starts))
        self.assertTrue(all(300 <= t <= 600 for t in starts))

    def test_whole_plan_with_fake_gemini(self):
        real, calls = plan.ask, []

        def fake(client, model, prompt, schema, temperature):
            if schema is plan.WindowNotes:
                return NOTES
            if schema is plan.StoryGuide:
                return GUIDE
            calls.append(prompt)
            start, end = map(float, re.search(r"only seconds (\d+) to (\d+)", prompt).groups())
            # the first draft is too short, like the old planner's
            return script({"start": start, "end": end}, char_budget(90 if "PREVIOUS DRAFT" in prompt else 20))

        plan.ask = fake
        try:
            episodes = plan.plan(None, "m", "n", {"segments": transcript(3300)})
        finally:
            plan.ask = real
        self.assertEqual([e["part_index"] for e in episodes], list(range(1, 12)))
        self.assertEqual(len(calls), 22)
        self.assertEqual(episodes[-1]["source_window"]["end"], 3299.0)

    def test_review_may_only_change_text(self):
        segments = plan.normalize_segments(script(self.window, 2000), self.window, GUIDE)
        ep = {"part_index": 1, "title": "t", "segments": segments}
        lines = [review.ReviewedLine(id=i, text=LINE + "။") for i in range(1, len(segments) + 1)]
        new, rejected = review.apply_review(ep, review.ReviewedEpisode(part_index=1, title="n", lines=lines))
        self.assertEqual(rejected, "")
        self.assertEqual([{**s, "text": ""} for s in new["segments"]], [{**s, "text": ""} for s in segments])
        for bad in (lines[:-1], [review.ReviewedLine(id=x.id, text="တို") for x in lines]):
            kept, rejected = review.apply_review(ep, review.ReviewedEpisode(part_index=1, title="n", lines=bad))
            self.assertTrue(rejected)
            self.assertIs(kept, ep)


class GeminiErrors(unittest.TestCase):
    def client(self, code, message):
        class Models:
            calls = 0

            def generate_content(self, model, contents, config):
                self.calls += 1
                if code == 400 and config.thinking_config is None:
                    part = {"content": {"parts": [{"text": json.dumps({"source": "a", "burmese": "b"})}]}}
                    return gemini_retry.types.GenerateContentResponse.model_validate(
                        {"candidates": [{**part, "finish_reason": "STOP"}]})
                raise errors.ClientError(code, {"error": {"code": code, "message": message}})

        return type("Client", (), {"models": Models()})()

    def test_daily_limit_stops_at_once(self):
        client = self.client(429, "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier")
        with self.assertRaises(SystemExit):
            gemini_retry.generate_json(client, "m", "p", plan.Term, 0.2)
        self.assertEqual(client.models.calls, 1)

    def test_thinking_level_is_dropped_if_refused(self):
        client = self.client(400, "Thinking level is not supported for this model.")
        self.assertEqual(gemini_retry.generate_json(client, "m", "p", plan.Term, 0.2).source, "a")


class Voices(unittest.TestCase):
    def test_speakers_keep_one_voice_and_narrator_is_thiha(self):
        segments = plan.normalize_segments(script({"start": 0.0, "end": 300.0}, 2000), {"start": 0.0, "end": 300.0}, GUIDE)
        voices = assign_voices([{"segments": segments}, {"segments": segments}])
        self.assertEqual(set(voices), {"A", "B"})
        self.assertEqual(voices["B"]["voice"], "my-MM-NilarNeural")
        self.assertEqual(tts_settings(segments[0], voices)["voice"], "my-MM-ThihaNeural")
        self.assertNotEqual(tts_settings(segments[0], voices), tts_settings(segments[3], voices))


class Sync(unittest.TestCase):
    durations = [2.1, 3.37, 1.013, 4.2, 2.777]

    def segments(self):
        roles = [("narrator", None), ("narrator", None), ("dialogue", "A"), ("dialogue", "B"), ("narrator", None)]
        return [
            {"role": r, "speaker": s, "text": LINE, "source_start": 100.0 + 12 * i, "source_end": 112.0 + 12 * i}
            for i, (r, s) in enumerate(roles)
        ]

    def test_audio_timeline_and_srt_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            wavs = []
            for i, d in enumerate(self.durations):
                wavs.append(work / f"{i}.wav")
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=r=48000",
                                "-t", str(d), *WAV_ARGS, str(wavs[-1])], check=True)
            timeline = join_segments(wavs, self.segments(), work / "out.wav", work)
            total = get_duration(work / "out.wav")

        self.assertEqual([t["gap_after"] for t in timeline],
                         [SAME_SPEAKER_GAP, SPEAKER_SWITCH_GAP, SPEAKER_SWITCH_GAP, SPEAKER_SWITCH_GAP, 0.0])
        self.assertAlmostEqual(total, timeline[-1]["end"], delta=0.01)

        times = [
            [int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000 for h, m, s, ms in re.findall(r"(\d+):(\d+):(\d+),(\d+)", line)]
            for line in timeline_to_srt(timeline).splitlines() if "-->" in line
        ]
        self.assertEqual(times[0][0], 0.0)
        self.assertAlmostEqual(times[-1][1], total, delta=0.01)
        for a, b in zip(times, times[1:]):
            self.assertLessEqual(a[1], b[0])
        for seg in timeline:
            self.assertTrue(any(abs(t[0] - seg["start"]) < 0.002 for t in times))
            self.assertTrue(any(abs(t[1] - seg["end"]) < 0.002 for t in times))

    def test_clips_match_audio_and_never_repeat_footage(self):
        timeline = build_timeline(self.segments(), self.durations)
        total = timeline[-1]["end"]
        for window in ((100.0, 400.0), (100.0, 100.0 + total * SPEED), (100.0, 110.0)):
            clips, speed = plan_clips(timeline, total, window)
            self.assertEqual(sum(c["frames"] for c in clips), round(total * FPS))
            for a, b in zip(clips, clips[1:]):
                self.assertGreaterEqual(b["start"], a["start"] + a["source_dur"] - 1e-6)
            self.assertGreaterEqual(clips[0]["start"], window[0])
            self.assertLessEqual(clips[-1]["start"] + clips[-1]["source_dur"], window[1] + 1e-6)
            self.assertLessEqual(speed, SPEED)
        roomy, _ = plan_clips(timeline, total, (100.0, 400.0))
        self.assertEqual([c["start"] for c in roomy], [s["source_start"] for s in timeline])

    def test_cues_keep_words_whole(self):
        text = f"{LINE} {LINE}"
        self.assertEqual(" ".join(split_cues(text, 20)).split(), text.split())


if __name__ == "__main__":
    unittest.main()

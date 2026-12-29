"""Rebuild voice_XX.srt from the measured timeline in voice_XX.json."""
import json

from recap_common import BASE_DIR, timeline_to_srt


def main() -> None:
    episodes = json.loads((BASE_DIR / "episodes_reviewed.json").read_text(encoding="utf-8-sig"))
    for ep in episodes:
        idx = f"{int(ep['part_index']):02d}"
        timeline_path = BASE_DIR / f"voice_{idx}.json"
        if not timeline_path.exists():
            raise FileNotFoundError(f"{timeline_path.name} not found - run make_voice_and_srt.py first")
        timeline = json.loads(timeline_path.read_text(encoding="utf-8"))["segments"]
        (BASE_DIR / f"voice_{idx}.srt").write_text(timeline_to_srt(timeline), encoding="utf-8")
        print(f"Wrote voice_{idx}.srt")


if __name__ == "__main__":
    main()

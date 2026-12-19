import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.config import settings
from app.native_ai.lecture_digest import BASELINE_ID, FEATURES, MODEL_SCHEMA, build_digest
from scripts.train_lecture_ranker import evaluate, load_dataset, train


class LectureRankerTests(unittest.TestCase):
    def test_extracts_source_text_with_timestamps_and_skips_filler_and_repeats(self):
        transcript = "\n".join([
            "[00:00] Faculty: Can everyone hear me at the back of the class?",
            "[00:15] Faculty: Load balancing distributes traffic across several servers.",
            "[00:21] Faculty: Load balancing distributes traffic across several servers.",
            "[00:45] Faculty: Health checks exclude unavailable servers from traffic routing.",
            "[Slide 01:10] Round robin assigns requests to servers in repeating order.",
        ])
        with patch.object(settings, "native_lecture_ranker_path", ""):
            digest = build_digest(transcript)
        self.assertEqual(digest["notes_model_id"], BASELINE_ID)
        self.assertTrue(digest["review_required"])
        self.assertEqual(digest["notes"], digest["candidate_notes"])
        self.assertEqual(digest["statement_count"], 5)
        self.assertEqual([row["statement_number"] for row in digest["notes"]], [2, 4, 5])
        self.assertEqual([row["timestamp"] for row in digest["notes"]], ["00:15", "00:45", "01:10"])
        self.assertTrue(all(row["text"] in transcript for row in digest["notes"]))
        self.assertNotIn("hear me", digest["summary"])

    def test_loads_fully_local_weights_and_rejects_invalid_artifact(self):
        transcript = ("Indexes reduce the number of rows scanned when searching a table. "
                      "Queries can use an indexed key to find matching records. "
                      "Maintaining indexes adds work whenever a database row is changed.")
        with TemporaryDirectory() as folder:
            valid = Path(folder) / "valid.json"
            valid.write_text(json.dumps({"schema_version": MODEL_SCHEMA, "model_id": "sample-ranker",
                                         "features": FEATURES, "weights": [1] * len(FEATURES)}), encoding="utf-8")
            with patch.object(settings, "native_lecture_ranker_path", str(valid)):
                self.assertEqual(build_digest(transcript)["notes_model_id"], "sample-ranker")
            with patch.object(settings, "native_lecture_ranker_path", str(Path(folder) / "missing.json")):
                with self.assertRaisesRegex(ValueError, "model is unavailable"):
                    build_digest(transcript)

    def test_training_and_held_out_evaluation_do_not_share_cohorts(self):
        topics = ["Caching", "Scheduling", "Indexing", "Partitioning"]
        rows = [{
            "group": topic, "split": "train" if index < 2 else "test", "approved_statement_numbers": [1],
            "transcript": (f"{topic} is defined as the main topic for reviewing the design in this lesson. "
                           "The design tradeoffs are visible when the workload increases over several hours. "
                           "For example, a substantial workload can reveal unpredictable latency in practice."),
        } for index, topic in enumerate(topics)]
        with TemporaryDirectory() as folder:
            dataset = Path(folder) / "training.jsonl"
            dataset.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            examples = load_dataset(dataset)
            weights = train(examples["train"])
            self.assertEqual(len(weights), len(FEATURES))
            self.assertEqual(evaluate(examples["test"], weights)["lectures"], 2)
            artifact = Path(folder) / "candidate.json"
            script = Path(__file__).resolve().parents[1] / "scripts" / "train_lecture_ranker.py"
            result = subprocess.run([sys.executable, str(script), str(dataset), str(artifact)],
                                    capture_output=True, text=True, check=True)
            report = json.loads(result.stdout)
            self.assertEqual(set(report["held_out_evaluation"]), {"baseline", "candidate"})
            with patch.object(settings, "native_lecture_ranker_path", str(artifact)):
                digest = build_digest(rows[-1]["transcript"])
            self.assertEqual(digest["notes_model_id"], report["model_id"])

            rows[-1]["group"] = rows[0]["group"]
            dataset.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cohort"):
                load_dataset(dataset)

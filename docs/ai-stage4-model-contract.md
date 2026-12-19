# EKEEKRTA Stage 4 local-model contract

Stage 4 never downloads a model and never calls an external inference API. The
institution supplies reviewed executables and immutable model IDs in the backend
environment. The worker passes local private paths without invoking a shell.

## Speech executable

Invocation:

```text
<speech-executable> --input-audio <mono-16khz-wav> --output-json <temporary-json>
```

Required output:

```json
{
  "schema_version": 1,
  "language": "en",
  "segments": [
    {
      "start_ms": 0,
      "end_ms": 6400,
      "speaker": "Faculty",
      "confidence": 0.91,
      "text": "Verified recognized speech goes here."
    }
  ]
}
```

Segments must be time ordered, bounded, nonempty and individually scored from
zero to one. The combined private transcript must contain 180–100,000
characters. Invalid JSON, unexpected schema versions, missing output, oversized
output, non-monotonic timestamps and invalid confidence values fail closed.

## Optional slide OCR executable

Invocation:

```text
<ocr-executable> --input-frames <sampled-jpeg-directory> --output-json <temporary-json>
```

Required output:

```json
{
  "schema_version": 1,
  "slides": [
    {"timestamp_ms": 30000, "confidence": 0.88, "text": "Recognized slide text"}
  ]
}
```

At most 500 slide observations are accepted. OCR evidence is appended to the
private transcript draft and therefore receives the same faculty review; it is
not independently published.

## Dataset needed to build EKEEKRTA-owned models

The code contract is complete, but training cannot begin without institutionally
approved data. Collect consented lecture recordings and human transcripts that
represent the actual languages, accents, course terminology, microphones,
background noise and screen-sharing conditions. Keep speaker/course cohorts
separate across training, validation and test splits to prevent leakage.

For speech, preserve timestamped utterances, speaker labels and a reviewed text
normalization policy. For OCR, preserve the source frame, exact transcription,
language/script, slide-versus-camera label and duplicate-slide grouping. Remove
or restrict personal and sensitive data before it enters a training set.

Evaluate speech word/character error rates, course-term recall, speaker error and
confidence calibration. Evaluate OCR character/word error by slide type. Set
acceptance thresholds from a real pilot; EKEEKRTA must not invent a universal
accuracy claim. A model that does not pass the institution's held-out test set
must not be configured in production.

## Human control

Model output always becomes a private draft. Faculty can correct the transcript,
select or exclude each proposed statement, approve topic labels and publish or
unpublish notes. Students never receive raw recordings, raw transcripts,
candidate statements, model confidence or unreviewed slide text.

## Train the transcript-to-notes ranker

Faculty can already paste a reviewed transcript into a completed class and build a
private draft. The shipped ranker selects up to six exact transcript excerpts,
reduces repeated statements, and includes timestamps when the transcript contains
them. Use `[00:15] Faculty: ...` for timestamped speech. This baseline uses fixed
weights and runs without a trained model, external service or network call.

To fit a candidate ranker, start with de-identified, faculty-reviewed transcripts.
Obtain permission for model training separately from permission to prepare class
notes. Choose up to six relevant statements per lecture. Use the following command
from `backend` to see numbered, eligible excerpts before labeling:

```powershell
.\.venv\Scripts\python.exe scripts/train_lecture_ranker.py ..\private-ai-data\lecture.txt --list-statements
```

Store a private UTF-8 JSONL file with one object per lecture. Each object has
`group` (a pseudonymous course/presenter cohort), `split` (`train` or `test`),
`transcript` (full reviewed text), and `approved_statement_numbers` (the
faculty reference selection). Group related lectures together to keep the same
course or presenter out of both splits. The trainer requires two records per
split for a smoke test; use a broader, representative held-out set for release.

```powershell
.\.venv\Scripts\python.exe scripts/train_lecture_ranker.py ..\private-ai-data\lectures.jsonl ..\private-ai-data\lecture-ranker-v1.json
```

The script compares precision, recall and F1 against the baseline on the held-out
set. The new JSON contains feature weights and aggregate metrics. Keep that set
untouched during tuning and inspect actual missed or redundant notes with faculty.
Deploy an approved, versioned artifact with `NATIVE_LECTURE_RANKER_PATH` set on the
backend and any recording worker that generates drafts, then restart both.
Leave the setting empty to use the built-in baseline. Feeding audio into this
workflow still requires a separately evaluated transcription model.

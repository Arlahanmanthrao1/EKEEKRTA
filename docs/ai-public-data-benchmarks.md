# Ekeekrta AI public dataset benchmarks

The dashboard runs its course search, curated study-resource ranking, teaching
drafts and progress guidance locally. The registration page offers editable
setup recommendations based on institution type and goal. Student data, prompts, class recordings
and private course notes were excluded from these public-data experiments.
These scripts run outside the application and do not write to the LMS database.

## Results

| Task | Public dataset and attribution | Held-out result | Application status |
| --- | --- | --- | --- |
| Cited course retrieval | Rajpurkar, Jia and Liang. [SQuAD 2.0](https://rajpurkar.github.io/SQuAD-explorer/), CC BY-SA 4.0 | 80.06% answer-span hit in the first excerpt and 86.12% in the first three on 5,928 answerable questions. Abstained on 17.78% of 5,945 unanswerable questions. | Dashboard presents related passages for the reader to check. The benchmark supplies each item's reference paragraph. These figures are separate from the official SQuAD exact-match score. |
| Lecture-note ranking | AMI Consortium. [AMI manual annotations v1.6.2](https://groups.inf.ed.ac.uk/ami/download/), CC BY 4.0. [Official scenario partition](https://groups.inf.ed.ac.uk/ami/corpus/datasets.shtml) | Trained on 523 windows from 97 meetings. On 122 windows from 20 unseen meetings, extractive precision rose from 43.64% to 55.40% and F1 from 0.2156 to 0.2737. Recall was 18.18%. | A trained pilot artifact is available via `--model-out` for private classroom integration testing. Meeting summaries are a proxy task. Institution rollout needs faculty-rated lecture notes. |
| Early student support | Kuzilek, Hlosta and Zdrahal. [Open University Learning Analytics Dataset](https://doi.org/10.24432/C5KK69), CC BY 4.0 | Day-60 logistic regression trained on 14,672 enrolment records. On 8,120 later records, AUROC was 0.7102 versus 0.5 for the constant baseline. Recall at the fixed 0.5 threshold was 43.85%. | Offline only. Features use submission timing and assessment counts, without assessment scores or personal attributes. Pre-cutoff withdrawals are excluded and no held-out student appears in training. The dashboard uses transparent support rules. |
| Handwriting prototype | Alpaydin and Kaynak. [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), CC BY 4.0 | Own nearest-centroid model trained on 3,823 samples. Accuracy was 89.37% on 1,797 samples from different writers. | Offline isolated-digit baseline. Page segmentation, words, formulas, bilingual handwriting, and rubric-based assessment still require dedicated data and evaluation. |
| Voice keyword prototype | Pete Warden and contributors. [Google Mini Speech Commands](https://www.tensorflow.org/tutorials/audio/simple_audio), CC BY | Local keyword model reached 68.12% on 1,722 clips from 371 held-out speakers. Training used 6,278 clips from 1,379 separate speakers. | Offline closed-set experiment on eight short words. No evaluation of natural commands, classroom speech, or false activation. |

## Reproduce locally

Save the original public files to a local data folder outside the application
checkout. The scripts use Python 3.11. Use the backend environment for the AMI
runner because it imports the application's lecture ranker.

| File | Original archive | SHA-256 |
| --- | --- | --- |
| `squad-dev-v2.0.json` | [Stanford development set](https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json) | `80a5225e94905956a6446d296ca1093975c4d3b3260f1d6c8f68bc2ab77182d8` |
| `ami-manual-1.6.2.zip` | [University of Edinburgh manual annotations](https://groups.inf.ed.ac.uk/ami/AMICorpusAnnotations/ami_public_manual_1.6.2.zip) | `b56e5babb2496b8795deeeda7e71178d7fbc9963f94276cf2a3f4b56ebbc9f9d` |
| `oulad.zip` | [UCI Open University data archive](https://archive.ics.uci.edu/static/public/349/open+university+learning+analytics+dataset.zip) | `f2ed1902616c1fe8d2824d872c0b7d2d72be435bf0124d077044fe4be2c6d3e4` |
| `optdigits.zip` | [UCI Optdigits archive](https://archive.ics.uci.edu/static/public/80/optical+recognition+of+handwritten+digits.zip) | `0d7b054fea010270e9b3f06411c654c5e59547732ad626381980baffe0a23fb0` |
| `mini_speech_commands.zip` | [TensorFlow data archive](https://storage.googleapis.com/download.tensorflow.org/data/mini_speech_commands.zip) | `49650f2341b26d886b46b3f4fb8fed59e30300b17550f1ee4a768b3106cf93a0` |

From the project root in PowerShell, set the path to the folder containing
the downloaded files.

```powershell
$aiBenchData = 'C:/path/to/ai-research-local'
$python = '.\backend\.venv\Scripts\python.exe'
& $python backend/scripts/evaluate_course_retrieval.py "$aiBenchData/squad-dev-v2.0.json"
& $python backend/scripts/benchmark_ami_notes.py "$aiBenchData/ami-manual-1.6.2.zip" --out "$aiBenchData/ami-notes-benchmark.json" --model-out "$aiBenchData/lecture-ranker.json"
& $python backend/scripts/train_early_risk.py "$aiBenchData/oulad.zip" --out "$aiBenchData/early-risk-benchmark.json"
& $python backend/scripts/train_digit_recognizer.py "$aiBenchData/optdigits.zip" --out "$aiBenchData/digit-recognizer.json"
```

For the voice benchmark, install NumPy into an isolated research environment.
The app itself needs no new dependency for these changes.

```powershell
& $python -m pip install --target "$aiBenchData/python-deps" numpy==2.2.6
$env:PYTHONPATH = "$aiBenchData/python-deps"
& $python backend/scripts/train_keyword_recognizer.py "$aiBenchData/mini_speech_commands.zip" --out "$aiBenchData/keyword-recognizer.json"
```

## Data still needed for the product

- **Voice and live lecture transcription.** [LibriSpeech](https://www.openslr.org/12)
  provides CC BY 4.0 read English audio. [Common Voice](https://common-voice.github.io/common-voice-docs/en/datasets/)
  provides additional accent coverage under the license listed for each release.
  Measure course names, numbers, classroom noise and in-app commands with the
  [Ekeekrta voice pilot protocol](voice-dataset-spec.md). The browser capture
  and local model interface already exist. Training the owned speech model
  and verifying multi-device live capture are separate work.
- **Handwritten assignments.** Collect line-level scans and verified transcripts
  for the languages and notation used in each course. For rubric assistance, add
  faculty-reviewed scores and explanations with separate review and evaluation.
- **Institution recommendations and prediction.** Use institution-authorized,
  time-stamped terms and outcome definitions. Compare to the live rule baseline,
  test calibration and error rates across groups, and conduct a shadow pilot.
- **Generative language model.** Collect licensed text and human-reviewed
  grounding, abstention, and role-safety examples. Measure usefulness on held-out
  courses before using it to write course answers or assessments.

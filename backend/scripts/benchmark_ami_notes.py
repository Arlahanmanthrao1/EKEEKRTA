"""Train and test the Ekeekrta extractive notes ranker on AMI 1.6.2 annotations."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from train_lecture_ranker import Example, evaluate, train
from app.native_ai.lecture_digest import BASELINE_WEIGHTS, FEATURES, MODEL_SCHEMA, transcript_statements


# Official AMI scenario-only partition. Development groups are excluded.
TRAIN = set("""ES2002 ES2005 ES2006 ES2007 ES2008 ES2009 ES2010 ES2012 ES2013 ES2015 ES2016
               IS1000 IS1001 IS1002 IS1003 IS1004 IS1005 IS1006 IS1007
               TS3005 TS3008 TS3009 TS3010 TS3011 TS3012""".split())
TEST = {"ES2004", "ES2014", "IS1009", "TS3003", "TS3007"}
NITE = "{http://nite.sourceforge.net/}"
ID = NITE + "id"
CHILD = NITE + "child"
WINDOW_SECONDS = 360


def elements(archive, filename, tag):
    return ET.fromstring(archive.read(filename)).iter(tag)


def linked_range(href, positions):
    references = re.findall(r"id\(([^)]+)\)", href)
    if not references or len(references) > 2 or any(reference not in positions for reference in references):
        return range(0)
    return range(positions[references[0]], positions[references[-1]] + 1)


def collect_turns(archive, names, meeting, summary_file):
    summary_links = {}
    for child in elements(archive, summary_file, CHILD):
        href = child.get("href", "")
        summary_links.setdefault(href.split("#", 1)[0], []).append(href)

    turns = []
    speaker_pattern = re.compile(rf"dialogueActs/{meeting}\.([A-Z])\.dialog-act\.xml")
    for file in sorted(names):
        match = speaker_pattern.fullmatch(file)
        if not match:
            continue
        words_file = f"words/{meeting}.{match[1]}.words.xml"
        if words_file not in names:
            continue
        words = [word for word in elements(archive, words_file, "w") if word.get(ID)]
        word_positions = {word.get(ID): index for index, word in enumerate(words)}
        acts = [act for act in elements(archive, file, "dact") if act.get(ID)]
        act_positions = {act.get(ID): index for index, act in enumerate(acts)}
        selected = {index for link in summary_links.get(Path(file).name, [])
                    for index in linked_range(link, act_positions)}
        for index, act in enumerate(acts):
            span = sorted({offset for child in act.iter(CHILD)
                           for offset in linked_range(child.get("href", ""), word_positions)})
            if not span:
                continue
            start = words[span[0]].get("starttime")
            text = " ".join(words[offset].text or "" for offset in span).strip()
            text = re.sub(r"\s+([.,?!;:])", r"\1", text)
            if start is not None and len(text) >= 30:
                turns.append((float(start), text, index in selected))
    return sorted(turns)


def collect_examples(archive):
    names = set(archive.namelist())
    splits = {"train": [], "test": []}
    meeting_counts = {"train": 0, "test": 0}
    for file in sorted(names):
        match = re.fullmatch(r"extractive/([A-Z]{2}\d{4})[a-z]\.extsumm\.xml", file)
        if not match:
            continue
        group = match[1]
        split = "train" if group in TRAIN else "test" if group in TEST else None
        if split is None:
            continue
        windows = {}
        meeting = Path(file).name.split(".")[0]
        for start, text, selected in collect_turns(archive, names, meeting, file):
            # Use timestamps to preserve the mapping from NXT dialogue acts to
            # statements even when the product splits one turn into sentences.
            windows.setdefault(int(start // WINDOW_SECONDS), []).append((text, selected))
        usable = []
        for turns in windows.values():
            if len(turns) < 3 or not any(selected for _, selected in turns):
                continue
            transcript = "\n".join(f"[{index}:00] {text}" for index, (text, _) in enumerate(turns))
            statements = transcript_statements(transcript)
            approved = {item.number for item in statements
                        if item.eligible and turns[int(item.timestamp.split(":")[0])][1]}
            if approved:
                usable.append(Example(statements, approved))
        meeting_counts[split] += bool(usable)
        splits[split].extend(usable)
    if not all(splits.values()):
        raise ValueError("Expected train and test meetings with usable extractive labels")
    return splits, meeting_counts


def run(path):
    with ZipFile(path) as archive:
        splits, meeting_counts = collect_examples(archive)
    weights = train(splits["train"])
    with path.open("rb") as dataset_file:
        digest = hashlib.file_digest(dataset_file, "sha256").hexdigest()
    return {
        "dataset": "AMI manual annotations v1.6.2",
        "dataset_sha256": digest,
        "partition": "AMI scenario-only train and unseen evaluation groups",
        "meeting_counts": meeting_counts,
        "window_seconds": WINDOW_SECONDS,
        "train_windows": len(splits["train"]),
        "features": list(FEATURES),
        "candidate_weights": weights,
        "baseline": evaluate(splits["test"], BASELINE_WEIGHTS),
        "candidate": evaluate(splits["test"], weights),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--model-out", type=Path, help="Write an offline pilot ranker artifact to a new file")
    args = parser.parse_args()
    benchmark = run(args.dataset)
    result = json.dumps(benchmark, indent=2) + "\n"
    if args.out:
        args.out.write_text(result, encoding="utf-8")
    if args.model_out:
        model = {
            "schema_version": MODEL_SCHEMA,
            "model_id": "ekeekrta-lecture-ami-pilot-v1",
            "features": FEATURES,
            "weights": benchmark["candidate_weights"],
            "dataset_sha256": benchmark["dataset_sha256"],
            "held_out_evaluation": {"baseline": benchmark["baseline"], "candidate": benchmark["candidate"]},
        }
        with args.model_out.open("x", encoding="utf-8") as stream:
            json.dump(model, stream, indent=2)
            stream.write("\n")
    print(result, end="")

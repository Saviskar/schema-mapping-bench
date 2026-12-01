import fnmatch
import glob
import json
import os
import re
import sys

import pandas as pd

# builds expected_concepts/<csv>.json: the concept each CSV column is, from expected/ and ontology/target_concepts.json
# a value is one concept, "none", or a list of accepted answers like expected/ (e.g. ["ManualAlarmMark", "none"])
# usage: .venv/bin/python scripts/build_expected_concepts.py

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT_DIR = os.path.join(ROOT, "expected_concepts")

# exact key first, then a wildcard key such as sales_2024_*
def concept_for(tags, name):
    if name in tags:
        return tags[name]
    for key, concept in tags.items():
        if "*" in key and fnmatch.fnmatchcase(name, key):
            return concept
    return None

# store_sales_2024_01..09 share one entry in target_concepts.json
def tag_key(target):
    if re.fullmatch(r"store_sales_2024_\d{2}", target):
        return "store_sales_2024"
    return target

def main():
    with open(os.path.join(ROOT, "ontology", "target_concepts.json")) as f:
        tags = json.load(f)
    os.makedirs(OUT_DIR, exist_ok=True)
    failed = False

    for csv_path in sorted(glob.glob(os.path.join(ROOT, "data", "*.csv"))):
        name = os.path.splitext(os.path.basename(csv_path))[0]
        expected_paths = sorted(glob.glob(os.path.join(ROOT, "expected", f"{name}.*.json")))
        if not expected_paths:
            print(f"{name}: skipped, no expected files")
            continue

        # loaded the same way main.py and eval.py do, so column names match what the model sees
        df = pd.read_csv(csv_path)

        # column -> concept -> inputs that gave it that concept
        found = {}
        # columns whose expected list also accepts "none"
        none_ok_columns = set()
        for path in expected_paths:
            target = os.path.basename(path).split(".")[1]
            target_tags = tags.get(tag_key(target))
            if target_tags is None:
                sys.exit(f"{target}: no entry in target_concepts.json")
            with open(path) as f:
                expected = json.load(f)
            for input_name, columns in expected.items():
                if columns == "none":
                    continue
                if isinstance(columns, str):
                    columns = [columns]
                # a list can allow "none" as well, e.g. ["Unnamed: 12", "none"]; then "none" stays an accepted answer
                none_ok = "none" in columns
                columns = [column for column in columns if column != "none"]
                concept = concept_for(target_tags, input_name)
                if concept is None:
                    sys.exit(f"{target}.{input_name}: input not tagged in target_concepts.json")
                for column in columns:
                    if column not in df.columns:
                        sys.exit(f"{name}: expected column {column!r} ({target}.{input_name}) not in the CSV")
                    found.setdefault(column, {}).setdefault(concept, []).append(f"{target}.{input_name}")
                    if none_ok:
                        none_ok_columns.add(column)

        # a column with two concepts is reported, never resolved here
        conflicts = {column: concepts for column, concepts in found.items() if len(concepts) > 1}
        if conflicts:
            failed = True
            for column, concepts in conflicts.items():
                print(f"{name}: conflict on column {column!r}")
                for concept, inputs in concepts.items():
                    print(f"    {concept} <- {', '.join(inputs)}")
            print(f"{name}: not written because of conflicts")
            continue

        result = {}
        for column in df.columns:
            concepts = found.get(column)
            if not concepts:
                result[column] = "none"
            elif column in none_ok_columns:
                result[column] = [next(iter(concepts)), "none"]
            else:
                result[column] = next(iter(concepts))

        with open(os.path.join(OUT_DIR, f"{name}.json"), "w") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
        none_count = sum(1 for value in result.values() if value == "none")
        list_count = sum(1 for value in result.values() if isinstance(value, list))
        print(f"{name}: {len(result)} columns, {len(result) - none_count} tagged, {none_count} none, {list_count} with alternatives")

    if failed:
        sys.exit(1)

if __name__ == "__main__":
    main()

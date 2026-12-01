import csv
import fnmatch
import glob
import json
import os
import re
import sys

# checks ontology/concepts.json and ontology/target_concepts.json against targets/ and the GS1 terms
# usage: python3 scripts/check_ontology.py

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DAILY_CONCEPT = "DailySalesAmount"

def load(path):
    with open(os.path.join(ROOT, path)) as f:
        return json.load(f)

# store_sales_2024_01..09 are one target; its inputs are the union of all months
def target_inputs():
    targets = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "targets", "*.json"))):
        name = os.path.splitext(os.path.basename(path))[0]
        if re.fullmatch(r"store_sales_2024_\d{2}", name):
            name = "store_sales_2024"
        with open(path) as f:
            inputs = json.load(f)["inputs"]
        targets.setdefault(name, set()).update(inputs)
    return targets

# gs1 ids that are stable or have no status
def gs1_ids():
    with open(os.path.join(ROOT, "ontology", "gs1_terms.csv"), newline="") as f:
        return {row["id"] for row in csv.DictReader(f) if row["status"] in ("stable", "")}

def main():
    concepts = load("ontology/concepts.json")
    tags = load("ontology/target_concepts.json")
    targets = target_inputs()
    gs1 = gs1_ids()
    problems = []

    for target, inputs in targets.items():
        tagged = tags.get(target)
        if tagged is None:
            problems.append(f"{target}: target has no tags")
            continue
        # keys with * are patterns, e.g. sales_2024_* covers every daily column
        patterns = [key for key in tagged if "*" in key]
        exact = set(tagged) - set(patterns)
        for name in sorted(inputs - exact):
            if not any(fnmatch.fnmatchcase(name, p) for p in patterns):
                problems.append(f"{target}.{name}: input not tagged")
        for name in sorted(exact - inputs):
            problems.append(f"{target}.{name}: tagged but not an input of the target")
        for p in patterns:
            if not any(fnmatch.fnmatchcase(name, p) for name in inputs):
                problems.append(f"{target}.{p}: pattern matches no input of the target")

    for target in sorted(set(tags) - set(targets)):
        problems.append(f"{target}: tagged but no such target in targets/")

    used = set()
    for target, tagged in tags.items():
        seen = {}
        for name, concept in tagged.items():
            if concept not in concepts:
                problems.append(f"{target}.{name}: concept {concept} not in concepts.json")
                continue
            used.add(concept)
            if concept != DAILY_CONCEPT and concept in seen:
                problems.append(f"{target}: {seen[concept]} and {name} both tagged {concept}")
            seen.setdefault(concept, name)

    for concept, entry in concepts.items():
        if set(entry) != {"description", "standard", "used_by_targets"}:
            problems.append(f"{concept}: keys should be description, standard, used_by_targets")
        if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", concept):
            problems.append(f"{concept}: name is not PascalCase")
        if not entry.get("description"):
            problems.append(f"{concept}: empty description")
        standard = entry.get("standard")
        if standard is not None and not re.fullmatch(r"(gs1|schema):\w+", standard):
            problems.append(f"{concept}: standard {standard} is not gs1:xxx, schema:xxx or null")
        if standard and standard.startswith("gs1:") and standard not in gs1:
            problems.append(f"{concept}: {standard} is not a stable term in gs1_terms.csv")
        if entry.get("used_by_targets") != (concept in used):
            problems.append(f"{concept}: used_by_targets is {entry.get('used_by_targets')} but concept is {'used' if concept in used else 'unused'}")

    for problem in problems:
        print(problem)
    if problems:
        print(f"{len(problems)} problems")
        sys.exit(1)

    inputs = sum(len(names) for names in targets.values())
    print(f"ok: {len(tags)} targets, {inputs} inputs, {len(used)} concepts used, {len(concepts) - len(used)} unused")

if __name__ == "__main__":
    main()

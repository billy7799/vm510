"""Evaluate an active llama-server and persist candidates only in an isolated EMR."""
import argparse
import json
import os
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

KEYS = ("title", "prescription_status", "check_items")
STATUSES = ("issued", "not_issued", "unknown")
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": list(KEYS),
    "properties": {
        "title": {"type": ["string", "null"]},
        "prescription_status": {"type": "string", "enum": list(STATUSES)},
        "check_items": {"type": ["string", "null"]},
    },
}


def compare(actual, expected):
    def normalize(value):
        return " ".join(value.split()) if isinstance(value, str) else value
    return {key: normalize(actual.get(key)) == normalize(expected[key]) for key in KEYS}


def completion(opener, api, model, messages):
    payload = {
        "model": model, "temperature": 0, "seed": 42, "max_tokens": 256, "stream": False,
        "messages": messages, "response_format": {
            "type": "json_schema", "json_schema": {"name": "emr_fields", "schema": SCHEMA},
        },
    }
    req = Request(api + "/chat/completions", data=json.dumps(payload, ensure_ascii=False).encode(),
                  headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=150) as response:
        envelope = json.load(response)
    result = json.loads(envelope["choices"][0]["message"]["content"])
    if set(result) != set(KEYS) or result["prescription_status"] not in STATUSES or any(
        result[key] is not None and not isinstance(result[key], str) for key in ("title", "check_items")
    ):
        raise ValueError("Model result does not match schema")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--app", type=Path, default=Path.home()/".local/share/boxer-clinical/emr")
    parser.add_argument("--api", default="http://127.0.0.1:8080/v1")
    args = parser.parse_args()
    args.run = args.run.resolve()
    args.run.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.environ.update(EMR_DATA=str(args.run/"db"), EMR_DICTATION_SOURCE=str(args.run/"recordings"),
                      EMR_ARCHIVE_SOURCE=str(args.run/"archive"))
    sys.path.insert(0, str(args.app.resolve()))
    import server
    server.initialize()
    opener = build_opener(ProxyHandler({}))
    with opener.open(args.api + "/models", timeout=15) as response:
        model = json.load(response)["data"][0]["id"]
    totals = {name: dict.fromkeys(KEYS, 0) for name in ("model", "rules")}
    consistency = count = 0
    seconds = []
    with (args.run/"cases.jsonl").open("x", encoding="utf-8") as output:
        for line in args.data.read_text(encoding="utf-8").splitlines():
            demo = json.loads(line)
            ident = f"{demo['case_id']:02}-{demo['variant']}"
            raw = demo["messages"][1]["content"]
            file = server.DICTATION/ident/"transcript.txt"
            file.parent.mkdir(parents=True)
            file.write_text(raw, encoding="utf-8")
            os.utime(file, (1, 1))
            server.import_sources()
            reference = demo["expected"]
            rule_values = {
                "title": server.dictated_title(raw), "check_items": server.extract_check_items(raw),
                "prescription_status": server.extract_prescription(raw)["prescription_status"],
            }
            rules = compare(rule_values, reference)
            for key in KEYS:
                totals["rules"][key] += rules[key]
            start = time.monotonic()
            error = None
            try:
                estimate = completion(opener, args.api, model, demo["messages"][:2])
            except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                estimate = None
                error = str(exc)
            elapsed = time.monotonic() - start
            seconds.append(elapsed)
            count += 1
            matched = dict.fromkeys(KEYS, False)
            if estimate is not None:
                with server.connection() as con:
                    con.execute("BEGIN IMMEDIATE")
                    row = dict(con.execute("SELECT * FROM visits WHERE source_key=?", ("dictation/"+ident,)).fetchone())
                    committed = row | estimate | {"status": "draft"}
                    server.write_transcript_export(file, committed)
                    con.execute("""UPDATE visits SET title=:title,prescription_status=:prescription_status,
                        check_items=:check_items,status=:status WHERE id=:id""", committed)
                with server.connection() as con:
                    stored = dict(con.execute("SELECT title,prescription_status,check_items FROM visits WHERE id=?",
                                              (row["id"],)).fetchone())
                exported = json.loads(file.with_suffix(".json").read_text())["emr"]
                agrees = stored == estimate == {key: exported[key] for key in KEYS}
                consistency += agrees
                if agrees:
                    matched = compare(stored, reference)
                    for key in KEYS:
                        totals["model"][key] += matched[key]
            result = {
                "case": demo["case_id"], "variant": demo["variant"], "gold": reference,
                "prediction": estimate, "rule_values": rule_values, "scores": matched,
                "seconds": round(elapsed, 3), "error": error,
            }
            output.write(json.dumps(result, ensure_ascii=False)+"\n")
            output.flush()
            print(json.dumps(result, ensure_ascii=False), flush=True)
    summary = {"model": model, "examples": count, "correct_fields": totals, "db_json_agreement": consistency,
               "seconds": round(sum(seconds), 2)}
    (args.run/"summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()

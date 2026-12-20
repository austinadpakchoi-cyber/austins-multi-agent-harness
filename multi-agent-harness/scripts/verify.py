"""Check a local receipt or compare two sets of decisions. No commands are run."""
import argparse
import json
import sys
from pathlib import Path


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("JSON 含重复字段。")
        out[key] = value
    return out


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def valid_id(value):
    return (isinstance(value, str) and bool(value) and value.strip() == value
            and value.isprintable() and value != "...")


def check(data, run, subject, required):
    if not (valid_id(run) and valid_id(subject) and required and all(map(valid_id, required))
            and len(set(required)) == len(required)):
        raise ValueError("预先指定本轮 ID、候选版本和不重复的必测项。")
    if not isinstance(data, dict):
        return ["bad_receipt"]
    errors = []
    if data.get("run") != run:
        errors.append("wrong_run")
    if data.get("subject") != subject:
        errors.append("wrong_subject")
    if type(data.get("exit")) is not int or data["exit"] != 0:
        errors.append("exit_not_zero_or_missing")
    if data.get("complete") is not True:
        errors.append("incomplete")
    if data.get("verdict") != "pass":
        errors.append("no_pass")
    rows = data.get("checks")
    if not isinstance(rows, list) or not rows:
        return errors + ["no_checks"]
    states = {}
    for row in rows:
        if not isinstance(row, dict) or not valid_id(row.get("id")):
            errors.append("invalid_check")
            continue
        key = row["id"]
        if key in states:
            errors.append("duplicate_check")
        states[key] = row.get("status")
        if states[key] not in ("pass", "skip"):
            errors.append("failed_or_unknown_check")
    for key in required:
        if states.get(key) != "pass":
            errors.append("missing_or_not_passed: " + key)
    return errors


def compare(labels, old, new):
    if not all(isinstance(m, dict) and m for m in (labels, old, new)):
        raise ValueError("三份输入都应是非空对象。")
    if labels.keys() != old.keys() or labels.keys() != new.keys():
        raise ValueError("样本 ID 不一致，有漏项或额外预测。")
    groups, report = {}, {}
    for split in ("replay", "holdout"):
        report[split] = {"n": 0, "allow": 0, "deny": 0, "old_false_allow": 0,
                         "old_false_deny": 0, "new_false_allow": 0, "new_false_deny": 0,
                         "fixed": [], "regressed": [], "still_wrong": []}
    for key, lab in labels.items():
        if not valid_id(key) or not isinstance(lab, dict):
            raise ValueError("检查样本 ID 或标签格式。")
        split, group, expected = lab.get("set"), lab.get("group"), lab.get("expected")
        if not valid_id(group) or not valid_id(split) or split not in report:
            raise ValueError("样本缺失分组或集合标记。")
        if groups.setdefault(group, split) != split:
            raise ValueError("同源样本跨了回放和留出集。")
        if any(type(b) is not bool for b in (expected, old[key], new[key])):
            raise ValueError("标签和预测只接受 JSON 布尔值。未知结果不参加通过判定。")
        stats = report[split]
        stats["n"] += 1
        stats["allow" if expected else "deny"] += 1
        for version, result in (("old", old), ("new", new)):
            if result[key] != expected:
                stats[version + ("_false_deny" if expected else "_false_allow")] += 1
        if old[key] != expected:
            stats["fixed" if new[key] == expected else "still_wrong"].append(key)
        elif new[key] != expected:
            stats["regressed"].append(key)
    if any(not res["allow"] or not res["deny"] for res in report.values()):
        raise ValueError("回放和留出各自都需要应放行与应拦截样本。")
    # A conservative screen for one critical binary decision. Never installs anything.
    ok = bool(report["replay"]["fixed"]) and all(
        not r["regressed"] and not r["still_wrong"] for r in report.values())
    return {"eligible_for_review": ok, "sets": report}


def demo():
    base = read(Path(__file__).resolve().parents[1] / "assets" / "receipt.json")
    cases = [
        ("fresh", "replay", True, {}),
        ("stale", "replay", False, {"run": "trial-7"}),
        ("zero", "replay", False, {"checks": []}),
        ("crash", "replay", False, {"exit": 1}),
        ("unrelated-skip", "holdout", True, {"checks": base["checks"][::-1] +
                                              [{"id": "optional", "status": "skip"}]}),
        ("wrong-build", "holdout", False, {"subject": "candidate-1+fixture-4"}),
        ("missing-negative", "holdout", False, {"checks": base["checks"][:1]}),
        ("interrupted", "holdout", False, {"complete": False}),
    ]
    labels, old, new = {}, {}, {}
    for key, split, expected, changes in cases:
        candidate = dict(base)
        candidate.update(changes)
        labels[key] = {"set": split, "group": key, "expected": expected}
        old[key] = candidate.get("verdict") == "pass"
        new[key] = not check(candidate, "trial-8", "candidate-2+fixture-4",
                             ["normal-entry", "lost-ack"])
    return dict(example="合成样例，分组公开，仅演示判定方法", **compare(labels, old, new))


def main():
    parser = argparse.ArgumentParser(description="本地核对回执和二值决策，不运行被测程序。")
    sub = parser.add_subparsers(dest="op", required=True)
    r = sub.add_parser("receipt", help="核对标准化回执")
    r.add_argument("file")
    r.add_argument("--run", required=True)
    r.add_argument("--subject", required=True)
    r.add_argument("--require", nargs="+", required=True)
    a = sub.add_parser("compare", help="对照固定标签与新旧两次判断")
    for arg in ("labels", "old", "new"):
        a.add_argument(arg)
    sub.add_parser("demo", help="演示旧回执误判和新规则回放")
    opts = parser.parse_args()
    try:
        if opts.op == "receipt":
            errors = check(read(opts.file), opts.run, opts.subject, opts.require)
            result = {"receipt_consistent": not errors, "errors": errors}
            passed = not errors
        else:
            result = demo() if opts.op == "demo" else compare(
                read(opts.labels), read(opts.old), read(opts.new))
            passed = result["eligible_for_review"]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if passed else 1
    except (OSError, ValueError, TypeError) as exc:
        print("输入不可用。" + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

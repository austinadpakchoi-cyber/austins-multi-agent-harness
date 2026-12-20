"""Optional, local-only coordination for one project. Python 3.9+, standard library."""
import argparse
import json
import re
import sqlite3
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = "team-board-v2"
LEGACY = "team-board-v1"
DONE = {"closed", "cancelled"}


class Stop(ValueError):
    pass


def need(ok, reason):
    if not ok:
        raise Stop(reason)


def clean(s):
    s = s.strip()
    need(0 < len(s) <= 1200 and s != "..." and all(c.isprintable() for c in s),
         "请填一行真实内容，限 1200 字符。")
    return s


def name(s):
    s = clean(s)
    need(re.fullmatch(r"[\w][\w.-]{0,79}", s), "使用短 ID 或角色名，可含中英文、数字、点、横线、下划线。")
    return s


def scope(values):
    # Shared logical names, NOT paths that the script opens. Conservative across OSes.
    result = set()
    for s in values:
        p = unicodedata.normalize("NFC", clean(s).replace("\\", "/")).casefold().rstrip("/")
        parts = p.split("/")
        need(not re.search(r'[:*?"<>|]', p) and p != "@" and
             all(c and c == c.strip() and not c.endswith(".") for c in parts),
             "范围请用项目相对路径或 @资源/名称，不能含点段、绝对地址或通配符。")
        result.add(p)
    return sorted(result)


def intersects(a, b):
    return any((x + "/").startswith(y + "/") or (y + "/").startswith(x + "/")
               for x in a for y in b)


def expired(row, now):
    return row["state"] == "working" and now >= row["until"]


def project(db, visit=None, team=None):
    # Append snapshots under an immediate transaction. seq is also the reply target.
    lead, jobs, notes = None, {}, {}
    for seq, raw in db.execute("SELECT seq, body FROM events ORDER BY seq"):
        item = json.loads(raw)
        item["ref"] = seq
        if item["kind"] == "board":
            lead = item["by"]
        elif item["kind"] in ("task", "department", "member"):
            if item["kind"] == "task":
                jobs[item["id"]] = item
            elif team is not None:
                team[item["id"]] = item
            if visit:
                visit(item, lead)
        elif item["kind"] == "lesson":
            notes[item["id"]] = item
        else:
            raise Stop("存在未知记录，请检查工具版本。")
    need(lead, "黑板没有初始化。")
    return lead, jobs, notes


def recall(notes, scopes):
    return [n for n in notes.values() if n["state"] != "retired"
            and (not scopes or intersects(scopes, n["scope"]) or "@all" in n["scope"])]


def record(db, row, by, op, now):
    row = dict(row)
    prev = row.pop("ref", None)
    row.update(by=by, op=op, at=now, reply_to=prev)
    cur = db.execute("INSERT INTO events(body) VALUES(?)", (json.dumps(row, ensure_ascii=False),))
    row["ref"] = cur.lastrowid
    return row


def init(db, lead, now):
    lead = name(lead)
    db.execute("CREATE TABLE info (format TEXT NOT NULL)")
    db.execute("INSERT INTO info VALUES (?)", (SCHEMA,))
    db.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY, body TEXT NOT NULL)")
    return record(db, {"kind": "board"}, lead, "init", now)


def handler(job, lead):
    return {"working": job["owner"], "offered": job["to"],
            "reviewing": job["to"], "accepted": lead}[job["state"]]


def brief(jobs, notes, args, lead, now, team):
    asked = scope(args.scope)
    who = name(args.who) if args.who else None
    reports = {r["person"] for r in team.values() if r["parent"] == who}
    current = []
    related = set(asked)
    for job in jobs.values():
        if job["state"] in DONE:
            continue
        hit = intersects(job["scope"], asked)
        waiting = job.get("progress", {}).get("waiting")
        involved = (job["owner"], job["to"], waiting)
        if who and who != lead and who not in involved and reports.isdisjoint(involved) and not hit:
            continue
        if not who and asked and not hit:
            continue
        current.append(dict(job, expired=expired(job, now),
                            next_by=lead if expired(job, now) or "pending" in job
                            else waiting or handler(job, lead)))
        related.update(job["scope"] + job["tags"])
    return dict(lead=lead, team=list(team.values()), tasks=current, lessons=recall(notes, related))


def roster(team, lead, args, who, ident):
    if args.op == "join":
        row = team.get(ident)
        need(row and row["person"] == who, "只有指定角色能确认接手。")
        need(row["ref"] == args.ref and row["mode"] == "planned", "编号过时或已接手。")
        return dict(row, mode=args.mode, evidence=clean(args.evidence))
    if args.op == "department":
        need(who == lead, "只有总控可以设部门和指定统筹。")
        dept, person = ident, name(args.head)
        need(person != ident, "部门和统筹请用不同的代号。")
    else:
        dept, person = name(args.dept), ident
        parent = team.get(dept)
        need(parent and parent["kind"] == "department" and parent["person"] == who and
             parent["mode"] != "planned", "由已接手的本部门统筹设立成员岗位。")
    used = {lead, *team, *(r["person"] for r in team.values())}
    need(person not in used and ident not in used, "该部门或角色已经存在。")
    return dict(kind=args.op, id=ident, person=person, dept=dept, parent=who,
                goal=clean(args.goal), mode="planned")


def check_format(db):
    result = db.execute("SELECT format FROM info").fetchone()
    need(result in ((SCHEMA,), (LEGACY,)), "不是本工具支持的黑板。")
    return result[0]


def apply(db, args, now):
    op = args.op
    if op == "init":
        return init(db, args.lead, now)
    version = check_format(db)
    if op == "history":
        subject = name(args.id) if args.id else None
        return [dict(j, ref=i) for i, s in db.execute("SELECT seq,body FROM events ORDER BY seq")
                for j in [json.loads(s)] if not subject or j.get("id") == subject]
    team = {}
    lead, jobs, notes = project(db, team=team)
    if op == "brief":
        return dict(brief(jobs, notes, args, lead, now, team), format=version)
    if op == "upgrade":
        need(version == LEGACY and name(args.lead) == lead, "仅由原总控升级旧黑板。")
        db.execute("UPDATE info SET format=?", (SCHEMA,))
        return record(db, dict(kind="board"), lead, op, now)
    if op in ("department", "member", "join", "report", "ask", "answer"):
        need(version == SCHEMA, "旧板可继续使用原命令。启用新功能前请先按说明备份并升级。")
    who, ident = name(args.by), name(args.id)
    if op in ("department", "member", "lesson", "claim"):
        need(ident not in jobs and ident not in notes and ident not in team,
             "ID 已使用，查 history，不重复登记。")
    if op in ("department", "member", "join"):
        return record(db, roster(team, lead, args, who, ident), who, op, now)
    planned = {r["person"] for r in team.values() if r["mode"] == "planned"}
    need(who not in planned, "该角色还未确认接手。")
    if op == "takeover":
        need(name(args.owner) not in planned, "先确认接手再重派。")
    if op in ("lesson", "claim"):
        if op == "lesson":
            row = dict(kind="lesson", id=ident, state="candidate", scope=scope(args.scope),
                       trigger=clean(args.trigger), action=clean(args.action), source=clean(args.source))
            return record(db, row, who, op, now)
        writes, tags = scope(args.scope), scope(args.tags)
        need("@all" not in writes, "@all 只给通用教训，任务请写具体范围。")
        for item in jobs.values():
            if item["state"] not in DONE and intersects(writes, item["scope"]):
                raise Stop("范围占用 {} #{}，过期也需核实释放或接管。".format(item["id"], item["ref"]))
        for dep in args.after:
            need(jobs.get(name(dep), {}).get("state") == "closed", "前置任务未完成 " + dep)
        to = name(args.to)
        row = dict(kind="task", id=ident, state="working", owner=who, to=to,
                   goal=clean(args.goal), scope=writes, tags=tags, base=clean(args.base),
                   after=[name(d) for d in args.after], until=deadline(now, args.minutes))
        return dict(task=record(db, row, who, op, now), lessons=recall(notes, writes + tags))
    row = (notes if op in ("adopt", "retire") else jobs).get(ident)
    need(row, "找不到对应类型的记录。")
    need(row["ref"] == args.ref, "引用已过时，先查 history 再回复最新编号。")
    if op in ("adopt", "retire"):
        need(who == lead, "由协调人登记教训的采纳或停用。")
        if op == "adopt":
            need(row["state"] == "candidate", "只能采纳候选教训。")
            row.update(state="active", guard=clean(args.guard), evaluation=clean(args.evidence))
        else:
            need(row["state"] != "retired", "已经停用。")
            row.update(state="retired", reason=clean(args.reason))
    else:
        transition(row, op, who, lead, args, now)
    return record(db, row, who, op, now)


def deadline(now, minutes):
    need(1 <= minutes <= 43200, "请明确填写 1 到 43200 分钟的工作期限。")
    return (datetime.fromisoformat(now) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def transition(row, op, who, lead, args, now):
    state = row["state"]
    need(state not in DONE, "任务已结束，重新工作请用新 ID。")
    if op == "answer":
        need(who == lead and "pending" in row, "由协调人核实用户回复后登记当前问题。")
        row["answered"] = dict(question=row.pop("pending")["question"],
                               choice=clean(args.choice), evidence=clean(args.evidence), at=now)
        return
    need("pending" not in row or op == "renew", "这项工作在等用户决定，先核实回复，再用 answer 登记。")
    if op == "ask":
        need(who == lead, "由协调人汇总需用户决定的问题。")
        need(not expired(row, now), "工作期限已到，请先核实并接管。")
        first, other = clean(args.recommend), clean(args.other)
        need(first != other, "请说明两个选择的区别。")
        row["pending"] = dict(question=clean(args.question), recommend=first, other=other,
                              impact=clean(args.impact), at=now)
        return
    if op == "report":
        need(who == handler(row, lead), "由本阶段实际经手人更新进度。")
        need(not expired(row, now), "工作期限已到，请先核实并接管。")
        waiting = name(args.waiting) if args.waiting else None
        need(waiting != who, "等待对象不能是自己。")
        last = row.get("progress", {})
        since = last["since"] if waiting and waiting == last.get("waiting") else now
        row["progress"] = dict(note=clean(args.note), next=clean(args.next),
                               waiting=waiting, since=since, at=now)
        return
    if op != "renew":
        row.pop("progress", None)
    if op in ("cancel", "takeover", "close"):
        need(who == lead, "需要由协调人据实登记。")
        evidence = clean(args.evidence)
        if op == "cancel":
            row.update(state="cancelled", decision=clean(args.reason), closing=evidence)
        elif op == "close":
            need(state == "accepted", "缺少对本次候选的接收和验收。")
            row.update(state="closed", closing=evidence)
        else:
            # Old receipts stay in history. Keep the same scope & prerequisites.
            for k in ("candidate", "report", "next", "review", "return_reason"):
                row.pop(k, None)
            row.update(state="working", owner=name(args.owner), to=name(args.to),
                       base=clean(args.base), transfer=evidence, until=deadline(now, args.minutes))
        return
    if op in ("renew", "offer"):
        need(state == "working" and who == row["owner"], "只有当前工作中的负责人可以操作。")
        need(not expired(row, now), "工作期限已到，须由协调人核实后接管或续派。")
        if op == "renew":
            end = deadline(now, args.minutes)
            need(end > row["until"], "续期从当前时刻计算，必须延长原期限。")
            row.update(until=end)
        else:
            row.update(state="offered", candidate=clean(args.candidate),
                       report=clean(args.evidence), next=clean(args.next))
        return
    need(who == row["to"], "只能由指定接收人回复。")
    if op == "ack":
        need(state == "offered", "只能签收当前交付。")
        row.update(state="reviewing")
    elif op == "accept":
        need(state == "reviewing", "先签收，再提交复核证据。")
        row.update(state="accepted", review=clean(args.evidence))
    elif op == "changes":
        need(state == "reviewing", "先签收，再退回。")
        for k in ("candidate", "report", "next"):
            row.pop(k, None)
        row.update(state="working", return_reason=clean(args.reason), until=deadline(now, args.minutes))
    else:
        raise Stop("未知操作。")


def parser():
    p = argparse.ArgumentParser(description="单机小组黑板，只记录协作，不执行任务。")
    p.add_argument("--db", type=Path, help="同一项目共用的本机 SQLite 文件")
    subs = p.add_subparsers(dest="op", required=True)

    def action(op, desc, flags="", change=True):
        sc = subs.add_parser(op, help=desc)
        if change:
            sc.add_argument("id", help="任务或教训 ID")
            sc.add_argument("--by", required=True, help="当前操作者代号")
            if op not in ("claim", "lesson", "department", "member"):
                sc.add_argument("--ref", type=int, required=True, help="此项上一条回执号")
        for flag in flags.split():
            kw = {}
            if flag == "minutes":
                kw["type"] = int
            if flag == "scope":
                kw["nargs"] = "+"
            sc.add_argument("--" + flag, required=True, **kw)
        return sc

    action("demo", "只用内存演练协作和经验复用", change=False)
    action("init", "创建一份新黑板", "lead", False)
    action("upgrade", "已备份并统一工具版本后，由原总控将旧板标为新版", "lead", False)
    action("department", "总控设立部门并指定一位统筹", "head goal")
    action("member", "部门统筹设立成员岗位", "dept goal")
    j = action("join", "按实际接手情况登记，部门统筹使用部门 ID", "evidence")
    j.add_argument("--mode", choices=["agent", "shared"], required=True,
                   help="独立执行窗口用 agent，同窗口兼任用 shared")
    b = action("brief", "看现有分工与相关教训", change=False)
    b.add_argument("--for", dest="who")
    b.add_argument("--scope", nargs="+", default=[])
    h = action("history", "回看全部或指定记录", change=False)
    h.add_argument("id", nargs="?")
    c = action("claim", "认领互斥写入范围", "goal base to scope minutes")
    c.add_argument("--after", nargs="+", default=[])
    c.add_argument("--tags", nargs="+", default=[])
    r = action("report", "经手人更新情况和下一步，省略 --waiting 表示不再等待", "note next")
    r.add_argument("--waiting", help="需协作的同伴代号，需用户决定请由协调人用 ask")
    action("ask", "协调人登记需用户决定的问题，暂停本单", "question recommend other impact")
    action("answer", "协调人核对真实回复，登记选择和依据", "choice evidence")
    action("renew", "工作到期前续期", "minutes")
    action("offer", "冻结候选，发给指定接收人", "candidate evidence next")
    action("ack", "确认收到，开始审阅")
    action("changes", "退回，开启新工作期限", "reason minutes")
    action("accept", "登记该候选的复核结果", "evidence")
    action("close", "协调人登记合并态验收并释放范围", "evidence")
    action("takeover", "已核实旧写者停手及裁定后，重派同范围", "owner to base evidence minutes")
    action("cancel", "核实停手并取消，记录未完事项", "reason evidence")
    action("lesson", "登记候选教训", "scope trigger action source")
    action("adopt", "登记已审定并实际接入的检查", "guard evidence")
    action("retire", "登记教训停用和替代原因", "reason")
    return p


def run(db, args):
    try:
        db.execute("BEGIN" if args.op in ("brief", "history") else "BEGIN IMMEDIATE")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        result = apply(db, args, now)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def local(args):
    need(args.db, "请在子命令前给出 --db 本机路径。")
    path = args.db
    if args.op == "init":
        name(args.lead)
        with path.open("xb"):
            pass
    mode = "ro" if args.op in ("brief", "history") else "rw"
    db = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=" + mode, uri=True, timeout=5)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        return run(db, args)
    finally:
        db.close()


def demo(p):
    db = sqlite3.connect(":memory:")
    traces = []

    def do(line, reject=False):
        try:
            r = run(db, p.parse_args(line.split()))
        except Stop as exc:
            if not reject:
                raise
            traces.append("拦下 " + str(exc))
            return
        need(not reject, "演练没有拦下预设反例。")
        item = r.get("task", r)
        traces.append("#{} {} {}".format(item["ref"], item.get("id", "board"), item.get("state", "init")))
        return r

    try:
        do("init --lead I")
        do("claim T1 --by A --to Q --base v1 --scope src/print @queue/test --minutes 10 --goal 断网不重复打印")
        do("claim T2 --by B --to Q --base v1 --scope src/print/ui --minutes 10 --goal 更新界面", True)
        do("offer T1 --by A --ref 2 --candidate c1 --evidence run1 --next 核对打印次数")
        do("ack T1 --by B --ref 3", True)
        do("ack T1 --by Q --ref 3")
        do("close T1 --by I --ref 4 --evidence 仅收到", True)
        do("changes T1 --by Q --ref 4 --reason 重连后出现两单 --minutes 10")
        do("offer T1 --by A --ref 5 --candidate c2 --evidence run2 --next 校验重连")
        do("ack T1 --by Q --ref 3", True)
        do("ack T1 --by Q --ref 6")
        do("accept T1 --by Q --ref 7 --evidence c2重连后只有一单")
        do("close T1 --by I --ref 8 --evidence v2正常入口仅出一单")
        do("lesson L1 --by Q --scope @queue/test --trigger 回执丢失 --action 先按原单号查状态 --source T1#5")
        do("adopt L1 --by I --ref 10 --guard retry-test --evidence 模拟的正反对照和留出结果")
        new = do("claim T3 --by C --to Q --base v2 --scope @queue/test --minutes 10 --goal 离线后补打")
        need([r["id"] for r in new["lessons"]] == ["L1"], "教训没有被下一项任务召回。")
        return dict(mode="合成演练，未连接打印机或外部服务", events=traces,
                    recalled=new["lessons"][0]["action"])
    finally:
        db.close()


def main():
    p = parser()
    args = p.parse_args()
    try:
        result = demo(p) if args.op == "demo" else local(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
        print("未完成，先核实 brief/history。" + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

# 可选工具与命令

仅需 Python 3.9+ 标准库。下文假设当前目录是解压后的技能目录，`python` 指该解释器，其他位置可用脚本的完整路径。终端编码有问题时用 `python -X utf8 -B`。两份脚本都不联网、不执行记录中的内容、不改宿主配置。没有 Python 或项目已有协调工具时，使用[卡片](../assets/cards.md)把相同信息记到现有入口。

## 先试一次

```sh
python -B scripts/board.py demo
python -B scripts/verify.py demo
```

第一条在内存中演练认领、冲突、错误收件人、退回重做、旧回执失效、复核、结案和下次召回。第二条对比旧判定器与新判定器。两个 demo 均为合成输入，运行不需要账号、设备或项目数据。

## A · 多个窗口共用一块板

适用于**同机、可信参与者、单项目、短周期**。前提是此项目没有现成权威板，或明确指定这块板作试验。所有窗口指向同一本地 SQLite 路径，各个 worktree 不要各建一份。放在技能目录和提交目录之外。不要把数据库放到同步盘、网络共享，或随技能发给别人。

下面是从一块空板开始的可运行示例。将每条里的 `team.db` 换成同一条绝对路径，父目录须已存在。不同项目换文件。已有数据库跳过 `init`，编号由返回的 `ref` 决定。模拟身份和结果仅供演练。

```sh
python -B scripts/board.py --db team.db init --lead I
python -B scripts/board.py --db team.db brief --for A --scope src/order "@risk/retry"
python -B scripts/board.py --db team.db claim T1 --by A --to Q --base v7 --goal "断网重连不重复下单" --scope src/order "@queue/test" --tags "@risk/retry" --minutes 45
python -B scripts/board.py --db team.db offer T1 --by A --ref 2 --candidate ui2 --evidence "R8 首发成功后丢回执" --next "从重连入口核对模拟下单次数"
python -B scripts/board.py --db team.db brief --for Q
python -B scripts/board.py --db team.db ack T1 --by Q --ref 3
python -B scripts/board.py --db team.db accept T1 --by Q --ref 4 --evidence "R9 重连一单，未送达反例可恢复"
python -B scripts/board.py --db team.db close T1 --by I --ref 5 --evidence "组合 v8，R10 正常与丢回执两路均一单"
python -B scripts/board.py --db team.db history T1
```

窗口只用自己的身份，并先完成记录所代表的动作。`offer` 后冻结候选并让接收人查看黑板，脚本本身不发消息。`ack` 只记收到。`accept` 记录复核，仍持有范围。`close` 登记组合验收并释放。单人可以用同一个角色，实际结果须标明自检。

### 范围和状态

- `--scope` 使用相对路径或团队约定的资源名，例如 `src/report`、`"@port/4100"`、`"@device/bench-a"`。父子范围重叠会被拒绝，`src/a` 与 `src/ab` 可以并行。统一大小写、Unicode 和斜杠，不接受通配符、绝对地址和点段。先人工识别软链接、别名、共用服务和间接生成物，统一命名。`--tags` 只参加教训匹配，不占资源。
- `claim` 可加 `--after T1 T2`，要求前置任务均已结案。拆不开的环形依赖先由协调人重新拆分。进度通过 `brief` 读取，`brief --for Q` 会显示与该人相关的在途任务。协调人直接用 `brief` 查看全局。`history` 可加任务或教训 ID。脚本的非零退出表示本次命令未完成，接手前查实实际回执。
- 时间以本机 UTC 计，`--minutes` 是从现在起算的有效工作分钟数。`renew` 须在工作到期前延长。`working` 到期后不能交付，仍占用范围。交付冻结后由接收人处理，签收和验收不依赖旧工作期限，卡住的交接由协调者处理。
- 每次更新都用**本项**最新 `ref`，不使用整块板最大的编号。命令失败、中断或结果不明先查 `history ID`。一项工作需要更换范围或前置条件时，先确认旧任务停写、记录状态并取消，再开新 ID。已结案的任务保持原记录，后续修复用关联新单。

| 现场 | 操作与必填项 | 后续 |
|---|---|---|
| 工作期限不足 | `renew T1 --by A --ref N --minutes 60` | 返回新编号 |
| 签收后发现反例 | `changes T1 --by Q --ref N --reason "丢回执后出现两单" --minutes 30` | 回到原写者，下一次重新提交与签收 |
| 已确定停写并获准重派 | `takeover T1 --by I --ref N --owner B --to Q --base v8 --minutes 60 --evidence "停写和裁定记录位置"` | 同一范围，原候选与复核留在历史，失去当前效力 |
| 取消 | `cancel T1 --by I --ref N --reason "方案已撤销" --evidence "停写及残留处理记录"` | 释放范围，不能满足下游的完成依赖 |

表内操作均接在 `python -B scripts/board.py --db team.db` 后。N 换成实际编号。实际职责来自项目，`--by` 是自报身份。脚本用 SQLite 事务串行检查和写入，防止遵守协议的窗口重复认领。它不能鉴别身份、阻止进程实际写文件、证明旧写者已停、校验提交内容或批准上线。不适用于不互信参与者或跨主机锁。

### 让下一单收到教训

接续上面的演练，假定 R11 已在模拟环境完成对照并接入。真实使用中不得用示例代替回执。

```sh
python -B scripts/board.py --db team.db lesson L1 --by Q --scope "@risk/retry" src/order --source "T1 R8" --trigger "提交后未收到响应" --action "先用原单号查状态，未知不重发"
python -B scripts/board.py --db team.db adopt L1 --by I --ref 7 --guard "重连入口的重复提交检查" --evidence "R11 回放与独立合法样本通过"
python -B scripts/board.py --db team.db brief --scope "@risk/retry"
python -B scripts/board.py --db team.db claim T2 --by B --to Q --base v8 --goal "重连提示" --scope src/ui --tags "@risk/retry" --after T1 --minutes 30
```

`brief` 返回相关教训。`claim` 成功时同时返回命中的 `lessons`，检查完再动手。匹配按路径父子关系或约定标签运行，无语义搜索。未指定范围和任务时可查看全部未停用教训。`"@all"` 只给极少数通用教训。未采纳的 `candidate` 仅是线索，已采纳的 `active` 仍需核对适用版本。`retire L1 --by I --ref 8 --reason "改用 L2"` 会停止召回，历史仍可查。角色、编号和结果不要照搬到真实项目。

## B · 核对验收回执

```sh
python -B scripts/verify.py receipt assets/receipt.json --run trial-8 --subject candidate-2+fixture-4 --require normal-entry lost-ack
```

示例输入见 [receipt.json](../assets/receipt.json)。替换成对应运行的真实结构化结果。启动方先独立设定 `--run`、`--subject` 和 `--require`。每次运行用新编号，版本标识覆盖候选、关键配置和夹具。由执行器记录真实退出值、结束情况、用例 ID 与结果。**不能从待检文件反过来生成预期值**。执行器没有这些信号时保留原始证据，标明未能核实。

- 要求 `exit` 是整数 0、`complete` 为真、`verdict` 是 `pass`，且非空的 `checks` 中每个必测 ID 恰好通过一次。非必测项可以 `skip`。任何失败、未知状态、重复项或错版都会阻断。
- 退出 0 表示结构与预先要求一致，1 表示不符合，2 表示输入或命令错误。反例演练只需把上面命令的 `--run` 改成 `trial-9`，应返回 1 和 `wrong_run`。脚本不保证记录真实，也不检查是否真的使用了产品入口。

## C · 对照两种 harness 判断

仅用于事先约定的二值决策，例如“这份回执可否进入下一步”。分别保存三份 UTF-8 JSON。下面展示最小格式，每行内容分别写入对应文件。真实评测请让维护样本的人保留答案，先盲跑旧版和候选，收齐结果后再做比较。

**labels.json**

```json
{
  "a": {"set":"replay","group":"normal","expected":true},
  "b": {"set":"replay","group":"stale","expected":false},
  "c": {"set":"holdout","group":"optional-skip","expected":true},
  "d": {"set":"holdout","group":"interrupted","expected":false}
}
```

**old.json**

```json
{"a":true,"b":true,"c":true,"d":false}
```

**new.json**

```json
{"a":true,"b":false,"c":true,"d":false}
```

```sh
python -B scripts/verify.py compare labels.json old.json new.json
```

`true` 表示放行，`false` 表示拒绝。未知、异常、缺样本均单列，禁止当作正确拒绝。三个文件的 ID 集合必须一致，同一来源组不能跨集合，两组均需正例与反例。样本之间是否真的独立仍要人工核对。

输出按集合分列新旧误放、误拦、修正、退化、仍错误。这里给关键二值判断采用保守筛选，至少修复一个已知回放错误，且两组都没有新增或遗留错误时 `eligible_for_review` 为真并退出 0，否则退出 1，输入无效退出 2。它只支持送审决定。耗时、成本、样本是否足够、是否接入真实流程仍由项目检查。主观审美、连续指标和随机模型质量需另外设计对照，不能强行二值化。

# 总控、部门与协作看台

让人只看进展、结果和关键取舍。总控负责把工作送到下一位执行者，确认是否接手，主动追踪阻塞并完成整体验收。不要要求用户逐个窗口传话或代跑以下命令。

## 从项目现场开始

1. 查本项目权威板、正在做的任务、当前总控、已授权的工具与并发限制。换窗先问板，保留已有负责人，不重开还在运行的工作。
2. 已有项目看台就复用。已有别的任务系统时直接读取它，按下方格式给出文字简报或使用它自己的只读视图。内置页面只读本技能的 SQLite 黑板，不会扫描会话或自动连接其他系统。没有 Python、无法启动本机服务或用户只要求静态分析时，给文字简报，不能用演示页冒充当前进度。
3. 需要多人配合且没有权威板时，选一个本机私有、项目独用的目录，放在版本库、共享盘、云盘及技能目录以外。所有窗口使用同一绝对路径。总控只初始化一次，先核对已有文件和在途服务。只为看样式直接打开 [dashboard.html](../assets/dashboard.html)，不建库。
4. 用户决策优先。日常执行、可逆选择、部门间协调和复核由团队处理。遇到真实授权、重大取舍、付款、公开发布等边界，先查已有裁定，缺少依据才问用户。用户沉默时只停相关动作。

## 怎么带队

- 总控按交付物设置最少的必要部门，一部门一统筹。统筹在获准范围内定义岗位、划分写入范围、指明收件人并核对交付。小项目可完全略过部门，直接认领。
- 能力和授权都允许时，用宿主真实的派工与消息工具把任务交给对应窗口，传递目标、黑板位置、任务编号、写入边界、依赖和验收条件。总控维护全局资源上限。下级不能派人时由总控代派或由已有窗口顺序兼任。禁止自行扩展权限、付费或循环创建下级。
- 角色只登记一次。`department` 和 `member` 只表示设岗，收到真实接班回执才登记 `join`。独立执行窗口用 `--mode agent`，同一个窗口顺序承担多个岗位用 `--mode shared` 并标明自检。不要把角色数报成实际开了多少模型。`--by` 是协作代号，不提供身份认证。
- 关键交接直接通知目标，不等用户转达。`offer` 只代表提交，`ack` 才是接收，`accept` 才是复核通过，`close` 仅由总控在组合验收后登记。看台从黑板提取交接，不能代替真正发送消息或检查执行结果。

## 接入示例

下面的命令从技能目录执行。`team.db` 代表前面选定的同一个绝对路径，先替换再用。选 Python 3.9+，按系统使用 `python` 或 `python3`。示例是一次**虚构的单窗口兼任演练**，不构成用户指令。真实场景以命令实际返回的本项 `ref` 为准，不能照抄数字、选择或结果。

第一次由总控建板，接手时跳过 `init`，先读 `brief`。已有板核对 `format` 及 `lead`。

```sh
python -I -B -X utf8 scripts/board.py --db team.db init --lead 总控
python -I -B -X utf8 scripts/board.py --db team.db brief
```

总控用宿主可管理的项目终端运行下列命令，已有可用链接就复用。保持该进程运行，读取首行的本机地址，检查相对地址 `state.json` 与 `brief` 的总控及任务一致后，把页面链接交给用户。可在有图形界面时加 `--open` 打开浏览器。链接仅供本机，勿转发或写入公开仓库。

```sh
python -I -B -X utf8 scripts/dashboard.py --db team.db --title "周末市集报名页"
```

在另一个终端演练总控设部门、统筹接手、统筹设岗、成员接手和领任务。这里各角色为同窗兼任。`join` 的第一个参数用建岗时的 ID，统筹用部门名，成员用成员名。

```sh
python -I -B -X utf8 scripts/board.py --db team.db department 体验部 --by 总控 --head 设计 --goal "报名页易懂易用"
python -I -B -X utf8 scripts/board.py --db team.db join 体验部 --by 设计 --ref 2 --mode shared --evidence "演练，当前窗口兼任设计"
python -I -B -X utf8 scripts/board.py --db team.db member 文案 --by 设计 --dept 体验部 --goal "写明报名成功后的下一步"
python -I -B -X utf8 scripts/board.py --db team.db join 文案 --by 文案 --ref 4 --mode shared --evidence "演练，当前窗口兼任文案"
python -I -B -X utf8 scripts/board.py --db team.db claim T1 --by 文案 --to 设计 --goal "撰写报名成功提示" --scope copy/success --base v1 --minutes 45
```

只在进展、阻塞、决定和交接变化时更新。`report` 由当前经手人写入。`--waiting` 指向能解除阻塞的同伴并让对方在 `brief --for` 看到此事，另行通知本人。去掉该参数再次报告即解除内部等待。交接会切换经手人，统筹可看直属成员的任务。

```sh
python -I -B -X utf8 scripts/board.py --db team.db report T1 --by 文案 --ref 6 --note "缺少按钮字数限制" --waiting 设计 --next "设计确认字数，文案完成提示"
python -I -B -X utf8 scripts/board.py --db team.db brief --for 设计
python -I -B -X utf8 scripts/board.py --db team.db report T1 --by 文案 --ref 7 --note "已确认字数" --next "写清通知方式"
```

只由总控将真正需要用户决定的问题写入 `ask`，并**在对话中提问**，明确建议、备选及影响。页面只复制回复，不提交。必须核对用户实际答复后才能 `answer`，也可以记录用户提出的第三种选择。下列答复只是模拟输入。等待时只有有效续期与答复可修改本单，其他任务继续。若等待期间工作期限已过，收到回复后仍须核实原写者停手和接管授权。

```sh
python -I -B -X utf8 scripts/board.py --db team.db ask T1 --by 总控 --ref 8 --question "报名后如何通知？" --recommend "只发邮件，少收资料" --other "同时提供可选短信" --impact "短信需要手机号并增加费用"
python -I -B -X utf8 scripts/board.py --db team.db answer T1 --by 总控 --ref 9 --choice "只发邮件" --evidence "离线演练的模拟选择，不含发送授权"
python -I -B -X utf8 scripts/board.py --db team.db offer T1 --by 文案 --ref 10 --candidate copy2 --evidence "模拟文案明确写出请查收邮件" --next "核对提示与表单是否一致"
python -I -B -X utf8 scripts/board.py --db team.db ack T1 --by 设计 --ref 11
python -I -B -X utf8 scripts/board.py --db team.db accept T1 --by 设计 --ref 12 --evidence "演练自检，提示未要求手机号"
python -I -B -X utf8 scripts/board.py --db team.db close T1 --by 总控 --ref 13 --evidence "演练自检，组合文案一致，未发邮件"
```

## 看台与收尾

- 实时页只绑定 `127.0.0.1`，默认选空闲端口，每 3 秒读一次。动画只重现已有双方的记录，回放不改变当前任务。交接记录展示最近 60 条任务和岗位事件，完整原件用 `history`。数据来自参与者登记，不证明真实上线、在线或收到通知。
- 只写适合在屏幕展示的短句。页面会展示岗位、任务、进展、退回原因、决定和下一步。不得写令牌、个人资料、客户内容或原始日志。读取失败时按旧记录看待，先查真实进程和 `brief`。服务重启会生成新地址。
- 向用户报告时说清「已做完且怎么验的 / 谁在跟进什么 / 需要你选什么」。无待决定事项就直接给结果。结束时停止本轮已用完的看台进程（前台可按 Ctrl+C），保留权威黑板供接班，无需安装常驻服务。关闭网页不会终止进程。
- 旧 `team-board-v1` 可直接查看，也能继续使用原命令。需要部门、进度或决定功能时，先确认各窗口都已更新并停止写入，在授权范围内用 SQLite 备份功能保留可恢复副本。由原总控运行 `python -I -B -X utf8 scripts/board.py --db team.db upgrade --lead 总控`，代号换成原总控。该命令更新格式至 `team-board-v2` 并追加升级记录，不重建已有任务。旧版工具无法处理新版黑板，不要混用。
- 更多命令与失败恢复见[工具说明](tools.md)。

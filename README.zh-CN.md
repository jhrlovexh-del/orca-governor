[English](README.md)

# orca-governor

Orca 是运行你这些智能体的办公室和日历。**orca-governor** 是一份简单清单，免得它们白白叫醒别人、凭空猜事实，或者互相盖掉对方的修改。

Orca 已经选好文件夹、日程、消息，以及结果存在哪里。这个项目回答这份清单要管的四个问题：

1. **别把每个智能体都叫醒**（`budgeted-router`）。只叫真正需要的那几个，定一个清楚的上限，并写下其余的为什么被跳过。
2. **引用之前先核对事实**（`evidence-gate`）。给每条来源标上 `VERIFIED`、`UNVERIFIED`、`STALE` 或 `REJECTED`。短摘要不是全文，分数也不能把猜测放行。
3. **先审查，再保存**（`assurance-arbiter` 和 `proposal_gate`）。提出修改和真正保存是两件事。独立检查会给出 `PASS`、`WARNING` 或 `BLOCK`。`BLOCK` 一定拦住保存。版本核对（`base_state_version`）防止两个智能体互相覆盖。
4. **只总结已经通过的内容**（`brief-synth`）。回顾只用这次保存里核准过的事实。不许临到头再编，也不许悄悄改计划。

0.1 版是一个 Python 3.10+ 库。它只用 Python 标准库。它不启动智能体、不读时钟、不锁文件，也不发消息。这些事由你（或 Orca 这样的宿主）来做，再把事实交给这个库。

## 用上 orca-governor 之后有什么不同（改前 / 改后）

Orca 仍然负责选文件夹、排日程、传消息。清单改变的是一次普通运行：不然这些智能体会把所有人都叫醒、把猜测当成事实来引用，或者互相盖掉对方的保存。

| 问题 | 没有 `orca-governor`（只有 Orca / 只靠提示词） | 有 `orca-governor` |
| --- | --- | --- |
| **谁会被叫到** | 每个智能体都可能被叫醒，工作可以没有上限地摊开。 | 只跑最少需要的角色，人数和花费分别受 `max_fan_out` 和 `max_cost` 限制。每个被跳过的角色都写下理由。 |
| **什么才算事实** | 猜测、过期的页面，或只读了摘要，都可能混进结果。 | 每条来源在被人引用之前，都会标成 `VERIFIED`、`UNVERIFIED`、`STALE` 或 `REJECTED`。 |
| **改动怎么保存** | 同时动手的几个人可能互相覆盖，审查的人反对了也照样发布。 | 独立检查返回 `PASS`、`WARNING` 或 `BLOCK`。`BLOCK` 一定拦住保存。核对过版本之后只保存一次，并留下一份不能再改的回执。 |
| **最后的回顾里写什么** | 摘要可能悄悄多写几步，或混进没核对过的说法。 | 简报只复述已保存版本里标成 `VERIFIED` 的事实，并且有严格的字数上限。保存被拒绝时，简报保持 `NOT_RUN`。 |

两份自带样例都从版本 4 开始。差别很好对照：

- 没有这份清单时，过期的「40 units」通知和只读了摘要的材料，仍可能被写进版本 5，并抄进回顾。
- 有了 `orca-governor`，`blocked_case` 会拒绝「把每个角色都联系上」的请求。实现者因为叫人已经到顶被跳过，规划者因为这件事用不上被跳过，各自都写下了理由。
- 摘要是 `UNVERIFIED`，旧通知是 `STALE`，对不上的哈希是 `REJECTED`。assurance 返回 `BLOCK`，所以保存被拒绝。
- `blocked_case` 停在版本 4，事实保持为空，简报保持 `NOT_RUN`。
- `passed_case` 只跑 source-analyst 和 assurance。那份原始记录是 `VERIFIED`，assurance 返回 `PASS`，版本核对也对上了 4。
- 保存一次，留下回执，文档进到版本 5。回顾里唯一的说法是「The published quota-example limit is 12 units.」（已发布的配额示例上限是 12 个单位。）

## 清单按这个顺序走

```text
budgeted-router -> evidence-gate -> assurance-arbiter -> proposal_gate -> brief-synth
```

1. **budgeted-router**（`router`）挑出最小够用的一组角色。默认 `max_fan_out` 是 3，`max_cost` 是 3。每个被跳过的角色都有理由。要求联系每一个角色会被拒绝（`broadcast_refused`）。`selection_mode` 保持 `minimum_set`。
2. **evidence-gate**（`triage`）给每条来源标上 `VERIFIED`、`UNVERIFIED`、`STALE` 或 `REJECTED`。摘要不是全文。分数会记下来备查，但不能压过硬性规则。
3. **assurance-arbiter**（`arbiter`）返回 `PASS`、`WARNING` 或 `BLOCK`。一个角色的 `PASS` 不能抵消另一个角色的 `BLOCK`。
4. **proposal_gate** 是唯一会保存的一步。`base_state_version` 和当前版本一致、改动是新的、审查也允许，才会保存。版本加一，并存下一份回执。同一份提议再送一次，拿回的还是那份回执。`BLOCK` 一定拒绝保存。`WARNING` 只有在调用的人确认了这个警告，并且保存策略允许带警告保存时，才能保存。没有第五份技能说明：保存规则写在 arbiter 的技能说明里，真正保存由这个模块来做。
5. **brief-synth**（`brief`）根据同一版本里已保存的事实写一份短回顾，只用 `VERIFIED` 的说法，并且有字数上限。太长就整段拒绝。保存被拒绝时，简报保持 `NOT_RUN`。

智能体读的说明在 `skills/`。执行这些规则的代码在 `src/orca_governor/`。完整规则在 `docs/architecture.md`。

## 试一试

在仓库根目录：

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
python examples/run_demo.py
$env:PYTHONPATH = "src"
python -m orca_governor demo
```

测试模块会自己把 `src` 加进 `sys.path`，所以跑 unittest 不用先安装。`examples/run_demo.py` 也一样。`python -m orca_governor` 需要 `PYTHONPATH=src`，或者在有 setuptools 时做可编辑安装（`pip install -e .`）。

其余命令同样要带 `PYTHONPATH=src`：

```powershell
python -m orca_governor route examples/fixtures/passed_case.json
python -m orca_governor triage examples/fixtures/blocked_case.json
python -m orca_governor gate examples/fixtures/passed_case.json
python -m orca_governor pipeline examples/fixtures/blocked_case.json
```

演示会打印一个被拦住的例子和一个通过的例子。被拦住的例子保持状态版本 4。通过的例子保存为版本 5，并打印一份短回顾，里面唯一的说法是那句已核对的配额示例。

## 目录

```text
docs/architecture.md
skills/budgeted-router/SKILL.md
skills/evidence-gate/SKILL.md
skills/assurance-arbiter/SKILL.md
skills/brief-synth/SKILL.md
src/orca_governor/
examples/run_demo.py
examples/fixtures/
tests/
```

## 会保存什么

一份受管文档有 `schema_version` 1、整数 `state_version`、一个 `facts` 对象，以及一份回执列表。检查来源时，调用方传入 `as_of`。这个库不读时钟、不加锁，也不发消息。

## 许可证

MIT。见 `LICENSE`。

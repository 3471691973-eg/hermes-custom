---
name: gonggabei
description: "Gonggabei project: status, decisions, next steps."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [project, archive, gonggabei]
    related_skills: [private-assistant-ops]
---

# gonggabei 项目档案

跨会话状态卡。本文件只放摘要与规则，细节在 `references/state.md`。
禁止凭印象补写状态：没有记录就写「无记录」。

## 摘要（2026-10-26）

- 方向：贡嘎杯报名系统（文档中名为 gongga）—— 报名 / 身份校验 / 后台 / 统计 / 登录安全
- 历史技术栈：Django + DRF + PostgreSQL；Python 3.9~3.11 见于不同环境
- 已定规则：证件号只校后六位、不据此判重；登录安全五项规则（上线状态待核实）
- 当前状态（[2026-11-15] 实测）：线上宝塔 `/www/wwwroot/ggb_soccer_b`（:8003）已跑；后端 push 即自动部署已上线；前端 dist 仍未接入

## When to Use

- 用户提到 gonggabei 相关的任务、进展、问题
- 用户问「这个项目到哪一步了」「下一步做什么」
- 要判断是否接续之前未完成的工作

Don't use for: 其他项目，或与该项目无关的通用编程问题。

## 四态标记（强制）

- [已实施] 有可指认的产出：文件路径、commit、线上地址
- [待验证] 做过但没验证，或信息只来自计划/讨论
- [计划实施] 讨论过、未动手
- [已阻塞] 写明阻塞原因与解除条件

## 读取顺序

1. `read_file` 本技能的 `references/state.md`（当前状态）；决策看 `references/decisions.md`，历史看 `references/archive/<YYYY-MM>.md`。
2. 只依据其中记录回答；缺项直接说缺，不要推测。
3. 需要历史细节时用 `session_search` 搜项目关键词（零模型调用）。

**完成判据**：回答里每个状态都带四态标记，且能指到 state.md 的具体行。

## 写入规则

- 每有实质推进，更新 `references/state.md`：改状态、写「最后确认」日期、附证据路径或 commit。
- 计划不写成已完成；不确定标 [待验证]。
- 项目细节留在 state.md，不要搬进 MEMORY.md（主记忆只放一行指针）。

## Pitfalls

- 把「上次讨论要做的方案」误记成已实施。
- 没有原始记录时编造技术栈或目录结构。
- 同时更新多个项目时互相串内容。

## Verification

- `skill_view` 能读出本技能，`references/state.md` 存在且含「最后确认」日期。
- 状态项全部带四态标记。

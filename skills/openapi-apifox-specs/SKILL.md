---
name: openapi-apifox-specs
description: "Use when authoring API docs for Apifox import."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [api, openapi, apifox, documentation, backend]
    related_skills: [dev-god, private-assistant-ops]
---

# 接口文档交付（OpenAPI JSON + 同源 MD）

用户要「接口文档模板 / 导入 Apifox 测试用文档」时的标准做法：产出一对文件——
`*.openapi.json`（OpenAPI 3.0.3，Apifox 直接导入就能点发送）和 `*.spec.md`（人读，**由 json 脚本生成**，不是手写第二版）。

## 何时用

- 要接口文档、接口模板、Apifox / Postman / Swagger 导入文件
- 要把已有 json 转成可读 md，或反过来核对 md 与 json 是否一致
- 要统一响应结构（code/data）、路由规范、分组规范

## 流程（按序执行，别跳）

1. **定规范再写结构**：统一响应外壳、code 码表、路由规则、Content-Type 对照，先落成 md 的规范章节（见 `references/openapi-apifox-conventions.md`）。
2. **用 Python 脚本构建 json**（`templates/gen_openapi.py` 起手），不要手写 json：结构靠 dict 拼装才不会出现悬空 `$ref`、漏 example。
3. **每个 operation 都要有可直接发送的 request example 和成功/失败 response example**，示例值互相自洽（同一 id、同一 token 语义、同一 user）。
4. **跑自检脚本**：`scripts/validate_openapi_examples.py <spec.json>` —— 校验 $ref 可解析、tag 匹配、example 与 schema 一致、code 与 HTTP 状态语义一致。
5. **由 json 生成 md**（`templates/gen_spec_md.py`），逐字同源；再跑一遍锚点/链接校验。
6. **成对交付**：json + md 一起发（`MEDIA:`），摘要 5 行内（改动/内容/验证/风险/下一步），并给出重生成命令，说明 md 是生成物、改接口要改脚本。

## 硬性规则（每条都是踩过的坑）

- **每个 operation 有且仅有一个 tag，且该 tag 必须在顶层 `tags` 里声明**。没有声明时 Apifox 会把接口丢进「默认分组」，分组等于白做。
- **响应 schema 用 `allOf: [$ref ApiResponse, {properties: {data: {$ref 具体模型}}}]`**。只写 `$ref ApiResponse` 时 `data` 是泛型 object，导入后无法断言字段，前端看不出结构。
- **创建类接口 HTTP 201 + `code: 0` 是正确写法**。自检规则只在非 2xx 时才要求 `code != 0`；把 201 判成错误会让每个创建接口报假错。
- **只给每个接口它真会返回的错误码**。复用一份通用 422 示例（文案写着「用户名已存在」）挂到登录接口上就是不专业，示例文案要随接口改。
- **文件上传字段必须 `type: string, format: binary`**，`content` 用 `multipart/form-data`，`encoding.file.contentType` 给允许类型；example 里用 `<binary>` 占位，并让自检脚本跳过该 example。
- **md 里接口清单的锚点用显式 `<a id="op-<operationId>"></a>`**。GitHub 风格锚点由标题推导，标题含反引号、斜杠、em dash 时会算错，目录链接全废。
- **写在文件里的鉴权说明不要出现 `Authorization: Bearer <token>` 这种形态**。密钥脱敏层会把值替换成 `***`，连带吃掉行尾反引号，生成的 md 表格当场坏掉。改成「请求头 `Authorization` 中携带 access_token」。
- **分页信息放 `data` 内**（`list/page/page_size/total/total_pages`），禁止 `list`、`total` 出现在顶层；详情查不到返回 404 + 业务码，列表查不到返回空数组 + total=0。
- **路由 `/api/v1/{模块}/{资源复数}`**，kebab-case，动词进子路径（`/auth/login`），禁止 `/getUserList`、`/user_add`。
- **`APPEND_SLASH = False`** 并要求路径不带尾斜杠，否则 301 会破坏 Apifox 断言。

## 文档语言与风格

中文正文，字段名/枚举值/路径保留英文 snake_case；每个接口都必须能回答「点发送会发生什么」——示例、状态码、错误码三者齐全。

## 校验

- `python3 scripts/validate_openapi_examples.py spec.json` 输出 `已校验 example 数=N` 且问题为 `none`。
- md 生成后核对：接口数 == 锚点数 == 目录链接数，坏链接为 0。
- 报告里写实数（接口数/分组数/example 数），不要写「已完成」这种无证据结论。

## 支持文件

- `references/openapi-apifox-conventions.md` — 路由/方法/Content-Type 对照、响应外壳与 code 码表、分页契约、md 版式。
- `templates/gen_openapi.py` — 12 接口 / 4 分组的可运行起手脚本（含自检）。
- `templates/gen_spec_md.py` — 从 json 生成 md 的脚本（显式锚点、字段表、码表速查）。
- `scripts/validate_openapi_examples.py` — 通用 example↔schema 校验器，传任意 spec 路径即可。

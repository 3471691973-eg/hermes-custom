# 接口规范参考（OpenAPI 3.0.3 / Apifox）

## 1. 路由

```
/api/v1/{模块}/{资源复数}[/{id}][/{子资源}]
```

| 项 | 规则 | 正例 | 反例 |
|---|---|---|---|
| 大小写 | 全小写 | `/api/v1/users` | `/api/v1/Users` |
| 多词 | kebab-case | `/api/v1/audit-logs` | `/api/v1/auditLogs` |
| 资源 | 复数 | `/api/v1/files` | `/api/v1/file` |
| 动作 | 子路径，不用动词当资源 | `/api/v1/auth/login` | `/api/getUserList` |
| 尾斜杠 | 不加 | `/api/v1/users` | `/api/v1/users/` |
| body/query 字段 | snake_case | `page_size` | `pageSize` |

方法语义：GET 查（幂等）/ POST 建或动作 / PUT 全量更新（必传全字段）/ PATCH 部分更新 / DELETE 删。

## 2. Content-Type 对照

| 场景 | Content-Type | schema 要点 |
|---|---|---|
| 对象/数组 | `application/json` | 首选；`$ref` 到模型 |
| 文件上传 | `multipart/form-data` | 文件字段 `type: string, format: binary`；`encoding.<field>.contentType` 列允许类型 |
| 简单键值表单 | `application/x-www-form-urlencoded` | 值一律字符串；数组/对象用 JSON 字符串并写明 |

同一接口只允许一种 body 类型。带体必须声明 Content-Type，否则 415。

## 3. 统一响应外壳

```json
{"code": 0, "message": "ok", "data": {}, "request_id": "req_...", "timestamp": 1793635200}
```

- `code` int，0=成功；`data` 失败时为 `null`（不是 `{}`）；`request_id` 用于链路追踪；`timestamp` 秒级。
- 顶层禁止出现其他键。
- 成功单对象：`data` = 模型；成功列表：`data` = `{list,page,page_size,total,total_pages}`；失败：`data` = `null` 或 `{errors:[{field,message}]}`。

## 4. code 码表（分段，只追加不改义）

| code | HTTP | 含义 |
|---|---|---|
| 0 | 200/201 | 成功 |
| 10001 | 422 | 参数校验失败（data.errors 给字段级错误） |
| 10002 | 400 | 请求体解析失败 / Content-Type 不符 |
| 20001 | 401 | 未认证（无 token / 过期） |
| 20002 | 401 | 凭证错误 |
| 20003 | 403 | 无权限 |
| 20004 | 403 | 账号被禁用 |
| 30001 | 404 | 资源不存在 |
| 30002 | 409 | 唯一键冲突 |
| 40001 | 429 | 限流（message 带重试秒数） |
| 50000 | 500 | 服务器内部错误（不暴露堆栈） |
| 50001 | 503 | 依赖服务不可用 |

前端只判 `code === 0`，不要用 `data` 是否为空判断成败。

## 5. 分页契约

`page`（默认 1）、`page_size`（默认 20，上限 100，超限按 100）、`ordering`（`-` 前缀降序）。
`data` 固定五键：`list/page/page_size/total/total_pages`。

## 6. Apifox 导入要点

- 顶层 `tags` 定义分组；每个 operation 的 `tags` 只放一个已声明名字。
- `operationId` 唯一且稳定（用 `模块_动作`，如 `user_partial_update`），Apifox 用它作接口名。
- `servers` 给本地 + 测试环境，导入后改 `baseUrl` 即可测。
- `security` 全局 `bearerAuth`（http/bearer/JWT），登录与刷新接口单独 `"security": []`。

## 7. md 版式（由 json 生成）

1. 基本信息表（标题/版本/分组/服务地址/鉴权/统一响应）
2. 目录（按 tag 分组，链接到 `<a id="op-<operationId>">`）
3. 接口明细：属性表（operationId/鉴权/传参方式/说明）→ 参数表 → 请求体字段表 → 请求示例 → 响应状态表（HTTP/code/说明）→ 成功示例 → 失败示例
4. 数据模型章节（每个 schema 一张字段表，含类型/必填/说明/示例）
5. 业务码速查（从 json 实际出现的 code 汇总）

## 8. Django/DRF 落地

- `api_ok(data, message, http_status)` / `api_err(code, message, http_status, data)` 两个封装，禁止裸 `Response(data)`。
- 自定义 `EXCEPTION_HANDLER` 把 `ValidationError` 映射成 `code=10001` + `data.errors[]`。
- 视图按接口声明 `parser_classes`：`JSONParser` / `MultiPartParser` / `FormParser`。
- `PageNumberPagination` 设 `page_size_query_param="page_size"`、`max_page_size=100`，重写 `get_paginated_response` 输出五键。

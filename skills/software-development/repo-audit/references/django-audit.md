# Django / DRF 仓库评估证据清单

## 三件套命令

```bash
cd <repo>/backend
<python> manage.py test apps -v 1                       # 期望：Ran N tests / OK / 耗时
<python> manage.py makemigrations --check --dry-run     # 期望：No changes detected
<python> manage.py check --deploy                       # 每条 WARNING 都是生产安全缺口
```

- `manage.py test apps` 在 `tests.py` 与 `tests/` 同名时会 ImportError；按 app 逐个指定（`test apps.orders apps.users`）绕开。
- 缺 python-dotenv 之类单模块：scratch 目录写 shim + `PYTHONPATH` 注入，配置走环境变量（`ENVIRONMENT=test DB_ENGINE=sqlite`）；不要为了跑测试去 pip install。
- 用 SQLite 跑完删掉 `db.sqlite3`，并说明本次证据不是 MySQL 上取得的。
- `check --deploy` 常见 6 条：HSTS / SECURE_SSL_REDIRECT / SECRET_KEY 长度与默认值 / SESSION_COOKIE_SECURE / CSRF_COOKIE_SECURE / DEBUG=True。逐条对应到是否真有生产环境变量覆盖。

## 代码侧核对表（逐项，不凭印象）

| 维度 | 要看什么 | 典型缺口 |
|---|---|---|
| 环境开关 | `ENABLE_MOCK_LOGIN` 类开关是否 production 强制关闭 | 开关只在文档里，settings 无 `production` 兜底 |
| 限流 | `REST_FRAMEWORK` 有无 `DEFAULT_THROTTLE_CLASSES` | 登录/验证码接口无节流 = 可撞库 |
| 越权 | by-id 接口是否按 `owner_id` / `renter_id` 过滤 | 越权返回 403 泄露对象存在性，应为 404 |
| 资金 | Decimal + quantize、创建时快照、`UNIQUE(order, type)` | 实时回算价格，历史订单金额随调价漂移 |
| 并发 | `select_for_update` 使用点与加锁顺序 | SQLite 下 no-op；无真实锁竞争测试 |
| 定时任务 | management command 靠什么触发 | `deploy/` 里没有 cron / 调度器，漏跑即业务卡死 |
| 文件 | 私有存储、Pillow 校验真实格式、读取受控 | 只信扩展名；media 目录直接静态托管 |
| 支付 | 真实通道 / MOCK；退款与对账 | channel 写死 MOCK，无回调与对账 |
| 空转 | 恒 0 的费用函数、TODO 常量、只在枚举里的类型 | 押金扣款机制在但永不触发 → 车损/逾期无经济约束 |

## 文档漂移对照

把 `README`、`AI_CONTEXT`、枚举 docstring、`docs/*` 与代码互相比对，重点找：

- 「某入口已弃用」但客户端仍在调用（`api/index.ts` 只发旧参数，新参数后端已实现）。
- README 写「实施中/待实现」，上下文文档写「已完成」，代码实际已实现。
- 枚举注释声称的状态机与 views 里的迁移分支不一致。

这类矛盾一条顶十条风格问题，交付时优先列。

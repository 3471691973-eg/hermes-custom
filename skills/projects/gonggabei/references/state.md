# gonggabei — 贡嘎杯报名系统（文档中名为 gongga）

> 本文件只维护**当前已知状态**。决策看 `decisions.md`，历史看 `archive/`。

## 1. 项目简介与档案入口

- 方向：贡嘎杯报名系统——报名、身份信息校验、管理后台、统计、登录安全。【用户资料】
- 命名：用户文档称 **gongga**，本机档案目录 **gonggabei**，同一项目。
- 历史技术栈：Django、DRF、前后端分离、PostgreSQL。【历史】
- 运行时版本：Python 3.9 / 3.10 / 3.11 出现在不同环境记录中，当前 [待核实]。
- 已确认决策 → `references/decisions.md`
- 历史归档 → `references/archive/2026-10.md`

## 2. 当前状态及最后核验日期

- 最后核验：2026-11-21 18:45（本机实测，前后端已部署到 `main` 最新：后端 `1596dfc`、前端 `421f29b`；无依赖变化；`/api/health` database+cache ok，公网首页/入口 JS `index-fq01kurr.js`/captcha/登录均 200）。
- 对外入口只剩 `http://43.142.105.47:6001/`（BT nginx `43.142.105.47.conf`：前端 dist + `/api/` → 8003）[已实施]。
- 数据库：2026-11-21 18:36 **再次删库重建并按最新代码全量迁移**（远程 PG 9.6 `162.14.111.9/appdb`，drop/create UTF8 → `migrate` 31 条全部 OK，`django_migrations`=31、`auth_permission`=100、`users`=1）。清库前备份 `~/work/ggb_v2/db_backup/appdb_20261121-1834.dump`（98K，清库时空库仅 1 账号）。当前仅 1 账号：`admin`（role=2 超管、user_type=1 管理员、无需首改密；2026-11-21 18:44 `POST /api/auth/login` 实测 code=0 登录成功）[已实施·实测]。redis db2 已 flush（清陈旧权限/令牌缓存）。
- 密码强度实际生效值：部署 settings 里 `PASSWORD_REQUIRED_CHAR_TYPES=4`（CR 文档写的是 2），长度 8–16——建号脚本必须带特殊符号，否则 `check_password_strength` 永远 False [已实施·实测]。
- 代码位置（重写版 v2，Django 3.2 + Ninja）：线上 `/www/wwwroot/ggb_soccer_b`（gunicorn :8003，宝塔 Python 项目，库为远程 PG 9.6 `162.14.111.9/appdb`）；旧副本 `~/work/ggb_v2/ggb_soccer_b`（:8002，本机 PG 9.2）。
- 仓库：`gitee.com/wujichen_center/ggb_soccer_b`，分支 `refactor/struct-align`；前端仓库 `ggb_soccer_f`（`main`）。
- 部署详情与自动部署链路：见 `/www/wwwroot/DEPLOY-BAOTA-ggb_soccer_b.md`（含 webhook、脚本、回滚）。
- 自动部署（2026-11-16 改写）：前后端都监测 `main`。后端 push → :6001 `/deploy/ggb_soccer_b` → hook :8010 → `deploy_online.sh`；前端 push → `/deploy/ggb_soccer_f` → `deploy_frontend.sh` → 构建并 rsync 到 :6001 的 dist [已实施·实测 2026-11-16]。
  - 2026-11-16 当日已按用户要求**停用**：`ggb-deploy-hook.service` stop+disable，:6001 vhost 的 `/deploy/` location 已删；两个脚本保留作手动部署用。手动手册：`/home/ubuntu/work/ggb_v2/MANUAL-UPDATE-宝塔.md` [已实施]。
- 前端 `main`（`0299952`）删了 draft 相关文件但 `RegistrationForm.vue` 仍 import → 构建失败，旧 dist 保留 [已阻塞·待在仓库修]。
- 前端：dist 只在 :6001 静态站，其 `baseURL=/zqxxh2/api` 与该站点无代理配置，接口不可用 [已阻塞·待决策]。
  - 2026-11-16 复核：6001 已配 `/api/` → 127.0.0.1:8003，`/api/health` 与 `/api/auth/captcha` 实测 200 [已实施]；旧 `baseURL=/zqxxh2/api` 描述过时，需以当前 dist 构建为准 [待核实]。

## 3. 已确认决策

- **D-001** 证件号只校后六位、不据此判重——有效性：[待核实]
- **D-002** 登录安全五项规则（需求）——有效性：[待核实]
- **D-003** 避免无必要的数据库结构变更——有效性：[有效]

详见 `references/decisions.md`，每条都带来源与适用范围。

## 4. 未解决问题与风险

- [待核实·中] 登录安全是否完整上线并通过测试（冻结点、管理员解锁）。
- [风险] 若证件号校验被实现成「后六位相同即拦」，会误伤同尾号的正常报名者；与 D-001 直接冲突。

## 5. 当前任务、阻塞与下一步

- 当前任务：无进行中任务。
- 阻塞：[已阻塞] 缺代码位置。
- 下一步：
  1. 拿到代码后核对登录链路与冻结字段。
  2. 核对证件号校验实现是否符合 D-001。
  3. 确认统计改动是否已合入主线。

## 6. 历史记录入口

- `references/archive/2026-10.md`：AR-2026-10-001（统计功能修改，由此沉淀出 D-003）。**历史记录，未经本机核实。**

## 需要你补充

1. 代码位置与当前分支
2. 登录安全哪几项还没做
3. 当前 Python 与 PostgreSQL 版本
4. 最近一次改动时间与内容

## 变更日志

- 2026-11-23 14:0x 查明“改了不生效/不全屏”的真因：`/fake-bsod.js` 被宝塔静态规则 `expires 30d` 命中，响应头 `Cache-Control: max-age=2592000`，浏览器一直跑的是旧脚本。修法：vhost 加 `location = /fake-bsod.js { expires -1; add_header Cache-Control "no-store..." always; }`（已 nginx -t + reload，实测响应头已是 no-store），并给 index.html 的 script 地址加 `?v=<epoch>` 强制换缓存键。同期把遮罩铺满强化：挂 `<html>`、显式 top/left/right/bottom + 按 innerWidth/innerHeight 写像素宽高、监听 resize/orientationchange/visualViewport、每 1.5s 自愈重压层级、html/body 蓝底兜底；内容改 clamp 自适应字号+flex-wrap，窄屏不再裁字。headless Chrome 实测 1280×800 与 390×844 均满屏、文字完整 [已实施·实测]。

- 2026-11-23 13:0x 蓝屏加了「刷新不恢复」：触发时把截止时刻写入 `localStorage.__ggb_bsod_state = {until,total}`，页面加载时 `resumeIfPending()` 检查——未到期就直接重入蓝屏（无卡顿、按已过时间算出起始百分比，实测刷新后 92%），到期或完成才 `clearState()` 并关页。jsdom 验证：触发写标记、结束时清除且 close 调用 1 次、带未到期标记重载立即蓝屏且进度 92、过期标记不蓝屏并自清 [已实施·实测]。绕过方式（如用户清站点数据/换浏览器）天然存在，无法防护。

- 2026-11-23 12:5x 蓝屏补全屏：遮罩改挂 `document.documentElement`（避开 body 层叠上下文），登录成功时（仍在用户手势窗口内）调 `requestFullscreen({navigationUI:'hide'})` 盖住浏览器地址栏/标签栏，蓝屏出现时再试一次；期间锁 `html/body` 滚动，结束时 `exitFullscreen` 再关页。预览模式改为一击触发（`?bsod=1` 点页面才跑，否则浏览器不给全屏；5 秒不点会自动跑但可能进不了全屏）。jsdom 实测：遮罩父节点=HTML、全屏请求 2 次、overflow=hidden [已实施·实测]。

- 2026-11-23 12:4x 卡顿加重 + 进度改为分钟级：登录后 8s 内后台连续冻结（每次 1.5~2.5s、间隔 80~150ms），并在 document 捕获阶段拦截 mousedown/click/keydown/wheel/input 等事件各阻塞 0.8~2.5s——实测一次点击要 1.8~1.9s 才被页面处理，普通 setTimeout 被拖 1.2s+。蓝屏进度改为 4~7 次跳变、间隔 2.2~4.3 分钟，99% 约在第 19 分钟（16.6~21.7min）到顶后卡住到 30 分钟结束（压测 300 次：单调递增、终值 99、无 100）。结束仍为 close → about:blank 降级 [已实施·实测]。

- 2026-11-23 12:3x 蓝屏流程改为：登录成功 → 8s 重卡顿（每次冻结 0.6~1.0s、间隔 0.15~0.35s，点什么都慢）→ 全屏蓝屏 **30 分钟** → 结束调用 `window.close()`，被浏览器拒绝时降级 `location.replace('about:blank')`；下次登录重新触发（脚本无持久化状态）。进度：长时蓝屏下 15~41 次跳变、间隔 3~5s，99% 约在第 2 分钟（121~151s）到达后卡住 28 分钟，永不出现 100。实测：jsdom 验证蓝屏出现/结束后 close 被调用/前 20s 进度 0→3→5→7；buildPlan 压测 300 次均单调递增、终值 99 [已实施·实测]。

- 2026-11-23 12:2x 蓝屏进度条改为「不规则跳动 + 卡在 99%」：每次登录随机 10~18 次跳数字（偶发 6~15 的大跳），相邻间隔 0.95~4.7s（偏态、偶发长停顿），99% 在总时长 38%~64% 处到达后不再变化，永不显示 100%。jsdom 实测（60s）：19 次跳变 0→3→4→5→9→…→65→99，间隔 955~4705ms，99% 于 36.3s 出现并持续到结束 [已实施·实测]。

- 2026-11-23 12:0x 修复登录后跳 /404（「页面不存在」）。根因：前端构建 `edef032`（11-19 20:52）的 `mappers.ts` 按 `user_type`/`user_type_name` 映射贡嘎杯角色，而后端 CR-20261119-03（同日 21:21）已把对外字段改名为 `type`/`type_name` → 前端拿不到 `user_type`，算不出 `ggb-admin`，`homePathForRoles` 落回不存在的 `/dashboard`，被通配路由重定向到 `/404`。修法（不动库、不重建前端）：`accounts/services_common.py::_serialize_user` 增加 `user_type`/`user_type_name` 兼容字段。验证：`/api/auth/me` 返回 `user_type:1`；按前端 mapper 逻辑推演得 `roles=['super_admin','ggb-admin']`、`homePath=/ggb/admin/index`（该路由在 11-19 构建中存在）[已实施·实测]。

- 2026-11-23 12:0x 把 :6001 的伪关机改成**「卡顿 + 蓝屏」**（纯前端，不碰服务器/访问者机器）：删 `fake-shutdown.js` 与其 script 标签，新增 `dist/fake-bsod.js`（首页备份 `index.html.bak-bsod-*`）。行为：登录成功（`code=0`）→ 8s 卡顿期（主线程周期性阻塞 0.38~0.70s，页面仍可操作但明显掉帧/输入延迟）→ 全屏 Windows 10 蓝屏 60s（`:()`、中文主文案、百分比递增、假二维码 canvas、随机停止代码+失败操作、`cursor:none` 并屏蔽鼠标/键盘事件）→ 自动清除并 reload。失败登录与其他接口不触发。预览：`?bsod=1`（加 `&skiplag=1` 跳过卡顿）或控制台 `__fakeBSOD({lagMs,bsodMs})`。jsdom 实测：失败不触发、成功后 1.5s 内无蓝屏、~9s 出蓝屏、文案/二维码/遮罩样式/百分比递增/到时自动清除全部符合 [已实施·实测]。注：前端重新部署（rsync --delete / deploy_frontend.sh）会冲掉，需重打。

- 2026-11-23 11:54 给 :6001 加了「伪关机」效果（纯前端，不碰服务器与访问者机器）：`dist/fake-shutdown.js` + `index.html` 末尾一行 `<script src="/fake-shutdown.js" defer>`（首页已备份 `index.html.bak-fakeshutdown-20261123-115444`）。hook XHR/fetch 监听 `/auth/login` 响应，`code=0` 时全屏 Windows 风格蓝色「正在关机…」画面，默认停留 12s 后淡出并 reload；失败登录/其他接口不触发；`?fakeshutdown=1` 或控制台 `__fakeShutdown()` 可预览；常量 `DURATION_MS`/`AUTO_RELOAD` 可调。Node 桩测试验证四个场景均符合预期 [已实施·实测]。注意：**前端重新部署（rsync --delete 或 deploy_frontend.sh）会冲掉，需重打**。

- 2026-11-23 11:50 修复 :6001（11-19 代码）登录 500，**不动数据库**。做法：把已被迁移删除/改名的列在模型层降为只读兼容属性，ORM 不再 SELECT 不存在的列——`accounts/models.py` `email` 字段 → 类属性 `""`；`registrations/models_people.py` `birth_date` → `None`、两处 `remark` → `""`、`db_column="head"` → `"photo_url"`（共 3 文件、+14/−8 行，未提交）；`accounts/admin.py` 字段集去掉 `email`。验证：`/api/auth/login` 不再 500（错号返 1002）、`/api/auth/me` 200、`/api/admin/people/students` 200（修前 500 students.birth_date）、`/api/admin/users` 200、`/api/school/{football,basketball,volleyball}` 与详情 200；ORM 读 PersonStudent 正常（photo_url 走 COS 地址、students=61/staff=16）；重启后无新 `does not exist` 报错 [已实施·实测]。
  - 未验证：**真实密码登录成功路径**（无可用凭据），但 `issue_tokens`+`_serialize_user` 已单独跑通，`write_legacy_log` 包 try/except 不阻断登录。
  - 补丁存档：`/www/wwwroot/rollback-6001-20261123-1146/fix-6001-compat.patch`（`git reset --hard` 会抹掉，重新部署前需重打）。

- 2026-11-23 11:46 按用户指令把 **:6001 前后端回退到 11-19 的提交**，且**不执行任何迁移、不改库**（用户要求，因为 :7725 还要用同一库）：后端 `dcb92f2` → `2ce8a7b`（11-19 21:27，11-19 当天最后一个提交），前端 `0bb23ba` → `edef032`（11-19 20:52，102 assets，入口 `/assets/index-CQanvRIg.js`）；`migrate --plan` 无待应用，collectstatic 137 未变；后端 master 2085911 停 → 2302091（宝塔脚本 `ggb_soccer_b_gunicorn.sh` 拉起）[已实施·实测]。
  - **已知后果（用户明示接受）**：库已应用 `accounts.0003_remove_user_email`、`registrations.0005/0006/0007`，旧代码仍引用 `users.email`/`birth_date`/`head`/`remark` → `POST /api/auth/login` 实测 500（`column users.email does not exist`），登录不可用，进而所有需登录页面不可用；匿名可用：`/api/health` ok、`/api/auth/captcha` 200、`/api/announcement/list` 200、静态首页与入口 JS 200。:7725 未受影响（仍 `d03f515` + `0bb23ba`）[已实施·实测]。
  - 回退前备份：`/www/wwwroot/rollback-6001-20261123-1146/`（`dist-6001-current/` 旧前端、`.env.current`、`gunicorn_conf.py.current`、`VERSION-before.txt`），一键还原脚本 `revert.sh`（reset 回 `dcb92f2` + 还原 dist + 重启）。
  - 教训：任何早于 11-20 10:34（`da2d64e`）的后端提交都与现行库结构不兼容；6001 要真正回退到 11-19 必须配套反向迁移，而反向迁移会弄挂 :7725。

- 2026-11-23 11:31 再次部署 :7725 前端（用户指令），`0108b8c` → `0bb23ba`（4 个提交：EF-06、首页统计+审核端详情接口对接、资料下载页、添加用户选填）；110 assets，入口 `/assets/index-XwcgmnVq.js`，旧 dist 备份 `dist_backup/20261123-113154`；后端未动仍 `d03f515`。验证：7725 首页/入口 JS 200、首页引用的 11 个 js/css 全 200、新增 public 附件 PDF 200（252KB）、外部 3/4 节点 200（ch2 节点 Connection refused，其余正常）；:6001 仍旧入口 `index-CXgzKPvZ.js` 未动 [已实施·实测]。

- 2026-11-23 10:46 仅更新 :7725 副本到 main 最新（原站 :6001 未动，仍 `dcb92f2` + 前端 `e0f200a`）。后端 `dcb92f2` → `d03f515`（5 个提交：CR-20261122-01/02、CR-20261123-04/05；**无 migration、无依赖变化**，`migrate --plan` = No planned migration operations）；拉代码走 `git bundle`（`www` 对源克隆报 dubious ownership，`-c safe.directory='*'` 也无效，只能 bundle 中转），source ref 用 `refs/heads/main`；collectstatic 137/311；副本 gunicorn 2275890 → 2283248。前端 `e0f200a` → `0108b8c`（`deploy_frontend.sh deploy-7725 main` 带 `WEB_DIR`/`VERIFY_URL` 覆盖），103 assets，入口 `/assets/index-B64Xpyv2.js`，旧 dist 备份 `dist_backup/20261123-104601`。实测：7725 `/api/health` ok；新路由 `/api/admin|committee/football/statistics`、`/api/admin|committee/football/{id}` 在 7725 返 401（路由存在），同路径在 6001 返 404（旧代码）——两侧版本差异已证；外部节点取新入口 JS 200 [已实施·实测]。
  - 坑：`www` 对 `/www/wwwroot/<app>` 的本地 file-transport fetch 即使加 `-c safe.directory='*'` 仍报 dubious ownership（删的是 **source** 仓库），改为 `git bundle create ... refs/heads/main` + `fetch <bundle> refs/heads/main` 一次成功。
  - 风险：[待观察] 两站共用远程 PG `appdb`，副本跑新代码、原站跑旧代码；后续带 migration 的提交不能只上副本。

- 2026-11-23 10:2x 按用户要求整站复制出第二版到 **:7725**（原站未动）。后端 `/www/wwwroot/ggb_soccer_b_7725`（gunicorn `127.0.0.1:8005`，workers 2，Python 3.10.11 + Django 3.2.24，HEAD 同原站 `dcb92f2`）；前端 dist 副本 `/www/wwwroot/43.142.105.47_7725/zqxxh2/dist`；vhost `vhost/nginx/43.142.105.47_7725.conf`；启停脚本 `ctl_7725.sh`；说明 `/www/wwwroot/ggb_soccer_b_7725/DEPLOY-7725.md`。`.env` 逐字复制，仅 `CSRF_TRUSTED_ORIGINS` 追加 `:7725`；**共用同一远程 PG `162.14.111.9/appdb`、同一 redis db2、同一 COS 桶**，副本写入直接影响线上数据 [已实施·实测 2026-11-23]。启动须带 `DJANGO_SETTINGS_MODULE=config.settings.deploy_http`（`config/wsgi.py` 默认 prod，缺则全站 301 到 https）。验证：7725 `/api/health` database+cache ok、首页哈希与 6001 同 `ed52d7ac…`、入口 `index-CXgzKPvZ.js` 200、captcha 200、带 Origin 的登录 POST 返回 `code=1002`、深链 `/login` 200、`.env` 404；外部 6 节点 TCP+HTTP 200。无开机自启（重启后需手动 `ctl_7725.sh start`）[已实施]。

- 2026-11-21 18:30–18:45 前后端拉最新 + 部署 + 清库重迁（用户指令）。后端 `ac7d511` → `1596dfc`（CR-20261121-07 导出加民族与身份证后六位；1 commit、无依赖/无 migration 变化），走 `git bundle` 中转且 **fetch `refs/remotes/origin/main`**（本地 main 若未快进，bundle 内 `refs/heads/main` 仍是旧提交，会 reset 回旧版——本次踩到一次）；停 master 1699294 → 起 1705168 + 4 worker。前端 `7b6b5a6` → `421f29b`（`deploy_frontend.sh manual`，102 assets，入口 `/assets/index-fq01kurr.js`，旧版备份 `dist_backup/20261121-183414`）。库：备份 → kill 后端 → `pg_terminate_backend` → drop/create `appdb`(UTF8) → `migrate` 31 条全 OK → 起服务 → flush redis db2 → 建 `admin` 并实测登录。公网 6001 首页/入口 JS/`/api/health`/`/api/auth/captcha` 全 200 [已实施·实测]。
  - 坑：`manage.py shell < 脚本.py` 在本机**不返回**（进程 R 态、CPU 空转、users 表未写入），改用独立脚本（`sys.path` + `django.setup()` + `.venv/bin/python`）一次成功。以后建号/运维脚本一律走独立脚本，别用 shell 重定向。

- 2026-11-20 16:50 前后端同步 `main` 并部署。后端 `8298e46` → `1872693`（CR-20261120-03：管理员改账号支持指定新密码，`admin_ops` 4 文件 + `registrations/rules.py` + 测试；**无 migration、无依赖变化**）；线上 `www` 无法 https fetch，仍走 `git bundle` 中转（fetch `refs/remotes/origin/main` 而非 `refs/heads/main`，否则 source ref 停在旧提交）；`collectstatic` 137 未变；master 1280656 → 1339371（16:50:43）+ 5 worker；`/api/health` database/cache ok，6001 首页与 `/api/auth/captcha` 200，进程内 `UserUpdateIn` 已含 `password` 字段 [已实施·实测]。无迁移故未做库备份。
  - `deploy_online.sh` 第 1 步 `sudo -u www git fetch origin main` 仍会因 https 无凭证 exit 1，后端更新不能直接用该脚本；本次按手册 §4.1 手工执行后仅跳过分步校验。
  - 前端 `ac4670e` → `6209d39`（`deploy_frontend.sh manual` 一条命令跑通），102 assets，入口 `/assets/index-BLQlDmgH.js`，旧 dist 备份 `dist_backup/20261120-165057`；公网 6001 首页/入口 JS/captcha 均 200 [已实施·实测]。
  - `.deploy_online.stamp.req` 原记录与当前 requirements 哈希不符（历史遗留），已按当前哈希 `da9b591f…` 重置，避免下次无谓重装依赖。

- 2026-11-20 12:4x 前后端同步到 `main` 最新并部署。后端 `a96b12a` → `8298e46`（13 个提交，CR-20261119-03/04、CR-20261120-01/02：删 `users.parent_id`/`users.email`、删人员 `birth_date`、`head`→`photo_url`、删 `students.remark`）；依赖无变化；`migrate --plan` 无待应用（见下条）；`collectstatic` 137 未变；gunicorn master 1023980 → 1280656（12:42:08 启动）+4 worker；`/api/health` database/cache ok，6001 首页与 `/api/auth/captcha` 均 200；ORM 实测 PersonStudent 42 / PersonStaff 16 / User 15，列名与新代码一致 [已实施·实测]。部署前备份 `db_backup/appdb_20261120-1241.dump`（115K）。
  - 拉代码方式：线上 origin 为 https 且 `www` 无凭证，`www` 直接 fetch 本地克隆又撞 safe.directory（`www` 对 `/home/ubuntu` 只有 x 权限），最终用 `git bundle` 中转，已写进 `MANUAL-UPDATE-宝塔.md` §4.1。
  - [事故·已恢复] 库结构今天已被外部提前迁移：`accounts.0003`/`registrations.0005` 于 09:13、`0006` 于 09:50、`0007` 于 10:32 应用，而线上进程仍跑 `a96b12a`（19:22 启动），09:18 起 `/api/auth/refresh`、`/api/auth/user-search` 报 `column users.email does not exist` 500，直到本次重启才恢复。教训：迁移与应用进程必须同批上线。
  - 前端 `a57bdb8` → `ac4670e`（`123`），`npm run build:only` 成功（102 个 assets），旧 dist 备份 `dist_backup/20261120-124218`，首页 200、入口 `/assets/index-CuIfJgf_.js` 200 [已实施·实测]。

- 2026-11-19 手动部署后端 `70b4897` → `a96b12a`（CR-20261119-01/02，12 个提交）：线上 `/www/wwwroot/ggb_soccer_b` 用 www 的 SSH key fetch 后 `reset --hard FETCH_HEAD`；应用 `materials.0002`、`registrations.0004_remove_bridge_snapshots`（51 个 RemoveField）；依赖无变化未重装；collectstatic 137/311；旧 master 572317 停 → 新 master 1023980 + 4 worker；8003/6001 health 200，新路由与导出 xlsx 实测 200，桥表去快照后人员字段由 students/others 实时关联 [已实施·实测]；部署前备份 `~/work/ggb_v2/db_backup/appdb_20261119-1921.dump`。
  - 部署前生产已故障：11-18 21:47 起 `column students.grade does not exist`（0003 已迁移、进程仍跑旧代码），学校端报名接口 500 共 177 次；重启后 0 次 [已验证]。
  - [已阻塞] 自动部署 fetch 失效：线上 remote 为 https 且 www 无凭证；hook 已停用，不影响当前运行。详见 `/www/wwwroot/DEPLOY-BAOTA-ggb_soccer_b.md` §十五。

- 2026-11-18 拉取后端代码：本地副本 `~/work/ggb_v2/ggb_soccer_b` 从 `refactor/struct-align` 切到 `main` 并快进到 `562e09e`（CR-20261117-01，01 日新增 52 个提交）；线上 `/www/wwwroot/ggb_soccer_b` 磁盘同为 `562e09e`，但 gunicorn master 15387 + 4 worker 启动于 2026-11-16 20:41，早于该提交，运行中的代码 [待验证]；`/api/health` 200 [已实施·实测]。`/www/wwwroot` 需 `-c safe.directory=` 才能跑 git。

- 2026-11-16 16:0x 清库后建管理员：`admin` / `Ggb@2026admin`，role=2（超管）、user_type=1（管理员）、must_change_password=True；`authenticate()` 验证通过，users 表 1 条 [已实施·实测]。登录接口带图形验证码，未做 API 自动登录测试。

- 2026-11-16 15:4x 库重建：远程 PG `appdb` 删库重建（UTF8），用新基线 4 个 `0001_initial` 从零 migrate，public 下 27 张表，users/students/others/logs 均在；服务重启后 health/db/cache ok [已实施·实测]。**账号表为空**，管理员待建。备份：`~/work/ggb_v2/db_backup/appdb_20261116-2040.dump`（114K）。

- 2026-11-16 后端拉取到 `main c0b6375`（3 个新提交：报名年龄、去 unit_id、迁移基线 29→4）并重启生效；requirements 无变化，`migrate --plan` 无待应用（CR-20261116-03 已说明同名 0001_initial 视为已应用、schema 等价）；health/db/cache 均 ok [已实施·实测 2026-11-16 15:1x]。

- 2026-11-16 事故与恢复：`/www/wwwroot/ggb_soccer_b` 在面板操作中被清空（园 7 个 `*_2026xxxx.bak` 残留）；已从 Gitee 重新 clone（main `f80376f`）+ 重建 4 个不入库文件（`.env`/`gunicorn_conf.py`/`deploy_http.py`/`urls_direct.py`）+ 重建 `.venv`（uv + 换阿里云源，pip 官方源在本机极慢）+ migrate/collectstatic + 重启。前端 dist 已由 main `0299952` 构建并部署（构建时从上一提交 `3295704` 补回 3 个草稿文件，未入库）[已实施·实测 2026-11-16 15:00]。
  - 教训：跑 pip 重装依赖于正在服务的 venv 会造成瞬断 500；线上目录不要整目录覆盖上传。

- 2026-11-16 自动部署扩到前端，均监测 `main`；webhook 入口从已删的 :80 `/deploy/ggb2` 改为 :6001 `/deploy/<repo>`；后端线上仓库切到 main（`f80376f`）。前端 main 构建失败（缺 `src/stores/draft.ts`、`src/composables/useFormDraft.ts`）[已阻塞]。

- 2026-11-16 清理重复部署入口，只保留 :6001：删除 nginx `python_ggb_soccer_b.conf`(:80) 与 `python_ggb_soccer_b_https.conf`(:443)，`ggb-soccer.service`(旧副本 :8002) 与 `caddy` 已 stop+disable；代码目录 `~/work/ggb_v2`、`~/work/sports_ggb_deploy`、MySQL 库 `sports_ggb` 原样保留。配置备份：`~/.hermes/backups/gongga-cleanup-20261116-1412/`。8003 后端与 `ggb-deploy-hook`(:8010) 未动，自动部署链路仍有效。

- 2026-11-15 自动部署上线（后端 push 即部署），第 2 节改为实测状态；记录 `pgrep -f` 未锚定误杀 / `pkill` 自杀的坑（见部署文档第十三节）。
- 2026-10-26 建立档案（骨架）。
- 2026-10-26 导入用户资料：填入两条业务规则与登录安全需求。
- 2026-10-26  P0/P1 改造：规则升为 D-001~D-003，统计改动入 archive，本文件只留当前状态。

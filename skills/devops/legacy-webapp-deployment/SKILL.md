---
name: legacy-webapp-deployment
description: "Use when deploying or updating a site on this host."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [deployment, laravel, vue, caddy, nginx, node, systemd, mysql, postgres, smoke-test]
    related_skills: [systematic-debugging, server-resource-triage]
---

# 遗留 Web 项目部署（项目包 → 公网可访问站点）

适用：用户丢来一个 zip/tar（前端源码 + 后端 + 可能带已编译产物），要求「部署成网站」「把某功能放开」「告诉我需要做什么」。
不适用：从零新建项目、纯静态页、纯容器编排。

## 0. 动手前先回答三个问题

1. **包里有没有构建产物**：`find . -maxdepth 5 -type d -name dist -not -path '*/node_modules/*'`，重点看后端 `resources/dist`、`public/`、`storage/app/public`。有产物就别重编译——重编译的结果通常和作者线上跑的不一致，用户会追问「你确定是按 dist 部署的吗」。
2. **项目自己声明了什么约束**：读 `composer.json` / `package.json` / `requirements.txt` / `Dockerfile` / README，把**硬约束**（运行时版本区间、必需扩展）和**自选版本**（无 lock、无文档时自己挑的）分开记录。没有 lock 文件就没有「当时的精确版本」，这点要在交付时讲明。
3. **端口与网络现状**：`ss -tlnp | grep ':80 '` 看谁占着 80/443；本机防火墙放行不等于外网可达，云安全组是另一层。

## 1. 解包与清点

- 解到持久目录（如 `~/work/<name>`）。**不要用 scratch**：scratch 会定期清理，隔天文件没了只能让用户重发。
- **rar 包**：`7z` 与 `unrar-free` 遇到 RAR5 压缩会逐条报 `ERROR: Unsupported Method`（解出来的只是一部分文件，`du` 明显偏小），换 `sudo apt-get install -y unrar`（nonfree 包，解 RAR5 正常），再 `unrar x -o+ -idq <包> ./`，`exit=0` 且 `du -sh` 与包体积同量级才算全文解出。
- 清点并记下来：前端框架与路由模式、后端框架与版本、DB 类型、上传落到本地还是对象存储、有无 seed/导入命令、有无真实业务数据文件（`users.xlsx`、`.sql` 之类）。
- 真实账号/证件数据**不要自行导入**，先问：导进去等于把别人的账号对外开放。

## 2. 提前把「用户要做的事」列清楚

一次性给出，别做到一半才想起来：

- 云安全组放行哪个端口（给出公网 IP、协议、端口、方向）。
- 有没有域名。没有域名就只能 `http://IP`，且摄像头、剪贴板、位置等 API 在非安全上下文下会被浏览器拒绝。
- 是否导入真实账号数据。
- 每项后面附「你做好后我验证什么」，让用户知道怎么算完成。

## 3. 装运行时

- 按项目声明装，不按「最新」装。**先查本机有没有现成同版本运行时**（`ls /usr/bin/php*`、`php -v`、`php -m`）——这台机器已多次部署 Laravel 7，php7.4 + imagick/gd/zip/redis 往往已在位，缺的只是 `php7.4-pgsql` 这类驱动扩展。老框架（Laravel 7、Symfony 4、Django 2）需要 EOL 运行时，见 `references/laravel-legacy-runtime.md`。
- **数据库版本同样按声明，不是按系统自带**：声明 pgsql 9.2.24 而系统只有 PG16 时，源码编译到 `/opt/pg9.2` + 独立数据目录/端口，不碰系统集群；构建 CFLAGS 与配置参数名的坑见 `references/legacy-postgres-from-source.md`。
- 顺序固定：运行时 → PHP/系统扩展 → 语言包管理器依赖 → 框架命令（`key:generate`、`migrate`、`collectstatic`）。**框架命令必须在依赖装完之后**，否则报缺 `vendor/autoload.php` 之类，容易误判成装坏了。
- 装完立刻打印版本三元组（运行时 / 框架 / 数据库）留证，后面被问「按要求装了吗」直接给数字。
- 单机 3-4G 内存时，装包与建库**串行**：apt 锁、端口、DB 都会互相踩；这类任务并行 agent 收益为负，直接说明原因。

## 4. 数据库

- 专用库 + 专用账号，权限只给这一个库，账号只允许 `localhost`/`127.0.0.1`。
- **先看 `config/database.php` 的几个连接**：`pgsql` 之外常有 `pgsql1` 指向另一个库名（`scdy_export` 这类导出库），建库时要么一并建、要么在报告里点明「该分库未建，相关导出功能会报错」。
- PostgreSQL 服务端：口令用纯十六进制或字母数字（`.env` 里 `#` 是注释起始符）；建号与建库分两条命令跑，合在一条 `psql -c A -c B` 里出现过「只报 role does not exist、角色实际没建上」。
- 口令用纯字母数字：`.env` 里 `#` 是注释起始符，`DB_PASSWORD=abc#123` 会被截成 `abc`，症状是 CLI 能连、应用报 Access denied。
- 同时建 `'user'@'localhost'` 和 `'user'@'127.0.0.1'`：MySQL 会把 127.0.0.1 反解成 localhost，只建一个必然连不上。
- 迁移失败先判断是不是「表已存在」：部分失败会留下表却没写 migrations 记录，重跑永远 exists。**删表、修迁移、再跑**，不要加 `--force` 硬闯。
- 建完库立刻用应用账号（不是 root）连一次，确认权限与口令都对。

## 5. 接 Web 服务器

- 复用已在监听 80 的 Caddy/Nginx，别另开端口——少一条要用户去云控制台开的规则。
- PHP 站点：`root` 指到 `public/`，`php_fastcgi unix//run/php/phpX.Y-fpm.sock`，并 `chown -R www-data storage bootstrap/cache`（Laravel 写日志/缓存必需）。宝塔机（nginx 以 `www` 跑）要单开 php-fpm 池，池文件、socket 命名、上传目录与 `storage:link` 的完整写法见 `references/spa-under-subpath.md` §6。
- 前端在子路径（`publicPath=/zqxxh/`）时有三件事要同时成立：资源目录对上子路径、history 深链回落 `index.html`、写死的根路径链接补前缀。细节与踩坑见 `references/spa-under-subpath.md`。
- **预编译产物里可能写死了接口 origin**（`{host:"https://原域名"}`）：部署到新地址后页面能打开、登录却毫无反应，而 access log 里该用户 IP 连一条 `/api/` 请求都没有。判定顺序、改为同源 + 换 hash 文件名破缓存的做法见 `references/spa-under-subpath.md` §4。
- 改完必须 `caddy validate` → reload → **逐路径 curl 验码**，「配置合法」不等于路由对。

### 5.1 自建后端（Node / Python 单进程）接 nginx

- 应用只监听 `127.0.0.1:<PORT>`，nginx 反代全部路径；单元与 vhost 模板直接用 `templates/systemd-node-service.service`、`templates/nginx-proxy-vhost.conf`，改占位符即可。
- **反代 `Host` 用 `$http_host`，不要用 `$host`**：`$host` 会把端口剥掉，非 80/443 端口下应用收到 `Host: 1.2.3.4`，而浏览器发的是 `Origin: http://1.2.3.4:<PORT>`，同源校验直接判失败——症状是页面能打开、一提交就报「来源校验未通过」/403。`$http_host` 原样保留端口。改完必须补打一枪**带 `Origin` 的 POST**，只测 GET 200 会漏掉这个坑。
- 用户指定端口时（「设置一个端口 5277」）按这个顺序做，一步不漏：改 vhost `listen <PORT>;` → `sudo ufw allow <PORT>/tcp` → `nginx -t` + `systemctl reload nginx` → 本机 `curl -H 'Host: <公网IP>:<PORT>'` 验 GET 与 POST(Origin) → 外部 `check-tcp?host=<IP>%3A<PORT>` 判定云安全组 → 把「去控制台放行 TCP:<PORT>」单独列给用户。**不要用「本机 curl 公网 IP」判断外网通不通**（NAT 回环超时与安全组未放行长得一样）。
- **应用若自己判断「本机直连才回显验证码 / 才免限流 / 才开调试页」，反代必须传 `X-Forwarded-For $proxy_add_x_forwarded_for` 与 `X-Real-IP`**：反代后 `req.socket.remoteAddress` 恒为 127.0.0.1，缺这个头时应用把所有公网访客当成本机——验证码印在页面上、限流全失效，等于任意邮箱可登录任意账号。
- 启动前读一遍应用的来源判定代码（`remoteAddress` / `x-forwarded-for` / `host` 怎么组合），别只信 README 的「安全默认」。部署后做**双向**验证：`curl -H 'Host: <公网IP>' http://127.0.0.1/<发码接口>` 不回显验证码；直连 `127.0.0.1:<PORT>` 才回显。
- 端口清点先看谁在监听，不要套「这台机器用 Caddy」的假设：`sudo ss -tlnp | grep ':80 '`。宝塔机的 80 由 nginx 占用，`systemctl is-active caddy` 失败属正常。
- 无域名时的入口：先 `curl` 现有 `:80` 默认站点 —— 若只是占位 404 页（宝塔为 `/www/server/nginx/html/index.html`）可以临时新增 `listen 80; server_name <公网IP>;` 接管，但**这是临时手段，交付前要还原**：`:80` 是全机共享入口，接管后 IP:80 不再展示它本来服务的东西，用户下次报「某站点打不开了」时第一个嫌疑就是这次改动。用户指定了别的端口（5277 之类）时更不要占 80 —— 直接独立端口 + 让用户放行。还原方式：删该 conf + `nginx -t && systemctl reload nginx`，并用 `curl -H 'Host: <公网IP>' http://127.0.0.1/` 确认回到原内容。

## 6. 冒烟测试（跑通，不是看 200）

- 登录：验证码 + RSA/加密口令的站点要写脚本复现整条链路，不要靠手点浏览器。做法见 `references/laravel-legacy-runtime.md`。
- 核心写操作：POST 一条真实业务数据，然后回库查行数与状态字段。
- 导出类接口：必须看到文件流（`PK` 开头即 xlsx/docx），只看 200 会把「返回错误 JSON」当成成功。
- 把全部 GET 端点扫一遍，非 200 的逐条给原因（缺模型、缺表、依赖硬件都算原因，但要说清是代码残缺还是环境问题）。
- **报 `Class 'App\Models\Xxx' not found` 时先 `git log --all --oneline -- '*Xxx*'` 与 `git ls-tree -r --all | grep`**：模型若压根不在任何提交里、而控制器同时引用一堆业务上不相干的模型（声乐/器乐/舞蹈/书法这类），这是从别的项目拷过来的死代码，属**交付包残缺**，不是环境问题。不要为了让它返回 200 自行新建一个模型——那是替作者造业务逻辑。正确做法：报出接口名 + 缺失类清单 + 「前端 dist 里搜不到对该接口的调用」（`grep -l '<接口路径>' public/*/*.js`），结论写「界面不受影响，是否需要清死代码等你发话」。

## 7. 交付：证据 + 边界

- **证明产物来源**：`sha256sum` 服务端返回的 HTML 与包内 `index.html` 比对；`diff -rq` 比目录；改过 js 的做字节级 diff，说明「只改了一处 N 字节」。用户问「是不是按 dist 部署的」时这些就是答案。
- **外网可达性必须外部验证**：本机 `curl http://<公网IP>` 会被 NAT 回环挡成超时，不能据此说「外网不通」。用外部探针（check-host.net 两步：`/check-http?host=...` 取 `request_id`，再 `/check-result/<id>`），它能给出多国节点的具体状态码。结果就绪前每个节点都是 `null`，按 5s 间隔轮询几次；隔太久再取会过期变 `null`，重新发一次请求就行。判断「新版本已对外生效」时探**带新 hash 的资源 URL**，而不是首页（首页可能被缓存）。
- 顺手探一下应用端口本身（`check-tcp?host=<IP>%3A<端口>`）：TCP 能握手就说明 gunicorn 直连公网、绕过了 nginx 与安全组预期，写进风险段。
- 报告分三块：改动清单（文件:行 + 行为）、已验证（带数字）、未验证/风险（EOL 框架、明文 HTTP、硬编码密钥一律写 [REDACTED]、真实数据未导入）。
- 在部署目录写 `DEPLOY.md`：路径、服务、账号位置（不写明文口令）、回滚方式、常用命令。
- 报告里的口令只出现一次并提示上线前改掉；密钥、token 一律 [REDACTED]，不复述。

## 8. 已上线站点的更新（宝塔面板 + git）

- 先摸清「谁在管这台机器」：面板托管时站点配置在 `/www/server/panel/vhost/nginx/*.conf`，`nginx -T` 是唯一可信的站点清单；面板自己的站点库可能是空的，别据此断言「没有站点」。
- **先判定「要不要部署」再动手**：用户说「拉取代码部署」时线上未必旧。后端比 `git rev-parse HEAD^{tree}` 与远端分支 tree（相等即代码已最新）；前端比服务端返回的 `index.html` 与本地 `dist/index.html` 的 `sha256sum`（相等即产物已上线）；进程启动时间晚于目标提交就不用停起。先把这三个数打出来，避免为同一份代码白重启一次。
- 更新路径按优先级：服务器上 `git fetch` + `reset --hard origin/<branch>`（可在运行目录直接做，未跟踪配置不受影响）> 本机构建后只传产物 > 面板文件管理器上传整包。整包上传排最后，因为面板会改名甚至清空同名目录。
- 运行目录属主是 `www`、而 origin 配成 `https://` 时，`sudo -u www git fetch` 必然报 `could not read Username for 'https://…'`（无凭证、非交互）。不要改 remote、不要改目录属主；用 ubuntu 侧的 SSH 克隆拉，再**bundle 中转**给 www：
  ```bash
  git -C ~/work/<p>/<repo> fetch --all --prune
  git -C ~/work/<p>/<repo> bundle create /tmp/sync.bundle --all
  chmod 644 /tmp/sync.bundle
  sudo -u www git -c safe.directory=<app> -C <app> fetch /tmp/sync.bundle refs/remotes/origin/main:refs/remotes/origin/main
  sudo -u www git -c safe.directory=<app> -C <app> reset --hard origin/main
  ```
  三条约束：bundle 必须 `--all`（`bundle create x origin/main` 生成的 ref 名对不上，fetch 时报 `couldn't find remote ref refs/heads/main`）；**source ref 必须是 `refs/remotes/origin/main`，不能写 `refs/heads/main`**——本地克隆的 `main` 分支只有在被 checkout/快进过时才新，`--all` 打出的 `refs/heads/main` 常常停在旧提交，fetch 完 reset 会静默退回旧版本且不报错，`git bundle list-heads /tmp/sync.bundle` 能一眼看出两个 ref 指向不同 sha；只 `git update-ref refs/remotes/origin/main <sha>` 不行——线上克隆里没有这些对象，ref 会指向不存在的 commit。`-c safe.directory` 只跳过属主校验，绕不过目录读权限：www 读不到源路径时才必须 bundle；能读（本机 `/home/ubuntu` 为 711、仓库目录 775）就直接走下一条的 file fetch，省一步。用完删 bundle。
- 变体（更省事）：www 对 ubuntu 家目录可遍历（`/home/ubuntu` 为 `drwxr-x--x`、仓库目录 775）时不必 bundle，把 `remote.origin.url` 临时指向 ubuntu 侧克隆走 file transport 即可：`sudo -n cp -a $APP/.git/config /tmp/<app>_git_config.bak` → `sudo -n -u www git config --global --add safe.directory $SRC/.git`（`dubious ownership` 报的是**源**仓库，不是应用目录）→ `sudo -n -u www git -C $APP config remote.origin.url $SRC` → 跑部署脚本 → url 改回原值、`--unset-all safe.directory` → `diff` 备份确认 config 逐字一致。前提与 bundle 相同：执行前先 `git -C $SRC reset --hard origin/<branch>`，源克隆的 `refs/heads/main` 新鲜了线上才不会静默退回旧提交；第一条 fetch 出来的 commit 比远端旧，就是这一步没做。
- 线上已有 `deploy_*.sh` 时**跑脚本**，不要手工重放它的步骤：flock 互斥、依赖 hash stamp、dist 备份与首页/入口 JS 校验都在脚本里，手工重放等于每次重造且丢掉这些保护；把临时改动放在脚本外面（remote url、safe.directory），脚本本体一个字不改。
- 别信文档里的「推送即部署」：先 `systemctl is-active <hook 服务>`，inactive 就是推送不会触发任何部署，本次得手工跑脚本，报告里点明这条链路已停。
- 后端更新四步固定顺序：拉代码 → 依赖（锁文件 hash 变了才装）→ `migrate` + `collectstatic` → **先停旧进程再起新进程**。宝塔的 `*_gunicorn.sh` 只负责拉起，直接跑会端口冲突；只 kill 不拉起就是停服。两步分开执行，每步之后核对 `ss -tlnp` 与 `/api/health`。
- 前端是纯静态站：构建 → 备份旧目录 → `rsync -a --delete` → `chown www:www` → 校验首页与入口 JS 都 200。**先构建后替换**，构建失败就一个字都不动线上。
- 依赖不要装进正在被运行进程使用的 venv：包被替换的窗口期线上会瞬时 500。要么先停服务，要么装完立刻重启。
- 重建被清空的运行目录时，顺序是：`git clone` 到临时目录 → rsync 进原位 → 补回未跟踪配置（`.env`、`gunicorn_conf.py`、settings/urls 覆盖文件）→ 重建 venv → migrate/collectstatic → 重启。缺任何一项，重启即挂。
- 前端构建失败先分辨是环境问题还是**仓库 HEAD 本身编译不过**：`git log --oneline -- <缺失路径>` 与 `git ls-tree -r --name-only <上一个提交> | grep <模块名>`，常见是最近提交删了文件但组件还在 import。确认后可从上一版 `git checkout <prev> -- <路径>` 本地补回再构建，但交付里必须写明「产物与仓库 HEAD 有 N 个文件的差异」，并问要不要合回仓库（不自行推送）。
- 用户嫌包大传不上去时，直接给两个可直接上传的 zip（前端 dist、后端 `git archive` 源码包），并说明「运行目录几百 MB 里 99% 是 venv 与 .git」，而不是让对方去调面板限制。
- 细节：`references/baota-panel-operations.md`。

### 8.1 「网站打不开了」= 先定位入口，再决定修不修

用户报某个站打不开时，默认假设是「入口漂移」而不是「服务故障」——这台机器上站点换过端口（80 → 6001 之类），旧地址只剩默认页或跳转，用户的书签失效。按这个顺序查，全程只读：

1. `sudo nginx -T | grep -nE 'listen |server_name'` 列出真实 server 块，确认目标站现在 listen 哪个端口。
2. 按该端口带 Host 头 curl：`curl -s -o /dev/null -w '%{http_code}\n' -H 'Host: <IP>:<PORT>' http://127.0.0.1:<PORT>/`，再看 `/api/health` 与进程（`pgrep -af <名>`、`stat -c %y /proc/<pid>`）。
3. 查运行记录里的入口：`/www/wwwroot/DEPLOY-*.md`、`~/work/<proj>/DEPLOY.md` 写的「对外入口」是哪一行；vhost 目录里该站 conf 是否被挪进了 `~/.hermes/backups/*` 或改名 `.bak`。
4. 外部探针确认公网侧（`check-http`），别用本机 curl 公网 IP。

结论若是「服务活着、入口变了」，最小修复是给**旧入口加 301**（单独一个 `server { listen 80; server_name <IP>; return 301 http://<IP>:<PORT>$request_uri; }`，删文件即还原），不要把旧 vhost 整体搬回去——那会再次改写共享端口，把「临时入口」变成事实上的主站。报告里写清：服务没挂、是入口变了、加了什么跳转、怎么撤。

### 8.2 线上报错先分清「代码没上」和「配置没改」

代码默认值改了不等于线上生效：settings 用 `os.getenv` + `load_dotenv(运行目录/.env)`，而 `.env` 在 git 外、由运维维护，旧值会一直压过新默认值。默认值类改动（密码策略、阈值、开关）上线后，必须在**部署目录的 venv** 里加载真实 settings 打印实际值，而不是读仓库默认：

```bash
sudo -n -u www env DJANGO_SETTINGS_MODULE=<settings> <app>/.venv/bin/python -c "import django;django.setup();from django.conf import settings;print(settings.<KEY>)"
```

- 顺手调一下业务校验函数（如 `check_password_strength('abcdefg1')`）能逐字复现用户看到的文案，比读代码推断更快定案。
- 典型形态：仓库 `.env.example` 已是新口径，线上 `.env` 还是旧模板（mtime 早于本次改动）。只改 `.env` 后要重启进程（import 时读取），刷新页面无效。
- 先核实部署形态再照抄修复步骤：`command -v docker`、`command -v 1pctl`、`pgrep -af gunicorn`。文档写「1Panel 容器」不代表这台机器是容器；宝塔机改的是 `.env` 文件，`docker exec` 根本跑不了。
- 判断报错是否真出自这台实例：按状态码扫 access log（`sudo awk '$9==422' <access.log>`）。命中 0 条、同接口却有 200 记录，说明用户看到的是别的环境（另一台实例、本地起服务、旧缓存），别在错误的环境上改配置。
- 别人（或 AI）给的 `文件:行号` 结论要先验版本：`git log --oneline -- <file>` 与 `git merge-base --is-ancestor <fix-commit> <deployed-commit>` 判断修复是否已上线；前端要 grep 线上构建产物（`dist/assets/*.js`）里的文案，源码对不代表发布产物对。行号对得上旧提交、结论已过时，是高频误判。

### 8.3 用户直接发新版源码包覆盖既有部署（无 git）

站点已上线、用户丢来一个「源码-YYYYMMDD.zip」说「重新部署」，走的不是 git 而是整包覆盖。顺序固定，第 3 步是关键：

1. **比 hash 定范围**，不要凭文件名猜：解包后逐文件对线上 `sha256sum`，输出 CHANGED / NEW / 「线上有但包里没有」三张单。线上独有的应该是 `data.db*`、`.env`、`admin-token.txt`、`uploads/`、`backups/` 这类运行时文件——出现其他线上文件说明新包缺件，先问再加。
2. **备份两样**：`tar czf backups/src-before-$TS.tar.gz <部署目录>/<源码目录>` + `sqlite3 <db> ".backup backups/data-before-$TS.db"`。用 `.backup` 不要 `cp`（WAL 库 `cp` 出来的是半截）。备份落在部署目录的 `backups/`，不是 scratch。
3. **在生产库快照上预演迁移**（迁移是整套里唯一不可逆的一步）：把快照复制一份，用**新代码** + `PORT=8099 DB_FILE=<快照副本> UPLOAD_DIR=<临时目录> ADMIN_TOKEN=<测试值>` 起第二个进程，确认：启动日志无迁移报错、新表结构正确、原有业务行数没少、核心流程（注册/登录/查询/写入/后台接口）真能跑。看 diff 发现认证方式、表结构或接口有变时必须做这步。
4. **只搬代码，运行时状态全部 exclude**：
   ```bash
   rsync -a --exclude 'server/data.db*' --exclude 'server/.env' --exclude 'server/admin-token.txt' \
     --exclude 'server/uploads/' --exclude 'server/backups/' <新包>/ <线上源码目录>/
   ```
   包通常不含这些文件，exclude 是保险；覆盖前先 `ls -l` 记下 `data.db`/`.env`/token 的 mtime，覆盖后复查没变。
5. **重启 + 三层验证**：`systemctl restart` 后依次验 (a) 本地 `/api/health`（看版本与 auth 字段）、(b) 经 nginx 端口逐路径验码（页面 200、`/server/*.db`、token、README 必须 404）、(c) 生产库 `.schema` 与行数、(d) 包内 `index.html` 的 sha256 与服务端返回的比。再补一枪错误凭据登录（应 401）与伪造 `Origin` 的 POST（应 403）。
6. **更新 `DEPLOY.md`**：包名与日期、迁移影响（哪张表被重建、原有多少行）、备份路径、认证方式是否变了、包内测试脚本是否还适用。旧的「要配 SMTP 才能登录」之类的段落是**改掉而不是追加**——留着会让下次照旧走错路。

- 包里的 `tests/` 常常停留在上一代流程（认证从验证码换成密码、充值接口删了，用例却没同步全红）。跑不通不等于部署错，但也不能拿它当「已验证」；改为对真实接口断言，并在报告的「未解决」里写明本版没有有效自动回归测试。
- 新版可能把某个接口整个删掉（如模拟充值返 404），前端/说明书仍引用它：删接口类改动要扫一遍前端 `grep -r <路径>`，确认没有硬依赖再交付。

## 9. 推送即部署（可选自动化）

- 只在用户明确要求时搭建；链路、hook 契约、脚本骨架、停用方式见 `references/git-push-autodeploy.md`。
- 每条自动化都要留手动入口（`bash deploy_x.sh manual`）；用户改主意要撤时，**同时**停 hook 服务、删 nginx 上的触发路由、reload，别留会自己触发的半套。
- webhook 的 nginx 路由必须挂在长期保留的站点上；清理站点那一步就要一并处理，改完配置一定 `nginx -t && reload` 并 curl 一次入口验状态码。

## Pitfalls

- 老 PG 用新版参数名：9.2 及更早是 `unix_socket_directory`（单数），写成 `unix_socket_directories` 时服务直接不启，日志只有 `unrecognized configuration parameter`；改对后 `startup.log` 里旧报错仍在（追加写），判定状态只能用 `pg_ctl status` + 一次 `select version()`。
- 放行了 ufw 就宣布对外可用，或反之把本机 curl 超时一律归给云安全组：先 `sudo ufw status | grep <端口>` 分开两层——端口不在列表里就是本机防火墙挡的，`ufw allow` 后同一条 curl 转 200 即说明云侧本来就通。端口已在列表、进程也在监听却仍超时时，看规则命中计数 `sudo iptables -L ufw-user-input -v -n | grep dpt:<端口>`：计数恒为 `0 0` 说明包根本没到本机（云安全组/上游丢弃），计数在涨才是本机的问题。要钉死证据就 `sudo tcpdump -ni any 'tcp port <端口>'` 对照一个已知通的端口——通的能抓到来回 SYN，不通的只有出站 SYN 在重传。这一比对不需要外网探针，也不用等用户去控制台。
- 建账号身份时以 migration 字段注释为唯一依据：后端注释往往只列了早期几个取值（1-4），前端用户管理页的 `el-option` 才是全集（本例多出 5/6/7 三种赛事审核账号）。照注释建完，用户拿到的账号会漏角色。

- 把 scratch 当工作目录，隔天文件被清，只能让用户重发。
- 部署完不算 hash，等用户质疑「是不是按 dist 部署」才回头找证据。
- 用户追问「后端有没有要求固定版本」才去读 `composer.json`；一开始就读，并把硬约束/自选版本分开写进报告。
- 只验 127.0.0.1 就宣布上线；公网打不开时先分清是 HTTPS 自动升级、云安全组、还是应用报错，再动手改代码。
- 把「接口返回 200」当成功能可用；导出、写操作都要看内容与库里的行。
- 写接口的冒烟用例**先读处理器代码取真实参数名**再用：自建后端的网关常是 `{table, mode, data, filters}` 这种形态，按 REST 习惯猜成 `{action, values}` 时，未知字段被忽略、`mode` 回退成 `select`，返回的是一整张列表——看着 200、JSON 也正常，实际一行都没写。判定写成功只认**行数/计数变化**（后台 overview 或直接查库），不认响应体形状。同理登录令牌字段名（`access_token` vs `token`）、管理接口主键字段（`id` vs `ticket_id`）都要从代码或前端调用处取。
- 公开部署里复述密钥与口令原文。
- 在面板文件管理器里上传/解压同名目录：原目录被改名 `<name>_<YYYYMMDDHHMMSS>.bak`，删除操作则直接清空。目录空了 gunicorn 仍照常答 200（代码已在内存），此时**先别重启**，按第 8 节的顺序重建并补回未跟踪配置。
- 把「停服务」和「起服务」写进一条命令：命令被守卫或超时截断时可能只执行了前半段，服务就停在中间。停、起分成两次调用，每次之后核对真实状态。
- 只看目录内容就断定配置丢了，或反过来没先 `git status --porcelain` 把未跟踪文件列全就覆盖目录——这两种都会让「重启即挂」。
- 给用户面板/webhook 操作时只给命令不给点击路径（结果就是「我不知道怎么配」「找不到那个菜单」）：写清菜单层级、每个字段填什么、哪些留空、点完看什么返回；并在同一段里说明做完后你验证什么。
- `nginx -T` 输出的行号是多个 conf 拼接后的行号，直接 `sed -n '<行号>,<行号>p' <vhost文件>` 会拿到空内容。定位站点用 `sudo grep -rl '<端口或域名>' /www/server/panel/vhost/nginx/` 找文件，需要整段时用 `sudo nginx -T | awk '/listen <端口>;/,/^}/'`。
- 本地克隆里状态是 `A`（已 `git add` 未 commit）的文件会被 `reset --hard` 直接抹掉。动手前 `git log --all --oneline -- <路径>` 确认内容在历史里有，并确认目标提交已不再 import 它们，再 reset；否则先 stash 或另存。
- 停/起进程按 pid 文件或 `pgrep` 取到的 PID `kill -TERM <pid>`。**不要 `pkill -f <模式>`**：终端的 bash 包装层把整条命令写在自己的命令行里，模式自匹配会把自己 SIGTERM 掉（返回 -15、无任何输出），看起来像命令「莫名失败」。
- 一次性脚本里生成口令/密钥不要写无上限的 `while True`：必须加「最多 N 次尝试」并在超限时报错退出，且用**应用自己的校验函数**验证而不是按文档猜规则。校验不过时死循环不打印任何东西，唯一现象是命令一直不返回、用户只看到沉默。
- 应用侧一次性脚本（建号、批量改密、数据修补）用 `sudo -n -u www env PYTHONPATH=<app> DJANGO_SETTINGS_MODULE=<settings> <app>/.venv/bin/python -u -c "..."` 跑；`python -u` + 每步 `flush=True` 才能看到卡在哪一步。`manage.py shell < script.py` 形式不可靠（可能无输出且一直不返回）。
- 清理属于 `www` 的残留进程必须 `sudo kill -9 <pid>`：以 ubuntu 身份 `kill` 会因 EPERM **静默失败**，`ps` 里进程照样在，连续几次「杀了还在」会误判成进程自愈。杀前 `sudo ps -o pid,user,stat,cmd -p <pid>` 看属主与 `R/S` 状态，杀后同一条命令复查计数为 0。
- 干预生产库/账号这类破坏性操作时，中途卡住要么立刻定位要么立刻报状态：用户在等结果，长时间的静默会被当成失联。
- 查进程启动时间不要写成含服务名的长命令 `ps … gunicorn …`（会被终端守卫判成「启动长驻服务」而拦下），用 `stat -c %y /proc/<pid>` 或 `pgrep -af <名>` 单独一条。
- 用 `unzip` 解用户发来的 zip 会把中文文件名解成乱码（本机 locale 非 UTF-8）：用 `python3` 的 `zipfile` 解。**Windows 打的包还有一层坑：条目名用 `\` 当分隔符**，`extractall` 会生成字面名为 `dir\file.js` 的单个文件（`find` 里看得到反斜杠），后续 rsync/路径判断全错。逐条解包并先把反斜杠换成 `/` 再落盘：
  ```python
  for i in z.infolist():
      p = dst / i.filename.replace('\\', '/')
      p.parent.mkdir(parents=True, exist_ok=True)
      p.write_bytes(z.read(i))
  ```
  解完用 `search_files (target='files')` 数一遍文件数与大小，对不上再往下走。
- 终端会话的 cwd 可能指向已被删除的目录，症状是**每条** `cd … && …` 都报 `cd: …: No such file or directory`（连 `cd /home/ubuntu` 也失败）。这不是目录不存在，是会话状态坏了：改用 `workdir=<绝对路径>` 参数跑命令，别去重建那个路径。
- 换端口、换反代后只测 GET 就宣布可用：非 80/443 端口下应用的 Origin/同源校验会让所有 POST 403（见 5.1 的 `Host` 坑），必须单独打一次带 `Origin` 的写请求。
- 用户报「打不开了」就直接重启/重建服务：先按 8.1 确认服务是否真的挂了、用户访问的是哪个入口。多数情况是入口漂移，重启只会制造一次真实的 502。
- **主机重启后站点全 502，先查 `uptime` 和 Redis，再查应用**：本机应用（Django）以 `REDIS_REQUIRED=True` 启动，Redis 起不来就直接退出，日志只有一行「REDIS_REQUIRED=True 但 Redis 不可用」，容易被误读成应用自身故障。且本机多个站点后端没有开机自启（`:7725` 用自备 `ctl_7725.sh`、`:6001` 由宝塔拉起），重启后页面能开、接口全 502 是常态。判据：`systemctl is-active redis-server` + `uptime` + `pgrep -af` 三件事一起看，别只重启 nginx。
- **redis-server 起不来且报 `libjemalloc.so.2: failed to map segment from shared object`**：不是内存不足。本机 `/usr/local/lib` 下有一份源码编译的 jemalloc（2026-11-14 装入），ldconfig 后排在 `/lib/x86_64-linux-gnu` 之前被优先解析，而上游 unit 的 `NoExecPaths=/ + ExecPaths=/usr/bin/redis-server /usr/lib /lib` 不放行 `/usr/local/lib`，于是 status=127、重启 5 次后放弃。定位：`ldd /usr/bin/redis-server | grep jemalloc` 看真实解析路径，再用 `systemd-run --wait --pipe --uid=redis --property=NoExecPaths=/ --property=ExecPaths=... redis-server --version` 逐个属性二分。修复用 drop-in 补 `ExecPaths=/usr/local/lib`（`/etc/systemd/system/redis-server.service.d/10-local-jemalloc-path.conf`），保留其余沙箱设置；不要为省事直接删 `/usr/local/lib/libjemalloc.so.2`。
- 改了代码默认值就宣布修复：线上 `.env` 覆盖优先级更高，按 §8.2 在部署 venv 里打印实际 settings，并用真实报错文案复现一次再下结论。
- 项目自带测试套件（含写库、传图的用例）要在**临时实例**上跑：独立 `PORT` + `DB_FILE` + `UPLOAD_DIR` + `ADMIN_TOKEN` 起第二个进程，跑完 `kill` 并删临时库；指着线上实例跑等于把测试数据写进正式库。
- 为了给 www 跨过属主校验往它的全局 config 加了 `safe.directory` 就收工：这条会一直生效，后续所有 www 发起的 git 命令都跨过校验。还原后必须 `sudo -n -u www git config --global --list | wc -l` 归零，并 `diff` 备份证明 `.git/config` 逐字回到原样——「改回来了」要拿字节比对说，不是凭记性。
- 验证后端新功能上线只靠健康检查和前端 hash 变化：按功能名猜接口路径（`/api/publicity` 这类）只会拿到 Django 404 的 HTML。真实路径从 `config/urls.py` 的 `add_router(...)` 加对应 `api/*.py` 里的 `@router.get(...)` 取，再对返回体断言新增字段（如 `photo_url`）出现；OpenAPI 文档在本机常被关掉，`/api/openapi.json` 404 不代表接口有问题。

## References

- `references/laravel-legacy-runtime.md` — 老 Laravel 在本机跑起来：PHP 7.4、Composer 2 拦包、dotenv/MySQL 坑、Redis 前缀、RSA 登录冒烟脚本。
- `references/legacy-postgres-from-source.md` — 源码装老 PostgreSQL（9.2 这类）：镜像取包、CFLAGS 必带项、initdb/端口/socket 参数名、trust→md5 切认证、客户端兼容与开机自启缺口、用户要远程连库时的开端口全套（含客户端关 SSL）。
- `references/spa-under-subpath.md` — 子路径部署 SPA：路由模式判断、Caddy 配置、`handle_path` 的 REQUEST_URI 坑、产物里写死的接口 origin（登录无反应）+ 同源化与换 hash 破缓存、无头浏览器验证。
- `references/baota-panel-operations.md` — 宝塔托管站点：站点/端口清点、Python 项目重启与 pid、未跟踪配置清单、上传大小限制与整包/源码包取舍、面板覆盖目录的破坏性行为、入口漂移（「打不开了」）排查表与 301 复旧入口。
- `references/git-push-autodeploy.md` — push 即部署：Gitee webhook → nginx → hook → 脚本的契约与骨架，前后端脚本要点、停用与回退手动。
- `references/database-reset.md` — 删库重建 + 初始化管理员：确认口径、备份与备份有效性判定、断连删库、migrate、建号、登录冒烟、回滚。

## Templates

- `templates/systemd-node-service.service` — 单进程自建后端（Node）的 systemd 单元：User/WorkingDirectory/ExecStart、`Restart=always`、日志 `append:` 到部署目录。
- `templates/nginx-proxy-vhost.conf` — 无域名时按公网 IP 接管 80 的 vhost：全路径反代 + `X-Forwarded-For` + 安全头 + 20m 上传上限。

# 宝塔（BaoTa）托管站点的部署与更新

适用：站点和 nginx 都由宝塔面板接管，既要改配置、又要不把线上弄挂。

## 1. 站点清单与归属

```bash
sudo nginx -T | grep -n "configuration file\|listen \|server_name\|root " | head -60
sudo ss -tlnp | grep -E ':(80|443)\b'
ls /www/server/panel/vhost/nginx/            # 站点 conf
ls /www/server/panel/vhost/rewrite/          # 伪静态/自定义 location
```

- 面板自己的站点库可能为空（站是手工加的），`nginx -T` 才准。
- 同一份代码被多个 vhost 反代（HTTP/HTTPS/不同端口）时，删其中一个入口不影响另一个；验证时分别 curl。
- 删站点 = 删对应 conf **以及** `extension/<name>/`、`rewrite/<name>.conf`、`well-known/<name>.conf`，然后 `nginx -t && systemctl reload nginx`。

## 2. 宝塔 Python 项目（gunicorn）

| 项 | 位置 |
|---|---|
| 启动脚本 | `/www/server/python_project/vhost/scripts/<name>_gunicorn.sh` |
| pid | `/www/server/python_project/vhost/pids/<name>.pid`（项目内 `gunicorn.pid` 是 gunicorn 自己写的） |
| 注入环境 | `/www/server/python_project/vhost/env/<name>.env`（通常只有 `DJANGO_SETTINGS_MODULE`） |
| 日志 | `/www/wwwlogs/python/<name>/gunicorn_error.log` |

规则：

- 启动脚本只 **拉起**（nohup），不会杀旧进程。直接跑会端口冲突；只 kill 不拉起就是停服。
- 重启优先用面板「网站 → Python项目 → 重启」。命令行等价物必须分两条执行，中间确认端口已释放：
  `sudo kill -TERM "$(tr -d '\n' < …/pids/<name>.pid)"` → 等 3s → `sudo bash …/scripts/<name>_gunicorn.sh`
- 面板不会恢复被清空的代码目录：进程还在跑时站点看起来正常，一重启就 500/502。

## 3. 未跟踪但必需的本地文件

在运行目录执行 `git status --porcelain`，把 `??` 的文件全部当成「丢了就起不来」处理，典型是：

- `.env`（数据库口令、SECRET_KEY、ALLOWED_HOSTS、Redis）
- `gunicorn_conf.py`（bind、workers、pidfile、日志路径、user `www`）
- settings 覆盖文件（如 `config/settings/deploy_http.py`：关 `SECURE_SSL_REDIRECT`、放开 `127.0.0.1`、指定 ROOT_URLCONF）
- urls 覆盖文件（给 `8003` 直连补 `/media/` 兜底与欢迎页）

`reset --hard` / `checkout -B` 不会碰它们，但目录一旦被清空就全没了。重建顺序见 SKILL.md 第 8 节；缺口令只能向用户要，不要猜。

## 4. 上传大小与包形态

- 面板上传受 nginx `client_max_body_size` 限制（常见 `50m`，在 `/www/server/nginx/conf/nginx.conf`）。
- 先看包里到底什么大：`du -sh {.git,.venv,media,staticfiles}`。运行目录几百 MB 通常是 `.venv` + `.git` + 静态收集物，**纯源码只有几 MB**。
- 三种传法按优先级：① 服务器上 git 拉取；② 只传源码/产物 zip（排除 `.venv`、`.git`、`staticfiles`、`media`、`node_modules`，后端源码可压到 1MB 以内）；③ 调大 `client_max_body_size` 后传整包。
- 产物包用 `git archive --format=zip -o x.zip <ref>` 生成，天然不含 `.git` 与未跟踪文件，体积极小且可复现。

## 5. 面板文件管理器的破坏性行为

- 上传/解压到已存在的目录：原目录被改名 `<name>_<YYYYMMDDHHMMSS>.bak`，新内容到原名；多个 `.bak` 目录堆积就是发生过覆盖的信号。
- 删除操作直接清空目录内容、保留目录本身（属主仍是 `www`）：`du` 只剩 4.0K 时就是这个情形。
- 判断站点真死还是假活：`curl /api/health` 200 但目录为空 = 进程靠内存活着，**任何重启都会彻底挂**。此时第一动作是按 git 重建，不是重启。
- 用户正在面板里操作时，不要同时对同一目录做写操作（覆盖、删除、解压），两边会互相踩。

## 6. 静态站（前端 dist）更新

```bash
cd <前端仓库> && git fetch origin <branch> && git reset --hard origin/<branch>
npm run build            # 或 build:only，见 git-push-autodeploy.md 的类型检查取舍
sudo rsync -a --delete dist/ /www/wwwroot/<site>/<sub>/dist/
sudo chown -R www:www /www/wwwroot/<site>/<sub>/dist
```

- `--delete` 必加，否则旧 hash 资源越堆越多；替换前把旧 dist 复制成带时间戳的备份。
- 站点是根路径部署时，构建环境必须 `VITE_BASE=/` 且接口前缀与 vhost 的 `location /api/` 对齐；填成子路径会全站白屏（JS 404）。
- 校验三条：① `sha256sum <本地>dist/index.html` 与 `curl -s http://127.0.0.1:<端口>/ | sha256sum` 相等，证明线上跑的就是这次构建；② 从服务端返回的 index 里抽出全部 `/(assets/…|favicon.ico)` 逐个 curl 200（旧 hash 资源 404 属正常，但入口 JS/CSS 必须 200）；③ 深链随便取一条路由回 200 且 body 是 index.html。
- 旧 dist 里仍有引用但新 dist 已删的资源，浏览器缓存 index.html 的用户会瞬间 404：入口 html 要 `expires -1`/`no-cache`，带 hash 的资源才长缓存。

## 7. 常见 vhost 片段（Django + SPA）

```nginx
location / { try_files $uri $uri/ /index.html; }              # SPA history 回退
location /api/ { proxy_pass http://127.0.0.1:8003/api/; }      # 接口反代
```

后端若 `bind = 0.0.0.0:8003`，应用端口对公网直开、绕过 nginx；只留一个入口时应改成 `127.0.0.1:8003` 并在安全组关掉该端口。

## 8. 「拉取代码并部署」：先判定必要性，再选拉取通道

用户说「拉最新代码部署」时，线上常常已经是那版（上一轮刚发过）。先出三个数，再决定动作：

```bash
# 后端：线上 HEAD 与目标分支是否同一棵树
sudo -u www git -C <后端目录> rev-parse HEAD^{tree}
git -C ~/work/<proj>/<后端克隆> rev-parse origin/main^{tree}

# 前端：线上首页 vs 本地刚构建的 dist
sha256sum <前端仓库>/dist/index.html
curl -s http://127.0.0.1:<端口>/ | sha256sum

# 后端进程是否已加载目标提交
stat -c %y /proc/$(cat <后端目录>/gunicorn.pid)
sudo -u www git -C <后端目录> log -1 --format='%h %ad' --date=iso
```

- tree 相等 = 代码已是最新：只需 `migrate --noinput`（确认「No migrations to apply」）+ `collectstatic`，不必 pip、不必重置目录。
- 进程启动时间晚于该提交 = 已在跑这份代码，**不要重启**（本机内存紧张，重启窗口就是线上 502）。
- 前端 `sha256` 相等 = 产物已上线；不等才构建替换（先备份到 `dist_backup/<时间戳>/`，`diff -rq` 能给出「只换了几个 hash 文件」的证据）。

拉取通道（运行目录属主 `www`、origin 是 https 时）：

```bash
# 1) 在 ubuntu 侧 SSH 克隆里 fetch（deploy key）
GIT_SSH_COMMAND='ssh -i ~/.ssh/<deploy_key>' git -C ~/work/<proj>/<后端克隆> fetch --all --prune
# 2) 线上仓库补上远端 ref（对象已存在时 update-ref 即够）
sudo -u www git -C <后端目录> update-ref refs/remotes/origin/main <sha>
# 3) 确认后重置；未跟踪的 .env / gunicorn_conf.py / settings 覆盖文件不受影响
sudo -u www git -C <后端目录> reset --hard origin/main
```

- `sudo -u www git fetch /home/ubuntu/...` 走本地文件传输会被 safe.directory 属主校验挡住，报错是 `fatal: detected dubious ownership in repository at '/home/ubuntu/...'`，末尾还跟一句误导人的 `could not read from remote repository`。**校验对象是源仓库，不是应用目录**：`sudo -u www git config --global --add safe.directory <源仓库>/.git`（或对源路径用 `-c safe.directory=<源>/.git`）之后就能成功，前提是 www 能遍历源路径（`/home/ubuntu` 是 `drwx-x--x`，已知路径可进、仓库目录 775 可读）。这是拉新代码最省事的一条路，别因为第一眼报错就放弃；收尾必删该全局项并 `diff` 备份证明 `.git/config` 未变。
- `update-ref` 只在线上仓库已有该对象时才可用；「上次 fetch 是几天前」的场景对象不全，ref 会指向不存在的 commit，`reset --hard` 直接失败。要么 file fetch（上一条），要么按 SKILL.md 第 8 节 bundle 中转。
- 项目线上已经有 `deploy_*.sh`（本机贡嘎杯：`~/work/ggb_v2/deploy_frontend.sh` 管 6001 的 dist，`deploy_online.sh` 管 `/www/wwwroot/ggb_soccer_b` + gunicorn）就**直接跑脚本**，不要手工重放它的步骤：flock、依赖 hash stamp、dist 备份与校验、重启后健康检查都在脚本里；临时改动（remote url、safe.directory）放在脚本外面做，脚本本体不改。
- 线上 `git branch -vv` 显示的分支名可能很怪（例如本地分支就叫 `origin/LX`），别据此判断部署分支；以 `rev-parse HEAD` 的提交和 tree hash 为准。
- 后端仓库 `origin/main` 的 ref 可能是旧的（上次 fetch 的残留），比对前先更新 ref，否则 `diff HEAD origin/main` 会得出「差 100 多个文件」的假结论。

## 9. 入口漂移：「站点打不开了」的排查与最小修复

这台机器上的站点会换入口（同一个项目从 80 搬到 6001，或从隧道改成直连），旧地址随之只剩宝塔默认 404 页。用户报「打不开了」时按下面查，不要先重启：

```bash
# 1) 现有 server 块与该站到底 listen 哪
sudo nginx -T | grep -nE '^\s*(listen|server_name|root|proxy_pass)'
ls -la /www/server/panel/vhost/nginx/          # 哪些 conf 还在，哪些只剩 extension/ 与 rewrite/

# 2) 按端口带 Host 头验（必须带 :PORT，nginx 按 server_name+listen 选块）
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' -H 'Host: <IP>:<PORT>' http://127.0.0.1:<PORT>/
curl -s -H 'Host: <IP>:<PORT>' http://127.0.0.1:<PORT>/api/health
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' -H 'Host: <IP>:<PORT>' http://127.0.0.1:<PORT>/assets/<入口js>

# 3) 该站上一次真实流量是什么时候（判断是「刚挂」还是「早就换了入口」）
sudo ls -la /www/wwwlogs/ | grep -i '<站点名>'
sudo tail -5 /www/wwwlogs/<站点>.log

# 4) conf 是否被挪走：项目自己的备份区 + 面板默认页内容
sudo find ~/.hermes/backups /root /www/backup -name '*<站点名>*' -maxdepth 4 2>/dev/null
sudo cat /www/server/nginx/html/index.html        # 只是占位 404 页则说明 80 上没有真站
```

判定表：

| 现象 | 结论 | 动作 |
|---|---|---|
| 端口 curl 200 + 入口 JS 200 + `/api/health` ok + 外部节点 200 | 服务正常，入口变了 | 给旧入口加 301，别动原站 |
| 端口 curl 200 但 body 是宝塔默认页 / 框架安装页 | 该 server 块不承载此站 | 找真正 vhost；Django 的 `/` 返回「安装成功」页说明这是纯 API 后端，前端在别处 |
| curl 502/refused | 进程真的挂了 | 按第 2 节拉 gunicorn |
| 本机 200、外部节点超时 | 安全组/防火墙 | 让用户放行端口 |

旧入口 301（单独一个 conf，删除即还原，不碰原站）：

```nginx
server {
    listen 80;
    server_name <IP>;
    return 301 http://<IP>:<PORT>$request_uri;
}
```

```bash
sudo nginx -t && sudo systemctl reload nginx
curl -s -o /dev/null -w '%{http_code} -> %{redirect_url}\n' -H 'Host: <IP>' http://127.0.0.1/
curl -s -L -o /dev/null -w 'final %{http_code} %{url_effective}\n' -H 'Host: <IP>' http://127.0.0.1/
```

- 不要用「把旧 vhost 搬回去」当修复：那会把旧入口重新变成主站，再次改写共享端口，并在下一次换入口时重复同一个问题。
- 报告要分开写「服务状态」与「入口变化」：前者给/health 与进程证，后者给旧地址→新地址的跳转证据，并明确你没有重启后端。

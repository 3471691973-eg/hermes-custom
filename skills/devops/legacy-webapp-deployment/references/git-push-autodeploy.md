# push 即部署（Gitee webhook → nginx → hook → 脚本）

形态：仓库 push → 公网 `POST /deploy/<repo>`（nginx 只反代该前缀到 `127.0.0.1:8010`）→ hook 校验后后台拉起每仓库一个部署脚本。

## 1. hook 契约（这些细节决定 Gitee 侧能不能配通）

- 路径里的仓库名必须与 payload 一致：`repository.name` 或 `repository.path`（后者可能是 `owner/repo`，取最后一段，去掉 `.git`）。不一致就返回 `ignored`，否则随便一个仓库都能触发别的部署。
- 鉴权：Gitee 把「密码」放在 `X-Gitee-Token` 头（旧钩子在 payload 的 `password`），也接受 URL 上的 `?password=`。两种都接，用户配哪种都不会卡住；密码错返 403。
- 分支白名单键是 `ref`（`refs/heads/main`）。非白名单分支返回 **200 + `ignored: …`**，不要返 4xx——Gitee 会把失败当投递异常。
- 收到请求先回 200、再用 `subprocess.Popen(..., start_new_session=True)` 后台跑脚本：Gitee 推送后 5 秒内等不到响应就算失败，部署要十几秒。
- hook 只监听 `127.0.0.1`，公网入口由 nginx 提供；`GET /health` 给自己排障用。

## 2. nginx 片段

```nginx
location /deploy/ {
    proxy_pass http://127.0.0.1:8010;      # 不要加尾路径，要原样透传 /deploy/<repo>
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_read_timeout 30s;
    access_log /www/wwwlogs/<site>_deploy_hook.log;
}
```

- 这段必须挂在**会长期保留**的站点上。把它挂在即将删掉的 vhost 里，清理动作一执行链路就断，而且 Gitee 只会静默失败。
- 动过 nginx 配置后 `nginx -t && reload`，然后立刻 curl 一次：错误密码应答 403，说明路由通；404 说明 location 没生效。

## 3. 后端部署脚本骨架

```bash
set -uo pipefail
exec 9>"$HOME_DIR/.deploy_back.lock"; flock -n 9 || { log "已在运行"; exit 0; }
git fetch -q origin "$BRANCH" && git reset -q --hard "origin/$BRANCH"
# 依赖：requirements/pyproject 的汇总 hash 变了才 pip install
DJANGO_SETTINGS_MODULE=<deploy settings> .venv/bin/python manage.py migrate --noinput
DJANGO_SETTINGS_MODULE=<deploy settings> .venv/bin/python manage.py collectstatic --noinput
# 重启：pgrep 定位 master → TERM → 等 30s → 还在就 KILL → 跑宝塔启动脚本
# 健康检查：轮询 http://127.0.0.1:<port>/api/health 到 200
```

- pgrep/pkill 的模式必须锚定到解释器绝对路径（`^$APP/.venv/bin/python $APP/.venv/bin/gunicorn -c …`）。未锚定的 `-f` 会匹配到任何命令行含该字符串的进程，包括人工排障的 shell 和 pkill 自己。
- 以 `sudo -n -u www git/pip/django` 执行与站点属主一致的操作；仓库的 `.git/config` 里用 `core.sshCommand` 指向该用户的部署公钥。

## 4. 前端部署脚本骨架

```bash
git fetch -q origin "$BRANCH" && git reset -q --hard "origin/$BRANCH"
# package-lock.json hash 变了才 npm ci
# 写 .env.production.local：VITE_BASE=/ 、VITE_API_BASE_URL=/api（不入库，reset 不碰）
npm run build:only            # 跳过 vue-tsc：历史提交里类型检查常红，构建前不让它拦部署
sudo cp -a $WEB/. $BK/        # 备份旧 dist（留最近 5 份）
sudo rsync -a --delete dist/ $WEB/ && sudo chown -R www:www $WEB
# 校验：首页 200 + 入口 JS 200
```

- 先构建、后替换：构建失败时线上一个字不动，这是前端自动部署的底线。
- 脚本支持 `bash deploy_frontend.sh manual <sha>`：排障与回滚直接用第二个参数钉提交，别临时改脚本。

## 5. 停用与回退手动

```bash
sudo systemctl stop <hook>.service && sudo systemctl disable <hook>.service
# 删 vhost 里的 location /deploy/ → nginx -t && reload
```

脚本保留，手动跑一条等于走完全流程：`bash deploy_back.sh manual`、`bash deploy_frontend.sh manual`。比重新写一套快得多，也保留了 flock 互斥与失败即停。

## 6. 用户侧配置（Gitee）

1. 仓库页右上「管理」→ 左侧「WebHooks」→ 右上「添加 WebHook」。非仓库管理员看不到「管理」菜单，要先说清这一点。
2. URL 填整条（带 `?password=<secret>` 时 Gitee 的「密码」字段留空即可）；钩子只勾 **Push**；启用勾上。
3. 保存后点该条右侧「测试」，页面会显示 hook 的返回体（`deploying <repo> refs/heads/main` 即正确）。

这个界面对用户不熟时成本很高：找不到菜单就直接给「轮询兜底」选项（crontab 每几分钟比一次远端 head，变了就跑同一个脚本），别让整个交付卡在对方点菜单上。

# 删库重建 + 初始化管理员（在线库）

用于「删库迁移，创建一个管理员账号」这类请求：把业务库清空、从迁移文件重建、再补一个能登录的管理员。破坏性，库里数据全部丢失。

## 0. 先确认口径，再动手

- 动手前用一句话把**将要丢什么**量化（账号数、业务表行数、库大小）：`select count(*)` 几张主表 + `pg_size_pretty(pg_database_size(...))`。
- 一个 `clarify` 问清三件事：哪个库、是 drop 库还是只重建 schema、账号名。用户回一句「就是这个库」即可开工，不要自行推测是别的项目。
- 授权范围只覆盖被点名的那一个库；同主机上其他库一律不碰。

## 1. 停应用再备份

```bash
sudo kill -TERM "$(sudo tr -d '\n' < /www/server/python_project/vhost/pids/<proj>.pid)"
sleep 5; sudo ss -tln | grep -c ':<port>'      # 应为 0
export PGPASSWORD=$(sudo awk -F= '/^DB_PASSWORD=/{print $2}' <app>/.env)
pg_dump -h <host> -U <user> -Fc -d <db> -f ~/work/<p>/db_backup/<db>_$(date +%Y%m%d-%H%M).dump
```

- **备份大小不是有效性证据**：几 MB 的库压缩成自定义格式可能只有 100 多 KB。用内容判定：
  ```bash
  pg_restore -l <dump> | grep -c 'TABLE DATA'   # 应为业务表数量
  ```
- 停应用是必需前置：删库要求没有会话连着目标库，而运行中的 worker 会一直持有连接。

## 2. 删库建库

```bash
psql -h <host> -U <user> -d postgres \
  -tAc "select count(pg_terminate_backend(pid)) from pg_stat_activity where datname='<db>' and pid<>pg_backend_pid();"
psql -h <host> -U <user> -d postgres -c "drop database <db>;"
psql -h <host> -U <user> -d postgres -c "create database <db> owner <owner> encoding 'UTF8';"
```

- 必须连 `postgres` 库执行，不能连着目标库删目标库。
- 老版本 PG（9.x）没有 `DROP DATABASE … WITH (FORCE)`，断连那一步不能省。
- 建库显式写 `encoding 'UTF8'`，否则继承模板库编码，中文会出问题。
- 不想动库级设置时用等价方案：`drop schema public cascade; create schema public;`（`django_migrations` 一并清掉）。

## 3. 迁移与重启

```bash
sudo -u <appuser> sh -c "cd <app> && DJANGO_SETTINGS_MODULE=<settings> <app>/.venv/bin/python manage.py migrate --noinput"
sudo -u <appuser> sh -c "cd <app> && DJANGO_SETTINGS_MODULE=<settings> <app>/.venv/bin/python manage.py migrate --plan"   # 应为空
sudo bash /www/server/python_project/vhost/scripts/<proj>_gunicorn.sh
```

- 面板托管的 Python 项目常有守护/自启：停掉后可能被自动拉起，pid 会变。重启前后都用 `pid 文件内容 == pgrep 到的 master` 核对，别按旧 pid 判断服务状态。
- 迁移后核对数量，别只看「全绿」：`django_migrations` 条数应等于迁移文件总数，`auth_permission` 应被重建（Django 默认权限，量级约百条），`users` 应只有你即将建的那一个。一条 SQL 同时取三张表即可。
- **清库后必须冲掉应用缓存命名空间**：旧库留下的权限树、令牌、用户档案还在 redis 里，而新库会复用同样的 id，症状是登录后权限错乱或莫名 401。先 `redis-cli -n <db> dbsize` 看规模，确认该 db 只被本应用使用后 `flushdb`，再起应用。
- 健康检查要看到数据库与缓存两项都 ok，只看 HTTP 200 不够。

## 4. 建管理员账号

- 自定义 User 模型不要走 `manage.py createsuperuser` 的交互式问答（字段不在 `REQUIRED_FIELDS` 里，角色类字段会取默认值，往往建出「角色不对」的账号，例如落成普通业务角色而进不去后台）。用脚本显式写角色字段。
- 跑法：把脚本写成文件放 `/tmp`（`chmod 644`）再执行。两个原因：多行代码塞进 `sudo ... python -c "..."` 会被 sudo 的 shell 层层转义吃掉；`www` 对 `/home/ubuntu` 只有 `x` 权限，读不到用户目录下的脚本。脚本头部固定写成：
  ```python
  import os, sys, django
  sys.path.insert(0, "<app>")
  os.environ.setdefault("DJANGO_SETTINGS_MODULE", "<settings>")
  django.setup()
  from accounts.models import User
  ```
  ```bash
  sudo -u <appuser> env ADMIN_PW="$PW" <app>/.venv/bin/python /tmp/grant_admin.py
  ```
  口令经环境变量传入，不落盘、不进命令行参数（`ps` 可见）。别用 `manage.py shell < file.py`：本机实测它会 CPU 空转、进程停在 `R` 态、库里一条都没写、也不返回，唯一现象是「命令一直不动」。
- 口令必须按**应用实际生效的校验函数**生成（`check_password_strength` 之类），不要按文档里的规则猜：部署 settings 常覆盖默认值（例如文档写 2 类字符、部署配置要求 4 类），按旧规则生成会永远校验不过。生成循环必须设尝试上限。
- 建完打印 `id / username / role / user_type / check_password(明文)`，并**用真实登录接口验证**：`POST /api/auth/login` 拿到 token 才算完成。
- 账号名冲突时先删同名再建，别指望 upsert。

## 5. 回滚

```bash
# 停应用 → drop/create 空库 → 恢复 → 起服务
pg_restore -d <db> <dump>
```

迁移不会随之回滚；涉及破坏性 migration 之前先在本机库演练。备份文件保留到用户确认不再需要为止，别在收尾时清掉。

## 6. 收尾必须说明

- 备份路径与它包含什么（表数、行数）。
- 库内现有账号清单（此时往往只剩管理员）。
- 随库丢失但磁盘仍在的东西：`media/` 下的上传文件会变成「无附件」记录，需要用户决定是否补数据。
- 口令给一次，提示登录后自行修改。

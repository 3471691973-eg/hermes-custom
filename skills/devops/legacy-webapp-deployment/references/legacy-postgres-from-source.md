# 老 PostgreSQL（9.2/9.3/9.4 这类 EOL 版本）源码装到本机

典型触发：交付说明写死「数据库使用 pgsql 9.2.24」，而系统源只有 PG16。做法是**源码编译到 `/opt/pg<ver>` + 独立数据目录 + 独立端口**，完全不碰系统自带的 PG16 集群。

实测环境：Ubuntu 24.04、gcc 13.3、PG 9.2.24。

## 1. 取源码

`ftp.postgresql.org` 常慢到超时，阿里云镜像秒回（同路径结构）：

```bash
cd ~/build
curl -sSLO https://mirrors.aliyun.com/postgresql/source/v9.2.24/postgresql-9.2.24.tar.bz2
# 体积 16MB 左右；只有 2-3MB 就说明下了一半，删掉重下
tar xjf postgresql-9.2.24.tar.bz2
```

## 2. 编译（关键在 CFLAGS）

```bash
sudo apt-get install -y build-essential zlib1g-dev libreadline-dev bison flex
cd postgresql-9.2.24
CFLAGS="-O2 -fcommon -std=gnu89 -fno-strict-aliasing" \
  ./configure --prefix=/opt/pgsql-9.2 --with-zlib > /tmp/pg_configure.log 2>&1 \
  && make -j4 > /tmp/pg_make.log 2>&1 \
  && sudo make install > /tmp/pg_install.log 2>&1
```

- `-fcommon` 必带：GCC 10+ 默认 `-fno-common`，老源码大量重复 tentative definition 会链接失败。
- `-std=gnu89` 避开老代码在新 C 标准下的隐式声明/初始化报错。
- 9.x 的 configure 不默认开 SSL，不必为 OpenSSL 3 兼容额外关选项。
- 成功标志：`All of PostgreSQL successfully made. Ready to install.` + `PostgreSQL installation complete.`

## 3. initdb 与配置

```bash
sudo mkdir -p /opt/pg92data && sudo chown postgres:postgres /opt/pg92data
sudo -u postgres /opt/pgsql-9.2/bin/initdb -D /opt/pg92data -E UTF8 --locale=C.utf8 -U postgres
```

往 `postgresql.conf` 末尾追加（后出现的设置生效）：

```conf
port = 5433
listen_addresses = '127.0.0.1'
unix_socket_directory = '/opt/pg92data'
unix_socket_permissions = 0777
shared_buffers = 192MB
```

**最容易踩的坑：9.2 及更早的参数名是单数 `unix_socket_directory`。** 写成 PG 9.3+ 的 `unix_socket_directories` 时服务器直接拒绝启动，日志只有一行：

```
LOG:  unrecognized configuration parameter "unix_socket_directories"
FATAL:  configuration file "/opt/pg92data/postgresql.conf" contains errors
```

改对后 `pg_ctl start` 会成功，但 `startup.log` 里旧报错仍在（追加写），别拿 tail 日志判断状态——用 `pg_ctl -D <datadir> status` 加一条 `psql -h 127.0.0.1 -p <port> -c 'select version();'` 定论。

## 4. 建库建号 + 认证从 trust 切 md5

initdb 默认 host/local 全是 `trust`。先 trust 状态把账号建好、口令设上，再切 md5，避免「先切了认证但没有口令」导致连不进去：

```bash
sudo -u postgres /opt/pgsql-9.2/bin/psql -h 127.0.0.1 -p 5433 -U postgres \
  -c "CREATE ROLE app LOGIN PASSWORD '...' CREATEDB;"
sudo -u postgres /opt/pgsql-9.2/bin/psql -h 127.0.0.1 -p 5433 -U postgres \
  -c "CREATE DATABASE app_db OWNER app ENCODING 'UTF8';"

# 只改 host 行，local socket 保留 trust 便于管理
sudo -u postgres sed -i -E 's/^(host\s+all\s+all\s+(127\.0\.0\.1\/32|::1\/128)\s+)trust/\1md5/' /opt/pg92data/pg_hba.conf
sudo -u postgres /opt/pgsql-9.2/bin/pg_ctl -D /opt/pg92data reload
PGPASSWORD='...' /opt/pgsql-9.2/bin/psql -h 127.0.0.1 -p 5433 -U app -d app_db -c 'select current_user;'
```

**一条 `psql -c A -c B` 里同时建角色和建库不可靠**：曾出现整条只报 `ERROR: role "app" does not exist`、角色实际没建上（无 ON_ERROR_STOP 时也未必停在正确语句）。两条命令分开跑，各自看回显。

## 5. 客户端兼容

- 现代 libpq（PG16 的 `psql`、`php7.4-pgsql` 链的 libpq5）连 9.2 服务端没问题，实测可用，不必为客户端再降版本。
- Laravel 7 的默认 schema builder 在 9.2 上能跑完整套 `migrate`（只在 9.4+ 才有的 jsonb、9.5 的 `ON CONFLICT`、9.3 的 LATERAL、9.4 的 aggregate FILTER 都没被用到）。
- 承诺「能跑」之前先 `grep -rn 'DB::raw\|whereRaw\|DB::select(' app` 扫一遍原生 SQL，再顺手看迁移里有没有 `json`/`upsert`。

## 6. 交付时要讲清的两件事

- **没有开机自启**：源码装的实例只有 `pg_ctl`，机器重启后数据库不会自己起来（站点表现为接口全 500）。要么当场加 systemd 单元，要么在报告里列为待办并问用户要不要。
- **端口未对外**：`listen_addresses='127.0.0.1'` 是默认选择；用户要用 GUI 连库时再单独评估（开端口 + 改 hba + 口令强度），不要为了省事直接 listen `*`。

### 6.1 用户明确要求「在我电脑上看数据库」时的完整一套

改三处 + 交代一件用户必须自己做的事：

```bash
# 1) 监听全部地址（改完必须 restart，reload 不重读 listen_addresses）
sudo -u postgres sed -i "s/^listen_addresses = '127.0.0.1'/listen_addresses = '*'/" /opt/pg92data/postgresql.conf
# 2) 放行远程 md5（local socket 保持 trust 便于管理）
printf 'host all all 0.0.0.0/0 md5\nhost all all ::/0 md5\n' | sudo -u postgres tee -a /opt/pg92data/pg_hba.conf
sudo -u postgres /opt/pgsql-9.2/bin/pg_ctl -D /opt/pg92data restart -m fast -l /opt/pg92data/startup.log
# 3) 本机防火墙
sudo ufw allow 5433/tcp
```

- 剩下的是**云安全组**：这是唯一你改不了的一层，必须写成用户可执行的步骤（CVM → 安全组 → 入方向 → TCP:<端口>，源 `0.0.0.0/0` 或用户出口 IP `/32`），并说明加完你从公网侧再验一遍。判定「是否卡在安全组」用 SKILL.md 里 `ufw-user-input` 计数 + `tcpdump` 对照，不要用本机 curl 公网 IP 下结论。
- **客户端要关 SSL**：9.x 的 configure 默认不带 SSL，GUI 连库若默认强开 SSL 会报 `SSL is not enabled on the server`，让用户在连接设置里选 disable。
- 给出口令要附一句风险：EOL 版本 + 纯口令认证 + 明文链路；能收窄就收窄到用户出口 IP，或者给 **SSH 隧道**这条路（`ssh -L 5433:127.0.0.1:5433 user@host`，GUI 连 `127.0.0.1:5433`），不必对公网开库。

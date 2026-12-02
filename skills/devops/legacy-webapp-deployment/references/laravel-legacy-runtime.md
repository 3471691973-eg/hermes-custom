# 老 Laravel（5.x/6.x/7.x）在本机跑起来

以 Ubuntu 24.04 + Laravel 7 + MySQL 8 为例，命令均为实测可用形态。

## 1. PHP 7.4（系统源只有 8.3，Laravel 7 跑 8.x 会大量 deprecation）

```bash
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -qq
sudo apt-get install -y software-properties-common ca-certificates curl unzip git
sudo add-apt-repository -y ppa:ondrej/php     # 先 curl ppa Release 探活，200 再继续
sudo apt-get update -qq
sudo apt-get install -y php7.4-cli php7.4-fpm php7.4-mysql php7.4-mbstring \
  php7.4-xml php7.4-curl php7.4-zip php7.4-gd php7.4-bcmath php7.4-intl php7.4-imagick
```

扩展按 `composer.json` 的 `ext-*` 逐项对齐；`imagick`、`bcmath`、`intl` 最常漏。

**先查本机是否已经装好了同一版本再决定装不装**：`ls /usr/bin/php*`、`php -v`、`php -m | tr '\n' ' '`。这台机器上已多次部署过 Laravel 7，`/usr/bin/php7.4`（sury 源）连同 imagick/gd/zip/redis 都在位，实际只缺驱动扩展，补一条 `sudo apt-get install -y php7.4-pgsql` 即可（pgsql 站点要 `pdo_pgsql`，别漏）。重复跑 ondrej PPA 全量安装是白花几分钟。

## 2. Composer 装依赖

没有 `composer.lock` 时，直接 `composer install` 会解析出「最新且满足 caret 范围」的包，常见两种失败：

1. Composer 2 的 security advisory 直接屏蔽老包（laravel 7、guzzle 6 必中）→
   `composer config policy.advisories.block false`
2. 选出只支持 PHP 8.1+ 的新版本（典型 `knplabs/knp-snappy` 1.7）→ 让 platform 参与解析：
   `composer config platform.php 7.4.33`

然后 `composer install --no-interaction --prefer-dist --no-progress`。
装完 `vendor/` 才有 `autoload.php`，**此前 `php artisan` 必然 fatal**，别在装依赖前跑 artisan。
`h4cc/wkhtmltopdf-amd64` 这类包会从 GitHub 拉 30-40MB 二进制，慢是正常的，看 `du -sh vendor` 是否在涨。

## 3. MySQL 侧四个坑

| 症状 | 机制 | 处理 |
|---|---|---|
| CLI 能连、应用报 Access denied | `.env` 中 `#` 起注释，口令被截断 | 口令用纯字母数字，或加引号 |
| 建的 `user@127.0.0.1` 用不上 | MySQL 反解 127.0.0.1 → localhost | 两个 host 各建一次 |
| 迁移报 `Specified key was too long; max 3072` | utf8mb4 下 `string('content', 5000)` 建索引 = 20000 字节 | 去掉该索引（业务上也无意义） |
| 重跑迁移报 `Table already exists` | 上次失败已建表但没写 migrations 记录 | `DROP TABLE` 后再跑，不要 `--force` |

## 4. Laravel 行为陷阱

- `$fillable` 不含 `password`：`updateOrCreate` 会把口令静默丢掉。改为取模型后直接赋值再 `save()`。
- Redis 键有前缀（`Redis::set` 与 `redis-cli SET` 不是同一个键）：要写测试数据必须走框架内。
- `artisan tinker --execute` 里裸写 `Redis::` 会解析成 phpredis 扩展类，报 `Non-static method Redis::set() cannot be called statically`；写全限定 `\Illuminate\Support\Facades\Redis::`。
- 验证码通常以 `password_hash` 存进 Redis，无法反解。做登录冒烟测试时**自己写一个已知哈希 + 自己的 token**，再用明文验证码调登录接口。

## 5. 登录冒烟脚本骨架（验证码 + RSA 加密口令）

```php
// 1) 公钥两个来源：控制器源码里的私钥反推，或直接从 dist 产物抠（产物里是明文
//    "-----BEGIN PUBLIC KEY-----…"，JSEncrypt 的 setPublicKey 用法）；包里没有控制器源码时用后者
preg_match('/\$privateKey = "(-{5}BEGIN PRIVATE KEY.*?-{5}END PRIVATE KEY-{5})"/s', $src, $m);
$pub = openssl_pkey_get_details(openssl_pkey_get_private($m[1]))['key'];

// 2) 用自己的 token + 已知验证码哈希写入 Redis（键名任意，服务端只按 token 取）
$inner = "\\Illuminate\\Support\\Facades\\Redis::set('$token', base64_decode('" . base64_encode(password_hash('ABCD', PASSWORD_DEFAULT)) . "'), 'EX', 300);";
shell_exec("cd " . escapeshellarg($app) . " && php7.4 artisan tinker --execute=" . escapeshellarg($inner));

// 3) 前端是 JSEncrypt（PKCS#1 v1.5），PHP 侧直接
openssl_public_encrypt('YourPassword', $enc, $pub);
// POST /api/login {username, password: base64_encode($enc), captcha: 'ABCD', token}
```

拿到的 Bearer token 存文件，后续接口复用。

脚本里**别用 `get(['id','username'...])` 这类字段白名单回读账号**：漏掉 `password` 列时 `password_verify($pw, null)` 恒为 false，会打印一排 FAIL，看起来像建号密码没写进去。要验证就单独查 `left(password,7)` 确认是 `$2y$10$`，或者回读时把 `password` 带上。

建号本身走应用 bootstrap 脚本（不需要 tinker）：

```php
require '<app>/vendor/autoload.php';
$app = require '<app>/bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
// 取模型 → 直接赋 password_hash($pw, PASSWORD_DEFAULT) → save()
```

脚本放 `/tmp` 并 `chmod 644`：`sudo -u www -H php /tmp/x.php` 读不到 `/home/ubuntu/.hermes/cache/scratch/`（家目录权限），报 `Could not open input file` 不是脚本写错。

## 6. 验收清单

```bash
php7.4 artisan migrate:status
php7.4 artisan route:list --json | python3 -c 'import sys,json;print(len(json.load(sys.stdin)))'
```

- POST 一条核心业务数据 → 回去 `SELECT ... WHERE id=` 看行和状态字段。
- 导出接口用 `curl -s ... | head -c 4` 确认是 `PK`（zip 容器）。
- GET 端点全扫，非 200 记录到报告里并标注原因。
- `chown -R www-data:www-data storage bootstrap/cache`，否则页面 500 只在日志里报权限。

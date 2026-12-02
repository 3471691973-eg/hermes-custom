# SPA 部署在子路径（Caddy + Vue history 路由）

场景：后端把前端产物放在 `resources/dist`，`publicPath` / router `base` 是 `/zqxxh`，要求站点整体挂在 `http://IP/zqxxh/`。

## 1. 先判断路由模式，别猜

```bash
grep -o 'mode:"[a-z]*"[^}]*' app.*.js     # mode:"history",base:"/zqxxh"
grep -o 'publicPath:"[^"]*"' *.js
```

`l.p="/zqxxh/"` / `n.p="/zqxxh/"` 是 webpack 的静态资源前缀，和 router base 一起看：两者一致才说明产物必须整个挂在 `/<base>/` 目录下。产物落在 `resources/dist`、`<base>` 又是 `/zqxxh` 时，正确放法是 `rsync dist/ <app>/public/zqxxh/`，**不是** 把 dist 改名为 public、也不是在 nginx 里 rewrite 前缀。

同一批产物还是「部署事实」的权威来源，别靠猜：

- 角色/类型枚举：`grep` 用户管理页那个 chunk 的 `el-option`（`{label:"市州",value:3}`），能拿到迁移注释里没写全的取值（本例后端注释只列 1-4，前端还有 5/6/7 三种审核账号）。建号前以 UI 选项为准，并回读迁移注释交叉验证。
- 接口清单：`grep -o '"/api/[^"]*"' app.*.js | sort -u`，用来判断某个后端接口到底有没有被调用（决定它报错算不算阻塞）。
- RSA 登录要用到的公钥：产物里就是明文 `-----BEGIN PUBLIC KEY-----…`（JSEncrypt 的 `setPublicKey`），可直接抠出来做冒烟脚本，不必从后端私钥推导。

判断错误的代价：history 模式下用 `#/xxx` 去测，所有路由都会渲染默认页，容易被误读成「路由不存在 / 页面跳首页」。

## 2. Caddy 配置（关键点：不要用 handle_path 包 API）

```caddyfile
:80 {
	root * /path/to/app/public
	encode gzip

	handle /api/* {
		php_fastcgi unix//run/php/php7.4-fpm.sock
	}

	handle /zqxxh {
		redir * /zqxxh/ 301
	}

	handle /zqxxh/* {
		try_files {path} /zqxxh/index.html   # history 深链回落，否则刷新 404
		file_server
	}

	handle {
		redir * /zqxxh{uri} 302             # 根路径链接补前缀，而不是丢回首页
	}
}
```

**`handle_path` 的坑**：它会为静态查找剥掉前缀，但 fastcgi 的 `REQUEST_URI` 仍是原始路径（`/zqxxh/api/xxx`），Laravel 拿到带前缀的 URI，所有接口 404。
确认办法：临时在 `public/index.php` 顶部写一行把 `$_SERVER['REQUEST_URI']` 追加到 `/tmp/req.log`，请求一次看实际值，验完立刻还原。

## 3. 前端写死的根路径

构建产物里常见 `window.open("/face", "_blank")`、`location.href = '/xxx'`。挂在子路径时这些请求会打到站点根，若配置了「未知路径一律回首页」的兜底，表现就是「点某菜单直接跳首页」。
处理优先级：Caddy 兜底补前缀（改配置，不动产物）> 改 js 字符串。

## 4. 接口 origin 是编译进产物的（登录「没反应」的第一嫌疑）

```bash
grep -o 'https\?://[a-zA-Z0-9._:-]\+' *.js | sort | uniq -c | sort -rn | head   # 产物里所有绝对地址
grep -o '.\{60\}\.host.\{80\}' app.*.js                                          # 它怎么被拼进请求
```

典型形态 `const w={host:"https://prod.example.com/zqxxh"}`，随后 `U.post(x.host+"/api/login",e)`。

**判定顺序**（别先怀疑后端/账号/数据库）：

1. 用户报「登录没反应 / 登进去看不到管理员信息」，`storage/logs/laravel.log` 干净、access log 里该用户 IP **只有静态资源、一条 `/api/` 都没有** → 请求根本没到这台机器。
2. `grep` 产物里的绝对 host，看它指向哪里：通常正是原生产域名。
3. 浏览器侧取实证：`performance.getEntriesByType('resource').map(r=>r.name).filter(n=>n.includes('/api/'))` —— 比 monkeypatch `XMLHttpRequest` 可靠，真实发出的 URL 一眼可见。

**改法：优先置空退回同源**，`{host:""}` 之后 `${host}/api/login` 变成 `/api/login`，换端口/换域名/加反代都不用再动产物，也不触发 CORS。只有 API 确实在另一台机器上时才填绝对地址（并同步配对方 CORS）。注意原域名若仍在线，登录会成功进到**原系统**，用户看到的是「数据对不上」而不是报错，更容易误判成账号问题。

**缓存必须一起处理**：nginx 对 `js|css` 常设 `expires 30d`，文件名又带内容 hash，原地改内容会让老浏览器继续用缓存里的旧文件，症状是「改完了还是不行」。按内容重算 hash 换文件名，并同步替换 `index.html` 里的 preload 与 `<script src>`（index.html 一般是 `expires -1`，会重新取）：

```python
import hashlib
s = open(old, encoding='utf-8').read()
s2 = s.replace('{host:"https://prod.example.com/zqxxh"}', '{host:""}')
assert s2 != s and s.count('https://prod.example.com') == 1   # 只允许命中一处
new = 'app.%s.js' % hashlib.md5(s2.encode()).hexdigest()[:20]
open(new, 'w', encoding='utf-8').write(s2)
```

改前把原文件备份到**部署目录**（不是 scratch）留回滚，如 `<app>/storage/patches/app.js.orig`；改完 `diff`/字节数证明只动一处，`curl` 新文件名 200，再让用户 **Ctrl+F5** 强刷。交付报告里写明「改了哪个文件、改了什么、为什么」——否则「按原样部署」的约定就被悄悄破掉了。

## 5. 无头浏览器验证（最有效的一步）

```bash
google-chrome --headless=new --no-sandbox --disable-gpu \
  --virtual-time-budget=6000 --dump-dom "http://127.0.0.1/zqxxh/face" \
  | python3 -c "import sys,re;s=sys.stdin.read();b=s[s.find('<body'):];\
t=re.sub(r'<script.*?</script>','',b,flags=re.S);t=re.sub(r'<style.*?</style>','',t,flags=re.S);\
print(re.sub(r'\s+',' ',re.sub(r'<[^>]+>',' ',t))[:300])"
```

- 对不同路径各跑一次，比对首屏文本，才能分辨「渲染了正确页面」还是「被重定向走了」。
- 该命令能看到弹窗文案、缺件报错（如读卡器、摄像头权限），比 curl 只看状态码信息量大得多。
- 浏览器类工具若拒绝访问私网/本机地址，直接用上面的 chrome CLI，不必为此改造站点。

## 6. nginx（宝塔机）等价写法 + 每条站一个 php-fpm 池

宝塔机 80 被 nginx 占着，站点 conf 落在 `/www/server/panel/vhost/nginx/*.conf`（主 conf 里 `include` 了该目录）。同一套 SPA 结构照搬成：

```nginx
server {
    listen 56478;
    root /www/wwwroot/<site>/public;
    index index.html index.php;

    location = / { return 302 /zqxxh/; }              # 根路径补前缀
    location ^~ /api/ { try_files $uri $uri/ /index.php?$query_string; }
    location = /index.php { fastcgi_pass unix:/run/php/php7.4-fpm-<site>.sock; include fastcgi_params;
        fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name; }
    location ^~ /zqxxh/ { try_files $uri $uri/ /zqxxh/index.html; }   # history 深链回落
    location ~* \.(?:js|css|png|jpe?g|gif|svg|ico|webp|woff2?|ttf|map|xlsx|pdf)$ { expires 30d; try_files $uri =404; }
    location ~* (\.env|\.git|composer\.(json|lock)) { return 404; }
}
```

要点：

- **用 `^~ /api/` 而不是 `location /api/`**：正则 location（上面那条静态后缀规则）优先级高于普通前缀匹配，不加 `^~` 时 `/api/xx.js` 这类请求会被静态规则截走并 404。
- **给每个站点单独开 php-fpm 池**（`/etc/php/7.4/fpm/pool.d/<site>.conf`），`user/group = www`（宝塔 nginx 以 www 运行，不是 www-data）、`listen = /run/php/php7.4-fpm-<site>.sock`、`listen.owner/group = www`、`pm.max_children` 按 3-4G 内存给小值（8 足够）、`php_admin_value[upload_max_filesize]` 对齐站点上传上限。改完 `php-fpm7.4 -t` → `systemctl reload php7.4-fpm`（reload 是平滑的，不影响已有池）→ `ls -l /run/php/ | grep <site>` 确认 socket 出现。
- **上传目录**：Laravel 常把文件写到 `storage/app/public/<子目录>` 而 URL 是 `/storage/...`，必须 `php artisan storage:link` 建软链，并按代码里 `config('app.fileUpload.*')` 的子目录名（`image`/`file`/`avatar`）预先 `mkdir -p` 并 chown www，否则首次上传才报错。
- `nginx -t` 通过只代表语法对；交付前逐路径 curl：`/`（302）、`/zqxxh/`（200）、`/zqxxh/app.*.js`（200）、`/api/<公开接口>`（JSON 且 `code:0`）。

## 7. 能力边界要在交付里写清

`navigator.mediaDevices.getUserMedia`（摄像头）、剪贴板、地理定位只在 **HTTPS 或 localhost** 可用；纯 `http://IP` 下这些功能一律失败，且不是部署能修的。涉及硬件（身份证读卡器连 `localhost:8989`、人脸比对连第三方 AI）的页面，要在报告里点明「界面能开、流程跑不通」的原因。

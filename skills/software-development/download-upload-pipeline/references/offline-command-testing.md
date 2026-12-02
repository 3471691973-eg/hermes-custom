# 无仓库条件下的端到端自测（Django 管理命令 + 上传 CLI）

目标：目标项目的仓库/数据库都不在本机时，也要给出「真跑过」的证据，而不是只 `py_compile`。

## 三件套

1. **框架 stub**：在 `sys.modules` 里塞假 `django` / `apps.core.models`，再用 `importlib.util.spec_from_file_location` 按路径加载目标文件。生产代码保持原样的 import，不用为可测性改架构。

```python
django = types.ModuleType("django")
conf = types.ModuleType("django.conf")
conf.settings = types.SimpleNamespace(BASE_DIR=HERE)
base = types.ModuleType("django.core.management.base")
base.BaseCommand = object
models = types.ModuleType("apps.core.models")
for name in ("Report", "Files", ...):
    setattr(models, name, type(name, (), {}))
sys.modules.update({...})
```

2. **假 CLI**：在 tmp 目录写一个 bash 脚本当时的上传工具，把文件真 `cp` 到「远端目录」，并把每次调用写进 log。这样能断言「重跑时上传调用数为 0」，也能注入失败（`FAKE_FAIL_ON=<文件名>` → exit 1）。
   - `ls` 要按真实格式打印（含表头、人类可读大小、md5），否则解析分支根本没被测到。
3. **真 HTTP 服务**：`ThreadingHTTPServer` + 一个 handler，支持 `Range` 返回 206 + `Content-Range`，计数每个路径的请求数。开关 `range_ok=False` 用于测「服务器忽略 Range」。

## 必测场景（缺一个就会在真环境翻车）

| 场景 | 断言 |
| --- | --- |
| 全量 | 计数正确、远端文件数正确、本地无残留 |
| 重跑 | 全部 skip，且 HTTP 请求数 / CLI 调用数都不增加 |
| 断点续传 | 预置半个 `.part` + meta，跑完 sha256 与源一致；抓到的 Range 头 == `bytes=<offset>-` |
| 上传失败 | 计失败、本地文件保留、state 记 failed；故障解除后重试不再下载 |
| 服务器不支持 Range | 内容 sha256 仍与源一致（证明没把旧 part append 进去） |
| 磁盘闸门 | 保底设到极大时快速抛 DiskFull（`wait_timeout` 调小，否则测试挂 5 分钟） |
| 假成功 | 上传返回 0 但远端被截断 → md5 校验必须判失败，且本地不删 |

## 踩过的坑

- 假 CLI 里写 `\`basename $f\``（反斜杠转义）在 raw string 里是字面量，命令替换失效 → 失败注入永不触发。用 `$(basename "$f")`。
- state 有后台 flush 线程，测完必须 `state.close()` 再读 `state.json`，否则读到上一次的快照。
- 断言里的预期数量要按造数据的真实条数算（多一条 status=0 的报名就多几个文件），别按脑补的「视频1+照片2」写。
- 每个场景用独立 workdir/state，否则上一个场景的 done 记录会把后续全跳过。

---
name: download-upload-pipeline
description: "Use when downloading files then uploading them elsewhere."
version: 0.1.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [transfer, cloud-storage, baidupcs, resume, disk]
    related_skills: [dev-god, systematic-debugging]
---

# 下载即上传流水线（本地磁盘放不下）

把 URL 上的批量/大文件搬到云端（网盘、OSS），本地不长期留存；要求断点续传、失败可重试、已完成的跳过。

## When to Use

- 需要从链接批量取素材（视频/照片/归档），一次性落盘放不下
- 目标端是命令行客户端（BaiduPCS-Go、rclone 等），不是 API SDK
- 用户明确要求「传一个删一个」「别存本地」「支持断点」

## 步骤

1. **先判定能不能真流式。** 多数上传 CLI 上传前要对本地文件算整文件 MD5 + 分片 MD5，完整读两遍并随机 seek；FIFO/命名管道第二遍读到的是空。翻一眼源码（找 `checksum`/`NewLocalFileChecksum` 一类函数）再决定。不能流式就走**任务级流水线**：下载线程池 → 每个 worker 内部「下载 →（必要时转格式）→ 上传 → 删除」，A 在上传时 B 正在下载。峰值占用 = 并发数 × 单文件大小，不是整批总量。
2. **目录分工**：workdir 只放 `.part`、待上传文件、`state.json`，按类别分子目录；其余的干完即删。
3. **下载前探总大小**：`Range: bytes=0-0` 读 `Content-Range`，拿不到就用一个保守估值。请求头带 `Accept-Encoding: identity`，否则 gzip 会让 `Content-Length` 和落盘字节数对不上。
4. **磁盘闸门**：`shutil.disk_usage(workdir).free >= need + min_free` 才放行；不够就 `Condition.wait` 等别的任务上传完释放，超过等待上限抛 `DiskFull` 记失败。`need` 按「本文件大小 × 1.1」，不要按整批总量，也不要用 sleep 轮询。
5. **续传**：`.part` + 同名 `.meta.json`（url / ETag 或 Last-Modified / total）。续传发 `Range: bytes=N-`，只接受 206 且 `Content-Range` 起点 == N；返回 200 说明服务器忽略 Range → truncate 重下，**绝不 append**。ETag 变了视为源文件已换，删 part 重下。416 时删 part 重下。
6. **下载完立刻把 `.part` 改名成最终文件名再上传**（同目录 `os.replace`，不额外占空间）。上传工具一般拿本地 basename 当远端文件名，不改就会传成 `xxx.part`。
7. **上传**：单文件起一个进程，文件级并发由 Python 控制（把 CLI 的「同时上传文件数」固定为 1），分片并发用 CLI 参数透传。
8. **校验**：优先比内容摘要（远端 md5 vs 本地 md5）；拿不到摘要才退到大小比对并留容差 —— CLI 列表里的大小是人类可读格式（`3.00MB`），只有 3~4 位有效数字，按字节精确比会整片假失败。解析不到列表就按退出码认为成功并打警告，别静默通过。
9. **校验通过才删本地。** 上传失败时保留已下载文件，并让它下次「跳过下载、直接重传」—— 重下 GB 级文件的代价远大于多占一份临时空间。
10. **状态文件**：key = `类别/最终文件名`，value 记 `url + size + md5 + remote + status`。跳过判据必须同时匹配 url：同名不同内容在活动、多租户场景太常见，只按名字跳过会永久丢内容。写盘用 tmp + `os.replace` 原子替换；后台每 2~3 秒 flush，Ctrl+C 与正常结束都 force flush。
11. **收尾**：输出成功/失败/跳过/耗时/上传总量 + 失败清单，并明确告诉用户「再跑一次同样的命令即可重试失败项，成功能跳过」。

## Pitfalls

- **转码会翻倍占磁盘**：转封装/转码前查 `free > 2.2 × 源大小`，不够就降级为原格式上传并在输出里说明。默认 `auto`，别默认 `on`。
- **假扩展名比降级更糟**：把 MOV 存成 `.mp4` 这类改名会让下游播放器/审核踩坑；宁可按真实后缀上传并注明。
- **缺 Pillow / ffmpeg 是常态**，必须有不转换的降级路径，而不是报错退出。
- **子进程 CLI 的退出码不可全信**：有的子命令失败只打印一行、仍退出 0（BaiduPCS-Go 的 `mkdir` 就是这样）。这类命令要「执行 + 用 ls/查询复核」两步，不能只判断 returncode。
- **逐级 mkdir 自己拼路径循环**，CLI 的 `mkdir` 通常不递归。
- **后台 flush 线程要在所有属性赋值之后再 `start()`**，否则一启动就读到未设置的属性，抛 `AttributeError` 且只在后台线程里冒泡。
- **断点续传的 part 与「上传失败保留件」是两种文件**：前者叫 `x.part`（未下完），后者叫 `x.ext`（下完待传）。恢复时要先扫「已下完」的文件，再退回 `.part` 续传，否则每次都重下。

## 验证

本机没有目标仓库也要给真实证据：见 `references/offline-command-testing.md`（stub 掉框架依赖 + 假 CLI + 真 HTTP Range 服务）。必测：断点续传后 sha256 与源一致；重跑时 HTTP 请求数与上传调用数都不增加；上传失败后本地保留且重试不再下载；服务器不支持 Range 时不拼脏数据。

## 参考

- `references/baidupcs-go.md` —— BaiduPCS-Go 的真实参数、`ls -l` 列格式与坑
- `references/offline-command-testing.md` —— 无仓库条件下给 Django 管理命令做端到端自测

## 交付

给 5 行内摘要（改动 / 验证 / 风险 / 下一步）。风险里直说未验证项（例如「未在真实项目库与真实网盘上跑过」），不要用「应该没问题」盖过去。

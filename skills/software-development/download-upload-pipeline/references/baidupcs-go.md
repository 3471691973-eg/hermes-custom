# BaiduPCS-Go（qjfoidnh 加强版）实测要点

以下来自 4.x 源码（main.go 的 urfave/cli 命令定义、`internal/pcscommand/*.go`），写脚本时直接照抄，不用再猜。

## 上传

```bash
BaiduPCS-Go upload -p=<单文件分片线程数> -retry=<N> -l=<同时上传文件数> \
    [-norapid] [-policy=skip|overwrite|rsync] <本地文件…> <目标目录>
```

- 单短横线参数（urfave/cli v1），`-p=4` / `-p 4` 都行。
- `-p` 单文件上传的分片并发；`-l` 同时上传的文件数（脚本自己做文件级并发，这里固定 1）；`-retry` 内部重试次数（默认 3）。
- 远端文件名 = 本地 basename。传之前务必把 `.part` 改名成最终名。
- 有文件失败时进程退出码非 0（`uploadFailureError`），这是**唯一可信**的成功信号；成功后 stdout 还会打印总量统计。
- 上传流程本身要读两遍本地文件（整文件 MD5 + 前 256KB 分片 MD5），所以不能喂 FIFO/管道，必须是可 seek 的真实文件。
- Ctrl+C 第一次会等分片完成并保存断点（`NewUploadingDatabase` 维护未完成上传库），第二次强退。

## 列目录 `ls -l`（校验用）

`-l` 即 `Total=true`，列为：

```
#  |  fs_id  |  app_id  |  文件大小  |  创建日期  |  修改日期  |  md5  |  文件(目录)
```

- 表格由 `pcstable.NewTable` 渲染：`SetBorder(false)`、`SetHeaderLine(false)`、`SetColumnSeparator("")`，所以**没有 `|` 分隔符**，列之间是空格填充；按 `\s{2,}` 切列，文件名里的单个空格不会拆列。
- **大小列是人类可读格式**（`converter.ConvertFileSize(size, 2)` → `3.00MB`），不是字节数。按字节精确比对必假失败，要么容差，要么用 md5 列。
- md5 列对大文件（BlockList > 1）会带前缀 `(可能不正确)`：此时 md5 不是文件 md5，退回大小比对。
- 目录行的名称带结尾 `/`，大小为 `-`。

## 其他命令

- `mkdir <目录>`：**不递归**，失败只打印「创建目录 X 失败」并**仍退出 0**，脚本要逐级拼路径建，完了用 `ls` 复核。
- `meta <路径>`：`fmt.Println(struct)` 输出 Go 结构体字面量，不是 JSON，别拿来解析。
- `quota`：文本输出总/已用/剩余，适合开跑前提示，不适合精确预算。
- `login -bduss=<BDUSS> -stoken=<STOKEN>`：最稳的登录方式；交互式 `login` 长期不维护。

## 打包建议

- 分发时把二进制放 PATH，脚本用 `--pcs-bin` 覆盖，默认 `BaiduPCS-Go`。
- 找不到二进制时 `FileNotFoundError` 要翻译成「用 --pcs-bin 指定绝对路径」，而不是抛栈。
- 本机装不上时不要假装跑过：分清楚「引擎已用假 CLI 验证」与「真实网盘未验证」。

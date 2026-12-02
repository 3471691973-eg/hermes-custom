# BaiduPCS-Go CLI 契约（源码核对版）

> 来源：`qjfoidnh/BaiduPCS-Go` 源码（`main.go` 的 urfave/cli 定义、`internal/pcscommand/*.go`、`pcstable/pcstable.go`）。
> 不是从 README 猜的；改动版本后应重新核对。

## 上传

```
BaiduPCS-Go upload [-p=N] [-retry=N] [-l=N] [-norapid] [-policy=skip|overwrite|rsync] <本地文件...> <目标目录>
```

| 参数 | 含义 |
| --- | --- |
| `-p=N` | 单个文件上传的最大线程（分片并发） |
| `-l=N` | 同时上传的文件数；**外层自己管并发时固定 `-l=1`** |
| `-retry=N` | 上传失败重试次数，默认 3 |
| `-policy=` | 同名文件策略：`skip` / `overwrite` / `rsync` |
| `-norapid` | 跳过秒传 |

- urfave/cli v1：`-p 4`、`-p=4`、`--p=4` 都能用；参数是单/双横线等价。
- **退出码**：有文件上传失败时返回非 0（`uploadFailureError`），全成功返回 0 —— 这是最可靠的成败信号。
- 上传前会构造 `checksum.NewLocalFileChecksum(path, SliceMD5Size)`：整文件 md5 + 前 256KB 分片 md5，**两次完整读 + 随机 seek** ⇒ 必须真实可 seek 的文件，FIFO 不可用。
- 它会先算 md5 再秒传/分片；`-norapid` 只关掉秒传，不省这次读取。

## 列目录（`ls -l`）

`-l`（即 `Total=true`）时 8 列：

```
#  |  fs_id  |  app_id  |  文件大小  |  创建日期  |  修改日期  |  md5  |  文件(目录)
```

- **大小列是人类可读**（`converter.ConvertFileSize(size, 2)` → `3.00MB`），不是字节数；目录显示 `-`。所以只能做近似比对（≈2% 容差）。
- 大文件（BlockList > 1）的 md5 前缀带 `(可能不正确)` —— 此时 md5 不可用于精确比对。
- 不带 `-l` 时只有 4 列：`# / 文件大小 / 修改日期 / 文件(目录)`。
- 表格由 `pcstable.NewTable` 渲染：`SetBorder(false)` + `SetHeaderLine(false)` + `SetColumnSeparator("")` ⇒ **无竖线无边框**，列间用空格填充。解析时按 `\s{2,}` 切列（文件名里的单个空格不受影响），并跳过表头行（首列为 `#`）。

## 建目录（`mkdir`）

- 只建一级，不递归 ⇒ 自己按 `/` 逐级循环建。
- **失败只打印一行“创建目录 %s 失败”，退出码仍是 0** ⇒ 建完必须用 `ls` 复核目录是否存在（输出里含“不存在 / 没有找到”判失败）。
- 同理 `rm` 失败也不改退出码。

## `meta` 不能当 JSON 用

`RunGetMeta` 直接 `fmt.Println(data)` 打印 `*FileDirectory` Go 结构体（`&{...}`），没有 MarshalJSON ⇒ 不可稳定解析。要校验文件就用 `ls -l`。

## 速率与并发是全局配置，不是命令参数

```
BaiduPCS-Go config set -max_upload_parallel=N -max_upload_load=N \
    -max_download_rate=2MB -max_upload_rate=2MB
```

命令本身没有 `--max_upload_rate`；想按次限速只能改配置（会影响全局），或者在外层自己限速。

## 其它

- `quota` 可打印总空间/已用/剩余，适合开跑前提醒用户网盘容量。
- 登录态、配置目录由 CLI 自己维护；脚本只管调命令，**不要读它的 cookie/BDUSS 文件**。

# 记忆备份恢复演练记录

只追加。每次演练写一条，带日期、命令、哈希、结论。

## 2026-10-26 17:12 隔离恢复演练（P2 首次）

- 环境：本机 Ubuntu 24.04，Hermes v0.21.5；隔离目录 `~/.hermes/cache/scratch/memops-test/drill/`
- 源 1：`~/.hermes/memories/backup/hermes-backup-p0-before-20261026.zip`（16:50）
- 源 2：`~/.hermes/memories/backup/snapshot-20261026-171108-p2-pre/`（17:11，含 MANIFEST.sha256）
- 步骤与结果：
  1. `unzip -t <zip>` → OK（无损坏）。
  2. 提取 `memories/MEMORY.md`、`memories/USER.md` 到隔离目录。
  3. `memctl verify <snapshot>` → 3 个文件通过，0 问题。
  4. `memctl restore --file USER.md --to <隔离目录>`（dry-run）→ 目标目录写入 0 项文件。
  5. 加 `--apply` 后恢复文件 sha256 = `8e1247f7f6108b57…`，与生产 USER.md **逐字节一致**。
  6. 生产目录保护：`restore --to ~/.hermes/memories --apply`（不带 `--allow-production`）→ 拒绝（exit 3），生产 MEMORY.md 哈希前后不变。
  7. 历史版本可取回：ZIP 内 16:33 版 MEMORY.md sha256=`65f9ae5aa7913459…`，12 条 / 960 字符（当前为 12 条 / 1,032 字符）——可证明版本回退可行且能分辨新旧。
- 结论：备份完整、MANIFEST 可校验、隔离恢复成功、生产未被触碰。
- 未覆盖场景：跨机恢复、只恢复部分条目（当前恢复粒度＝整文件）。

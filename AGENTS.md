# FishGram 开发入口

- 从本父仓库进入定制开发。先读 [维护指南](docs/UPDATING.md) 与 [架构及发行方案](docs/ARCHITECTURE.md)，核实两层 Git 状态及 `fishgram.json`。
- 代码开发使用 Comet；按 `.comet/config.yaml` 和 Runtime 恢复工作，不手改状态、锁或验收报告。保留 `restricted-global-search` 原验收标准；架构、云端发行、更新系统各用独立 change。
- 源码在 `tdesktop/` 子模块。其 `AGENTS.md` 沿用对应官方版本，定制指令只维护在本文件。定制维护不转入官方 AI 任务队列。
- 先推送审查后的源码提交，再提交并推送父仓库指针。发布标签和附件不可覆盖；不得推送私有备份分支或整个本机 Git refs。
- 按维护指南的[批量提交与构建](docs/UPDATING.md#批量提交与构建)执行：同一批改动集中测试后推送，复用升级 PR；长构建期间的普通文档补充留到下一批，源码先合并，再集中更新父仓库并构建产品候选。
- 凭据、账户数据、原始日志、截图、查询词、个人频道信息、依赖缓存和运行实例留在忽略目录。公開记录仅使用提交、版本、哈希、脱敏结论及已知限制。
- 程序包只从干净候选产物目录生成。不可从运行目录打包；更新不得覆盖账户数据。跨官方版本的数据恢复须单独由用户选择。
- 用户使用电脑时 GUI 使用 Cua Driver 后台操作，每次先读状态、操作后读回；不抢焦点或使用真实鼠标。
- 公开发行按 [当前规则](docs/BETA-RELEASE.md)执行。正式通道是普通 GitHub Release：标签不带 `-beta`，不是 prerelease，并设为 Latest；Scoop 清单名是 `fishgram`。beta 是另外的测试通道：只发布 pin 住的测试包，标签带 `-beta`，是 prerelease，不成为 Latest；Scoop 清单名是 `fishgram-beta`。两条通道都不推广客户端自动更新。2026-10-31 的首版 Beta 和 r11–r13 prerelease 是历史记录，不改其 release 或附件。
- 不自动启用付费 runner。简洁中文汇报；技能公共目录为 `~/.agents/skills`。

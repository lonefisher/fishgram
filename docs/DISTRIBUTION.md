# 下载与 Scoop

## 用户下载

Release 顶部说明首先链接 Windows 11 x64 便携 ZIP。解压后运行 `Start-FishGram.cmd`，账户与设置保存在同目录的 `FishGramData`。

便携 ZIP 包含 `Telegram.exe`、启动脚本、许可和简短说明、构建清单，不包含 `Updater.exe`。Packer、源码、验收记录和构建工具不放进用户程序包。正式包装可以调整文件名和说明，程序文件必须与已验收云端候选的 SHA256 一致；新 ZIP 另行计算哈希并实测解压启动。

对应源码 ZIP 单独作为同一 Release 的附件，包含递归依赖、必要构建脚本和许可。普通用户只需下载便携 ZIP；源码归档服务于复现和 GPLv3 对应源码分发。GitHub 自动生成的父仓库 Source code ZIP 不包含子模块内容，不能替代对应源码归档。

当前版本不提供客户端更新包。更新通过 Scoop 或手动下载新的便携 ZIP。校验值和构建清单用于核验。Release 说明区分“下载运行”和“源码”，不要求用户下载整个 Actions Artifact。

## Scoop

2026-10-31 首版按 [Scoop 优先决定](BETA-RELEASE.md#2026-10-31-scoop-优先发行决定)先行发布，完整搜索范围、恢复后重试和更新安装恢复矩阵延期，列入 Release 已知限制。程序沿用产品候选，Scoop 管理更新；便携 ZIP 用户手动下载更新。

当时的安装清单是 `bucket/fishgram-beta.json`。正式清单是 `bucket/fishgram.json`，安装命令是 `scoop install lonefisher/fishgram`。正式 Release 不带 `-beta`，可以被 `/releases/latest` 选中。2026-12-02 起另有测试清单 `bucket/fishgram-beta.json`，对应 prerelease 标签 `v7.4.4-r14-beta`，命令是 `scoop install lonefisher/fishgram-beta`。两个清单不能同时安装。发布这个 prerelease 之前，正式清单的 checkver 要先固定在 `v7.4.2-r13-beta`，否则它会把新的 prerelease 当成 `fishgram` 的下一版。r11–r13 仍是历史 prerelease，不改。细则见 [beta 测试通道](BETA-RELEASE.md#beta-测试通道)。

目标仓库为 `lonefisher/scoop-bucket`，主分支 `master`，清单路径 `bucket/fishgram.json`。正式 Release 公开下载读回成功后提交清单，下载 URL 指向 Release 的便携 ZIP，SHA256 来自该公开附件。版本使用完整 `7.4.4-r14` 这种形式，检查新版本时保留修订号。

清单仅支持 `64bit`，创建 FishGram 快捷方式和 `fishgram` 命令，`persist` 使用 `FishGramData`。安装及升级时创建该目录；升级前要求目标实例正常退出，随后验证持久化目录和登录状态保留。

Scoop 版由 `scoop update fishgram` 管理版本。客户端已有 `externalupdater.d` 机制：在程序目录建立 `externalupdater.d` 目录，在其中的 `scoop` 文本文件写入当前版本实际解析后的 `Telegram.exe` 绝对路径，路径分隔符使用 `/`，即可禁用内置更新。每次 Scoop 安装和升级都重新生成该路径，不持久化旧版本的标记。`-noupdate` 只抑制启动时安装，不能单独用来禁用整个自动更新功能。

当前安装命令：

```powershell
scoop bucket add lonefisher https://github.com/lonefisher/scoop-bucket
scoop install lonefisher/fishgram
```

正式包的后续更新顺序：发布并核验 FishGram Release → 更新 `fishgram` 清单版本、URL 和 SHA256 → 验证首次安装及升级 → 提交并推送 bucket。beta 测试包使用单独的 `fishgram-beta` 清单和 `v<版本>-beta` 资产名，不写入 `fishgram` 的 URL。账户数据只留在本机，卸载时保留 Scoop persist 数据，用户明确要求清除时才另行处理。两个包的 `FishGramData` 都在各自的 persist 目录，安装脚本不跨包删除。

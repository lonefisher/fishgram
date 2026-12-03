# 公开发行

## 当前规则

2026-12-02 起有两条分开的公开通道。正式通道保持不带 `-beta` 的普通 Release。beta 是新增的测试通道，用来发测试身份包，不替代正式通道。

正式通道仍是 `publish-beta-attachments.yml`。它只接受 fishgram `main` 上受保护产品候选，标签是 `v` 加候选版本，例如将来的 `v7.4.7-r15`，不附加 `-beta`。`prerelease` 为 false，并设为 Latest。Scoop 清单名是 `fishgram`，更新命令是 `scoop update fishgram`。这条通道不接受 tdesktop 草稿分支或测试身份包。配方里的 `channel` 只记录构建该候选时的配方值，不决定这条正式 Release 的标签后缀。

beta 测试通道是 `publish-beta-test-package.yml`。它只发布 `config/beta-test-package.json` 锁住的那一个测试包。标签等于包里实际显示的版本再加 `-beta`，不能比该版本更新。这个 artifact 的 `Telegram.exe` 文件版本和产品版本，以及源码 `AppVersionStr`，都是 `7.4.7-r12`，所以标签是 `v7.4.7-r12-beta`。`prerelease` 为 true，`make_latest` 为 false，不成为 Latest。Scoop 清单名是 `fishgram-beta`，命令是 `scoop install lonefisher/fishgram-beta` 和 `scoop update fishgram-beta`。它和 `fishgram` 使用不同的安装目录和各自的 `FishGramData`，不能同时安装，安装脚本不读取、不删除账号数据。

2026-11-18 到 2026-12-01 曾把附件发布改成只有普通 Release。那条「去掉 beta」不再是当前规则。r11–r13 的历史 prerelease 和附件仍然不改。已有标签 `v7.3.5-r12-beta` 是另一个包，不能覆盖。`v7.4.7-r12-beta` 目前不存在；发布器如果发现这个标签或 Release 已存在，仍然拒绝，不绕过。

## beta 测试通道

这条通道发布的是 tdesktop PR [#34](https://github.com/lonefisher/tdesktop/pull/34) 的测试身份包，不是产品候选。来源是 Actions run [47018402367](https://github.com/lonefisher/tdesktop/actions/runs/47018402367)，提交 `3e1209c6bc1dfdcbb29c0d49fdf86421578bbd0c`，分支 `cursor/fishgram-combined-test-af7d`，artifact `fishgram-windows-test`。大小 394830893，SHA-256 `04fda36d111b66d3c455685aa3b83b19a024d0f43a9b3c86e4f923195987397c`。字节不一致就停止，不发布。

现有产品候选入口不能发这个包。`product-candidate.yml` 只在 fishgram `main` 上构建，并且 `package-candidate` 拒绝测试身份。`publish-beta-attachments.py` 还要求源码提交已经在 `custom/main` 上，标签不带 `-beta`，并设为 Latest。这个 artifact 的头提交是 `3e1209c6bc1d`。PR #34 已用合并提交 `f7dadd75dc2f` 进入 `custom/main`，fishgram 的 `tdesktop` gitlink 指向该合并提交，不等于这个 artifact 的头提交。因此 beta 通道是单独的 workflow，不放宽正式入口。

包内布局与正式 Scoop ZIP 不同。正式产品 ZIP 是 `Telegram.exe`、`Start-FishGram.cmd`、许可、说明和构建清单。这个测试 ZIP 是 artifact 原字节，根上还有 `vfx\`、`ngx\`、`modules\`、`THIRD_PARTY_NVIDIA.txt` 和 `FishGramData\PORTABLE.txt`。`modules\x64\` 里有 `d3dcompiler_47.dll` 和 `TelegramWidgetHelper.exe`。发布时不重新打包，所以哈希保持不变，也不能把 tag 改成比包内版本更新的 r14 或 r15。便携用法仍是解压后运行 `Start-FishGram.cmd`，它用 `-workdir` 指向旁边的 `FishGramData`，不使用 `%APPDATA%\FishGram`。

显示版本来自两处，都是 `7.4.7-r12`，exe 里没有 “test identity” 这几个字。`Telegram/SourceFiles/core/version.h` 的关于页字符串是 `AppVersionStr = "7.4.7-r" FISHGRAM_STRINGIFY(FISHGRAM_REVISION)`。测试 workflow 用的 fishgram 配方提交 `5345fdaa01d17fb5cfef48dd0e8234f24fc7a863` 修订号是 12，只把上游版本改成源码里的 7.4.7，没有改修订号。父仓库 `fishgram.json` 的修订号仍是 14。`Telegram.exe` 的 FileVersion 和 ProductVersion 资源因此是 `7.4.7-r12`。

发布前在 Windows runner 上对 `ngx\nvngx_dlssnr.dll` 调用 `Get-AuthenticodeSignature`。状态不是 `Valid`，或证书主题不含 NVIDIA，就停止，不创建 Release。签发 CA 是 DigiCert，不要求签发方字符串本身等于 NVIDIA，否则正常的 NVIDIA 签名会被误拒。`vfx` 下的 NVIDIA DLL 只记录签名状态，不因为未签名的原版文件而拦截。

NVIDIA 文件不进 git。五个 `vfx` DLL 来自未改动的 nvidia-vfx 0.2.0.0 wheel（wheel SHA-256 `5aaf6a42bc6b6dbbf52fcb714194c994a6893cbbf7ada38bc2165a1f83e4a6fc`），`ngx\nvngx_dlssnr.dll` 的文件版本是 310.8.0.0，SHA-256 `e16bcf15e16e13f527491cdf7845b2fe6521a738d8f7c9c721866a8496e1fc8e`。许可在 `vfx\licenses\`。`THIRD_PARTY_NVIDIA.txt` 和 pin 里的文件清单一起核对六个 DLL 的哈希。

本预发布的附件是这个 ZIP、`beta-test-record.json` 和 `SHA256SUMS`。记录写明测试身份、未签名、不是产品候选。不附带 `corresponding-source.zip`：对应源码是公开提交 `3e1209c6bc1dfdcbb29c0d49fdf86421578bbd0c`。Telegram 的 `LICENSE` / `LEGAL` 在该提交里，不在这个 ZIP 里。标签打在批准发布时的 fishgram `main` 提交上，那个提交并没有编译出这个 exe。

`publish_externally` 默认 false。workflow 只能从 `main` 手动运行，使用现有 `release` 环境保护和人工审批，只用 GitHub 托管的 `windows-2022`。真正发布前会再次下载 artifact，核对 GitHub digest、大小、提交、测试身份编译 job，以及 ZIP 内每个文件的哈希。已有 Release、草稿和 r11–r13 标签一律拒绝，不覆盖。发布后匿名下载再核对哈希。不签名，不改 Pages，不推广客户端自动更新。

### 需要维护者批准后才做的事

1. 合并本流程的 fishgram PR。不要为了赶在 artifact 过期前绕过审查。artifact 保留到 2026-12-10 06:01:34 UTC；过期后这组字节不能再从 Actions 下载，不能改 pin 去对另一个包。
2. 若发布 App 还没有 tdesktop 的 `actions: read`，在安装权限里补上只读。这不改变分支保护，也不给 workflow 的 `GITHUB_TOKEN` 写权限。token 创建失败就停止。
3. 在公开发布之前，把 `lonefisher/scoop-bucket` 的 `bucket/fishgram.json` checkver 固定到现有 `v7.4.2-r13-beta`。现在的 checkver 会选中最新的 prerelease；一旦出现 `v7.4.7-r12-beta`，`scoop update fishgram` 会去找并不存在的 `FishGram-7.4.7-r12-windows-x64.zip`。建议的 checkver：

```json
"checkver": {
    "url": "https://api.github.com/repos/lonefisher/fishgram/releases/tags/v7.4.2-r13-beta",
    "jsonpath": "$.tag_name",
    "regex": "v(7\\.4\\.2-r13)-beta"
}
```

4. 从 `main` 运行 `Publish FishGram beta test package`，保持 `publish_externally=false`，批准 `release` 环境。只检查 `fishgram-beta-test-review` 里的计划和哈希。
5. 再次运行并明确选择 `publish_externally=true`，再次批准。这一步才创建 `v7.4.7-r12-beta`。预检若发现 `nvngx_dlssnr.dll` 签名不合格，不会走到这一步。
6. 公开读回成功后，另交 `bucket/fishgram-beta.json`。不要在这一步修改 `bucket/fishgram.json` 的程序 URL。清单正文由 `python tools/publish_beta_test_package.py scoop-manifest` 生成。URL、资产名和 checkver 见下文。

### Scoop `fishgram-beta`

- 清单路径：`bucket/fishgram-beta.json`
- 版本：`7.4.7-r12-beta`
- URL：`https://github.com/lonefisher/fishgram/releases/download/v7.4.7-r12-beta/FishGram-7.4.7-r12-beta-windows-x64.zip`
- SHA-256：`04fda36d111b66d3c455685aa3b83b19a024d0f43a9b3c86e4f923195987397c`
- `bin` 的命令名是 `fishgram-beta`，快捷方式是 `FishGram Beta`。它们指向版本目录里的 `Telegram.exe` 和 `-workdir` 下的持久化 `FishGramData`，不从 `current` 启动，避免安装锁。
- `persist` 只有 `FishGramData`。`pre_install` 在发现 `fishgram` 已安装时停止，并且不含删除命令。
- checkver 用 Releases API，正则 `v([\d.]+-r\d+-beta)`，捕获值本身带 `-beta`。autoupdate URL 是 `.../download/v$version/FishGram-$version-windows-x64.zip`，哈希从同一 Release 的 `SHA256SUMS` 读取。这样不会下载正式包的 `FishGram-<版本>-windows-x64.zip`。

### 测试通过之后升到正式 fishgram

用户确认这个测试包可用之后，才做正式发布。正式包必须是新产品候选，不能把测试身份 ZIP 改个标签再发出去。

1. tdesktop #34 已合并到 `custom/main`，合并提交是 `f7dadd75dc2f079809b80f33435a03f4603dba80`。不要再合并旧的 #29。
2. 父仓库 `tdesktop` gitlink 指向该合并提交。配方修订号保持 14；测试包显示的是 r12。正式产品候选是否改用新修订号由产品决定，不要复用这个测试包的 r12，也不要把测试身份 ZIP 改标签当成正式版。`fishgram.json` 仍保持 `autoUpdate: false`、`releaseReady: false`。
3. 合并指针之后，由维护者在 `main` 上取得受保护产品候选。确认该候选包含 `vfx`、`ngx`、许可和哈希清单；当前 `payloadDlls` 为空，产品打包还不会带上这些运行库，这一步可能要先改配方和打包白名单。
4. 用现有 `publish-beta-attachments.yml`，先 `publish_externally=false`，再经批准真正发布。标签不带 `-beta`，`prerelease` 为 false，并设为 Latest。
5. 公开读回之后再更新 `bucket/fishgram.json` 的版本、URL 和哈希。`fishgram-beta` 保持独立，直到维护者决定停用测试通道。

不要自行合并其他 tdesktop PR，不要触发产品候选或 `publish_externally=true`。

## 2026-10-31 Scoop 优先发行决定

下面是当时的决定，不是当前规则。用户当时要求跳过剩余测试先发布。首版使用已成功构建的 `7.3.3-r11` 产品候选，发布为 GitHub prerelease，并提供当时的 `fishgram-beta` 清单。这些历史 release 保持原样。

本次发行公开列出尚未完成的完整搜索范围覆盖、网络恢复后的整轮重试、更新安装及恢复矩阵，以及下文的性能和原生遗漏对照样本。原验收记录保留实际结论，后续按用户反馈继续修复。

程序 ZIP、对应源码、构建记录和 SHA256 同时发布。Scoop 安装写入 `externalupdater.d`，持久化 `FishGramData`。当时的更新命令是 `scoop update fishgram-beta`。正式通道的命令仍是 `scoop update fishgram`；2026-12-02 起的测试通道另行使用 `scoop update fishgram-beta`。便携用户手动下载更新。客户端自动更新通道以后再推广，沿用签名和完整恢复验收流程。当时可直接发布这些下载附件，无需等待原完整签名发布工作流。

## 原验收范围

2026-10-19 用户明确允许首版先以 Beta 发布，并公开以下搜索限制：

- 大范围受限会话搜索尚未达到原先约 2 秒首屏的性能目标。既有约 99 个来源的实测需约 35–37 秒；性能优化继续保留在原搜索 change。
- 暂无“原生全局搜索遗漏、会话内搜索可找到”的明确消息和媒体对照样本，此项保持待验。

这两项作为 Beta 已知限制，不能改记为通过。其余搜索验收继续执行。签名、更新安全、安装、恢复、本机同一云端候选及公开下载核验仍须完成。

## 渠道

下面记录 2026-10-19 的当时规则。2026-11-18 到 2026-12-01 曾把附件发布改成只有普通 Release；当前的正式通道和 beta 测试通道见上文。当时要求 GitHub Release 标为 prerelease，更新索引只推广 `beta.json`。稳定索引不推广这个 Beta。

当时的 Qt6 配方构建 Beta channel。程序、Updater 和签名包使用同一 channel。客户端也支持稳定签名包进入 Beta 索引；早期候选 39128598025 保留为 Qt5 历史实测。正式发行使用完成验收的同一新版云端候选，签名 channel 保持其实际值。Beta 转稳定版时分配新修订号。

当时的 Release 说明和便携 ZIP README 写明 Beta 及上述两项限制。下载入口优先指向便携 ZIP，源码单独提供。公开 QA 使用明确的 Beta 验收类型，列出这两项暂缓；其他检查仍须通过。该类型不能进入稳定索引。

Scoop 首版使用当时的 `fishgram-beta` 清单。正式清单名仍是 `fishgram`。正式普通 Release 设为 Latest，因此可以用 `/releases/latest`。2026-12-02 新增的测试预发布自己标成 prerelease，不进入 `/releases/latest`。历史 prerelease 也继续被该入口排除。

## 2026-11-06 受保护云端附件发布入口

本次增加 `publish-beta-attachments.yml`，手动从 `main` 运行并通过原 `release` 环境人工审批。输入成功的产品候选 run ID；默认 `publish_externally=false` 只生成可审查附件。核验直接读取 GitHub run、job、artifact 元数据并比对下载的外层 ZIP SHA256，再核验候选父提交、源码、递归依赖、程序与许可。不能用本地编造的成功记录代替来源核验。

该入口只发布同一产品候选的确定性便携 ZIP、对应源码、候选/分发记录及 SHA256。它创建普通 Release：标签不带 `-beta`，`prerelease` 为 false，并设为 Latest。这是正式通道，不发布 beta 测试包。标签仍指向候选父提交及源码提交，而非后来的工作流提交。既有 Release（含草稿、部分上传，以及 r11–r13 prerelease）一律拒绝，不修补、删除或覆盖；既有标签只允许核实目标完全一致后复用。中途失败需人工核对报告中的可能已创建对象。

发行说明与 ZIP README 披露 Windows 程序未做 Authenticode 签名、本候选尚未完成 Windows 界面及真实账号测试，以及延期的搜索、更新安装及恢复测试。上述待验项目不能记为通过。每个公开附件匿名重新下载并核对哈希后，才生成供后续 Scoop 更新使用的公开程序 URL/哈希结果。Scoop bucket 由独立步骤更新，安装/数据保留约定不变。

本入口不读取发行签名私钥、不修改 Pages 或 stable/beta 更新索引，不推广客户端内置自动更新。便携用户手动更新，Scoop 用户通过 `scoop update fishgram` 更新。原完整签名、真实验收和客户端更新通道流程保持不变；上文历史渠道/QA 要求适用于该完整流程，不代表本附件入口已完成它们。

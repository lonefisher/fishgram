# 更新系统开发验证

## 7.4.7-r14 Scoop Beta

在父仓库执行 `./tools/test-update-policy.ps1`，验证固定源码强制关闭客户端自动更新、配方与产品候选均不包含 Updater，并检查工作流不再调用旧签名链路。执行 `python tools/publish_beta_test_package.py check-pin` 验证 Beta 锁定信息和 Scoop 入口。发行与数据目录规则见[公开发行](BETA-RELEASE.md)。

tdesktop [fe068ab7](https://github.com/lonefisher/tdesktop/commit/fe068ab73a96bf610b875dc1747581d78fb5a352) 已删除内置更新器及其策略、事务和验签测试。下文对应历史源码，不能把这些原生测试计入当前版本的通过项。

## 2026-10-17 发布与快照修复验证

固定父提交 `e2e4623d068a1bab36bd9e09439766c34a9b4739`，Python 3.13.16、独立私有 TEMP 和已有编译的快照/Packer/包验证器夹具：完整回归 366 项通过，零跳过，退出码 0，耗时 229.044 秒。覆盖发行前源码合入检查、创建 Release 后产品标签核对，以及 Python 快照与恢复对中断暂存目录的处理。

随后固定源码 `807079e5d904aa8984441d2e35ca4f4fd0d0fe60`，用 MSVC 14.44、Qt 5.15.19 重新编译原生快照测试。测试先复现中断目录仍允许继续快照，修复后通过；新夹具下 Python 数据恢复 68 项通过，零跳过。Windows Updater 同时重新编译链接成功。源码 PR4 后续 head `3b392e8bb201461d5c5d0729d42896891d909404` 合入官方分支历史，与 `807079e` 文件树一致。

这些测试使用临时目录和合成账户数据。真实账户跨版本迁移、同一云端产品候选的 Windows 11 运行和完整更新恢复矩阵列入后续实测。

## 2026-10-15 固定输入的工具与启动检查

父提交 `3ab3ff1c444c80cec73e8a0eedd5338db4e45916`、源码 `10df321519820764578dc42eca40ff1e6bed0dc5` 的[仓库检查](https://github.com/lonefisher/fishgram/actions/runs/38726743337)成功：Python 316 项中 303 项通过、13 项原生集成跳过，随后生产 helper 与原生 Release 参数检查通过。本机同输入完整 Python 回归另有 5 个临时 Git 目录清理错误，未记为全套通过；跳过项和清理错误不能由云端成功抵消。

同输入本机开发程序完整链接成功，并在独立空工作目录实际启动，窗口及欢迎页显示 FishGram 与非官方 Telegram API 说明；后台关闭后确认测试进程退出。程序 SHA256 为 `3721ed5b25f27211c0b80e95b5d43215c0491fb4838d8fd24e2c421f816a8b37`。该程序关闭自动更新，尚无登录、搜索或安装结论，不是云端产品候选。

对应源码归档由 Git 对象生成：41 个仓库，15,833 个归档文件，其中 15,830 个 Git blob 逐项匹配，另有 3 个许可补充；93 个许可路径、未解决许可项为 0。ZIP SHA256 为 `343fa6fe62d16735394b16df079299af983130da5987c66a5f0863687bf45019`。此项仅证明对应源码完整性，不证明首次发行门槛通过。

从父工作区运行，使用配方指定的 MSVC、SDK 和 Qt。先递归初始化源码；`DependencyRoot` 可指定同配方的本机依赖。不能把本机构建记为云端成功。

```powershell
./tools/test-restricted-search.ps1
./tools/test-restricted-search-integration.ps1
./tools/test-update-policy.ps1
./tools/test-update-transaction.ps1
./tools/test-update-verify.ps1 -DependencyRoot <同配方依赖目录>
python -m unittest discover -s tests -v
```

`test-update-verify.ps1` 编译并运行真实 feed/v2 验签、双渠道信任、已验签载荷解码、重启权限、应用身份、失败分类和原生数据快照测试；链接真实 Windows Updater但不启动 GUI。再运行 11 项 Packer → 外部签名 → 生产验签/解压集成测试，以及原生快照与 Python 显式恢复互操作。根/发行密钥仅为临时加密 fixture，程序内测试公钥不能发行。

普通 Python discover 缺少已编译工具时会跳过原生互操作、Packer 和签名工具场景，跳过不能算通过。Windows 验证入口会设置对应可执行文件环境变量，完整结果应同时记载通过、失败和跳过。

24 组 Windows 事务场景使用独立临时目录和合成数据，涵盖就绪标记、版本/渠道、便携目录、空间/权限/进程/占用、替换失败、进程强制中断恢复、历史保留、安装互斥、签名后内存载荷、目录改名阻止和快照预检查失败。不退出真实账户，不替换当前客户端。

13 组搜索集成场景直接运行客户端使用的同一 `RestrictedSearchCore::Coordinator`，注入 transport、clock 和候选事实，覆盖范围准备、community/full-info、代际取消、迟到响应、重试、分页缓存、共享限流及 106 个候选恢复。生产 Session/MTP 适配对象另行严格编译。真实媒体/UI、设置持久化和性能仍须按原八项标准验收。

账户快照/恢复的合成测试见[数据恢复](DATA-RECOVERY.md)，程序恢复见[程序恢复](PROGRAM-RECOVERY.md)。出现间歇失败须保存精确错误和当前候选，不以重跑成功替代原因调查；本机曾出现一次原生快照 fixture 失败，目前原因未确认。

`test_locked_restore_journal_preserves_data_and_explicit_recovery` 用真实 Windows 无共享删除句柄占用恢复日志，在 prepared→moving-old 阶段使原子替换失败，核对旧账户数据未变、日志保留、临时文件清理；释放句柄后必须显式恢复，核对日志和暂存目录清除。该场景已本机通过，但未解释之前全套回归中一次 WinError 5 的占用来源，不能将它描述为该间歇问题已修复。

云端开发候选使用 `build-telegram.ps1 -TestIdentity -TestUpdateSystem`；该开关只为测试身份构建生成一次性根信任，不能与生产身份组合。正式产品仅走受保护候选 workflow，需自有 API 身份、生产根授权信任和实际云端验收。

Comet 处于实现阶段。用户于 2026-10-19 将系统验收改为本机 Windows 11 独立测试目录，首版 Beta 的两项搜索延期见 [Beta 范围](BETA-RELEASE.md)。继续完成更新矩阵、真实 UAC/账户迁移、其余搜索验收及正式签名和公开下载链路，r7 保留为本机历史版本。

## 2026-10-13 当前工具回归

父提交 `47d8d7c`、工作树源码 `7b355486ade41e14858ac3027c14a43719987a30`：现有打包专项 16 项通过；完整 Python 回归使用已有生产快照、Packer 和包验证器夹具，270 项通过、零跳过，进程退出码 0。夹具与临时 Git 仓库只证明本机工具回归，不能替代固定提交的真实云端产品候选、Windows 11 实测、签名及公开发行链路。

2026-10-13，[独立仓库检查 38381995069](https://github.com/lonefisher/fishgram/actions/runs/38381995069) 在固定父提交 `a27bb08d7892adf2dd3c7896aecc594dc7a949eb`、Python 3.13.16 下完整成功。此前在 PR 和 push 两次检查中失败的并发创建输出测试本次实际通过；修复让竞态注入按父目录文件身份匹配，并断言注入一次，未放宽生产独占创建或竞争文件保留规则。297 项 Python 检查中 284 项通过、13 项原生集成明确跳过；生产搜索 helper 和原生 Release 参数对照随后通过。该运行没有发行环境或凭据，只验证仓库检查，不是完整客户端编译或产品候选；原生集成的本机零跳过结果仍与其固定提交分别记录。

## 2026-10-16 当前修复的完整本机工具回归

固定父提交273163274fcb677bd93cd1076b81e503bc897fd5、源码10df321519820764578dc42eca40ff1e6bed0dc5，使用Python3.13.16、独立工作区私有TEMP，并显式提供已有编译的原生快照/Packer/包验证器夹具，完整unittest discover实际336项通过、零跳过，exit0，耗时274.870秒。测试包含本轮候选信任、卷根路径、快照marker初始化与进程生命周期修复。

该结果是本机工具回归，不是新提交的云端完整编译、真实账号迁移或首次发行。夹具复用了此前编译产物，没有据此宣称重新编译全部原生程序。此前系统TEMP及其他Python环境的WinError32/5清理错误仍保留，不归因已确认的外部服务，也不声称本次环境隔离修复了它们。
# 2026-10-17: review fixes, local regression

Parent `b48576c1a5799c556502715f0aa647085908a815`, source `10df321519820764578dc42eca40ff1e6bed0dc5`: Python 3.13.16 with isolated private TEMP and existing compiled snapshot/Packer/package-verifier fixtures completed 358 tests, zero skips, exit 0 in 209.745 seconds. This covers strict public PEM contents, candidate-commit root binding, authoritative Pages trust preflight before release writes, download signing disclosures and journaling before restore copies.

The native fixtures were not rebuilt in this run. Publisher messages about successful release/index verification come from simulated transports; no real release or channel update occurred. Real account recovery, power-loss durability, current product cloud candidates and complete Windows 11 acceptance remain unverified.

## 7.3.1 Linux 更新兼容限制

首版发行平台为Windows11 x64。7.3.1官方Linux启动器改用ready-package保护目录安装流程，FishGram当前下载暂存仍采用自己的事务路径，两者尚未适配；Linux保护目录的自动更新会失败。Linux产品构建和发行须先适配并验证这条流程。官方新增两处POSIX测试夹具问题保持官方源码，分别涉及GCC预编译头扩展名及echo处理-n参数，随Linux开发处理。

## 2026-10-20 手动程序恢复的短暂占用

本机稳定复现备份目录改名 error 5；真实子文件句柄可触发，释放后可改名。程序恢复只对备份目录轮换的 Windows 错误 5/32 最多重试约一秒，其他错误立即返回；持续占用时保留当前程序、已有备份和账户数据。事务日志写入不使用该重试。38 项恢复测试通过，包含真实句柄短暂释放、持续占用、轮换回滚和其他错误；追加 50 次真实句柄阻断及 20 次普通恢复通过。具体外部占用进程尚未确定。


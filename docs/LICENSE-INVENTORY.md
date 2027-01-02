# 对应源码的许可证库存

导出、签名与发布共用 `tools/license_inventory.py`。库存按 `source-manifest.json` 的每个固定 Git 节点检查实际归档正文；完整结果留在本机私有记录。它帮助定位材料，不判断许可兼容性或代替人工审查。

## 官方正文与归档绑定

`config/license-sources.json` 保存固定官方提交、HTTPS raw 地址、UTF-8 正文、SHA256、适用外链与归档路径。导出器只读取已提交的配置，将必要正文写入 `LICENSES/official/`，并生成 `licenseSupplements` 及每个成员的字节摘要。许可库存验证这些绑定，发行 gate 再复核全部内容；不能只把外链或 SPDX 标签当作完整许可正文。

当前配置固定以下官方材料。

| 材料 | 官方提交 | SHA256 |
| --- | --- | --- |
| Desktop App Toolkit `LEGAL` | `81c3a0ebf04dca9ffc49c9a06a922fea34b01892` | `dc56f7e72b7a0306e68273008ff81c68c8fc2bb04bfb7833452139ded9af9b21` |
| Desktop App Toolkit `LICENSE` | 同上 | `41046d5acf6e70c370f0ba5e5af400f03d6f1ee639b81b90ae3d2770c4b718f7` |
| jQuery PowerTip `LICENSE.txt` | `0f7cd704c56d4618ea37c9a0166191e4700a5dde` | 以已提交配置的完整摘要为准 |
| [QtBase BSD-3-Clause](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/LICENSES/BSD-3-Clause.txt) | `5af1a37e31a869cd6eb8a73d82e2c71a450e6634` | `9f0490f18656c6f2435bd14f603ef0c96434d1825615363dce43abb42ed1dcce` |
| [QtBase GPL-3.0-only](https://github.com/qt/qtbase/blob/5af1a37e31a869cd6eb8a73d82e2c71a450e6634/LICENSES/GPL-3.0-only.txt) | 同上 | `8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903` |
| [QtSvg GPL-2.0-only](https://github.com/qt/qtsvg/blob/ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00/LICENSES/GPL-2.0-only.txt) | `ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00` | `8177f97513213526df2cf6184d8ff986c675afb514d4e68a404010521b880643` |
| [QtSvg LGPL-3.0-only](https://github.com/qt/qtsvg/blob/ce2d9787bf7c6e4d9ab79b33b99ebbcfec7aef00/LICENSES/LGPL-3.0-only.txt) | 同上 | `da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768` |

官方来源：[Toolkit LEGAL](https://github.com/desktop-app/legal/blob/81c3a0ebf04dca9ffc49c9a06a922fea34b01892/LEGAL)、[Toolkit LICENSE](https://github.com/desktop-app/legal/blob/81c3a0ebf04dca9ffc49c9a06a922fea34b01892/LICENSE)、[PowerTip LICENSE](https://github.com/stevenbenner/jquery-powertip/blob/0f7cd704c56d4618ea37c9a0166191e4700a5dde/LICENSE.txt)。

## Qt 补丁的适用范围

7.6.0 新增的 `tdesktop/Telegram/ThirdParty/patches` 固定在 `0d3c64f3fc7703e7f54379b178bf8568ba6dda77`。该节点没有单独的许可正文。[QtBase 补丁](https://github.com/desktop-app/patches/blob/0d3c64f3fc7703e7f54379b178bf8568ba6dda77/qtbase_6.12.1/0069-backport-widgets-set-attributes.patch)与 [QtSvg 补丁](https://github.com/desktop-app/patches/blob/0d3c64f3fc7703e7f54379b178bf8568ba6dda77/qtsvg_6.12.1/0002-bound-dash-expansion-per-render.patch) 新增文件中的 SPDX 声明列出了表中的四种开源许可。正文取自 [Qt 6.12.1](https://github.com/qt/qt5/tree/v6.12.1) 固定的两个子模块。两处 GPL-3.0-only 正文完全相同，归档只存一份。

`patchEvidence` 将每份正文限定到具体仓库路径、提交和补丁文件 SHA-256。库存同时核对新增行中的 SPDX 标识，保留原始版权行和完整许可表达式。此记录只说明对应材料已归档，不推断其余补丁的许可或商业授权。升级补丁时须重新核对来源、适用范围和正文。

## 操作

PR 的 Repository checks 在已检出的递归提交上导出临时源码 ZIP，运行相同的许可预检，只在日志输出统计。合并后的产品候选仍独立导出并绑定源码。

先按[源码导出](SOURCE-EXPORT.md)生成固定提交 ZIP，然后检查：

```powershell
python tools/license_inventory.py --archive C:\path\to\staging\fishgram-source.zip --config config/license-sources.json --pre-export
```

未解决节点、缺正文、摘要不符、重复/不安全条目、未绑定的官方补充材料均停止发行。完整源码头中的 MIT 等正文可以作为已归档材料；只有版权行、简短声明或链接仍会阻止通过。新增或升级依赖后重新导出、核对结果；不得沿用旧归档的结论。

## 历史调查

父 `b7efe4e6ff4db6096fd4687c370963bf4a5e4f88` / 源 `04a73a1464d3ef31bdd4f98208ad377eabc115f5` 的私有固定 ZIP 含 41 个 Git 节点、15,761 个文件，SHA256 `3dd49d0b10efa6e39164375db32c02bb143f3bc4b412573949c1494d9229da37`。该归档尚无新许可配置和补充正文；当时发现 16 个未解决节点，不能通过当前发行 gate。历史 ZIP 保留原字节，不覆盖为新候选。

库存、导出与 gate 的合成测试通过不代表产品固定源码归档或完整发行验收通过。新候选的实际提交、归档摘要与库存结果须单独记录。

# 09 · SC2-Comet-package-manager

快照：`e291b63`（2026-04-12）。仓库**未见 LICENSE**，只读。
规模：6 files / 61 KB；`comet.js` 1,298 行 + 安装脚本。
仓库：<https://github.com/KimPlaybit/SC2-Comet-package-manager>

## 1. 是什么

源码级 Galaxy 包管理器，替代 Blizzard 内置依赖系统的离线工作流：

```text
comet setup        在当前地图建 src/ 工程骨架
comet package      把 src/ 打成 name-version.zip
comet publish      发布到本地/远端 registry
comet add <pkg>    解析依赖树 → 写 comet.lock → 解包到地图
comet install      按 lock 安装
comet update/outdated/remove/list/clean/version
comet shake        把现有 .SC2Map/.SC2Mod 变成 Comet 工程
```

包结构：

```text
src/scripts/            → scripts/
src/GameData/*.xml      → Base.SC2Data/GameData/
src/localizeData/enUS/  → enUS.SC2Data/LocalizedData/
其他 src/ 目录          → 原样
package.json            → name/version/packages
comet.lock              → 解析后的完整依赖树
```

它用 zip 做包、用 semver 做版本、用 lockfile 固定依赖，安装时把文件铺进地图
组件目录——**不碰 MPQ 容器**。

## 2. 设计亮点

- **离线 registry**：本地目录即可发布/安装，不依赖 Blizzard 登录；
- **lockfile**：每次 add/install 重新解析并写 `comet.lock`，记录完整依赖树；
- **语义化版本**：`parseSemver/compareSemver`，支持 `@version`；
- **shake**：把已有地图/模组反向变成 `src/` 工程，降低迁移成本；
- **零依赖**：只要求 Node.js，zip 读写自己实现（`buildZip/extractZip` + CRC32）；
- **安装器可审计**：README 明确列出 install.ps1/sh 做什么、不做什么。

## 3. 局限

- 只管理**源码/组件文件**，不管理 `.SC2Map` 容器、不管理二进制 mod 依赖；
- 没有运行时验证、没有编译检查、没有 Data 语义校验；
- 没有 LICENSE 文件，不能直接复用代码；
- 依赖 GitHub raw 安装脚本，企业/离线环境需要手动安装；
- 没有处理地图内 `DocumentInfo` 的依赖版本冲突（它管的是源码包）。

## 4. 对我们有什么用

| 场景 | 借鉴 |
|---|---|
| 生成的运行时 mod 复用 | 把 `AgentVibe_<map>.SC2Components` 里的技能/音效/升级做成“可版本化 pack”，用 lockfile 固定 |
| 多张图共享技能库 | 我们的 `custom_unit`/`coop` 生成物目前按图独立；可以抽公共 pack |
| 依赖可复现 | 在 `build/ab/*.json` 里记录 pack 版本 + hash，和 Comet 的 lock 思路一致 |
| 离线分发 | 不依赖 Arcade 的本地 registry，适合我们的“本地真机验收”路线 |

不建议现在引入 Comet 本身：它解决的是源码包分发，不是我们当前的容器/运行时问题。
但“**pack + lockfile + hash**”这个三件套，值得用在我们后续的技能/音效资产复用上。

## 5. 结论

它是“依赖管理”这一层的轻量答案，和我们的主线是正交的。
现在只需记住它的 lockfile 模式；等我们开始做“跨图共享技能包”时再回来。

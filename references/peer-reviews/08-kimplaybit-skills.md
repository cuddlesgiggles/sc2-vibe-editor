# 08 · Starcraft-2-Editor-Skills（KimPlaybit）

快照：`16b468c`（2026-10-06）。仓库**未见 LICENSE**，按“保留所有权利”对待，只读。
规模：36 files / 383 KB；33 个 md / 9,322 行。
仓库：<https://github.com/KimPlaybit/Starcraft-2-Editor-Skills>

## 1. 是什么

GitHub Copilot / Claude Code 的技能包，不是执行器：

- `.github/agents/`：12 个 agent
  （galaxy-expert、galaxy-ai-scripting、galaxy-code-splitter、
  galaxy-combat-and-units、galaxy-naming-convention、galaxy-spawner-wave、
  galaxy-ui-designer、sc2-localization-expert、sc2-teacher、
  sc2data-designer、sc2data-expert、sc2data-wizard-expert）；
- `.agents/skills/`：20 个 skill
  （Galaxy 语言/组织/触发器/单位/玩家/AI/游戏系统/UI/Actor/声音/点区域几何/
  数学字符串/调试；本地化；单位参考；Data 的 units-abilities/effects-weapons/
  behaviors-validators/actors-visuals/wizards）。

安装方式：Copilot CLI `/plugin install`，或把 `.agents/`、`.github/` 复制到项目根；
Claude Code 通过 `.claude-plugin/plugin.json` 指向同一份文件。

## 2. 内容质量

- `sc2data-units-abilities/SKILL.md` 33 KB，开头就给“Source of Truth:
  CatalogsData XSD Schema”，要求每次改 XML 都对照 XSD，禁止猜字段；
- 推荐“一个单位一个 XML 文件”，把 unit/weapon/effect/abil/behavior/actor/model/sound
  放在同一文件，用 `GameData.xml` 的 `<Includes>` 注册；
- 给出 Red Hat XML 的 schema 校验工作流：Problems 面板→定位错误类型→查 XSD→改→再验；
- `sc2-units-reference` 27 KB，列多人单位/建筑 catalog ID、种族、属性、资料片；
- Actor/visual、sound/camera/environment、UI/dialog 都有独立 skill。

它不是“百科摘抄”，而是可执行的作者工作流；但**没有代码、没有工具、没有验收**。

## 3. 对我们有用的部分

| 用途 | 怎么用 |
|---|---|
| XML 字段审计 | 用它的 XSD-first 清单检查我们生成的 UnitData/AbilData/EffectData/BehaviorData/ActorData |
| 文件组织 | 我们现在按类型写 `UnitData.xml`/`AbilData.xml`…；可以评估“一单位一文件”是否更利于 diff/维护 |
| 单位 ID 参考 | `sc2-units-reference` 可作为我们 `PARENTS/MODELS` 表的补充来源（只读核对，不抄文本） |
| Actor/视觉 | 我们缺 ActorData 链；它的 `sc2data-actors-visuals` 可作为字段清单 |
| 教学/诊断 | `sc2-teacher` 的排查路径可对照我们的错误分类 |

## 4. 局限

- 纯提示词，不能改图、不能编译、不能跑游戏；对“是否真的生效”零保证。
- 依赖外部 wiki/XSD/链接；离线时只能靠模型记忆。
- 没有许可文件，不能把内容复制进我们的技能包；只能自己重写要点。
- 面向人类编辑器工作流，不是 headless 生成管线。

## 5. 结论

它是“知识层”的对照物：告诉我们一个成熟的 SC2 作者技能包应该覆盖哪些域。
我们的优势是执行/验收；短板是 Data/Actor 知识的系统化。
建议：用它做**检查清单**，不搬运文本；把我们的 `sc2data` 生成器按 XSD
逐字段审计一遍，尤其是 Actor/视觉层。

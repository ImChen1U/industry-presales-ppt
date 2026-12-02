# 企业 PPT 制作与审稿技能

把资料和母版交给 AI，让它制作可编辑的 PowerPoint。适合企业汇报、产品发布、行业售前和项目评审。已有一份 PPT 时，可以只改一页、一条连线，或先审稿、指出哪句话缺依据。

**[下载技能 ZIP](https://github.com/ImChen1U/industry-presales-ppt/releases/latest/download/industry-presales-ppt.zip)**　·　[发给 AI 的完整使用指南](使用指南-发给AI.md)　·　[版本记录](https://github.com/ImChen1U/industry-presales-ppt/releases)

## 第一次怎么用

**用 Codex**，复制这句话发给它。装好后，把你的材料拖进对话。

```text
请从 https://github.com/ImChen1U/industry-presales-ppt/releases/latest 下载发布附件 industry-presales-ppt.zip，解压后把整个 industry-presales-ppt 文件夹安装到我的 Codex 技能目录。请读回版本和配套技能指南，准备好后我会发材料。
```

**用其他 AI**，下载上面的 ZIP，把它和材料一起作为附件发送，再复制这句话。

```text
请解压技能包，先读 industry-presales-ppt/SKILL.md。根据附件做一份 6 页的管理层汇报，讲清本次进展和需要决定的事项。请交付可编辑 PPTX。
```

如果工具只能读文档，把解压后的 `SKILL.md` 发给它即可先写逐页文案和版式。生成 PPTX 需要工具具备文件制作能力。Codex 安装后，新对话里可以用 `$industry-presales-ppt` 点名调用。

## 一次配好常用 PPT 技能

想把配套技能也装好，在 Codex 里发这一句即可。以后做稿只需说需求。

> 请安装或更新企业 PPT 主技能，再用包里的配套安装器补齐全部适用于当前用途的 PPT 技能。复用已有安装，检查可用入口，最后告诉我哪些能力能用。

新版可按任务选用 **PPT Master、花叔设计、大施 PPT、PPTX from Layouts、Anthropic PPTX**。已有的提案、主题、排版、动效和右侧点选编辑也有各自入口。比如“先给我看三个版式”会走视觉样页，“严格沿用这份公司母版”会读取其真实版式和占位符。企飞提案按原作者的非商业许可证及另行授权条件使用。[完整清单、来源与实际调用方法](references/skill-integrations.md)

## 三个常用说法

| 你想做什么 | 可以直接发给 AI |
|---|---|
| **从零做稿** | 用企业 PPT 技能给经营会做 5 页汇报，目标是确定下季度先投哪一项。用附件数据支持建议，沿用公司母版，输出可编辑 PPTX。 |
| **只改一处** | 只改第 3 页架构图的底栏。把两条功能描述改成用户得到的收益，每条一句，沿用原字号，另存修订稿。 |
| **上会前审稿** | 先只审不改。对照原始材料，按页指出影响领导判断的问题。哪些数字缺依据，哪些口径要找人确认？ |

要做现场放映，可以加一句“短淡化切页，讲到哪一层架构就按键显示哪一层”。想边看边改，可以在支持在线编辑的宿主里点选对象提要求，或在聊天里写“页码＋对象原文”。

## 没有自己的材料也能试

下载[三页待审稿](evals/fixtures/审稿练习-待审稿.pptx?raw=true)和[配套会议材料](evals/fixtures/审稿练习-会议材料.md)，一起发给 AI，说“本次会议只有一个治理名额，请先只审不改”。你可以看它是否能解释优先顺序，核对成效数字，并找出需要业务负责人确认的地方。另有[局部改稿练习](assets/局部改稿练习.pptx?raw=true)和[放映动效练习](assets/放映交互与动效练习.pptx?raw=true)。

需要复用个人风格时，直接说“以后现场稿默认手动翻页”，或“把这份定稿第 2 页收藏为我的架构样板”。本地模式会记录个人偏好和样板所在文件、页码。换个项目也能按页型找到它。[个人库说明](references/personalization.md)

本项目自有代码和文档采用 [MIT 许可证](LICENSE)。

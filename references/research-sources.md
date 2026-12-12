# 技能方法参考

核验日期：2026-10-28。以下是方法来源与可选工具，不是已安装依赖；未复制其脚本、素材或整段技能指令进入本包。

| 来源 | 本包参考点 | 使用边界 |
|---|---|---|
| [OpenAI skill-creator](https://github.com/openai/codex/blob/main/codex-rs/skills/src/assets/samples/skill-creator/SKILL.md) | 简短入口、按需引用、可移植脚本、验证与独立用例 | 本包独立可用，不绑定Codex版本或私有运行时 |
| [Anthropic skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator) | 真实任务用例、反馈迭代、基线比较、触发边界 | 不照搬其CLI/评审器，不声称已跑其benchmark |
| [Alibaba skill-upper](https://github.com/alibaba/skill-up/tree/main/skills/skill-upper) | 区分记录/评测/改进，保留断言，证据支持后才接纳修改 | 可选大型评测框架，安装/观察/外部运行需另有授权 |
| [EvoSkill](https://github.com/sentient-agi/EvoSkill) | 从失败轨迹生成候选技能并验证的框架思路 | 以编码Agent为主要用途，此次仅调研，未作为PPT必需依赖 |

本地已有的提案、版式、主题及可编辑演示文稿技能也用于方法对照：保留按阶段加载、品牌一致、原生编辑与实际验收的思想；不继承与本任务无关的强制审批、整套工具安装或固定页型。

本技能内容依据真实售前PPT迭代反馈重新编写。客户资料、品牌Logo、母版、商业截图与客户度量数据不随包分发。未来如复制第三方文件，应单独核对并保留其许可证与署名；本文件不是第三方代码分发授权。

## 2026-12-01 企业汇报与可编辑制作

以下原始资料经公开页面核对。企业案例借鉴信息组织、图形和数据表达，客户的功能范围和实绩仍从该项目取得。

| 要解决的问题 | 可直接复用的做法 | 一手资料 |
|---|---|---|
| 管理层没时间读一屏功能 | 先交代本次需要作出的决定、能支撑判断的证据，以及选项代价。细节放在后页或讲稿。 | [Duarte 面向高管演示](https://www.duarte.com/blog/how-to-effectively-present-to-senior-executives/) |
| 技术页有标题却没有主张 | 用一句可验证的话组织本页，放一张能让人看见依据的图或记录。模板标题锁定时可用作小标题。 | [Assertion–Evidence 官方示例](https://www.assertion-evidence.com/) |
| 图表颜色多、图例难找 | 为强调项保留一种强调色，能直接标值就标值，保留单位与时间范围。 | [IBM Design Language 数据可视化](https://www.ibm.com/design/language/data-visualization/design/basics/) |
| 架构图节点混杂、箭头含糊 | 标明系统边界与用途，让每条线可读成一句有方向的业务或技术陈述。按读者需要选视图。 | [C4 表示法](https://c4model.com/diagrams/notation) · [Azure 架构制图](https://learn.microsoft.com/en-us/azure/well-architected/architect-role/design-diagrams) |
| 跨组协同页像功能清单 | 用一次事件讲清影响、交接记录、后续事项和负责人。当使用正式 BPMN 时按其规范表达池和流。 | [Atlassian 事件复盘](https://www.atlassian.com/incident-management/handbook/postmortems) · [OMG BPMN](https://www.omg.org/spec/BPMN/2.0.2) |
| 修改一根线牵动整图 | 给常改的对象命名，使用连接符与形状锚点；在选择窗格核对对象和层叠顺序。 | [Microsoft 选择对象](https://support.microsoft.com/en-us/powerpoint/select-individual-objects-on-a-slide) · [PowerPoint 连接符](https://support.microsoft.com/en-us/powerpoint/draw-or-delete-a-line-or-connector) |
| 用户要点选后让 AI 修改 | 提供可继续编辑的演示稿；在线选中元素后使用 Ask for changes，本地预览按宿主支持的选区或标记反馈。 | [OpenAI Slides](https://help.openai.com/en/articles/20001605-creating-and-collaborating-on-slides-in-chatgpt) · [本地文件预览](https://help.openai.com/en/articles/20001278-creating-and-editing-documents-spreadsheets-and-presentations-with-chatgpt-work) |

### 从公开制作方式选择执行路径

- 需要企业内离线移交并继续改图时，原生 PowerPoint 对象是适合的输出。PptxGenJS 能生成形状、文字、表格和图表。若本机已有合适的 PPT 制作技能和运行时，直接复用；验收时抽查实际元素类型和文本。[PptxGenJS 官方仓库](https://github.com/gitbrent/PptxGenJS)
- 网页演示重视浏览器呈现、代码和交互时，可考虑 Slidev。常规 PPTX 导出按页生成图片；支持的版本在 CLI 中另有可编辑导出，复杂页面可能逐页退回图片。交付前逐页核实，特别是需要点改的结构图。[Slidev 导出文档](https://sli.dev/guide/exporting.html)
- 对既有 PPTX 套版或局部修改，可借鉴公开 `pptx` 技能把内容提取、对象编辑、结构校验和页面渲染分开的做法。这里只收录可迁移的方法；宿主接口、授权和实际可用依赖按当前环境确认。[Anthropic 公开 PPTX 技能](https://github.com/anthropics/skills/tree/main/skills/pptx)


## 2026-12-02 个人偏好与样板复用

| 公开做法 | 本技能采用的做法 |
|---|---|
| 个人、工作区、模板和当前提示可以提供不同层次的偏好。[Gamma](https://help.gamma.app/en/articles/16951228-what-are-custom-instructions-and-how-do-i-use-them) | 将当次要求、个人默认值和共用制作方法分开管理。 |
| Copilot 从完整样板页了解布局和品牌呈现。[Microsoft PowerPoint](https://support.microsoft.com/en-au/powerpoint/copilot/keep-your-presentation-on-brand-with-copilot) | 按页型引用本人认可的定稿页，并记录具体复用原因。 |
| 可将修正记录为索引和按主题取用的经验。[Claude Code](https://code.claude.com/docs/en/memory) | 每次只读取与当前任务有关的本地偏好和样板。 |
| 完成复杂任务后可以把操作经验整理为技能并持续修订。[Hermes Agent](https://github.com/NousResearch/hermes-agent) | 将经过验证的操作方法纳入共用技能，单次审美反馈按个人或项目处理。 |

## 2026-12-12 视觉构图与校样

- [IBM Carbon 网格与构图](https://www.carbondesignsystem.com/building-blocks/foundations/2x-grid/guidelines)提供了对齐、邻近关系和不对称构图的示例。见章借用其组织方式，字号和间距取自本稿。
- [Datawrapper 的重点色示例](https://www.datawrapper.de/blog/emphasize-with-color-in-data-visualizations)展示了如何用饱和度和对比度引导读者。见章把这个判断用于数据页的重点与背景。
- [W3C 中文排版需求草案](https://www.w3.org/TR/clreq/)供检查中文断行和标点位置时参考。最终以实际渲染为准。

[视觉样例](visual-examples.jpg)采用包内虚构的月报数据与告警交接练习。光纤配图为 AI 生成的示意素材，与实际产品、客户和现场无关。

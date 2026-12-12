# 配套技能与调用方法

平时只需说“用 FolioWeave 做这份演示稿”。技能调用标识为 `industry-presales-ppt`。总入口负责理解会议、保护原稿、核对证据和交稿。用户提出具体需求时，AI 选择对应的制作步骤。例如，把现有 PPTX 第三页的两个文字改掉，直接走「局部编辑」。给高管看三种风格时，用同一页内容出样，选定后才套整稿。

## 一项任务用哪个工具

先按 [结构图指南](diagrams.md) 执行返回的 `diagram_plan`。普通制稿也要判断关系，用户不必输入“画架构图”。`plan` 在获准页内选图，`template` 仅使用母版可编排区，`local` 保留未指定对象，`audit` 只提意见。专门配色、插画或动效等任务维持原范围。

新稿和整体重设计再按[版式判断](design.md)定构图，制作后按[视觉审查](delivery-review.md)检查实际画面。路由返回的 `visual_review` 提供本任务的入口和适用范围。已指定母版只在允许的区域排版，局部修改只核对受影响区域。

| 用户要的结果 | 任务标识与首选入口 | 做完怎样检查 |
|---|---|---|
| 先给讲法与画面 | `outline` 用材料中的关系安排主图及页序。 | 每页能说清第一眼看到什么、沿哪条路径读、依据在哪里。 |
| 专做一张架构或关系图 | `diagram` 比较构图，选择图例后用宿主原生对象制作。 | 用一条实例走完整条路径，再检查关键节点与连接符。 |
| 只审一份稿 | `review` 对照原材料找漏画、错画和无依据连接。 | 指出页码、依据及建议，保留原文件。 |
| 竞争性提案，讲清为什么值得选 | `proposal`。先用本技能梳理评审人、关键选择和证据。适用授权已确认时可接入企飞 `qifei-proposal-v2`，所需访谈入口为 `grill-me-lite`。 | 每个主张对应客户资料、差异依据或具体取舍。 |
| 统一本次发布会的字体和配色 | `theme` → `theme-factory`。从公司母版提取固定项，在可调整范围里选取色板和字体。 | 对照标题、正文、图表和强调色，用同一页检查对比度和中文字体。 |
| 看三种明显不同的风格，再挑一个 | `style-preview` → 花叔设计 `huashu-design`；也可用 `ppt-visual`。用同一页文案、数字和原图比较构图。 | 预览可先交 HTML 或图片。要 PPTX 时另做原生导出，抽查标题、数据和节点能选中。 |
| 定一页的图文布局和视觉主次 | `layout` → `ppt-visual`，按听众要做的判断选择整幅实图、左右对照、流程或其他构图。 | 缩小后能读出主结论，放大后能找到支撑证据。 |
| 从头做一套可编辑 PPTX | `native` → PPT Master，或 Anthropic `pptx`。按实际入口生成文件，复杂结构图同时参考[架构图指南](diagrams.md)。 | 回读标题、关键数字和连接线；抽查原生对象、逐页渲染。 |
| 严格沿用客户的公司母版 | `template` → `pptx-from-layouts`。新母版先用 `pptx-profile` 列真实版式，再用 `pptx-author` 对照版式写大纲，最后填占位符。 | 核对实际版式关系、品牌元素和每一条正文。发现漏项、排版拥挤或残留 HINT 时，用 `edit` 在母版副本原位修复。 |
| 只改既有 PPTX 的某一页或某个对象 | `edit` → Anthropic `pptx`，也可选 PPT Master。定位页、原文和所在形状，改副本，保留母版与其他关联对象。 | 对比指定改动和受保护部分。表格、图表要检查数据、编辑状态与外观。 |
| 新稿可在浏览器逐页编辑、再导出 | `browser-edit` → 大施 `dashi-ppt`。按完整 Dashi 工作流制作新稿或打开同格式的源稿。只改浏览器原稿局部时使用 `browser-edit --local`。保留 HTML 和素材。 | 在浏览器里改一处并保存、重开；导出时核对选定页、数字单位、原文和原生对象。发现示例词或单位变化，修正后重导，必要时走原生制作。 |
| 在 Codex 右侧选中对象，对 AI 说怎么改 | `live-edit` → 宿主 `presentations:Presentations`。核对画布绑定和写权限，把修改写回同一份稿。 | 回读所选对象的改后文字或位置，在同一画布确认。只读或无画布时可用「页码＋对象原文」修改本地 PPTX。[右侧编辑说明](live-editing.md) |
| 讲到一层才出现，或切页短淡化 | `motion` → `motion-design` 规划按键顺序，`pptx-motion-lite` 给离线 PPTX 添加原生切换或动画。 | 核对起始、每次触发、终态与手动翻页，按目标播放器记录实测范围。 |
| 需要封面图、场景配图或独立插画 | `illustration` → 宿主 `imagegen`。将生成图片作为独立可替换素材，使用者提供的产品界面与业务证据原样保留。 | 确认配图适合本页叙事，示意、实拍和产品截图身份清楚。标题和标注用可编辑文字。 |

只有一处具体修改时，按范围直接交付。明确选定母版或只要一种方向时可直接走套版或排版。一个需求包含两个阶段时，把上一阶段已确认的产物交给下一阶段。例如先用花叔确定图文比例，再让模板工具把同一份内容放入真实母版。只保存 HTML 样页时，交付物写明 HTML。

## 安装与更新

主技能的版本检查、更新和回退见[更新指南](updates.md)。下列安装器用于补充其他制作技能。装好主技能后，在它的目录按需执行。Codex 可直接接收 README 中的自然语言安装指令。安装器按固定的 GitHub 提交取文件，已存在的入口保留。制作阶段按所选工具的说明检查 Node、Python、浏览器或 Office 渲染器等运行环境。

```bash
# 查看计划
python3 -B scripts/provider_install.py
# 在 Codex 个人技能目录补齐公开配套
python3 -B scripts/provider_install.py --apply all
# 只补本次需要的一项
python3 -B scripts/provider_install.py --apply pptx-from-layouts
# 看所有制作任务，或定位本机工具
python3 -B scripts/skill_routes.py list
python3 -B scripts/skill_routes.py choose template
```

安装命令调用 Codex 自带的 skill-installer。可用 `--installer 路径` 指向它的 `install-skill-from-github.py`，用 `--dest 目录` 指定技能安装位置。指定新目录后，用 `choose template --root 目录` 查那里的入口。在其他 AI 中也能按上表和原作者说明手动安装，或直接阅读相应的设计方法。宿主的在线画布和生图工具分别由宿主提供。

制作时按具体技能准备运行环境。大施需要同一个终端能找到 Node.js 20 或更新版以及 npm，首次制作时由大施自身的脚本安装已锁定的依赖。花叔的可编辑导出需要 Node、可用的浏览器和相应的浏览器及 PPTX 库。严格套母版时，安装器会保留仓内三个技能和模板的相对位置。若已有同名自定义目录，按提示核对来源后再处理，原稿和自定义目录可继续使用。

读取路由结果中每一阶段的选中入口，按需读对应的 `SKILL.md` 并执行。入口存在只代表能找到说明。宿主需确认工具可调用，本地需检查本次涉及的运行时和资源。交付时区分已读规则、实际生成文件、内容核对与目标软件实测。

## 来源与使用条件

下列链接可直接核对作者的使用说明。用于复现安装的完整提交号和路径记录在[安装器](../scripts/provider_install.py)。配套项目按各自许可分发，公共 ZIP 包含本项目的调度、指南和检查工具。

- 新稿、视觉和主题分别见 [PPT Master](https://github.com/hugohe3/ppt-master)、[PPT Visual](https://github.com/claude-office-skills/skills/tree/9c4c7d5cd2813a8936bf2c9fdb174ea883b85a11/ppt-visual)、[花叔设计](https://github.com/alchaincyf/huashu-design)、[Theme Factory](https://github.com/anthropics/skills/tree/6e83444ffacecd38b93d1be8381967de84a427f6/skills/theme-factory)。
- 模板制作与已有 Office 文件的原位编辑各有专门流程。[PPTX from Layouts](https://github.com/tristan-mcinnis/pptx-from-layouts-skill) · [Anthropic PPTX](https://github.com/anthropics/skills/tree/6e83444ffacecd38b93d1be8381967de84a427f6/skills/pptx)
- 大施仓库采用 AGPL-3.0，随附导出器有单独的专有许可。导出器只随完整 Dashi 工作流处理在该工作流中制作的稿件。[大施 PPT](https://github.com/chuspeeism/dashi-ppt-skill) · [导出器使用条件](https://github.com/chuspeeism/dashi-ppt-skill/blob/d2b75389ca056a3a8fb5b997b79a098acce0c189/skills/dashi-ppt/project/packages/html-deck-to-pptx/LICENSE)
- 企飞采用 PolyForm Noncommercial 1.0.0，作者要求商业使用事先取得书面授权。企业售前默认用本技能自带的提案方法。当前用途已获适用授权时，可执行 `python3 -B scripts/provider_install.py --apply qifei-proposal-v2 --qifei-allowed`，再执行 `python3 -B scripts/skill_routes.py choose proposal --qifei-allowed`。[企飞提案及授权说明](https://github.com/chenxupeng1990-eng/qifei-proposal-skill)
- 讲解节奏与原生动画分别由两个专长配合。[Motion Design](https://github.com/LottieFiles/motion-design-skill) · [PPTX Motion Lite](https://github.com/yinzige/pptx-motion-lite)

# 让每个人的改稿经验变成自己的 PPT 技能

用户照常制稿、挑方案、改标题或调整图文。AI 在当前任务中辨认哪些是本人主动选择且实际保留的改法，把它们记入当前用户的本地档案。不同项目多次出现同一习惯后，系统会生成该用户的个人 `SKILL.md`。下一次仍可只说“用 FolioWeave 做这份稿”。

## 先用对档案

个人电脑或独立系统账户使用默认库 `~/.local/share/industry-presales-ppt/library.sqlite3`。多人共用一个系统登录时，让宿主传入稳定的个人标识，或者在对话里指定“本次用我的档案 lin”。当前任务的所有读写都使用同一档案。身份不清时，先确认使用者或把改动留在当前项目。新会话可以由宿主继续传同一代号，或由本人再次指明。

`--profile lin` 写在子命令前，优先于环境变量 `ENTERPRISE_PPT_PROFILE`。`ENTERPRISE_PPT_LIBRARY` 可改变基础库路径；指定档案后，每个代号在该位置旁拥有独立库。档案代号适合区分同机使用习惯；需要对其他人限制文件读取时，使用独立系统账户和相应的文件权限。

## 怎样判断这次修改该学什么

| 实际发生的情况 | 本次处理与下次使用 |
|---|---|
| 用户说“这份验收稿必须静态”“这个客户规定标题锁定”。 | 原样执行项目约束。该要求只写项目信息。 |
| 用户把一页密密麻麻的图例改成图旁短注，并保留在当次成稿。 | 记下一次可归因于本人的版式选择。下一独立项目作出相同选择时，重新计算是否成为个人习惯。 |
| 用户给出 A、B 两份文件，说明 B 是自己改过的定稿。 | AI 对照同页的原生对象、文字或渲染，核对被接受的变化。只有最终稿且没有原稿、具体指示或可核对的选择时，只能按现有材料制稿。没有后台监视 PowerPoint、聊天或文件夹。 |
| 用户说“这版好多了”，同一轮换了标题、图片和配色。 | 当前方案可以继续，偏好归因仍不明确；从反馈能够确定的具体改法才进入观察。 |
| 用户说“以后给我做现场发布稿都手动翻页”。 | 直接记为明确个人偏好并回读。从当次起就能用。 |
| 用户说“把定稿第 2 页收藏为架构样板”。 | 保存源 PPTX 的位置、页码、摘要及认可理由。以后按页型打开这张本地页参考其构图。 |

当前要求、客户指定母版和必须保留的事实优先。其余可自由决定的部分，先用本人明确设定的偏好，再用已学到的相同场景规则。自动归纳时限定场景，需要时再限定页型；同一维度同时有通用与专属习惯时，优先应用本页适用的做法。

## 怎样从定稿里学习个人审美

有前后两版时，把同一页放在一起，结合本人的话，逐项核对哪些变化由本人决定、哪些留在了定稿。例如用户说“选 B 的左图右文，图放大到占大半页，其他按公司模板”。若定稿确实如此，就记下构图和图文比例。颜色和字体沿用了公司模板，跳过这两项。若只说“选 B”，而两个方案同时换了多项设计，不把整套样式逐项记为偏好。

| 本人实际保留的选择 | 用哪个维度 | 下次如何用 |
|---|---|---|
| 把主图移到左侧，文字放到右侧 | `composition` · `image-left` | 先试左图右文。主图位置和占多少空间分开判断。 |
| 将深底浅字换成浅底深字 | `palette` · `light` | 在允许调整的范围里沿用明暗关系，按本次品牌和图表含义定色。 |
| 明确选了宋体类标题配黑体类正文 | `typography` · `serif-title` | 用目标环境可用的同类字体试排，检查中文缺字、折行和投影可读性。 |
| 图与正文从各占一半改成图占大半 | `image-ratio` · `image-led` | 看内容区里图与说明的相对面积，先给图更大空间。保持原图宽高比和需核对的字段。 |

图文比例也可选 `equal` 或 `text-led`。本人偏爱用实图讲解功能时看 `imagery`，偏爱精简细节时看 `density`。换字体后自动折行、为放下长表临时缩字、渲染时字体替换都不足以推断本人审美。遇到“标题只加字重，不放大”这样的具体习惯，可以按下文的方法记录，不必凑成一种字体搭配。

下次起稿时，把已生效的习惯先用在匹配的代表页，看真实内容能否读清。若沿用大图会挤掉必要说明，本页先保证证据完整。AI 主动做的适配、自动沿用旧偏好和用户没有反对，都不增加票数。

## 怎样记住本人明确排除的做法

例如用户在两份独立的现场发布稿里都明确要求“产品页别再做成一排等宽方框”。核对两次成稿都已落实后，下一次同类产品页可以避开等宽分栏。若资料里有一张关键界面，可放大它并用短注标出操作入口。不能从这项排除推断本人偏爱深色背景或固定的主图位置。

- 只有本人点名否定某种做法，且最终稿确实撤掉时，才用 `--avoid --source user-request`。未入选的备选版、AI 内部试排、一次“感觉不好”、客户规定和为容纳内容而暂时换图都不计。本人明确指定的长期规则仍用 `prefer`。
- `architecture` 覆盖[结构图指南](diagrams.md)的十二种关系。可按 `catalog` 的标识或图名记录，如 `handoff` 对应“跨角色泳道图”，`dependency` 对应“依赖拓扑图”。先看材料支持哪种关系。没有回传证据就不能为迎合偏好画闭环。
- 每个项目、场景、页型和维度只留一次决定。同一维度同时说“不要甲，用乙”，若已明确最终要用乙，记录乙即可。当用户只明确排除甲，替代方案由 AI 决定，则仅记录排除甲。后续改口覆盖原选择。需要撤销时沿用同一范围的 `retract`。
- 在同一场景与页型下，正向和排除项共用最近五个独立项目的窗口。具体做法与方向都一致、至少两个项目支持且严格过半时才生效。平票时不采用该范围的推断。`recall` 中的 `direction` 为 `avoid` 时按 `text` 避开对应做法，`prefer` 时优先试用。同一维度以适用的页型规则为先。
- 旧库会保留已有记录。新增图型及排除项单独存放，回退至 2.1 时旧程序只识别旧词表的正向记录。回到 2.2 后再查看和撤销新增项。

## AI 在起稿和改稿时怎么用

以下命令从技能目录运行。示例使用匿名档案及独立项目代号。除非用户确实在当前项目作出并保留了选择，只把命令作为说明阅读。

每次 `observe` 都按实际情况标明来源。本人亲手改用 `--source user-edit`，本人要求并经核实已落实用 `--source user-request`，从方案中选定并保留用 `--source user-selection`。来源由 AI 对照当前任务核实，脚本只校验取值。字体搭配、图文比例、2.2 增加的九种关系图以及排除项必须给出来源。旧维度的原有正向命令仍可省略来源。所有维度都拒绝传入 AI 自选、模板或未知来源。

```bash
# 起稿时读取这位用户、这类会议和页型的偏好
python3 -B scripts/personal_library.py --profile lin recall --scene 现场发布 --page-type 架构图

# 查看可用的通用场景、页型、维度和选择值
python3 -B scripts/personal_library.py catalog

# 应用户要求把架构图改成按层呈现，改后核对并记录最终选择
python3 -B scripts/personal_library.py --profile lin observe --project project-a --scene 现场发布 --page-type 架构图 --aspect architecture --choice layers --source user-request

# 如分层架构后来被还原或发现是客户硬性规定，撤回本项目的这条记录
python3 -B scripts/personal_library.py --profile lin retract --project project-a --scene 现场发布 --page-type 架构图 --aspect architecture

# 本人在产品页明确排除等宽分栏，已在成稿落实。下次独立项目有相同反馈时换用新的项目代号
python3 -B scripts/personal_library.py --profile lin observe --project project-c --scene 现场发布 --page-type 产品页 --aspect composition --choice grid --avoid --source user-request

# 若事后确认是该项目的特例，取消这次观察
python3 -B scripts/personal_library.py --profile lin retract --project project-c --scene 现场发布 --page-type 产品页 --aspect composition

# 另一份产品稿中，本人选了左图右文，另要求主图占大半页。核对定稿后，分别记录这两个决定
python3 -B scripts/personal_library.py --profile lin observe --project project-b --scene 行业售前 --page-type 产品页 --aspect composition --choice image-left --source user-selection
python3 -B scripts/personal_library.py --profile lin observe --project project-b --scene 行业售前 --page-type 产品页 --aspect image-ratio --choice image-led --source user-request
```

同一项目使用同一代号；改版、复制文件、改稿轮次和不同页面都不能充当新项目。同一项目内，若先选分层图、又改成流程图，用相同项目、场景、页型和维度重新观察，保留最后的选择。AI 自己主动套用旧习惯后用户没有改动，也不产生新的一票。

每种习惯最多参考最近五个有相关修改的独立项目。一种做法得到至少两个独立项目的支持且严格过半时，自动生效。例如甲在两个发布项目都选分层、乙在自己的两个项目都选流程，甲和乙下次分别得到分层图和流程图。若甲在两个新项目中转向流程，此时四个项目各占两票，初稿会先按本次内容选图。用户明确要求的做法或公司母版始终优先。

### 词表以外的写法和排版方法

遇到用户反复打磨一种具体写法，例如“结论后紧跟依据和下一步”，先查看同场景的候选，以便复用相同的标识和措辞。确认本项目最终确实采用了该方法后，AI 用一句去除项目专有内容的通用步骤记录。规则中只描述制稿方式，排除客户名、数据、地址、原文和外部操作。第一次可作候选；和版式习惯一样，达到独立项目门槛才自动用于新稿。

```bash
python3 -B scripts/personal_library.py --profile lin method-candidates --scene 项目评审 --page-type 总结页
python3 -B scripts/personal_library.py --profile lin method-observe --project project-a --scene 项目评审 --page-type 总结页 --key conclusion-evidence-next --rule '先写本页结论，再给出依据和下一步。' --verified
python3 -B scripts/personal_library.py --profile lin method-retract --project project-a --scene 项目评审 --page-type 总结页 --key conclusion-evidence-next
```

`--verified` 表示 AI 已据当次实际修订完成检查。无法核实属于本人或哪些变化被接受时，保留项目上下文，继续完成本轮任务。

## 查看、纠正与复用

| 想做什么 | AI 如何处理 |
|---|---|
| “我现在有哪些习惯？为什么会用这个？” | 用 `list` 查看已生效条目，或用 `recall` 查特定场景；注明是本人指定、自动归纳还是收藏样板。归纳项可说明适用场景和支持项目数。 |
| “把我的个人版技能给我看。” | 用 `edition` 查看路径和修订号。个人文件在实际数据库路径旁的 `<数据库文件名>.skill/SKILL.md`。有效个人指导内容变化时修订号增加，相同选择的重试和单纯票数变化沿用修订号。 |
| “这个习惯是上次客户要求的，把它删掉。” | 对应项目可用 `retract` 或 `method-retract` 扣除一次证据；要忘掉整条习惯时，先回读 ID，再用 `forget --id` 删除并回读。 |
| “以后……”“把定稿第 2 页收藏起来。” | 用 `prefer` 或 `sample` 保存明确偏好或选定的定稿样板，遇到同类任务可直接参考。 |

```bash
python3 -B scripts/personal_library.py --profile lin list
python3 -B scripts/personal_library.py --profile lin edition
python3 -B scripts/personal_library.py --profile lin prefer --id live-transition --scene 现场发布 --text '切页用短淡化，由演讲者按键推进。'
python3 -B scripts/personal_library.py --profile lin sample --id architecture-layers --page-type 架构图 --file ./已定稿.pptx --page 2 --reason '左侧标出层级，右侧给每层对应的业务证据。'
python3 -B scripts/personal_library.py --profile lin forget --id live-transition
```

收藏页记录源文件位置，移动或替换原稿后需重新关联。个人版按档案在本机生成；只转发公开技能 ZIP 时，同事从自己的记录开始。个人化需要具备持久本地存储与相应脚本执行能力的宿主。

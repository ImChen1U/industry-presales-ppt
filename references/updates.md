# 见章版本更新与回退

## 先认清安装方式

- **旧版首次迁移。** 2.0 及更早版本没有本体更新器。拿到正式新包后，先看现有 `SKILL.md` 和来源。普通安装先将整个原目录备份到技能扫描范围外，对照原始发布包找出本机改动。将可信新包解压到临时目录，核对版本和校验文件，再安装到原位置。本机自定义指南、练习稿放在清单之外单独保留，个人档案仍用原路径。套件或注册中心托管的目录按原安装工具升级，不能只替换文件。
- **普通 ZIP 安装。** 保留 `industry-presales-ppt` 文件夹、`release-manifest.json` 和全部文件。默认支持 `$CODEX_HOME/skills`（未设置时为 `~/.codex/skills`）、`~/.agents/skills`、`~/.claude/skills` 下的同名目录。打开电脑、单纯阅读说明或向网页 AI 临时发送 ZIP，都不会启动更新。
- **托管安装。** 有 `.skillhub/metadata.json` 时，见章核对乐维注册中心、命名空间、技能名、清单与本地版本。托管目录只提示可用更新，实际安装与回退交给原安装工具，以便同步维护共享清单。其他未知来源不跨站检查。
- **开发仓库。** 保留 Git 修改。不会把源码目录当成普通安装。使用其他路径的解压包，可在该包目录按需手动检查。

## 平时怎么用

支持本地 Python 3.9 及以上的宿主，执行 `python3 -B scripts/skill_routes.py choose native` 等日常制稿命令时触发。首次使用按电脑本地日期计算。每天最多自动尝试一次，失败也不在当天反复检查。用户可随时要求手动检查。没有轮询服务或开机任务。无脚本执行权限的宿主按普通指南使用。

| 对 AI 说 | 从安装目录执行的命令 | 效果 |
|---|---|---|
| 查看版本和更新方式 | `python3 -B scripts/skill_update.py status` | 只看本机设置、上次自动检查日期和可回退版本 |
| 查一下有无新版 | `python3 -B scripts/skill_update.py check` | 只查当前来源，不下载安装 |
| 自动更新见章 | `python3 -B scripts/skill_update.py mode auto` | 普通安装同一大版本内升级，跨大版本仅提醒。已有锁定需另行解除 |
| 只提醒我 | `python3 -B scripts/skill_update.py mode notify` | 查询版本，不自动安装 |
| 不要自动联网 | `python3 -B scripts/skill_update.py mode off` | 停止自动查询，保留本人明确要求的手动检查 |
| 固定当前版本 | `python3 -B scripts/skill_update.py pin` | 停止自动查询，同时阻止手动安装新版本 |
| 解除版本锁定 | `python3 -B scripts/skill_update.py unpin` | 恢复已选模式 |
| 确认升级到某一正式版 | `python3 -B scripts/skill_update.py apply --version 3.0.0` | 版本号仅作示例。替换成用户明确同意的版本，须仍与当前正式版一致 |
| 回退上一次更新 | `python3 -B scripts/skill_update.py rollback` | 仅对更新器留有有效备份的普通安装，恢复上次自动或手动更新前的版本并锁定 |

本轮只用本地文件就在 `choose` 后加 `--offline`。用户要求完全离线时设置进程环境变量 `FOLIOWEAVE_OFFLINE=1`，手动检查和安装也不联网。不要调用其他联网工具。`list` 和自定义 `--root` 探查不会自动查询。日常命令会优先恢复上次中断的本地文件写入。

## 怎样判断结果

- `updated`、`recovered`、`rolled_back` 后，读回本机入口。原会话已加载的技能描述可能仍是旧文字，不凭侧边栏判断安装成功。
- `current` 已是同版，`ahead` 表示本机较新，保留本机版本。`major_available` 仅提示大版本，`available` 仅报告可用版本。`review` 先看提示，尤其注意本地改动与清单冲突。`unavailable` 表示本次检查未完成，不能称为“已是最新版”。
- `managed_update` 时先核对本机 `skillhub help upgrade` 与 `preview` 参数，按返回的精确安装路径运行官方 `upgrade --check`。仅在用户授权、来源和目标唯一且版本符合预期时，使用同一组参数去掉 `--check`，完成后回读元数据及清单。命令不支持固定版本或本机无 CLI 时不强改目录。不要用 `--force`、全量更新或改写其他技能。参考 [SkillHub CLI](https://iflytek.github.io/skillhub/guide/cli.html)。
- 发生写入或启动异常会尝试自动恢复，若备份失效或涉及新的手改，停止覆盖，保留现场。`recovery_required` 时在原安装目录执行 `python3 -B scripts/skill_update.py rollback`。若入口本身损坏，从原可信发布包或升级前的独立备份恢复后再检查。

## 个人内容与校验范围

个人库、个人版和收藏样板独立于公共发布包。更新状态及变更文件备份按安装路径区分，位于 `~/.local/share/industry-presales-ppt/updates/` 下。锁定按安装目录生效，不会同时锁住其他人的独立安装。删除这个目录会丢失相应回退记录和设置。更新器只核对和替换清单中的文件，额外文件留在原处，已有改动冲突会停下。首次从旧版迁移的备份由安装者单独保管。

检查只针对固定公开技能坐标，不发送 PPT、文件路径、改稿记录或令牌。GitHub 渠道检查 [正式发布入口](https://github.com/ImChen1U/industry-presales-ppt/releases/latest) 并从同一版本获取 ZIP 与 SHA-256 校验文件。乐维独立包使用[公开解析接口](https://skills.lwops.cn/api/cli/v1/skills/global/industry-presales-ppt/resolve)及对应文件指纹。校验值与附件同源，可发现传输损坏或不匹配，不能替代独立的发布者签名。更新器还会检查压缩路径、大小、技能标识、全量文件摘要与脚本语法，安装后检查制稿、个人偏好及更新入口。每个安装的更新只涉及见章自身，第三方配套沿用原版本。

## 给维护者

在开发仓库完成回归和内容审查后运行以下命令。两个输出目录应位于仓库外，且目标文件尚不存在。发布脚本采用公开文件白名单，新增必需文件时同步更新。脚本只生成文件，不上传。

```bash
python3 -B scripts/build_release.py --out ../release/github
python3 -B scripts/build_release.py --channel lwops --out ../release/lwops
```

GitHub 使用与入口一致的 `v主.次.补丁` 正式标签，同时上传 `industry-presales-ppt.zip` 和 `industry-presales-ppt.zip.sha256`。乐维使用平铺包及独立的 `lwops` 渠道清单。发布后应从各自渠道重新下载验证，不能用本地打包结果推断已经上线。

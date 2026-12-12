"""Select diagram candidates from evidence the author identified, never from topic keywords."""

# Relation -> visual form, the question the figure must answer, reusable example (if any).
VIEWS = {
    "layers": ("分层架构图", "哪些能力共用同一基础，哪些仅服务一个场景？", 1),
    "capability_map": ("平台能力架构图", "共用入口下，哪些岗位动作有对应的功能和记录？", 7),
    "flow": ("数据汇聚图", "谁提供什么、在哪里处理、谁能看到结果？", 2),
    "handoff": ("跨角色泳道图", "谁把什么交给谁，交接在哪里结束？", 3),
    "dependency": ("依赖拓扑图", "谁依赖谁，哪一个节点被共同使用？", 4),
    "hub": ("中心辐射图", "各方如何分别使用或提供同一项服务？", 5),
    "change": ("前后对照图", "同一对象的具体做法发生了什么变化？", 6),
    "value": ("能力与价值对应图", "哪个角色借助什么能力完成了哪项工作？", 6),
    "evolution": ("演进图", "前一阶段提供了什么条件，下一阶段增加了什么？", None),
    "loop": ("反馈闭环图", "哪项实际结果回到哪一步，怎样改变后续行动？", None),
    "deployment": ("部署图", "实例位于什么环境，哪些边界有实际连接？", 8),
    "context": ("系统上下文图", "系统边界外有哪些人或外部系统，他们交换什么？", None),
}

SCOPES = {"native": "plan", "browser-edit": "plan", "proposal": "plan", "outline": "plan",
          "layout": "plan", "diagram": "plan", "style-preview": "plan", "review": "audit",
          "template": "template", "edit": "local", "live-edit": "local"}


def planning_step(task, root):
    mode = SCOPES.get(task)
    if mode is None:
        return None
    instructions = {
        "plan": "先找听众必须看懂的关系。已有依据且关系是重点，就在原页数内安排并制作对应主图，提纲阶段给出具体构图。",
        "audit": "只审不改。逐页检查应画未画、画错方向、过度图解和无依据连接，给出页码及修改建议。",
        "template": "仅在指定母版允许编排的内容区内选图。严格照搬的页面不重排。",
        "local": "只核对指定对象及其相邻关系。未获准重排时不新增图或页面。",
    }
    action = instructions[mode]
    if task == "outline":
        action = "只拟提纲。在原页数内主动选图，写出关键节点怎么摆、关系从哪里开始到哪里结束，不生成演示文件。"
    if mode != "local":
        action += " 依据材料列齐关键标签及有方向的直连，成稿用同一份页清单逐项核对。"
    return {"scope": mode, "action": action,
            "example_plan": str(root / "evals" / "fixtures" / "architecture-review.json"),
            "guide": str(root / "references" / "diagrams.md"),
            "gallery": str(root / "references" / "architecture-gallery.jpg"),
            "editable_examples": str(root / "assets" / "architecture-examples.pptx"),
            "review": str(root / "references" / "delivery-review.md")}


def requirements(item):
    """Normalize only insubstantial whitespace. Never infer a connection from similar names."""
    page = item["page"]
    labels, arrows = item.get("labels", []), item.get("arrows", [])
    if not isinstance(labels, list) or not all(isinstance(s, str) and s.strip() for s in labels):
        raise ValueError(f"第 {page} 页 labels 需为非空文字组成的数组")
    if not isinstance(arrows, list):
        raise ValueError(f"第 {page} 页 arrows 需为起点与终点组成的数组")
    pairs = []
    seen = set()
    for pair in arrows:
        if not (isinstance(pair, list) and len(pair) == 2 and
                all(isinstance(s, str) and s.strip() for s in pair)):
            raise ValueError(f"第 {page} 页的每条连线需含起点和终点两个对象名")
        a, b = (s.strip() for s in pair)
        if a == b or (a, b) in seen:
            raise ValueError(f"第 {page} 页含自连或重复的直连要求")
        seen.add((a, b))
        pairs.append([a, b])
    return list(dict.fromkeys(s.strip() for s in labels)), pairs


def plan_pages(items, scope):
    """Use a primary relation and an evidence pointer per page. This does not verify facts."""
    if not isinstance(items, list) or not items:
        raise ValueError("需要非空页清单")
    seen, result = set(), []
    valid = {"page", "relation", "basis", "visual", "locked", "exception", "labels", "arrows"}
    for item in items:
        if not isinstance(item, dict) or set(item) - valid:
            raise ValueError("请按示例提供页清单，检查字段名")
        page = item.get("page")
        if type(page) is not int or page < 1 or page in seen:
            raise ValueError("页码必须为不重复的正整数")
        seen.add(page)
        if type(item.get("locked", False)) is not bool:
            raise ValueError("locked 只接受布尔值")
        if not all(isinstance(item.get(k, ""), str) for k in ("relation", "basis", "visual", "exception")):
            raise ValueError("关系、依据、当前图形和例外原因需用文本")
        rel, basis, visual, exception = (item.get(k, "").strip() for k in
                                          ("relation", "basis", "visual", "exception"))
        row = {"page": page, "scope": scope}
        labels, arrows = requirements(item)
        if labels or arrows:
            row.update(labels=labels, arrows=arrows)
        result.append(row)
        if item.get("locked") or scope == "local":
            row["status"] = "preserve"
        elif rel in ("lookup", "comparison", "evidence", "none"):
            row["status"] = "direct"
        elif not rel or rel == "unknown" or (rel in VIEWS and not basis):
            row["status"] = "check_source"
        elif rel not in VIEWS:
            raise ValueError(f"第 {page} 页的关系类型不在清单内")
        else:
            form, question, example = VIEWS[rel]
            row.update(form=form, check=question, example=example)
            if exception:
                row["status"] = "review_exception"
            elif not visual:
                row["status"] = "candidate"
            elif visual == rel or {visual, rel} == {"change", "value"}:
                row["status"] = "verify"
            else:
                row["status"] = "review_gap"
    return result

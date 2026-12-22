"""Render the same effective task configuration for the browser and the host."""


def summary_rows(payload):
    config = payload["config"]
    rows = []

    def add(label, value, *details):
        rows.append((label, value or "—", " · ".join(part for part in details if part)))

    def setting(label, key, *details):
        item = config[key]
        requested = f"指定 {item['requested']}" if item.get("requested") and item["note"] else ""
        add(label, item["value"], item["source"], *details, requested, item.get("note"))

    file = payload.get("pdf_input", {}).get("pdf")
    add("PDF", file or "未绑定", "本次任务输入" if file else "")
    setting("Python", "PY", "版本 " + (payload["python_version"] or "待查"),
            "核心依赖就绪" if payload["status"]["required_ok"] else "核心依赖未就绪")
    render = ("渲染校验关闭" if payload["render_disabled"] else
              "渲染预检就绪（未启动浏览器）" if payload["status"]["render_check_available"] else "渲染环境预检未就绪")
    setting("浏览器", "CHROME", render)
    setting("交付根目录", "OUTPUT_DIR")
    setting("任务临时目录", "TMP")
    setting("日志目录", "MEMORY_DIR", "启用" if payload["write_log"] else "关闭", payload["write_log_source"])

    storage = payload.get("session_storage")
    if storage and storage["status"] == "unavailable":
        add("会话确认", "暂不可用", storage.get("error"))

    mineru = payload["mineru"]
    mode = "启用" if mineru["enabled"] else "拟启用，待确认" if mineru["requested"] else "关闭"
    if mineru.get("local_only"):
        mode = "关闭（本次仅本地解析）"
    address = mineru["url"] or "未配置"
    if mineru["url"] and not mineru["enabled"]:
        address = "候选接口 " + address
    scope = {"session": "当前会话", "task": "本次任务"}.get(mineru.get("policy", {}).get("scope"))
    probe = {"not_run": "未探活", "passed": "探活通过", "failed": "探活失败"}[mineru["probe"]]
    if mineru.get("previous_probe_failed"):
        probe = "上一次探活失败，确认后可重新探活"
    elif (mineru.get("local_only") or mineru.get("retry_pending")) and mineru["probe"] != "not_run":
        probe = "上一次" + probe
    decision = mineru.get("decision_source", "暂无范围确认")
    if mineru.get("local_only"):
        decision = "本次表单选择"
    elif mineru.get("policy_status") == "unavailable":
        decision = "无法读取范围确认"
    add("MinerU", f"{mode}，{address}", "接口来源 " + mineru["source"], decision,
        f"确认范围 {scope}" if scope else "", probe, mineru.get("error"))
    return rows


def configuration_summary(payload):
    lines = ["Paper-Reader 开工配置"]
    for label, value, detail in summary_rows(payload):
        lines.append(f"  {label}  {value}" + (f"  [{detail}]" if detail else ""))
    return "\n".join(lines)

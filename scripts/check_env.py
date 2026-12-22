"""Preview and reuse Paper-Reader settings without changing the host environment."""

import argparse
from contextlib import nullcontext
from copy import deepcopy
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from review_form import ReviewSession, marker_is_pending, review_marker, serve_review
from task_config import (StaleReviewError, mineru_state_path, mineru_status, pdf_binding, read_mineru_observation,
                         record_probe, service_url, write_json, write_json_batch)
from task_summary import configuration_summary, summary_rows
from workspace_review import (accept_review, approve_python, confirm_mineru_policy, critical_values,
                              is_python_approved, lock_mineru_settings, mineru_context, mineru_defaults,
                              prepare_session_record, python_identity, read_workspace, review_status,
                              session_record)

SCRIPTS = Path(__file__).resolve().parent
TASK_SCHEMA = 4
PACKAGE_NAMES = ("fitz", "pdfplumber", "PIL", "playwright")
MINERU_ENV = "PAPER_READER_MINERU_URL"
PREVIEW_OPTIONS = ("python", "chrome", "no_render", "render", "output_dir", "temp_dir", "memory_dir",
                   "write_log", "mineru", "no_mineru", "mineru_url")


def probe_runtime(py):
    packages = dict.fromkeys(PACKAGE_NAMES)
    version = None
    if not py:
        return version, packages
    code = (
        "import importlib, json, sys\n"
        f"packages = dict.fromkeys({PACKAGE_NAMES!r})\n"
        "for name in packages:\n"
        "    try:\n"
        "        packages[name] = str(getattr(importlib.import_module(name), '__version__', 'ok'))\n"
        "    except Exception:\n"
        "        pass\n"
        "print(json.dumps([sys.version.split()[0], packages]))\n"
    )
    try:
        result = subprocess.run([py, "-B", "-c", code], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=20, check=True)
        return json.loads(result.stdout.splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return version, packages


def setting(value, source, requested=None, note=None):
    return {"value": value, "source": source, "requested": requested, "note": note}


def executable(value):
    candidate = Path(value).expanduser()
    if candidate.is_file():
        # Preserve virtualenv launchers and symlinks rather than dereferencing them.
        return os.path.abspath(candidate)
    return shutil.which(value)


def select_python(override=None, workspace_default=None, workspace_candidate=None):
    env_py = os.environ.get("PAPER_READER_PYTHON")
    preferred = override or workspace_default or env_py
    source = "--python" if override else "工作区默认" if workspace_default else "PAPER_READER_PYTHON"
    candidates = [(preferred, source)]
    if not override:
        if workspace_default:
            candidates.append((env_py, "PAPER_READER_PYTHON"))
        candidates.extend([(sys.executable, "当前解释器"), ("python3", "PATH"), ("python", "PATH")])
    seen = set()
    first = None
    preferred_note = None
    for candidate, source in candidates:
        if not candidate:
            continue
        path = workspace_candidate if source == "工作区默认" else executable(candidate)
        key = os.path.normcase(path) if path else None
        if key is not None and key in seen:
            continue
        seen.add(key)
        version, packages = probe_runtime(path)
        note = None
        if not version:
            note = "解释器不存在或无法启动"
        elif not packages["fitz"]:
            note = "解释器缺少可导入的 PyMuPDF"
        if preferred == candidate and source in ("--python", "工作区默认", "PAPER_READER_PYTHON"):
            preferred_note = note
        if note is None:
            return setting(path, source, preferred, preferred_note), version, packages
        if first is None or not first[1]:
            first = setting(path if version else None, source, preferred, preferred_note or note), version, packages
    return first or (setting(None, "未找到", preferred, preferred_note), None, dict.fromkeys(PACKAGE_NAMES))


def discover_chromium():
    roots = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH")]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        roots.append(os.path.join(local, "ms-playwright"))
    roots.extend([str(Path.home() / "Library/Caches/ms-playwright"),
                  str(Path.home() / ".cache/ms-playwright")])
    patterns = [
        "chromium-*/chrome-win64/chrome.exe",
        "chromium-*/chrome-win/chrome.exe",
        "chromium-*/chrome-linux64/chrome",
        "chromium-*/chrome-linux/chrome",
        "chromium-*/chrome-mac/Chromium.app/Contents/MacOS/Chromium",
        "chromium_headless_shell-*/chrome-win64/headless_shell.exe",
        "chromium_headless_shell-*/chrome-win/headless_shell.exe",
        "chromium_headless_shell-*/chrome-linux/headless_shell",
    ]
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for pattern in patterns:
            hits = sorted(glob.glob(os.path.join(root, pattern)))
            if hits:
                return hits[-1], "Playwright 缓存"
    for name in ("chrome", "google-chrome", "google-chrome-stable",
                 "chromium", "chromium-browser", "msedge", "msedge.exe"):
        hit = shutil.which(name)
        if hit:
            return hit, "PATH"
    return None, "未找到"


def select_chrome(override=None, no_render=False, workspace_default=None, workspace_disabled=False):
    if no_render:
        return setting(None, "工作区默认" if workspace_disabled else "--no-render")
    env_chrome = os.environ.get("CHROME_PATH")
    preferred = override or workspace_default or env_chrome
    source = "--chrome" if override else "工作区默认" if workspace_default else "CHROME_PATH"
    if preferred:
        path = executable(preferred)
        if path or override:
            return setting(path, source, preferred, None if path else "指定浏览器不存在")
    if workspace_default and env_chrome:
        env_path = executable(env_chrome)
        if env_path:
            return setting(env_path, "CHROME_PATH", preferred, "工作区浏览器无效，已回退")
    path, found_source = discover_chromium()
    return setting(path, found_source, preferred, f"{source} 无效，已自动查找" if preferred else None)


def find_chromium():
    """Retain automatic discovery for direct calls to verify_render.py."""
    return select_chrome()["value"]


def path_setting(value, option, default, default_source, env_key=None, workspace_default=None):
    env_value = os.environ.get(env_key) if env_key else None
    path = Path(value or workspace_default or env_value or default).expanduser().resolve()
    source = option if value else "工作区默认" if workspace_default else env_key if env_value else default_source
    return setting(str(path), source)


def probe_mineru(py, url=None):
    """Explicit legacy probe. A configured URL alone never reaches this function."""
    try:
        url = service_url(url if url is not None else os.environ.get(MINERU_ENV))
    except ValueError as exc:
        return {"ok": False, "attempted": False, "configured": False, "error": str(exc)}
    if not url or not py:
        return {"ok": False, "attempted": False, "configured": bool(url), "url": url,
                "error": "未配置 MinerU 地址" if not url else "缺少可用 Python"}
    env = {**os.environ, MINERU_ENV: url}
    try:
        out = subprocess.run([py, "-B", str(SCRIPTS / "mineru_parse.py"), "--probe", "--json"],
                             env=env, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=20)
        info = json.loads(out.stdout.splitlines()[-1])
        return {**info, "attempted": info.get("attempted", True)}
    except subprocess.TimeoutExpired:
        return {"ok": False, "configured": True, "attempted": True, "error": "探活超时（20s）"}
    except (OSError, ValueError, IndexError) as exc:
        return {"ok": False, "configured": True, "attempted": False,
                "error": f"未取得探活结果（{type(exc).__name__}）"}


def approval_key(session_id, task_id):
    if session_id:
        codex_thread = os.environ.get("CODEX_THREAD_ID", "").strip()
        return json.dumps(["session", codex_thread, session_id])
    return f"task:{task_id}" if task_id else None


def task_approval_key(payload):
    return approval_key(payload.get("session_id"), payload.get("task_id"))


def resolve(args, *, task_id=None, approved_python=None):
    workspace = Path(args.workspace or Path.cwd()).expanduser().resolve(strict=True)
    if not workspace.is_dir():
        raise ValueError("工作区须为目录")
    workspace_data = read_workspace(workspace)
    defaults = workspace_data["defaults"]
    session_id = args.session_id
    key = approval_key(session_id, task_id)
    storage = {"status": "ready", "scope": "session" if session_id else "task"}
    try:
        if key:
            record = session_record(workspace, "lock", "workspace", ".sqlite3")
            prepare_session_record(record)
            with tempfile.TemporaryFile(dir=record.parent):
                pass
        policy, revisions = mineru_context(workspace, key)
    except (OSError, ValueError, RuntimeError) as exc:
        storage.update(status="unavailable", error=str(exc))
        policy, revisions = None, [mineru_defaults(defaults), None]
    saved_python = defaults.get("python") if not args.python else None
    candidate = executable(saved_python) if saved_python else None
    candidate_identity = python_identity(candidate)
    confirmed_in_form = candidate_identity and approved_python == candidate_identity
    python_confirmation_required = bool(candidate and not confirmed_in_form and not is_python_approved(
        workspace, candidate_identity, key))
    if python_confirmation_required:
        python = setting(None, "工作区默认", candidate, "待确认此路径，解释器尚未启动")
        version, packages = None, dict.fromkeys(PACKAGE_NAMES)
    else:
        python, version, packages = select_python(args.python, saved_python, candidate)
    saved_no_render = defaults.get("no_render", False) and not (args.chrome or args.render or args.no_render)
    render_disabled = args.no_render or saved_no_render
    write_log = args.write_log if args.write_log is not None else defaults.get("write_log", False)
    config = {
        "PY": python,
        "CHROME": select_chrome(args.chrome, render_disabled, None if args.render else defaults.get("chrome"),
                                saved_no_render),
        "TMP": path_setting(args.temp_dir, "--temp-dir", tempfile.gettempdir(), "系统临时目录"),
        "OUTPUT_DIR": path_setting(args.output_dir, "--output-dir", workspace, "当前工作区",
                                   workspace_default=defaults.get("output_dir")),
        "MEMORY_DIR": path_setting(args.memory_dir, "--memory-dir", workspace / ".paper-reader/memory",
                                   "工作区默认目录", "PAPER_READER_MEMORY_DIR", defaults.get("memory_dir")),
        "SKILL_DIR": setting(str(SCRIPTS.parent), "当前技能入口"),
    }
    py = python["value"]
    policy_source = ("会话已确认" if policy["scope"] == "session" else "本次任务已确认") if policy else None
    policy_url = policy["url"] if policy and policy["enabled"] else None
    saved_url = defaults.get("mineru_url")
    configured_url = args.mineru_url or policy_url or saved_url or os.environ.get(MINERU_ENV)
    url_source = ("--mineru-url" if args.mineru_url else policy_source if policy_url else "工作区默认" if saved_url else
                  MINERU_ENV if configured_url else "未设置")
    url, url_error = None, None
    try:
        url = service_url(configured_url)
    except ValueError as exc:
        url_error = str(exc)
    default_enabled = policy["enabled"] if policy else defaults.get("mineru_enabled") is True
    requested = not args.no_mineru and (args.mineru or default_enabled)
    matches_policy = bool(policy and requested == policy["enabled"]
                          and (not requested or url == policy_url))
    state = mineru_status(url, enabled=matches_policy and requested, source=url_source)
    state.update(requested=requested, choice_explicit=args.mineru or args.no_mineru,
                 review_required=not matches_policy, reconfigure_required=False,
                 policy_status=("unavailable" if storage["status"] == "unavailable" else
                                "confirmed" if matches_policy else "unconfirmed"))
    if matches_policy:
        state["policy"] = policy
        state["decision_source"] = policy_source
    if url_error or (requested and not url):
        state["error"] = url_error or "已请求启用，请指定 MinerU 服务地址"
    parser = None
    if args.parser:
        if storage["status"] == "unavailable":
            parser = {"ok": False, "configured": state["configured"], "attempted": False,
                      "error": storage["error"]}
        else:
            parser = (probe_mineru(py, url) if url else {
                "ok": False, "configured": False, "attempted": False,
                "error": state.get("error", "未配置 MinerU 地址"),
            })
        record_probe(state, parser)
    payload = {
        "schema": TASK_SCHEMA,
        "workspace": str(workspace),
        "session_storage": storage,
        "session_id": session_id,
        "codex_thread_id": os.environ.get("CODEX_THREAD_ID", "").strip(),
        "mineru_revisions": list(revisions),
        "placeholders": {name: item["value"] for name, item in config.items()},
        "config": config,
        "python_version": version,
        "python_identity": candidate_identity if python["source"] == "工作区默认" and py else python_identity(py),
        "python_confirmation_required": python_confirmation_required,
        "pending_python": candidate_identity if python_confirmation_required else None,
        "packages": packages,
        "write_log": write_log,
        "write_log_source": ("--write-log" if args.write_log is True else "--no-log" if args.write_log is False
                             else "工作区默认" if "write_log" in defaults else "默认关闭"),
        "render_disabled": render_disabled,
        "status": {
            "required_ok": bool(py and packages["fitz"]),
            "render_check_available": bool(config["CHROME"]["value"] and packages["playwright"]),
            "optional_missing": [key for key in ("pdfplumber", "PIL") if not packages[key]],
            "parser_configured": state["configured"],
            "parser_available": state["probe"] == "passed",
        },
        "mineru": state,
        "parser": parser,
    }
    overrides = {
        "python": bool(args.python),
        "chrome": bool(args.chrome or args.no_render or args.render),
        "output_dir": bool(args.output_dir),
        "log": bool(args.memory_dir) or args.write_log is not None,
    }
    payload["review"] = review_status(payload, workspace_data, [key for key, chosen in overrides.items() if chosen])
    return payload


def show(payload, args):
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None))
        return
    print("Paper-Reader 本次配置")
    print(f"  工作区      {payload['workspace']}")
    review = payload["review"]
    if review["status"] == "required":
        reasons = {
            "first_run": "首次使用此工作区", "python_unavailable": "所选 Python 未通过自检",
            "python_unconfirmed": "工作区默认 Python 尚未确认，未启动",
            "python_baseline_missing": "Python 尚缺少无覆盖时的核对基线",
            "chrome_baseline_missing": "浏览器尚缺少无覆盖时的核对基线",
            "output_dir_baseline_missing": "交付根目录尚缺少无覆盖时的核对基线",
            "log_baseline_missing": "日志尚缺少无覆盖时的核对基线",
            "python_changed": "Python 生效值变化", "chrome_changed": "浏览器或渲染能力变化",
            "output_dir_changed": "交付根目录变化", "log_changed": "日志设置变化",
            "python_fallback": "Python 发生新的回退", "chrome_fallback": "浏览器发生新的回退",
        }
        print("  等待用户核对：" + "、".join(reasons[reason] for reason in review["reasons"]))
        print("  请选择使用当前配置、修改本次配置或保存为工作区默认。")
    else:
        print("  工作区配置已核对，展示本次摘要。")
    print(configuration_summary(payload))
    status = payload["status"]
    mineru = payload["mineru"]
    upload = {"not_attempted": "本次未上传", "pending_confirmation": "已尝试，未确认",
              "confirmed": "已上传", "reused": "复用服务端文件，本次未上传",
              "unverified": "缺少与 PDF 摘要绑定的上传确认"}[mineru["upload"]]
    if mineru["uploaded"] and mineru["upload"] != "confirmed":
        upload += "（此 PDF 在任务内已有确认记录）"
    print(f"  MinerU 上传  {upload}")
    if mineru.get("reconfigure_required"):
        print("    已确认的 MinerU 接口不可用，请在本地浏览器表单选择重试、更换接口或本次仅本地解析。")
    elif mineru.get("review_required"):
        print("    等待确认 MinerU 开关及适用的服务接口。")
    if not status["required_ok"] and payload["placeholders"]["PY"]:
        print(f"  可用 --python 指定其他解释器，或用选定解释器安装 {SCRIPTS.parent / 'requirements.txt'}。")


def load_config(path):
    config_path = Path(path).resolve(strict=True)
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    if (payload.get("schema") not in (1, 2, 3, TASK_SCHEMA) or
            Path(payload["placeholders"]["SKILL_DIR"]) != SCRIPTS.parent):
        raise ValueError("任务配置不属于当前 Paper-Reader 入口")
    state_path = mineru_state_path(config_path, payload["task_id"], payload["mineru"]["url"])
    return payload, state_path


def task_mineru_observation(config_path, task_id, url):
    state_path = mineru_state_path(config_path, task_id, url)
    if state_path is None:
        return {}
    observed = read_mineru_observation(state_path)
    if not observed:
        legacy = config_path.with_name(f"{config_path.stem}.{task_id}.mineru.json")
        if legacy.is_file():
            old = json.loads(legacy.read_text(encoding="utf-8"))
            if old.get("url") == url:
                observed = {key: old[key] for key in ("probe", "reachable", "error") if key in old}
                if old.get("uploaded") or old.get("upload") == "confirmed":
                    observed["upload"] = "unverified"
    return observed


def show_saved_status(payload, config_path):
    state = payload["mineru"]
    if not state["url"]:
        return
    observed = task_mineru_observation(config_path, payload["task_id"], state["url"])
    state.update(observed)
    payload["status"]["parser_available"] = state["probe"] == "passed"
    retry = payload.get("mineru_retry")
    acknowledged = retry == {"url": state["url"], "attempt_id": observed.get("attempt_id")}
    failed = bool(state.get("policy") and state["enabled"] and state["probe"] == "failed")
    state["reconfigure_required"] = failed and not acknowledged
    state["retry_pending"] = failed and acknowledged


def require_review(payload):
    if payload["review"]["status"] == "required":
        raise ValueError("工作区配置仍待用户核对；只有在收到选择后才能执行任务")


def require_workspace_python_approval(payload, *, approved_python=None):
    python = payload["config"]["PY"]
    if python["source"] == "工作区默认":
        configured = read_workspace(payload["workspace"])["defaults"].get("python")
        if not configured or executable(configured) != python["value"]:
            raise ValueError("工作区默认 Python 已变化，请重新预检")
        current = python_identity(python["value"])
        confirmed_in_form = current and approved_python == current
        if not current or current != payload["python_identity"] or not (confirmed_in_form or is_python_approved(
                payload["workspace"], current, task_approval_key(payload))):
            raise ValueError("工作区默认 Python 的确认已失效，请重新预检")


def save_mineru_choice(payload, preferences, *, write):
    require_review(payload)
    state = payload["mineru"]
    enabled = state["requested"]
    if not state.get("choice_explicit") or (enabled and not state["configured"]):
        raise ValueError("请明确选择 MinerU 开关及启用时的接口")
    state["policy"] = confirm_mineru_policy(payload["workspace"], task_approval_key(payload),
                                           payload.get("session_id"), enabled, state["url"], preferences,
                                           write=write)
    state.update(enabled=enabled, review_required=False, policy_status="confirmed",
                 decision_source="会话已确认" if payload.get("session_id") else "本次任务已确认")


def pending_python_path(payload):
    if not payload["python_confirmation_required"]:
        raise ValueError("本次配置没有等待确认的工作区默认 Python")
    selected = payload["config"]["PY"]["requested"]
    current = read_workspace(payload["workspace"])["defaults"].get("python")
    if not current or executable(current) != selected:
        raise ValueError("工作区默认 Python 路径已变化，请重新预检")
    return selected


def save_workspace_review(payload, action):
    if payload["python_confirmation_required"]:
        raise ValueError("工作区默认 Python 尚未确认，请在本地浏览器表单核对")
    require_workspace_python_approval(payload)
    accept_review(payload, action)


def browser_review(config_path, first, *, open_browser, edit_defaults=False):
    pdf = first.get("pdf_input")
    if not first.get("preview_options") or (not pdf and not edit_defaults):
        raise ValueError("请通过 --pdf 绑定论文后重新预检，才能打开本地浏览器表单")
    workspace, session_id = first["workspace"], first.get("session_id")
    recovery = first["mineru"].get("reconfigure_required", False)
    mineru_needed = bool(first["mineru"].get("review_required") or recovery)
    if not edit_defaults and not mineru_needed and first["review"]["status"] != "required":
        raise ValueError("当前任务已经完成适用核对")
    opening_config = config_path.read_bytes()
    opening_workspace = read_workspace(workspace)
    first = {**first, "edit_workspace_defaults": edit_defaults}
    marker = review_marker(config_path, first["task_id"])
    approved_python = None
    key = task_approval_key(first)
    revisions = first["mineru_revisions"]

    def refresh(options):
        if pdf and pdf_binding(pdf["pdf"]) != pdf:
            raise ValueError("任务 PDF 已变化，请新建任务配置重新预检")
        args = argparse.Namespace(**options, workspace=workspace, session_id=session_id, parser=False)
        plan = resolve(args, task_id=first["task_id"], approved_python=approved_python)
        for key in ("task_id", "edit_workspace_defaults"):
            plan[key] = first[key]
        if pdf:
            plan["pdf_input"] = pdf
        plan["preview_options"] = options
        if (first["review"]["status"] == "accepted" and plan["review"]["status"] != "required"
                and critical_values(first) == critical_values(plan)):
            plan["review"] = first["review"]
        return plan

    def failed_attempt(plan):
        state = plan["mineru"]
        if recovery and state["requested"]:
            observed = task_mineru_observation(config_path, first["task_id"], state["url"])
            if observed.get("probe") == "failed":
                return {"url": state["url"], "attempt_id": observed.get("attempt_id")}
        return None

    def preview(fields):
        action = "save" if edit_defaults else fields.get("workspace", "")
        if action not in ("", "use", "modify", "save"):
            raise ValueError("无效的工作区核对选项")
        options = dict(first["preview_options"])
        edit_keys = set()
        needs_mineru_choice = not edit_defaults and mineru_needed
        if action in ("modify", "save"):
            for key in ("python", "output_dir", "temp_dir", "memory_dir"):
                if edit_defaults and key == "temp_dir":
                    continue
                if value := fields.get(key, "").strip():
                    options[key] = value
                    edit_keys.add(key)
            render = fields.get("render", "")
            if render not in ("", "auto", "off", "custom"):
                raise ValueError("无效的浏览器设置")
            if render:
                options.update(render=render == "auto", no_render=render == "off",
                               chrome=fields.get("chrome", "").strip() if render == "custom" else None)
                if render == "custom" and not options["chrome"]:
                    raise ValueError("请填写浏览器路径")
                edit_keys.add("no_render")
                if render != "off":
                    edit_keys.add("chrome")
            log = fields.get("log", "")
            if log not in ("", "on", "off"):
                raise ValueError("无效的日志设置")
            if log:
                options["write_log"] = log == "on"
                edit_keys.add("write_log")
            if action == "modify" and options == first["preview_options"]:
                raise ValueError("请选择至少一项本次覆盖")
        choice = fields.get("mineru", "")
        scope = None
        if needs_mineru_choice or edit_defaults:
            if choice in ("on", "off"):
                scope = "workspace" if edit_defaults else fields.get("scope")
                if scope == "session" and not session_id:
                    raise ValueError("预检未取得宿主的稳定会话 ID，无法选择「当前会话」")
                if scope == "task" and session_id:
                    raise ValueError("当前会话可用。若只想关闭本次任务的 MinerU，请选「本次仅本地解析」")
                if scope not in ("workspace", "session", "task"):
                    raise ValueError("请明确选择可用的 MinerU 确认范围")
                url = service_url(fields.get("endpoint", "")) if choice == "on" else None
                if choice == "on" and not url:
                    raise ValueError("请确认 MinerU 服务接口")
                if scope == "workspace" and fields.get("mineru_workspace_impact") != "confirmed":
                    raise ValueError("请确认工作区 MinerU 变更会使已有会话的 MinerU 设置失效")
                options.update(mineru=choice == "on", no_mineru=choice == "off", mineru_url=url)
            elif not edit_defaults and (choice == "local" or recovery and choice == "retry"):
                options.update(mineru=False, no_mineru=choice == "local", mineru_url=None)
            elif choice:
                raise ValueError("请选择本次适用的 MinerU 设置")
        if edit_defaults and not (edit_keys or scope):
            raise ValueError("请至少修改一项工作区默认设置")
        plan = refresh(options)
        if action == "" and plan["review"]["status"] == "required":
            return plan, None
        if needs_mineru_choice and not choice:
            return plan, None
        if plan["session_storage"]["status"] == "unavailable" and (scope or action == "save"):
            return plan, None
        if not edit_defaults and scope is None and choice != "local" and plan["mineru"]["review_required"]:
            return plan, None
        retry = failed_attempt(plan)
        if retry:
            plan["mineru"]["previous_probe_failed"] = True
        return plan, (action, scope, choice == "local", edit_keys, retry)

    def confirm_python(plan, fields):
        nonlocal approved_python
        if fields.get("path") != plan["config"]["PY"]["requested"]:
            raise ValueError("Python 路径已变化，请重新预览")
        if plan["session_storage"]["status"] == "unavailable":
            raise ValueError("会话确认暂不可用，请在表单选择本次使用的解释器")
        candidate = pending_python_path(plan)
        if not plan["pending_python"] or python_identity(candidate) != plan["pending_python"]:
            raise ValueError("解释器自预检后已变化或无法核验，请重新预检并确认")
        approved_python = plan["pending_python"]
        return refresh(plan["preview_options"])

    def finish(plan, choices):
        action, scope, local_only, edit_keys, retry = choices
        storage_available = plan["session_storage"]["status"] == "ready"
        lock = lock_mineru_settings(workspace, key, revisions) if storage_available else nullcontext()
        with lock:
            review_session.check()
            if config_path.read_bytes() != opening_config:
                raise StaleReviewError("任务配置已变化，请重新发起任务")
            if read_workspace(workspace) != opening_workspace:
                raise StaleReviewError("工作区设置已被更新，请重新发起核对")
            if pdf and pdf_binding(pdf["pdf"]) != pdf:
                raise StaleReviewError("任务 PDF 已变化，请重新预检")
            if failed_attempt(plan) != retry:
                raise ValueError("所选 MinerU 接口的探活状态已变化，请刷新预览后再次确认")
            saved = deepcopy(plan)
            saved["mineru"].pop("previous_probe_failed", None)
            paths = saved["placeholders"]
            require_workspace_python_approval(saved, approved_python=approved_python)
            records = {}
            mineru_updates = None
            if scope == "workspace":
                mineru_updates = {"mineru_enabled": saved["mineru"]["requested"],
                                  "mineru_revision": uuid.uuid4().hex}
                if mineru_updates["mineru_enabled"]:
                    mineru_updates["mineru_url"] = saved["mineru"]["url"]
            preferences = mineru_defaults({**opening_workspace["defaults"], **(mineru_updates or {})})
            if edit_defaults:
                chrome = None if saved["preview_options"]["render"] else paths["CHROME"]
                values = {"python": paths["PY"], "chrome": chrome, "no_render": saved["render_disabled"],
                          "output_dir": paths["OUTPUT_DIR"], "memory_dir": paths["MEMORY_DIR"],
                          "write_log": saved["write_log"]}
                updates = {field: values[field] for field in edit_keys}
            else:
                updates = None
            if approved_python is not None or action == "save" and (updates is None or "python" in updates):
                approve_python(workspace, saved["python_identity"], paths["PY"], key, write=records.__setitem__)
            if action or mineru_updates:
                accept_review(saved, "save" if action == "save" else "use", updates=updates,
                              mineru_updates=mineru_updates, write=records.__setitem__)
            if scope:
                save_mineru_choice(saved, preferences, write=records.__setitem__)
                saved["mineru_revisions"] = [preferences, saved["mineru"]["policy"]["revision"]]
            elif local_only:
                saved["mineru"].update(review_required=False, local_only=True)
            if retry and saved["mineru"]["enabled"]:
                saved["mineru_retry"] = retry
            saved.pop("edit_workspace_defaults", None)
            records[config_path] = saved
            records[marker] = {"status": "confirmed", "reason": ""}
            write_json_batch(records, check=review_session.check)
            plan.clear()
            plan.update(saved)
        return plan

    review_session = ReviewSession(first, preview, confirm_python, finish, describe=summary_rows)
    serve_review(review_session, marker, open_browser=open_browser, confirmed_marker_written=True)


def run_config(payload, state_path, command):
    name, *script_args = command
    script = SCRIPTS / name
    if name != Path(name).name or script.suffix != ".py" or not script.is_file():
        raise ValueError("--run 需要技能 scripts/ 内的 Python 脚本文件名")
    env = os.environ.copy()
    paths = payload["placeholders"]
    require_execution_config(payload)
    if payload["mineru"].get("reconfigure_required"):
        raise ValueError("MinerU 接口不可用；请先通过 --review-form 选择恢复方式")
    if payload["mineru"].get("retry_pending") and name != "mineru_parse.py":
        raise ValueError("请先按表单已确认的选择重试 MinerU")
    env["PAPER_READER_PYTHON"] = paths["PY"]
    env["TMP"] = env["TEMP"] = env["TMPDIR"] = paths["TMP"]
    env["PYTHONUTF8"] = "1"
    if payload["write_log"]:
        env["PAPER_READER_MEMORY_DIR"] = paths["MEMORY_DIR"]
    else:
        env.pop("PAPER_READER_MEMORY_DIR", None)
    env.pop(MINERU_ENV, None)
    env.pop("PAPER_READER_MINERU_APPROVAL", None)
    if name == "mineru_parse.py":
        state = payload["mineru"]
        if not state["enabled"] or not state["configured"]:
            raise ValueError("MinerU 未启用；请先确认启用和接口")
        if not payload.get("pdf_input"):
            raise ValueError("请用 --pdf 绑定本次任务的论文后重新预检")
        current = require_current_mineru_policy(payload)
        approval = {"url": current["url"], "scope": current["scope"], **payload["pdf_input"]}
        if any(arg.split("=", 1)[0] in ("--url", "--status-file") for arg in script_args):
            raise ValueError("MinerU 地址和状态路径由任务配置提供")
        env[MINERU_ENV] = state["url"]
        env["PAPER_READER_MINERU_STATUS_FILE"] = str(state_path)
        env["PAPER_READER_MINERU_URL_SOURCE"] = state["source"]
        env["PAPER_READER_MINERU_APPROVAL"] = json.dumps(approval)
    if name == "verify_render.py":
        if payload["render_disabled"]:
            print("Paper-Reader 渲染跳过：当前任务配置已关闭渲染校验", file=sys.stderr)
            return 3
        if not payload["status"]["render_check_available"]:
            raise ValueError("当前任务配置的渲染环境未就绪")
        render_options = {arg.split("=", 1)[0] for arg in script_args}
        if "--chrome" in render_options:
            raise ValueError("浏览器由任务配置提供")
        if "--viewports" in render_options:
            raise ValueError("任务渲染校验须使用默认的三个视口")
        if not Path(paths["CHROME"]).is_file():
            raise ValueError("任务配置中的浏览器已不存在")
        env["CHROME_PATH"] = paths["CHROME"]
        script_args = ["--chrome", paths["CHROME"], *script_args]
    return subprocess.run([paths["PY"], "-B", str(script), *script_args], env=env).returncode


def require_execution_config(payload):
    if not payload["status"]["required_ok"]:
        raise ValueError("任务配置中的 Python 未通过自检")
    require_review(payload)
    require_workspace_python_approval(payload)
    if payload.get("pdf_input") and payload["mineru"].get("review_required"):
        raise ValueError("本次配置仍待本地浏览器表单核对")


def require_current_mineru_policy(payload):
    state = payload["mineru"]
    policy = state.get("policy")
    if not policy:
        raise ValueError("旧版单 PDF 确认不能用于新入口，请通过 --review-form 确认适用范围")
    current, _ = mineru_context(payload["workspace"], task_approval_key(payload))
    if policy != current or not policy["enabled"] or policy["url"] != state["url"]:
        raise ValueError("MinerU 确认已变化，请重新预检")
    return current


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("--json", action="store_true", help="输出结构化配置与实际状态")
    ap.add_argument("--pretty", action="store_true", help="JSON 缩进输出")
    ap.add_argument("--workspace", type=Path, help="本次工作区根目录，默认当前工作目录")
    ap.add_argument("--session-id", help="宿主当前会话的稳定标识；论文预检在 Codex 可回退到 CODEX_THREAD_ID")
    ap.add_argument("--pdf", type=Path, help="绑定用户交给本次任务解析的 PDF")
    ap.add_argument("--python", help="本次 Python 解释器")
    browser = ap.add_mutually_exclusive_group()
    browser.add_argument("--chrome", help="本次浏览器路径")
    browser.add_argument("--no-render", action="store_true", help="关闭本次渲染校验")
    browser.add_argument("--render", action="store_true", help="本次恢复浏览器自动选择")
    ap.add_argument("--output-dir", help="本次交付根目录")
    ap.add_argument("--temp-dir", help="本次临时目录")
    ap.add_argument("--memory-dir", help="本次任务日志目录")
    log = ap.add_mutually_exclusive_group()
    log.add_argument("--write-log", action="store_true", default=None, help="本次启用任务日志")
    log.add_argument("--no-log", action="store_false", dest="write_log", help="本次关闭任务日志")
    mineru = ap.add_mutually_exclusive_group()
    mineru.add_argument("--mineru", action="store_true", help="在表单中选择启用 MinerU")
    mineru.add_argument("--no-mineru", action="store_true", help="在表单中选择关闭 MinerU")
    ap.add_argument("--mineru-url", help="本次 MinerU 基础地址，仅设置地址不会启用")
    ap.add_argument("--parser", action="store_true", help="显式探活已配置的 MinerU，不上传 PDF")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--save-config", type=Path, help="把本次配置保存到任务临时目录")
    mode.add_argument("--use-config", type=Path, help="读取已保存的本次配置与实际状态")
    actions = ap.add_mutually_exclusive_group()
    actions.add_argument("--review", choices=("use", "save"), help="记录用户选择使用当前配置或保存为工作区默认")
    actions.add_argument("--approve-python", action="store_true", help=argparse.SUPPRESS)
    actions.add_argument("--approve-mineru", type=Path, metavar="PDF", help=argparse.SUPPRESS)
    actions.add_argument("--confirm-mineru", choices=("session", "workspace"), help=argparse.SUPPRESS)
    actions.add_argument("--review-form", action="store_true", help="等待本地浏览器表单完成核对")
    actions.add_argument("--edit-workspace-defaults", action="store_true", help="在本地浏览器编辑工作区默认配置")
    actions.add_argument("--summary", action="store_true", help="展示最终生效配置的用户可见摘要")
    ap.add_argument("--form-no-open", action="store_true", help="输出表单链接，由宿主打开浏览器")
    actions.add_argument("--run", nargs=argparse.REMAINDER, help="用已保存配置执行 SCRIPT [ARGS...]")
    args = ap.parse_args(argv)

    if args.session_id is not None:
        args.session_id = args.session_id.strip()
        if not args.session_id:
            ap.error("--session-id 须为非空的稳定会话 ID")

    if (args.run is not None or args.review or args.approve_python
            or args.approve_mineru or args.confirm_mineru or args.review_form
            or args.edit_workspace_defaults or args.summary) and not args.use_config:
        ap.error("核对与运行操作须与 --use-config 一起使用")
    if args.summary and args.json:
        ap.error("--summary 输出用户可见文本，请单独调用")
    if args.form_no_open and not (args.review_form or args.edit_workspace_defaults):
        ap.error("--form-no-open 须与浏览器表单操作一起使用")
    if args.run == []:
        ap.error("--run 须提供脚本名")
    if args.save_config and args.parser:
        ap.error("任务预检不联网；工作区与 MinerU 核对通过后再经任务入口探活")
    try:
        if args.use_config:
            if (args.workspace or args.pdf or args.python or args.chrome
                    or args.no_render or args.render or args.temp_dir
                    or args.output_dir or args.memory_dir or args.write_log is not None or args.mineru
                    or args.no_mineru or args.mineru_url or args.parser):
                ap.error("改本次配置时请重新运行预检并保存")
            payload, state_path = load_config(args.use_config)
            if payload["schema"] != TASK_SCHEMA:
                raise ValueError("旧任务配置请重跑预检，再核对当前工作区")
            active_session = args.session_id or os.environ.get("CODEX_THREAD_ID", "").strip() or None
            if (payload.get("session_id") != active_session
                    or payload.get("codex_thread_id") != os.environ.get("CODEX_THREAD_ID", "").strip()):
                raise ValueError("任务配置不属于当前会话，请重新预检")
            if args.confirm_mineru or args.approve_mineru:
                raise ValueError("MinerU 确认只能通过 --review-form 完成")
            marker = review_marker(args.use_config.resolve(), payload["task_id"])
            if args.run or args.review or args.approve_python or args.review_form or args.edit_workspace_defaults or args.summary:
                if marker_is_pending(marker):
                    raise ValueError("此前的表单未完成或已终止，请使用新的任务配置文件")
            if args.review_form or args.edit_workspace_defaults:
                show_saved_status(payload, args.use_config.resolve())
                browser_review(args.use_config.resolve(), payload, open_browser=not args.form_no_open,
                               edit_defaults=args.edit_workspace_defaults)
                payload, state_path = load_config(args.use_config)
            if args.run:
                show_saved_status(payload, args.use_config.resolve())
                return run_config(payload, state_path, args.run)
            if args.approve_python:
                raise ValueError("请在本地浏览器表单确认工作区默认 Python")
            if args.review:
                if payload.get("pdf_input"):
                    raise ValueError("请在 --review-form 的本地浏览器表单完成工作区核对")
                save_workspace_review(payload, args.review)
                write_json(args.use_config, payload)
            show_saved_status(payload, args.use_config.resolve())
            if args.summary:
                require_execution_config(payload)
                if payload["mineru"]["enabled"]:
                    require_current_mineru_policy(payload)
                print(configuration_summary(payload))
                return 0
        else:
            previous = load_config(args.save_config)[0] if args.save_config and args.save_config.is_file() else None
            previous_input = (previous or {}).get("pdf_input")
            if args.session_id is None:
                args.session_id = os.environ.get("CODEX_THREAD_ID", "").strip() or None
            if previous and previous["schema"] != TASK_SCHEMA:
                raise ValueError("旧任务配置请使用新的配置文件重新预检")
            task_id = None
            if args.save_config:
                task_id = previous["task_id"] if previous else uuid.uuid4().hex
            payload = resolve(args, task_id=task_id)
            if args.save_config:
                if previous and previous["workspace"] != payload["workspace"]:
                    raise ValueError("配置文件属于其他工作区，请使用新的任务配置文件")
                if previous and (previous.get("session_id") != payload["session_id"]
                                 or previous.get("codex_thread_id") != payload["codex_thread_id"]):
                    raise ValueError("配置文件属于其他会话，请使用新的任务配置文件")
                payload["task_id"] = task_id
                if previous and marker_is_pending(review_marker(args.save_config.resolve(), payload["task_id"])):
                    raise ValueError("此前的表单未完成或已终止，请使用新的任务配置文件")
                if args.pdf or previous_input:
                    payload["pdf_input"] = pdf_binding(args.pdf or previous_input["pdf"])
                    if previous_input and payload["pdf_input"] != previous_input:
                        raise ValueError("路径或内容与已绑定的论文不同，请使用新的任务配置文件")
                payload["preview_options"] = {key: getattr(args, key) for key in PREVIEW_OPTIONS}
                if previous and previous["schema"] == TASK_SCHEMA:
                    if (previous["review"]["status"] == "accepted" and previous["status"]["required_ok"]
                            and payload["status"]["required_ok"]
                            and critical_values(previous) == critical_values(payload)):
                        payload["review"] = previous["review"]
                write_json(args.save_config, payload)
                if previous:
                    config_path = args.save_config.resolve()
                    show_saved_status(payload, config_path)
        show(payload, args)
        return 0 if payload["status"]["required_ok"] else 1
    except (OSError, ValueError, KeyError) as exc:
        print(f"Paper-Reader 配置错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

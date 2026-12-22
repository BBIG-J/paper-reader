"""Per-workspace configuration choices and review state."""

from contextlib import contextmanager, closing
import hashlib
import json
import os
import stat
import uuid
from pathlib import Path
import sqlite3
from tempfile import gettempdir

from task_config import StaleReviewError, service_url, write_json


def workspace_file(workspace):
    root = Path(workspace).resolve()
    path = root / ".paper-reader" / "workspace.json"
    if not path.resolve().is_relative_to(root):
        raise ValueError("项目配置必须位于工作区内")
    return path


def read_workspace(workspace):
    path = workspace_file(workspace)
    if not path.is_file():
        return {"schema": 1, "accepted": None, "defaults": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema") != 1
            or not isinstance(data.get("defaults"), dict) or not isinstance(data.get("accepted"), dict)):
        raise ValueError(f"无效的工作区配置：{path}")
    return data


def python_identity(value):
    if not value:
        return None
    launcher = Path(value)
    try:
        target = launcher.resolve(strict=True)
        digest = hashlib.sha256()
        with target.open("rb") as binary:
            for block in iter(lambda: binary.read(1024 * 1024), b""):
                digest.update(block)
    except OSError:
        return None
    return {"launcher": os.path.normcase(str(launcher)),
            "target": os.path.normcase(str(target)), "sha256": digest.hexdigest()}


def session_root(workspace):
    parent = Path(gettempdir()).resolve()
    user = f"-{os.getuid()}" if hasattr(os, "getuid") else ""
    root = parent / f"paper-reader-session-v1{user}"
    if root.resolve() != root or root.is_relative_to(Path(workspace).resolve()):
        raise ValueError("会话确认需要工作区之外的系统临时目录")
    return root


def session_record(workspace, category, key, extension=".json"):
    root = session_root(workspace)
    workspace_key = hashlib.sha256(os.fsencode(os.path.normcase(str(Path(workspace).resolve())))).hexdigest()
    record_key = hashlib.sha256(key.encode("utf-8")).hexdigest()
    path = root / workspace_key / f"{category}-{record_key}{extension}"
    if path.resolve() != path:
        raise ValueError("会话确认路径不得经过链接")
    return path


def prepare_session_record(path):
    root = path.parent.parent
    mode = 0o777 if os.name == "nt" else 0o700
    root.mkdir(mode=mode, exist_ok=True)
    if hasattr(os, "getuid"):
        info = root.stat()
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("系统临时目录中的会话记录不可由其他用户访问")
    path.parent.mkdir(mode=mode, exist_ok=True)


def is_python_approved(workspace, identity, key):
    if not identity or not key:
        return False
    try:
        path = session_record(workspace, "python", key)
        prepare_session_record(path)
        return json.loads(path.read_text(encoding="utf-8")) == identity
    except (OSError, ValueError, RuntimeError):
        return False


def approve_python(workspace, identity, launcher, key, *, write=write_json):
    if not identity or python_identity(launcher) != identity:
        raise ValueError("解释器自预检后已变化或无法核验，请重新预检并确认")
    path = session_record(workspace, "python", key)
    prepare_session_record(path)
    write(path, identity)


def mineru_defaults(defaults):
    return [defaults.get("mineru_enabled") is True, defaults.get("mineru_url"),
            defaults.get("mineru_revision")]


def mineru_context(workspace, key):
    current = mineru_defaults(read_workspace(workspace)["defaults"])
    if not key:
        return None, [current, None]
    path = session_record(workspace, "mineru", key)
    prepare_session_record(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or not isinstance(data.get("revision"), str)
                or type(data.get("enabled")) is not bool
                or data.get("scope") not in ("session", "task")):
            raise ValueError("确认记录结构无效")
        url = data.get("url")
        if not (data["enabled"] and isinstance(url, str) and url and service_url(url) == url
                or not data["enabled"] and url is None):
            raise ValueError("确认记录的接口无效")
        return (data if data.get("preferences") == current else None), [current, data["revision"]]
    except FileNotFoundError:
        return None, [current, None]
    except ValueError as exc:
        raise ValueError(f"无法读取 MinerU 会话确认：{exc}") from exc


@contextmanager
def lock_mineru_settings(workspace, key, expected):
    database = session_record(workspace, "lock", "workspace", ".sqlite3")
    prepare_session_record(database)
    try:
        connection = sqlite3.connect(database, timeout=2)
    except sqlite3.OperationalError as exc:
        raise ValueError("无法写入 Paper-Reader 的会话确认记录") from exc
    with closing(connection):
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise ValueError("项目设置正在更新，请重新预检") from exc
        if mineru_context(workspace, key)[1] != expected:
            raise StaleReviewError("MinerU 设置在表单打开后已更新，请重新发起任务")
        yield


def confirm_mineru_policy(workspace, key, session_id, enabled, url, preferences, *, write):
    path = session_record(workspace, "mineru", key)
    prepare_session_record(path)
    record = {"scope": "session" if session_id else "task", "enabled": enabled,
              "url": url if enabled else None, "revision": uuid.uuid4().hex, "preferences": preferences}
    write(path, record)
    return record


def critical_values(payload):
    paths = payload["placeholders"]
    config = payload["config"]
    return {
        "python": [paths["PY"], payload["python_version"]],
        "python_fallback": config["PY"]["requested"] if config["PY"]["note"] else None,
        "chrome": [paths["CHROME"], payload["status"]["render_check_available"], payload["render_disabled"]],
        "chrome_fallback": config["CHROME"]["requested"] if config["CHROME"]["note"] else None,
        "output_dir": paths["OUTPUT_DIR"],
        "log": [payload["write_log"], paths["MEMORY_DIR"] if payload["write_log"] else None],
    }


def review_status(payload, workspace_data, overrides):
    current = critical_values(payload)
    previous = workspace_data["accepted"]
    python_pending = payload["python_confirmation_required"]
    reasons = []
    if previous is None:
        reasons.append("first_run")
    else:
        for key in ("python", "chrome", "output_dir", "log"):
            if key == "python" and python_pending:
                continue
            if key not in overrides:
                if key not in previous:
                    reasons.append(f"{key}_baseline_missing")
                elif current[key] != previous[key]:
                    reasons.append(f"{key}_changed")
        for key in ("python_fallback", "chrome_fallback"):
            if key == "python_fallback" and python_pending:
                continue
            if current[key] and current[key] != previous.get(key):
                reasons.append(key)
    if python_pending:
        reasons.append("python_unconfirmed")
    elif not payload["status"]["required_ok"]:
        reasons.append("python_unavailable")
    return {"status": "required" if reasons else "summary", "reasons": reasons, "overrides": overrides}


def accept_review(payload, action, *, updates=None, mineru_updates=None, write=write_json):
    if not payload["status"]["required_ok"]:
        raise ValueError("所选 Python 未通过自检，请修改本次配置后再核对")
    workspace = payload["workspace"]
    data = read_workspace(workspace)
    previous = data["accepted"] or {}
    current = critical_values(payload)
    if updates is not None:
        data["defaults"].update(updates)
        edited = {"python": "python", "chrome": "chrome", "no_render": "chrome",
                  "output_dir": "output_dir", "memory_dir": "log", "write_log": "log"}
        groups = {edited[key] for key in updates if key in edited}
        data["accepted"] = {**(previous or current), **{
            key: value for key, value in current.items() if key.removesuffix("_fallback") in groups
        }}
    elif action == "save":
        paths = payload["placeholders"]
        mineru = payload["mineru"]
        saved_url = (mineru["url"] if not payload.get("pdf_input") and mineru["source"] == "--mineru-url"
                     else data["defaults"].get("mineru_url"))
        chrome = None if payload.get("preview_options", {}).get("render") else paths["CHROME"]
        data["defaults"].update({
            "python": paths["PY"], "chrome": chrome, "no_render": payload["render_disabled"],
            "output_dir": paths["OUTPUT_DIR"], "memory_dir": paths["MEMORY_DIR"], "write_log": payload["write_log"],
            "mineru_url": saved_url,
        })
        # A workspace default pins the effective values rather than the failed candidates.
        current.update(python_fallback=None, chrome_fallback=None)
        data["accepted"] = current
    else:
        overrides = set(payload["review"]["overrides"])
        for key, value in current.items():
            if key.removesuffix("_fallback") not in overrides:
                previous[key] = value
        data["accepted"] = previous

    if mineru_updates:
        data["defaults"].update(mineru_updates)

    path = workspace_file(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    write(path, data)
    payload["review"].update(status="accepted", action=action)

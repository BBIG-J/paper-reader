"""Per-workspace configuration choices and review state."""

from contextlib import contextmanager, closing
import hashlib
import json
import os
import stat
import uuid
from pathlib import Path
import sqlite3

from task_config import StaleReviewError, service_url, write_json


def workspace_file(workspace):
    return Path(workspace) / ".paper-reader" / "workspace.json"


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


def configured_state_directory(override=None):
    if override:
        return override, "本次指定"
    if value := os.environ.get("PAPER_READER_STATE_DIR"):
        return value, "PAPER_READER_STATE_DIR"
    return str(Path.home() / ".paper-reader"), "用户主目录默认"


def host_state_root(workspace, directory=None):
    value, _ = configured_state_directory(directory)
    root = Path(value).expanduser()
    if not root.is_absolute():
        raise ValueError("宿主状态目录须使用绝对路径")
    root = root.resolve()
    if root.is_relative_to(Path(workspace).resolve()):
        raise ValueError("确认记录须保存在工作区之外的宿主目录")
    for parent in (root, *root.parents):
        try:
            mode = parent.stat().st_mode
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(mode):
            raise ValueError(f"宿主状态目录路径不是目录：{parent}")
        break
    return root


def host_workspace_record(workspace, category, session_id=None, extension=".json", *, directory=None):
    root = host_state_root(workspace, directory)
    workspace = Path(workspace).resolve()
    key = hashlib.sha256(os.fsencode(os.path.normcase(str(workspace)))).hexdigest()
    if session_id is not None:
        session_key = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
        path = root / category / key / f"{session_key}{extension}"
    else:
        path = root / category / f"{key}{extension}"
    resolved = path.resolve()
    if root.is_relative_to(workspace) or resolved.is_relative_to(workspace):
        raise ValueError("确认记录须保存在工作区之外的宿主目录")
    if not resolved.is_relative_to(root) or path.is_symlink():
        raise ValueError("确认记录须位于宿主状态目录")
    return path


def is_python_approved(workspace, identity, *, directory=None):
    if not identity:
        return False
    try:
        path = host_workspace_record(workspace, "python-approvals", directory=directory)
        return json.loads(path.read_text(encoding="utf-8")) == identity
    except (OSError, ValueError, RuntimeError):
        return False


def approve_python(workspace, identity, launcher, *, directory=None):
    if not identity or python_identity(launcher) != identity:
        raise ValueError("解释器自预检后已变化或无法核验，请重新预检并确认")
    path = host_workspace_record(workspace, "python-approvals", directory=directory)
    path.parent.mkdir(mode=0o777 if os.name == "nt" else 0o700, parents=True, exist_ok=True)
    write_json(path, identity)


def read_mineru_policy(workspace, session_id=None, *, directory=None):
    path = host_workspace_record(workspace, "mineru-policies", session_id, directory=directory)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or not isinstance(data.get("revision"), str)
                or type(data.get("enabled")) is not bool
                or data.get("scope") != ("session" if session_id else "workspace")):
            raise ValueError("确认记录结构无效")
        url = data["url"]
        if (data["enabled"] and isinstance(url, str) and url and service_url(url) == url
                or not data["enabled"] and url is None):
            return data
        raise ValueError("确认记录的接口无效")
    except FileNotFoundError:
        return None
    except (ValueError, KeyError) as exc:
        raise ValueError(f"无法读取 MinerU 确认记录：{path}（{exc}）") from exc


def mineru_context(workspace, session_id, *, directory=None):
    default = read_mineru_policy(workspace, directory=directory)
    session = read_mineru_policy(workspace, session_id, directory=directory) if session_id else None
    revisions = ((default or {}).get("revision"), (session or {}).get("revision"))
    active = session if session and session.get("workspace_revision") == revisions[0] else default
    return active, revisions


def effective_mineru_policy(workspace, session_id, *, directory=None):
    return mineru_context(workspace, session_id, directory=directory)[0]


@contextmanager
def lock_mineru_settings(workspace, session_id, expected, *, directory=None):
    database = host_workspace_record(workspace, "mineru-policy-locks", extension=".sqlite3", directory=directory)
    database.parent.mkdir(parents=True, exist_ok=True)
    try:
        connection = sqlite3.connect(database, timeout=2)
    except sqlite3.OperationalError as exc:
        raise ValueError(f"无法写入宿主状态目录：{database.parent}") from exc
    with closing(connection):
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise ValueError("MinerU 设置正在更新，请重新预检") from exc
        if mineru_context(workspace, session_id, directory=directory)[1] != expected:
            raise StaleReviewError("MinerU 设置在表单打开后已更新，请重新发起任务")
        yield


def confirm_mineru_policy(workspace, session_id, scope, enabled, url, *, directory=None):
    if scope == "session" and not session_id:
        raise ValueError("保存会话 MinerU 配置需要预检提供 --session-id")
    session_key = session_id if scope == "session" else None
    path = host_workspace_record(workspace, "mineru-policies", session_key, directory=directory)
    record = {"scope": scope, "enabled": enabled, "url": url if enabled else None,
              "revision": uuid.uuid4().hex}
    if session_key:
        record["workspace_revision"] = (read_mineru_policy(workspace, directory=directory) or {}).get("revision")
    path.parent.mkdir(mode=0o777 if os.name == "nt" else 0o700, parents=True, exist_ok=True)
    write_json(path, record)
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


def accept_review(payload, action):
    if not payload["status"]["required_ok"]:
        raise ValueError("所选 Python 未通过自检，请修改本次配置后再核对")
    workspace = payload["workspace"]
    data = read_workspace(workspace)
    previous = data["accepted"] or {}
    current = critical_values(payload)
    if action == "save":
        paths = payload["placeholders"]
        mineru = payload["mineru"]
        saved_url = mineru["url"] if mineru["source"] in ("--mineru-url", "工作区默认") else None
        data["defaults"] = {
            "python": paths["PY"], "chrome": paths["CHROME"], "no_render": payload["render_disabled"],
            "output_dir": paths["OUTPUT_DIR"], "memory_dir": paths["MEMORY_DIR"], "write_log": payload["write_log"],
            "mineru_url": saved_url,
        }
        # A workspace default pins the effective values rather than the failed candidates.
        current.update(python_fallback=None, chrome_fallback=None)
        data["accepted"] = current
    else:
        overrides = set(payload["review"]["overrides"])
        for key, value in current.items():
            if key.removesuffix("_fallback") not in overrides:
                previous[key] = value
        data["accepted"] = previous

    path = workspace_file(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, data)
    payload["review"].update(status="accepted", action=action)

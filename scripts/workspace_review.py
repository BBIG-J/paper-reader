"""Per-workspace configuration choices and review state."""

import hashlib
import json
import os
from pathlib import Path

from task_config import write_json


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


def python_approval_file(workspace):
    root = Path(os.environ.get("PAPER_READER_STATE_DIR") or Path.home() / ".paper-reader").expanduser()
    if not root.is_absolute():
        raise ValueError("宿主状态目录须使用绝对路径")
    root = root.resolve()
    workspace = Path(workspace).resolve()
    key = hashlib.sha256(os.fsencode(os.path.normcase(str(workspace)))).hexdigest()
    path = root / "python-approvals" / f"{key}.json"
    resolved = path.resolve()
    if root.is_relative_to(workspace) or resolved.is_relative_to(workspace):
        raise ValueError("Python 确认记录须保存在工作区之外的宿主目录")
    if not resolved.is_relative_to(root) or path.is_symlink():
        raise ValueError("Python 确认记录须位于宿主状态目录")
    return path


def is_python_approved(workspace, identity):
    if not identity:
        return False
    try:
        return json.loads(python_approval_file(workspace).read_text(encoding="utf-8")) == identity
    except (OSError, ValueError):
        return False


def approve_python(workspace, identity, launcher):
    if not identity or python_identity(launcher) != identity:
        raise ValueError("解释器自预检后已变化或无法核验，请重新预检并确认")
    path = python_approval_file(workspace)
    path.parent.mkdir(mode=0o777 if os.name == "nt" else 0o700, parents=True, exist_ok=True)
    write_json(path, identity)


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

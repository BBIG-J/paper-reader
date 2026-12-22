"""Shared serialization and MinerU status for a single Paper-Reader task."""

import hashlib
import json
import os
import re
import tempfile
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit


class StaleReviewError(ValueError):
    """The state shown in a review no longer matches the current task."""


def service_url(value):
    """Accept a service base URL suitable for a plain-text task configuration."""
    value = (value or "").strip().rstrip("/")
    if not value:
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError("MinerU 服务地址无效") from None
    if (parts.scheme not in ("http", "https") or not parts.hostname
            or port == 0 or any(c.isspace() for c in value)):
        raise ValueError("MinerU 服务地址须为 HTTP(S) 基础地址")
    if parts.username is not None or "?" in value or "#" in value:
        raise ValueError("MinerU 基础地址请去掉用户凭据、查询参数和片段")
    return value


def url_origin(value):
    parts = urlsplit(value)
    default_port = 443 if parts.scheme == "https" else 80
    return parts.scheme, parts.hostname, parts.port or default_port


def pdf_binding(value):
    path = Path(value).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("论文输入须为文件")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return {"pdf": str(path), "sha256": digest.hexdigest()}


def stage_bytes(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
        except BaseException:
            file.close()
            temporary.unlink(missing_ok=True)
            raise
    return temporary


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_json(path, value):
    """Replace a task's JSON without leaving a truncated record on failure."""
    path = Path(path)
    temporary = stage_bytes(path, json_bytes(value))
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json_batch(updates, *, check):
    """Stage all records and restore prior bytes if a replacement fails."""
    staged, backups = {}, {}
    replaced = []
    try:
        for path, value in updates.items():
            staged[path] = stage_bytes(path, json_bytes(value))
            try:
                original = path.read_bytes()
            except FileNotFoundError:
                backups[path] = None
            else:
                backups[path] = stage_bytes(path, original)
        check()
        for path, temporary in staged.items():
            os.replace(temporary, path)
            replaced.append(path)
    except BaseException as error:
        recovery_errors = []
        for path in reversed(replaced):
            backup = backups.pop(path)
            try:
                if backup is None:
                    path.unlink(missing_ok=True)
                else:
                    os.replace(backup, path)
            except OSError:
                recovery_errors.append(f"{path}（原始备份：{backup or '此前无文件'}）")
        if recovery_errors:
            raise OSError("保存失败且无法恢复以下记录：" + "、".join(recovery_errors)) from error
        raise
    finally:
        for temporary in (*staged.values(), *backups.values()):
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)


def mineru_state_path(config_path, task_id, url):
    if not url:
        return None
    key = hashlib.sha256(f"{task_id}\n{url}".encode("utf-8")).hexdigest()[:32]
    return config_path.parent / f".mineru-{key}" / "status.json"


def upload_receipt_path(state_path, digest):
    return state_path.with_name(f"uploaded-{digest}.json")


def has_upload_receipt(state_path, digest):
    return bool(digest and re.fullmatch(r"[0-9a-f]{64}", digest)
                and upload_receipt_path(state_path, digest).is_file())


def read_mineru_observation(path):
    if not path.is_file():
        return {}
    saved = json.loads(path.read_text(encoding="utf-8"))
    # Apply observations to the current preview without replacing authorization or address selection.
    result = {key: saved[key] for key in ("probe", "reachable", "upload", "pdf", "pdf_sha256", "error", "attempt_id")
              if key in saved}
    result["uploaded"] = has_upload_receipt(path, result.get("pdf_sha256"))
    if result.get("upload") == "confirmed" and not result["uploaded"]:
        result["upload"] = "unverified"
    return result


def mineru_status(url, *, enabled, source):
    return {
        "configured": bool(url), "enabled": enabled, "url": url, "source": source,
        "probe": "not_run", "reachable": None,
        "upload": "not_attempted", "uploaded": False,
    }


def record_probe(state, info):
    if info.get("attempted"):
        state.update(probe="passed" if info["ok"] else "failed",
                     reachable=info.get("reachable", info["ok"]))
    if info.get("error"):
        state["error"] = info["error"]

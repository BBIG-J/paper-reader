"""Preview and reuse Paper-Reader settings without changing the host environment."""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from task_config import mineru_state_path, mineru_status, read_mineru_observation, record_probe, service_url, write_json

SCRIPTS = Path(__file__).resolve().parent
PACKAGE_NAMES = ("fitz", "pdfplumber", "PIL", "playwright")
MINERU_ENV = "PAPER_READER_MINERU_URL"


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


def select_python(override=None):
    preferred = override or os.environ.get("PAPER_READER_PYTHON")
    candidates = [(preferred, "--python" if override else "PAPER_READER_PYTHON")]
    if not override:
        candidates.extend([(sys.executable, "当前解释器"), ("python3", "PATH"), ("python", "PATH")])
    seen = set()
    first = None
    preferred_note = None
    for candidate, source in candidates:
        if not candidate:
            continue
        path = executable(candidate)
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
        if preferred == candidate and source in ("--python", "PAPER_READER_PYTHON"):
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


def select_chrome(override=None, no_render=False):
    if no_render:
        return setting(None, "--no-render")
    preferred = override or os.environ.get("CHROME_PATH")
    if preferred:
        path = executable(preferred)
        if path or override:
            return setting(path, "--chrome" if override else "CHROME_PATH",
                           preferred, None if path else "指定浏览器不存在")
    path, source = discover_chromium()
    return setting(path, source, preferred, "CHROME_PATH 无效，已自动查找" if preferred else None)


def find_chromium():
    """Retain automatic discovery for direct calls to verify_render.py."""
    return select_chrome()["value"]


def path_setting(value, option, default, default_source, env_key=None):
    env_value = os.environ.get(env_key) if env_key else None
    path = Path(value or env_value or default).expanduser().resolve()
    source = option if value else env_key if env_value else default_source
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


def resolve(args):
    python, version, packages = select_python(args.python)
    config = {
        "PY": python,
        "CHROME": select_chrome(args.chrome, args.no_render),
        "TMP": path_setting(args.temp_dir, "--temp-dir", tempfile.gettempdir(), "系统临时目录"),
        "OUTPUT_DIR": path_setting(args.output_dir, "--output-dir", Path.cwd(), "当前工作区"),
        "MEMORY_DIR": path_setting(args.memory_dir, "--memory-dir", Path.cwd() / ".paper-reader/memory",
                                   "工作区默认目录", "PAPER_READER_MEMORY_DIR"),
        "SKILL_DIR": setting(str(SCRIPTS.parent), "当前技能入口"),
    }
    py = python["value"]
    configured_url = args.mineru_url or os.environ.get(MINERU_ENV)
    url_source = "--mineru-url" if args.mineru_url else MINERU_ENV if configured_url else "未设置"
    url, url_error = None, None
    try:
        url = service_url(configured_url)
    except ValueError as exc:
        url_error = str(exc)
    state = mineru_status(url, enabled=args.mineru and bool(url), source=url_source)
    if url_error or (args.mineru and not url):
        state["error"] = url_error or "已请求启用，请指定 MinerU 服务地址"
    parser = None
    if args.parser:
        parser = (probe_mineru(py, url) if url else {
            "ok": False, "configured": False, "attempted": False,
            "error": state.get("error", "未配置 MinerU 地址"),
        })
        record_probe(state, parser)
    return {
        "schema": 1,
        "placeholders": {name: item["value"] for name, item in config.items()},
        "config": config,
        "python_version": version,
        "packages": packages,
        "write_log": args.write_log,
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


def show(payload, args):
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None))
        return
    print("Paper-Reader 本次配置")
    for key, item in payload["config"].items():
        print(f"  {key:<12} {item['value'] or '未选定'}  [{item['source']}]")
        if item["note"]:
            print(f"    指定值 {item['requested'] or '—'}，{item['note']}")
    packages = payload["packages"]
    print(f"  Python {payload['python_version'] or '未检测到'}，PyMuPDF {packages['fitz'] or '缺失'}")
    status = payload["status"]
    render = "已找到浏览器及 Playwright，未启动" if status["render_check_available"] else "未就绪"
    print(f"  核心流程 {'就绪' if status['required_ok'] else '未就绪'}，渲染 {render}")
    print(f"  任务日志 {'启用' if payload['write_log'] else '关闭'}")
    mineru = payload["mineru"]
    probe = {"not_run": "未探活", "passed": "探活通过", "failed": "探活失败"}[mineru["probe"]]
    upload = {"not_attempted": "本次未上传", "pending_confirmation": "已尝试，未确认",
              "confirmed": "已上传", "reused": "复用服务端文件，本次未上传",
              "unverified": "缺少与 PDF 摘要绑定的上传确认"}[mineru["upload"]]
    if mineru["uploaded"] and mineru["upload"] != "confirmed":
        upload += "（此 PDF 在任务内已有确认记录）"
    print(f"  MinerU {mineru['url'] or '未配置'}  [{mineru['source']}]，"
          f"{'启用' if mineru['enabled'] else '关闭'}，{probe}，{upload}")
    if mineru.get("error"):
        print(f"    {mineru['error']}")
    if not status["required_ok"] and payload["placeholders"]["PY"]:
        print(f"  可用 --python 指定其他解释器，或用选定解释器安装 {SCRIPTS.parent / 'requirements.txt'}。")


def load_config(path):
    config_path = Path(path).resolve(strict=True)
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    if (payload.get("schema") != 1 or
            Path(payload["placeholders"]["SKILL_DIR"]) != SCRIPTS.parent):
        raise ValueError("任务配置不属于当前 Paper-Reader 入口")
    state_path = mineru_state_path(config_path, payload["task_id"], payload["mineru"]["url"])
    return payload, state_path


def show_saved_status(payload, config_path, state_path):
    if state_path is None:
        return
    state = payload["mineru"]
    observed = read_mineru_observation(state_path)
    if not observed:
        legacy = config_path.with_name(f"{config_path.stem}.{payload['task_id']}.mineru.json")
        if legacy.is_file():
            old = json.loads(legacy.read_text(encoding="utf-8"))
            if old.get("url") == state["url"]:
                observed = {key: old[key] for key in ("probe", "reachable", "error") if key in old}
                if old.get("uploaded") or old.get("upload") == "confirmed":
                    observed["upload"] = "unverified"
    state.update(observed)
    payload["status"]["parser_available"] = state["probe"] == "passed"


def run_config(payload, state_path, command):
    name, *script_args = command
    script = SCRIPTS / name
    if name != Path(name).name or script.suffix != ".py" or not script.is_file():
        raise ValueError("--run 需要技能 scripts/ 内的 Python 脚本文件名")
    env = os.environ.copy()
    paths = payload["placeholders"]
    if not payload["status"]["required_ok"]:
        raise ValueError("任务配置中的 Python 未通过自检")
    env["PAPER_READER_PYTHON"] = paths["PY"]
    env["TMP"] = env["TEMP"] = env["TMPDIR"] = paths["TMP"]
    env["PYTHONUTF8"] = "1"
    if payload["write_log"]:
        env["PAPER_READER_MEMORY_DIR"] = paths["MEMORY_DIR"]
    else:
        env.pop("PAPER_READER_MEMORY_DIR", None)
    env.pop(MINERU_ENV, None)
    if name == "mineru_parse.py":
        state = payload["mineru"]
        if not state["enabled"] or not state["configured"]:
            raise ValueError("MinerU 未启用或缺少服务地址。须在用户指定后重新生成任务配置。")
        if any(arg.split("=", 1)[0] in ("--url", "--status-file") for arg in script_args):
            raise ValueError("MinerU 地址和状态路径由任务配置提供")
        env[MINERU_ENV] = state["url"]
        env["PAPER_READER_MINERU_STATUS_FILE"] = str(state_path)
        env["PAPER_READER_MINERU_URL_SOURCE"] = state["source"]
    if name == "verify_render.py":
        if not payload["status"]["render_check_available"]:
            raise ValueError("当前任务配置的渲染环境未就绪")
        if any(arg.split("=", 1)[0] == "--chrome" for arg in script_args):
            raise ValueError("浏览器由任务配置提供")
        if not Path(paths["CHROME"]).is_file():
            raise ValueError("任务配置中的浏览器已不存在")
        env["CHROME_PATH"] = paths["CHROME"]
    return subprocess.run([paths["PY"], "-B", str(script), *script_args], env=env).returncode


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("--json", action="store_true", help="输出结构化配置与实际状态")
    ap.add_argument("--pretty", action="store_true", help="JSON 缩进输出")
    ap.add_argument("--python", help="本次 Python 解释器")
    browser = ap.add_mutually_exclusive_group()
    browser.add_argument("--chrome", help="本次浏览器路径")
    browser.add_argument("--no-render", action="store_true", help="关闭本次渲染校验")
    ap.add_argument("--output-dir", help="本次交付目录")
    ap.add_argument("--temp-dir", help="本次临时目录")
    ap.add_argument("--memory-dir", help="本次任务日志目录")
    ap.add_argument("--write-log", action="store_true", help="记录用户已启用任务日志")
    ap.add_argument("--mineru", action="store_true", help="本次启用 MinerU，预览时不联网")
    ap.add_argument("--mineru-url", help="本次 MinerU 基础地址，仅设置地址不会启用")
    ap.add_argument("--parser", action="store_true", help="显式探活已配置的 MinerU，不上传 PDF")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--save-config", type=Path, help="把本次配置保存到任务临时目录")
    mode.add_argument("--use-config", type=Path, help="读取已保存的本次配置与实际状态")
    ap.add_argument("--run", nargs=argparse.REMAINDER, help="用已保存配置执行 SCRIPT [ARGS...]")
    args = ap.parse_args(argv)

    if args.run is not None and (not args.use_config or not args.run):
        ap.error("--run 须与 --use-config 一起使用，并提供脚本名")
    try:
        if args.use_config:
            if (args.python or args.chrome or args.no_render or args.temp_dir or args.output_dir
                    or args.memory_dir or args.write_log or args.mineru or args.mineru_url or args.parser):
                ap.error("改本次配置时请重新运行预检并保存")
            payload, state_path = load_config(args.use_config)
            if args.run:
                return run_config(payload, state_path, args.run)
            show_saved_status(payload, args.use_config.resolve(), state_path)
        else:
            payload = resolve(args)
            if args.save_config:
                previous = load_config(args.save_config)[0] if args.save_config.is_file() else None
                payload["task_id"] = previous["task_id"] if previous else uuid.uuid4().hex
                write_json(args.save_config, payload)
                if previous:
                    config_path = args.save_config.resolve()
                    state_path = mineru_state_path(config_path, payload["task_id"], payload["mineru"]["url"])
                    show_saved_status(payload, config_path, state_path)
                    if state_path and args.parser and payload["parser"].get("attempted"):
                        state = payload["mineru"]
                        state.pop("error", None)
                        record_probe(state, payload["parser"])
                        payload["status"]["parser_available"] = state["probe"] == "passed"
                        state_path.parent.mkdir(parents=True, exist_ok=True)
                        write_json(state_path, state)
        show(payload, args)
        return 0 if payload["status"]["required_ok"] else 1
    except (OSError, ValueError, KeyError) as exc:
        print(f"Paper-Reader 配置错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

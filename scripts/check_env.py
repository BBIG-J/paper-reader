# -*- coding: utf-8 -*-
"""Paper-Reader 环境自检：解析本 skill 在当前机器 / 当前工作区所需的路径与能力。

不绑定宿主。所有机器相关值来自环境变量、当前解释器或系统探测：

    PAPER_READER_PYTHON       首选 Python 解释器（可选）
    CHROME_PATH               已安装的 Chrome/Chromium 可执行文件（可选）
    PAPER_READER_MEMORY_DIR   日志目录（可选）
    PAPER_READER_MINERU_URL   MinerU 服务地址（可选）

MinerU 预解析没有内置默认地址：只有显式设置 PAPER_READER_MINERU_URL 后才可按需探活；
未配置时即使传 --parser 也不发起网络请求。

用法：
    python check_env.py            # 打印人可读自检表
    python check_env.py --json     # 输出 JSON（供模型 / 脚本解析）
    python check_env.py --json --pretty
    python check_env.py --memory-dir <dir> --parser

退出码：
    0 = 必需项齐全（Python 可用 + PyMuPDF 已装）
    1 = 缺必需项（会同时打印修复命令）
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path.home()


def _exists(p):
    return p is not None and os.path.exists(str(p))


def probe_packages(py):
    """返回 {包名: 版本或 None}。fitz 为必需；其余为可选。"""
    res = {"fitz": None, "pdfplumber": None, "PIL": None, "playwright": None}
    if not py:
        return res
    code = (
        "import importlib\n"
        "for m in ('fitz','pdfplumber','PIL','playwright'):\n"
        "    try:\n"
        "        mod=importlib.import_module(m)\n"
        "        print(m, getattr(mod,'__version__','ok'))\n"
        "    except Exception:\n"
        "        print(m, None)\n"
    )
    try:
        out = subprocess.run([py, "-c", code], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=60)
        for line in out.stdout.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2 and parts[0] in res and parts[1] != "None":
                res[parts[0]] = parts[1]
    except Exception:
        pass
    return res


def find_python():
    """按优先级找可用解释器：环境变量 → 当前解释器 → PATH 上的 python3/python。

    若多个候选可用，优先返回已安装 PyMuPDF 的那个；找不到就返回首个可执行候选。
    """
    candidates = []
    env_py = os.environ.get("PAPER_READER_PYTHON")
    if env_py:
        candidates.append(env_py)
    candidates.append(sys.executable)
    for name in ("python3", "python"):
        hit = shutil.which(name)
        if hit:
            candidates.append(hit)

    seen, existing = set(), []
    for c in candidates:
        if not c:
            continue
        key = os.path.normcase(os.path.abspath(c))
        if key in seen:
            continue
        seen.add(key)
        if _exists(c):
            existing.append(c)
    if not existing:
        return None
    for c in existing:
        if probe_packages(c)["fitz"]:
            return c
    return existing[0]


def find_chromium():
    """找可用的 Chromium / Chrome：CHROME_PATH → playwright 缓存 → PATH 上的浏览器。"""
    env_path = os.environ.get("CHROME_PATH")
    if env_path and _exists(env_path):
        return env_path

    roots = []
    pw_env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if pw_env:
        roots.append(pw_env)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        roots.append(os.path.join(local, "ms-playwright"))
    roots.extend([
        str(HOME / "Library" / "Caches" / "ms-playwright"),
        str(HOME / ".cache" / "ms-playwright"),
    ])

    pats = [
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
        for pat in pats:
            hits = sorted(glob.glob(os.path.join(root, pat)))
            if hits:
                return hits[-1]

    for name in ("chrome", "google-chrome", "google-chrome-stable",
                 "chromium", "chromium-browser", "msedge", "msedge.exe"):
        hit = shutil.which(name)
        if hit:
            return hit
    return None


def find_memory_dir(override=None):
    """日志目录：CLI 参数 → PAPER_READER_MEMORY_DIR → <cwd>/.paper-reader/memory。"""
    if override:
        return str(Path(override).expanduser().resolve())
    env_dir = os.environ.get("PAPER_READER_MEMORY_DIR")
    if env_dir:
        return str(Path(env_dir).expanduser().resolve())
    return str(Path.cwd() / ".paper-reader" / "memory")


def probe_mineru(py):
    """探活 MinerU 预解析服务（可选增强分支）。

    只在显式传 --parser 时调用；服务地址必须由 PAPER_READER_MINERU_URL 提供。
    未配置时直接返回禁用状态，不启动探活脚本，也不发起网络请求。
    """
    url = (os.environ.get("PAPER_READER_MINERU_URL") or "").strip()
    if not url:
        return {"ok": False, "configured": False, "url": None,
                "version": None, "output_formats": [], "sources": [],
                "error": "未配置 PAPER_READER_MINERU_URL，MinerU 增强分支已禁用"}
    script = Path(__file__).resolve().parent / "mineru_parse.py"
    if not py or not script.exists():
        return {"ok": False, "configured": True, "error": "mineru_parse.py 不存在"}
    try:
        out = subprocess.run([py, str(script), "--probe", "--json"],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=20)
        if out.stdout is None:
            return {"ok": False, "error": (out.stderr or "探活无输出").strip()[:200]}
        for line in reversed(out.stdout.strip().splitlines()):
            line = line.strip()
            if line.startswith("{"):
                return json.loads(line)
        return {"ok": False, "error": (out.stderr or "无输出").strip()[:200]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "探活超时（20s）"}
    except Exception as e:
        return {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="Paper-Reader environment self-check")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--pretty", action="store_true", help="JSON 缩进输出")
    ap.add_argument("--parser", action="store_true",
                    help="探活 MinerU 解析服务（仅在已设置 PAPER_READER_MINERU_URL 时；未配置不发起网络请求；不可达不阻塞主流程）")
    ap.add_argument("--memory-dir", default=None,
                    help="覆盖日志目录（默认 $PAPER_READER_MEMORY_DIR 或 <cwd>/.paper-reader/memory）")
    a = ap.parse_args()

    py = find_python()
    pkgs = probe_packages(py)
    env = {
        "PY": py,
        "TMP": tempfile.gettempdir(),
        "CHROME": find_chromium(),
        "MEMORY_DIR": find_memory_dir(a.memory_dir),
        "SKILL_DIR": str(Path(__file__).resolve().parent.parent),
    }
    required_ok = bool(py) and bool(pkgs["fitz"])
    optional_missing = [k for k in ("pdfplumber", "PIL") if not pkgs[k]]
    render_ok = bool(pkgs["playwright"]) and bool(env["CHROME"])
    parser = probe_mineru(py) if a.parser else None

    if a.json:
        payload = {
            "placeholders": env,
            "packages": pkgs,
            "status": {
                "required_ok": required_ok,
                "render_check_available": render_ok,
                "optional_missing": optional_missing,
                "parser_configured": bool(parser and parser.get("configured")),
                "parser_available": bool(parser and parser.get("ok")),
            },
            "parser": parser,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=(2 if a.pretty else None)))
        return 0 if required_ok else 1

    print("=" * 62)
    print("Paper-Reader 环境自检")
    print("=" * 62)
    print("\n[路径解析]")
    for k in ("PY", "TMP", "SKILL_DIR", "MEMORY_DIR", "CHROME"):
        v = env[k]
        flag = "OK" if v else "缺失"
        print("  %-12s = %-62s %s" % (k, (v or "(未找到)"), flag))

    print("\n[Python 包]")
    print("  PyMuPDF (fitz)  : %-14s %s" % (pkgs["fitz"] or "未安装",
                                             "必需" if pkgs["fitz"] else "必需 · 缺失"))
    print("  pdfplumber      : %-14s %s" % (pkgs["pdfplumber"] or "未安装", "可选"))
    print("  Pillow (PIL)    : %-14s %s" % (pkgs["PIL"] or "未安装", "可选"))
    print("  playwright      : %-14s %s" % (pkgs["playwright"] or "未安装", "可选 · 仅渲染自查"))

    print("\n[能力判定]")
    print("  核心流程（提取/裁切/生成）: %s" % ("可用" if required_ok else "不可用"))
    print("  渲染级自查（多视口）      : %s" % ("可用" if render_ok
          else "不可用 · 可降级为纯静态校验"))

    if a.parser:
        print("\n[可选增强分支] MinerU 预解析")
        if parser and parser.get("configured") is False:
            print("  未配置 PAPER_READER_MINERU_URL（不发起网络探测）")
            print("  → 设置该环境变量后重新运行 check_env.py --parser；或直接用 mineru_parse.py --url 显式指定")
            print("  → 主流程不受影响，继续走 pdfplumber / fitz 常规链路")
        elif parser and parser.get("ok"):
            print("  %s 可达" % parser.get("url"))
            print("  版本     : %s" % parser.get("version"))
            print("  输出格式 : %s" % ", ".join(parser.get("output_formats") or []))
            print("  用法     : mineru_parse.py <pdf> --out <dir>")
        else:
            print("  不可达（%s）" % ((parser or {}).get("error") or "未知"))
            print("  → 不影响主流程，直接走 pdfplumber / fitz 常规链路")

    if not required_ok:
        print("\n[修复建议]")
        if not py:
            print("  1) 未找到 Python，请安装 Python 3.9+ 或设置 PAPER_READER_PYTHON。")
        else:
            print("  1) 缺少 PyMuPDF，执行：")
            print('     "%s" -m pip install -r "%s"' % (py, Path(env["SKILL_DIR"]) / "requirements.txt"))
        if optional_missing:
            print("  2) 可选包缺失（不影响核心流程）：")
            print('     "%s" -m pip install %s' % (py or "python", " ".join(optional_missing)))
    if not render_ok:
        print("\n[可选 · 渲染级自查]")
        print('  "%s" -m pip install -r "%s"' % (py or "python",
              Path(env["SKILL_DIR"]) / "requirements-render.txt"))
        if not env["CHROME"]:
            print("  未找到浏览器，可设置 CHROME_PATH，或执行：")
            print('  "%s" -m playwright install chromium' % (py or "python"))
        print("  若继续缺失，则 Step 5 只跑静态校验，不阻塞交付。")

    print("\n" + "=" * 62)
    print("总判定: %s" % ("PASS · 可以开始任务" if required_ok else "NEED FIX · 见上方修复建议"))
    print("=" * 62)
    return 0 if required_ok else 1


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""Paper-Reader 渲染级自查（可选，需要 Python playwright + 浏览器）。

用法：
    python verify_render.py <html路径>
    python verify_render.py <html路径> --json
    python verify_render.py <html路径> --viewports 1280x900,768x900,420x900
    python verify_render.py <html路径> --chrome "C:\\...\\chrome.exe"

检查项：
  1. 文档级横向溢出；
  2. 破图（naturalWidth == 0）；
  3. 元素级溢出（排除 .table-wrap / .svg-wrap / .toc ol 等有意滚动容器）；
  4. 目录存在、条目数、锚点 id 是否存在；
  5. 目录首屏可见；
  6. 实际点击每个目录条目后，目标是否被目录遮挡。

退出码：0 全部通过 / 1 有真实失败 / 2 环境不可用
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

DEFAULT_VIEWPORTS = [(1280, 900), (768, 900), (420, 900)]


def _load_playwright():
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
        return sync_playwright
    except Exception:
        return None


def _browser_path(override=None):
    if override:
        return override
    env = os.environ.get("CHROME_PATH")
    if env:
        return env
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from check_env import find_chromium
        return find_chromium()
    except Exception:
        return None


def _wait_scroll_stable(page, timeout_ms=6000, interval_ms=150):
    """等平滑滚动结束：连续 3 次 scrollY 不变。"""
    last = None
    stable = 0
    elapsed = 0
    while elapsed <= timeout_ms:
        y = page.evaluate("window.scrollY")
        if last is not None and abs(y - last) < 0.5:
            stable += 1
            if stable >= 3:
                return y
        else:
            stable = 0
        last = y
        page.wait_for_timeout(interval_ms)
        elapsed += interval_ms
    return last


SNAPSHOT_JS = r"""
() => {
  const de = document.documentElement;
  const pageOverflow = de.scrollWidth - de.clientWidth;
  const broken = Array.from(document.images)
    .filter(im => !im.complete || im.naturalWidth === 0)
    .map(im => im.getAttribute('src') || '(no src)');
  const inScroller = (el) => {
    for (let p = el; p && p !== document.documentElement; p = p.parentElement) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === 'auto' || ox === 'scroll') return true;
    }
    return false;
  };
  const overflow = [];
  const els = [document.body].concat(Array.from(document.body.querySelectorAll('*')));
  for (const el of els) {
    if (!el || el.nodeType !== 1) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (el.clientWidth === 0 && el.clientHeight === 0) continue;
    if (el.scrollWidth > el.clientWidth + 2 && !inScroller(el)) {
      overflow.push({
        tag: el.tagName,
        id: el.id || '',
        cls: (el.className && String(el.className).slice(0, 80)) || '',
        scrollWidth: el.scrollWidth,
        clientWidth: el.clientWidth
      });
    }
  }
  if (overflow.length > 40) overflow.length = 40;

  const toc = document.querySelector('.toc');
  const links = toc ? Array.from(toc.querySelectorAll('a')) : [];
  const missing = links
    .map(a => (a.getAttribute('href') || '').replace(/^#/, ''))
    .filter(id => id && !document.getElementById(id));
  const headings = document.querySelectorAll('h2.sec-title, h3.sub').length;
  let tocFirstScreen = null, sidebar = null, navRect = null;
  if (toc) {
    const tr = toc.getBoundingClientRect();
    const content = toc.nextElementSibling;
    const cr = content ? content.getBoundingClientRect() : null;
    sidebar = !!(cr && tr.right <= cr.left + 2);
    navRect = { top: tr.top, left: tr.left, right: tr.right, bottom: tr.bottom,
                height: tr.height, width: tr.width, position: getComputedStyle(toc).position };
    tocFirstScreen = sidebar ? (tr.top <= 40) : (tr.top + tr.height <= 120);
  }
  return {
    pageOverflow, broken, overflow,
    tocExists: !!toc, tocLinks: links.length, tocHeadings: headings,
    missingAnchors: missing, tocFirstScreen, sidebar, navRect
  };
}
"""


def _check_anchor(page, idx):
    """点击第 idx 个目录项，返回 {href, ok, targetTop, navRect, sidebar, error}。"""
    info = page.evaluate("""(idx) => {
      const a = document.querySelectorAll('.toc a')[idx];
      if (!a) return {error: 'no link'};
      const href = a.getAttribute('href') || '';
      const id = href.replace(/^#/, '');
      const el = id ? document.getElementById(id) : null;
      return {href, id, exists: !!el};
    }""", idx)
    if info.get("error") or not info.get("exists"):
        return dict(info, ok=False, error=info.get("error") or "anchor target missing")

    page.evaluate("window.scrollTo({top: 0, left: 0, behavior: 'instant'})")
    _wait_scroll_stable(page)
    page.evaluate("(idx) => { const a = document.querySelectorAll('.toc a')[idx]; a.click(); }", idx)
    _wait_scroll_stable(page)

    target = page.evaluate("""(id) => {
      const el = document.getElementById(id);
      const r = el ? el.getBoundingClientRect() : null;
      return r ? {top: r.top, left: r.left, right: r.right, bottom: r.bottom} : null;
    }""", info["id"])
    nav = page.evaluate("""() => {
      const toc = document.querySelector('.toc');
      if (!toc) return null;
      const tr = toc.getBoundingClientRect();
      const content = toc.nextElementSibling;
      const cr = content ? content.getBoundingClientRect() : null;
      return {top: tr.top, left: tr.left, right: tr.right, bottom: tr.bottom,
              sidebar: !!(cr && tr.right <= cr.left + 2)};
    }""")
    if not target or not nav:
        return dict(info, ok=False, error="missing target/nav rect")
    # 侧栏：只要横向不压正文；横条：目标顶部必须在吸顶条下方。
    ok = (target["left"] >= nav["right"] - 1) if nav["sidebar"] \
        else (target["top"] >= nav["bottom"] - 1)
    return dict(info, ok=ok, targetTop=target["top"], targetLeft=target["left"],
                navRect=nav, sidebar=nav["sidebar"])


def verify(html_path, viewports, chrome=None):
    sync_playwright = _load_playwright()
    if sync_playwright is None:
        return None, "缺少 Python 包 playwright，请先运行 requirements-render.txt 的安装步骤"
    exe = _browser_path(chrome)
    if exe and not os.path.exists(exe):
        exe = None

    results = []
    with sync_playwright() as p:
        launch_args = {}
        if exe:
            launch_args["executable_path"] = exe
        browser = p.chromium.launch(**launch_args)
        page = browser.new_page()
        url = Path(html_path).resolve().as_uri()
        for w, h in viewports:
            page.set_viewport_size({"width": w, "height": h})
            page.goto(url, wait_until="load")
            try:
                page.evaluate("document.fonts && document.fonts.ready")
            except Exception:
                pass
            # 过一遍页面底部，覆盖可能的懒加载资源
            page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
            page.wait_for_timeout(350)
            page.evaluate("window.scrollTo(0, 0)")
            _wait_scroll_stable(page)

            snap = page.evaluate(SNAPSHOT_JS)
            anchors = []
            if snap.get("tocExists"):
                for i in range(snap.get("tocLinks", 0)):
                    anchors.append(_check_anchor(page, i))
            # 回到顶部，记录目录首屏状态
            page.evaluate("window.scrollTo({top: 0, left: 0, behavior: 'instant'})")
            _wait_scroll_stable(page)

            problems = []
            if snap["pageOverflow"] > 1:
                problems.append("page horizontal overflow +%dpx" % snap["pageOverflow"])
            if snap["broken"]:
                problems.append("broken images: %d" % len(snap["broken"]))
            if snap["overflow"]:
                problems.append("overflowing elements: %d" % len(snap["overflow"]))
            if snap["tocExists"]:
                if snap["missingAnchors"]:
                    problems.append("missing anchor ids: %s" % ", ".join(snap["missingAnchors"][:5]))
                if snap["tocHeadings"] != snap["tocLinks"]:
                    problems.append("toc entries %d != headings %d" % (
                        snap["tocLinks"], snap["tocHeadings"]))
                if not snap["tocFirstScreen"]:
                    problems.append("toc not visible at first screen")
                bad = [a for a in anchors if not a.get("ok")]
                if bad:
                    problems.append("anchor click/occlusion failures: %d" % len(bad))
            elif snap["tocHeadings"] >= 3:
                problems.append("page has %d headings but no .toc" % snap["tocHeadings"])
            results.append({
                "viewport": "%dx%d" % (w, h),
                "ok": not problems,
                "problems": problems,
                "snapshot": snap,
                "anchors": anchors,
            })
        browser.close()
    return results, None


def main():
    ap = argparse.ArgumentParser(description="Paper-Reader 渲染级自查（可选）")
    ap.add_argument("html")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--chrome", default=None, help="浏览器可执行文件（默认读 CHROME_PATH / 自动发现）")
    ap.add_argument("--viewports", default=None,
                    help="逗号分隔，如 1280x900,768x900,420x900")
    a = ap.parse_args()

    viewports = DEFAULT_VIEWPORTS
    if a.viewports:
        try:
            viewports = [tuple(int(x) for x in v.lower().split("x", 1)) for v in a.viewports.split(",")]
        except Exception:
            ap.error("--viewports 格式应为 宽x高,宽x高")

    results, err = verify(a.html, viewports, a.chrome)
    if err:
        print("[verify_render] %s" % err, file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print("Paper-Reader 渲染级自查 · %s" % Path(a.html).resolve())
        for r in results:
            print("\n== %s == %s" % (r["viewport"], "PASS" if r["ok"] else "FAIL"))
            s = r["snapshot"]
            print("  page_overflow=%s  broken_images=%d  overflow_elements=%d" % (
                s["pageOverflow"], len(s["broken"]), len(s["overflow"])))
            print("  toc: exists=%s links=%d headings=%d first_screen=%s sidebar=%s" % (
                s["tocExists"], s["tocLinks"], s["tocHeadings"],
                s["tocFirstScreen"], s["sidebar"]))
            for p in r["problems"]:
                print("  ! " + p)
            for o in s["overflow"][:5]:
                print("    overflow: %s#%s.%s (%d > %d)" % (
                    o["tag"], o["id"], o["cls"], o["scrollWidth"], o["clientWidth"]))
            if s["broken"]:
                print("    broken: " + ", ".join(s["broken"][:5]))
            if r["anchors"]:
                bad = [a for a in r["anchors"] if not a.get("ok")]
                print("  anchors: %d/%d clicked OK" % (len(r["anchors"]) - len(bad), len(r["anchors"])))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())

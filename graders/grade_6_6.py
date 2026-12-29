# ==============================================================================
# 🧪 《PythAPCS123》單元 6-6：幾何圖形與星號排版演算法 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_6_6.py
# 版權宣告：PythAPCS123 教材團隊版權所有
# ==============================================================================
#
# 🕵️‍♂️【給順藤摸瓜找到這裡的程式冒險者 —— 一封來自教材團隊的良心提醒信】
#
# 嗨！聰明的同學：
# 如果你有本事一路順著 Colab 的程式碼追查到 GitHub，並打開了這份評分腳本，
# 我們要真誠地為你喝采！這代表你具備敏銳的觀察力、駭客的探究精神，以及優異的程式直覺。
# 這種「打破砂鍋問到底、想搞懂系統底層怎麼運作」的好奇心，正是優秀工程師最珍貴的特質。
#
# 不過，請你暫時停下滾輪，聽老師一句良心建議：
# 既然你已經具備順利找到這裡的實力（這資質說不定早就有 APCS 實作 3 級分以上的水準了！😄），
# 直接看這份評分代碼裡的答案，對你的邏輯思維與未來的考場實戰毫無幫助——
# 因為在正式的 APCS 考場與真實世界的開發中，可沒有評分原始碼能讓你看喔！
#
# 程式設計最迷人的地方，在於親自思考、撞牆、除錯，直到測資全綠的那份無可取代的成就感。
#
# 何不現在就帥氣地關掉這個視窗，回到 Colab 筆記本，靠自己的雙手把每一題寫出來？
# 真正的程式大師，靠實力讓系統亮起綠燈！期待在未來的 APCS 考場與競賽舞台看見你的精彩表現！🚀
# ==============================================================================

import sys
import os
import ast
import json
import urllib.request
import urllib.parse
import unicodedata
from datetime import datetime, timezone, timedelta
import logging

# 抑制 google_auth_httplib2 的 timeout 內部警告
logging.getLogger("google_auth_httplib2").setLevel(logging.ERROR)

# 確保輸出支援 UTF-8
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')


def _disp_width(text):
    """計算終端顯示寬度（全形/CJK 字元佔 2 欄）。

    刻意不用 sum() 等內建：學員答案變數可能取名 sum、max。
    直接執行腳本時答案與評分器在同一個全域，呼叫內建會被遮蔽。"""
    total = 0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            total += 2
        else:
            total += 1
    return total


def _pad(text, width):
    """以顯示寬度為基準補齊空白，讓全形題名在終端也能對齊。"""
    gap = width - _disp_width(text)
    if gap > 0:
        return text + " " * gap
    return text


def _student_value(env, names):
    """各題學生實際值，截斷到 80 字元，方便分辨 7 與 7.0。"""
    parts = []
    for name in names:
        if name in env:
            parts.append(f"{name}={env.get(name)!r}")
        else:
            parts.append(f"{name}=缺")
    return ", ".join(parts)[:80]

# ------------------------------------------------------------------------------
# 🌐 雲端後台成績記錄端點（已綁定 Google 試算表 Webhook）
# ------------------------------------------------------------------------------
LOG_WEBHOOK_URL = "https://script.google.com/macros/s/AKfycbyXv4s0qihj03Lg3oFop3HffQNYob-M9OxxJVPX04LxeBY22IvYcFh8v2hTZgWsX5InKQ/exec"
# 版次 token。Apps Script 用它確認這次送出的是現行契約。
GRADER_VERSION = "2026-12-28"
NOTEBOOK_FILE = "PythAPCS123_6-6_geometric_patterns_and_asterisk_formatting.ipynb"

def _student_env(env=None):
    """學員變數所在的命名空間。

    Cell B 隔離載入時讀 __STUDENT_ENV__。直接執行腳本，或測試把答案
    放在同一個全域時，改讀 globals()。"""
    if isinstance(env, dict):
        return env
    snapshot = globals().get("__STUDENT_ENV__")
    if isinstance(snapshot, dict):
        return snapshot
    return globals()


def fetch_google_account_info(env=None):
    """讀取 Cell B 已完成的身分認證結果（Google Email 與暱稱）。

    鐵律：Google 認證流程只在 Cell B 執行一次，評分腳本僅讀取結果，
    絕不在此重跑 authenticate_user()，避免二次授權視窗與雙份維護飄移。"""
    env = _student_env(env)
    google_email = str(env.get("google_email") or os.environ.get("GOOGLE_EMAIL") or "").strip() or None
    google_name = str(env.get("google_name") or os.environ.get("GOOGLE_NAME") or "").strip() or None
    return google_email, google_name


def _parsed_cells(env):
    """將 _ih 逐格解析為 AST，濾除註解、未填佔位符（___）、語法錯誤與評分載入格。"""
    raw = env.get("_ih") or env.get("In") or []
    if not isinstance(raw, list):
        return []

    def _collect_targets(target):
        names = set()
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                names.update(_collect_targets(elt))
        elif isinstance(target, ast.Starred):
            names.update(_collect_targets(target.value))
        return names

    grader_markers = (
        "__STUDENT_ENV__",
        "GRADER_SOURCE",
        "LOG_WEBHOOK_URL",
        "auto_grade_unit_",
        "authenticate_user",
        "學習成效自動評分報告",
    )

    cells = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            continue
        if any(m in item for m in grader_markers):
            continue
        try:
            tree = ast.parse(item)
        except SyntaxError:
            continue
        if not tree.body:
            continue
        unparsed = ast.unparse(tree)
        if "___" in unparsed:
            continue
        top_names = set()
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign):
                for t in stmt.targets:
                    top_names.update(_collect_targets(t))
            elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
                top_names.update(_collect_targets(stmt.target))
            elif isinstance(stmt, ast.For):
                top_names.update(_collect_targets(stmt.target))
            elif isinstance(stmt, (ast.FunctionDef, ast.ClassDef)):
                top_names.add(stmt.name)
        cells.append({
            "tree": tree,
            "src": item,
            "unparsed": unparsed,
            "clean": unparsed.replace(" ", ""),
            "top_names": top_names,
            "is_demo": bool(top_names) and all(n.startswith(("demo_", "sample_")) for n in top_names),
        })
    return cells


def _latest_cell(cells, predicate, include_demo=False):
    """由新到舊找最後一筆符合條件的已解析儲存格。"""
    for cell in reversed(cells):
        if not include_demo and cell["is_demo"]:
            continue
        if predicate(cell):
            return cell
    return None


def auto_grade_unit_6_6(env=None):
    import io
    import re
    import copy

    env = _student_env(env)
    total_score = 0
    max_score = 100

    # 1. 讀取學生姓名與學號座號（分開獨立欄位，支援全域變數與環境變數）
    declared_name = str(env.get("student_name", "")).strip() or os.environ.get("STUDENT_NAME", "").strip() or "自學冒險者"
    declared_id = str(env.get("student_id", "")).strip() or os.environ.get("STUDENT_ID", "").strip() or "無座號"

    # 2. 自動嘗試獲取 Google 帳號 Email 與 Google 暱稱
    google_email, google_name = fetch_google_account_info(env)

    # 3. 整合身分識別欄位（區分 Colab 雲端認證與本機免登入自評）
    is_colab = False
    try:
        import google.colab
        is_colab = True
    except ImportError:
        is_colab = False

    if google_email:
        final_email = google_email
        final_google_name = google_name if google_name else declared_name
        combined_display_name = f"{declared_name} (Google: {final_google_name})"
    elif not is_colab:
        final_email = "本機"
        final_google_name = "本機"
        combined_display_name = f"{declared_name} (本機)"
    else:
        fallback_email = str(env.get("student_email", "")).strip()
        final_email = fallback_email if fallback_email and fallback_email != "student@example.com" else "未綁定 Google"
        final_google_name = "訪客"
        combined_display_name = declared_name

    tw_tz = timezone(timedelta(hours=8))
    timestamp_str = datetime.now(tw_tz).strftime("%Y-%m-%d %H:%M:%S")

    cells = _parsed_cells(env)

    def _comment_lines(src):
        return "\n".join(
            ln.lstrip() for ln in src.splitlines() if ln.lstrip().startswith("#")
        )

    def _has_comment(cell, marker):
        return marker in _comment_lines(cell["src"])

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        return any(t != own_tag and t in cm for t in ALL_TAGS)

    def _find_by_tag_or_fallback(tag, fallback_pred):
        c = _latest_cell(cells, lambda c: _has_comment(c, tag))
        if c is not None:
            return c
        return _latest_cell(cells, lambda c: not _is_tagged_other(c, tag) and fallback_pred(c))

    def _str_literals(tree):
        return [
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ]

    def _has_str_lit(tree, token):
        return any(token in s for s in _str_literals(tree))

    def _has_node(tree, node_types):
        return any(isinstance(n, node_types) for n in ast.walk(tree))

    def _count_node(tree, node_types):
        return sum(1 for n in ast.walk(tree) if isinstance(n, node_types))

    def _loop_depth(node):
        if isinstance(node, (ast.For, ast.While)):
            inner = 0
            for ch in ast.iter_child_nodes(node):
                d = _loop_depth(ch)
                if d > inner:
                    inner = d
            return 1 + inner
        best = 0
        for ch in ast.iter_child_nodes(node):
            d = _loop_depth(ch)
            if d > best:
                best = d
        return best

    def _has_while_true(tree):
        return any(
            isinstance(n, ast.While)
            and isinstance(n.test, ast.Constant)
            and n.test.value is True
            for n in ast.walk(tree)
        )

    def _has_orelse(tree, loop_cls):
        return any(
            isinstance(n, loop_cls) and len(n.orelse) > 0
            for n in ast.walk(tree)
        )

    def _pattern_lines(out):
        return [ln.rstrip() for ln in out.splitlines() if ln.strip()]

    def _contains_subseq_lines(lines, expected):
        m = len(expected)
        for i in range(len(lines) - m + 1):
            if lines[i:i + m] == expected:
                return True
        return False

    def _run_sandbox(tree, stdin_text="", step_limit=50000):
        lines_iter = iter(stdin_text.splitlines())

        def _fake_input(prompt=""):
            try:
                return next(lines_iter)
            except StopIteration:
                raise EOFError("EOF when reading a line")

        steps = [0]
        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("Loop limit exceeded")
            return _tracer

        buf = io.StringIO()
        old_stdout = sys.stdout
        old_stdin = sys.stdin
        old_trace = sys.gettrace()
        ns = {"__name__": "__main__", "input": _fake_input}
        try:
            sys.stdout = buf
            sys.stdin = io.StringIO(stdin_text)
            sys.settrace(_tracer)
            exec(compile(tree, "<student>", "exec"), ns, ns)
            return True, buf.getvalue(), ns
        except Exception:
            return False, buf.getvalue(), ns
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _run_with_overrides(tree, overrides):
        t = copy.deepcopy(tree)
        replaced = set()
        new_body = []
        for stmt in t.body:
            if isinstance(stmt, ast.Assert):
                continue
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                tgt = stmt.targets[0]
                if isinstance(tgt, ast.Name) and tgt.id in overrides and tgt.id not in replaced:
                    nm = tgt.id
                    replaced.add(nm)
                    val_node = ast.parse(repr(overrides[nm]), mode="eval").body
                    new_stmt = ast.Assign(
                        targets=[ast.Name(id=nm, ctx=ast.Store())],
                        value=val_node,
                    )
                    ast.copy_location(new_stmt, stmt)
                    ast.fix_missing_locations(new_stmt)
                    new_body.append(new_stmt)
                    continue
                if isinstance(tgt, ast.Tuple) and isinstance(stmt.value, ast.Tuple) and len(tgt.elts) == len(stmt.value.elts):
                    new_vals = []
                    changed = False
                    for elt, val_elt in zip(tgt.elts, stmt.value.elts):
                        if isinstance(elt, ast.Name) and elt.id in overrides and elt.id not in replaced:
                            replaced.add(elt.id)
                            new_vals.append(ast.parse(repr(overrides[elt.id]), mode="eval").body)
                            changed = True
                        else:
                            new_vals.append(val_elt)
                    if changed:
                        new_stmt = ast.Assign(targets=[tgt], value=ast.Tuple(elts=new_vals, ctx=ast.Load()))
                        ast.copy_location(new_stmt, stmt)
                        ast.fix_missing_locations(new_stmt)
                        new_body.append(new_stmt)
                        continue
            new_body.append(stmt)
        t.body = new_body
        ast.fix_missing_locations(t)
        return _run_sandbox(t)

    def _demo_check(value_check, ok_msg, fail_msg):
        if value_check(env):
            return (True, ok_msg)
        return (False, fail_msg)

    ALL_TAGS = (
        "三倍速階梯星號",
        "平方倍增星號排版",
        "帶主對角線的空心方陣",
        "田字窗格空心矩陣",
        "靠左數字階梯三角形",
        "弗洛伊德三角形",
        "倒數字三角形",
        "倒階梯連續數列總和",
        "靠右倒直角三角形",
        "靠右數字直角三角形",
        "倒金字塔排版",
        "數字對稱金字塔",
        "計時沙漏形排版",
        "空心菱形排版",
        "乘法方陣極值查找",
        "中心曼哈頓距離漸變方陣",
    )

    # --- 範例題 (8 題：4 + 7*3 = 25) ---
    def _chk_661_demo(g):
        return _demo_check(lambda e: e.get("demo_h066") == 4, "範例 6-6-1 已執行！", "請先執行 6-6-1 的範例儲存格。")
    def _chk_662_demo(g):
        return _demo_check(lambda e: e.get("demo_h1") == 4 and e.get("demo_w066") == 6, "範例 6-6-2 已執行！", "請先執行 6-6-2 的範例儲存格。")
    def _chk_663_demo(g):
        return _demo_check(lambda e: e.get("demo_n066") == 4, "範例 6-6-3 已執行！", "請先執行 6-6-3 的範例儲存格。")
    def _chk_664_demo(g):
        return _demo_check(lambda e: e.get("demo_n9") == 4, "範例 6-6-4 已執行！", "請先執行 6-6-4 的範例儲存格。")
    def _chk_665_demo(g):
        return _demo_check(lambda e: e.get("demo_n10") == 4, "範例 6-6-5 已執行！", "請先執行 6-6-5 的範例儲存格。")
    def _chk_666_demo(g):
        return _demo_check(lambda e: e.get("demo_n11") == 4, "範例 6-6-6 已執行！", "請先執行 6-6-6 的範例儲存格。")
    def _chk_667_demo(g):
        return _demo_check(lambda e: e.get("demo_n12") == 3, "範例 6-6-7 已執行！", "請先執行 6-6-7 的範例儲存格。")
    def _chk_668_demo(g):
        return _demo_check(lambda e: e.get("demo_r_max") == 3 and e.get("demo_c_max") == 3 and e.get("demo_v066") == 10, "範例 6-6-8 已執行！", "請先執行 6-6-8 的範例儲存格。")

    # --- 填空題 ---
    def _chk_661_fill(g):
        c = _latest_cell(cells, lambda c: "H066" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-6-1 填空題填入 stars_count！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and _pattern_lines(out) == ["***", "*****", "*******", "*********"]:
            return (True, "等差階梯星號排版正確！")
        return (False, "請確認輸出 3, 5, 7, 9 顆星號！")

    def _chk_662_fill(g):
        c = _latest_cell(cells, lambda c: {"H3", "W066"} <= c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-6-2 填空題填入 H3 - 1 與 W066 - 1！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and _pattern_lines(out) == ["*****", "*   *", "*****"]:
            return (True, "空心方框邊界條件正確！")
        return (False, "請確認輸出 3x5 空心方框！")

    def _chk_663_fill(g):
        c = _latest_cell(cells, lambda c: "N7" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-6-3 填空題填入 r 與 print()！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and _pattern_lines(out) == ["*" * i for i in range(1, 6)]:
            return (True, "靠左直角三角形排版正確！")
        return (False, "請確認輸出高度 5 之靠左直角三角形！")

    def _chk_664_fill(g):
        c = _latest_cell(cells, lambda c: "N10" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-6-4 填空題填入 N10, 0, -1！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and _pattern_lines(out) == ["*" * i for i in range(5, 0, -1)]:
            return (True, "負步進倒直角三角形排版正確！")
        return (False, "請確認輸出高度 5 之倒直角三角形！")

    def _chk_665_fill(g):
        c = _latest_cell(cells, lambda c: "N13" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-6-5 填空題填入 N13 - r 與 r！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and _pattern_lines(out) == [" " * (5 - i) + "*" * i for i in range(1, 6)]:
            return (True, "靠右直角三角形排版正確！")
        return (False, "請確認輸出高度 5 之靠右直角三角形！")

    def _chk_666_fill(g):
        c = _latest_cell(cells, lambda c: "N16" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-6-6 填空題填入 N16 - i 與 2 * i - 1！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and _pattern_lines(out) == [" " * (5 - i) + "*" * (2 * i - 1) for i in range(1, 6)]:
            return (True, "正金字塔空格與奇數星號公式正確！")
        return (False, "請確認輸出高度 5 之正金字塔！")

    def _chk_667_fill(g):
        c = _latest_cell(cells, lambda c: "N19" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-6-7 填空題填入 N19 - 1 與 0！")
        ok, out, _ = _run_sandbox(c["tree"])
        exp = [" " * (4 - i) + "*" * (2 * i - 1) for i in (1, 2, 3, 4, 3, 2, 1)]
        if ok and _pattern_lines(out) == exp:
            return (True, "菱形下半部倒數邊界正確！")
        return (False, "請確認輸出半徑 4 之對稱菱形！")

    def _chk_668_fill(g):
        c = _latest_cell(cells, lambda c: "N22" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None:
            return (False, "請在 6-6-8 填空題填入模除運算數 2！")
        ok, out, _ = _run_sandbox(c["tree"])
        exp = ["# . # .", ". # . #", "# . # .", ". # . #"]
        if ok and _pattern_lines(out) == exp:
            return (True, "棋盤交錯符號方陣排版正確！")
        return (False, "請確認輸出 4x4 交錯 # 與 . 棋盤！")

    # --- 練習題 ---
    def _chk_661_prac(g):
        c = _find_by_tag_or_fallback("三倍速階梯星號", lambda c: {"H1", "tot_star"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請使用雙重迴圈每列印出 3 * r 顆星號並統計 tot_star！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"H1": 2})
        ok2, out2, ns2 = _run_with_overrides(c["tree"], {"H1": 3})
        if (
            ok1 and ns1.get("tot_star") == 9 and _contains_subseq_lines(_pattern_lines(out1), ["***", "******"])
            and ok2 and ns2.get("tot_star") == 18 and _contains_subseq_lines(_pattern_lines(out2), ["***", "******", "*********"])
        ):
            return (True, "三倍速階梯星號雙測資通過！")
        return (False, "請確認 H1=2 得 9 顆、H1=3 得 18 顆且星號排版正確！")

    def _chk_662_prac(g):
        c = _find_by_tag_or_fallback("帶主對角線的空心方陣", lambda c: {"N066", "star_count"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版四邊框加主對角線星號方陣並統計 star_count！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"N066": 4})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N066": 5})
        if ok1 and ns1.get("star_count") == 14 and _contains_subseq_lines(_pattern_lines(out1), ["****", "** *", "* **", "****"]) and ok2 and ns2.get("star_count") == 19:
            return (True, "主對角線空心方陣雙測資通過！")
        return (False, "請確認 N066=4 得 14 顆且對角線正確、N066=5 得 19 顆！")

    def _chk_663_prac(g):
        c = _find_by_tag_or_fallback("靠左數字階梯三角形", lambda c: {"N8", "number_sum"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版靠左數字階梯並累加總和 number_sum！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"N8": 3})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N8": 4})
        if ok1 and ns1.get("number_sum") == 14 and _contains_subseq_lines(_pattern_lines(out1), ["1", "2 2", "3 3 3"]) and ok2 and ns2.get("number_sum") == 30:
            return (True, "靠左數字階梯雙測資通過！")
        return (False, "請確認 N8=3 得 14、N8=4 得 30 且排版正確！")

    def _chk_664_prac(g):
        c = _find_by_tag_or_fallback("倒數字三角形", lambda c: {"N11", "one_count"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版倒數字三角形並統計數字 1 的個數 one_count！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"N11": 3})
        ok2, out2, ns2 = _run_with_overrides(c["tree"], {"N11": 4})
        if (
            ok1 and ns1.get("one_count") == 1 and _contains_subseq_lines(_pattern_lines(out1), ["3 3 3", "2 2", "1"])
            and ok2 and ns2.get("one_count") == 1 and _contains_subseq_lines(_pattern_lines(out2), ["4 4 4 4", "3 3 3", "2 2", "1"])
        ):
            return (True, "倒數字三角形雙測資通過！")
        return (False, "請確認 N11=3/4 圖案排版與 one_count==1 正確！")

    def _chk_665_prac(g):
        c = _find_by_tag_or_fallback("靠右倒直角三角形", lambda c: {"N14", "tot_spcs"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版靠右倒直角三角形並統計空格總數 tot_spcs！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"N14": 3})
        ok2, out2, ns2 = _run_with_overrides(c["tree"], {"N14": 4})
        if (
            ok1 and ns1.get("tot_spcs") == 3 and _contains_subseq_lines(_pattern_lines(out1), ["***", " **", "  *"])
            and ok2 and ns2.get("tot_spcs") == 6 and _contains_subseq_lines(_pattern_lines(out2), ["****", " ***", "  **", "   *"])
        ):
            return (True, "靠右倒直角三角形雙測資通過！")
        return (False, "請確認 N14=3 得 3 空格、N14=4 得 6 空格且排版正確！")

    def _chk_666_prac(g):
        c = _find_by_tag_or_fallback("倒金字塔排版", lambda c: {"N17", "tpstar"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版倒金字塔並統計星號總數 tpstar！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"N17": 3})
        ok2, out2, ns2 = _run_with_overrides(c["tree"], {"N17": 4})
        if (
            ok1 and ns1.get("tpstar") == 9 and _contains_subseq_lines(_pattern_lines(out1), ["*****", " ***", "  *"])
            and ok2 and ns2.get("tpstar") == 16 and _contains_subseq_lines(_pattern_lines(out2), ["*******", " *****", "  ***", "   *"])
        ):
            return (True, "倒金字塔排版雙測資通過！")
        return (False, "請確認 N17=3 得 9 顆、N17=4 得 16 顆且對齊正確！")

    def _chk_667_prac(g):
        c = _find_by_tag_or_fallback("計時沙漏形排版", lambda c: {"N20", "hglass_n"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版沙漏形並統計星號總數 hglass_n！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"N20": 3})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N20": 4})
        if ok1 and ns1.get("hglass_n") == 17 and _contains_subseq_lines(_pattern_lines(out1), ["*****", " ***", "  *", " ***", "*****"]) and ok2 and ns2.get("hglass_n") == 31:
            return (True, "計時沙漏形排版雙測資通過！")
        return (False, "請確認 N20=3 得 17 顆、N20=4 得 31 顆且對稱正確！")

    def _chk_668_prac(g):
        c = _find_by_tag_or_fallback("乘法方陣極值查找", lambda c: {"N23", "inner_max"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版乘法方陣並查找非邊框內部元素最大值 inner_max！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"N23": 4})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N23": 5})
        ok3, _, ns3 = _run_with_overrides(c["tree"], {"N23": 2})
        if ok1 and ns1.get("inner_max") == 9 and ok2 and ns2.get("inner_max") == 16 and ok3 and ns3.get("inner_max") == 0:
            return (True, "乘法方陣內部極值查找三測資通過！")
        return (False, "請確認 N23=4→9、5→16、2→0！")

    # --- 挑戰題 ---
    def _chk_661_chal(g):
        c = _find_by_tag_or_fallback("平方倍增星號排版", lambda c: {"H2", "totstar066"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請以雙重迴圈每列印出 r**2 顆星號並統計 totstar066！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"H2": 4})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"H2": 3})
        if ok1 and ns1.get("totstar066") == 30 and _contains_subseq_lines(_pattern_lines(out1), ["*", "****", "*********", "****************"]) and ok2 and ns2.get("totstar066") == 14:
            return (True, "平方倍增星號排版雙測資通過！")
        return (False, "請確認 H2=4 得 30 顆、H2=3 得 14 顆！")

    def _chk_662_chal(g):
        c = _find_by_tag_or_fallback("田字窗格空心矩陣", lambda c: {"N6", "plus_count"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版田字窗格並統計 '+' 總數 plus_count！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"N6": 5})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N6": 3})
        if ok1 and ns1.get("plus_count") == 21 and _contains_subseq_lines(_pattern_lines(out1), ["+++++", "+ + +", "+++++", "+ + +", "+++++"]) and ok2 and ns2.get("plus_count") == 9:
            return (True, "田字窗格空心矩陣雙測資通過！")
        return (False, "請確認 N6=5 得 21 個 '+'、N6=3 得 9 個 '+'！")

    def _chk_663_chal(g):
        c = _find_by_tag_or_fallback("弗洛伊德三角形", lambda c: {"N9", "cur_num066", "lst_num"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版弗洛伊德流水號三角形並計算 lst_num！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"N9": 4})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N9": 3})
        if ok1 and ns1.get("lst_num") == 10 and ok2 and ns2.get("lst_num") == 6:
            return (True, "弗洛伊德三角形雙測資通過！")
        return (False, "請確認 N9=4 得 10、N9=3 得 6！")

    def _chk_664_chal(g):
        c = _find_by_tag_or_fallback("倒階梯連續數列總和", lambda c: {"N12", "total_val"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版倒階梯連續數列並累加 total_val！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"N12": 4})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N12": 3})
        if ok1 and ns1.get("total_val") == 20 and _contains_subseq_lines(_pattern_lines(out1), ["1 2 3 4", "1 2 3", "1 2", "1"]) and ok2 and ns2.get("total_val") == 10:
            return (True, "倒階梯連續數列總和雙測資通過！")
        return (False, "請確認 N12=4 得 20、N12=3 得 10！")

    def _chk_665_chal(g):
        c = _find_by_tag_or_fallback("靠右數字直角三角形", lambda c: "N15" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請以前置空格與數字內迴圈排版靠右數字直角三角形！")
        ok1, out1, _ = _run_with_overrides(c["tree"], {"N15": 4})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"N15": 3})
        if ok1 and _contains_subseq_lines(_pattern_lines(out1), ["   1", "  12", " 123", "1234"]) and ok2 and _contains_subseq_lines(_pattern_lines(out2), ["  1", " 12", "123"]):
            return (True, "靠右數字直角三角形雙測資通過！")
        return (False, "請確認前置空格與靠右數字排版完全對齊！")

    def _chk_666_chal(g):
        c = _find_by_tag_or_fallback("數字對稱金字塔", lambda c: "N18" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版左右對稱的數字金字塔！")
        ok1, out1, _ = _run_with_overrides(c["tree"], {"N18": 4})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"N18": 3})
        if ok1 and _contains_subseq_lines(_pattern_lines(out1), ["   1", "  121", " 12321", "1234321"]) and ok2 and _contains_subseq_lines(_pattern_lines(out2), ["  1", " 121", "12321"]):
            return (True, "數字對稱金字塔雙測資通過！")
        return (False, "請確認迴文數字金字塔前置空格與對稱數字正確！")

    def _chk_667_chal(g):
        c = _find_by_tag_or_fallback("空心菱形排版", lambda c: "N21" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版內部鏤空的空心菱形！")
        ok1, out1, _ = _run_with_overrides(c["tree"], {"N21": 4})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"N21": 3})
        exp1 = ["   *", "  * *", " *   *", "*     *", " *   *", "  * *", "   *"]
        exp2 = ["  *", " * *", "*   *", " * *", "  *"]
        if ok1 and _contains_subseq_lines(_pattern_lines(out1), exp1) and ok2 and _contains_subseq_lines(_pattern_lines(out2), exp2):
            return (True, "空心菱形排版雙測資通過！")
        return (False, "請確認空心菱形邊框星號與內部空格對齊正確！")

    def _chk_668_chal(g):
        c = _find_by_tag_or_fallback("中心曼哈頓距離漸變方陣", lambda c: {"N24", "totdstsum"} <= c["top_names"])
        if c is None or _loop_depth(c["tree"]) < 2:
            return (False, "請排版中心曼哈頓距離方陣並計算總和 totdstsum！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"N24": 5})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"N24": 3})
        if ok1 and ns1.get("totdstsum") == 60 and ok2 and ns2.get("totdstsum") == 12:
            return (True, "中心曼哈頓距離方陣雙測資通過！")
        return (False, "請確認 N24=5 得 60、N24=3 得 12！")

    test_cases = [
        ("6-6-1", "範例題", "執行代數關係推導星號範例", 4, ("demo_h066",), _chk_661_demo),
        ("6-6-1", "填空題", "等差階梯星號內層範圍 (stars_count)", 4, (), _chk_661_fill),
        ("6-6-1", "練習題", "三倍速階梯星號 (tot_star)", 4, ("tot_star",), _chk_661_prac),
        ("6-6-1", "挑戰題", "平方倍增星號排版 (totstar066)", 4, ("totstar066",), _chk_661_chal),

        ("6-6-2", "範例題", "執行空心矩形邊框範例", 3, ("demo_h1", "demo_w066"), _chk_662_demo),
        ("6-6-2", "填空題", "空心方框邊界條件 (H3, W066)", 3, (), _chk_662_fill),
        ("6-6-2", "練習題", "主對角線空心方陣 (star_count)", 3, ("star_count",), _chk_662_prac),
        ("6-6-2", "挑戰題", "田字窗格空心矩陣 (plus_count)", 3, ("plus_count",), _chk_662_chal),

        ("6-6-3", "範例題", "執行靠左直角三角形範例", 3, ("demo_n066",), _chk_663_demo),
        ("6-6-3", "填空題", "靠左直角三角形內層走訪與換行", 3, (), _chk_663_fill),
        ("6-6-3", "練習題", "靠左數字階梯總和 (number_sum)", 3, ("number_sum",), _chk_663_prac),
        ("6-6-3", "挑戰題", "弗洛伊德流水號三角形 (lst_num)", 3, ("lst_num", "cur_num066"), _chk_663_chal),

        ("6-6-4", "範例題", "執行倒直角三角形範例", 3, ("demo_n9",), _chk_664_demo),
        ("6-6-4", "填空題", "負步進倒直角三角形 (N10)", 3, (), _chk_664_fill),
        ("6-6-4", "練習題", "倒數字三角形 (one_count)", 3, ("one_count",), _chk_664_prac),
        ("6-6-4", "挑戰題", "倒階梯連續數列總和 (total_val)", 3, ("total_val",), _chk_664_chal),

        ("6-6-5", "範例題", "執行靠右直角三角形範例", 3, ("demo_n10",), _chk_665_demo),
        ("6-6-5", "填空題", "靠右直角三角形雙內迴圈 (N13)", 3, (), _chk_665_fill),
        ("6-6-5", "練習題", "靠右倒直角三角形 (tot_spcs)", 3, ("tot_spcs",), _chk_665_prac),
        ("6-6-5", "挑戰題", "靠右數字直角三角形 (N15)", 3, ("N15",), _chk_665_chal),

        ("6-6-6", "範例題", "執行正三角形金字塔範例", 3, ("demo_n11",), _chk_666_demo),
        ("6-6-6", "填空題", "正金字塔空格與星號公式 (N16)", 3, (), _chk_666_fill),
        ("6-6-6", "練習題", "倒金字塔星號總數 (tpstar)", 3, ("tpstar",), _chk_666_prac),
        ("6-6-6", "挑戰題", "數字對稱金字塔 (N18)", 3, ("N18",), _chk_666_chal),

        ("6-6-7", "範例題", "執行菱形分段拼裝範例", 3, ("demo_n12",), _chk_667_demo),
        ("6-6-7", "填空題", "菱形下半部倒數邊界 (N19)", 3, (), _chk_667_fill),
        ("6-6-7", "練習題", "計時沙漏形星號總數 (hglass_n)", 3, ("hglass_n",), _chk_667_prac),
        ("6-6-7", "挑戰題", "空心菱形排版 (N21)", 3, ("N21",), _chk_667_chal),

        ("6-6-8", "範例題", "執行連續流水號 3x3 矩陣範例", 3, ("demo_r_max", "demo_c_max", "demo_v066"), _chk_668_demo),
        ("6-6-8", "填空題", "棋盤交錯模除條件判斷 (N22)", 3, (), _chk_668_fill),
        ("6-6-8", "練習題", "乘法方陣內部極值查找 (inner_max)", 3, ("inner_max",), _chk_668_prac),
        ("6-6-8", "挑戰題", "中心曼哈頓距離總和 (totdstsum)", 3, ("totdstsum",), _chk_668_chal),
    ]

    pass_count = 0
    item_results = []
    item_outputs = []

    for uid, qtype, name, pts, watch, checker in test_cases:
        try:
            ok, msg = checker(env)
        except Exception:
            ok, msg = False, "執行檢驗時發生異常，請確認程式碼是否可正常執行"

        item_score = pts if ok else 0
        total_score += item_score
        if ok:
            pass_count += 1
            icon = "✅"
            status = f"通過 (+{pts}分)"
        else:
            icon = "❌"
            status = f"未通過 (0/{pts}分)"

        out_lines = [f"{icon} [{uid} {qtype}] {_pad(name, 44)} ➔ {status}"]
        if not ok:
            out_lines.append(f"   💡 提示：{msg}")
        item_outputs.append(out_lines)

        item_results.append({
            "uid": uid,
            "type": qtype,
            "name": name,
            "passed": ok,
            "score": item_score,
            "max_score": pts,
            "message": msg,
            "student_value": _student_value(env, watch)
        })

    if total_score >= 90:
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通幾何圖形代數映射與星號排版演算法，對稱拼接與曼哈頓方陣游刃有餘！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，直角三角形、金字塔與空心邊框控制嫻熟！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調空格或星號代數式！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 6-6：幾何圖形與星號排版演算法 —— 自動評分報告")
    print("=" * 72)
    print(f" 📈 本單元實作測驗總得分：{total_score} / {max_score} 分（通過題數：{pass_count} / {len(test_cases)} 題）")
    print(f" 🎖️ 獲得榮譽等級：{badge}")
    print("=" * 72)
    print(f" 👤 學員姓名：{declared_name}")
    print(f" 🆔 學號座號：{declared_id}")
    if google_email:
        print(f" 🔑 Google 帳號認證：{google_email}（暱稱：{final_google_name}）")
    elif not is_colab:
        print(f" 💻 執行環境：本機環境（免登入自評）")
    else:
        print(f" 📧 登記信箱：{final_email}")
    print(f" ⏰ 送交時間：{timestamp_str}")
    print("=" * 72)
    print(" 📝 題目作答細項檢驗：")
    for lines in item_outputs:
        for line in lines:
            print(line)
    print("=" * 72)

    # 試算表姓名、學號用學生輸入原值。暱稱與 email 在本機填「本機測試」。
    if google_email:
        sheet_google_name = google_name if google_name else declared_name
        sheet_google_email = google_email
    elif not is_colab:
        sheet_google_name = "本機測試"
        sheet_google_email = "本機測試"
    else:
        sheet_google_name = "未認證"
        sheet_google_email = "未認證"

    score_fingerprint = ",".join(
        f"{item['uid']}:{item['type']}:{'1' if item['passed'] else '0'}"
        for item in item_results
    )

    # --------------------------------------------------------------------------
    # 📡 雲端後台成績記錄（Google Apps Script 試算表 Webhook）
    # 欄位拆開送出。相同成績是否寫入由 Apps Script 判斷，這裡只讀回應。
    # 鐵律：絕不產生任何本地日誌暫存檔。
    # --------------------------------------------------------------------------
    log_data = {
        "unit": "6-6",
        "unit_title": "幾何圖形與星號排版演算法",
        "declared_name": declared_name,
        "declared_id": declared_id,
        "google_name": sheet_google_name,
        "google_email": sheet_google_email,
        "student_name": declared_name,
        "student_id": declared_id,
        "name": declared_name,
        "id": declared_id,
        "student_email": sheet_google_email,
        "email": sheet_google_email,
        "timestamp": timestamp_str,
        "total_score": total_score,
        "max_score": max_score,
        "pass_count": pass_count,
        "total_count": len(test_cases),
        "badge": badge,
        "details": item_results,
        "grader_version": GRADER_VERSION,
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_6_6.py",
        "notebook_file": NOTEBOOK_FILE,
        "score_fingerprint": score_fingerprint
    }

    if LOG_WEBHOOK_URL:
        try:
            req_data = json.dumps(log_data, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                LOG_WEBHOOK_URL,
                data=req_data,
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=5) as response:
                raw_body = response.read().decode("utf-8", errors="replace").strip()
            status = ""
            if raw_body:
                try:
                    payload = json.loads(raw_body)
                    if isinstance(payload, dict):
                        status = str(payload.get("status", "")).strip().lower()
                except json.JSONDecodeError:
                    status = ""
            if status == "duplicate":
                print("📡 [雲端回報] 成績與上次相同，未重複登錄（本機成績仍有效）。\n")
            else:
                print("📡 [雲端回報] 成績已成功上傳並登錄至授課試算表！\n")
        except Exception:
            # 離線測試或連線逾時溫和提示，絕不噴出紅色例外
            if not is_colab:
                print("📡 [本機模式] 成績已於本機評分完成（雲端試算表未連線）。\n")
            else:
                print("📡 [離線模式] 暫時無法連線至雲端試算表，但本機評分已完成。\n")

    if total_score < 100:
        print("\n💡 小技巧：若有題目顯示 ❌ 未通過，請回到上方對應題目的儲存格修改程式碼，")
        print("   並務必重新點擊該題的『▶ 播放鍵』執行，再回來執行此評分儲存格就可以刷新成績與紀錄囉！")
        print("=" * 72)


# 執行評分
auto_grade_unit_6_6()

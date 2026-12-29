# ==============================================================================
# 🧪 《PythAPCS123》單元 6-4：迴圈流程跳轉控制（break, continue 與 for...else） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_6_4.py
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
NOTEBOOK_FILE = "PythAPCS123_6-4_loop_break_and_continue.ipynb"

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


def auto_grade_unit_6_4(env=None):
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

    def _has_mod_in_loop(tree, divisor=None):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for n in ast.walk(loop):
                    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
                        if divisor is None:
                            return True
                        if isinstance(n.right, ast.Constant) and n.right.value == divisor:
                            return True
        return False

    def _has_accum_in_loop(tree, var_name):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for n in ast.walk(loop):
                    if (
                        isinstance(n, ast.AugAssign)
                        and isinstance(n.op, ast.Add)
                        and isinstance(n.target, ast.Name)
                        and n.target.id == var_name
                    ):
                        return True
                    if isinstance(n, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id == var_name for t in n.targets
                    ):
                        if (
                            isinstance(n.value, ast.BinOp)
                            and isinstance(n.value.op, ast.Add)
                            and any(
                                isinstance(x, ast.Name) and x.id == var_name
                                for x in ast.walk(n.value)
                            )
                        ):
                            return True
        return False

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
        "目標幸運數字",
        "搜尋最小公倍數",
        "非負數與非五倍數之和",
        "安全使用 continue",
        "字串字元掃描與跳轉",
        "雙指標計數統計",
        "質數判斷程式碼",
        "區間質數計數器",
        "水庫蓄水量監控數據清洗",
        "字串字母過濾器",
        "違規字元",
        "while ... else 模擬",
        "未知步數的倍數逼近",
        "動態追逐遊戲",
        "等差數列",
        "三次重試安全驗證",
    )

    # --- 範例題 (8 題：4 + 7*3 = 25) ---
    def _chk_641_demo(g):
        return _demo_check(lambda e: e.get("demo_num") == 14, "範例 6-4-1 已執行！", "請先執行 6-4-1 的範例儲存格。")
    def _chk_642_demo(g):
        return _demo_check(lambda e: e.get("demo_n") == 10, "範例 6-4-2 已執行！", "請先執行 6-4-2 的範例儲存格。")
    def _chk_643_demo(g):
        return _demo_check(lambda e: e.get("demo_i") == 6, "範例 6-4-3 已執行！", "請先執行 6-4-3 的範例儲存格。")
    def _chk_644_demo(g):
        return _demo_check(lambda e: e.get("demo_n064") == 97 and e.get("demo_prime") is True, "範例 6-4-4 已執行！", "請先執行 6-4-4 的範例儲存格。")
    def _chk_645_demo(g):
        return _demo_check(lambda e: e.get("demo_s064") == 255 and e.get("demo_c064") == 3, "範例 6-4-5 已執行！", "請先執行 6-4-5 的範例儲存格。")
    def _chk_646_demo(g):
        return _demo_check(
            lambda e: _latest_cell(cells, lambda c: "demo_x" in c["top_names"] and _has_str_lit(c["tree"], "else 區塊"), include_demo=True) is not None,
            "範例 6-4-6 已執行！",
            "請先執行 6-4-6 的範例儲存格。",
        )
    def _chk_647_demo(g):
        return _demo_check(lambda e: e.get("demo_bll") == 100 and e.get("demo_i064") == 4, "範例 6-4-7 已執行！", "請先執行 6-4-7 的範例儲存格。")
    def _chk_648_demo(g):
        return _demo_check(lambda e: e.get("demo_tg064") == 5 and e.get("demo_f064") is True, "範例 6-4-8 已執行！", "請先執行 6-4-8 的範例儲存格。")

    # --- 填空題 ---
    def _chk_641_fill(g):
        c = _latest_cell(cells, lambda c: "tot_wt" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_node(c["tree"], ast.Break):
            return (False, "請在 6-4-1 填空題填入緊急煞車關鍵字 break！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("tot_wt", 0) > 300 and ns.get("passenger_id") == 4:
            return (True, "電梯超重 break 中斷正確！")
        return (False, "請確認第 4 位乘客超重時立即 break！")

    def _chk_642_fill(g):
        c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "保留輸出"))
        if c is None or not _has_node(c["tree"], ast.Continue):
            return (False, "請在 6-4-2 填空題填入跳步關鍵字 continue！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and "4" not in out and "7" not in out and all(str(k) in out for k in (1, 2, 3, 5, 6, 8)):
            return (True, "指定數值 continue 跳步正確！")
        return (False, "請確認跳過 4 與 7，印出其餘數字！")

    def _chk_643_fill(g):
        c = _latest_cell(cells, lambda c: {"cnt_brk", "cnt_cntn"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.Break) and _has_node(c["tree"], ast.Continue)):
            return (False, "請在 6-4-3 填空題分別填入 break 與 continue！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("cnt_brk") == 4 and ns.get("cnt_cntn") == 8:
            return (True, "break (4次) 與 continue (8次) 對比正確！")
        return (False, "請確認 cnt_brk == 4 且 cnt_cntn == 8！")

    def _chk_644_fill(g):
        c = _latest_cell(cells, lambda c: {"tst_val", "is_p"} <= c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_node(c["tree"], ast.Break):
            return (False, "請在 6-4-4 填空題填入 0 與 break！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"tst_val": 49})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"tst_val": 29})
        if ok1 and ns1.get("is_p") is False and ok2 and ns2.get("is_p") is True:
            return (True, "質數檢驗整除與 break 填空正確！")
        return (False, "請確認 tst_val=49 得 False、29 得 True！")

    def _chk_645_fill(g):
        c = _latest_cell(cells, lambda c: "prod_odd" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_node(c["tree"], ast.Continue):
            return (False, "請在 6-4-5 填空題填入 continue！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("prod_odd") == 105:
            return (True, "偶數衛語句 continue 奇數連乘 (105) 正確！")
        return (False, "請確認 prod_odd == 105！")

    def _chk_646_fill(g):
        c = _latest_cell(cells, lambda c: "chk_prime" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not (_has_orelse(c["tree"], ast.For) and _has_node(c["tree"], ast.Break)):
            return (False, "請在 6-4-6 填空題填入與 for 對齊的 else 關鍵字！")
        ok1, out1, _ = _run_with_overrides(c["tree"], {"chk_prime": 17})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"chk_prime": 15})
        if ok1 and "質數" in out1 and ok2 and "合數" in out2:
            return (True, "for...else 質數檢驗填空正確！")
        return (False, "請確認 17 輸出質數、15 輸出合數！")

    def _chk_647_fill(g):
        c = _latest_cell(cells, lambda c: {"seed", "rolls"} <= c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None or not (_has_while_true(c["tree"]) and _has_node(c["tree"], ast.Break)):
            return (False, "請在 6-4-7 填空題填入 while True 與 break！")
        ok, out, ns = _run_sandbox(c["tree"])
        if ok and ns.get("dice") == 6 and ns.get("rolls", 0) >= 1 and "6 點" in out:
            return (True, "while True 骰子自由出口填空正確！")
        return (False, "請確認擲出 6 點時立即 break！")

    def _chk_648_fill(g):
        c = _latest_cell(cells, lambda c: {"word", "found_o"} <= c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_node(c["tree"], ast.Break):
            return (False, "請在 6-4-8 填空題填入尋獲時的煞車指令 break！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"word": "PYTHON"})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"word": "APCS"})
        if ok1 and ns1.get("found_o") is True and ok2 and ns2.get("found_o") is False:
            return (True, "尋獲目標才 break 修正正確！")
        return (False, "請確認 word='PYTHON' 為 True、'APCS' 為 False！")

    # --- 練習題 ---
    def _chk_641_prac(g):
        c = _find_by_tag_or_fallback("目標幸運數字", lambda c: {"tg064", "found", "stps064"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_node(c["tree"], ast.Break)):
            return (False, "請使用 for 迴圈搜尋 tg064，命中時設 found=True、記錄 stps064 並 break！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"tg064": 37})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"tg064": 150})
        if ok1 and ns1.get("found") is True and ns1.get("stps064") == 37 and ok2 and ns2.get("found") is False and ns2.get("stps064") == 0:
            return (True, "目標幸運數字搜尋雙測資通過！")
        return (False, "請確認 tg064=37 得 (True, 37)、tg064=150 得 (False, 0)！")

    def _chk_642_prac(g):
        c = _find_by_tag_or_fallback("非負數與非五倍數之和", lambda c: "sum_fltr" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not (
            _has_node(c["tree"], ast.For)
            and _has_node(c["tree"], ast.Continue)
            and _has_mod_in_loop(c["tree"], 5)
            and _has_accum_in_loop(c["tree"], "sum_fltr")
        ):
            return (False, "請走訪 1 到 20，遇 5 的倍數（% 5）使用 continue 跳過，其餘在迴圈內累加至 sum_fltr！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("sum_fltr") == 160:
            return (True, "跳過 5 的倍數累加 (160) 正確！")
        return (False, "請確認 sum_fltr == 160！")

    def _chk_643_prac(g):
        c = _find_by_tag_or_fallback("字串字元掃描與跳轉", lambda c: {"txt", "fltr_txt"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.Continue) and _has_node(c["tree"], ast.Break)):
            return (False, "請遇 '#' continue、遇 '*' break，其餘字元串接至 fltr_txt！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"txt": "APCS#PYTHON*EXAM"})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"txt": "A#B*C"})
        if ok1 and ns1.get("fltr_txt") == "APCSPYTHON" and ok2 and ns2.get("fltr_txt") == "AB":
            return (True, "特殊符號過濾與終止雙測資通過！")
        return (False, "請確認 txt='APCS#PYTHON*EXAM' 得 'APCSPYTHON'、'A#B*C' 得 'AB'！")

    def _chk_644_prac(g):
        c = _find_by_tag_or_fallback("質數判斷程式碼", lambda c: {"cndd_num", "out_prm"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_node(c["tree"], ast.Break)):
            return (False, "請以 for 迴圈與 break 檢驗質數並存入 out_prm！")
        for num, exp in ((29, True), (77, False), (1, False)):
            ok, _, ns = _run_with_overrides(c["tree"], {"cndd_num": num})
            if not ok or ns.get("out_prm") is not exp:
                return (False, f"當 cndd_num={num} 時 out_prm 應為 {exp}！")
        return (True, "質數判定旗標三測資通過！")

    def _chk_645_prac(g):
        c = _find_by_tag_or_fallback("水庫蓄水量監控數據清洗", lambda c: {"effc_wtr", "vld_rdng"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.Continue):
            return (False, "請以 continue 跳過負數與 0，計算有效進水量 effc_wtr 與筆數 vld_rdng！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("effc_wtr") == 150 and ns.get("vld_rdng") == 3:
            return (True, "水庫進水量雜訊清洗 (150, 3) 正確！")
        return (False, "請確認 effc_wtr == 150 且 vld_rdng == 3！")

    def _chk_646_prac(g):
        c = _find_by_tag_or_fallback("違規字元", lambda c: {"pwd", "status"} <= c["top_names"])
        if c is None or not (_has_orelse(c["tree"], ast.For) and _has_node(c["tree"], ast.Break)):
            return (False, "請使用 for...else 搜尋 '!'，發現設 INVALID 並 break，否則設 ALL_VALID！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"pwd": "APCS2026Safe"})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"pwd": "APCS!2026"})
        if ok1 and ns1.get("status") == "ALL_VALID" and ok2 and ns2.get("status") == "INVALID":
            return (True, "for...else 密碼違規搜尋雙測資通過！")
        return (False, "請確認無驚嘆號為 ALL_VALID、含驚嘆號為 INVALID！")

    def _chk_647_prac(g):
        c = _find_by_tag_or_fallback("未知步數的倍數逼近", lambda c: {"cur_val064", "stps2"} <= c["top_names"])
        if c is None or not (_has_while_true(c["tree"]) and _has_node(c["tree"], ast.Break)):
            return (False, "請使用 while True 與 break 讓 cur_val064 *= 2 逼近 >= 1000！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"cur_val064": 1, "stps2": 0})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"cur_val064": 250, "stps2": 0})
        if ok1 and ns1.get("cur_val064") == 1024 and ns1.get("stps2") == 10 and ok2 and ns2.get("cur_val064") == 1000 and ns2.get("stps2") == 2:
            return (True, "while True 倍數逼近雙測資通過！")
        return (False, "請確認起點 1 得 (1024, 10)、起點 250 得 (1000, 2)！")

    def _chk_648_prac(g):
        c = _find_by_tag_or_fallback("等差數列", lambda c: "target_val" in c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None or not _has_node(c["tree"], ast.Break):
            return (False, "請使用 while 迴圈尋找首個 > 20 的等差項存入 target_val 並 break！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("target_val") == 23:
            return (True, "等差數列首個大於 20 之項 (23) 正確！")
        return (False, "請確認 target_val == 23！")

    # --- 挑戰題 ---
    def _chk_641_chal(g):
        c = _find_by_tag_or_fallback("搜尋最小公倍數", lambda c: {"num064", "num_b064", "lcm"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_node(c["tree"], ast.Break)):
            return (False, "請使用 for 迴圈與 break 搜尋 num064、num_b064 的最小公倍數 lcm！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"num064": 12, "num_b064": 18})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"num064": 4, "num_b064": 6})
        if ok1 and ns1.get("lcm") == 36 and ok2 and ns2.get("lcm") == 12:
            return (True, "搜尋最小公倍數雙測資通過！")
        return (False, "請確認 (12, 18) 得 36、(4, 6) 得 12！")

    def _chk_642_chal(g):
        c = _find_by_tag_or_fallback("安全使用 continue", lambda c: {"num6", "total_odd"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.While) and _has_node(c["tree"], ast.Continue)):
            return (False, "請在 while 迴圈中將步進置於 continue 前，算出奇數和 total_odd = 25！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("total_odd") == 25:
            return (True, "while 安全 continue 奇數和 (25) 正確！")
        return (False, "請確認 total_odd == 25！")

    def _chk_643_chal(g):
        c = _find_by_tag_or_fallback("雙指標計數統計", lambda c: {"tot064", "last_add"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.Continue) and _has_node(c["tree"], ast.Break)):
            return (False, "請逢 4 倍數 continue、tot064 > 100 時 break，算出 113 與 17！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("tot064") == 113 and ns.get("last_add") == 17:
            return (True, "雙指標篩選跳步與上限終止 (113, 17) 正確！")
        return (False, "請確認 tot064 == 113 且 last_add == 17！")

    def _chk_644_chal(g):
        c = _find_by_tag_or_fallback("區間質數計數器", lambda c: "prm_cnt" in c["top_names"] and _loop_depth(c["tree"]) >= 2)
        if c is None or not (
            _loop_depth(c["tree"]) >= 2
            and _has_node(c["tree"], ast.Break)
            and _has_mod_in_loop(c["tree"])
            and _has_accum_in_loop(c["tree"], "prm_cnt")
        ):
            return (False, "請使用巢狀迴圈搭配取餘整除檢查與 break 統計 10 到 50 之間的質數個數 prm_cnt！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("prm_cnt") == 11:
            return (True, "區間質數計數器 (11 個質數) 正確！")
        return (False, "請確認 prm_cnt == 11！")

    def _chk_645_chal(g):
        c = _find_by_tag_or_fallback("字串字母過濾器", lambda c: {"msg064", "ltr_only"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.Continue):
            return (False, "請使用 continue 跳過數字字元，將英文字母串接至 ltr_only！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"msg064": "A1B2C3D4E5"})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"msg064": "X9Y0Z"})
        if ok1 and ns1.get("ltr_only") == "ABCDE" and ok2 and ns2.get("ltr_only") == "XYZ":
            return (True, "字串數字過濾器雙測資通過！")
        return (False, "請確認 'A1B2C3D4E5' 得 'ABCDE'、'X9Y0Z' 得 'XYZ'！")

    def _chk_646_chal(g):
        c = _find_by_tag_or_fallback("while ... else 模擬", lambda c: "cnt064" in c["top_names"] and _has_orelse(c["tree"], ast.While))
        if c is None or not _has_orelse(c["tree"], ast.While):
            return (False, "請使用 while...else 倒數 cnt064，正常停機進入 else 印出火箭發射！")
        ok, out, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("cnt064") == 0 and "火箭發射" in out:
            return (True, "while...else 倒數正常停機驗證正確！")
        return (False, "請確認 cnt064 == 0 且 else 區塊印出「火箭發射」！")

    def _chk_647_chal(g):
        c = _find_by_tag_or_fallback("動態追逐遊戲", lambda c: {"rabbit", "turtle", "rnds"} <= c["top_names"])
        if c is None or not (_has_while_true(c["tree"]) and _has_node(c["tree"], ast.Break)):
            return (False, "請使用 while True 與 break 模擬烏龜追兔子！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"rabbit": 10, "turtle": 0, "rnds": 0})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"rabbit": 6, "turtle": 0, "rnds": 0})
        if ok1 and ns1.get("rnds") == 5 and ns1.get("turtle") == 25 and ok2 and ns2.get("rnds") == 3 and ns2.get("turtle") == 15:
            return (True, "烏龜追兔子動態追逐雙測資通過！")
        return (False, "請確認 rabbit=10 得 (5, 25)、rabbit=6 得 (3, 15)！")

    def _chk_648_chal(g):
        c = _find_by_tag_or_fallback("三次重試安全驗證", lambda c: "is_login" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None or not _has_node(c["tree"], ast.Break):
            return (False, "請模擬密碼三次重試，正確才 break，驗證第 3 次成功登入！")
        ok, out, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("is_login") is True and "登入成功" in out and ns.get("try_count") == 3:
            return (True, "密碼三次重試安全驗證正確！")
        return (False, "請確認前兩次不中斷、第 3 次 is_login=True 且輸出「登入成功」！")

    test_cases = [
        ("6-4-1", "範例題", "執行 break 緊急煞車範例", 4, ("demo_num",), _chk_641_demo),
        ("6-4-1", "填空題", "電梯超重煞車中斷 (tot_wt > 300, break)", 4, (), _chk_641_fill),
        ("6-4-1", "練習題", "目標幸運數字搜尋 (tg064, found, stps064)", 4, ("found", "stps064"), _chk_641_prac),
        ("6-4-1", "挑戰題", "最小公倍數走訪搜尋 (lcm)", 4, ("lcm",), _chk_641_chal),

        ("6-4-2", "範例題", "執行 continue 排除特例範例", 3, ("demo_n",), _chk_642_demo),
        ("6-4-2", "填空題", "指定數值跳步換輪 (4 與 7, continue)", 3, (), _chk_642_fill),
        ("6-4-2", "練習題", "跳過 5 的倍數累加總和 (sum_fltr = 160)", 3, ("sum_fltr",), _chk_642_prac),
        ("6-4-2", "挑戰題", "while 安全 continue 奇數和 (25)", 3, ("total_odd",), _chk_642_chal),

        ("6-4-3", "範例題", "執行 break vs continue 對比範例", 3, ("demo_i",), _chk_643_demo),
        ("6-4-3", "填空題", "煞車 vs 跳步次數追蹤 (cnt_brk, cnt_cntn)", 3, (), _chk_643_fill),
        ("6-4-3", "練習題", "特殊符號過濾與終止 (fltr_txt)", 3, ("fltr_txt",), _chk_643_prac),
        ("6-4-3", "挑戰題", "雙指標篩選跳步與上限終止 (113, 17)", 3, ("tot064", "last_add"), _chk_643_chal),

        ("6-4-4", "範例題", "執行質數檢驗 break 範例", 3, ("demo_n064", "demo_prime"), _chk_644_demo),
        ("6-4-4", "填空題", "質數檢驗整除與 break (tst_val)", 3, (), _chk_644_fill),
        ("6-4-4", "練習題", "質數判定旗標 (out_prm)", 3, ("out_prm",), _chk_644_prac),
        ("6-4-4", "挑戰題", "區間質數計數器 (prm_cnt = 11)", 3, ("prm_cnt",), _chk_644_chal),

        ("6-4-5", "範例題", "執行衛語句資料清洗範例", 3, ("demo_s064", "demo_c064"), _chk_645_demo),
        ("6-4-5", "填空題", "偶數過濾衛語句 (prod_odd = 105)", 3, (), _chk_645_fill),
        ("6-4-5", "練習題", "水庫進水量雜訊清洗 (effc_wtr, vld_rdng)", 3, ("effc_wtr", "vld_rdng"), _chk_645_prac),
        ("6-4-5", "挑戰題", "字串數字過濾器 (ltr_only)", 3, ("ltr_only",), _chk_645_chal),

        ("6-4-6", "範例題", "執行 for...else 搜尋範例", 3, ("demo_x",), _chk_646_demo),
        ("6-4-6", "填空題", "for...else 質數檢驗對齊 (else:)", 3, (), _chk_646_fill),
        ("6-4-6", "練習題", "密碼違規字元搜尋 (for...else)", 3, ("status",), _chk_646_prac),
        ("6-4-6", "挑戰題", "while...else 倒數正常停機驗證", 3, ("cnt064",), _chk_646_chal),

        ("6-4-7", "範例題", "執行 while True 哨兵值範例", 3, ("demo_bll", "demo_i064"), _chk_647_demo),
        ("6-4-7", "填空題", "while True 骰子擲點退出", 3, (), _chk_647_fill),
        ("6-4-7", "練習題", "倍數逼近突破門檻 (cur_val064, stps2)", 3, ("cur_val064", "stps2"), _chk_647_prac),
        ("6-4-7", "挑戰題", "烏龜追兔子動態追逐 (rnds, turtle)", 3, ("rnds", "turtle"), _chk_647_chal),

        ("6-4-8", "範例題", "執行縮排天坑除錯範例", 3, ("demo_tg064", "demo_f064"), _chk_648_demo),
        ("6-4-8", "填空題", "修正過早中斷天坑 (found_o)", 3, ("found_o",), _chk_648_fill),
        ("6-4-8", "練習題", "等差數列首個大於 20 之項 (target_val)", 3, ("target_val",), _chk_648_prac),
        ("6-4-8", "挑戰題", "密碼三次重試安全驗證 (is_login)", 3, ("is_login",), _chk_648_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 break、continue 與 for...else 之流程跳轉藝術，控速如賽車手般精準！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，衛語句心法與 while True 自由出口駕輕就熟！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調中斷條件或跳步位置！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 6-4：迴圈流程跳轉控制（break, continue 與 for...else） —— 自動評分報告")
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
        "unit": "6-4",
        "unit_title": "迴圈流程跳轉控制（break, continue 與 for...else）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_6_4.py",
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
auto_grade_unit_6_4()

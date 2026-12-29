# ==============================================================================
# 🧪 《PythAPCS123》單元 6-1：計數迴圈與 range 函式解析 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_6_1.py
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
NOTEBOOK_FILE = "PythAPCS123_6-1_counting_loop_for_and_range.ipynb"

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


def auto_grade_unit_6_1(env=None):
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

    def _has_call_name(tree, name):
        return any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name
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

    def _has_call_in_loop(tree, name):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for n in ast.walk(loop):
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name:
                        return True
        return False

    def _is_const_num(node, value=None):
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
            if type(node.operand.value) in (int, float):
                return True if value is None else -node.operand.value == value
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return True if value is None else node.value == value
        return False

    def _const_num_val(node):
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
            if type(node.operand.value) in (int, float):
                return -node.operand.value
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        return None

    def _has_range_call(tree, arity=None, neg_step=False):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "range":
                if arity is not None and len(n.args) != arity:
                    continue
                if neg_step:
                    if len(n.args) == 3:
                        sv = _const_num_val(n.args[2])
                        if sv is not None and sv < 0:
                            return True
                    continue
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
            # 剝除頂層 assert，避免學生自寫測資 1 的 assert 擋住測資 2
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
        "校園廣播",
        "星際",
        "機器人巡邏站",
        "太空發射塔檢測",
        "數位排號機",
        "自訂乘法倍數列表",
        "頁碼範圍列印機",
        "攝氏轉華氏溫度對照表",
        "偶數巡航機",
        "三位數跳步特訓",
        "倒數計時器模擬",
        "雙倍速倒數遞減",
        "模擬等差跳步追蹤",
        "觀念題實戰模擬",
        "文字打卡機",
        "數字符號分析挑戰",
    )

    # --- 範例題 (8 題：4 + 7*3 = 25) ---
    def _chk_611_demo(g):
        return _demo_check(
            lambda e: _latest_cell(cells, lambda c: "demo_i" in c["top_names"] and _has_str_lit(c["tree"], "迴圈模式"), include_demo=True) is not None,
            "範例 6-1-1 已執行！",
            "請先執行 6-1-1 的範例儲存格（▶ 播放鍵）。",
        )
    def _chk_612_demo(g):
        return _demo_check(lambda e: e.get("demo_round") == 2, "範例 6-1-2 已執行！", "請先執行 6-1-2 的範例儲存格。")
    def _chk_613_demo(g):
        return _demo_check(lambda e: e.get("demo_n061") == 5, "範例 6-1-3 已執行！", "請先執行 6-1-3 的範例儲存格。")
    def _chk_614_demo(g):
        return _demo_check(lambda e: e.get("demo_start") == 10 and e.get("demo_end") == 13 and e.get("demo_num") == 13, "範例 6-1-4 已執行！", "請先執行 6-1-4 的範例儲存格。")
    def _chk_615_demo(g):
        return _demo_check(lambda e: e.get("demo_odd") == 9 and e.get("demo_mul") == 30, "範例 6-1-5 已執行！", "請先執行 6-1-5 的範例儲存格。")
    def _chk_616_demo(g):
        return _demo_check(lambda e: e.get("demo_count") == 0, "範例 6-1-6 已執行！", "請先執行 6-1-6 的範例儲存格。")
    def _chk_617_demo(g):
        return _demo_check(lambda e: e.get("demo_rcnt") == 4 and e.get("demo_val") == 30, "範例 6-1-7 已執行！", "請先執行 6-1-7 的範例儲存格。")
    def _chk_618_demo(g):
        return _demo_check(lambda e: e.get("demo_word") == "APCS" and e.get("demo_ch") == "S" and e.get("demo_m061") == "CODE" and e.get("demo_char") == "E", "範例 6-1-8 已執行！", "請先執行 6-1-8 的範例儲存格。")

    # --- 填空題 (8 題：4 + 7*3 = 25) ---
    def _chk_611_fill(g):
        c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "加油！堅持練習就能掌握 APCS！"))
        if c is None:
            return (False, "請在 6-1-1 填空題填入 for 與 3 並執行！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and out.count("加油！堅持練習就能掌握 APCS！") == 3:
            return (True, "迴圈結構與重複次數填寫正確！")
        return (False, "請確認連續輸出 3 次勵志口號！")

    def _chk_612_fill(g):
        c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "檢查點") and _has_str_lit(c["tree"], "通關成功"))
        if c is None:
            return (False, "請在 6-1-2 填空題補全 for i in range(4): 並執行！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if ok and len(lines) == 4 and all(f"{i}" in lines[i] for i in range(4)):
            return (True, "for 迴圈標頭宣告填寫正確！")
        return (False, "請確認使用變數 i 走訪 range(4) 並印出 0～3 號檢查點！")

    def _chk_613_fill(g):
        c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "Loading Stage"))
        if c is None:
            return (False, "請在 6-1-3 填空題填入 4 並執行！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if ok and lines == [f"Loading Stage {i}" for i in range(4)]:
            return (True, "單參數 range(4) 終止值設定正確！")
        return (False, "請確認輸出 Loading Stage 0～3 共 4 行！")

    def _chk_614_fill(g):
        c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "的平方是"))
        if c is None:
            return (False, "請在 6-1-4 填空題填入起點 1 與終點 6！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and all(str(i * i) in out for i in range(1, 6)) and len([ln for ln in out.splitlines() if ln.strip()]) == 5:
            return (True, "雙參數 range(1, 6) 平方計算正確！")
        return (False, "請確認印出 1～5 的平方值（1, 4, 9, 16, 25）！")

    def _chk_615_fill(g):
        c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_range_call(c["tree"], arity=3) and "step_val" in c["top_names"])
        if c is None:
            c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_range_call(c["tree"], arity=3) and "10" in c["clean"] and "51" in c["clean"])
        if c is None:
            return (False, "請在 6-1-5 填空題填入起點 10 與步進值 10！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and out.strip().split() == ["10", "20", "30", "40", "50"]:
            return (True, "三參數正步進 range(10, 51, 10) 填寫正確！")
        return (False, "請確認輸出 10 20 30 40 50！")

    def _chk_616_fill(g):
        c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_range_call(c["tree"], arity=3, neg_step=True) and "num" in c["top_names"])
        if c is None:
            c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and _has_range_call(c["tree"], arity=3, neg_step=True) and not _has_str_lit(c["tree"], "Countdown"))
        if c is None:
            return (False, "請在 6-1-6 填空題填入終止值 5 與負步進 -1！")
        ok, out, _ = _run_sandbox(c["tree"])
        if ok and out.strip().split() == ["10", "9", "8", "7", "6"]:
            return (True, "負步進倒數 range(10, 5, -1) 填寫正確！")
        return (False, "請確認輸出 10 9 8 7 6！")

    def _chk_617_fill(g):
        c = _latest_cell(cells, lambda c: {"expc_out", "actl_out"} <= c["top_names"])
        if c is None:
            return (False, "請在 6-1-7 填空題填入 i = 2 時的計算結果 5！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("expc_out") == 5:
            return (True, "手繪追蹤結果 expc_out = 5 正確！")
        return (False, "請確認 expc_out = 5！")

    def _chk_618_fill(g):
        c = _latest_cell(cells, lambda c: _has_node(c["tree"], ast.For) and "greeting" in c["top_names"])
        if c is None:
            return (False, "請在 6-1-8 填空題填入 for 與 greeting！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if ok and len(lines) == 5 and all(ch in lines[idx] for idx, ch in enumerate("HELLO")):
            return (True, "字串逐字走訪 for c in greeting 正確！")
        return (False, "請確認依序印出 H, E, L, L, O 五個字元！")

    # --- 練習題 (8 題：4 + 7*3 = 25) ---
    def _chk_611_prac(g):
        c = _find_by_tag_or_fallback("校園廣播", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "[校園廣播]"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用 for 迴圈輸出 times 次校園廣播！")
        for val in (2, 4):
            ok, out, _ = _run_with_overrides(c["tree"], {"times": val})
            if not ok or out.count("[校園廣播] 請全體同學依序回到教室！") != val:
                return (False, f"當 times={val} 時應輸出 {val} 次校園廣播！")
        return (True, "校園廣播連續播報雙測資通過！")

    def _chk_612_prac(g):
        c = _find_by_tag_or_fallback("機器人巡邏站", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "巡邏進度"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用 for 迴圈走訪 range(ptrl_trns) 並輸出完成宣告！")
        for val in (2, 3):
            ok, out, _ = _run_with_overrides(c["tree"], {"ptrl_trns": val})
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            exp = [f"巡邏進度：步數 {i}" for i in range(val)] + ["巡邏任務完成！"]
            if not ok or lines != exp:
                return (False, f"當 ptrl_trns={val} 時輸出格式或輪數不符！")
        return (True, "機器人巡邏站雙測資通過！")

    def _chk_613_prac(g):
        c = _find_by_tag_or_fallback("數位排號機", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "櫃檯辦理"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用 for 迴圈搭配 i + 1 印出號碼牌！")
        for val in (3, 2):
            ok, out, _ = _run_with_overrides(c["tree"], {"wait_count": val})
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            exp = [f"請 {i} 號至 1 號櫃檯辦理" for i in range(1, val + 1)]
            if not ok or lines != exp:
                return (False, f"當 wait_count={val} 時輸出不符！")
        return (True, "門診排號機雙測資通過！")

    def _chk_614_prac(g):
        c = _find_by_tag_or_fallback("頁碼範圍列印機", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "Printing page"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用雙參數 range(start_page, end_page + 1) 列印頁碼！")
        for sp, ep in ((7, 9), (14, 15)):
            ok, out, _ = _run_with_overrides(c["tree"], {"start_page": sp, "end_page": ep})
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            exp = [f"Printing page {p}..." for p in range(sp, ep + 1)]
            if not ok or lines != exp:
                return (False, f"當區間 [{sp}, {ep}] 時頁碼輸出不符！")
        return (True, "頁碼範圍列印機雙測資通過！")

    def _chk_615_prac(g):
        c = _find_by_tag_or_fallback("偶數巡航機", lambda c: _has_node(c["tree"], ast.For) and "limit" in c["top_names"] and _has_range_call(c["tree"], arity=3))
        if c is None or not _has_range_call(c["tree"], arity=3):
            return (False, "請使用三參數 range(2, limit + 1, 2) 印出所有正偶數！")
        for val, exp in ((8, ["2", "4", "6", "8"]), (10, ["2", "4", "6", "8", "10"])):
            ok, out, _ = _run_with_overrides(c["tree"], {"limit": val})
            if not ok or out.strip().split() != exp:
                return (False, f"當 limit={val} 時正偶數輸出不符！")
        return (True, "偶數巡航機雙測資通過！")

    def _chk_616_prac(g):
        c = _find_by_tag_or_fallback("倒數計時器模擬", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "Countdown:"))
        if c is None or not _has_range_call(c["tree"], arity=3, neg_step=True):
            return (False, "請使用負步進 range(strt_cntd, 0, -1) 倒數並印出 Time is up!！")
        for val in (3, 2):
            ok, out, _ = _run_with_overrides(c["tree"], {"strt_cntd": val})
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            exp = [f"Countdown: {i}!" for i in range(val, 0, -1)] + ["Time is up!"]
            if not ok or lines != exp:
                return (False, f"當 strt_cntd={val} 時倒數輸出不符！")
        return (True, "倒數計時器雙測資通過！")

    def _chk_617_prac(g):
        c = _find_by_tag_or_fallback("模擬等差跳步追蹤", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "Step"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請依 steps 走訪計算 status = i * 3 + 2 並輸出 Step i: status！")
        for val in (3, 2):
            ok, out, _ = _run_with_overrides(c["tree"], {"steps": val})
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            exp = [f"Step {i}: {i * 3 + 2}" for i in range(val)]
            if not ok or lines != exp:
                return (False, f"當 steps={val} 時追蹤輸出不符！")
        return (True, "等差跳步追蹤雙測資通過！")

    def _chk_618_prac(g):
        c = _find_by_tag_or_fallback("文字打卡機", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "[CHAR]"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用 for ch in text 逐字輸出 [CHAR] ch！")
        for s in ("GO", "CAT"):
            ok, out, _ = _run_with_overrides(c["tree"], {"text": s})
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            exp = [f"[CHAR] {ch}" for ch in s]
            if not ok or lines != exp:
                return (False, f"當 text={s!r} 時逐字輸出不符！")
        return (True, "文字打卡機雙測資通過！")

    # --- 挑戰題 (8 題：4 + 7*3 = 25) ---
    def _chk_611_chal(g):
        c = _find_by_tag_or_fallback("星際", lambda c: _has_node(c["tree"], ast.For) and "repeat_count" in c["top_names"])
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請設定 repeat_count = 6 並以 for 迴圈印出 6 次星際探測訊號！")
        ok, out, ns = _run_sandbox(c["tree"])
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if ok and ns.get("repeat_count") == 6 and len(lines) == 6 and all("星際" in ln for ln in lines):
            return (True, "星際探測訊號 6 次重複輸出正確！")
        return (False, "請確認 repeat_count = 6 且輸出 6 行含「星際」之訊號！")

    def _chk_612_chal(g):
        c = _find_by_tag_or_fallback("太空發射塔檢測", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "System Check Stage"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請設定 check_count = 5 並走訪印出 0～4 階段與 Ready to Launch！")
        ok, out, ns = _run_sandbox(c["tree"])
        if ok and ns.get("check_count") == 5 and all(f"{i}" in out for i in range(5)) and "Ready to Launch" in out:
            return (True, "太空發射塔檢測輸出正確！")
        return (False, "請確認 check_count = 5 且包含 0～4 階段與 Ready to Launch！")

    def _chk_613_chal(g):
        c = _find_by_tag_or_fallback("自訂乘法倍數列表", lambda c: _has_node(c["tree"], ast.For) and {"base", "count"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請設定 base = 7, count = 5 並使用 range(count) 印出 7 的前 5 個倍數！")
        ok, out, ns = _run_sandbox(c["tree"])
        if ok and ns.get("base") == 7 and ns.get("count") == 5 and all(str(7 * k) in out for k in range(1, 6)):
            return (True, "7 的前 5 個倍數輸出正確！")
        return (False, "請確認包含 7, 14, 21, 28, 35！")

    def _chk_614_chal(g):
        c = _find_by_tag_or_fallback("攝氏轉華氏溫度對照表", lambda c: _has_node(c["tree"], ast.For) and {"c_start", "c_end"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請設定 c_start = 20, c_end = 25 並輸出攝氏轉華氏對照表！")
        ok1, out1, _ = _run_with_overrides(c["tree"], {"c_start": 20, "c_end": 25})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"c_start": 0, "c_end": 5})
        s1 = {"68", "69", "71", "73", "75", "77"}
        s2 = {"32", "33", "35", "37", "39", "41"}
        nums1 = set(re.findall(r"\d+", out1))
        nums2 = set(re.findall(r"\d+", out2))
        if ok1 and s1 <= nums1 and nums1.isdisjoint(s2) and ok2 and s2 <= nums2 and nums2.isdisjoint(s1):
            return (True, "攝氏轉華氏溫度對照表雙測資計算正確！")
        return (False, "請依 c_start、c_end 動態計算攝氏轉華氏並僅輸出該區間結果！")

    def _chk_615_chal(g):
        c = _find_by_tag_or_fallback("三位數跳步特訓", lambda c: _has_node(c["tree"], ast.For) and _has_range_call(c["tree"], arity=3) and "100" in c["clean"] and "180" in c["clean"])
        if c is None or not (_has_range_call(c["tree"], arity=3) and _has_call_in_loop(c["tree"], "print")):
            return (False, "請使用三參數 range(100, 180, 15) 並在迴圈內印出數值及 % 10 餘數！")
        has_valid_mod = False
        for loop in ast.walk(c["tree"]):
            if isinstance(loop, ast.For) and isinstance(loop.target, ast.Name):
                mods = [
                    n for n in ast.walk(loop)
                    if isinstance(n, ast.BinOp)
                    and isinstance(n.op, ast.Mod)
                    and isinstance(n.right, ast.Constant)
                    and n.right.value == 10
                    and type(n.right.value) is int
                ]
                if mods and all(isinstance(m.left, ast.Name) and m.left.id == loop.target.id for m in mods):
                    has_valid_mod = True
                    break
        if not has_valid_mod:
            return (False, "請在 for 迴圈內以迴圈變數對 10 取餘數（例如 num % 10），不可寫常數 0 % 10！")
        ok, out, _ = _run_with_overrides(c["tree"], {})
        if ok and all(str(v) in out for v in range(100, 180, 15)):
            return (True, "三位數跳步與餘數輸出正確！")
        return (False, "請確認印出 100, 115, 130, 145, 160, 175 及其餘數！")

    def _chk_616_chal(g):
        c = _find_by_tag_or_fallback("雙倍速倒數遞減", lambda c: _has_node(c["tree"], ast.For) and _has_range_call(c["tree"], arity=3, neg_step=True) and _has_str_lit(c["tree"], "Complete"))
        if c is None or not (_has_range_call(c["tree"], arity=3, neg_step=True) and _has_call_in_loop(c["tree"], "print")):
            return (False, "請使用負步進 -4 在迴圈內由 20 倒數遞減至正整數並輸出 Complete!！")
        if "start_val" in c["top_names"]:
            ok1, out1, _ = _run_with_overrides(c["tree"], {"start_val": 20})
            ok2, out2, _ = _run_with_overrides(c["tree"], {"start_val": 12})
            if (
                ok1 and all(str(v) in out1 for v in (20, 16, 12, 8, 4)) and "Complete" in out1
                and ok2 and all(str(v) in out2 for v in (12, 8, 4)) and "16" not in out2 and "Complete" in out2
            ):
                return (True, "雙倍速倒數遞減雙測資輸出正確！")
            return (False, "請確認 start_val=20 輸出 20 16 12 8 4、start_val=12 輸出 12 8 4 與 Complete!！")
        ok, out, _ = _run_with_overrides(c["tree"], {})
        if ok and all(str(v) in out for v in (20, 16, 12, 8, 4)) and "Complete" in out:
            return (True, "雙倍速倒數遞減輸出正確！")
        return (False, "請確認輸出 20 16 12 8 4 與 Complete!！")

    def _chk_617_chal(g):
        c = _find_by_tag_or_fallback("觀念題實戰模擬", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "poly_num"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請走訪 range(1, 5) 計算 poly_num = k * k - k 並輸出每一步結果！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if ok and len(lines) == 4 and all(f"={k * k - k}" in lines[k - 1].replace(" ", "") for k in range(1, 5)):
            return (True, "二次多項式追蹤輸出正確！")
        return (False, "請確認輸出 k=1..4 對應 poly_num=0, 2, 6, 12！")

    def _chk_618_chal(g):
        c = _find_by_tag_or_fallback("數字符號分析挑戰", lambda c: _has_node(c["tree"], ast.For) and "digits" in c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_call_name(c["tree"], "int")):
            return (False, "請走訪 digits = '2026'，以 int(ch) 轉整數並印出兩倍數值！")
        ok, out, _ = _run_sandbox(c["tree"])
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if ok and len(lines) == 4 and all(str(int(ch) * 2) in lines[idx] for idx, ch in enumerate("2026")):
            return (True, "數字字串分析兩倍輸出正確！")
        return (False, "請確認印出 2→4, 0→0, 2→4, 6→12！")

    test_cases = [
        ("6-1-1", "範例題", "執行迴圈自動化範例", 4, ("demo_i",), _chk_611_demo),
        ("6-1-1", "填空題", "重複輸出勵志口號 (for _ in range(3))", 4, (), _chk_611_fill),
        ("6-1-1", "練習題", "校園廣播連續播報 (times 次廣播)", 4, ("times",), _chk_611_prac),
        ("6-1-1", "挑戰題", "星際探測訊號 (repeat_count = 6)", 4, ("repeat_count",), _chk_611_chal),

        ("6-1-2", "範例題", "執行迴圈變數逐輪變化範例", 3, ("demo_round",), _chk_612_demo),
        ("6-1-2", "填空題", "for 迴圈解剖宣告 (for i in range(4):)", 3, (), _chk_612_fill),
        ("6-1-2", "練習題", "機器人巡邏站 (ptrl_trns 與完成宣告)", 3, ("ptrl_trns",), _chk_612_prac),
        ("6-1-2", "挑戰題", "太空發射塔檢測 (check_count = 5)", 3, ("check_count",), _chk_612_chal),

        ("6-1-3", "範例題", "執行單參數 range(n) 範例", 3, ("demo_n061",), _chk_613_demo),
        ("6-1-3", "填空題", "單參數 range 載入關卡 (range(4))", 3, (), _chk_613_fill),
        ("6-1-3", "練習題", "門診排號機 (wait_count 號碼牌計算)", 3, ("wait_count",), _chk_613_prac),
        ("6-1-3", "挑戰題", "自訂乘法倍數列表 (base = 7, count = 5)", 3, ("base", "count"), _chk_613_chal),

        ("6-1-4", "範例題", "執行雙參數 range(start, stop) 範例", 3, ("demo_start", "demo_end", "demo_num"), _chk_614_demo),
        ("6-1-4", "填空題", "雙參數 range 起訖平方計算 (range(1, 6))", 3, (), _chk_614_fill),
        ("6-1-4", "練習題", "頁碼範圍列印機 (start_page, end_page)", 3, ("start_page", "end_page"), _chk_614_prac),
        ("6-1-4", "挑戰題", "攝氏轉華氏溫度對照表 (20~25)", 3, ("c_start", "c_end"), _chk_614_chal),

        ("6-1-5", "範例題", "執行三參數正步進範例", 3, ("demo_odd", "demo_mul"), _chk_615_demo),
        ("6-1-5", "填空題", "三參數正步進 (range(10, 51, 10))", 3, (), _chk_615_fill),
        ("6-1-5", "練習題", "偶數巡航機 (limit 正偶數走訪)", 3, ("limit",), _chk_615_prac),
        ("6-1-5", "挑戰題", "跳步餘數特訓 (100 起跨步 15 至 < 180)", 3, (), _chk_615_chal),

        ("6-1-6", "範例題", "執行負步進倒數計時範例", 3, ("demo_count",), _chk_616_demo),
        ("6-1-6", "填空題", "負步進倒數邊界 (range(10, 5, -1))", 3, (), _chk_616_fill),
        ("6-1-6", "練習題", "倒數計時器 (strt_cntd 倒數至 1)", 3, ("strt_cntd",), _chk_616_prac),
        ("6-1-6", "挑戰題", "雙倍速倒數遞減 (20 步進 -4)", 3, ("start_val",), _chk_616_chal),

        ("6-1-7", "範例題", "執行迴圈追蹤表範例", 3, ("demo_rcnt", "demo_val"), _chk_617_demo),
        ("6-1-7", "填空題", "迴圈追蹤手算結果 (expc_out = 5)", 3, ("expc_out",), _chk_617_fill),
        ("6-1-7", "練習題", "等差跳步追蹤演算法 (steps)", 3, ("steps",), _chk_617_prac),
        ("6-1-7", "挑戰題", "二元二次運算追蹤模擬 (poly_num)", 3, (), _chk_617_chal),

        ("6-1-8", "範例題", "執行字串逐一走訪範例", 3, ("demo_word", "demo_ch", "demo_m061", "demo_char"), _chk_618_demo),
        ("6-1-8", "填空題", "字串走訪關鍵字與變數 (for c in greeting:)", 3, (), _chk_618_fill),
        ("6-1-8", "練習題", "文字打卡機逐字走訪 (for ch in text)", 3, ("text",), _chk_618_prac),
        ("6-1-8", "挑戰題", "數字字串分析兩倍數值 (digits = '2026')", 3, ("digits",), _chk_618_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 for 計數迴圈與 range 函式之三維參數控制，迴圈追蹤手感如行雲流水！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，正負步進與字串序列走訪思維清晰敏銳！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調邊界與格式！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 6-1：計數迴圈與 range 函式解析 —— 自動評分報告")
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
        "unit": "6-1",
        "unit_title": "計數迴圈與 range 函式解析",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_6_1.py",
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
auto_grade_unit_6_1()

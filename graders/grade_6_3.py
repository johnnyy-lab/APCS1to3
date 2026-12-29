# ==============================================================================
# 🧪 《PythAPCS123》單元 6-3：條件迴圈 while 的運作機制與經典數值演算法 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_6_3.py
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
NOTEBOOK_FILE = "PythAPCS123_6-3_conditional_loop_while.ipynb"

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


def auto_grade_unit_6_3(env=None):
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

    def _has_reverse_in_while(tree):
        for loop in ast.walk(tree):
            if isinstance(loop, ast.While):
                has_mod = any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) for n in ast.walk(loop))
                has_fd = any(
                    (isinstance(n, ast.BinOp) and isinstance(n.op, ast.FloorDiv))
                    or (isinstance(n, ast.AugAssign) and isinstance(n.op, ast.FloorDiv))
                    for n in ast.walk(loop)
                )
                if has_mod and has_fd:
                    return True
                for n in ast.walk(loop):
                    if isinstance(n, ast.Slice) and n.step is not None:
                        s = n.step
                        if (isinstance(s, ast.Constant) and s.value == -1) or (
                            isinstance(s, ast.UnaryOp)
                            and isinstance(s.op, ast.USub)
                            and isinstance(s.operand, ast.Constant)
                            and s.operand.value == 1
                        ):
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
        "魔王體力值",
        "模擬存錢達標挑戰",
        "從 1 加到 lmt_n",
        "負步進遞減 while 迴圈",
        "選型判斷實戰",
        "第一次超過",
        "包含幾個「數字 7」",
        "奇數位之和",
        "求出其反轉數 rev_val",
        "196 演算法雛形",
        "最高峰值（max_value）",
        "十進位轉二進位數值構造",
        "進行最簡約分",
        "三數的最大公因數",
        "安全計數器",
        "防無窮迴圈的雙重條件審查",
    )

    # --- 範例題 (8 題：4 + 7*3 = 25) ---
    def _chk_631_demo(g):
        return _demo_check(lambda e: e.get("demo_hngr") == 0, "範例 6-3-1 已執行！", "請先執行 6-3-1 的範例儲存格。")
    def _chk_632_demo(g):
        return _demo_check(lambda e: e.get("demo_c063") == 6, "範例 6-3-2 已執行！", "請先執行 6-3-2 的範例儲存格。")
    def _chk_633_demo(g):
        return _demo_check(lambda e: e.get("demo_i") == 5, "範例 6-3-3 已執行！", "請先執行 6-3-3 的範例儲存格。")
    def _chk_634_demo(g):
        return _demo_check(lambda e: e.get("demo_n063") == 38495 and e.get("demo_sum1") == 29 and e.get("demo_stp") == 6, "範例 6-3-4 已執行！", "請先執行 6-3-4 的範例儲存格。")
    def _chk_635_demo(g):
        return _demo_check(lambda e: e.get("demo_org") == 12345 and e.get("demo_r063") == 54321, "範例 6-3-5 已執行！", "請先執行 6-3-5 的範例儲存格。")
    def _chk_636_demo(g):
        return _demo_check(lambda e: e.get("demo_n0633") == 1 and e.get("demo_s063") == 10, "範例 6-3-6 已執行！", "請先執行 6-3-6 的範例儲存格。")
    def _chk_637_demo(g):
        return _demo_check(lambda e: e.get("demo_gcd") == 6 and e.get("demo_lcm") == 144, "範例 6-3-7 已執行！", "請先執行 6-3-7 的範例儲存格。")
    def _chk_638_demo(g):
        return _demo_check(lambda e: e.get("demo_v063") == 1 and e.get("demo_guard") == 11 and e.get("demo_mstps") == 10, "範例 6-3-8 已執行！", "請先執行 6-3-8 的範例儲存格。")

    # --- 填空題 (8 題：4 + 7*3 = 25) ---
    def _chk_631_fill(g):
        c = _latest_cell(cells, lambda c: "battery" in c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-3-1 填空題填入 while 關鍵字！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("battery") == 11:
            return (True, "while 放電條件判斷正確！")
        return (False, "請確認使用 while battery >= 12:！")

    def _chk_632_fill(g):
        c = _latest_cell(cells, lambda c: "num063" in c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-3-2 填空題補齊 num063 初值、條件與步進！")
        ok, out, ns = _run_sandbox(c["tree"])
        if ok and ns.get("num063") == 18 and all(str(v) in out for v in (3, 6, 9, 12, 15)):
            return (True, "while 三大黃金要件填空正確！")
        return (False, "請確認依序輸出 3, 6, 9, 12, 15！")

    def _chk_633_fill(g):
        c = _latest_cell(cells, lambda c: "num0633" in c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-3-3 填空題補齊 num0633 初值、條件與步進！")
        ok, out, ns = _run_sandbox(c["tree"])
        if ok and ns.get("num0633") == 50 and all(str(v) in out for v in (10, 20, 30, 40)):
            return (True, "for 改寫 while 等價結構填空正確！")
        return (False, "請確認依序輸出 10, 20, 30, 40！")

    def _chk_634_fill(g):
        c = _latest_cell(cells, lambda c: {"target_num", "evndigsum"} <= c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-3-4 填空題填入 % 10 與 // 10！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("evndigsum") == 2:
            return (True, "數位剝皮術填空正確！")
        return (False, "請確認算出 evndigsum = 2！")

    def _chk_635_fill(g):
        c = _latest_cell(cells, lambda c: {"check_val", "rev", "plnd"} <= c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-3-5 填空題填入 10、10 與備份變數 bckp！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("rev") == 12321 and ns.get("plnd") is True:
            return (True, "純數值反轉與回文判定填空正確！")
        return (False, "請確認 rev == 12321 且 plnd is True！")

    def _chk_636_fill(g):
        c = _latest_cell(cells, lambda c: {"num4", "ones_count"} <= c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-3-6 填空題填入 % 2 與 // 2！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("ones_count") == 3:
            return (True, "二進位位元 1 計數填空正確！")
        return (False, "請確認算出 ones_count = 3！")

    def _chk_637_fill(g):
        c = _latest_cell(cells, lambda c: {"gcd_ans", "lcm_ans"} <= c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-3-7 填空題補齊輾轉相除法與最小公倍數公式！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("gcd_ans") == 21 and ns.get("lcm_ans") == 23562:
            return (True, "輾轉相除法與 LCM 公式填空正確！")
        return (False, "請確認算出 gcd_ans = 21 與 lcm_ans = 23562！")

    def _chk_638_fill(g):
        c = _latest_cell(cells, lambda c: "countdown" in c["top_names"] and _has_node(c["tree"], ast.While))
        if c is None:
            return (False, "請在 6-3-8 填空題填入 -= 修正無窮迴圈！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("countdown") == 0:
            return (True, "修正無窮迴圈扣除運算 -= 正確！")
        return (False, "請確認 countdown -= 1 能安全停機於 0！")

    # --- 練習題 (8 題：4 + 7*3 = 25) ---
    def _chk_631_prac(g):
        c = _find_by_tag_or_fallback("魔王體力值", lambda c: _has_node(c["tree"], ast.While) and {"boss_hp", "attc_cnt"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請使用 while boss_hp > 0 扣除血量並統計 attc_cnt！")
        for hp, exp in ((40, 3), (60, 4)):
            ok, _, ns = _run_with_overrides(c["tree"], {"boss_hp": hp, "attc_cnt": 0})
            if not ok or ns.get("attc_cnt") != exp:
                return (False, f"當 boss_hp={hp} 時 attc_cnt 應為 {exp}！")
        return (True, "魔王血量扣除與攻擊計數雙測資通過！")

    def _chk_632_prac(g):
        c = _find_by_tag_or_fallback("從 1 加到 lmt_n", lambda c: _has_node(c["tree"], ast.While) and {"lmt_n", "sum_val063"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請使用 while 迴圈計算從 1 加到 lmt_n 的 sum_val063！")
        for n, exp in ((5, 15), (10, 55)):
            ok, _, ns = _run_with_overrides(c["tree"], {"lmt_n": n})
            if not ok or ns.get("sum_val063") != exp:
                return (False, f"當 lmt_n={n} 時 sum_val063 應為 {exp}！")
        return (True, "while 累加 1 到 lmt_n 雙測資通過！")

    def _chk_633_prac(g):
        c = _find_by_tag_or_fallback("選型判斷實戰", lambda c: _has_node(c["tree"], ast.While) and {"money", "day"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請使用 while 迴圈計算資金最長可支撐幾天 max_days！")
        for m, exp in ((1000, 7), (300, 3)):
            ok, _, ns = _run_with_overrides(c["tree"], {"money": m, "day": 1})
            if not ok or ns.get("max_days") != exp:
                return (False, f"當 money={m} 時 max_days 應為 {exp}！")
        return (True, "生活費支撐天數雙測資通過！")

    def _chk_634_prac(g):
        c = _find_by_tag_or_fallback("包含幾個「數字 7」", lambda c: _has_node(c["tree"], ast.While) and {"tg_num", "cnt_svn"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請以數位剝皮術統計 tg_num 中數字 7 的個數 cnt_svn！")
        for num, exp in ((707172, 3), (12345, 0)):
            ok, _, ns = _run_with_overrides(c["tree"], {"tg_num": num})
            if not ok or ns.get("cnt_svn") != exp:
                return (False, f"當 tg_num={num} 時 cnt_svn 應為 {exp}！")
        return (True, "特定數字 7 計數雙測資通過！")

    def _chk_635_prac(g):
        c = _find_by_tag_or_fallback("求出其反轉數 rev_val", lambda c: _has_node(c["tree"], ast.While) and {"cndd063", "rev_val", "is_pal"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請以 while 計算反轉數 rev_val 並判定回文 is_pal！")
        for num, er, ep in ((1331, 1331, True), (1234, 4321, False)):
            ok, _, ns = _run_with_overrides(c["tree"], {"cndd063": num})
            if not ok or ns.get("rev_val") != er or ns.get("is_pal") is not ep:
                return (False, f"當 cndd063={num} 時應得 rev_val={er}, is_pal={ep}！")
        return (True, "數值反轉與回文判定雙測資通過！")

    def _chk_636_prac(g):
        c = _find_by_tag_or_fallback("最高峰值（max_value）", lambda c: _has_node(c["tree"], ast.While) and {"cur_num", "max_val063"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請模擬考拉茲軌跡找出最高峰值 max_val063！")
        for n, exp in ((7, 52), (10, 16)):
            ok, _, ns = _run_with_overrides(c["tree"], {"cur_num": n})
            if not ok or ns.get("max_val063") != exp:
                return (False, f"當 cur_num={n} 時 max_val063 應為 {exp}！")
        return (True, "考拉茲猜想最高峰值雙測資通過！")

    def _chk_637_prac(g):
        c = _find_by_tag_or_fallback("進行最簡約分", lambda c: _has_node(c["tree"], ast.While) and {"num5", "den", "simple_num", "simple_den"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請使用輾轉相除法求出最簡分子 simple_num 與最簡分母 simple_den！")
        for a, b, ea, eb in ((36, 24, 3, 2), (15, 28, 15, 28)):
            ok, _, ns = _run_with_overrides(c["tree"], {"num5": a, "den": b})
            if not ok or ns.get("simple_num") != ea or ns.get("simple_den") != eb:
                return (False, f"當 {a}/{b} 時應化簡為 {ea}/{eb}！")
        return (True, "分數最簡約分雙測資通過！")

    def _chk_638_prac(g):
        c = _find_by_tag_or_fallback("安全計數器", lambda c: _has_node(c["tree"], ast.While) and {"cur_val", "stps", "trmn_grd"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請加上安全計數器 stps，達 20 步設 trmn_grd=True 並中斷！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"cur_val": 1, "stps": 0, "trmn_grd": False})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"cur_val": 0, "stps": 0, "trmn_grd": False})
        if ok1 and ns1.get("stps") == 20 and ns1.get("trmn_grd") is True and ok2 and ns2.get("stps") == 0 and ns2.get("trmn_grd") is False:
            return (True, "安全閥門計數器雙測資通過！")
        return (False, "請確認 cur_val=1 時 stps=20 且 trmn_grd=True，cur_val=0 時 stps=0！")

    # --- 挑戰題 (8 題：4 + 7*3 = 25) ---
    def _chk_631_chal(g):
        c = _find_by_tag_or_fallback("模擬存錢達標挑戰", lambda c: _has_node(c["tree"], ast.While) and {"tg", "balance", "days"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請使用 while 計算存款達標天數 days！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"tg": 100, "balance": 55, "daily_save": 15})
        if ok1 and ns1.get("days") == 6 and ok2 and ns2.get("days") == 3:
            return (True, "儲蓄達標天數雙測資計算正確！")
        return (False, "請確認使用 while 迴圈計算達標天數（tg=100, balance=20 → 6 天；balance=55 → 3 天）！")

    def _chk_632_chal(g):
        c = _find_by_tag_or_fallback("負步進遞減 while 迴圈", lambda c: _has_node(c["tree"], ast.While) and {"rckt_fl", "burns"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請以 while 計算火箭點火次數 burns 與剩餘燃料 rckt_fl！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"rckt_fl": 65})
        if ok1 and ns1.get("burns") == 6 and ns1.get("rckt_fl") == 10 and ok2 and ns2.get("burns") == 3 and ns2.get("rckt_fl") == 20:
            return (True, "火箭點火次數與剩餘燃料雙測資計算正確！")
        return (False, "請確認 rckt_fl=100 → burns=6, rckt_fl=10；rckt_fl=65 → burns=3, rckt_fl=20！")

    def _chk_633_chal(g):
        c = _find_by_tag_or_fallback("第一次超過", lambda c: _has_node(c["tree"], ast.While) and {"lmt", "tot063", "last_num"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請以 while 算出連續累加首次超過 500 的 last_num 與 tot063！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"lmt": 10})
        if ok1 and ns1.get("last_num") == 32 and ns1.get("tot063") == 528 and ok2 and ns2.get("last_num") == 5 and ns2.get("tot063") == 15:
            return (True, "首次超越門檻雙測資計算正確！")
        return (False, "請確認 lmt=500 → (32, 528)；lmt=10 → (5, 15)！")

    def _chk_634_chal(g):
        c = _find_by_tag_or_fallback("奇數位之和", lambda c: _has_node(c["tree"], ast.While) and {"odd_sum", "even_sum"} <= c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.While) and _has_call_name(c["tree"], "abs")):
            return (False, "請以數位剝皮計算奇偶數位和並用 abs() 求絕對差值！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"tg_num063": 2831})
        if (
            ok1 and abs(ns1.get("even_sum", -999) - ns1.get("odd_sum", 999)) == 2
            and ok2 and abs(ns2.get("even_sum", -999) - ns2.get("odd_sum", 999)) == 6
        ):
            return (True, "奇偶數位和絕對差值雙測資通過！")
        return (False, "請確認 84927 差值為 2、2831 差值為 6！")

    def _chk_635_chal(g):
        c = _find_by_tag_or_fallback("196 演算法雛形", lambda c: _has_node(c["tree"], ast.While) and "rounds" in c["top_names"])
        if c is None or "start_n" not in c["top_names"]:
            return (False, "請宣告 start_n = 78 並以 while 迴圈實作反轉相加直到產生回文數！")

        def _has_active_while_with_rev_and_rounds(tree):
            for loop in ast.walk(tree):
                if not isinstance(loop, ast.While):
                    continue
                if isinstance(loop.test, ast.Constant) and not loop.test.value:
                    continue
                body_nodes = [n for st in loop.body for n in ast.walk(st)]
                has_rounds = any(
                    (isinstance(n, ast.AugAssign) and isinstance(n.op, ast.Add) and isinstance(n.target, ast.Name) and n.target.id == "rounds")
                    or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "rounds" for t in n.targets)
                        and isinstance(n.value, ast.BinOp) and isinstance(n.value.op, ast.Add)
                        and any(isinstance(x, ast.Name) and x.id == "rounds" for x in ast.walk(n.value)))
                    for n in body_nodes
                )
                has_mod = any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) for n in body_nodes)
                has_fd = any(
                    (isinstance(n, ast.BinOp) and isinstance(n.op, ast.FloorDiv))
                    or (isinstance(n, ast.AugAssign) and isinstance(n.op, ast.FloorDiv))
                    for n in body_nodes
                )
                has_slice = any(
                    isinstance(n, ast.Slice) and n.step is not None and (
                        (isinstance(n.step, ast.Constant) and n.step.value == -1)
                        or (isinstance(n.step, ast.UnaryOp) and isinstance(n.step.op, ast.USub)
                            and isinstance(n.step.operand, ast.Constant) and n.step.operand.value == 1)
                    )
                    for n in body_nodes
                )
                if has_rounds and (has_slice or (has_mod and has_fd)):
                    return True
            return False

        if not _has_active_while_with_rev_and_rounds(c["tree"]):
            return (False, "請在有效 while 迴圈本體內同時實作反轉運算與 rounds 累加（不可用 while False）！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {})
        ok2, out2, ns2 = _run_with_overrides(c["tree"], {"start_n": 56})
        if ok1 and ns1.get("rounds") == 4 and "4884" in out1 and ok2 and ns2.get("rounds") == 1 and "121" in out2:
            return (True, "196 演算法雛形迭代回文雙測資通過 (4 輪/4884, 1 輪/121)！")
        return (False, "請確認預設 start_n=78 得 (4, 4884)、start_n=56 得 (1, 121)！")

    def _chk_636_chal(g):
        c = _find_by_tag_or_fallback("十進位轉二進位數值構造", lambda c: _has_node(c["tree"], ast.While) and "bin_out" in c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請以純數值 while 迴圈將十進位轉為二進位整數 bin_out！")
        if _has_call_name(c["tree"], "bin") or _has_call_name(c["tree"], "str") or _has_call_name(c["tree"], "format"):
            return (False, "本題禁止使用 bin()、str() 或 format()，請用純數值運算構造 bin_out！")
        has_mod_fdiv_in_while = False
        for wn in ast.walk(c["tree"]):
            if isinstance(wn, ast.While):
                has_mod = any(isinstance(sub, ast.Mod) for stmt in wn.body for sub in ast.walk(stmt))
                has_fdiv = any(isinstance(sub, ast.FloorDiv) for stmt in wn.body for sub in ast.walk(stmt))
                if has_mod and has_fdiv:
                    has_mod_fdiv_in_while = True
                    break
        if not has_mod_fdiv_in_while:
            return (False, "請在 while 迴圈本體內使用 % 2 與 // 2 純數值運算構造 bin_out！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"dcml_val": 25})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"dcml_val": 10})
        if ok1 and ns1.get("bin_out") == 11001 and ok2 and ns2.get("bin_out") == 1010:
            return (True, "純數值十進位轉二進位雙測資通過！")
        return (False, "請確認 dcml_val=25 得 11001、dcml_val=10 得 1010！")

    def _chk_637_chal(g):
        c = _find_by_tag_or_fallback("三數的最大公因數", lambda c: _has_node(c["tree"], ast.While) and "three_gcd" in c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請使用兩次輾轉相除法求出 three_gcd！")
        ok1, _, ns1 = _run_with_overrides(c["tree"], {"num1": 72, "num2": 120, "num3": 168})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"num1": 12, "num2": 18, "num3": 30})
        if ok1 and ns1.get("three_gcd") == 24 and ok2 and ns2.get("three_gcd") == 6:
            return (True, "三數最大公因數雙測資通過！")
        return (False, "請確認 (72,120,168) 得 24、(12,18,30) 得 6！")

    def _chk_638_chal(g):
        c = _find_by_tag_or_fallback("防無窮迴圈的雙重條件審查", lambda c: _has_node(c["tree"], ast.While) and {"enrg", "loop_count"} <= c["top_names"])
        if c is None or not _has_node(c["tree"], ast.While):
            return (False, "請以 while 同時設置 enrg % 13 != 0 與 loop_count < 100！")
        has_guard_cmp = False
        for node in ast.walk(c["tree"]):
            if isinstance(node, ast.Compare):
                operands = [node.left] + node.comparators
                has_lc = any(isinstance(o, ast.Name) and o.id == "loop_count" for o in operands)
                has_100 = any(_is_const_num(o, 100) for o in operands)
                if has_lc and has_100:
                    has_guard_cmp = True
                    break
        if not has_guard_cmp:
            return (False, "請務必在迴圈條件加入 loop_count < 100 防暴走上限檢查！")
        ok, _, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("enrg") == 26 and ns.get("loop_count") == 3 and ns.get("enrg") % 13 == 0:
            return (True, "雙重條件防無窮迴圈審查正確 (3 輪, enrg=26)！")
        return (False, "請確認 enrg == 26 且 loop_count == 3！")

    test_cases = [
        ("6-3-1", "範例題", "執行吃水餃 while 迴圈範例", 4, ("demo_hngr",), _chk_631_demo),
        ("6-3-1", "填空題", "手機電池放電條件 (battery >= 12)", 4, (), _chk_631_fill),
        ("6-3-1", "練習題", "魔王血量扣除與攻擊計數 (boss_hp, attc_cnt)", 4, ("boss_hp", "attc_cnt"), _chk_631_prac),
        ("6-3-1", "挑戰題", "存錢達標天數計算 (days)", 4, ("tg", "balance", "days"), _chk_631_chal),

        ("6-3-2", "範例題", "執行三大黃金要件範例", 3, ("demo_c063",), _chk_632_demo),
        ("6-3-2", "填空題", "三大要件補齊 (num063)", 3, (), _chk_632_fill),
        ("6-3-2", "練習題", "while 連續整數累加 (sum_val063)", 3, ("cur", "sum_val063"), _chk_632_prac),
        ("6-3-2", "挑戰題", "負步進推進點火模擬 (rckt_fl, burns)", 3, ("rckt_fl", "burns"), _chk_632_chal),

        ("6-3-3", "範例題", "執行 for 與 while 對照範例", 3, ("demo_i",), _chk_633_demo),
        ("6-3-3", "填空題", "for 改寫 while 等價結構 (num0633)", 3, (), _chk_633_fill),
        ("6-3-3", "練習題", "生活費開銷支撐天數 (max_days)", 3, ("money", "day"), _chk_633_prac),
        ("6-3-3", "挑戰題", "累積首次突破 500 (last_num, tot063)", 3, ("lmt", "tot063", "last_num"), _chk_633_chal),

        ("6-3-4", "範例題", "執行整數數位剝皮術範例", 3, ("demo_n063", "demo_sum1", "demo_stp"), _chk_634_demo),
        ("6-3-4", "填空題", "數位剝皮兩把手術刀 (evndigsum)", 3, (), _chk_634_fill),
        ("6-3-4", "練習題", "特定數字 7 出現個數 (cnt_svn)", 3, ("cnt_svn",), _chk_634_prac),
        ("6-3-4", "挑戰題", "奇偶數位和絕對差值 (abs)", 3, ("even_sum", "odd_sum"), _chk_634_chal),

        ("6-3-5", "範例題", "執行純數值反轉整數範例", 3, ("demo_org", "demo_r063"), _chk_635_demo),
        ("6-3-5", "填空題", "純數值反轉與回文判定 (rev, plnd)", 3, (), _chk_635_fill),
        ("6-3-5", "練習題", "任意整數反轉與回文判定 (rev_val, is_pal)", 3, ("rev_val", "is_pal"), _chk_635_prac),
        ("6-3-5", "挑戰題", "數論 196 演算法雛形 (rounds, 4884)", 3, ("rounds",), _chk_635_chal),

        ("6-3-6", "範例題", "執行考拉茲猜想軌跡範例", 3, ("demo_n0633", "demo_s063"), _chk_636_demo),
        ("6-3-6", "填空題", "二進位位元 1 計數 (ones_count)", 3, (), _chk_636_fill),
        ("6-3-6", "練習題", "考拉茲最高峰值探測 (max_val063)", 3, ("max_val063",), _chk_636_prac),
        ("6-3-6", "挑戰題", "純數值十進位轉二進位 (禁用 bin/str)", 3, ("bin_out",), _chk_636_chal),

        ("6-3-7", "範例題", "執行歐幾里得輾轉相除法範例", 3, ("demo_gcd", "demo_lcm"), _chk_637_demo),
        ("6-3-7", "填空題", "輾轉相除與最小公倍數 (gcd_ans, lcm_ans)", 3, (), _chk_637_fill),
        ("6-3-7", "練習題", "分數最簡約分 (simple_num, simple_den)", 3, ("simple_num", "simple_den"), _chk_637_prac),
        ("6-3-7", "挑戰題", "三數最大公因數 (three_gcd)", 3, ("three_gcd",), _chk_637_chal),

        ("6-3-8", "範例題", "執行安全閥門示範範例", 3, ("demo_v063", "demo_guard", "demo_mstps"), _chk_638_demo),
        ("6-3-8", "填空題", "修正無窮迴圈扣除 (countdown -= 1)", 3, (), _chk_638_fill),
        ("6-3-8", "練習題", "安全閥門計數器 (stps, trmn_grd)", 3, ("trmn_grd", "stps"), _chk_638_prac),
        ("6-3-8", "挑戰題", "業務與防暴走雙重條件審查", 3, ("enrg", "loop_count"), _chk_638_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 while 條件迴圈與四大經典數值演算法，數位剝皮與輾轉相除信手拈來！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，三大黃金要件掌握精準，進位轉換與考拉茲分析流暢！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調終止條件或步進更新！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 6-3：條件迴圈 while 的運作機制與經典數值演算法 —— 自動評分報告")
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
        "unit": "6-3",
        "unit_title": "條件迴圈 while 的運作機制與經典數值演算法",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_6_3.py",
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
auto_grade_unit_6_3()

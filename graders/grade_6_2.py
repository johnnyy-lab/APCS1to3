# ==============================================================================
# 🧪 《PythAPCS123》單元 6-2：迴圈累加器、計數器與極值維護 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_6_2.py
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
NOTEBOOK_FILE = "PythAPCS123_6-2_loop_accumulators_and_counters.ipynb"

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


def auto_grade_unit_6_2(env=None):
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

    def _has_call_in_loop(tree, name):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for n in ast.walk(loop):
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name:
                        return True
        return False

    def _has_update_in_loop(tree, var_name):
        for loop in ast.walk(tree):
            if isinstance(loop, (ast.For, ast.While)):
                for n in ast.walk(loop):
                    if isinstance(n, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id == var_name for t in n.targets
                    ):
                        return True
                    if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id == var_name:
                        return True
        return False

    def _has_doubling_in_loop(tree, var_name):
        for loop in ast.walk(tree):
            if isinstance(loop, ast.For):
                for n in ast.walk(loop):
                    if (
                        isinstance(n, ast.AugAssign)
                        and isinstance(n.op, (ast.Mult, ast.Add))
                        and isinstance(n.target, ast.Name)
                        and n.target.id == var_name
                    ):
                        return True
                    if isinstance(n, ast.Assign) and any(
                        isinstance(t, ast.Name) and t.id == var_name for t in n.targets
                    ):
                        if (
                            isinstance(n.value, ast.BinOp)
                            and isinstance(n.value.op, (ast.Mult, ast.Add))
                            and any(
                                isinstance(x, ast.Name) and x.id == var_name
                                for x in ast.walk(n.value)
                            )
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
        "連續整數求和器",
        "平方和累加大挑戰",
        "因數計數器",
        "字母出現頻率統計挑戰",
        "階乘計算機",
        "2 的次方倍增累乘模擬",
        "條件加總器",
        "絕對差距條件加總大挑戰",
        "倍數平均值計算器",
        "奇數平均值與浮點格式化輸出",
        "函數極值探測器",
        "餘數極值雙向探測",
        "及格人數動態統計",
        "動態最高分探測",
        "數列全距與極值報表",
        "評審評分去極值總和",
    )

    # --- 範例題 (8 題：4 + 7*3 = 25) ---
    def _chk_621_demo(g):
        return _demo_check(lambda e: e.get("demo_tot1") == 15 and e.get("demo_coin") == 5, "範例 6-2-1 已執行！", "請先執行 6-2-1 的範例儲存格。")
    def _chk_622_demo(g):
        return _demo_check(lambda e: e.get("demo_c062") == 6, "範例 6-2-2 已執行！", "請先執行 6-2-2 的範例儲存格。")
    def _chk_623_demo(g):
        return _demo_check(lambda e: e.get("demo_n062") == 5 and e.get("demo_fact") == 120, "範例 6-2-3 已執行！", "請先執行 6-2-3 的範例儲存格。")
    def _chk_624_demo(g):
        return _demo_check(lambda e: e.get("demo_osum") == 25 and e.get("demo_es062") == 30, "範例 6-2-4 已執行！", "請先執行 6-2-4 的範例儲存格。")
    def _chk_625_demo(g):
        return _demo_check(lambda e: e.get("demo_tot2") == 30 and e.get("demo_cnt2") == 5 and e.get("demo_avg") == 6.0, "範例 6-2-5 已執行！", "請先執行 6-2-5 的範例儲存格。")
    def _chk_626_demo(g):
        return _demo_check(lambda e: e.get("demo_max") == -2 and e.get("demo_m062") == -42, "範例 6-2-6 已執行！", "請先執行 6-2-6 的範例儲存格。")
    def _chk_627_demo(g):
        return _demo_check(lambda e: isinstance(e.get("demo_n0622"), int) and isinstance(e.get("demo_cst1"), int), "範例 6-2-7 已執行！", "請先執行 6-2-7 的範例儲存格（需輸入整數）。")
    def _chk_628_demo(g):
        return _demo_check(
            lambda e: (
                e.get("demo_ttemp") == 150 and e.get("demo_cnt3") == 5
                and e.get("demo_max_t") == 35 and e.get("demo_min_t") == 26
                and e.get("demo_hot") == 2 and e.get("demo_t062") == 9
                and e.get("demo_avg_t") == 30.0
            ),
            "範例 6-2-8 已執行！",
            "請先執行 6-2-8 的範例儲存格。",
        )

    # --- 填空題 (8 題：4 + 7*3 = 25) ---
    def _chk_621_fill(g):
        c = _latest_cell(cells, lambda c: "sum_val" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-2-1 填空題填入初始值 0 與 +=！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("sum_val") == 55 and _has_node(c["tree"], ast.AugAssign):
            return (True, "累加器歸零與 += 正確！")
        return (False, "請確認使用 += 並算出 sum_val = 55！")

    def _chk_622_fill(g):
        c = _latest_cell(cells, lambda c: "even_count" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-2-2 填空題填入 0、0 與 +=！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("even_count") == 6:
            return (True, "偶數計數器填空正確！")
        return (False, "請確認算出 even_count = 6！")

    def _chk_623_fill(g):
        c = _latest_cell(cells, lambda c: "product" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-2-3 填空題填入 1 與 *=！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("product") == 24 and _has_node(c["tree"], ast.AugAssign):
            return (True, "累乘器初始值 1 與 *= 正確！")
        return (False, "請確認算出 product = 24！")

    def _chk_624_fill(g):
        c = _latest_cell(cells, lambda c: "sum_mltp" in c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-2-4 填空題填入 or 與 +=！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("sum_mltp") == 98 and _has_node(c["tree"], ast.BoolOp):
            return (True, "倍數聯集條件篩選加總正確！")
        return (False, "請確認使用 or 並算出 sum_mltp = 98！")

    def _chk_625_fill(g):
        c = _latest_cell(cells, lambda c: {"total_sum", "item_count"} <= c["top_names"] and "avg" in c["unparsed"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-2-5 填空題填入 1、> 與 /！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("avg") == 7.5 and _has_node(c["tree"], ast.If):
            return (True, "雙指標維護、防除零與平均值計算正確！")
        return (False, "請確認含防除零檢查並算出 avg = 7.5！")

    def _chk_626_fill(g):
        c = _latest_cell(cells, lambda c: "max_val" in c["top_names"] and "current" in c["unparsed"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-2-6 填空題填入 float('-inf') 與 current！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("max_val") == 10 and _has_str_lit(c["tree"], "-inf"):
            return (True, "負無窮大初值與盟主更新正確！")
        return (False, "請確認初值為 float('-inf') 且算出 max_val = 10！")

    def _chk_627_fill(g):
        c = _latest_cell(cells, lambda c: {"cnt4", "ans_sum"} <= c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-2-7 填空題填入 cnt4 與 int！")
        for inp, exp in (("3\n10\n20\n30\n", "60"), ("2\n-5\n8\n", "3")):
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "APCS 流式讀取加總輸出不符！")
        return (True, "APCS 純淨讀入模式與加總正確！")

    def _chk_628_fill(g):
        c = _latest_cell(cells, lambda c: {"max_v", "min_v", "dff"} <= c["top_names"] and _has_node(c["tree"], ast.For))
        if c is None:
            return (False, "請在 6-2-8 填空題填入 < 與 -！")
        ok, _, ns = _run_sandbox(c["tree"])
        if ok and ns.get("max_v") == 88 and ns.get("min_v") == 12 and ns.get("dff") == 76:
            return (True, "雙向極值與全距計算正確！")
        return (False, "請確認算出 max_v=88, min_v=12, dff=76！")

    # --- 練習題 (8 題：4 + 7*3 = 25) ---
    def _chk_621_prac(g):
        c = _find_by_tag_or_fallback("連續整數求和器", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "Total sum from 1 to"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用 for 迴圈計算 1 加到 limit_n 的總和！")
        for n, exp in ((4, "Total sum from 1 to 4: 10"), (6, "Total sum from 1 to 6: 21")):
            ok, out, _ = _run_with_overrides(c["tree"], {"limit_n": n})
            if not ok or exp not in out:
                return (False, f"當 limit_n={n} 時輸出應含 {exp}！")
        return (True, "連續整數求和器雙測資通過！")

    def _chk_622_prac(g):
        c = _find_by_tag_or_fallback("因數計數器", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "Number of factors of"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用 for 迴圈統計 target 的因數個數！")
        for n, exp in ((6, "Number of factors of 6: 4"), (7, "Number of factors of 7: 2")):
            ok, out, _ = _run_with_overrides(c["tree"], {"target": n})
            if not ok or exp not in out:
                return (False, f"當 target={n} 時輸出應含 {exp}！")
        return (True, "因數計數器雙測資通過！")

    def _chk_623_prac(g):
        c = _find_by_tag_or_fallback("階乘計算機", lambda c: _has_node(c["tree"], ast.For) and "num_n" in c["top_names"])
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用累乘器計算 num_n! 並依格式輸出！")
        for n, exp in ((3, "3! = 6"), (6, "6! = 720")):
            ok, out, _ = _run_with_overrides(c["tree"], {"num_n": n})
            if not ok or exp not in out:
                return (False, f"當 num_n={n} 時輸出應含 {exp}！")
        return (True, "階乘計算機雙測資通過！")

    def _chk_624_prac(g):
        c = _find_by_tag_or_fallback("條件加總器", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "not divisible by 3"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請累加 1 到 limit_num 中不能被 3 整除的數字！")
        for n, exp in ((5, "12"), (7, "19")):
            ok, out, _ = _run_with_overrides(c["tree"], {"limit_num": n})
            if not ok or exp not in out:
                return (False, f"當 limit_num={n} 時總和應為 {exp}！")
        return (True, "條件加總器雙測資通過！")

    def _chk_625_prac(g):
        c = _find_by_tag_or_fallback("倍數平均值計算器", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "No multiples found"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請統計 5 的倍數之個數與平均值（無倍數輸出 No multiples found）！")
        ok1, out1, _ = _run_with_overrides(c["tree"], {"limit_val": 15})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"limit_val": 4})
        if ok1 and "Count: 3" in out1 and "Average: 10.0" in out1 and ok2 and "No multiples found" in out2:
            return (True, "倍數平均值計算器雙測資通過！")
        return (False, "請確認 limit_val=15 輸出 Count: 3, Average: 10.0，且 limit_val=4 輸出 No multiples found！")

    def _chk_626_prac(g):
        c = _find_by_tag_or_fallback("函數極值探測器", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "Max value of y is:"))
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請使用擂台盟主法找出 y = num * (10 - num) 的最大值！")
        for n, exp in ((4, "24"), (6, "25")):
            ok, out, _ = _run_with_overrides(c["tree"], {"upper_n": n})
            if not ok or exp not in out:
                return (False, f"當 upper_n={n} 時最大 y 值應為 {exp}！")
        return (True, "函數極值探測器雙測資通過！")

    def _chk_627_prac(g):
        c = _find_by_tag_or_fallback("及格人數動態統計", lambda c: _has_node(c["tree"], ast.For) and _has_call_name(c["tree"], "input") and "pass_count" in c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_call_name(c["tree"], "input")):
            return (False, "請讀入人數與成績並統計 >= 60 的及格人數！")
        for inp, exp in (("3\n85\n50\n60\n", "2"), ("2\n45\n30\n", "0")):
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or out.strip() != exp:
                return (False, "及格人數動態統計輸出不符（注意 60 分為及格）！")
        return (True, "及格人數動態統計雙測資通過！")

    def _chk_628_prac(g):
        c = _find_by_tag_or_fallback("數列全距與極值報表", lambda c: _has_node(c["tree"], ast.For) and _has_str_lit(c["tree"], "Max:") and _has_str_lit(c["tree"], "Range:"))
        if c is None or not (_has_node(c["tree"], ast.For) and _has_call_name(c["tree"], "input")):
            return (False, "請流式讀取資料並輸出 Max, Min 與 Range！")
        cases = [
            ("3\n10\n25\n15\n", "Max: 25, Min: 10", "Range: 15"),
            ("2\n-5\n-12\n", "Max: -5, Min: -12", "Range: 7"),
        ]
        for inp, l1, l2 in cases:
            ok, out, _ = _run_sandbox(c["tree"], inp)
            norm = re.sub(r"\s*,\s*", ", ", out)
            if not ok or l1 not in norm or l2 not in norm:
                return (False, "數列全距與極值報表輸出不符（含全負數測資）！")
        return (True, "數列全距與極值報表雙測資通過！")

    # --- 挑戰題 (8 題：4 + 7*3 = 25) ---
    def _chk_621_chal(g):
        c = _find_by_tag_or_fallback("平方和累加大挑戰", lambda c: _has_node(c["tree"], ast.For) and "total_square" in c["top_names"])
        if c is None or "sq_lim" not in c["top_names"]:
            return (False, "請宣告 sq_lim = 5 並以 for 迴圈累加 1^2 + ... + sq_lim^2 至 total_square！")
        uses_sq_lim = any(
            isinstance(n, ast.Name) and n.id == "sq_lim"
            for loop in ast.walk(c["tree"]) if isinstance(loop, ast.For)
            for n in ast.walk(loop.iter)
        )
        has_sq = any(
            isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Pow, ast.Mult))
            for loop in ast.walk(c["tree"]) if isinstance(loop, ast.For)
            for n in ast.walk(loop)
        )
        if not (uses_sq_lim and _has_accum_in_loop(c["tree"], "total_square") and has_sq):
            return (False, "請在 for 迴圈範圍中使用 sq_lim 並累加平方運算至 total_square！")
        ok, out, ns = _run_with_overrides(c["tree"], {})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"sq_lim": 3})
        if ok and ns.get("total_square") == 55 and "55" in out and ok2 and ns2.get("total_square") == 14:
            return (True, "前 5 個整數平方和雙測資計算正確 (55 / 14)！")
        return (False, "請確認預設 sq_lim=5 得 55 並輸出，且 sq_lim=3 時得 14！")

    def _chk_622_chal(g):
        c = _find_by_tag_or_fallback("字母出現頻率統計挑戰", lambda c: _has_node(c["tree"], ast.For) and "count_a" in c["top_names"])
        if c is None or "text" not in c["top_names"]:
            return (False, "請宣告 text 並以 for 迴圈走訪 text 累加 count_a！")
        iters_text = any(
            isinstance(loop, ast.For) and isinstance(loop.iter, ast.Name) and loop.iter.id == "text"
            for loop in ast.walk(c["tree"])
        )
        if not (iters_text and _has_accum_in_loop(c["tree"], "count_a")):
            return (False, "請使用 for ... in text: 走訪變數 text 並在迴圈內累加 count_a！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"text": "ABRACADABRA"})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"text": "BANANA"})
        if ok1 and ns1.get("count_a") == 5 and "5" in out1 and ok2 and ns2.get("count_a") == 3:
            return (True, "字母 'A' 出現次數統計雙測資通過！")
        return (False, "請確認 'ABRACADABRA' 得 5、'BANANA' 得 3！")

    def _chk_623_chal(g):
        c = _find_by_tag_or_fallback("2 的次方倍增累乘模擬", lambda c: _has_node(c["tree"], ast.For) and "power_val" in c["top_names"])
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請用累乘器執行 8 次乘以 2 算出 256！")
        if any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow) for n in ast.walk(c["tree"])):
            return (False, "本題要求使用累乘器模式，請勿使用 ** 次方運算子！")

        def _is_pv_name(n):
            return isinstance(n, ast.Name) and n.id == "power_val"

        def _is_int_const(n, val):
            return isinstance(n, ast.Constant) and type(n.value) is int and n.value == val

        def _targets_pv(stmt):
            if isinstance(stmt, ast.Assign):
                return any(_is_pv_name(x) for t in stmt.targets for x in ast.walk(t))
            if isinstance(stmt, (ast.AugAssign, ast.AnnAssign)):
                return any(_is_pv_name(x) for x in ast.walk(stmt.target))
            return False

        # 頂層檢查：第一個 for 之前必須有 power_val = 1，且頂層不得有其他對 power_val 的賦值
        first_for_idx = next((i for i, st in enumerate(c["tree"].body) if isinstance(st, ast.For)), -1)
        if first_for_idx < 1:
            return (False, "請在 for 迴圈前先宣告 power_val = 1！")
        top_pv_writes = [(i, st) for i, st in enumerate(c["tree"].body) if _targets_pv(st)]
        if len(top_pv_writes) != 1 or top_pv_writes[0][0] >= first_for_idx:
            return (False, "頂層僅能有一次 power_val = 1 初始化，且須位於 for 迴圈前！")
        init_stmt = top_pv_writes[0][1]
        if not (isinstance(init_stmt, ast.Assign) and len(init_stmt.targets) == 1 and _is_pv_name(init_stmt.targets[0]) and _is_int_const(init_stmt.value, 1)):
            return (False, "請將 power_val 初始值設定為 1！")

        # 迴圈內對 power_val 的每一次寫入都只接受四種合法形態
        def _is_valid_loop_write(stmt):
            if isinstance(stmt, ast.AugAssign) and _is_pv_name(stmt.target):
                if isinstance(stmt.op, ast.Mult) and _is_int_const(stmt.value, 2):
                    return True
                if isinstance(stmt.op, ast.Add) and _is_pv_name(stmt.value):
                    return True
                return False
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and _is_pv_name(stmt.targets[0]):
                v = stmt.value
                if isinstance(v, ast.BinOp) and isinstance(v.op, ast.Mult):
                    return (_is_pv_name(v.left) and _is_int_const(v.right, 2)) or (_is_int_const(v.left, 2) and _is_pv_name(v.right))
                if isinstance(v, ast.BinOp) and isinstance(v.op, ast.Add):
                    return _is_pv_name(v.left) and _is_pv_name(v.right)
                return False
            return False

        loop_pv_writes = [
            n for loop in ast.walk(c["tree"]) if isinstance(loop, ast.For)
            for n in ast.walk(loop) if _targets_pv(n)
        ]
        if not loop_pv_writes or not all(_is_valid_loop_write(st) for st in loop_pv_writes):
            return (False, "請在 for 迴圈內以 *= 2、+= power_val、power_val = power_val * 2 或 power_val + power_val 更新！")
        ok, out, ns = _run_with_overrides(c["tree"], {})
        if ok and ns.get("power_val") == 256 and "256" in out:
            return (True, "累乘器計算 2^8 = 256 正確！")
        return (False, "請確認 power_val == 256 並輸出！")

    def _chk_624_chal(g):
        c = _find_by_tag_or_fallback("絕對差距條件加總大挑戰", lambda c: _has_node(c["tree"], ast.For) and "total_far" in c["top_names"])
        if c is None or "center" not in c["top_names"]:
            return (False, "請宣告 center 並在 for 迴圈內以 abs(num - center) > 5 累加 total_far！")
        uses_center_in_abs = any(
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id == "abs"
            and any(isinstance(x, ast.Name) and x.id == "center" for arg in n.args for x in ast.walk(arg))
            for loop in ast.walk(c["tree"]) if isinstance(loop, ast.For)
            for n in ast.walk(loop)
        )
        if not (uses_center_in_abs and _has_accum_in_loop(c["tree"], "total_far")):
            return (False, "請在 for 迴圈內的 abs(...) 中使用變數 center 並累加至 total_far！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"center": 10})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"center": 5})
        if ok1 and ns1.get("total_far") == 100 and "100" in out1 and ok2 and ns2.get("total_far") == 155:
            return (True, "絕對差距條件加總雙測資通過！")
        return (False, "請確認 center=10 得 100、center=5 得 155！")

    def _chk_625_chal(g):
        c = _find_by_tag_or_fallback("奇數平均值與浮點格式化輸出", lambda c: _has_node(c["tree"], ast.For) and "N" in c["top_names"])
        if c is None or not _has_node(c["tree"], ast.For):
            return (False, "請計算 1 到 N 奇數平均值並保留兩位小數輸出！")
        ok1, out1, _ = _run_with_overrides(c["tree"], {"N": 8})
        ok2, out2, _ = _run_with_overrides(c["tree"], {"N": 6})
        if ok1 and ("4.00" in out1 or "4.0" in out1) and ok2 and ("3.00" in out2 or "3.0" in out2):
            return (True, "奇數平均值計算與格式化雙測資通過！")
        return (False, "請確認 N=8 輸出 4.00、N=6 輸出 3.00！")

    def _chk_626_chal(g):
        c = _find_by_tag_or_fallback("餘數極值雙向探測", lambda c: _has_node(c["tree"], ast.For) and {"max_r", "min_r"} <= c["top_names"])
        if c is None or "base" not in c["top_names"]:
            return (False, "請宣告 base 並在 for 迴圈內以 % base 動態維護 max_r 與 min_r！")
        uses_mod_base = any(
            isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod) and isinstance(n.right, ast.Name) and n.right.id == "base"
            for loop in ast.walk(c["tree"]) if isinstance(loop, ast.For)
            for n in ast.walk(loop)
        )
        def _has_real_update(var_name):
            for loop in ast.walk(c["tree"]):
                if isinstance(loop, ast.For):
                    for n in ast.walk(loop):
                        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == var_name for t in n.targets):
                            if not (isinstance(n.value, ast.Name) and n.value.id == var_name):
                                return True
                        if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id == var_name:
                            return True
            return False
        if not (uses_mod_base and _has_real_update("max_r") and _has_real_update("min_r")):
            return (False, "請在 for 迴圈內計算 (k * 17) % base（不可寫死常數）並動態更新 max_r 與 min_r！")
        ok1, out1, ns1 = _run_with_overrides(c["tree"], {"base": 13})
        ok2, _, ns2 = _run_with_overrides(c["tree"], {"base": 7})
        if (
            ok1 and ns1.get("max_r") == 12 and ns1.get("min_r") == 0 and "12" in out1 and "0" in out1
            and ok2 and ns2.get("max_r") == 6 and ns2.get("min_r") == 0
        ):
            return (True, "餘數極值雙向探測雙測資通過！")
        return (False, "請確認 base=13 得 (12, 0)、base=7 得 (6, 0)！")

    def _chk_627_chal(g):
        c = _find_by_tag_or_fallback("動態最高分探測", lambda c: _has_node(c["tree"], ast.For) and _has_call_name(c["tree"], "input") and "pass_count" not in c["top_names"] and "final_score" not in c["top_names"] and not _has_str_lit(c["tree"], "Range:"))
        if c is None or not (_has_node(c["tree"], ast.For) and _has_call_name(c["tree"], "input")):
            return (False, "請流式讀取 N 筆資料，以盟主法找出最大值並輸出！")
        for inp, exp in (("3\n-5\n-1\n-10\n", "-1"), ("4\n12\n99\n34\n5\n", "99")):
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or exp not in out.strip().splitlines()[-1]:
                return (False, "動態最高分探測輸出不符（請注意全負數測資）！")
        return (True, "動態最高分流式探測雙測資通過！")

    def _chk_628_chal(g):
        c = _find_by_tag_or_fallback("評審評分去極值總和", lambda c: _has_node(c["tree"], ast.For) and _has_call_name(c["tree"], "input") and "final_score" in c["top_names"])
        if c is None or not (_has_node(c["tree"], ast.For) and _has_call_name(c["tree"], "input")):
            return (False, "請單趟流式維護總和、最大值與最小值並輸出去極值有效總分！")
        for inp, exp in (("4\n10\n20\n30\n40\n", "50"), ("5\n-5\n0\n10\n20\n5\n", "15")):
            ok, out, _ = _run_sandbox(c["tree"], inp)
            if not ok or exp not in out.strip().splitlines()[-1]:
                return (False, "評審去極值總和輸出不符（total - max - min）！")
        return (True, "評審評分去極值總和雙測資通過！")

    test_cases = [
        ("6-2-1", "範例題", "執行累加器計算 1~5 總和範例", 4, ("demo_tot1", "demo_coin"), _chk_621_demo),
        ("6-2-1", "填空題", "累加器歸零與 += (sum_val)", 4, ("sum_val",), _chk_621_fill),
        ("6-2-1", "練習題", "連續整數求和器 (1 加到 limit_n)", 4, ("limit_n",), _chk_621_prac),
        ("6-2-1", "挑戰題", "前 5 個正整數平方和 (55)", 4, ("total_square",), _chk_621_chal),

        ("6-2-2", "範例題", "執行計數器統計 3 的倍數範例", 3, ("demo_c062",), _chk_622_demo),
        ("6-2-2", "填空題", "偶數計數器 (even_count = 6)", 3, ("even_count",), _chk_622_fill),
        ("6-2-2", "練習題", "因數計數器 (target)", 3, ("target",), _chk_622_prac),
        ("6-2-2", "挑戰題", "字母出現頻率統計 (count_a)", 3, ("text", "count_a"), _chk_622_chal),

        ("6-2-3", "範例題", "執行累乘器計算 5! 範例", 3, ("demo_n062", "demo_fact"), _chk_623_demo),
        ("6-2-3", "填空題", "累乘器初始值與 *= (product)", 3, ("product",), _chk_623_fill),
        ("6-2-3", "練習題", "階乘計算機 (num_n!)", 3, ("num_n",), _chk_623_prac),
        ("6-2-3", "挑戰題", "2 的次方倍增累乘 (禁用 **)", 3, ("power_val",), _chk_623_chal),

        ("6-2-4", "範例題", "執行奇偶數和條件篩選範例", 3, ("demo_osum", "demo_es062"), _chk_624_demo),
        ("6-2-4", "填空題", "倍數聯集篩選加總 (sum_mltp = 98)", 3, ("sum_mltp",), _chk_624_fill),
        ("6-2-4", "練習題", "非 3 之倍數條件加總 (limit_num)", 3, ("limit_num",), _chk_624_prac),
        ("6-2-4", "挑戰題", "絕對差距條件加總 (total_far)", 3, ("center",), _chk_624_chal),

        ("6-2-5", "範例題", "執行偶數平均值與防除零範例", 3, ("demo_tot2", "demo_cnt2", "demo_avg"), _chk_625_demo),
        ("6-2-5", "填空題", "平均值雙指標與防除零 (avg = 7.5)", 3, (), _chk_625_fill),
        ("6-2-5", "練習題", "倍數平均值計算器 (limit_val)", 3, ("limit_val",), _chk_625_prac),
        ("6-2-5", "挑戰題", "奇數平均值保留兩位小數 (N)", 3, ("N",), _chk_625_chal),

        ("6-2-6", "範例題", "執行擂台盟主法極值範例", 3, ("demo_max", "demo_m062"), _chk_626_demo),
        ("6-2-6", "填空題", "最大值初值 float('-inf') (max_val)", 3, (), _chk_626_fill),
        ("6-2-6", "練習題", "函數極值探測器 (upper_n)", 3, ("upper_n",), _chk_626_prac),
        ("6-2-6", "挑戰題", "餘數極值雙向探測 (max_r, min_r)", 3, ("base",), _chk_626_chal),

        ("6-2-7", "範例題", "執行連續 N 筆輸入累加範例", 3, ("demo_n0622", "demo_cst1"), _chk_627_demo),
        ("6-2-7", "填空題", "APCS 純淨讀入模式 (cnt4, ans_sum)", 3, (), _chk_627_fill),
        ("6-2-7", "練習題", "及格人數動態統計 (pass_count)", 3, ("pass_count",), _chk_627_prac),
        ("6-2-7", "挑戰題", "動態最高分流式探測 (含全負數)", 3, (), _chk_627_chal),

        ("6-2-8", "範例題", "執行單趟多重統計指標範例", 3, ("demo_ttemp", "demo_max_t", "demo_min_t"), _chk_628_demo),
        ("6-2-8", "填空題", "雙向極值與全距計算 (dff = 76)", 3, (), _chk_628_fill),
        ("6-2-8", "練習題", "數列全距與極值報表 (Max, Min, Range)", 3, (), _chk_628_prac),
        ("6-2-8", "挑戰題", "評審去極值有效總分 (final_score)", 3, (), _chk_628_chal),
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
        badge = '🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通資料縮減（Data Reduction）核心心法，擂台盟主與極值維護臻於化境！'
    elif total_score >= 80:
        badge = '🥈 卓越冒險者（銀牌徽章 🥈）—— 表現優異，累加、計數、累乘與流式讀取架構清晰嚴謹！'
    elif total_score >= 60:
        badge = '🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目微調初始值或條件式！'
    else:
        badge = '🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！'

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 6-2：迴圈累加器、計數器與極值維護 —— 自動評分報告")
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
        "unit": "6-2",
        "unit_title": "迴圈累加器、計數器與極值維護",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_6_2.py",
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
auto_grade_unit_6_2()

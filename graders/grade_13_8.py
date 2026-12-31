# ==============================================================================
# 🧪 《PythAPCS123》單元 13-8：系統化除錯法與考場送出前自主檢核清單（Checklist） —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_13_8.py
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
NOTEBOOK_FILE = "PythAPCS123_13-8_systematic_debugging_and_pre_submission_checklist.ipynb"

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


def auto_grade_unit_13_8(env=None):
    import copy
    import io
    import contextlib
    import time
    import builtins as _builtins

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

    class _StepLimitError(BaseException):
        pass

    def _run_with_step_limit(callable_obj, max_steps=200000, time_limit=1.2):
        steps = 0
        t0 = time.perf_counter()
        old_trace = sys.gettrace()

        def _tracer(frame, event, arg):
            nonlocal steps
            if event == "line":
                steps += 1
                if steps > max_steps:
                    raise _StepLimitError("execution step limit exceeded")
                if (steps & 1023) == 0 and (time.perf_counter() - t0) > time_limit:
                    raise _StepLimitError("execution time limit exceeded")
            return _tracer

        sys.settrace(_tracer)
        try:
            return callable_obj()
        finally:
            sys.settrace(old_trace)

    def _load_cell_ns(cell, max_steps=200000, time_limit=1.2):
        ns = {"__builtins__": __builtins__}
        if cell is None:
            return ns
        old_stdin = sys.stdin
        sys.stdin = io.StringIO("")
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                for stmt in cell["tree"].body:
                    if isinstance(stmt, ast.Assert):
                        continue
                    mod = ast.Module(body=[stmt], type_ignores=[])
                    ast.fix_missing_locations(mod)
                    code = compile(mod, "<student_cell>", "exec")
                    if isinstance(stmt, ast.Expr):
                        try:
                            _run_with_step_limit(lambda c=code: exec(c, ns), max_steps=max_steps, time_limit=time_limit)
                        except BaseException:
                            pass
                    else:
                        _run_with_step_limit(lambda c=code: exec(c, ns), max_steps=max_steps, time_limit=time_limit)
        except BaseException:
            pass
        finally:
            sys.stdin = old_stdin
        return ns

    def _safe_call(fn, args=(), kwargs=None, max_steps=200000, time_limit=1.2):
        kwargs = kwargs or {}
        c_args = tuple(a if callable(a) else copy.deepcopy(a) for a in args)
        c_kwargs = {k: (v if callable(v) else copy.deepcopy(v)) for k, v in kwargs.items()}
        old_stdin = sys.stdin
        sys.stdin = io.StringIO("")
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                return _run_with_step_limit(lambda: fn(*c_args, **c_kwargs), max_steps=max_steps, time_limit=time_limit)
        finally:
            sys.stdin = old_stdin

    def _safe_call_inplace(fn, args=(), kwargs=None, max_steps=200000, time_limit=1.2):
        kwargs = kwargs or {}
        old_stdin = sys.stdin
        sys.stdin = io.StringIO("")
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                return _run_with_step_limit(lambda: fn(*args, **kwargs), max_steps=max_steps, time_limit=time_limit)
        finally:
            sys.stdin = old_stdin

    def _is_const_false(expr):
        if isinstance(expr, ast.Constant):
            return not bool(expr.value)
        if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not) and isinstance(expr.operand, ast.Constant):
            return bool(expr.operand.value)
        if isinstance(expr, ast.Compare) and len(expr.ops) == 1 and len(expr.comparators) == 1:
            if isinstance(expr.left, ast.Constant) and isinstance(expr.comparators[0], ast.Constant):
                a_val = expr.left.value
                b_val = expr.comparators[0].value
                op = expr.ops[0]
                if isinstance(op, ast.Eq):
                    return not (a_val == b_val)
                if isinstance(op, ast.NotEq):
                    return not (a_val != b_val)
                if isinstance(op, ast.Lt):
                    return not (a_val < b_val)
                if isinstance(op, ast.LtE):
                    return not (a_val <= b_val)
                if isinstance(op, ast.Gt):
                    return not (a_val > b_val)
                if isinstance(op, ast.GtE):
                    return not (a_val >= b_val)
        return False

    def _is_const_true(expr):
        if isinstance(expr, ast.Constant):
            return bool(expr.value)
        if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not) and isinstance(expr.operand, ast.Constant):
            return not bool(expr.operand.value)
        if isinstance(expr, ast.Compare) and len(expr.ops) == 1 and len(expr.comparators) == 1:
            if isinstance(expr.left, ast.Constant) and isinstance(expr.comparators[0], ast.Constant):
                a_val = expr.left.value
                b_val = expr.comparators[0].value
                op = expr.ops[0]
                if isinstance(op, ast.Eq):
                    return a_val == b_val
                if isinstance(op, ast.NotEq):
                    return a_val != b_val
                if isinstance(op, ast.Lt):
                    return a_val < b_val
                if isinstance(op, ast.LtE):
                    return a_val <= b_val
                if isinstance(op, ast.Gt):
                    return a_val > b_val
                if isinstance(op, ast.GtE):
                    return a_val >= b_val
        return False

    def _prune_stmts(stmts):
        out = []
        for stmt in stmts:
            if isinstance(stmt, ast.If):
                if _is_const_false(stmt.test):
                    out.extend(_prune_stmts(stmt.orelse))
                    continue
                if _is_const_true(stmt.test):
                    out.extend(_prune_stmts(stmt.body))
                    continue
                stmt.body = _prune_stmts(stmt.body)
                stmt.orelse = _prune_stmts(stmt.orelse)
            elif isinstance(stmt, ast.While):
                if _is_const_false(stmt.test):
                    out.extend(_prune_stmts(stmt.orelse))
                    continue
                stmt.body = _prune_stmts(stmt.body)
                stmt.orelse = _prune_stmts(stmt.orelse)
            elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                stmt.body = _prune_stmts(stmt.body)
                stmt.orelse = _prune_stmts(stmt.orelse)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                stmt.body = _prune_stmts(stmt.body)
            elif isinstance(stmt, ast.Try):
                stmt.body = _prune_stmts(stmt.body)
                stmt.orelse = _prune_stmts(stmt.orelse)
                stmt.finalbody = _prune_stmts(stmt.finalbody)
                for h in stmt.handlers:
                    h.body = _prune_stmts(h.body)
            out.append(stmt)
            if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                break
        return out

    def _prune_dead_branches(node):
        cloned = copy.deepcopy(node)
        if hasattr(cloned, "body") and isinstance(cloned.body, list):
            cloned.body = _prune_stmts(cloned.body)
        return cloned

    def _is_not_test_cell(c):
        return "單元測試驗證" not in c["src"]

    def _get_latest_func_and_ast(fn_name):
        cell = _latest_cell(
            cells,
            lambda c: fn_name in c["top_names"] and _is_not_test_cell(c),
            include_demo=True,
        )
        if cell is None:
            return None, None
        ns = _load_cell_ns(cell)
        fn = ns.get(fn_name)
        if not callable(fn):
            return None, None
        fdef = None
        for stmt in cell["tree"].body:
            if isinstance(stmt, ast.FunctionDef) and stmt.name == fn_name:
                fdef = _prune_dead_branches(stmt)
        return fn, fdef

    def _has_demo(pred):
        return _latest_cell(cells, pred, include_demo=True) is not None

    def _chk_rev(cases, check_immutable=False):
        fn, _ = _get_latest_func_and_ast("reverse_sublist")
        if fn is None:
            return False, "找不到已執行的 reverse_sublist 函式！"
        try:
            for arr, s, e, exp in cases:
                orig = copy.deepcopy(arr)
                got = _safe_call_inplace(fn, (arr, s, e))
                if not isinstance(got, list) or got != exp:
                    return False, f"reverse_sublist({orig}, {s}, {e}) 預期 {exp}！"
                if check_immutable and (arr != orig or got is arr):
                    return False, "reverse_sublist 必須回傳新串列且不可修改原始 arr！"
            return True, "子區間反轉精準且保留前後綴與原串列！"
        except BaseException:
            return False, "執行 reverse_sublist 時發生異常或逾時！"

    def _chk_pipe(cases, expect_zero=False):
        fn, _ = _get_latest_func_and_ast("safe_pipeline_executor")
        if fn is None:
            return False, "找不到已執行的 safe_pipeline_executor 函式！"
        try:
            for items, exp in cases:
                got = _safe_call(fn, (items,))
                if type(got) not in (int, float) or isinstance(got, bool):
                    return False, f"safe_pipeline_executor({items}) 應回傳數值！"
                if expect_zero:
                    if got != 0:
                        return False, f"safe_pipeline_executor({items}) 預期 0.0！"
                else:
                    if abs(float(got) - float(exp)) > 1e-9:
                        return False, f"safe_pipeline_executor({items}) 預期 {exp}！"
            if expect_zero:
                cross = _safe_call(fn, (["10", "20"],))
                if type(cross) not in (int, float) or isinstance(cross, bool) or abs(float(cross) - 15.0) > 1e-9:
                    return False, "safe_pipeline_executor(['10', '20']) 應正確回傳 15.0（不可硬回 0.0）！"
            return True, "三階段管線過濾非數字與空資料防禦完全正確！"
        except BaseException:
            return False, "執行 safe_pipeline_executor 時發生異常或逾時！"

    def _expected_bsearch_logs(arr, target):
        left, right = 0, len(arr) - 1
        logs = []
        while left <= right:
            mid = (left + right) // 2
            logs.append(f"[DEBUG] L={left}, R={right}, M={mid}, num={arr[mid]}")
            if arr[mid] == target:
                return mid, logs
            elif arr[mid] < target:
                left = mid + 1
            else:
                right = mid - 1
        return -1, logs

    def _chk_bs_pos():
        fn, _ = _get_latest_func_and_ast("binary_search_with_logs")
        if fn is None:
            return False, "找不到已執行的 binary_search_with_logs 函式！"
        try:
            for arr, tgt, exp_pos in (([1, 3, 5, 7, 9], 7, 3), ([1, 3, 5, 7, 9], 1, 0), ([10, 20, 30, 40], 40, 3)):
                got = _safe_call(fn, (arr, tgt))
                if not isinstance(got, tuple) or len(got) != 2 or type(got[0]) is not int or got[0] != exp_pos:
                    return False, f"binary_search_with_logs({arr}, {tgt}) 預期索引 {exp_pos}！"
            return True, "二分搜尋正確定位左、中、右邊界目標索引！"
        except BaseException:
            return False, "執行 binary_search_with_logs 時發生異常或逾時！"

    def _chk_bs_logs():
        fn, _ = _get_latest_func_and_ast("binary_search_with_logs")
        if fn is None:
            return False, "找不到已執行的 binary_search_with_logs 函式！"
        try:
            for arr, tgt in (([1, 3, 5, 7, 9], 7), ([10, 20, 30, 40, 50, 60, 70], 20)):
                exp_pos, exp_logs = _expected_bsearch_logs(arr, tgt)
                got = _safe_call(fn, (arr, tgt))
                if not isinstance(got, tuple) or len(got) != 2 or got[0] != exp_pos:
                    return False, "二分搜尋回傳格式須為 (index, log_history)！"
                logs = got[1]
                if not isinstance(logs, list) or len(logs) != len(exp_logs):
                    return False, f"日誌筆數不符：預期 {len(exp_logs)} 步完整追蹤歷程！"
                for i, (g_ln, e_ln) in enumerate(zip(logs, exp_logs)):
                    if type(g_ln) is not str or not g_ln.startswith("[DEBUG]") or g_ln.replace(" ", "") != e_ln.replace(" ", ""):
                        return False, f"第 {i + 1} 筆日誌格式或追蹤數值不符，預期包含 '{e_ln}'！"
            return True, "搜尋歷程完整記錄真實 [DEBUG] L/R/M/num 軌跡！"
        except BaseException:
            return False, "執行 binary_search_with_logs 時發生異常或逾時！"

    def _chk_bs_not_found():
        fn, _ = _get_latest_func_and_ast("binary_search_with_logs")
        if fn is None:
            return False, "找不到已執行的 binary_search_with_logs 函式！"
        try:
            got1 = _safe_call(fn, ([1, 2, 3], 99))
            got2 = _safe_call(fn, ([], 5))
            if (
                not isinstance(got1, tuple) or len(got1) != 2 or type(got1[0]) is not int or got1[0] != -1
                or not isinstance(got1[1], list) or len(got1[1]) < 2
                or not all(isinstance(ln, str) and ln.startswith("[DEBUG]") for ln in got1[1])
            ):
                return False, "查無目標時須回傳 (-1, log_history) 且包含完整 [DEBUG] 歷程！"
            if not isinstance(got2, tuple) or len(got2) != 2 or got2[0] != -1 or got2[1] != []:
                return False, "空陣列應安全回傳 (-1, [])！"
            return True, "查無目標與空陣列邊界皆安全回傳 -1 與對應日誌！"
        except BaseException:
            return False, "執行 binary_search_with_logs 時發生異常或逾時！"

    def _chk_div_inv(cases, check_zero_assert=False):
        fn, fdef = _get_latest_func_and_ast("divide_and_assert_invariant")
        if fn is None:
            return False, "找不到已執行的 divide_and_assert_invariant 函式！"
        if check_zero_assert:
            assert_nodes = [n for n in ast.walk(fdef) if isinstance(n, ast.Assert)] if fdef is not None else []
            has_euclid_assert = any(
                any(isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Mult) for sub in ast.walk(a.test))
                and any(isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Add) for sub in ast.walk(a.test))
                for a in assert_nodes
            )
            if len(assert_nodes) < 2 or not has_euclid_assert:
                return False, "請使用至少 2 條 assert 檢查除數不為零與歐幾里得除法不變量（divisor * q + r == dividend）！"
            threw_assert = False
            try:
                _safe_call(fn, (10, 0))
            except AssertionError:
                threw_assert = True
            except BaseException:
                return False, "除數為 0 時必須拋出 AssertionError（而非 ZeroDivisionError）！"
            if not threw_assert:
                return False, "除數為 0 時未能觸發 AssertionError！"
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if (
                    not isinstance(got, tuple)
                    or len(got) != 2
                    or type(got[0]) is not int
                    or type(got[1]) is not int
                    or got != exp
                ):
                    return False, f"divide_and_assert_invariant{args} 預期純整數元組 {exp}！"
            return True, "整數商餘計算與 assert 不變量防禦完全正確！"
        except BaseException:
            return False, "執行 divide_and_assert_invariant 時發生異常或逾時！"

    def _chk_top_two(cases, expect_none=False):
        fn, _ = _get_latest_func_and_ast("find_top_two")
        if fn is None:
            return False, "找不到已執行的 find_top_two 函式！"
        try:
            for arr, exp in cases:
                got = _safe_call(fn, (arr,))
                if exp is None:
                    if got is not None:
                        return False, f"find_top_two({arr}) 預期回傳 None！"
                else:
                    if (
                        not isinstance(got, tuple)
                        or len(got) != 2
                        or type(got[0]) is not int
                        or type(got[1]) is not int
                        or got != exp
                    ):
                        return False, f"find_top_two({arr}) 預期純整數元組 {exp}！"
            if expect_none:
                if _safe_call(fn, ([3, 8],)) != (8, 3):
                    return False, "find_top_two([3, 8]) 應正確回傳 (8, 3)！"
            return True, "前兩大不重複極值與邊界無解處理精準無誤！"
        except BaseException:
            return False, "執行 find_top_two 時發生異常或逾時！"

    def _chk_apcs_sol(cases, check_clean=False):
        fn, _ = _get_latest_func_and_ast("apcs_standard_solution")
        if fn is None:
            return False, "找不到已執行的 apcs_standard_solution 函式！"
        try:
            for text_in, exp in cases:
                orig_input = _builtins.input
                old_stdin = sys.stdin
                old_stdout = sys.stdout
                buf_ext = io.StringIO()
                buf_err = io.StringIO()
                had_prompt = [False]

                def _spy_input(*args, **kwargs):
                    if len(args) > 0 or len(kwargs) > 0:
                        had_prompt[0] = True
                    line = sys.stdin.readline()
                    if line == "":
                        raise EOFError("EOF when reading a line")
                    return line.rstrip("\r\n")

                _builtins.input = _spy_input
                sys.stdin = io.StringIO("")
                try:
                    with contextlib.redirect_stdout(buf_ext), contextlib.redirect_stderr(buf_err):
                        got = _run_with_step_limit(lambda t=text_in: fn(t), max_steps=200000, time_limit=1.2)
                finally:
                    after_in = sys.stdin
                    after_out = sys.stdout
                    _builtins.input = orig_input
                    sys.stdin = old_stdin
                    sys.stdout = old_stdout
                if had_prompt[0]:
                    return False, "嚴禁在 input() 內加入提示文字！"
                if buf_ext.getvalue() != "":
                    return False, "偵測到多餘的外部 print / debug 輸出污染 stdout！"
                if type(got) is not str or got != exp:
                    return False, f"apcs_standard_solution({text_in!r}) 預期 {exp!r}，請勿殘留 [DEBUG]、提示文字或多餘空行！"
                if check_clean:
                    if after_in is not old_stdin and not isinstance(after_in, io.StringIO):
                        return False, "函式結束後未妥善還原 sys.stdin！"
            return True, "標準兩行輸出純淨精準，零提示文字與 debug 污染！"
        except BaseException:
            return False, "執行 apcs_standard_solution 時發生異常或逾時！"

    def _chk_apcs_restore():
        fn, _ = _get_latest_func_and_ast("apcs_standard_solution")
        if fn is None:
            return False, "找不到已執行的 apcs_standard_solution 函式！"
        for text_in, exp in (
            ("5\n10 15 20 33 7\n", "33\n2\n"),
            ("3\n-6 -1 -9\n", "-1\n2\n"),
        ):
            orig_input = _builtins.input
            old_stdin = sys.stdin
            old_stdout = sys.stdout
            sentinel_in = io.StringIO("")
            sentinel_out = io.StringIO()
            had_prompt = [False]

            def _spy_input(*args, **kwargs):
                if len(args) > 0 or len(kwargs) > 0:
                    had_prompt[0] = True
                line = sys.stdin.readline()
                if line == "":
                    raise EOFError("EOF when reading a line")
                return line.rstrip("\r\n")

            _builtins.input = _spy_input
            sys.stdin = sentinel_in
            sys.stdout = sentinel_out
            try:
                got = _run_with_step_limit(lambda t=text_in: fn(t), max_steps=200000, time_limit=1.2)
                restored_ok = (sys.stdin is sentinel_in) and (sys.stdout is sentinel_out)
                ext_out = sentinel_out.getvalue()
            except BaseException:
                return False, "執行 apcs_standard_solution 時發生異常或逾時！"
            finally:
                _builtins.input = orig_input
                sys.stdin = old_stdin
                sys.stdout = old_stdout
            if type(got) is not str or got != exp:
                return False, f"輸出應嚴格為 {exp!r}（無 [DEBUG]、無行末空白、無多餘空行）！"
            if had_prompt[0] or ext_out != "":
                return False, "偵測到 input() 提示文字或外部 debug print 污染 stdout！"
            if not restored_ok:
                return False, "函式結束後必須完整還原 sys.stdin 與 sys.stdout！"
        return True, "純淨標準 I/O 零污染且確實還原 sys.stdin／sys.stdout！"

    # v2 新制配分（第 13 章）：範例（演示）25 + 實作 75 = 100
    test_cases = [
        # 演示範例區 (5+4+4+4+4+4 = 25 分)
        ('13-8-1', '範例題', '執行演示：提煉極小可重現案例（MRE）', 5, ("demo_hgp", "demo_mnp"),
         lambda g: (
             (True, "已執行 13-8-1 演示：學會將龐大測資縮小為極小可重現案例！")
             if _has_demo(lambda c: "buggy_max_profit" in c["top_names"] and "demo_mnp" in c["top_names"])
             else (False, "請先點擊 13-8-1 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-8-2', '範例題', '執行演示：二分註解故障隔離法', 4, (),
         lambda g: (
             (True, "已執行 13-8-2 演示：掌握分階段二分隔離除錯法！")
             if _has_demo(lambda c: "simulate_complex_pipeline" in c["top_names"])
             else (False, "請先點擊 13-8-2 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-8-3', '範例題', '執行演示：標籤化 [DEBUG] 追蹤技巧', 4, ("demo_td138",),
         lambda g: (
             (True, "已執行 13-8-3 演示：學會用 [DEBUG] 標籤精準追蹤與清理！")
             if _has_demo(lambda c: "demo_td138" in c["top_names"])
             else (False, "請先點擊 13-8-3 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-8-4', '範例題', '執行演示：assert 守護程式不變量', 4, (),
         lambda g: (
             (True, "已執行 13-8-4 演示：善用 assert 在早期攔截不合法狀態！")
             if _has_demo(lambda c: "process_probabilities" in c["top_names"])
             else (False, "請先點擊 13-8-4 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-8-5', '範例題', '執行演示：全負數極端測資死角對照', 4, ("demo_nrmd", "demo_cnrd"),
         lambda g: (
             (True, "已執行 13-8-5 演示：牢記送出前必測邊界與全負數測資！")
             if _has_demo(lambda c: "buggy_max_subarray" in c["top_names"] and "demo_cnrd" in c["top_names"])
             else (False, "請先點擊 13-8-5 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-8-6', '範例題', '執行演示：考場送出前 1 分鐘自動稽核', 4, ("demo_dis",),
         lambda g: (
             (True, "已執行 13-8-6 演示：完成考場送出前自主檢核清單！")
             if _has_demo(lambda c: "pre_submission_audit" in c["top_names"] and "demo_dis" in c["top_names"])
             else (False, "請先點擊 13-8-6 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),

        # 實作區 (5*3 + 4*15 = 75 分)
        ('13-8-1', '實作題', 'reverse_sublist 指定區間反轉且原串列不被修改', 4, ("reverse_sublist",),
         lambda g: _chk_rev([([1, 2, 3, 4, 5], 1, 3, [1, 4, 3, 2, 5]), ([10, 20, 30, 40], 1, 2, [10, 30, 20, 40])], check_immutable=True)),
        ('13-8-1', '實作題', 'reverse_sublist 全區間與單元素微型測資驗證', 4, ("reverse_sublist",),
         lambda g: _chk_rev([([1, 2, 3], 0, 2, [3, 2, 1]), ([10], 0, 0, [10])], check_immutable=True)),
        ('13-8-1', '實作題', 'reverse_sublist 兩元素邊界反轉正確無誤', 4, ("reverse_sublist",),
         lambda g: _chk_rev([([1, 2], 0, 1, [2, 1]), ([5, 9], 0, 0, [5, 9])], check_immutable=True)),
        ('13-8-2', '實作題', 'safe_pipeline_executor 正常數值過濾與平均計算', 4, ("safe_pipeline_executor",),
         lambda g: _chk_pipe([(["10", "20", "30"], 20.0), (["-10", "10"], 0.0)])),
        ('13-8-2', '實作題', 'safe_pipeline_executor 混入非數字安全過濾防禦', 4, ("safe_pipeline_executor",),
         lambda g: _chk_pipe([(["5", "invalid", "15"], 10.0), (["10", "", "3.5", "20"], 15.0)])),
        ('13-8-2', '實作題', 'safe_pipeline_executor 空資料安全回傳 0.0 防禦除零', 4, ("safe_pipeline_executor",),
         lambda g: _chk_pipe([([], 0.0), (["abc", "xyz"], 0.0)], expect_zero=True)),
        ('13-8-3', '實作題', 'binary_search_with_logs 二分搜尋正確回傳目標索引', 4, ("binary_search_with_logs",),
         lambda g: _chk_bs_pos()),
        ('13-8-3', '實作題', 'binary_search_with_logs 歷程完整包含真實 [DEBUG] 日誌', 5, ("binary_search_with_logs",),
         lambda g: _chk_bs_logs()),
        ('13-8-3', '實作題', 'binary_search_with_logs 查無目標回傳 -1 與日誌', 4, ("binary_search_with_logs",),
         lambda g: _chk_bs_not_found()),
        ('13-8-4', '實作題', 'divide_and_assert_invariant 商餘計算滿足除法不變量', 4, ("divide_and_assert_invariant",),
         lambda g: _chk_div_inv([((10, 3), (3, 1)), ((29, 6), (4, 5))])),
        ('13-8-4', '實作題', 'divide_and_assert_invariant 整除與負數商餘斷言驗證', 4, ("divide_and_assert_invariant",),
         lambda g: _chk_div_inv([((20, 5), (4, 0)), ((-15, 4), (-4, 1))])),
        ('13-8-4', '實作題', 'divide_and_assert_invariant 除數為 0 觸發 AssertionError', 5, ("divide_and_assert_invariant",),
         lambda g: _chk_div_inv([((7, 2), (3, 1))], check_zero_assert=True)),
        ('13-8-5', '實作題', 'find_top_two 正整數串列前兩大不重複值查找', 4, ("find_top_two",),
         lambda g: _chk_top_two([([1, 2, 3, 4], (4, 3)), ([10, 5, 20, 15], (20, 15)), ([10, 20, 20, 15], (20, 15))])),
        ('13-8-5', '實作題', 'find_top_two 全負數極端測資前兩大負數查找', 4, ("find_top_two",),
         lambda g: _chk_top_two([([-5, -1, -10], (-1, -5)), ([-5, -10, -3], (-3, -5)), ([-3, -3, -8], (-3, -8))])),
        ('13-8-5', '實作題', 'find_top_two 全相同或元素不足安全回傳 None', 4, ("find_top_two",),
         lambda g: _chk_top_two([([7, 7, 7], None), ([99], None), ([], None)], expect_none=True)),
        ('13-8-6', '實作題', 'apcs_standard_solution 最大值與 3 的倍數個數計算', 4, ("apcs_standard_solution",),
         lambda g: _chk_apcs_sol([("4\n3 6 9 12\n", "12\n4\n"), ("3\n1 2 4\n", "4\n0\n")])),
        ('13-8-6', '實作題', 'apcs_standard_solution 全負數輸入精確對齊換行格式', 4, ("apcs_standard_solution",),
         lambda g: _chk_apcs_sol([("3\n-9 -3 -6\n", "-3\n3\n"), ("2\n-5 -2\n", "-2\n0\n")])),
        ('13-8-6', '實作題', 'apcs_standard_solution 純淨標準 I/O 無污染且還原環境', 5, ("apcs_standard_solution",),
         lambda g: _chk_apcs_restore()),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通系統化除錯與送出前檢核 SOP，戰力滿點迎戰真題！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，MRE 隔離、assert 與邊界自測非常扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目檢查日誌格式與標準 I/O 清理！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各演示與實作格是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 13-8：系統化除錯法與考場送出前自主檢核清單（Checklist） —— 自動評分報告")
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
        for l in lines:
            print(l)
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
    # --------------------------------------------------------------------------
    log_data = {
        "unit": "13-8",
        "unit_title": "系統化除錯法與考場送出前自主檢核清單（Checklist）",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_13_8.py",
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
auto_grade_unit_13_8()

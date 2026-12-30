# ==============================================================================
# 🧪 《PythAPCS123》單元 13-1：競技程式線上評判系統（Online Judge）運作機制與評判結果型別解析 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_13_1.py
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
NOTEBOOK_FILE = "PythAPCS123_13-1_online_judge_mechanisms_and_verdicts.ipynb"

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


def auto_grade_unit_13_1(env=None):
    import copy
    import io
    import contextlib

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

    def _run_with_step_limit(callable_obj, max_steps=200000):
        steps = 0
        old_trace = sys.gettrace()

        def _tracer(frame, event, arg):
            nonlocal steps
            if event == "line":
                steps += 1
                if steps > max_steps:
                    raise _StepLimitError("execution step limit exceeded")
            return _tracer

        sys.settrace(_tracer)
        try:
            return callable_obj()
        finally:
            sys.settrace(old_trace)

    def _load_cell_ns(cell, max_steps=200000):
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
                            _run_with_step_limit(lambda c=code: exec(c, ns), max_steps=max_steps)
                        except BaseException:
                            pass
                    else:
                        _run_with_step_limit(lambda c=code: exec(c, ns), max_steps=max_steps)
        except BaseException:
            pass
        finally:
            sys.stdin = old_stdin
        return ns

    def _safe_call(fn, args=(), kwargs=None, max_steps=200000):
        kwargs = kwargs or {}
        c_args = tuple(a if callable(a) else copy.deepcopy(a) for a in args)
        c_kwargs = {k: (v if callable(v) else copy.deepcopy(v)) for k, v in kwargs.items()}
        old_stdin = sys.stdin
        sys.stdin = io.StringIO("")
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                return _run_with_step_limit(lambda: fn(*c_args, **c_kwargs), max_steps=max_steps)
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

    def _get_latest_func(fn_name):
        cell = _latest_cell(
            cells,
            lambda c: fn_name in c["top_names"] and _is_not_test_cell(c),
            include_demo=True,
        )
        if cell is None:
            return None
        ns = _load_cell_ns(cell)
        fn = ns.get(fn_name)
        return fn if callable(fn) else None

    def _get_fixed_code():
        cell = _latest_cell(
            cells,
            lambda c: "fixed_code" in c["top_names"] and _is_not_test_cell(c),
            include_demo=True,
        )
        if cell is None:
            return None
        ns = _load_cell_ns(cell)
        fc = ns.get("fixed_code")
        return fc if isinstance(fc, str) else None

    def _has_demo(pred):
        return _latest_cell(cells, pred, include_demo=True) is not None

    def _chk_eval_basic():
        fn = _get_latest_func("evaluate_testcase")
        if fn is None:
            return False, "找不到已執行的 evaluate_testcase 函式，請先完成 13-1-1 並執行儲存格！"
        cases = [
            ("100\n", "100", "AC"),
            ("100", "200", "WA"),
            ("abc", "abc", "AC"),
            ("YES", "yes", "WA"),
            ("", "empty", "WA"),
        ]
        try:
            for u, e, exp in cases:
                if _safe_call(fn, (u, e)) != exp:
                    return False, f"測資 ({u!r}, {e!r}) 預期 {exp!r}，請檢查 AC/WA 基礎比對邏輯！"
        except BaseException:
            return False, "執行 evaluate_testcase 時發生異常或逾時！"
        return True, "精準判定完全吻合為 AC，答案相異（含大小寫不同）為 WA！"

    def _chk_eval_strip():
        fn = _get_latest_func("evaluate_testcase")
        if fn is None:
            return False, "找不到已執行的 evaluate_testcase 函式！"
        cases = [
            ("hello world  \n", "hello world", "AC"),
            ("42\n\n", "42", "AC"),
            ("abc\t \n", "abc", "AC"),
            ("123", "123  \n", "AC"),
            ("1 2", "12", "WA"),
            ("100", "200", "WA"),
        ]
        try:
            for u, e, exp in cases:
                if _safe_call(fn, (u, e)) != exp:
                    return False, f"測資 ({u!r}, {e!r}) 預期 {exp!r}，請用 .strip() 去除頭尾空白換行且保留中間空白！"
        except BaseException:
            return False, "執行 evaluate_testcase 時發生異常或逾時！"
        return True, "strip() 寬容比對頭尾空白換行，且正確攔截中間差異！"

    def _chk_eval_re():
        fn = _get_latest_func("evaluate_testcase")
        if fn is None:
            return False, "找不到已執行的 evaluate_testcase 函式！"
        cases = [
            ("Error: IndexError", "100", "RE"),
            ("Error: ZeroDivisionError", "0", "RE"),
            ("Error: ValueError", "Error: ValueError", "RE"),
            ("100", "100", "AC"),
            ("100", "200", "WA"),
        ]
        try:
            for u, e, exp in cases:
                if _safe_call(fn, (u, e)) != exp:
                    return False, f"測資 ({u!r}, {e!r}) 預期 {exp!r}，請先判斷 'Error:' in user_output 回傳 'RE'！"
        except BaseException:
            return False, "執行 evaluate_testcase 時發生異常或逾時！"
        return True, "精確辨識 Error: 關鍵字並讓 RE 優先於 AC 判定！"

    def _chk_fmp_basic():
        fn = _get_latest_func("find_min_positive")
        if fn is None:
            return False, "找不到已執行的 find_min_positive 函式，請先完成 13-1-2 並執行儲存格！"
        cases = [([4, -2, 7, 1, 9], 1), ([10, 20, 5], 5), ([100000, 99999], 99999), ([3, 1, 2], 1)]
        try:
            for arr, exp in cases:
                snap = list(arr)
                got = _safe_call(fn, (arr,))
                if type(got) is not int or got != exp or arr != snap:
                    return False, f"find_min_positive({arr}) 預期純整數 {exp}！"
        except BaseException:
            return False, "執行 find_min_positive 時發生異常或逾時！"
        return True, "順利過濾正整數並找出最小正整數！"

    def _chk_fmp_neg():
        fn = _get_latest_func("find_min_positive")
        if fn is None:
            return False, "找不到已執行的 find_min_positive 函式！"
        cases = [([-5, -10, -3], -1), ([-1], -1), ([], -1), ([7, -2], 7)]
        try:
            for arr, exp in cases:
                got = _safe_call(fn, (arr,))
                if type(got) is not int or got != exp:
                    return False, f"find_min_positive({arr}) 預期純整數 {exp}（無正整數時回傳 -1）！"
        except BaseException:
            return False, "執行 find_min_positive 時發生異常或逾時！"
        return True, "全負數與空串列極端測資皆安全回傳 -1！"

    def _chk_fmp_zero_dup():
        fn = _get_latest_func("find_min_positive")
        if fn is None:
            return False, "找不到已執行的 find_min_positive 函式！"
        cases = [([0, 5, 2, 2], 2), ([0, 0, 0], -1), ([0, -1, 7, 7, 3], 3)]
        try:
            for arr, exp in cases:
                got = _safe_call(fn, (arr,))
                if type(got) is not int or got != exp:
                    return False, f"find_min_positive({arr}) 預期純整數 {exp}（0 不算正整數）！"
        except BaseException:
            return False, "執行 find_min_positive 時發生異常或逾時！"
        return True, "含零與重複正整數邊界判定完全正確！"

    def _chk_fc_ast():
        fc = _get_fixed_code()
        if not fc or not fc.strip():
            return False, "找不到非空的 fixed_code 字串，請修復 13-1-3 的 calculate_average 程式碼！"
        try:
            tree = ast.parse(fc)
        except SyntaxError:
            return False, "fixed_code 仍有語法錯誤，請檢查漏冒號或縮排！"
        pruned = _prune_dead_branches(tree)
        fdef = next(
            (n for n in pruned.body if isinstance(n, ast.FunctionDef) and n.name == "calculate_average"),
            None,
        )
        if fdef is None:
            return False, "fixed_code 必須定義 def calculate_average(nums):！"
        has_if = any(isinstance(n, (ast.If, ast.IfExp)) for n in ast.walk(fdef))
        if not has_if:
            return False, "calculate_average 內應保留條件判斷（例如 if len(nums) > 0: 或三元運算式）！"
        return True, "fixed_code 成功補齊語法結構並通過 AST 檢查！"

    def _chk_fc_compile():
        fc = _get_fixed_code()
        if not fc or not fc.strip():
            return False, "找不到非空的 fixed_code 字串！"
        try:
            code_obj = compile(fc, filename="<test>", mode="exec")
            ns = {"__builtins__": __builtins__}
            _run_with_step_limit(lambda: exec(code_obj, ns))
            if not callable(ns.get("calculate_average")):
                return False, "fixed_code 編譯後找不到可呼叫的 calculate_average 函式！"
        except SyntaxError:
            return False, "fixed_code 未能通過 compile() 編譯，請再檢查語法！"
        except BaseException:
            return False, "執行 fixed_code 時發生異常！"
        return True, "fixed_code 順利通過 compile() 編譯檢查，完全消滅 CE！"

    def _chk_fc_run():
        fc = _get_fixed_code()
        if not fc or not fc.strip():
            return False, "找不到非空的 fixed_code 字串！"
        try:
            code_obj = compile(fc, filename="<test>", mode="exec")
            ns = {"__builtins__": __builtins__}
            _run_with_step_limit(lambda: exec(code_obj, ns))
            fn = ns.get("calculate_average")
            if not callable(fn):
                return False, "fixed_code 必須定義 calculate_average 函式！"
            r1 = _safe_call(fn, ([10, 20, 30],))
            r2 = _safe_call(fn, ([1, 2, 3, 4],))
            r3 = _safe_call(fn, ([-10, 10],))
            r4 = _safe_call(fn, ([7],))
            r5 = _safe_call(fn, ([],))
            if (
                type(r1) not in (int, float) or abs(r1 - 20) > 1e-9 or
                type(r2) not in (int, float) or abs(r2 - 2.5) > 1e-9 or
                type(r3) not in (int, float) or abs(r3 - 0) > 1e-9 or
                type(r4) not in (int, float) or abs(r4 - 7) > 1e-9 or
                type(r5) not in (int, float) or r5 != 0
            ):
                return False, "修復後的 calculate_average 計算結果或空串列保護有誤！"
        except BaseException:
            return False, "修復後的 calculate_average 執行失敗！"
        return True, "修復後 calculate_average 多組實測與空串列防禦全數正確！"

    def _norm_report(text, expected):
        if text == expected + "\n":
            return expected
        return text

    def _chk_fmt_avg():
        fn = _get_latest_func("format_report")
        if fn is None:
            return False, "找不到已執行的 format_report 函式，請先完成 13-1-4 並執行儲存格！"
        cases = [
            ([85, 92, 78, 90], "86\n92 90 85 78", "86"),
            ([50, 60, 100, 45, 75], "66\n100 75 60", "66"),
            ([59, 40, 20], "40\n", "40"),
        ]
        try:
            for arr, exp_full, exp_first in cases:
                out = _safe_call(fn, (arr,))
                if not isinstance(out, str):
                    return False, "format_report 必須回傳字串！"
                norm = _norm_report(out, exp_full)
                lines = norm.split("\n")
                if not lines or lines[0] != exp_first:
                    return False, f"輸入 {arr} 首行平均預期 {exp_first!r}（四捨五入純整數，不含小數點或空白）！"
        except BaseException:
            return False, "執行 format_report 時發生異常或逾時！"
        return True, "多組首行四捨五入整數平均格式完全正確！"

    def _chk_fmt_pass():
        fn = _get_latest_func("format_report")
        if fn is None:
            return False, "找不到已執行的 format_report 函式！"
        cases = [
            ([85, 92, 78, 90], "86\n92 90 85 78", "92 90 85 78"),
            ([50, 60, 100, 45, 75], "66\n100 75 60", "100 75 60"),
            ([59, 40, 20], "40\n", ""),
        ]
        try:
            for arr, exp_full, exp_second in cases:
                out = _safe_call(fn, (arr,))
                if not isinstance(out, str):
                    return False, "format_report 必須回傳字串！"
                norm = _norm_report(out, exp_full)
                lines = norm.split("\n")
                if len(lines) != 2 or lines[1].strip() != exp_second:
                    return False, f"輸入 {arr} 次行預期及格成績降序 {exp_second!r}！"
        except BaseException:
            return False, "執行 format_report 時發生異常或逾時！"
        return True, "及格（>=60）成績篩選與降序排列完全正確！"

    def _chk_fmt_strict():
        fn = _get_latest_func("format_report")
        if fn is None:
            return False, "找不到已執行的 format_report 函式！"
        cases = [
            ([85, 92, 78, 90], "86\n92 90 85 78"),
            ([50, 60, 100, 45, 75], "66\n100 75 60"),
            ([59, 40, 20], "40\n"),
        ]
        try:
            for arr, exp in cases:
                out = _safe_call(fn, (arr,))
                if not isinstance(out, str) or _norm_report(out, exp) != exp:
                    return False, f"輸入 {arr} 嚴格輸出格式不符，請勿留行末多餘空白或多餘空行！"
        except BaseException:
            return False, "執行 format_report 時發生異常或逾時！"
        return True, "字元級嚴格格式比對完全通過，無行末空白或多餘空行！"

    def _chk_tle_on():
        fn = _get_latest_func("predict_tle")
        if fn is None:
            return False, "找不到已執行的 predict_tle 函式，請先完成 13-1-5 並執行儲存格！"
        cases = [(100000, "O(N)", "PASS"), (10**7, "O(N)", "PASS"), (10**7 + 1, "O(N)", "TLE")]
        try:
            for num_n, comp, exp in cases:
                if _safe_call(fn, (num_n, comp)) != exp:
                    return False, f"predict_tle({num_n}, {comp!r}) 預期 {exp!r}！"
        except BaseException:
            return False, "執行 predict_tle 時發生異常或逾時！"
        return True, "O(N) 線性複雜度運算量與 10^7 上限判定正確！"

    def _chk_tle_on2():
        fn = _get_latest_func("predict_tle")
        if fn is None:
            return False, "找不到已執行的 predict_tle 函式！"
        cases = [(100000, "O(N^2)", "TLE"), (5000, "O(N^2)", "TLE"), (1000, "O(N^2)", "PASS")]
        try:
            for num_n, comp, exp in cases:
                if _safe_call(fn, (num_n, comp)) != exp:
                    return False, f"predict_tle({num_n}, {comp!r}) 預期 {exp!r}！"
        except BaseException:
            return False, "執行 predict_tle 時發生異常或逾時！"
        return True, "O(N^2) 平方複雜度超時預警精準無誤！"

    def _chk_tle_boundary():
        fn = _get_latest_func("predict_tle")
        if fn is None:
            return False, "找不到已執行的 predict_tle 函式！"
        cases = [
            ((2000, "O(N^2)"), "PASS"),
            ((3162, "O(N^2)"), "PASS"),
            ((3163, "O(N^2)"), "TLE"),
            ((5000, "O(N^2)", 3.0), "PASS"),
            ((5000, "O(N^2)", 2.0), "TLE"),
        ]
        try:
            for args, exp in cases:
                if _safe_call(fn, args) != exp:
                    return False, f"predict_tle{args} 預期 {exp!r}，請確認臨界邊界與 time_limit_sec 計算！"
        except BaseException:
            return False, "執行 predict_tle 時發生異常或逾時！"
        return True, "時間限制與運算量臨界邊界判定完全精準！"

    def _chk_sdiv_normal():
        fn = _get_latest_func("safe_division")
        if fn is None:
            return False, "找不到已執行的 safe_division 函式，請先完成 13-1-6 並執行儲存格！"
        cases = [([20, 4], 5), ([-8, 2], -4), ([0, 5], 0), ([7, 2], 3)]
        try:
            for arr, exp in cases:
                got = _safe_call(fn, (arr,))
                if type(got) is not int or got != exp:
                    return False, f"safe_division({arr}) 預期純整數商 {exp}（請使用 //）！"
        except BaseException:
            return False, "執行 safe_division 時發生異常或逾時！"
        return True, "正常數值整數商 lst[0] // lst[1] 計算完全正確！"

    def _chk_sdiv_len():
        fn = _get_latest_func("safe_division")
        if fn is None:
            return False, "找不到已執行的 safe_division 函式！"
        try:
            if (
                _safe_call(fn, ([10],)) != "INVALID_LENGTH" or
                _safe_call(fn, ([],)) != "INVALID_LENGTH" or
                _safe_call(fn, ([20, 4],)) != 5
            ):
                return False, "當 lst 長度小於 2 時，請安全回傳 'INVALID_LENGTH'！"
        except BaseException:
            return False, "執行 safe_division 時發生異常或逾時！"
        return True, "空串列與長度不足防禦無懈可擊，回傳 INVALID_LENGTH！"

    def _chk_sdiv_zero():
        fn = _get_latest_func("safe_division")
        if fn is None:
            return False, "找不到已執行的 safe_division 函式！"
        try:
            if (
                _safe_call(fn, ([10, 0],)) != "DIVISION_BY_ZERO" or
                _safe_call(fn, ([0, 0],)) != "DIVISION_BY_ZERO" or
                _safe_call(fn, ([20, 4],)) != 5 or
                _safe_call(fn, ([],)) != "INVALID_LENGTH"
            ):
                return False, "當分母 lst[1] == 0 時，請安全回傳 'DIVISION_BY_ZERO'！"
        except BaseException:
            return False, "執行 safe_division 時發生異常或逾時！"
        return True, "除以零防禦無懈可擊，回傳 DIVISION_BY_ZERO 零崩潰達成！"

    # v2 新制配分（第 13 章）：範例（演示）25 + 實作 75 = 100
    test_cases = [
        # 演示範例區 (5+4+4+4+4+4 = 25 分)
        ('13-1-1', '範例題', '執行演示：模擬 OJ 標準 I/O 導向比對', 5, ("sample_i", "sample_e"),
         lambda g: (
             (True, "已執行 13-1-1 演示：理解 Online Judge 標準 I/O 重導向機制！")
             if _has_demo(lambda c: "mock_online_judge" in c["top_names"] and "sample_i" in c["top_names"] and "sample_e" in c["top_names"])
             else (False, "請先點擊 13-1-1 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-1-2', '範例題', '執行演示：範例測資過但隱藏測資翻車對照', 4, ("demo_stst", "demo_htst"),
         lambda g: (
             (True, "已執行 13-1-2 演示：體會全負數等隱藏測資的重要性！")
             if _has_demo(lambda c: "demo_naive_solve" in c["top_names"] and "demo_robust_solve" in c["top_names"])
             else (False, "請先點擊 13-1-2 程式碼對照演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-1-3', '範例題', '執行演示：compile() 模擬編譯期捕捉 CE', 4, ("demo_cvlid", "demo_cdms", "demo_cdf"),
         lambda g: (
             (True, "已執行 13-1-3 演示：認識直譯器編譯檢查期與 CE 定位！")
             if _has_demo(lambda c: "check_syntax" in c["top_names"] and "demo_cvlid" in c["top_names"])
             else (False, "請先點擊 13-1-3 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-1-4', '範例題', '執行演示：字元級比對隱形 WA 陷阱', 4, (),
         lambda g: (
             (True, "已執行 13-1-4 演示：看清大小寫、浮點數與行末空白陷阱！")
             if _has_demo(lambda c: "compare_output_diff" in c["top_names"])
             else (False, "請先點擊 13-1-4 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-1-5', '範例題', '執行演示：O(N^2) 與 O(N) 效能對決', 4, ("demo_n131", "demo_td131"),
         lambda g: (
             (True, "已執行 13-1-5 演示：親眼見證演算法複雜度的時間差距！")
             if _has_demo(lambda c: "slow_two_sum_check" in c["top_names"] and "fast_two_sum_check" in c["top_names"])
             else (False, "請先點擊 13-1-5 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-1-6', '範例題', '執行演示：重現考場常見 RE 崩潰現場', 4, ("demo_nst",),
         lambda g: (
             (True, "已執行 13-1-6 演示：觀察越界與除以零引爆的 RE 崩潰！")
             if _has_demo(lambda c: "simulate_re_sandbox" in c["top_names"] and "fragile_division" in c["top_names"])
             else (False, "請先點擊 13-1-6 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),

        # 實作區 (12+12+13+13+12+13 = 75 分)
        ('13-1-1', '實作題', '評判狀態基礎比對判定（AC / WA）', 4, ("evaluate_testcase",),
         lambda g: _chk_eval_basic()),
        ('13-1-1', '實作題', '輸出格式尾端空白與換行容錯處理', 4, ("evaluate_testcase",),
         lambda g: _chk_eval_strip()),
        ('13-1-1', '實作題', '偵測執行崩潰 Error 關鍵字回傳 RE', 4, ("evaluate_testcase",),
         lambda g: _chk_eval_re()),
        ('13-1-2', '實作題', '正整數篩選與最小正整數計算', 4, ("find_min_positive",),
         lambda g: _chk_fmp_basic()),
        ('13-1-2', '實作題', '極端全負數與空串列無正整數回傳 -1', 4, ("find_min_positive",),
         lambda g: _chk_fmp_neg()),
        ('13-1-2', '實作題', '含零與重複值極端測資強韌性', 4, ("find_min_positive",),
         lambda g: _chk_fmp_zero_dup()),
        ('13-1-3', '實作題', 'fixed_code 修正語法結構通過 AST 檢查', 5, ("fixed_code",),
         lambda g: _chk_fc_ast()),
        ('13-1-3', '實作題', 'fixed_code 成功通過 compile() 編譯', 4, ("fixed_code",),
         lambda g: _chk_fc_compile()),
        ('13-1-3', '實作題', '修復後 calculate_average 運算邏輯正確', 4, ("fixed_code",),
         lambda g: _chk_fc_run()),
        ('13-1-4', '實作題', '首行總平均四捨五入整數規範', 4, ("format_report",),
         lambda g: _chk_fmt_avg()),
        ('13-1-4', '實作題', '次行及格成績降序排列篩選', 4, ("format_report",),
         lambda g: _chk_fmt_pass()),
        ('13-1-4', '實作題', '嚴格空格分隔與尾端無多餘空白格式', 5, ("format_report",),
         lambda g: _chk_fmt_strict()),
        ('13-1-5', '實作題', 'O(N) 線性複雜度運算量與上限判定', 4, ("predict_tle",),
         lambda g: _chk_tle_on()),
        ('13-1-5', '實作題', 'O(N^2) 平方複雜度超時預警 TLE', 4, ("predict_tle",),
         lambda g: _chk_tle_on2()),
        ('13-1-5', '實作題', '時間限制與運算量臨界邊界判定', 4, ("predict_tle",),
         lambda g: _chk_tle_boundary()),
        ('13-1-6', '實作題', 'safe_division 正常數值整數商計算', 5, ("safe_division",),
         lambda g: _chk_sdiv_normal()),
        ('13-1-6', '實作題', '防禦空串列與長度不足 INVALID_LENGTH', 4, ("safe_division",),
         lambda g: _chk_sdiv_len()),
        ('13-1-6', '實作題', '防禦除以零 DIVISION_BY_ZERO 零崩潰', 4, ("safe_division",),
         lambda g: _chk_sdiv_zero()),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 OJ 評判機制，AC／WA／TLE／RE 一眼洞悉！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，已具備穩健的線上評判判讀實力！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目再補強邊界條件！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各演示與實作格是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 13-1：競技程式線上評判系統（Online Judge）運作機制與評判結果型別解析 —— 自動評分報告")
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
        "unit": "13-1",
        "unit_title": "競技程式線上評判系統（Online Judge）運作機制與評判結果型別解析",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_13_1.py",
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
auto_grade_unit_13_1()

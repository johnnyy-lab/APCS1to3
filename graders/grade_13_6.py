# ==============================================================================
# 🧪 《PythAPCS123》單元 13-6：超時（Time Limit Exceeded, TLE）警報排查與常數優化 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_13_6.py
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
NOTEBOOK_FILE = "PythAPCS123_13-6_time_limit_exceeded_and_performance_tuning.ipynb"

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


def auto_grade_unit_13_6(env=None):
    import copy
    import io
    import contextlib
    import time
    import types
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

    def _load_cell_ns(cell, max_steps=200000, time_limit=1.2, custom_builtins=None):
        ns = {"__builtins__": custom_builtins if custom_builtins is not None else __builtins__}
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

    def _get_latest_cell_and_ast(fn_name):
        cell = _latest_cell(
            cells,
            lambda c: fn_name in c["top_names"] and _is_not_test_cell(c),
            include_demo=True,
        )
        if cell is None:
            return None, None, None
        ns = _load_cell_ns(cell)
        fn = ns.get(fn_name)
        if not callable(fn):
            return None, None, None
        fdef = None
        for stmt in cell["tree"].body:
            if isinstance(stmt, ast.FunctionDef) and stmt.name == fn_name:
                fdef = _prune_dead_branches(stmt)
        return cell, fn, fdef

    def _get_latest_func_and_ast(fn_name):
        _cell, fn, fdef = _get_latest_cell_and_ast(fn_name)
        return fn, fdef

    def _load_stream_fn_with_spy():
        cell = _latest_cell(
            cells,
            lambda c: "parse_stream_sum" in c["top_names"] and _is_not_test_cell(c),
            include_demo=True,
        )
        if cell is None:
            return None, None, None
        readline_calls = [0]
        stringio_created = [0]

        class _SpyStringIO(io.StringIO):
            def __init__(self, initial_value="", newline="\n"):
                stringio_created[0] += 1
                super().__init__(initial_value, newline)

            def readline(self, size=-1):
                readline_calls[0] += 1
                return super().readline(size)

        proxy_io = types.ModuleType("io")
        for attr in dir(io):
            if not attr.startswith("__"):
                try:
                    setattr(proxy_io, attr, getattr(io, attr))
                except Exception:
                    pass
        proxy_io.StringIO = _SpyStringIO

        orig_import = _builtins.__import__

        def _spy_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "io":
                return proxy_io
            return orig_import(name, globals, locals, fromlist, level)

        b_dict = dict(_builtins.__dict__)
        b_dict["__import__"] = _spy_import
        ns = _load_cell_ns(cell, custom_builtins=b_dict)
        fn = ns.get("parse_stream_sum")
        if not callable(fn):
            return None, None, None
        return fn, readline_calls, stringio_created

    def _has_demo(pred):
        return _latest_cell(cells, pred, include_demo=True) is not None

    def _chk_ops(cases):
        fn, _ = _get_latest_func_and_ast("is_operation_count_safe")
        if fn is None:
            return False, "找不到已執行的 is_operation_count_safe 函式！"
        try:
            for val, exp in cases:
                got = _safe_call(fn, (val,))
                if got is not exp:
                    return False, f"is_operation_count_safe({val}) 預期布林值 {exp}！"
            return True, "10^7 運算量安全上限判斷精準無誤！"
        except BaseException:
            return False, "執行 is_operation_count_safe 時發生異常或逾時！"

    def _chk_feasibility(cases):
        fn, _ = _get_latest_func_and_ast("evaluate_algorithm_feasibility")
        if fn is None:
            return False, "找不到已執行的 evaluate_algorithm_feasibility 函式！"
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if type(got) is not str or got != exp:
                    return False, f"evaluate_algorithm_feasibility{args} 預期字串 {exp!r}！"
            return True, "複雜度與資料規模可行性評估完全正確！"
        except BaseException:
            return False, "執行 evaluate_algorithm_feasibility 時發生異常或逾時！"

    def _chk_div(cases, require_while=False):
        fn, fdef = _get_latest_func_and_ast("safe_count_divisions")
        if fn is None:
            return False, "找不到已執行的 safe_count_divisions 函式！"
        if require_while and (fdef is None or not any(isinstance(n, ast.While) for n in ast.walk(fdef))):
            return False, "請使用 while 迴圈實作可安全收斂的連續整除模擬！"
        try:
            for args, exp in cases:
                got = _safe_call(fn, args, max_steps=5000)
                if type(got) is not int or got != exp:
                    return False, f"safe_count_divisions{args} 預期純整數 {exp}！"
            return True, "連續整除次數精準且迴圈安全收斂！"
        except BaseException:
            return False, "執行 safe_count_divisions 時發生異常或陷入無窮迴圈！"

    def _uses_set_ast(fdef):
        if fdef is None:
            return False
        for n in ast.walk(fdef):
            if isinstance(n, (ast.Set, ast.SetComp)):
                return True
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "set":
                return True
        return False

    def _chk_common(cases, check_perf=False):
        fn, fdef = _get_latest_func_and_ast("count_common_elements_fast")
        if fn is None:
            return False, "找不到已執行的 count_common_elements_fast 函式！"
        if check_perf and not _uses_set_ast(fdef):
            return False, "請務必使用 set 將查找或交集複雜度降至 O(N)！"
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if type(got) is not int or got != exp:
                    return False, f"count_common_elements_fast{args} 預期純整數 {exp}！"
            if check_perf:
                for big_a, big_b, exp_big in (
                    (list(range(20000)), list(range(10000, 30000)), 10000),
                    (list(range(15000)), list(range(10000, 25000)), 5000),
                ):
                    got_big = _safe_call(fn, (big_a, big_b), max_steps=200000, time_limit=0.8)
                    if type(got_big) is not int or got_big != exp_big:
                        return False, "大規模集合交集答案不符！"
            return True, "使用集合 set 極速比對交集並通過大規模效能驗證！"
        except BaseException:
            return False, "執行 count_common_elements_fast 時發生異常、逾時或超過 O(N) 步數上限！"

    def _infer_str_vars(fdef):
        str_vars = set()
        if fdef is None:
            return str_vars
        for n in ast.walk(fdef):
            if isinstance(n, ast.Assign):
                val = n.value
                is_str_val = (
                    (isinstance(val, ast.Constant) and isinstance(val.value, str))
                    or (isinstance(val, ast.Call) and isinstance(val.func, ast.Name) and val.func.id == "str")
                    or (
                        isinstance(val, ast.IfExp)
                        and (
                            (isinstance(val.body, ast.Constant) and isinstance(val.body.value, str))
                            or (isinstance(val.orelse, ast.Constant) and isinstance(val.orelse.value, str))
                        )
                    )
                    or (
                        isinstance(val, ast.Subscript)
                        and isinstance(val.value, ast.Constant)
                        and isinstance(val.value.value, str)
                    )
                )
                if is_str_val:
                    for t in n.targets:
                        if isinstance(t, ast.Name):
                            str_vars.add(t.id)
        return str_vars

    def _is_self_str_build(tname, rhs):
        if isinstance(rhs, ast.JoinedStr):
            return any(isinstance(sub, ast.Name) and sub.id == tname for sub in ast.walk(rhs))
        if isinstance(rhs, ast.BinOp) and isinstance(rhs.op, ast.Mod):
            return any(isinstance(sub, ast.Name) and sub.id == tname for sub in ast.walk(rhs))
        if isinstance(rhs, ast.Call) and isinstance(rhs.func, ast.Attribute) and rhs.func.attr in ("format", "join"):
            return any(isinstance(sub, ast.Name) and sub.id == tname for sub in ast.walk(rhs))
        return False

    def _has_string_concat_in_loop(fdef):
        if fdef is None:
            return False
        str_vars = _infer_str_vars(fdef)

        def _rhs_has_str_hint(expr):
            if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
                return True
            if isinstance(expr, ast.IfExp):
                return _rhs_has_str_hint(expr.body) or _rhs_has_str_hint(expr.orelse)
            if isinstance(expr, (ast.JoinedStr,)):
                return True
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id == "str":
                return True
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr in ("format", "join"):
                return True
            if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Mod):
                return True
            return False

        for node in ast.walk(fdef):
            if isinstance(node, (ast.For, ast.While)):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.AugAssign) and isinstance(sub.op, ast.Add) and isinstance(sub.target, ast.Name):
                        if sub.target.id in str_vars:
                            return True
                        if _rhs_has_str_hint(sub.value):
                            return True
                    if isinstance(sub, ast.AugAssign) and isinstance(sub.op, ast.Add) and isinstance(sub.target, (ast.Subscript, ast.Attribute)):
                        if _rhs_has_str_hint(sub.value):
                            return True
                        if isinstance(sub.value, ast.Name) and sub.value.id in str_vars:
                            return True
                    if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
                        tname = sub.targets[0].id
                        if _is_self_str_build(tname, sub.value):
                            return True
                        if isinstance(sub.value, ast.BinOp) and isinstance(sub.value.op, ast.Add):
                            left, right = sub.value.left, sub.value.right
                            same_var = (isinstance(left, ast.Name) and left.id == tname) or (isinstance(right, ast.Name) and right.id == tname)
                            if same_var and (
                                tname in str_vars
                                or _rhs_has_str_hint(left)
                                or _rhs_has_str_hint(right)
                            ):
                                return True
                    if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], (ast.Subscript, ast.Attribute)):
                        target_cls = type(sub.targets[0])
                        tdump = ast.dump(sub.targets[0])
                        rhs = sub.value
                        if (
                            isinstance(rhs, ast.JoinedStr)
                            or (isinstance(rhs, ast.BinOp) and isinstance(rhs.op, ast.Mod))
                            or (isinstance(rhs, ast.Call) and isinstance(rhs.func, ast.Attribute) and rhs.func.attr in ("format", "join"))
                        ):
                            if any(isinstance(x, target_cls) and ast.dump(x) == tdump for x in ast.walk(rhs)):
                                return True
                        if isinstance(rhs, ast.BinOp) and isinstance(rhs.op, ast.Add):
                            left, right = rhs.left, rhs.right
                            same_left = isinstance(left, target_cls) and ast.dump(left) == tdump
                            same_right = isinstance(right, target_cls) and ast.dump(right) == tdump
                            if same_left or same_right:
                                other = right if same_left else left
                                if _rhs_has_str_hint(other) or (isinstance(other, ast.Name) and other.id in str_vars):
                                    return True
        return False

    def _has_str_mult_shortcut(fdef):
        if fdef is None:
            return False
        for n in ast.walk(fdef):
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mult):
                left, right = n.left, n.right
                if (isinstance(left, ast.Constant) and isinstance(left.value, str) and len(left.value) >= 2) or (
                    isinstance(right, ast.Constant) and isinstance(right.value, str) and len(right.value) >= 2
                ):
                    return True
        return False

    def _verify_runtime_join_growth(cell, fdef):
        import collections
        import types
        if cell is None or fdef is None:
            return False
        if _has_str_mult_shortcut(fdef):
            return False

        def _wrap_spy_iter(expr):
            return ast.copy_location(
                ast.Call(
                    func=ast.Name(id="__apcs_spy_iter__", ctx=ast.Load()),
                    args=[expr],
                    keywords=[],
                ),
                expr,
            )

        class _JoinSpyTransformer(ast.NodeTransformer):
            def visit_BinOp(self, node):
                self.generic_visit(node)
                if isinstance(node.op, ast.Mult):
                    return ast.copy_location(
                        ast.Call(
                            func=ast.Name(id="__apcs_spy_mul__", ctx=ast.Load()),
                            args=[node.left, node.right],
                            keywords=[],
                        ),
                        node,
                    )
                return node

            def visit_AugAssign(self, node):
                self.generic_visit(node)
                if isinstance(node.op, ast.Mult) and isinstance(node.target, ast.Name):
                    return ast.copy_location(
                        ast.Assign(
                            targets=[ast.Name(id=node.target.id, ctx=ast.Store())],
                            value=ast.Call(
                                func=ast.Name(id="__apcs_spy_imul__", ctx=ast.Load()),
                                args=[ast.Name(id=node.target.id, ctx=ast.Load()), node.value],
                                keywords=[],
                            ),
                        ),
                        node,
                    )
                return node

            def visit_For(self, node):
                self.generic_visit(node)
                node.iter = _wrap_spy_iter(node.iter)
                return node

            def visit_comprehension(self, node):
                self.generic_visit(node)
                node.iter = _wrap_spy_iter(node.iter)
                return node

            def visit_Starred(self, node):
                self.generic_visit(node)
                if isinstance(node.ctx, ast.Load):
                    node.value = _wrap_spy_iter(node.value)
                return node

            def visit_Subscript(self, node):
                self.generic_visit(node)
                if isinstance(node.ctx, ast.Load) and not (
                    isinstance(node.value, ast.Constant) and isinstance(node.value.value, str) and len(node.value.value) < 20
                ):
                    node.value = _wrap_spy_iter(node.value)
                return node

            def visit_Call(self, node):
                self.generic_visit(node)
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "join"
                    and not node.keywords
                    and not any(isinstance(a, ast.Starred) for a in node.args)
                ):
                    if len(node.args) == 1:
                        return ast.copy_location(
                            ast.Call(
                                func=ast.Name(id="__apcs_spy_join__", ctx=ast.Load()),
                                args=[node.func.value, node.args[0]],
                                keywords=[],
                            ),
                            node,
                        )
                    if len(node.args) == 2:
                        return ast.copy_location(
                            ast.Call(
                                func=ast.Name(id="__apcs_spy_join_2__", ctx=ast.Load()),
                                args=[node.func.value, node.args[0], node.args[1]],
                                keywords=[],
                            ),
                            node,
                        )
                if (
                    (isinstance(node.func, ast.Attribute) and node.func.attr in ("__mul__", "__rmul__", "mul"))
                    or (isinstance(node.func, ast.Name) and node.func.id == "mul")
                ):
                    return ast.copy_location(
                        ast.Call(
                            func=ast.Name(id="__apcs_spy_call_check__", ctx=ast.Load()),
                            args=[node],
                            keywords=[],
                        ),
                        node,
                    )
                wrap_start = None
                if isinstance(node.func, ast.Name) and node.func.id in ("iter", "reversed", "enumerate", "zip", "deque"):
                    wrap_start = 0
                elif isinstance(node.func, ast.Name) and node.func.id == "map":
                    wrap_start = 1
                elif isinstance(node.func, ast.Attribute) and node.func.attr in ("extend", "deque"):
                    wrap_start = 0
                if wrap_start is not None and node.args:
                    new_args = []
                    for idx, a in enumerate(node.args):
                        if idx >= wrap_start and not isinstance(a, ast.Starred):
                            new_args.append(_wrap_spy_iter(a))
                        else:
                            new_args.append(a)
                    node.args = new_args
                return node

        join_records = []
        str_mult_used = [False]
        prebuilt_seen = [False]
        join_done = [False]
        current_exp = [""]

        def _spy_iter(x):
            if not join_done[0] and type(x) in (str, bytes, bytearray) and len(x) >= 20:
                str_mult_used[0] = True
            return x

        def _contains_prebuilt_ans(val, depth=0, seen=None):
            if depth > 6:
                return False
            t = type(val)
            if t is str:
                return len(val) >= 20 and ("ABABABAB" in val)
            if t in (bytes, bytearray):
                return len(val) >= 20 and (b"ABABABAB" in val)
            if t in (int, float, bool, complex, type(None), type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType):
                return False
            if seen is None:
                seen = set()
            vid = id(val)
            if vid in seen:
                return False
            if t is dict:
                seen.add(vid)
                for x in val.values():
                    if _contains_prebuilt_ans(x, depth + 1, seen):
                        return True
                return False
            if t in (list, tuple, set, frozenset, collections.deque):
                seen.add(vid)
                for x in val:
                    if _contains_prebuilt_ans(x, depth + 1, seen):
                        return True
                return False
            d = getattr(val, "__dict__", None)
            if type(d) is dict:
                seen.add(vid)
                for x in d.values():
                    if _contains_prebuilt_ans(x, depth + 1, seen):
                        return True
            return False

        import builtins as _bi
        _orig_eval, _orig_exec, _orig_compile = _bi.eval, _bi.exec, _bi.compile

        def _spy_eval(*a, **kw):
            str_mult_used[0] = True
            return _orig_eval(*a, **kw)

        def _spy_exec(*a, **kw):
            str_mult_used[0] = True
            return _orig_exec(*a, **kw)

        def _spy_compile(*a, **kw):
            str_mult_used[0] = True
            return _orig_compile(*a, **kw)

        def _spy_mul(a, b):
            res = a * b
            if type(res) in (str, bytes, bytearray) and len(res) >= 20:
                str_mult_used[0] = True
            return res

        def _spy_imul(a, b):
            if type(a) is list:
                a *= b
                return a
            return _spy_mul(a, b)

        def _spy_call_check(val):
            if type(val) in (str, bytes, bytearray) and len(val) >= 20:
                str_mult_used[0] = True
            return val

        def _spy_list(x=()):
            if type(x) in (str, bytes, bytearray) and len(x) >= 20:
                str_mult_used[0] = True
            return list(x)

        def _spy_tuple(x=()):
            if type(x) in (str, bytes, bytearray) and len(x) >= 20:
                str_mult_used[0] = True
            return tuple(x)

        def _spy_join(obj, iterable):
            if isinstance(obj, str):
                orig_is_str = isinstance(iterable, str)
                pre_built = False
                try:
                    caller_locals = sys._getframe(1).f_locals
                    pre_built = any(_contains_prebuilt_ans(v) for v in caller_locals.values())
                except Exception:
                    pre_built = False
                try:
                    items = list(iterable)
                except TypeError:
                    return obj.join(iterable)
                ret = obj.join(items)
                prev_tr = sys.gettrace()
                if prev_tr is not None:
                    sys.settrace(None)
                try:
                    nonempty_cnt = sum(1 for _x in items if isinstance(_x, str) and len(_x) > 0)
                finally:
                    if prev_tr is not None:
                        sys.settrace(prev_tr)
                is_valid = (not orig_is_str) and (not pre_built)
                if is_valid and nonempty_cnt > 1 and len(items) > 1 and ret == current_exp[0]:
                    join_done[0] = True
                join_records.append({
                    "len": len(items),
                    "nonempty_cnt": nonempty_cnt,
                    "ret": ret,
                    "valid": is_valid,
                })
                return ret
            return obj.join(iterable)

        def _spy_join_2(obj, a0, a1):
            if obj is str and isinstance(a0, str):
                return _spy_join(a0, a1)
            return obj.join(a0, a1)

        def _run_traced_spy(fn_obj, arg, step_cap, time_limit, monitor_prebuilt=False):
            deadline = time.perf_counter() + time_limit
            steps = [0]
            old_trace = sys.gettrace()

            def _tracer(frame, event, farg):
                steps[0] += 1
                if steps[0] > step_cap or ((steps[0] & 1023) == 0 and time.perf_counter() > deadline):
                    raise _StepLimitError("execution step or time limit exceeded")
                if (
                    monitor_prebuilt
                    and not join_done[0]
                    and event in ("line", "return")
                    and frame.f_code.co_filename in ("<student>", "<student_cell>")
                ):
                    if any(_contains_prebuilt_ans(v) for v in frame.f_locals.values()):
                        prebuilt_seen[0] = True
                        raise _StepLimitError("prebuilt answer string detected")
                return _tracer

            old_in_local = sys.stdin
            sys.stdin = io.StringIO("")
            sys.settrace(_tracer)
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    return fn_obj(arg)
            finally:
                sys.settrace(old_trace)
                sys.stdin = old_in_local

        mod_tree = _JoinSpyTransformer().visit(copy.deepcopy(cell["tree"]))
        ast.fix_missing_locations(mod_tree)
        ns = {
            "__name__": "__main__",
            "__apcs_spy_join__": _spy_join,
            "__apcs_spy_join_2__": _spy_join_2,
            "__apcs_spy_mul__": _spy_mul,
            "__apcs_spy_imul__": _spy_imul,
            "__apcs_spy_call_check__": _spy_call_check,
            "__apcs_spy_iter__": _spy_iter,
            "list": _spy_list,
            "tuple": _spy_tuple,
            "eval": _spy_eval,
            "exec": _spy_exec,
            "compile": _spy_compile,
        }
        # 學生可以用 import builtins 或 __import__ 拿到真正的 eval。效能題期間換成會記偷渡的版本，結束一定還原。
        _bi.eval, _bi.exec, _bi.compile = _spy_eval, _spy_exec, _spy_compile
        old_in = sys.stdin
        try:
            try:
                sys.stdin = io.StringIO("")
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    _orig_exec(_orig_compile(mod_tree, "<student>", "exec"), ns)
            except BaseException:
                return False
            finally:
                sys.stdin = old_in

            spy_fn = ns.get("build_alternating_string")
            if not callable(spy_fn):
                return False
            # 頂層與預設參數的 eval／exec 發生在載入期間，不能等測資迴圈把記號清掉。
            if str_mult_used[0]:
                return False

            prev_len = 1
            prev_ne = 1
            for test_n, step_cap, mon_pre in ((6, 50000, False), (60, 100000, True), (97, 100000, True), (15000, 300000, False)):
                exp = ("AB" * (test_n // 2)) + ("A" if test_n % 2 else "")
                current_exp[0] = exp
                join_records.clear()
                str_mult_used[0] = False
                prebuilt_seen[0] = False
                join_done[0] = False
                try:
                    got = _run_traced_spy(spy_fn, test_n, step_cap=step_cap, time_limit=1.0, monitor_prebuilt=mon_pre)
                except BaseException:
                    return False
                if type(got) is not str or got != exp:
                    return False
                if str_mult_used[0] or prebuilt_seen[0]:
                    return False
                hits = [
                    r for r in join_records
                    if r["valid"] and r["ret"] is got and r["nonempty_cnt"] > 1 and r["len"] > 1
                ]
                if not hits:
                    return False
                cur_len = max(r["len"] for r in hits)
                cur_ne = max(r["nonempty_cnt"] for r in hits)
                if cur_len <= prev_len or cur_ne <= prev_ne:
                    return False
                prev_len = cur_len
                prev_ne = cur_ne
            return True
        finally:
            _bi.eval, _bi.exec, _bi.compile = _orig_eval, _orig_exec, _orig_compile

    def _has_runtime_str_concat_in_loop(fn, fdef):
        import collections
        import types
        if fdef is None:
            return False
        concat_targets = set()
        for node in ast.walk(fdef):
            if isinstance(node, (ast.For, ast.While)):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.AugAssign) and isinstance(sub.op, ast.Add) and isinstance(sub.target, ast.Name):
                        concat_targets.add(sub.target.id)
                    if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
                        tname = sub.targets[0].id
                        if _is_self_str_build(tname, sub.value):
                            concat_targets.add(tname)
                        if isinstance(sub.value, ast.BinOp) and isinstance(sub.value.op, ast.Add):
                            left, right = sub.value.left, sub.value.right
                            if (isinstance(left, ast.Name) and left.id == tname) or (isinstance(right, ast.Name) and right.id == tname):
                                concat_targets.add(tname)
        hit = [False]
        str_lens = {}
        container_lens = {}
        target_code = getattr(fn, "__code__", None)
        old_trace = sys.gettrace()
        steps = [0]

        def _is_obj_instance(v):
            t = type(v)
            if t in (int, float, bool, str, bytes, bytearray, complex, type(None), type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType):
                return False
            return type(getattr(v, "__dict__", None)) is dict

        def _scan_container_growth(fid, container, depth=0, seen=None):
            if depth > 2:
                return False
            if seen is None:
                seen = set()
            cid = id(container)
            if cid in seen:
                return False
            seen.add(cid)
            ct = type(container)
            if ct is dict:
                items = list(container.items())
                if len(items) > 256:
                    items = items[:128] + items[-128:]
                for dk, dv in items:
                    if type(dv) is str and len(dv) >= 3:
                        s = container_lens.setdefault((fid, cid, repr(dk)), set())
                        s.add(len(dv))
                        if len(s) >= 8:
                            return True
                    elif type(dv) in (list, tuple, collections.deque, dict) or _is_obj_instance(dv):
                        if _scan_container_growth(fid, dv, depth + 1, seen):
                            return True
            elif ct in (list, tuple, collections.deque):
                ln = len(container)
                if ln <= 256:
                    indices = range(ln)
                else:
                    indices = list(range(64)) + list(range(ln - 64, ln))
                for idx in indices:
                    dv = container[idx]
                    if type(dv) is str and len(dv) >= 3:
                        s = container_lens.setdefault((fid, cid, idx), set())
                        s.add(len(dv))
                        if len(s) >= 8:
                            return True
                    elif type(dv) in (list, tuple, collections.deque, dict) or _is_obj_instance(dv):
                        if _scan_container_growth(fid, dv, depth + 1, seen):
                            return True
            elif _is_obj_instance(container):
                return _scan_container_growth(fid, container.__dict__, depth, seen)
            return False

        def _scan_mapping(fid, mapping, is_globals=False):
            for k, v in mapping.items():
                if is_globals and (k.startswith("__") or isinstance(v, (type, types.ModuleType, types.FunctionType, types.BuiltinFunctionType))):
                    continue
                fk = (fid, k)
                if type(v) is str:
                    seen = str_lens.setdefault(fk, set())
                    seen.add(len(v))
                    if len(seen) >= 10:
                        hit[0] = True
                        raise _StepLimitError("string growth in loop detected")
                elif type(v) in (list, tuple, collections.deque, dict) or _is_obj_instance(v):
                    if _scan_container_growth(fid, v, 0):
                        hit[0] = True
                        raise _StepLimitError("container string growth in loop detected")

        def _tracer(frame, event, arg):
            steps[0] += 1
            if steps[0] > 50000:
                raise _StepLimitError("execution step limit exceeded")
            if frame.f_code.co_filename in ("<student>", "<student_cell>") and event in ("line", "return"):
                locs = frame.f_locals
                if frame.f_code is target_code:
                    for name in concat_targets:
                        if name in locs and isinstance(locs[name], str):
                            hit[0] = True
                            raise _StepLimitError("string concat detected")
                _scan_mapping(id(frame), locs, is_globals=False)
                _scan_mapping(0, frame.f_globals, is_globals=True)
            return _tracer

        sys.settrace(_tracer)
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                fn(60)
        except BaseException:
            pass
        finally:
            sys.settrace(old_trace)
        return hit[0]

    def _chk_alt_str(cases, check_perf=False):
        cell, fn, fdef = _get_latest_cell_and_ast("build_alternating_string")
        if fn is None:
            return False, "找不到已執行的 build_alternating_string 函式！"
        if check_perf:
            if _has_string_concat_in_loop(fdef) or _has_runtime_str_concat_in_loop(fn, fdef):
                return False, "偵測到迴圈內字串自我拼接（+=、+、f-string、format 或迴圈內 join），會退化為 O(N^2)！"
            if not _verify_runtime_join_growth(cell, fdef):
                return False, "請實際使用 list 搭配 ''.join(...) 隨 n 組裝並回傳結果（不可使用死分支、空切片、單元素 join 或公式偷渡）！"
        try:
            for n_val, exp in cases:
                got = _safe_call(fn, (n_val,))
                if type(got) is not str or got != exp:
                    return False, f"build_alternating_string({n_val}) 預期字串 {exp!r}！"
            if check_perf:
                got_big = _safe_call(fn, (15000,), max_steps=200000, time_limit=1.0)
                if type(got_big) is not str or got_big != ("AB" * 7500):
                    return False, "大規模交替字串（n=15000）內容或長度不符！"
            return True, "使用 list + join 高效組裝交替字串並免疫 O(N^2)！"
        except BaseException:
            return False, "執行 build_alternating_string 時發生異常或逾時！"

    def _chk_stream(cases, check_spy=False, check_restore=False):
        fn, rl_calls, sio_calls = _load_stream_fn_with_spy()
        if fn is None:
            return False, "找不到已執行的 parse_stream_sum 函式！"
        try:
            for text_in, exp in cases:
                rl_calls[0] = 0
                sio_calls[0] = 0
                old_in = sys.stdin
                buf_out = io.StringIO()
                buf_err = io.StringIO()
                try:
                    with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                        got = _run_with_step_limit(lambda t=text_in: fn(t), max_steps=200000, time_limit=1.2)
                finally:
                    after_in = sys.stdin
                    sys.stdin = old_in
                if type(got) is not int or got != exp:
                    return False, f"parse_stream_sum({text_in!r}) 預期純整數 {exp}！"
                if check_restore and after_in is not old_in:
                    return False, "函式結束後未妥善還原 sys.stdin！"
                if check_spy:
                    min_rl = (len(text_in.splitlines()) + 1) if text_in else 1
                    if sio_calls[0] < 1 or rl_calls[0] < min_rl:
                        return False, "請實際透過 io.StringIO 與 sys.stdin.readline() 逐行讀取至 EOF（不可只讀一次或改用 split()）！"
            return True, "極速 readline 串流讀取累加正確且妥善還原 sys.stdin！"
        except BaseException:
            return False, "執行 parse_stream_sum 時發生異常或逾時！"

    # v2 新制配分（第 13 章）：範例（演示）25 + 實作 75 = 100
    test_cases = [
        # 演示範例區 (5+4+4+4+4+4 = 25 分)
        ('13-6-1', '範例題', '執行演示：實測 Python 10^7 次運算耗時', 5, ("demo_n136", "demo_elap"),
         lambda g: (
             (True, "已執行 13-6-1 演示：掌握 APCS 1 秒與 10^7 運算量基準！")
             if _has_demo(lambda c: "demo_n136" in c["top_names"] and "demo_elap" in c["top_names"])
             else (False, "請先點擊 13-6-1 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-6-2', '範例題', '執行演示：O(N) vs O(N^2) 耗時爆炸對比', 4, ("demo_tsz", "demo_ts36"),
         lambda g: (
             (True, "已執行 13-6-2 演示：體會複雜度量級對效能的決定性影響！")
             if _has_demo(lambda c: "demo_tsz" in c["top_names"] and "fast_two_sum_on" in c["top_names"])
             else (False, "請先點擊 13-6-2 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-6-3', '範例題', '執行演示：無窮迴圈跳躍陷阱與步數安全閥', 4, (),
         lambda g: (
             (True, "已執行 13-6-3 演示：學會辨識 while 不收斂與步數防護！")
             if _has_demo(lambda c: "dangerous_step" in c["top_names"])
             else (False, "請先點擊 13-6-3 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-6-4', '範例題', '執行演示：list in vs set in 查找效能對比', 4, ("demo_n053", "demo_qset"),
         lambda g: (
             (True, "已執行 13-6-4 演示：理解雜湊集合 O(1) 查找優勢！")
             if _has_demo(lambda c: "demo_n053" in c["top_names"] and "demo_qset" in c["top_names"])
             else (False, "請先點擊 13-6-4 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-6-5', '範例題', '執行演示：字串 += 累加 vs join() 效能對比', 4, ("demo_n054", "demo_sgood"),
         lambda g: (
             (True, "已執行 13-6-5 演示：牢記大量字串拼接應改用 list+join！")
             if _has_demo(lambda c: "demo_n054" in c["top_names"] and "demo_sgood" in c["top_names"])
             else (False, "請先點擊 13-6-5 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-6-6', '範例題', '執行演示：input() vs sys.stdin.readline 測速', 4, ("demo_nlns", "demo_trl"),
         lambda g: (
             (True, "已執行 13-6-6 演示：掌握大量輸入的極速 I/O 武器！")
             if _has_demo(lambda c: "demo_nlns" in c["top_names"] and "demo_trl" in c["top_names"])
             else (False, "請先點擊 13-6-6 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),

        # 實作區 (5*3 + 4*15 = 75 分)
        ('13-6-1', '實作題', 'is_operation_count_safe 10^7 安全上限判定', 4, ("is_operation_count_safe",),
         lambda g: _chk_ops([(10**7, True), (10**7 - 1, True), (5_000_000, True), (10**7 + 1, False)])),
        ('13-6-1', '實作題', 'is_operation_count_safe 超限 10^7+1 判定 False', 4, ("is_operation_count_safe",),
         lambda g: _chk_ops([(10**7 + 1, False), (10**9, False), (100_000_000, False), (10**7, True)])),
        ('13-6-1', '實作題', 'is_operation_count_safe 極小運算量安全判定', 4, ("is_operation_count_safe",),
         lambda g: _chk_ops([(0, True), (100, True), (10**8, False)])),
        ('13-6-2', '實作題', 'evaluate_algorithm_feasibility O(N)/O(NlogN) 判定 PASS', 4, ("evaluate_algorithm_feasibility",),
         lambda g: _chk_feasibility([((10**5, "O(N)"), "PASS"), ((10**5, "O(NlogN)"), "PASS"), ((5 * 10**5, "O(NlogN)"), "PASS"), ((10**6, "O(NlogN)"), "TLE")])),
        ('13-6-2', '實作題', 'evaluate_algorithm_feasibility O(N^2) 10^5 判定 TLE', 4, ("evaluate_algorithm_feasibility",),
         lambda g: _chk_feasibility([((10**5, "O(N^2)"), "TLE"), ((3163, "O(N^2)"), "TLE"), ((3162, "O(N^2)"), "PASS")])),
        ('13-6-2', '實作題', 'evaluate_algorithm_feasibility 小規模 O(N^2) 判定 PASS', 4, ("evaluate_algorithm_feasibility",),
         lambda g: _chk_feasibility([((1000, "O(N^2)"), "PASS"), ((10**7 + 1, "O(N)"), "TLE")])),
        ('13-6-3', '實作題', 'safe_count_divisions 連續整除次數精確計算', 4, ("safe_count_divisions",),
         lambda g: _chk_div([((24, 2), 3), ((100, 5), 2), ((16, 2), 4)])),
        ('13-6-3', '實作題', 'safe_count_divisions 無法整除時即刻中斷杜絕死迴圈', 5, ("safe_count_divisions",),
         lambda g: _chk_div([((7, 2), 0), ((15, 2), 0), ((81, 3), 4)], require_while=True)),
        ('13-6-3', '實作題', 'safe_count_divisions 質數與邊界 n=1 安全收斂', 4, ("safe_count_divisions",),
         lambda g: _chk_div([((1, 2), 0), ((3, 3), 1), ((1024, 2), 10)])),
        ('13-6-4', '實作題', 'count_common_elements_fast 集合快速交集統計', 4, ("count_common_elements_fast",),
         lambda g: _chk_common([(([1, 2, 3], [2, 3, 4]), 2), (([10, 20], [20, 30]), 1)])),
        ('13-6-4', '實作題', 'count_common_elements_fast 重複元素去重與無交集處理', 4, ("count_common_elements_fast",),
         lambda g: _chk_common([(([1, 1, 1], [1, 1]), 1), (([1, 2], [3, 4]), 0)])),
        ('13-6-4', '實作題', 'count_common_elements_fast 空串列與大規模 O(N) 效能', 5, ("count_common_elements_fast",),
         lambda g: _chk_common([(([], [1, 2]), 0), (([], []), 0)], check_perf=True)),
        ('13-6-5', '實作題', 'build_alternating_string 奇偶長度 AB 交替組裝', 4, ("build_alternating_string",),
         lambda g: _chk_alt_str([(5, "ABABA"), (4, "ABAB"), (2, "AB")])),
        ('13-6-5', '實作題', 'build_alternating_string 長度 1 與長度 0 邊界處理', 4, ("build_alternating_string",),
         lambda g: _chk_alt_str([(1, "A"), (0, ""), (3, "ABA")])),
        ('13-6-5', '實作題', 'build_alternating_string 效能規範：不得於迴圈字串累加', 5, ("build_alternating_string",),
         lambda g: _chk_alt_str([(6, "ABABAB")], check_perf=True)),
        ('13-6-6', '實作題', 'parse_stream_sum 多行整數字串快速 readline 累加', 4, ("parse_stream_sum",),
         lambda g: _chk_stream([("1\n2\n3\n4\n5\n", 15), ("10\n20\n30\n", 60)], check_spy=True)),
        ('13-6-6', '實作題', 'parse_stream_sum 正負數、空行與空串流邊界處理', 4, ("parse_stream_sum",),
         lambda g: _chk_stream([("100\n-50\n25\n", 75), ("1\n\n2\n", 3), ("", 0)], check_spy=True)),
        ('13-6-6', '實作題', 'parse_stream_sum EOF 正確中斷與標準輸入環境還原', 4, ("parse_stream_sum",),
         lambda g: _chk_stream([("42\n", 42), ("99", 99)], check_spy=True, check_restore=True)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通複雜度估算與效能優化，考場遠離 TLE 警報！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，雜湊集合、字串組裝與極速 I/O 掌握扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目再檢查收斂條件與效能瓶頸！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各演示與實作格是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 13-6：超時（Time Limit Exceeded, TLE）警報排查與常數優化 —— 自動評分報告")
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
        "unit": "13-6",
        "unit_title": "超時（Time Limit Exceeded, TLE）警報排查與常數優化",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_13_6.py",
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
auto_grade_unit_13_6()

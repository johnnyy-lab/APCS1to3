# ==============================================================================
# 🧪 《PythAPCS123》單元 13-5：邏輯錯誤（Logic Error）排查與常見 WA 陷阱拆解 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_13_5.py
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
NOTEBOOK_FILE = "PythAPCS123_13-5_logic_errors_and_wa_pitfalls.ipynb"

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


def auto_grade_unit_13_5(env=None):
    import copy
    import io
    import contextlib
    import time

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

    def _target_names(target):
        names = set()
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                names.update(_target_names(elt))
        elif isinstance(target, ast.Starred):
            names.update(_target_names(target.value))
        return names

    def _chk_wa_ac():
        fn, _ = _get_latest_func_and_ast("diagnose_wa_discrepancy")
        if fn is None:
            return False, "找不到已執行的 diagnose_wa_discrepancy 函式！"
        try:
            r1 = _safe_call(fn, ("42", "42"))
            r2 = _safe_call(fn, ("Line1\nLine2", "Line1\nLine2 "))
            r3 = _safe_call(fn, ("a\nb\n", "a  \nb\n"))
            r_bad = _safe_call(fn, ("42", "43"))
            if (
                r1 == ("AC", "Accepted")
                and r2 == ("AC", "Accepted")
                and r3 == ("AC", "Accepted")
                and isinstance(r_bad, tuple) and len(r_bad) == 2 and r_bad[0] == "WA"
            ):
                return True, "完全吻合與行末空白容錯皆判定 AC，且相異輸入正確回報 WA！"
            return False, "相符輸出未回傳 ('AC', 'Accepted')，或相異輸入未正確判定 WA！"
        except BaseException:
            return False, "執行 diagnose_wa_discrepancy 時發生異常或逾時！"

    def _chk_wa_diff():
        fn, _ = _get_latest_func_and_ast("diagnose_wa_discrepancy")
        if fn is None:
            return False, "找不到已執行的 diagnose_wa_discrepancy 函式！"
        try:
            r1 = _safe_call(fn, ("100", "99"))
            r2 = _safe_call(fn, ("A\nB\nC", "A\nB"))
            r3 = _safe_call(fn, ("A", "A\nB"))
            r_ok = _safe_call(fn, ("ok", "ok"))
            ok1 = isinstance(r1, tuple) and len(r1) == 2 and r1[0] == "WA" and "Line 1" in str(r1[1]) and "'100'" in str(r1[1]) and "'99'" in str(r1[1])
            ok2 = isinstance(r2, tuple) and len(r2) == 2 and r2[0] == "WA" and "Line 3" in str(r2[1]) and "'C'" in str(r2[1]) and "'<EOF>'" in str(r2[1])
            ok3 = isinstance(r3, tuple) and len(r3) == 2 and r3[0] == "WA" and "Line 2" in str(r3[1]) and "'<EOF>'" in str(r3[1]) and "'B'" in str(r3[1])
            if ok1 and ok2 and ok3 and r_ok == ("AC", "Accepted"):
                return True, "精準定位第一個相異行號、預期值與實際值！"
            return False, "相異輸出未能正確回傳 ('WA', \"Line X: expected '...', got '...'\")！"
        except BaseException:
            return False, "執行 diagnose_wa_discrepancy 時發生異常或逾時！"

    def _chk_interval():
        fn, _ = _get_latest_func_and_ast("interval_stats")
        if fn is None:
            return False, "找不到已執行的 interval_stats 函式！"
        cases = [
            ((1, 5), (5, 15)),
            ((10, 10), (1, 10)),
            ((-3, 3), (7, 0)),
            ((4, 9), (6, 39)),
            ((-5, -2), (4, -14)),
        ]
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
                    return False, f"interval_stats{args} 預期純整數元組 {exp}！"
            return True, "閉區間元素個數與總和精準無誤，杜絕差一錯誤！"
        except BaseException:
            return False, "執行 interval_stats 時發生異常或逾時！"

    def _chk_bsearch():
        fn, fdef = _get_latest_func_and_ast("safe_binary_search")
        if fn is None:
            return False, "找不到已執行的 safe_binary_search 函式！"
        has_while = fdef is not None and any(isinstance(n, ast.While) for n in ast.walk(fdef))
        has_mid = fdef is not None and any(
            isinstance(n, ast.BinOp) and isinstance(n.op, (ast.FloorDiv, ast.RShift))
            for n in ast.walk(fdef)
        )
        if not has_while or not has_mid:
            return False, "請使用 while 迴圈與中點整除（// 2）實作二分搜尋，勿直接以 in 偷懶！"
        cases = [
            (([5], 5), True),
            (([5], 6), False),
            (([], 1), False),
            (([1, 3, 5, 7, 9], 9), True),
            (([1, 3, 5, 7, 9], 1), True),
            (([1, 3, 5, 7, 9], 4), False),
            (([-10, -3, 0, 8], -10), True),
        ]

        class _CountList(list):
            def __init__(self, iterable):
                super().__init__(iterable)
                self.getitem_calls = 0
                self.contains_calls = 0

            def __getitem__(self, idx):
                self.getitem_calls += 1
                return super().__getitem__(idx)

            def __contains__(self, item):
                self.contains_calls += 1
                return super().__contains__(item)

        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if got is not exp:
                    return False, f"safe_binary_search{args} 預期布林值 {exp}！"
            for target_val, exp_found in ((99998, True), (99999, False)):
                big = _CountList(range(0, 100000, 2))
                got_big = _safe_call_inplace(fn, (big, target_val), max_steps=5000)
                if got_big is not exp_found:
                    return False, f"二分搜尋大規模目標 {target_val} 回傳不符！"
                if big.contains_calls > 0 or not (1 <= big.getitem_calls <= 60):
                    return False, "請勿使用線性 in 偷懶，須透過真正的 O(log N) 二分索引取值搜尋！"
            return True, "二分搜尋涵蓋單元素、空串列、邊界與 O(log N) 效能！"
        except BaseException:
            return False, "執行 safe_binary_search 時發生異常或超過 O(log N) 步數上限！"

    def _chk_midpoint():
        fn, _ = _get_latest_func_and_ast("safe_midpoint")
        if fn is None:
            return False, "找不到已執行的 safe_midpoint 函式！"
        cases = [
            ((10, 20), 15),
            ((0, 8), 4),
            ((-10, 10), 0),
            ((3, 8), 5),
            ((100, 101), 100),
        ]
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if type(got) is not int or got != exp:
                    return False, f"safe_midpoint{args} 預期純整數 {exp}！"
            return True, "中點計算括號與優先級完全正確！"
        except BaseException:
            return False, "執行 safe_midpoint 時發生異常或逾時！"

    def _chk_even_bitwise():
        fn, fdef = _get_latest_func_and_ast("is_even_bitwise")
        if fn is None:
            return False, "找不到已執行的 is_even_bitwise 函式！"
        param_name = fdef.args.args[0].arg if (fdef is not None and fdef.args.args) else None

        def _is_discard_assign(node):
            return (
                isinstance(node, ast.Assign)
                and bool(node.targets)
                and all(isinstance(t, ast.Name) and t.id == "_" for t in node.targets)
            )

        def _iter_active_nodes(node):
            if _is_discard_assign(node):
                return
            yield node
            for child in ast.iter_child_nodes(node):
                yield from _iter_active_nodes(child)

        def _expr_uses_param(expr):
            if param_name is None:
                return False
            return any(isinstance(sub, ast.Name) and sub.id == param_name for sub in ast.walk(expr))

        has_real_bitand = False
        has_param_mod = False
        if fdef is not None and param_name is not None:
            for n in _iter_active_nodes(fdef):
                if isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitAnd):
                    if _expr_uses_param(n.left) or _expr_uses_param(n.right):
                        has_real_bitand = True
                if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
                    if _expr_uses_param(n.left) or _expr_uses_param(n.right):
                        has_param_mod = True
        if not has_real_bitand or has_param_mod:
            return False, "題目要求必須實際對輸入參數使用位元運算 & 判斷奇偶數（不可使用 % 或棄置運算）！"
        try:
            for x in (4, 0, -2, 102):
                if _safe_call(fn, (x,)) is not True:
                    return False, f"is_even_bitwise({x}) 預期回傳 True！"
            for x in (7, -3, 101):
                if _safe_call(fn, (x,)) is not False:
                    return False, f"is_even_bitwise({x}) 預期回傳 False！"
            return True, "位元運算 & 與等號優先級括號精準結合！"
        except BaseException:
            return False, "執行 is_even_bitwise 時發生異常或逾時！"

    def _chk_float_eq():
        fn, _ = _get_latest_func_and_ast("safe_float_equal")
        if fn is None:
            return False, "找不到已執行的 safe_float_equal 函式！"
        cases = [
            ((0.1 + 0.2, 0.3), True),
            ((1.00000000001, 1.0), True),
            ((1.05, 1.0), False),
            ((1.0, 1.05), False),
            ((1.0, 1.05, 0.1), True),
            ((1.0, 1.05, 0.01), False),
        ]
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if got is not exp:
                    return False, f"safe_float_equal{args} 預期布林值 {exp}！"
            return True, "浮點數 Epsilon 容許誤差比對精準無誤！"
        except BaseException:
            return False, "執行 safe_float_equal 時發生異常或逾時！"

    def _chk_trunc_div():
        fn, _ = _get_latest_func_and_ast("truncate_towards_zero_divide")
        if fn is None:
            return False, "找不到已執行的 truncate_towards_zero_divide 函式！"
        cases = [
            ((7, 2), 3),
            ((-7, 2), -3),
            ((10, -3), -3),
            ((-10, -3), 3),
            ((0, 5), 0),
            ((-1, 2), 0),
            ((9, -3), -3),
        ]
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if type(got) is not int or got != exp:
                    return False, f"truncate_towards_zero_divide{args} 預期純整數 {exp}！"
            return True, "正負數向零截斷整數除法實作完全正確！"
        except BaseException:
            return False, "執行 truncate_towards_zero_divide 時發生異常或逾時！"

    def _chk_indep_mat():
        fn, _ = _get_latest_func_and_ast("create_independent_matrix")
        if fn is None:
            return False, "找不到已執行的 create_independent_matrix 函式！"
        try:
            m = _safe_call(fn, (3, 4, 0))
            if not isinstance(m, list) or len(m) != 3 or any(not isinstance(r, list) or len(r) != 4 for r in m):
                return False, "create_independent_matrix(3, 4, 0) 應回傳 3x4 二維串列！"
            if len({id(r) for r in m}) != 3:
                return False, "矩陣列與列共享記憶體參考，請勿使用 [[...]] * rows！"
            m[1][2] = 5
            if m[0] != [0, 0, 0, 0] or m[1] != [0, 0, 5, 0] or m[2] != [0, 0, 0, 0]:
                return False, "修改單一元素後影響到其他列，存在淺拷貝共享問題！"
            m2 = _safe_call(fn, (2, 5, -1))
            if not isinstance(m2, list) or len(m2) != 2 or len({id(r) for r in m2}) != 2:
                return False, "create_independent_matrix(2, 5, -1) 列與列必須獨立！"
            m2[0][4] = 9
            if m2[0] != [-1, -1, -1, -1, 9] or m2[1] != [-1, -1, -1, -1, -1]:
                return False, "create_independent_matrix(2, 5, -1) 獨立性驗證失敗！"
            m3 = _safe_call(fn, (2, 3))
            if (
                not isinstance(m3, list)
                or len(m3) != 2
                or any(not isinstance(r, list) or r != [0, 0, 0] for r in m3)
                or len({id(r) for r in m3}) != 2
            ):
                return False, "create_independent_matrix(2, 3) 應保留預設參數 initial_val=0 並回傳獨立 2x3 矩陣！"
            m3[0][0] = 7
            if m3[0] != [7, 0, 0] or m3[1] != [0, 0, 0]:
                return False, "create_independent_matrix(2, 3) 修改單格後不可影響其他列！"
            return True, "二維矩陣各列記憶體完全獨立，徹底粉碎淺拷貝幽靈！"
        except BaseException:
            return False, "執行 create_independent_matrix 時發生異常或逾時！"

    def _chk_append_copy():
        fn, _ = _get_latest_func_and_ast("safe_append_copy")
        if fn is None:
            return False, "找不到已執行的 safe_append_copy 函式！"
        try:
            src1 = ["a", "b"]
            got1 = _safe_call_inplace(fn, (src1, "c"))
            if got1 != ["a", "b", "c"] or src1 != ["a", "b"] or got1 is src1 or not isinstance(got1, list):
                return False, "safe_append_copy 須回傳追加後的新串列，且不可修改原始串列！"
            src2 = [10, 20, 30]
            got2 = _safe_call_inplace(fn, (src2, 40))
            if got2 != [10, 20, 30, 40] or src2 != [10, 20, 30] or got2 is src2:
                return False, "safe_append_copy 第二組測資無副作用拷貝驗證失敗！"
            return True, "無副作用複本追加成功，原始串列 100% 未受污染！"
        except BaseException:
            return False, "執行 safe_append_copy 時發生異常或逾時！"

    def _shadows_sum(fdef):
        if fdef is None:
            return False
        for n in ast.walk(fdef):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if "sum" in _target_names(t):
                        return True
            elif isinstance(n, (ast.AnnAssign, ast.AugAssign)):
                if "sum" in _target_names(n.target):
                    return True
            elif isinstance(n, ast.For):
                if "sum" in _target_names(n.target):
                    return True
        return False

    def _chk_diag(cases):
        fn, fdef = _get_latest_func_and_ast("matrix_diagonal_sums")
        if fn is None:
            return False, "找不到已執行的 matrix_diagonal_sums 函式！"
        if _shadows_sum(fdef):
            return False, "嚴禁將內建函式名稱 sum 當作變數賦值目標，避免遮蔽污染！"
        try:
            for mat, exp in cases:
                got = _safe_call(fn, (mat,))
                if (
                    not isinstance(got, tuple)
                    or len(got) != 2
                    or type(got[0]) is not int
                    or type(got[1]) is not int
                    or got != exp
                ):
                    return False, f"matrix_diagonal_sums({mat}) 預期純整數元組 {exp}！"
            return True, "主次對角線計算完全正確且無變數名稱遮蔽！"
        except BaseException:
            return False, "執行 matrix_diagonal_sums 時發生異常或逾時！"

    def _chk_multicase_clean():
        fn, _ = _get_latest_func_and_ast("process_testcases_cleanly")
        if fn is None:
            return False, "找不到已執行的 process_testcases_cleanly 函式！"
        try:
            c1 = [[60, 40, 70], [50, 51], [10, 20]]
            r1 = _safe_call(fn, (c1,))
            r2 = _safe_call(fn, (c1,))
            if r1 != [130, 51, 0] or r2 != [130, 51, 0] or not all(type(x) is int for x in r1):
                return False, "多測資各自獨立統計大於 50 的總和有誤，或存在跨測資／跨呼叫狀態殘留！"
            return True, "每筆測資與重複呼叫皆完全獨立重設狀態！"
        except BaseException:
            return False, "執行 process_testcases_cleanly 時發生異常或逾時！"

    def _chk_multicase_edge():
        fn, _ = _get_latest_func_and_ast("process_testcases_cleanly")
        if fn is None:
            return False, "找不到已執行的 process_testcases_cleanly 函式！"
        try:
            r1 = _safe_call(fn, ([[], [100]],))
            r2 = _safe_call(fn, ([[55], [55], [55]],))
            r3 = _safe_call(fn, ([],))
            if r1 != [0, 100] or r2 != [55, 55, 55] or r3 != []:
                return False, "空測資、空批次或重複單元素測資隔離結果不符！"
            return True, "空測資與重複測資完全隔離無狀態污染！"
        except BaseException:
            return False, "執行 process_testcases_cleanly 時發生異常或逾時！"

    def _chk_diff_neg():
        fn, _ = _get_latest_func_and_ast("find_min_max_difference")
        if fn is None:
            return False, "找不到已執行的 find_min_max_difference 函式！"
        cases = [
            ([-10, -5, -20], 15),
            ([-7, 8], 15),
            ([-1000, -500, -999], 500),
            ([2, 9, 4], 7),
        ]
        try:
            for arr, exp in cases:
                got = _safe_call(fn, (arr,))
                if type(got) is not int or got != exp:
                    return False, f"find_min_max_difference({arr}) 預期純整數 {exp}！"
            return True, "全負數與混合極值差計算精確，擺脫初值設 0 的盲點！"
        except BaseException:
            return False, "執行 find_min_max_difference 時發生異常或逾時！"

    def _chk_diff_single():
        fn, _ = _get_latest_func_and_ast("find_min_max_difference")
        if fn is None:
            return False, "找不到已執行的 find_min_max_difference 函式！"
        try:
            r1 = _safe_call(fn, ([-100],))
            r2 = _safe_call(fn, ([5, 5, 5],))
            r3 = _safe_call(fn, ([-3, -1],))
            if (
                type(r1) is not int or r1 != 0
                or type(r2) is not int or r2 != 0
                or type(r3) is not int or r3 != 2
            ):
                return False, "單一元素與全相同串列應回傳 0，且非相同元素應正確計算差值！"
            return True, "單元素與重複值邊界安全回傳 0，且非零差值驗證通過！"
        except BaseException:
            return False, "執行 find_min_max_difference 時發生異常或逾時！"

    def _chk_stress_ac():
        fn, _ = _get_latest_func_and_ast("stress_test_validator")
        if fn is None:
            return False, "找不到已執行的 stress_test_validator 函式！"
        try:
            for cases in ([[1, 5, 2], [-5, -1], [10]], [[1], [2], [3], [4], [5]], []):
                cnt_s = [0]
                cnt_f = [0]

                def _slow(lst, cs=cnt_s):
                    cs[0] += 1
                    return max(lst) if lst else None

                def _fast(lst, cf=cnt_f):
                    cf[0] += 1
                    return sorted(lst)[-1] if lst else None

                got = _safe_call(fn, (_slow, _fast, cases))
                if (
                    not isinstance(got, tuple)
                    or len(got) != 2
                    or got[0] != "AC"
                    or type(got[1]) is not int
                    or got[1] != len(cases)
                    or cnt_s[0] != len(cases)
                    or cnt_f[0] != len(cases)
                ):
                    return False, "所有測資吻合時應逐筆呼叫兩函式並回傳 ('AC', 測資總數)！"
            return True, "對拍全數吻合時實際呼叫並精準回報 ('AC', 測資數)！"
        except BaseException:
            return False, "執行 stress_test_validator 時發生異常或逾時！"

    def _chk_stress_wa():
        fn, _ = _get_latest_func_and_ast("stress_test_validator")
        if fn is None:
            return False, "找不到已執行的 stress_test_validator 函式！"
        try:
            cnt = [0]

            def _slow(lst, c=cnt):
                c[0] += 1
                return max(lst) if lst else None

            def _fast(lst):
                return lst[0] if lst else None

            cases = [[5, 2], [10, 20], [30, 40]]
            got = _safe_call(fn, (_slow, _fast, cases))
            if (
                not isinstance(got, tuple)
                or len(got) != 4
                or got[0] != "WA"
                or got[1] != [10, 20]
                or got[2] != 20
                or got[3] != 10
                or cnt[0] != 2
            ):
                return False, "對拍發現差異時須立即停止並回傳 ('WA', 反例, slow_ans, fast_ans)！"

            got2 = _safe_call(fn, (lambda l: max(l), lambda l: l[0], [[10, 20]]))
            if got2 != ("WA", [10, 20], 20, 10):
                return False, "單筆反例 [[10, 20]] 未能正確回傳 ('WA', [10, 20], 20, 10)！"
            return True, "對拍抓到反例後立即中止並精準回傳反例與兩者答案！"
        except BaseException:
            return False, "執行 stress_test_validator 時發生異常或逾時！"

    # v2 新制配分（第 13 章）：範例（演示）25 + 實作 75 = 100
    test_cases = [
        # 演示範例區 (3*7 + 2*2 = 25 分)
        ('13-5-1', '範例題', '執行演示：語意錯誤現場與 WA 判定', 3, (),
         lambda g: (
             (True, "已執行 13-5-1 演示：體會語法合法但邏輯錯誤的 WA 本質！")
             if _has_demo(lambda c: "sum_even_squares_buggy" in c["top_names"] and "sum_even_squares_correct" in c["top_names"])
             else (False, "請先點擊 13-5-1 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-5-2', '範例題', '執行演示：差一錯誤三重災難現場', 3, ("demo_n135",),
         lambda g: (
             (True, "已執行 13-5-2 演示：識別 range / 閉區間 / 雙指標差一錯誤！")
             if _has_demo(lambda c: "demo_n135" in c["top_names"] and "find_target_buggy" in c["top_names"])
             else (False, "請先點擊 13-5-2 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-5-3', '範例題', '執行演示：運算子優先級三大天坑', 3, ("demo_wavg", "demo_cmsk"),
         lambda g: (
             (True, "已執行 13-5-3 演示：掌握括號防止運算優先級偏差！")
             if _has_demo(lambda c: "demo_wavg" in c["top_names"] and "demo_cmsk" in c["top_names"])
             else (False, "請先點擊 13-5-3 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-5-4', '範例題', '執行演示：浮點精度、負數整除與捨入陷阱', 3, ("demo_sflt",),
         lambda g: (
             (True, "已執行 13-5-4 演示：看懂 0.1+0.2 != 0.3 與負數整除行為！")
             if _has_demo(lambda c: "demo_sflt" in c["top_names"] and "is_equal_float" in c["top_names"])
             else (False, "請先點擊 13-5-4 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-5-5', '範例題', '執行演示：二維陣列淺拷貝連動污染現場', 3, ("demo_bgrd", "demo_sgrd"),
         lambda g: (
             (True, "已執行 13-5-5 演示：區分淺拷貝共享與串列生成式獨立配置！")
             if _has_demo(lambda c: "demo_bgrd" in c["top_names"] and "demo_sgrd" in c["top_names"])
             else (False, "請先點擊 13-5-5 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-5-6', '範例題', '執行演示：巢狀迴圈同名變數遮蔽災難', 3, ("demo_mt135",),
         lambda g: (
             (True, "已執行 13-5-6 演示：避免索引變數與內建名稱互相覆蓋！")
             if _has_demo(lambda c: "demo_mt135" in c["top_names"] and "traverse_safe" in c["top_names"])
             else (False, "請先點擊 13-5-6 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-5-7', '範例題', '執行演示：多測資狀態殘留慘劇模擬', 3, ("demo_ccs",),
         lambda g: (
             (True, "已執行 13-5-7 演示：牢記每筆測資重新歸零初始化！")
             if _has_demo(lambda c: "demo_ccs" in c["top_names"] and "solve_multicase_correct" in c["top_names"])
             else (False, "請先點擊 13-5-7 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-5-8', '範例題', '執行演示：全負數極值初值與無解特判', 2, ("demo_nin",),
         lambda g: (
             (True, "已執行 13-5-8 演示：防禦全負數與元素不足邊界死角！")
             if _has_demo(lambda c: "demo_nin" in c["top_names"] and "find_maximum_correct" in c["top_names"])
             else (False, "請先點擊 13-5-8 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-5-9', '範例題', '執行演示：考場自動對拍除錯（Stress Test）', 2, (),
         lambda g: (
             (True, "已執行 13-5-9 演示：掌握暴力解對拍抓最小反例技巧！")
             if _has_demo(lambda c: "solve_fast_buggy" in c["top_names"] and "solve_slow_brute" in c["top_names"])
             else (False, "請先點擊 13-5-9 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),

        # 實作區 (5*3 + 4*15 = 75 分)
        ('13-5-1', '實作題', 'diagnose_wa_discrepancy 完全相符回傳 AC', 5, ("diagnose_wa_discrepancy",),
         lambda g: _chk_wa_ac()),
        ('13-5-1', '實作題', 'diagnose_wa_discrepancy 揪出首個差異行與內容', 5, ("diagnose_wa_discrepancy",),
         lambda g: _chk_wa_diff()),
        ('13-5-2', '實作題', 'interval_stats 閉區間長度與總和精準計算', 5, ("interval_stats",),
         lambda g: _chk_interval()),
        ('13-5-2', '實作題', 'safe_binary_search 二分搜尋涵蓋單元素邊界', 4, ("safe_binary_search",),
         lambda g: _chk_bsearch()),
        ('13-5-3', '實作題', 'safe_midpoint 中點運算正確優先級防偏', 4, ("safe_midpoint",),
         lambda g: _chk_midpoint()),
        ('13-5-3', '實作題', 'is_even_bitwise 位元運算與等號優先級防護', 4, ("is_even_bitwise",),
         lambda g: _chk_even_bitwise()),
        ('13-5-4', '實作題', 'safe_float_equal 浮點數微小誤差容許比對', 4, ("safe_float_equal",),
         lambda g: _chk_float_eq()),
        ('13-5-4', '實作題', 'truncate_towards_zero_divide 正負向零截斷整除', 4, ("truncate_towards_zero_divide",),
         lambda g: _chk_trunc_div()),
        ('13-5-5', '實作題', 'create_independent_matrix 建立完全獨立二維矩陣', 4, ("create_independent_matrix",),
         lambda g: _chk_indep_mat()),
        ('13-5-5', '實作題', 'safe_append_copy 無副作用複本追加', 4, ("safe_append_copy",),
         lambda g: _chk_append_copy()),
        ('13-5-6', '實作題', 'matrix_diagonal_sums 主次對角線計算', 4, ("matrix_diagonal_sums",),
         lambda g: _chk_diag([([[1, 2], [3, 4]], (5, 5)), ([[10]], (10, 10))])),
        ('13-5-6', '實作題', 'matrix_diagonal_sums 方陣大小邊界與零元素計算', 4, ("matrix_diagonal_sums",),
         lambda g: _chk_diag([([[2, 0, 0], [0, 3, 0], [0, 0, 4]], (9, 3)), ([[1, 2, 3], [4, 5, 6], [7, 8, 9]], (15, 15))])),
        ('13-5-7', '實作題', 'process_testcases_cleanly 多測資獨立乾淨加總', 4, ("process_testcases_cleanly",),
         lambda g: _chk_multicase_clean()),
        ('13-5-7', '實作題', 'process_testcases_cleanly 空測資與邊界狀態隔離', 4, ("process_testcases_cleanly",),
         lambda g: _chk_multicase_edge()),
        ('13-5-8', '實作題', 'find_min_max_difference 全負數測資極值差計算', 4, ("find_min_max_difference",),
         lambda g: _chk_diff_neg()),
        ('13-5-8', '實作題', 'find_min_max_difference 單一元素與重複值回傳 0', 4, ("find_min_max_difference",),
         lambda g: _chk_diff_single()),
        ('13-5-9', '實作題', 'stress_test_validator 對拍全數通過判定 AC', 4, ("stress_test_validator",),
         lambda g: _chk_stress_ac()),
        ('13-5-9', '實作題', 'stress_test_validator 揪出相異反例精準報告 WA', 4, ("stress_test_validator",),
         lambda g: _chk_stress_wa()),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通邏輯除錯與對拍抓反例，考場遠離 WA 陷阱！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，差一邊界、浮點精度與狀態隔離都很扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目檢查邊界條件與初始化！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各演示與實作格是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 13-5：邏輯錯誤（Logic Error）排查與常見 WA 陷阱拆解 —— 自動評分報告")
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
        "unit": "13-5",
        "unit_title": "邏輯錯誤（Logic Error）排查與常見 WA 陷阱拆解",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_13_5.py",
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
auto_grade_unit_13_5()

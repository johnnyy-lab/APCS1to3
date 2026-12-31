# ==============================================================================
# 🧪 《PythAPCS123》單元 13-4：try-except 防禦性程式設計與 EOF 讀取結束優雅收尾 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_13_4.py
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
NOTEBOOK_FILE = "PythAPCS123_13-4_try_except_and_eof_handling.ipynb"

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


def auto_grade_unit_13_4(env=None):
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

    def _safe_call_inplace(fn, args=(), kwargs=None, max_steps=200000):
        kwargs = kwargs or {}
        old_stdin = sys.stdin
        sys.stdin = io.StringIO("")
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                return _run_with_step_limit(lambda: fn(*args, **kwargs), max_steps=max_steps)
        finally:
            sys.stdin = old_stdin

    def _call_stream_with_input_spy(fn, text_in, max_steps=200000):
        import builtins as _builtins
        orig_input = _builtins.input
        old_stdin = sys.stdin
        calls = 0
        eofs = 0

        def _spy_input(*args, **kwargs):
            nonlocal calls, eofs
            calls += 1
            try:
                return orig_input(*args, **kwargs)
            except EOFError:
                eofs += 1
                raise

        _builtins.input = _spy_input
        sys.stdin = io.StringIO("")
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                val = _run_with_step_limit(lambda: fn(text_in), max_steps=max_steps)
        finally:
            _builtins.input = orig_input
            sys.stdin = old_stdin
        return val, calls, eofs

    def _load_robust_with_int_spy(max_steps=200000):
        import builtins as _builtins
        cell = _latest_cell(
            cells,
            lambda c: "robust_batch_processor" in c["top_names"] and _is_not_test_cell(c),
            include_demo=True,
        )
        if cell is None:
            return None, None, None
        orig_int = _builtins.int
        empty_int_calls = [0]

        def _spy_int(*args, **kwargs):
            if args and isinstance(args[0], str) and args[0] == "":
                empty_int_calls[0] += 1
            return orig_int(*args, **kwargs)

        b_dict = dict(_builtins.__dict__)
        b_dict["int"] = _spy_int
        ns = {"__builtins__": b_dict}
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
        fn = ns.get("robust_batch_processor")
        fdef = None
        for stmt in cell["tree"].body:
            if isinstance(stmt, ast.FunctionDef) and stmt.name == "robust_batch_processor":
                fdef = _prune_dead_branches(stmt)
        if not callable(fn):
            return None, None, None
        return fn, fdef, empty_int_calls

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

    def _has_bare_except(fdef):
        if fdef is None:
            return False
        return any(isinstance(n, ast.ExceptHandler) and n.type is None for n in ast.walk(fdef))

    def _has_exc_handler(fdef, exc_name):
        if fdef is None:
            return False
        for n in ast.walk(fdef):
            if isinstance(n, ast.ExceptHandler) and n.type is not None:
                if isinstance(n.type, ast.Name) and n.type.id == exc_name:
                    return True
                if isinstance(n.type, ast.Tuple):
                    if any(isinstance(e, ast.Name) and e.id == exc_name for e in n.type.elts):
                        return True
        return False

    def _has_demo(pred):
        return _latest_cell(cells, pred, include_demo=True) is not None

    def _chk_sum_normal():
        fn, _ = _get_latest_func_and_ast("safe_sum_mixed_list")
        if fn is None:
            return False, "找不到已執行的 safe_sum_mixed_list 函式！"
        cases = [(["1", "2", "3"], 6), (["10", 20, "30", "-5"], 55)]
        try:
            for arr, exp in cases:
                got = _safe_call(fn, (arr,))
                if type(got) is not int or got != exp:
                    return False, f"safe_sum_mixed_list({arr}) 預期純整數 {exp}！"
        except BaseException:
            return False, "執行 safe_sum_mixed_list 時發生異常或逾時！"
        return True, "純數字與合法整數字串累加精準無誤！"

    def _chk_sum_skip():
        fn, _ = _get_latest_func_and_ast("safe_sum_mixed_list")
        if fn is None:
            return False, "找不到已執行的 safe_sum_mixed_list 函式！"
        cases = [
            (["10", "abc", "20"], 30),
            ([5, "15", None, "25", "3.14", []], 45),
        ]
        try:
            for arr, exp in cases:
                got = _safe_call(fn, (arr,))
                if type(got) is not int or got != exp:
                    return False, f"safe_sum_mixed_list({arr}) 預期 {exp}（請優雅跳過非整數項目）！"
        except BaseException:
            return False, "執行 safe_sum_mixed_list 時發生異常或逾時！"
        return True, "英文、None、浮點字串與容器皆優雅跳過不中斷！"

    def _chk_sum_empty():
        fn, _ = _get_latest_func_and_ast("safe_sum_mixed_list")
        if fn is None:
            return False, "找不到已執行的 safe_sum_mixed_list 函式！"
        try:
            r1 = _safe_call(fn, ([],))
            r2 = _safe_call(fn, (["x", "y", "z"],))
            r3 = _safe_call(fn, (["7", "3"],))
            if type(r1) is not int or r1 != 0 or type(r2) is not int or r2 != 0 or r3 != 10:
                return False, "空串列或全無效資料請回傳純整數 0！"
        except BaseException:
            return False, "執行 safe_sum_mixed_list 時發生異常或逾時！"
        return True, "空串列與全無效資料安全回傳 0！"

    def _chk_pfloat_ok():
        fn, _ = _get_latest_func_and_ast("parse_float_safely")
        if fn is None:
            return False, "找不到已執行的 parse_float_safely 函式！"
        cases = [
            (("12.5", 0.0), 12.5),
            (("-8.0", 0.0), -8.0),
            (("100", 0.0), 100.0),
            ((" 3.5 ", -1.0), 3.5),
        ]
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if type(got) is not float or abs(got - exp) > 1e-9:
                    return False, f"parse_float_safely{args} 預期浮點數 {exp}！"
        except BaseException:
            return False, "執行 parse_float_safely 時發生異常或逾時！"
        return True, "合法浮點與整數字串皆精準解析為 float！"

    def _chk_pfloat_bad():
        fn, _ = _get_latest_func_and_ast("parse_float_safely")
        if fn is None:
            return False, "找不到已執行的 parse_float_safely 函式！"
        try:
            if (
                _safe_call(fn, ("abc", 99.9)) != 99.9
                or _safe_call(fn, ("hello_world", -1.0)) != -1.0
                or _safe_call(fn, ("4.2", 99.9)) != 4.2
            ):
                return False, "格式錯誤時請回傳對應的 default_val！"
        except BaseException:
            return False, "執行 parse_float_safely 時發生異常或逾時！"
        return True, "格式錯誤文字精準捕捉並回傳指定預設值！"

    def _chk_pfloat_empty():
        fn, _ = _get_latest_func_and_ast("parse_float_safely")
        if fn is None:
            return False, "找不到已執行的 parse_float_safely 函式！"
        try:
            if (
                _safe_call(fn, ("", 0.0)) != 0.0
                or _safe_call(fn, ("", -2.5)) != -2.5
                or _safe_call(fn, ("   ", -5.5)) != -5.5
                or _safe_call(fn, ("2.5", 0.0)) != 2.5
            ):
                return False, "空字串與純空白字串請安全回傳對應的 default_val！"
        except BaseException:
            return False, "執行 parse_float_safely 時發生異常或逾時！"
        return True, "空字串與純空白極端輸入安全防禦！"

    def _chk_lookup_ok():
        fn, fdef = _get_latest_func_and_ast("safe_lookup_and_convert")
        if fn is None:
            return False, "找不到已執行的 safe_lookup_and_convert 函式！"
        if _has_bare_except(fdef):
            return False, "嚴禁使用裸露 except:，請分別精準捕捉 KeyError 與 ValueError！"
        try:
            m = {"a": "100", "c": "0", "neg": "-42"}
            r1 = _safe_call(fn, (m, "a"))
            r2 = _safe_call(fn, (m, "c"))
            r3 = _safe_call(fn, (m, "neg"))
            if type(r1) is not int or r1 != 100 or type(r2) is not int or r2 != 0 or type(r3) is not int or r3 != -42:
                return False, "合法鍵值查詢後請轉換並回傳純整數！"
        except BaseException:
            return False, "執行 safe_lookup_and_convert 時發生異常或逾時！"
        return True, "合法鍵值查詢並順利轉為純整數，且無裸露 except！"

    def _chk_lookup_key():
        fn, fdef = _get_latest_func_and_ast("safe_lookup_and_convert")
        if fn is None:
            return False, "找不到已執行的 safe_lookup_and_convert 函式！"
        if _has_bare_except(fdef):
            return False, "嚴禁使用裸露 except:，請精準捕捉 KeyError！"
        try:
            m = {"a": "100"}
            if _safe_call(fn, (m, "not_exist")) != "KEY_NOT_FOUND" or _safe_call(fn, (m, "a")) != 100:
                return False, "鍵值不存在時請精準捕捉 KeyError 並回傳 'KEY_NOT_FOUND'！"
        except BaseException:
            return False, "執行 safe_lookup_and_convert 時發生異常或逾時！"
        return True, "精準捕捉 KeyError 並回傳 'KEY_NOT_FOUND'！"

    def _chk_lookup_val():
        fn, fdef = _get_latest_func_and_ast("safe_lookup_and_convert")
        if fn is None:
            return False, "找不到已執行的 safe_lookup_and_convert 函式！"
        if _has_bare_except(fdef):
            return False, "嚴禁使用裸露 except:，請精準捕捉 ValueError！"
        try:
            m = {"a": "100", "bad": "invalid_num", "empty": "", "flt": "3.14"}
            if (
                _safe_call(fn, (m, "bad")) != "INVALID_NUMBER"
                or _safe_call(fn, (m, "empty")) != "INVALID_NUMBER"
                or _safe_call(fn, (m, "flt")) != "INVALID_NUMBER"
                or _safe_call(fn, (m, "not_exist")) != "KEY_NOT_FOUND"
                or _safe_call(fn, (m, "a")) != 100
            ):
                return False, "數值轉換失敗時請精準捕捉 ValueError 並回傳 'INVALID_NUMBER'！"
        except BaseException:
            return False, "執行 safe_lookup_and_convert 時發生異常或逾時！"
        return True, "精準捕捉 ValueError 並回傳 'INVALID_NUMBER'！"

    def _chk_stream_sum():
        fn, _ = _get_latest_func_and_ast("process_mock_stream")
        if fn is None:
            return False, "找不到已執行的 process_mock_stream 函式！"
        cases = [
            ("abc\ndef\n", 6, 3),
            ("12345\n", 5, 2),
            ("Hello\nAPCS\nPython\n", 15, 4),
            ("a b\nc\n", 4, 3),
        ]
        try:
            for text_in, exp, min_calls in cases:
                got, calls, eofs = _call_stream_with_input_spy(fn, text_in)
                if type(got) is not int or got != exp:
                    return False, f"串流 {text_in!r} 預期字元總數 {exp}（不計換行）！"
                if calls < min_calls or eofs < 1:
                    return False, "請透過 sys.stdin = io.StringIO(...) 搭配 input() 與 except EOFError 實際逐行讀取！"
        except BaseException:
            return False, "執行 process_mock_stream 時發生異常或逾時！"
        return True, "標準輸入串流逐行讀取並精準統計不含換行之字元數！"

    def _chk_stream_eof():
        fn, fdef = _get_latest_func_and_ast("process_mock_stream")
        if fn is None:
            return False, "找不到已執行的 process_mock_stream 函式！"
        if not _has_exc_handler(fdef, "EOFError"):
            return False, "請使用 try ... except EOFError: 優雅結束讀取迴圈！"
        try:
            for text_in, exp, min_calls in (
                ("a\nb\nc\nd\n", 4, 5),
                ("x\nyz", 3, 3),
                ("ab\n\ncd\n", 4, 4),
            ):
                got, calls, eofs = _call_stream_with_input_spy(fn, text_in)
                if got != exp or calls < min_calls or eofs < 1:
                    return False, "請透過 input() 讀取並實際捕捉 EOFError 結束迴圈，且正確統計字元數！"
        except BaseException:
            return False, "執行 process_mock_stream 時發生異常或逾時！"
        return True, "while True 搭配 try-except EOFError 順暢終止！"

    def _chk_stream_empty():
        fn, _ = _get_latest_func_and_ast("process_mock_stream")
        if fn is None:
            return False, "找不到已執行的 process_mock_stream 函式！"
        try:
            r1, c1, e1 = _call_stream_with_input_spy(fn, "")
            r2, c2, e2 = _call_stream_with_input_spy(fn, "\n\n")
            r3, c3, e3 = _call_stream_with_input_spy(fn, "hi\n")
            if (
                type(r1) is not int or r1 != 0 or c1 < 1 or e1 < 1
                or type(r2) is not int or r2 != 0 or c2 < 3 or e2 < 1
                or r3 != 2 or c3 < 2 or e3 < 1
            ):
                return False, "空串流或全空行串流請透過 input() 捕捉 EOFError 並安全回傳純整數 0！"
        except BaseException:
            return False, "執行 process_mock_stream 時發生異常或逾時！"
        return True, "空串流與空行極端邊界安全回傳 0！"

    def _chk_flag_ok():
        fn, _ = _get_latest_func_and_ast("calculate_with_flag")
        if fn is None:
            return False, "找不到已執行的 calculate_with_flag 函式！"
        try:
            for exp_val in ("APCS_PASS", 42, 0):
                container = [False]
                seen_true = []

                def _probe(v=exp_val, c=container, s=seen_true):
                    s.append(c[0])
                    return v

                got = _safe_call_inplace(fn, (container, _probe))
                if got != exp_val or seen_true != [True]:
                    return False, "請在呼叫 func() 前將 flag_container[0] 設為 True，並正確回傳 func() 結果！"
        except BaseException:
            return False, "執行 calculate_with_flag 時發生異常或逾時！"
        return True, "執行當下旗標確實為 True 且正確回傳 func() 結果！"

    def _chk_flag_err():
        fn, _ = _get_latest_func_and_ast("calculate_with_flag")
        if fn is None:
            return False, "找不到已執行的 calculate_with_flag 函式！"
        try:
            for exc_maker in (lambda: 1 / 0, lambda: int("bad")):
                container = [False]
                seen_true = []

                def _boom(em=exc_maker, c=container, s=seen_true):
                    s.append(c[0])
                    return em()

                got = _safe_call_inplace(fn, (container, _boom))
                if got is not None or seen_true != [True]:
                    return False, "func() 發生例外時請先維持執行中旗標為 True，並安全捕捉後回傳 None！"
        except BaseException:
            return False, "內部例外未被妥善捕捉回傳 None！"
        return True, "內部出錯時安全捕捉並回傳 None 且零崩潰！"

    def _chk_flag_finally():
        fn, fdef = _get_latest_func_and_ast("calculate_with_flag")
        if fn is None:
            return False, "找不到已執行的 calculate_with_flag 函式！"
        if fdef is None or not fdef.args.args:
            return False, "calculate_with_flag 必須接收 flag_container 與 func 兩個參數！"
        if _has_bare_except(fdef) or _has_exc_handler(fdef, "BaseException"):
            return False, "嚴禁使用裸露 except: 或 except BaseException: 攔截中止訊號，請僅捕捉一般 Exception！"
        flag_param = fdef.args.args[0].arg
        finally_ranges = []
        for n in ast.walk(fdef):
            if isinstance(n, ast.Try) and n.finalbody:
                non_pass = [s for s in n.finalbody if not isinstance(s, ast.Pass)]
                writes_flag = any(
                    isinstance(sub, ast.Assign)
                    and any(
                        isinstance(t, ast.Subscript)
                        and isinstance(t.value, ast.Name)
                        and t.value.id == flag_param
                        for t in sub.targets
                    )
                    for s in non_pass
                    for sub in ast.walk(s)
                )
                if non_pass and writes_flag:
                    line_nums = [
                        getattr(sub, "lineno", None)
                        for s in n.finalbody
                        for sub in ast.walk(s)
                        if getattr(sub, "lineno", None) is not None
                    ]
                    end_nums = [
                        getattr(sub, "end_lineno", None)
                        for s in n.finalbody
                        for sub in ast.walk(s)
                        if getattr(sub, "end_lineno", None) is not None
                    ]
                    if line_nums:
                        finally_ranges.append((min(line_nums), max(end_nums or line_nums)))
        if not finally_ranges:
            return False, "請在 finally 區塊中實作將旗標容器（flag_container[0]）還原為 False（不可只寫其他賦值或 pass）！"

        class _FlagList(list):
            def __init__(self, init):
                super().__init__(init)
                self.reset_in_finally = 0
                self.reset_outside = 0

            def __setitem__(self, idx, val):
                if val is False:
                    ln = sys._getframe(1).f_lineno
                    if any(lo <= ln <= hi for lo, hi in finally_ranges):
                        self.reset_in_finally += 1
                    else:
                        self.reset_outside += 1
                super().__setitem__(idx, val)

        try:
            c1 = _FlagList([False])
            s1 = []
            r1 = _safe_call_inplace(fn, (c1, lambda: (s1.append(c1[0]), 42)[1]))
            c2 = _FlagList([False])
            s2 = []

            def _crash():
                s2.append(c2[0])
                return int("crash")

            r2 = _safe_call_inplace(fn, (c2, _crash))

            class _ProbeAbort(BaseException):
                pass

            c3 = _FlagList([False])
            s3 = []
            aborted_propagated = False

            def _abort():
                s3.append(c3[0])
                raise _ProbeAbort()

            try:
                _safe_call_inplace(fn, (c3, _abort))
            except _ProbeAbort:
                aborted_propagated = True

            if (
                r1 != 42 or s1 != [True] or c1[0] is not False
                or c1.reset_in_finally < 1 or c1.reset_outside > 0
                or r2 is not None or s2 != [True] or c2[0] is not False
                or c2.reset_in_finally < 1 or c2.reset_outside > 0
                or not aborted_propagated or s3 != [True] or c3[0] is not False
                or c3.reset_in_finally < 1 or c3.reset_outside > 0
            ):
                return False, "無論成功或出錯（含 BaseException 穿透），都必須在 finally 區塊內將旗標容器還原為 False（不可於 try 外還原或吞掉 BaseException）！"
        except BaseException:
            return False, "執行 calculate_with_flag 時發生異常或逾時！"
        return True, "成功、例外與穿透中止三路徑皆透過 finally 保證旗標狀態復原為 False！"

    def _has_if_and_try_in_loop(fdef):
        if fdef is None:
            return False, False
        has_if = False
        has_try = False
        for node in ast.walk(fdef):
            if isinstance(node, (ast.For, ast.While)):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.If):
                        has_if = True
                    if isinstance(sub, ast.Try):
                        has_try = True
        return has_if, has_try

    def _chk_batch_ok():
        fn, fdef = _get_latest_func_and_ast("robust_batch_processor")
        if fn is None:
            return False, "找不到已執行的 robust_batch_processor 函式！"
        if _has_bare_except(fdef):
            return False, "嚴禁使用裸露 except:，請精準捕捉 ValueError！"
        try:
            r1 = _safe_call(fn, (["1", "2", "3"],))
            r2 = _safe_call(fn, (["10", "-5", "20"],))
            if type(r1) is not int or r1 != 6 or type(r2) is not int or r2 != 25:
                return False, "合法數字字串批次累加總和不符！"
        except BaseException:
            return False, "執行 robust_batch_processor 時發生異常或逾時！"
        return True, "合法數值字串批次處理累加完全正確！"

    def _chk_batch_empty_str():
        fn, fdef, empty_calls = _load_robust_with_int_spy()
        if fn is None:
            return False, "找不到已執行的 robust_batch_processor 函式！"
        if _has_bare_except(fdef):
            return False, "嚴禁使用裸露 except:，請精準捕捉 ValueError！"
        has_if, _ = _has_if_and_try_in_loop(fdef)
        if not has_if:
            return False, "請在迴圈內使用 if 條件式提前略過空字串！"
        try:
            empty_calls[0] = 0
            r1 = _safe_call(fn, (["", "", ""],))
            r2 = _safe_call(fn, (["10", "", "", "20"],))
            if r1 != 0 or r2 != 30:
                return False, "空字串未能被妥善略過！"
            if empty_calls[0] > 0:
                return False, "偵測到空字串被直接傳入 int()，請先以 if 條件式提前略過（不可靠例外吞掉）！"
        except BaseException:
            return False, "執行 robust_batch_processor 時發生異常或逾時！"
        return True, "迴圈內成功以 if 條件式提前過濾空字串（int('') 呼叫 0 次）！"

    def _chk_batch_invalid():
        fn, fdef, empty_calls = _load_robust_with_int_spy()
        if fn is None:
            return False, "找不到已執行的 robust_batch_processor 函式！"
        if _has_bare_except(fdef):
            return False, "嚴禁使用裸露 except:，請精準捕捉 ValueError！"
        has_if, has_try = _has_if_and_try_in_loop(fdef)
        if not has_if or not has_try:
            return False, "請在迴圈內同時使用 if 過濾空字串與 try-except 捕捉無效格式轉換例外！"
        try:
            empty_calls[0] = 0
            if (
                _safe_call(fn, (["10", "abc", "", "20", "3.5"],)) != 30
                or _safe_call(fn, ([],)) != 0
                or _safe_call(fn, (["bad", ""],)) != 0
            ):
                return False, "混合無效格式或空清單處理有誤！"
            if empty_calls[0] > 0:
                return False, "偵測到空字串被傳入 int()，請先以 if 提前略過再進入 try-except！"
        except BaseException:
            return False, "執行 robust_batch_processor 時發生異常或逾時！"
        return True, "雙軌防禦（if 提前過濾空字串＋精準 try-except）完全通過！"

    # v2 新制配分（第 13 章）：範例（演示）25 + 實作 75 = 100
    test_cases = [
        # 演示範例區 (5+4+4+4+4+4 = 25 分)
        ('13-4-1', '範例題', '執行演示：裸奔崩潰 vs 優雅降級攔截', 5, (),
         lambda g: (
             (True, "已執行 13-4-1 演示：體會防禦性程式設計的優雅降級！")
             if _has_demo(lambda c: "fragile_conversion" in c["top_names"] and "robust_conversion" in c["top_names"])
             else (False, "請先點擊 13-4-1 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-4-2', '範例題', '執行演示：try-except 垂直跳躍流程圖解', 4, ("demo_flow_jump",),
         lambda g: (
             (True, "已執行 13-4-2 演示：看懂例外發生當下的流程跳轉！")
             if _has_demo(lambda c: "demo_flow_jump" in c["top_names"])
             else (False, "請先點擊 13-4-2 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-4-3', '範例題', '執行演示：裸露 except 吞錯 vs 精準捕捉', 4, (),
         lambda g: (
             (True, "已執行 13-4-3 演示：牢記嚴禁濫用裸露 except:！")
             if _has_demo(lambda c: "dangerous_calculator" in c["top_names"] and "safe_calculator" in c["top_names"])
             else (False, "請先點擊 13-4-3 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-4-4', '範例題', '執行演示：APCS 未知行數 EOF 讀取模板', 4, ("demo_mck", "demo_cc134", "demo_ts134"),
         lambda g: (
             (True, "已執行 13-4-4 演示：掌握 while True + except EOFError 模板！")
             if _has_demo(lambda c: "demo_mck" in c["top_names"] and "demo_cc134" in c["top_names"] and "demo_ts134" in c["top_names"])
             else (False, "請先點擊 13-4-4 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-4-5', '範例題', '執行演示：try-except-else-finally 全家福流程', 4, (),
         lambda g: (
             (True, "已執行 13-4-5 演示：區分 else 與 finally 的執行時機！")
             if _has_demo(lambda c: "full_suite_demo" in c["top_names"])
             else (False, "請先點擊 13-4-5 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-4-6', '範例題', '執行演示：高頻例外代價 vs if 條件檢查', 4, ("demo_rpt", "demo_cn134", "demo_cb"),
         lambda g: (
             (True, "已執行 13-4-6 演示：學會可預期的狀況先用 if 防守！")
             if _has_demo(lambda c: "demo_rpt" in c["top_names"] and "demo_cn134" in c["top_names"] and "demo_cb" in c["top_names"])
             else (False, "請先點擊 13-4-6 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),

        # 實作區 (12+12+13+13+13+12 = 75 分)
        ('13-4-1', '實作題', 'safe_sum_mixed_list 純數字字串正確累加', 4, ("safe_sum_mixed_list",),
         lambda g: _chk_sum_normal()),
        ('13-4-1', '實作題', 'safe_sum_mixed_list 混入非整數安全跳過防禦', 4, ("safe_sum_mixed_list",),
         lambda g: _chk_sum_skip()),
        ('13-4-1', '實作題', 'safe_sum_mixed_list 空串列與全無效資料回傳 0', 4, ("safe_sum_mixed_list",),
         lambda g: _chk_sum_empty()),
        ('13-4-2', '實作題', 'parse_float_safely 合法正負浮點數解析', 4, ("parse_float_safely",),
         lambda g: _chk_pfloat_ok()),
        ('13-4-2', '實作題', 'parse_float_safely 格式錯誤精準捕捉回傳預設值', 4, ("parse_float_safely",),
         lambda g: _chk_pfloat_bad()),
        ('13-4-2', '實作題', 'parse_float_safely 空字串極端測資防禦', 4, ("parse_float_safely",),
         lambda g: _chk_pfloat_empty()),
        ('13-4-3', '實作題', 'safe_lookup_and_convert 正常鍵值查詢與整數轉換', 4, ("safe_lookup_and_convert",),
         lambda g: _chk_lookup_ok()),
        ('13-4-3', '實作題', 'safe_lookup_and_convert 捕獲 KeyError 回傳 KEY_NOT_FOUND', 4, ("safe_lookup_and_convert",),
         lambda g: _chk_lookup_key()),
        ('13-4-3', '實作題', 'safe_lookup_and_convert 捕獲 ValueError 回傳 INVALID_NUMBER', 5, ("safe_lookup_and_convert",),
         lambda g: _chk_lookup_val()),
        ('13-4-4', '實作題', 'process_mock_stream 多行串流逐行讀取與字元累加', 4, ("process_mock_stream",),
         lambda g: _chk_stream_sum()),
        ('13-4-4', '實作題', 'process_mock_stream 精準捕捉 EOFError 優雅結束', 4, ("process_mock_stream",),
         lambda g: _chk_stream_eof()),
        ('13-4-4', '實作題', 'process_mock_stream 空串流與極端邊界安全回傳 0', 5, ("process_mock_stream",),
         lambda g: _chk_stream_empty()),
        ('13-4-5', '實作題', 'calculate_with_flag 成功調用回傳正確運算值', 4, ("calculate_with_flag",),
         lambda g: _chk_flag_ok()),
        ('13-4-5', '實作題', 'calculate_with_flag 出錯時安全回傳 None 且不崩潰', 4, ("calculate_with_flag",),
         lambda g: _chk_flag_err()),
        ('13-4-5', '實作題', 'calculate_with_flag 利用 finally 保證旗標狀態復原', 5, ("calculate_with_flag",),
         lambda g: _chk_flag_finally()),
        ('13-4-6', '實作題', 'robust_batch_processor 正常數字字串累加', 4, ("robust_batch_processor",),
         lambda g: _chk_batch_ok()),
        ('13-4-6', '實作題', 'robust_batch_processor if 條件式提前過濾空字串', 4, ("robust_batch_processor",),
         lambda g: _chk_batch_empty_str()),
        ('13-4-6', '實作題', 'robust_batch_processor try-except 容錯無效格式與空清單', 4, ("robust_batch_processor",),
         lambda g: _chk_batch_invalid()),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 try-except 例外分流與 EOF 優雅收尾，防禦無懈可擊！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，例外捕捉與資源復原觀念非常扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目再檢查精準例外與 finally！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各演示與實作格是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 13-4：try-except 防禦性程式設計與 EOF 讀取結束優雅收尾 —— 自動評分報告")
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
        "unit": "13-4",
        "unit_title": "try-except 防禦性程式設計與 EOF 讀取結束優雅收尾",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_13_4.py",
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
auto_grade_unit_13_4()

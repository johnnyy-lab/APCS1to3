# ==============================================================================
# 🧪 《PythAPCS123》單元 13-3：執行時期錯誤（Runtime Error, RE）常見排行榜與崩潰防禦 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_13_3.py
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
NOTEBOOK_FILE = "PythAPCS123_13-3_runtime_errors_ranking_and_defense.ipynb"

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


def auto_grade_unit_13_3(env=None):
    import copy
    import io
    import math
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

    def _has_demo(pred):
        return _latest_cell(cells, pred, include_demo=True) is not None

    def _chk_sed_ok():
        fn = _get_latest_func("safe_execute_and_diagnose")
        if fn is None:
            return False, "找不到已執行的 safe_execute_and_diagnose 函式！"
        try:
            if (
                _safe_call(fn, (lambda x: x + 10, 5)) != ("SUCCESS", 15)
                or _safe_call(fn, (lambda a, b: a * b, 3, 4)) != ("SUCCESS", 12)
                or _safe_call(fn, (lambda: 0,)) != ("SUCCESS", 0)
                or _safe_call(fn, (lambda: None,)) != ("SUCCESS", None)
                or _safe_call(fn, (lambda: 1 / 0,))[0] == "SUCCESS"
            ):
                return False, "正常執行時請回傳 ('SUCCESS', 回傳值)！"
        except BaseException:
            return False, "執行 safe_execute_and_diagnose 時發生異常或逾時！"
        return True, "安全執行成功並精準回傳 ('SUCCESS', 回傳值)！"

    def _chk_sed_re():
        fn = _get_latest_func("safe_execute_and_diagnose")
        if fn is None:
            return False, "找不到已執行的 safe_execute_and_diagnose 函式！"
        try:
            r1 = _safe_call(fn, (lambda a, b: a / b, 10, 0))
            r2 = _safe_call(fn, (lambda lst, i: lst[i], [1, 2], 99))
            r3 = _safe_call(fn, (lambda s: int(s), "not_a_number"))
            r4 = _safe_call(fn, (lambda d, k: d[k], {}, "missing"))
            r5 = _safe_call(fn, (lambda: "a" + 1,))
            r_ok = _safe_call(fn, (lambda: 7,))
            if (
                r1 != ("RE", "ZeroDivisionError")
                or r2 != ("RE", "IndexError")
                or r3 != ("RE", "ValueError")
                or r4 != ("RE", "KeyError")
                or r5 != ("RE", "TypeError")
                or r_ok != ("SUCCESS", 7)
            ):
                return False, "發生例外時請回傳 ('RE', type(e).__name__)！"
        except BaseException:
            return False, "執行 safe_execute_and_diagnose 時發生異常或逾時！"
        return True, "各類例外皆精準捕獲並回傳 ('RE', 例外型別名稱)！"

    def _chk_safe_get():
        fn = _get_latest_func("safe_get")
        if fn is None:
            return False, "找不到已執行的 safe_get 函式！"
        try:
            base = [10, 20, 30]
            if (
                _safe_call(fn, (base, 0)) != 10
                or _safe_call(fn, (base, 2)) != 30
                or _safe_call(fn, (base, 3)) is not None
                or _safe_call(fn, (base, -1)) != 30
                or _safe_call(fn, (base, -3)) != 10
                or _safe_call(fn, (base, -4, 999)) != 999
                or _safe_call(fn, (base, 9, 0)) != 0
                or _safe_call(fn, (base, 9, "")) != ""
                or _safe_call(fn, (base, 9, False)) is not False
                or _safe_call(fn, ([], 0, "EMPTY")) != "EMPTY"
            ):
                return False, "safe_get 正負索引、越界或自訂 default 回傳不符！"
        except BaseException:
            return False, "執行 safe_get 時發生異常或逾時！"
        return True, "正負索引與越界預設值防禦 100% 正確！"

    def _chk_adj_diffs():
        fn = _get_latest_func("safe_adjacent_diffs")
        if fn is None:
            return False, "找不到已執行的 safe_adjacent_diffs 函式！"
        try:
            if (
                _safe_call(fn, ([10, 20, 35],)) != [10, 15]
                or _safe_call(fn, ([5, 2, 2, 9],)) != [-3, 0, 7]
                or _safe_call(fn, ([5],)) != []
                or _safe_call(fn, ([],)) != []
            ):
                return False, "相鄰差值計算或長度不足 2 之空串列防禦有誤！"
        except BaseException:
            return False, "執行 safe_adjacent_diffs 時發生異常或逾時！"
        return True, "相鄰差值計算精準且邊界零越界！"

    def _chk_parse_int():
        fn = _get_latest_func("safe_parse_int")
        if fn is None:
            return False, "找不到已執行的 safe_parse_int 函式！"
        cases = [
            (("100",), 100),
            (("  -50  ",), -50),
            (("3.99",), 3),
            (("-2.7",), -2),
            (("0",), 0),
            (("invalid", 0), 0),
            (("", -999), -999),
            (("12a", 7), 7),
        ]
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if type(got) is not int or got != exp:
                    return False, f"safe_parse_int{args} 預期純整數 {exp}！"
        except BaseException:
            return False, "執行 safe_parse_int 時發生異常或逾時！"
        return True, "整數、空白、浮點字串與非法輸入剖析全數正確！"

    def _chk_find_index():
        fn = _get_latest_func("safe_find_index")
        if fn is None:
            return False, "找不到已執行的 safe_find_index 函式！"
        cases = [
            ((["apple", "banana"], "apple"), 0),
            ((["apple", "banana"], "banana"), 1),
            (([3, 7, 3, 9], 3), 0),
            ((["apple", "banana"], "cherry"), -1),
            (([], "apple"), -1),
        ]
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if type(got) is not int or got != exp:
                    return False, f"safe_find_index{args} 預期純整數 {exp}！"
        except BaseException:
            return False, "執行 safe_find_index 時發生異常或逾時！"
        return True, "元素首次索引查找正確，查無元素安全回傳 -1！"

    def _chk_freq():
        fn = _get_latest_func("safe_count_frequencies")
        if fn is None:
            return False, "找不到已執行的 safe_count_frequencies 函式！"
        try:
            r1 = _safe_call(fn, (["a", "b", "a", "c", "b", "a"],))
            r2 = _safe_call(fn, (["x", "x"],))
            r3 = _safe_call(fn, ([],))
            if (
                type(r1) is not dict or r1 != {"a": 3, "b": 2, "c": 1}
                or type(r2) is not dict or r2 != {"x": 2}
                or type(r3) is not dict or r3 != {}
            ):
                return False, "字頻統計必須回傳一般 dict 且正確累加各詞頻！"
        except BaseException:
            return False, "執行 safe_count_frequencies 時發生異常或逾時！"
        return True, "字頻統計安全累加，完全免疫 KeyError！"

    def _chk_query_user():
        fn = _get_latest_func("safe_query_user")
        if fn is None:
            return False, "找不到已執行的 safe_query_user 函式！"
        try:
            db = {"alice": "manager", "bob": "staff"}
            snap = dict(db)
            if (
                _safe_call_inplace(fn, (db, "alice")) != "manager"
                or _safe_call_inplace(fn, (db, "nobody")) != "guest"
                or _safe_call_inplace(fn, (db, "nobody", "anon")) != "anon"
                or _safe_call_inplace(fn, ({}, "x", "none")) != "none"
                or db != snap
            ):
                return False, "safe_query_user 查詢或預設值有誤，或意外修改了原字典！"
        except BaseException:
            return False, "執行 safe_query_user 時發生異常或逾時！"
        return True, "字典安全查詢正確且原字典未受污染！"

    def _chk_safe_div():
        fn = _get_latest_func("safe_divide")
        if fn is None:
            return False, "找不到已執行的 safe_divide 函式！"
        try:
            if (
                abs(_safe_call(fn, (15, 3)) - 5.0) > 1e-9
                or abs(_safe_call(fn, (7, 2)) - 3.5) > 1e-9
                or abs(_safe_call(fn, (-9, 2)) - (-4.5)) > 1e-9
                or _safe_call(fn, (10, 0)) != 0.0
                or _safe_call(fn, (10, 0.0, -1.0)) != -1.0
            ):
                return False, "safe_divide 正常運算或除以零 default 防禦有誤！"
        except BaseException:
            return False, "執行 safe_divide 時發生異常或逾時！"
        return True, "安全除法運算與除以零防禦完全正確！"

    def _chk_safe_mod():
        fn = _get_latest_func("safe_modulo")
        if fn is None:
            return False, "找不到已執行的 safe_modulo 函式！"
        try:
            if (
                _safe_call(fn, (17, 5)) != 2
                or _safe_call(fn, (10, 5)) != 0
                or _safe_call(fn, (9, 4)) != 1
                or _safe_call(fn, (10, 0)) != -1
                or _safe_call(fn, (10, 0, 999)) != 999
            ):
                return False, "safe_modulo 正常取餘或除數為零 default 防禦有誤！"
        except BaseException:
            return False, "執行 safe_modulo 時發生異常或逾時！"
        return True, "安全模除運算與除數為零防禦完全正確！"

    def _chk_fmt_kv():
        fn = _get_latest_func("safe_format_key_value")
        if fn is None:
            return False, "找不到已執行的 safe_format_key_value 函式！"
        try:
            if (
                _safe_call(fn, ("age", 18)) != "age = 18"
                or _safe_call(fn, ("pi", 3.5)) != "pi = 3.5"
                or _safe_call(fn, ("flag", True)) != "flag = True"
                or _safe_call(fn, ("item", None)) != "item = None"
                or _safe_call(fn, ("k", "v")) != "k = v"
            ):
                return False, "safe_format_key_value 請回傳 'key = val' 字串並支援所有型態！"
        except BaseException:
            return False, "執行 safe_format_key_value 時發生異常或逾時！"
        return True, "異質型態字串拼接格式化完全安全！"

    def _chk_safe_sort():
        fn = _get_latest_func("safe_sort_numbers")
        if fn is None:
            return False, "找不到已執行的 safe_sort_numbers 函式！"
        try:
            for sample_arr in ([9, 3, 7], [-2, 5, 0, 5, -9], []):
                snap = list(sample_arr)
                got = _safe_call_inplace(fn, (sample_arr,))
                if type(got) is not list or got != sorted(snap) or sample_arr != snap or got is sample_arr:
                    return False, "safe_sort_numbers 必須回傳排序後的新串列，不可破壞或直接回傳原串列！"
        except BaseException:
            return False, "執行 safe_sort_numbers 時發生異常或逾時！"
        return True, "回傳升序排序新串列且原串列完整保留！"

    def _chk_fact():
        fn = _get_latest_func("safe_factorial")
        if fn is None:
            return False, "找不到已執行的 safe_factorial 函式！"
        try:
            big_exp = math.factorial(1200)
            for num_k, exp in ((0, 1), (1, 1), (5, 120), (6, 720), (10, 3628800), (1200, big_exp)):
                got = _safe_call(fn, (num_k,), max_steps=200000)
                if type(got) is not int or got != exp:
                    return False, f"safe_factorial({num_k}) 結果不符或發生爆棧！"
        except BaseException:
            return False, "safe_factorial 執行失敗或發生 RecursionError／逾時（請用迴圈迭代）！"
        return True, "大數階乘迭代實作抗爆棧，1200! 完全精準！"

    def _chk_fib():
        fn = _get_latest_func("safe_fibonacci")
        if fn is None:
            return False, "找不到已執行的 safe_fibonacci 函式！"
        cases = (
            (0, 0),
            (1, 1),
            (2, 1),
            (7, 13),
            (10, 55),
            (100, 354224848179261915075),
            (200, 280571172992510140037611932413038677189525),
        )
        try:
            for num_k, exp in cases:
                got = _safe_call(fn, (num_k,), max_steps=200000)
                if type(got) is not int or got != exp:
                    return False, f"safe_fibonacci({num_k}) 結果不符或型態錯誤！"
        except BaseException:
            return False, "safe_fibonacci 執行失敗或超時（請用迭代實作）！"
        return True, "費氏數列迭代實作精準無誤，免疫爆棧與超時！"

    def _chk_app_cat():
        fn = _get_latest_func("safe_append_or_concat")
        if fn is None:
            return False, "找不到已執行的 safe_append_or_concat 函式！"
        try:
            lst = [10, 20]
            r1 = _safe_call_inplace(fn, (lst, 30))
            r2 = _safe_call(fn, ("Hello", " World"))
            r3 = _safe_call(fn, ("Num: ", 42))
            r4 = _safe_call(fn, ("X: ", None))
            if (
                r1 != [10, 20, 30]
                or r2 != "Hello World"
                or r3 != "Num: 42"
                or r4 != "X: None"
                or _safe_call(fn, ({"a": 1}, "b")) is not None
                or _safe_call(fn, (123, 4)) is not None
                or _safe_call(fn, ((1, 2), 3)) is not None
                or _safe_call(fn, ({1, 2}, 3)) is not None
            ):
                return False, "safe_append_or_concat 型態分支處理或不支援型態回傳 None 有誤！"
        except BaseException:
            return False, "執行 safe_append_or_concat 時發生異常或逾時！"
        return True, "list／str／不支援型態分支防禦完全正確，免疫 AttributeError！"

    def _chk_accum():
        fn = _get_latest_func("safe_accumulator")
        if fn is None:
            return False, "找不到已執行的 safe_accumulator 函式！"
        try:
            r1 = _safe_call(fn, ([1, 2, 3, 4],))
            r2 = _safe_call(fn, ([1, 2, 3, 4], 5))
            r3 = _safe_call(fn, ([], 100))
            r4 = _safe_call(fn, ([-5, 2, 1], 0))
            r5 = _safe_call(fn, ([10],))
            if (
                type(r1) is not int or r1 != 10
                or type(r2) is not int or r2 != 15
                or type(r3) is not int or r3 != 100
                or type(r4) is not int or r4 != -2
                or type(r5) is not int or r5 != 10
            ):
                return False, "safe_accumulator 累加結果不符，請確認未依賴全域變數！"
        except BaseException:
            return False, "執行 safe_accumulator 時發生異常或逾時！"
        return True, "純區域變數累加精準且無全域副作用！"

    def _chk_pipe_dirty():
        fn = _get_latest_func("bulletproof_data_pipeline")
        if fn is None:
            return False, "找不到已執行的 bulletproof_data_pipeline 函式！"
        d1 = ["A,15,80", "B,16,90", "C,invalid,100", "D,15,invalid", "E,15", "   ", "F,17,100"]
        d2 = [" Tom , 14 , 80 ", "Amy,15,80", "Ben,16,81", "Bad,15,99,extra", "NoComma", "X,9.5,100"]
        try:
            g1 = _safe_call(fn, (d1,))
            g2 = _safe_call(fn, (d2,))
            if (
                type(g1) is not dict
                or type(g1.get("valid_count")) is not int or g1.get("valid_count") != 3
                or type(g1.get("average_score")) is not float or abs(g1.get("average_score") - 90.0) > 1e-9
                or type(g1.get("max_score")) is not int or g1.get("max_score") != 100
            ):
                return False, "第一組髒資料清洗指標不符預期（valid_count/average_score/max_score）！"
            if (
                type(g2) is not dict
                or type(g2.get("valid_count")) is not int or g2.get("valid_count") != 3
                or type(g2.get("average_score")) is not float or abs(g2.get("average_score") - 80.3) > 1e-9
                or type(g2.get("max_score")) is not int or g2.get("max_score") != 81
            ):
                return False, "第二組髒資料（含小數四捨五入至 1 位、多欄、空白）清洗指標不符！"
        except BaseException:
            return False, "執行 bulletproof_data_pipeline 時發生異常或逾時！"
        return True, "多組髒資料清洗指標與型態完全精準！"

    def _chk_pipe_empty():
        fn = _get_latest_func("bulletproof_data_pipeline")
        if fn is None:
            return False, "找不到已執行的 bulletproof_data_pipeline 函式！"
        expected = {"valid_count": 0, "average_score": 0.0, "max_score": 0}
        try:
            r_empty = _safe_call(fn, ([],))
            r_trash = _safe_call(fn, (["garbage", ",,,", "a,b,c", "   ", "x,10,90,extra"],))
            r_valid = _safe_call(fn, (["A,15,75"],))
            if (
                r_empty != expected
                or type(r_empty.get("average_score")) is not float
                or r_trash != expected
                or type(r_trash.get("average_score")) is not float
                or r_valid.get("valid_count") != 1
            ):
                return False, "空串列或全垃圾資料請安全回傳 {'valid_count': 0, 'average_score': 0.0, 'max_score': 0}！"
        except BaseException:
            return False, "面對空串列或全垃圾資料時發生崩潰或異常！"
        return True, "空輸入與全垃圾極端資料安全防禦，零崩潰達成！"

    # v2 新制配分（第 13 章）：範例（演示）25 + 實作 75 = 100
    test_cases = [
        # 演示範例區 (3+3+3+3+3+3+3+2+2 = 25 分)
        ('13-3-1', '範例題', '執行演示：例外冒泡與 Traceback 呼叫堆疊', 3, ("demo_o133",),
         lambda g: (
             (True, "已執行 13-3-1 演示：看懂 Call Stack 冒泡與 Traceback 閱讀順序！")
             if _has_demo(lambda c: "demo_level_one" in c["top_names"] and "demo_o133" in c["top_names"])
             else (False, "請先點擊 13-3-1 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-3-2', '範例題', '執行演示：IndexError 越界地雷與安全切片', 3, ("demo_ns133", "demo_elst", "demo_ssl"),
         lambda g: (
             (True, "已執行 13-3-2 演示：掌握索引越界成因與安全切片防禦！")
             if _has_demo(lambda c: "demo_ns133" in c["top_names"] and "demo_ssl" in c["top_names"])
             else (False, "請先點擊 13-3-2 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-3-3', '範例題', '執行演示：ValueError 轉型、解包與查找陷阱', 3, ("demo_tltr", "demo_tin", "demo_cols", "demo_tg133"),
         lambda g: (
             (True, "已執行 13-3-3 演示：認識三大 ValueError 翻車現場！")
             if _has_demo(lambda c: "demo_tltr" in c["top_names"] and "demo_cols" in c["top_names"])
             else (False, "請先點擊 13-3-3 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-3-4', '範例題', '執行演示：KeyError、discard 與 defaultdict', 3, ("demo_sc133", "demo_wr133", "demo_mset", "demo_chr", "demo_sfc"),
         lambda g: (
             (True, "已執行 13-3-4 演示：學會用 get / discard / defaultdict 抗 KeyError！")
             if _has_demo(lambda c: "demo_sc133" in c["top_names"] and "demo_sfc" in c["top_names"])
             else (False, "請先點擊 13-3-4 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-3-5', '範例題', '執行演示：ZeroDivisionError 與空資料集防禦', 3, ("demo_opr",),
         lambda g: (
             (True, "已執行 13-3-5 演示：記住 /、//、% 前必查分母與空串列！")
             if _has_demo(lambda c: "demo_opr" in c["top_names"] and "calculate_average_safe" in c["top_names"])
             else (False, "請先點擊 13-3-5 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-3-6', '範例題', '執行演示：TypeError 與 NoneType 排序陷阱', 3, ("demo_a133", "demo_rd133", "demo_cd133"),
         lambda g: (
             (True, "已執行 13-3-6 演示：避開 nums = nums.sort() 的 NoneType 陷阱！")
             if _has_demo(lambda c: "demo_a133" in c["top_names"] and "demo_cd133" in c["top_names"])
             else (False, "請先點擊 13-3-6 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-3-7', '範例題', '執行演示：RecursionError 爆棧與迭代替代', 3, ("demo_sans",),
         lambda g: (
             (True, "已執行 13-3-7 演示：見證大深度遞迴爆棧與迭代抗爆棧！")
             if _has_demo(lambda c: "iterative_sum" in c["top_names"] and "demo_sans" in c["top_names"])
             else (False, "請先點擊 13-3-7 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-3-8', '範例題', '執行演示：AttributeError 與 UnboundLocalError', 2, ("demo_tsr", "demo_tl133", "demo_sc7b"),
         lambda g: (
             (True, "已執行 13-3-8 演示：理解方法錯配與區域作用域陷阱！")
             if _has_demo(lambda c: "demo_tsr" in c["top_names"] and "demo_sc7b" in c["top_names"])
             else (False, "請先點擊 13-3-8 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-3-9', '範例題', '執行演示：考場綜合 RE 排查與安全重構全流程', 2, ("demo_bgr", "demo_avg133", "demo_best133"),
         lambda g: (
             (True, "已執行 13-3-9 演示：掌握考場 7 大 RE 綜合防禦流程！")
             if _has_demo(lambda c: "process_competition_scores_bulletproof" in c["top_names"] and "demo_bgr" in c["top_names"])
             else (False, "請先點擊 13-3-9 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),

        # 實作區 (8+8+8+8+8+8+9+9+9 = 75 分)
        ('13-3-1', '實作題', "安全執行成功回傳 ('SUCCESS', 回傳值)", 4, ("safe_execute_and_diagnose",),
         lambda g: _chk_sed_ok()),
        ('13-3-1', '實作題', "精準捕獲中途例外回傳 ('RE', 例外型別)", 4, ("safe_execute_and_diagnose",),
         lambda g: _chk_sed_re()),
        ('13-3-2', '實作題', 'safe_get 支援正負索引與越界 default 防禦', 4, ("safe_get",),
         lambda g: _chk_safe_get()),
        ('13-3-2', '實作題', 'safe_adjacent_diffs 相鄰差值與邊界安全防禦', 4, ("safe_adjacent_diffs",),
         lambda g: _chk_adj_diffs()),
        ('13-3-3', '實作題', 'safe_parse_int 整數/浮點字串安全剖析', 4, ("safe_parse_int",),
         lambda g: _chk_parse_int()),
        ('13-3-3', '實作題', 'safe_find_index 元素索引查找與安全回傳 -1', 4, ("safe_find_index",),
         lambda g: _chk_find_index()),
        ('13-3-4', '實作題', 'safe_count_frequencies 字頻統計抗 KeyError', 4, ("safe_count_frequencies",),
         lambda g: _chk_freq()),
        ('13-3-4', '實作題', 'safe_query_user 字典安全查詢且不污染原字典', 4, ("safe_query_user",),
         lambda g: _chk_query_user()),
        ('13-3-5', '實作題', 'safe_divide 正常除法與除以零安全回傳', 4, ("safe_divide",),
         lambda g: _chk_safe_div()),
        ('13-3-5', '實作題', 'safe_modulo 正常取模與模除零安全防禦', 4, ("safe_modulo",),
         lambda g: _chk_safe_mod()),
        ('13-3-6', '實作題', 'safe_format_key_value 異質型態安全字串格式化', 4, ("safe_format_key_value",),
         lambda g: _chk_fmt_kv()),
        ('13-3-6', '實作題', 'safe_sort_numbers 升序排序且不污染原串列', 4, ("safe_sort_numbers",),
         lambda g: _chk_safe_sort()),
        ('13-3-7', '實作題', 'safe_factorial 大數階乘迭代實作抗爆棧', 4, ("safe_factorial",),
         lambda g: _chk_fact()),
        ('13-3-7', '實作題', 'safe_fibonacci 費氏數列迭代防禦堆疊溢出', 5, ("safe_fibonacci",),
         lambda g: _chk_fib()),
        ('13-3-8', '實作題', 'safe_append_or_concat 串列與字串型態分支防禦', 4, ("safe_append_or_concat",),
         lambda g: _chk_app_cat()),
        ('13-3-8', '實作題', 'safe_accumulator 純區域變數累加杜絕作用域污染', 5, ("safe_accumulator",),
         lambda g: _chk_accum()),
        ('13-3-9', '實作題', 'bulletproof_data_pipeline 髒資料清洗與指標計算', 4, ("bulletproof_data_pipeline",),
         lambda g: _chk_pipe_dirty()),
        ('13-3-9', '實作題', 'bulletproof_data_pipeline 空輸入與全垃圾極端防禦', 5, ("bulletproof_data_pipeline",),
         lambda g: _chk_pipe_empty()),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通常見 RE 防禦術，考場穩如泰山零崩潰！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，例外防禦與邊界防護十分扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目再補強邊界防禦！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各演示與實作格是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 13-3：執行時期錯誤（Runtime Error, RE）常見排行榜與崩潰防禦 —— 自動評分報告")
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
        "unit": "13-3",
        "unit_title": "執行時期錯誤（Runtime Error, RE）常見排行榜與崩潰防禦",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_13_3.py",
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
auto_grade_unit_13_3()

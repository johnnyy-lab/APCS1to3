# ==============================================================================
# 🧪 《PythAPCS123》單元 13-2：語法錯誤（SyntaxError）深度排查與 Traceback 閱讀心法 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_13_2.py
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
NOTEBOOK_FILE = "PythAPCS123_13-2_syntax_errors_and_traceback_decoding.ipynb"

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


def auto_grade_unit_13_2(env=None):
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

    def _demo_1327_ok(cell):
        if not _is_not_test_cell(cell):
            return False
        has_compile = any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "compile"
            for n in ast.walk(cell["tree"])
        )
        consts = {n.value for n in ast.walk(cell["tree"]) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        return has_compile and "counter++" in consts and "if score = 100:\n    pass" in consts

    def _chk_diag_ok():
        fn = _get_latest_func("diagnose_code_phase")
        if fn is None:
            return False, "找不到已執行的 diagnose_code_phase 函式！"
        ok_samples = ["print('Hello')", "x = 10\ny = 20\nprint(x + y)", "print('hi' + 5)", "1 / 0"]
        try:
            for code_s in ok_samples:
                if _safe_call(fn, (code_s,)) != "SYNTAX_OK":
                    return False, f"合法語法 {code_s!r} 應回傳 'SYNTAX_OK'（注意型態或除零屬執行期，非語法錯誤）！"
            if _safe_call(fn, ("if True\n    print(1)",)) == "SYNTAX_OK":
                return False, "語法錯誤程式碼不可回傳 'SYNTAX_OK'！"
        except BaseException:
            return False, "執行 diagnose_code_phase 時發生異常或逾時！"
        return True, "合法 Python 程式碼皆精準判定為 SYNTAX_OK！"

    def _chk_diag_err():
        fn = _get_latest_func("diagnose_code_phase")
        if fn is None:
            return False, "找不到已執行的 diagnose_code_phase 函式！"
        bad_samples = ["if True\n    print(1)", "def foo(:", "123 = a", "if x > 0：\n    pass"]
        try:
            for code_s in bad_samples:
                if _safe_call(fn, (code_s,)) != "COMPILE_ERROR":
                    return False, f"語法錯誤 {code_s!r} 應回傳 'COMPILE_ERROR'！"
            if _safe_call(fn, ("a = 1\n",)) == "COMPILE_ERROR":
                return False, "合法語法程式碼不可回傳 'COMPILE_ERROR'！"
        except BaseException:
            return False, "執行 diagnose_code_phase 時發生異常或逾時！"
        return True, "語法錯誤程式碼皆精準攔截並回傳 COMPILE_ERROR！"

    def _chk_brk_true():
        fn = _get_latest_func("is_brackets_balanced")
        if fn is None:
            return False, "找不到已執行的 is_brackets_balanced 函式！"
        try:
            for expr in ("(a + b) * [c - d]", "{x: [1, (2 + 3)]}", "", "()[]{}", "abc"):
                if _safe_call(fn, (expr,)) is not True:
                    return False, f"平衡括號 {expr!r} 應回傳嚴格 True！"
            if _safe_call(fn, (")",)) is not False:
                return False, "單一右括號 ')' 應回傳嚴格 False！"
        except BaseException:
            return False, "執行 is_brackets_balanced 時發生異常或逾時！"
        return True, "對稱與巢狀平衡括號皆精準判定為 True！"

    def _chk_brk_false():
        fn = _get_latest_func("is_brackets_balanced")
        if fn is None:
            return False, "找不到已執行的 is_brackets_balanced 函式！"
        try:
            for expr in ("(a + b]", "((())", "][", "{[(])}", "(", "]"):
                if _safe_call(fn, (expr,)) is not False:
                    return False, f"不平衡括號 {expr!r} 應回傳嚴格 False！"
            if _safe_call(fn, ("([])",)) is not True:
                return False, "合法巢狀 '([])' 應回傳嚴格 True！"
        except BaseException:
            return False, "執行 is_brackets_balanced 時發生異常或逾時！"
        return True, "未閉合與交叉錯位括號皆精準判定為 False！"

    def _chk_colon_add():
        fn = _get_latest_func("auto_fix_colons")
        if fn is None:
            return False, "找不到已執行的 auto_fix_colons 函式！"
        cases = [
            ("if x > 0", "if x > 0:"),
            ("    while True", "    while True:"),
            ("def my_func()", "def my_func():"),
            ("elif count == 0", "elif count == 0:"),
            ("    else", "    else:"),
            ("for i in range(5)", "for i in range(5):"),
            ("x = 10", "x = 10"),
        ]
        try:
            for line_in, exp in cases:
                if _safe_call(fn, (line_in,)) != exp:
                    return False, f"auto_fix_colons({line_in!r}) 預期 {exp!r}！"
        except BaseException:
            return False, "執行 auto_fix_colons 時發生異常或逾時！"
        return True, "複合語句漏冒號皆正確補正且完整保留縮排！"

    def _chk_colon_keep():
        fn = _get_latest_func("auto_fix_colons")
        if fn is None:
            return False, "找不到已執行的 auto_fix_colons 函式！"
        keep_lines = ("if x > 0:", "    else:", "def foo(x):", "x = 10", "    print('hello')")
        try:
            for line_in in keep_lines:
                if _safe_call(fn, (line_in,)) != line_in:
                    return False, f"已有冒號或一般陳述式 {line_in!r} 應保持原樣！"
            if _safe_call(fn, ("if a < b",)) != "if a < b:":
                return False, "缺失冒號的 if 敘述仍應自動補上 ':'！"
        except BaseException:
            return False, "執行 auto_fix_colons 時發生異常或逾時！"
        return True, "既有冒號與一般陳述式保持原貌，無副作用！"

    def _chk_quote_single_double():
        fn = _get_latest_func("safe_quote_string")
        if fn is None:
            return False, "找不到已執行的 safe_quote_string 函式！"
        try:
            for txt in ("Hello 'World'", 'Hello "World"', "plain"):
                quoted = _safe_call(fn, (txt,))
                if not isinstance(quoted, str) or ast.literal_eval(quoted) != txt:
                    return False, f"safe_quote_string({txt!r}) 回傳無法正確 literal_eval 還原！"
        except BaseException:
            return False, "執行 safe_quote_string 或 literal_eval 解析時發生異常！"
        return True, "單／雙引號衝突動態切換包覆，literal_eval 還原 100% 吻合！"

    def _chk_quote_triple():
        fn = _get_latest_func("safe_quote_string")
        if fn is None:
            return False, "找不到已執行的 safe_quote_string 函式！"
        try:
            for txt in ('He said "It\'s fine"', 'A "B" and \'C\' ok'):
                quoted = _safe_call(fn, (txt,))
                if (
                    not isinstance(quoted, str)
                    or not ((quoted.startswith('"""') and quoted.endswith('"""')) or (quoted.startswith("'''") and quoted.endswith("'''")))
                    or ast.literal_eval(quoted) != txt
                ):
                    return False, f"同時含單雙引號時 {txt!r} 應以三引號包覆並可還原原字串！"
        except BaseException:
            return False, "執行 safe_quote_string 或 literal_eval 解析時發生異常！"
        return True, "同時包含單雙引號時成功啟動三引號安全包覆！"

    def _chk_pass_insert():
        fn = _get_latest_func("fill_empty_blocks_with_pass")
        if fn is None:
            return False, "找不到已執行的 fill_empty_blocks_with_pass 函式！"
        try:
            f1 = _safe_call(fn, ("if flag:\nres = 10\n",))
            if not isinstance(f1, str) or "pass" not in f1:
                return False, "空 if 區塊應插入 pass！"
            c1 = compile(f1, "<test_q9_1>", "exec")
            for fv in (False, True):
                ns1 = {"__builtins__": __builtins__, "flag": fv, "res": -1}
                _run_with_step_limit(lambda c=c1, n=ns1: exec(c, n))
                if ns1.get("res") != 10:
                    return False, "修復 if flag:\\nres = 10 後應保持 res = 10 正常執行！"

            f2 = _safe_call(fn, ("if a:\n    if b:\nres = 77\n",))
            if not isinstance(f2, str) or "pass" not in f2:
                return False, "巢狀空 if 區塊應插入 pass！"
            c2 = compile(f2, "<test_q9_2>", "exec")
            ns2 = {"__builtins__": __builtins__, "a": False, "b": False, "res": -1}
            _run_with_step_limit(lambda: exec(c2, ns2))
            if ns2.get("res") != 77:
                return False, "巢狀空區塊修復後應保留既有敘述 res = 77！"

            f3 = _safe_call(fn, ("def f():\n",))
            if not isinstance(f3, str) or "pass" not in f3:
                return False, "空 def 區塊應插入 pass！"
            c3 = compile(f3, "<test_q9_3>", "exec")
            ns3 = {"__builtins__": __builtins__}
            _run_with_step_limit(lambda: exec(c3, ns3))
            if not callable(ns3.get("f")) or _safe_call(ns3["f"], ()) is not None:
                return False, "修復 def f(): 後應定義可呼叫的空函式 f()！"
        except BaseException:
            return False, "空區塊插入 pass 後無法通過編譯或沙盒實測失敗！"
        return True, "空區塊成功自動插入 pass 並通過編譯與沙盒語義驗證！"

    def _chk_pass_keep():
        fn = _get_latest_func("fill_empty_blocks_with_pass")
        if fn is None:
            return False, "找不到已執行的 fill_empty_blocks_with_pass 函式！"
        try:
            code_ok = "def foo():\n    if True:\n        return 42\n    return 0"
            fixed = _safe_call(fn, (code_ok,))
            if not isinstance(fixed, str):
                return False, "fill_empty_blocks_with_pass 必須回傳字串！"
            c_obj = compile(fixed, "<test_q10>", "exec")
            ns = {"__builtins__": __builtins__}
            _run_with_step_limit(lambda: exec(c_obj, ns))
            if not callable(ns.get("foo")) or _safe_call(ns["foo"], ()) != 42:
                return False, "既有合法函式修復後行為應維持不變（foo() == 42）！"
            fixed_bad = _safe_call(fn, ("if x > 0:\nprint(x)",))
            if not isinstance(fixed_bad, str) or "pass" not in fixed_bad:
                return False, "空區塊仍應補上 pass（不可恆等回傳原字串）！"
            compile(fixed_bad, "<test_q10_bad>", "exec")
        except BaseException:
            return False, "既有合法巢狀結構修復後編譯或執行失敗！"
        return True, "既有合法巢狀結構完整保留且可正確執行！"

    def _chk_san_basic():
        fn = _get_latest_func("deep_sanitize_code")
        if fn is None:
            return False, "找不到已執行的 deep_sanitize_code 函式！"
        cases = [
            ("for\u3000i\u3000in range(5)：\n\u3000\u3000print(i，i+1)", "for i in range(5):\n  print(i,i+1)"),
            ("if\u3000x > 0：\n\u3000\u3000print(x，1)", "if x > 0:\n  print(x,1)"),
        ]
        try:
            for raw_code, exp_code in cases:
                cleaned = _safe_call(fn, (raw_code,))
                if not isinstance(cleaned, str):
                    return False, "deep_sanitize_code 必須回傳字串！"
                if any(ch in cleaned for ch in ("\u3000", "：", "，")):
                    return False, "仍殘留全形空白、全形冒號或全形逗號！"
                if cleaned.strip() != exp_code.strip():
                    return False, "淨化結果應忠實還原原程式碼結構，僅將全形字元轉為半形！"
                compile("x = 1\n" + cleaned, "<test_q11>", "exec")
        except BaseException:
            return False, "淨化後程式碼無法通過 compile() 編譯！"
        return True, "全形空白、全形冒號與全形逗號全數精準淨化！"

    def _chk_san_quote_paren():
        fn = _get_latest_func("deep_sanitize_code")
        if fn is None:
            return False, "找不到已執行的 deep_sanitize_code 函式！"
        cases = [
            ("if x == 10:\n    print（“PASS”，x）", 'if x == 10:\n    print("PASS",x)'),
            ("for i in range（3）：\n    print（“OK”，i）", 'for i in range(3):\n    print("OK",i)'),
        ]
        try:
            for raw_code, exp_code in cases:
                cleaned = _safe_call(fn, (raw_code,))
                if not isinstance(cleaned, str):
                    return False, "deep_sanitize_code 必須回傳字串！"
                if any(ch in cleaned for ch in ("（", "）", "“", "”", "：")):
                    return False, "仍殘留全形圓括號或中文雙引號！"
                if cleaned.strip() != exp_code.strip():
                    return False, "淨化結果應忠實保留原始程式碼結構，僅替換全形標點與括號！"
                compile("x = 10\n" + cleaned, "<test_q12>", "exec")
        except BaseException:
            return False, "淨化後程式碼無法通過 compile() 編譯！"
        return True, "全形中文引號與圓括號全數淨化並通過編譯驗證！"

    def _chk_cinc_plus():
        fn = _get_latest_func("convert_c_increment_to_python")
        if fn is None:
            return False, "找不到已執行的 convert_c_increment_to_python 函式！"
        cases = [
            ("i++", "i += 1"),
            ("    counter++", "    counter += 1"),
            ("        idx_a++", "        idx_a += 1"),
        ]
        try:
            for inp, exp in cases:
                if _safe_call(fn, (inp,)) != exp:
                    return False, f"convert_c_increment_to_python({inp!r}) 預期 {exp!r}（保留縮排）！"
        except BaseException:
            return False, "執行 convert_c_increment_to_python 時發生異常或逾時！"
        return True, "自增運算子 ++ 精準轉譯為 += 1 且縮排完整保留！"

    def _chk_cinc_minus():
        fn = _get_latest_func("convert_c_increment_to_python")
        if fn is None:
            return False, "找不到已執行的 convert_c_increment_to_python 函式！"
        cases = [
            ("idx--", "idx -= 1"),
            ("    step--", "    step -= 1"),
            ("x = 10", "x = 10"),
            ("x += 5", "x += 5"),
        ]
        try:
            for inp, exp in cases:
                if _safe_call(fn, (inp,)) != exp:
                    return False, f"convert_c_increment_to_python({inp!r}) 預期 {exp!r}！"
        except BaseException:
            return False, "執行 convert_c_increment_to_python 時發生異常或逾時！"
        return True, "自減運算子 -- 精準轉譯且一般語法行不受影響！"

    def _chk_ident_true():
        fn = _get_latest_func("is_safe_identifier")
        if fn is None:
            return False, "找不到已執行的 is_safe_identifier 函式！"
        try:
            for name in ("score", "_total_sum", "student_id_99", "_"):
                if _safe_call(fn, (name,)) is not True:
                    return False, f"合法識別字 {name!r} 應回傳嚴格 True！"
            if _safe_call(fn, ("class",)) is not False:
                return False, "保留關鍵字 'class' 應回傳嚴格 False！"
        except BaseException:
            return False, "執行 is_safe_identifier 時發生異常或逾時！"
        return True, "合法英文、底線與數字混合命名皆判定為安全識別字！"

    def _chk_ident_false():
        fn = _get_latest_func("is_safe_identifier")
        if fn is None:
            return False, "找不到已執行的 is_safe_identifier 函式！"
        try:
            for name in ("class", "def", "for", "while", "return", "123abc", "my-score", "", "a b"):
                if _safe_call(fn, (name,)) is not False:
                    return False, f"保留字或非法識別字 {name!r} 應回傳嚴格 False！"
            if _safe_call(fn, ("valid_var",)) is not True:
                return False, "合法名稱 'valid_var' 應回傳嚴格 True！"
        except BaseException:
            return False, "執行 is_safe_identifier 時發生異常或逾時！"
        return True, "Python 關鍵字與非法命名格式皆精準攔截！"

    def _chk_fixall_basic():
        fn = _get_latest_func("fix_all_syntax_errors")
        if fn is None:
            return False, "找不到已執行的 fix_all_syntax_errors 函式！"
        cases = [
            ("while\u3000i < 5：\n\u3000\u3000i++", 0, 5),
            ("for\u3000k\u3000in range(4)：\n\u3000\u3000i++", 10, 14),
        ]
        try:
            for broken, init_i, exp_i in cases:
                fixed = _safe_call(fn, (broken,))
                if not isinstance(fixed, str):
                    return False, "fix_all_syntax_errors 必須回傳字串！"
                if "i++" in fixed or "i += 1" not in fixed or "：" in fixed or "\u3000" in fixed:
                    return False, "仍殘留全形字元或未將 i++ 轉譯為 i += 1！"
                code_obj = compile(fixed, "<test_q17>", "exec")
                ns = {"__builtins__": __builtins__, "i": init_i}
                _run_with_step_limit(lambda c=code_obj, n=ns: exec(c, n))
                if ns.get("i") != exp_i:
                    return False, f"修復後程式碼於沙盒執行結果不符（預期 i=={exp_i}）！"
        except BaseException:
            return False, "綜合修復後程式碼無法通過編譯或沙盒實測失敗！"
        return True, "綜合修復器成功清除全形字元、轉譯 i++ 並通過沙盒實測！"

    def _chk_fixall_exec():
        fn = _get_latest_func("fix_all_syntax_errors")
        if fn is None:
            return False, "找不到已執行的 fix_all_syntax_errors 函式！"
        try:
            b1 = "if\u3000item_num = 5：\n\u3000\u3000pass\ni++"
            f1 = _safe_call(fn, (b1,))
            if not isinstance(f1, str) or "==" not in f1 or "i += 1" not in f1:
                return False, "if 單等號未修復為 == 或 i++ 未轉譯！"
            compile("item_num = 5\ni = 0\n" + f1, "<test_q18_1>", "exec")

            b2 = "while\u3000i < 3：\n\u3000\u3000if i = 2：\n\u3000\u3000\u3000\u3000hit = True\n\u3000\u3000i++"
            f2 = _safe_call(fn, (b2,))
            if not isinstance(f2, str):
                return False, "fix_all_syntax_errors 必須回傳字串！"
            c2 = compile(f2, "<test_q18_2>", "exec")
            ns = {"__builtins__": __builtins__, "i": 0, "hit": False}
            _run_with_step_limit(lambda: exec(c2, ns))
            if ns.get("i") != 3 or ns.get("hit") is not True:
                return False, "修復後的程式碼在沙盒實測執行結果不符（預期 i==3 且 hit is True）！"
        except BaseException:
            return False, "綜合修復後程式碼無法通過編譯或沙盒實測失敗！"
        return True, "條件單等號修復成功並通過編譯與沙盒實測！"

    # v2 新制配分（第 13 章）：範例（演示）25 + 實作 75 = 100
    test_cases = [
        # 演示範例區 (3+2+3+3+3+3+3+3+2 = 25 分)
        ('13-2-1', '範例題', '執行演示：編譯期 SyntaxError 與執行期錯誤對比', 3, ("demo_syne", "demo_rnte", "demo_mlte"),
         lambda g: (
             (True, "已執行 13-2-1 演示：分辨編譯期攔截與執行期崩潰！")
             if _has_demo(lambda c: "demo_syne" in c["top_names"] and "demo_rnte" in c["top_names"])
             else (False, "請先點擊 13-2-1 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-2-2', '範例題', '執行演示：Traceback 座標軸與嫁禍陷阱分析', 2, (),
         lambda g: (
             (True, "已執行 13-2-2 演示：學會抬頭排查前一行漏括號！")
             if _has_demo(lambda c: "analyze_syntax_traceback" in c["top_names"])
             else (False, "請先點擊 13-2-2 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-2-3', '範例題', '執行演示：漏冒號與 C 語言大括號雷區', 3, ("demo_cstl",),
         lambda g: (
             (True, "已執行 13-2-3 演示：掌握複合語句冒號與縮排規範！")
             if _has_demo(lambda c: "demonstrate_colon_pitfall" in c["top_names"] and "demo_cstl" in c["top_names"])
             else (False, "請先點擊 13-2-3 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-2-4', '範例題', '執行演示：括號錯配與引號混用現場', 3, ("demo_bbk", "demo_mqcd", "demo_iqcd"),
         lambda g: (
             (True, "已執行 13-2-4 演示：辨識引號與括號未閉合地雷！")
             if _has_demo(lambda c: "demo_bbk" in c["top_names"] and "demo_mqcd" in c["top_names"])
             else (False, "請先點擊 13-2-4 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-2-5', '範例題', '執行演示：IndentationError 與 TabError 現場', 3, ("demo_id1", "demo_id2", "demo_tab"),
         lambda g: (
             (True, "已執行 13-2-5 演示：了解縮排不一致與混用 Tab 的災難！")
             if _has_demo(lambda c: "demo_id1" in c["top_names"] and "demo_id2" in c["top_names"] and "demo_tab" in c["top_names"])
             else (False, "請先點擊 13-2-5 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-2-6', '範例題', '執行演示：全形空白與中文標點顯形術', 3, ("demo_dsn",),
         lambda g: (
             (True, "已執行 13-2-6 演示：用 Unicode 碼位抓出全形隱形字元！")
             if _has_demo(lambda c: "demo_dsn" in c["top_names"])
             else (False, "請先點擊 13-2-6 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-2-7', '範例題', '執行演示：單等號、非法賦值與 i++ 翻車現場', 3, (),
         lambda g: (
             (True, "已執行 13-2-7 演示：記住條件用 == 且 Python 無 i++！")
             if _has_demo(_demo_1327_ok)
             else (False, "請先點擊 13-2-7 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-2-8', '範例題', '執行演示：保留字撞車與 f-string 語法地雷', 3, ("demo_bvcd", "demo_bf1", "demo_bf2"),
         lambda g: (
             (True, "已執行 13-2-8 演示：避開關鍵字撞車與 f-string 空括號！")
             if _has_demo(lambda c: "demo_bvcd" in c["top_names"] and "demo_bf1" in c["top_names"] and "demo_bf2" in c["top_names"])
             else (False, "請先點擊 13-2-8 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-2-9', '範例題', '執行演示：考場 1 分鐘 5 重語法地雷修復演練', 2, ("demo_rwex", "demo_cln"),
         lambda g: (
             (True, "已執行 13-2-9 演示：掌握考場多重語法錯誤排查 SOP！")
             if _has_demo(lambda c: "auto_exam_repair_agent" in c["top_names"] and "demo_rwex" in c["top_names"] and "demo_cln" in c["top_names"])
             else (False, "請先點擊 13-2-9 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),

        # 實作區 (8+8+8+8+8+8+9+9+9 = 75 分)
        ('13-2-1', '實作題', '合法 Python 語法回傳 SYNTAX_OK', 4, ("diagnose_code_phase",),
         lambda g: _chk_diag_ok()),
        ('13-2-1', '實作題', '語法錯誤精準捕獲回傳 COMPILE_ERROR', 4, ("diagnose_code_phase",),
         lambda g: _chk_diag_err()),
        ('13-2-2', '實作題', '括號堆疊對稱匹配平衡檢驗（True）', 4, ("is_brackets_balanced",),
         lambda g: _chk_brk_true()),
        ('13-2-2', '實作題', '單邊未閉合與交叉錯位括號檢驗（False）', 4, ("is_brackets_balanced",),
         lambda g: _chk_brk_false()),
        ('13-2-3', '實作題', '區塊控制關鍵字尾端缺失冒號自動補正', 4, ("auto_fix_colons",),
         lambda g: _chk_colon_add()),
        ('13-2-3', '實作題', '已具備冒號與一般陳述式無副作用保持', 4, ("auto_fix_colons",),
         lambda g: _chk_colon_keep()),
        ('13-2-4', '實作題', '單雙引號衝突動態安全包覆與還原', 4, ("safe_quote_string",),
         lambda g: _chk_quote_single_double()),
        ('13-2-4', '實作題', '同時含單雙引號之三引號包覆防禦機制', 4, ("safe_quote_string",),
         lambda g: _chk_quote_triple()),
        ('13-2-5', '實作題', '未縮排空區塊自動插入 pass 防禦', 4, ("fill_empty_blocks_with_pass",),
         lambda g: _chk_pass_insert()),
        ('13-2-5', '實作題', '既有合法巢狀結構修復後保持正常執行', 4, ("fill_empty_blocks_with_pass",),
         lambda g: _chk_pass_keep()),
        ('13-2-6', '實作題', '全形空白、全形冒號與逗號深度淨化', 4, ("deep_sanitize_code",),
         lambda g: _chk_san_basic()),
        ('13-2-6', '實作題', '全形中文引號與圓括號淨化並通過編譯', 4, ("deep_sanitize_code",),
         lambda g: _chk_san_quote_paren()),
        ('13-2-7', '實作題', 'C 風格自增運算子 ++ 轉譯為 += 1', 4, ("convert_c_increment_to_python",),
         lambda g: _chk_cinc_plus()),
        ('13-2-7', '實作題', 'C 風格自減運算子 -- 轉譯並保留縮排', 5, ("convert_c_increment_to_python",),
         lambda g: _chk_cinc_minus()),
        ('13-2-8', '實作題', '合法識別字雙重檢驗（底線、變數名）', 4, ("is_safe_identifier",),
         lambda g: _chk_ident_true()),
        ('13-2-8', '實作題', 'Python 關鍵字與非法開頭排除防禦', 5, ("is_safe_identifier",),
         lambda g: _chk_ident_false()),
        ('13-2-9', '實作題', '綜合語法修復：全形字元淨化與運算子轉譯', 4, ("fix_all_syntax_errors",),
         lambda g: _chk_fixall_basic()),
        ('13-2-9', '實作題', '綜合語法修復：條件單等號修復與沙盒實測', 5, ("fix_all_syntax_errors",),
         lambda g: _chk_fixall_exec()),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 SyntaxError 排查與 Traceback 解讀，考場零 CE！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，語法錯誤診斷與自動修復實力扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目再補強細節！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各演示與實作格是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 13-2：語法錯誤（SyntaxError）深度排查與 Traceback 閱讀心法 —— 自動評分報告")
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
        "unit": "13-2",
        "unit_title": "語法錯誤（SyntaxError）深度排查與 Traceback 閱讀心法",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_13_2.py",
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
auto_grade_unit_13_2()

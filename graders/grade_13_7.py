# ==============================================================================
# 🧪 《PythAPCS123》單元 13-7：輸出格式錯誤（Presentation Error）與嚴格排版對齊 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_13_7.py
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
NOTEBOOK_FILE = "PythAPCS123_13-7_presentation_error_and_output_formatting.ipynb"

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


def auto_grade_unit_13_7(env=None):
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

    def _chk_exact(cases):
        fn = _get_latest_func("verify_exact_match")
        if fn is None:
            return False, "找不到已執行的 verify_exact_match 函式！"
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if got is not exp:
                    return False, f"verify_exact_match{args} 預期嚴格比對布林值 {exp}！"
            return True, "字元與換行嚴格一致性比對完全正確！"
        except BaseException:
            return False, "執行 verify_exact_match 時發生異常或逾時！"

    def _chk_clean_input(cases):
        fn = _get_latest_func("clean_input_and_square")
        if fn is None:
            return False, "找不到已執行的 clean_input_and_square 函式！"
        try:
            for text_in, exp in cases:
                orig_input = _builtins.input
                old_stdin = sys.stdin
                calls = [0]
                had_prompt = [False]

                def _spy_input(*args, **kwargs):
                    calls[0] += 1
                    if len(args) > 0 or len(kwargs) > 0:
                        had_prompt[0] = True
                    line = sys.stdin.readline()
                    if line == "":
                        raise EOFError("EOF when reading a line")
                    return line.rstrip("\r\n")

                _builtins.input = _spy_input
                sys.stdin = io.StringIO(text_in)
                buf_out = io.StringIO()
                buf_err = io.StringIO()
                try:
                    with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                        got = _run_with_step_limit(lambda: fn(), max_steps=200000, time_limit=1.2)
                finally:
                    _builtins.input = orig_input
                    sys.stdin = old_stdin
                if had_prompt[0] or buf_out.getvalue() != "":
                    return False, "嚴禁在 input() 加入提示文字或輸出任何多餘字元污染 stdout！"
                if calls[0] < 1:
                    return False, "請實際透過乾淨的 input() 讀取輸入整數！"
                if type(got) is not int or got != exp:
                    return False, f"輸入 {text_in!r} 預期回傳純整數平方 {exp}！"
            return True, "純淨 input() 無提示污染且平方計算精準無誤！"
        except BaseException:
            return False, "執行 clean_input_and_square 時發生異常或逾時！"

    def _chk_space(cases):
        fn = _get_latest_func("format_space_separated")
        if fn is None:
            return False, "找不到已執行的 format_space_separated 函式！"
        try:
            for arr, exp in cases:
                got = _safe_call(fn, (arr,))
                if type(got) is not str or got != exp:
                    return False, f"format_space_separated({arr}) 預期 {exp!r}（嚴禁頭尾空白或多餘換行）！"
            return True, "單一空格分隔且末尾完全無多餘空白或換行！"
        except BaseException:
            return False, "執行 format_space_separated 時發生異常或逾時！"

    def _chk_report(cases):
        fn = _get_latest_func("format_grade_report")
        if fn is None:
            return False, "找不到已執行的 format_grade_report 函式！"
        try:
            for scores, exp in cases:
                got = _safe_call(fn, (scores,))
                if type(got) is not str or got != exp:
                    return False, f"format_grade_report({scores}) 預期 {exp!r}（注意小數點後兩位補零）！"
            return True, "總分整數與平均小數點後兩位對齊完全正確！"
        except BaseException:
            return False, "執行 format_grade_report 時發生異常或逾時！"

    def _chk_prime(cases):
        fn = _get_latest_func("judge_prime_output")
        if fn is None:
            return False, "找不到已執行的 judge_prime_output 函式！"
        try:
            for args, exp in cases:
                got = _safe_call(fn, args)
                if type(got) is not str or got != exp:
                    return False, f"judge_prime_output{args} 預期嚴格格式字串 {exp!r}！"
            return True, "質數判定與大小寫格式規格完全對齊！"
        except BaseException:
            return False, "執行 judge_prime_output 時發生異常或逾時！"

    def _chk_grid(cases):
        fn = _get_latest_func("format_grid_output")
        if fn is None:
            return False, "找不到已執行的 format_grid_output 函式！"
        try:
            for grid, exp in cases:
                got = _safe_call(fn, (grid,))
                if type(got) is not str or got != exp:
                    return False, f"format_grid_output({grid}) 預期 {exp!r}（嚴禁行末空格或多餘換行）！"
            return True, "二維網格排版無行末空白、無多餘空行與換行！"
        except BaseException:
            return False, "執行 format_grid_output 時發生異常或逾時！"

    # v2 新制配分（第 13 章）：範例（演示）25 + 實作 75 = 100
    test_cases = [
        # 演示範例區 (5+4+4+4+4+4 = 25 分)
        ('13-7-1', '範例題', '執行演示：模擬 OJ 字元級比對差異', 5, ("demo_oans", "demo_sta"),
         lambda g: (
             (True, "已執行 13-7-1 演示：體會 OJ 對空格與換行的字元級苛求！")
             if _has_demo(lambda c: "demo_oans" in c["top_names"] and "judge_diff" in c["top_names"])
             else (False, "請先點擊 13-7-1 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-7-2', '範例題', '執行演示：input 提示字元污染 stdout 現場', 4, ("demo_cotp",),
         lambda g: (
             (True, "已執行 13-7-2 演示：牢記考場 input() 絕對不放提示文字！")
             if _has_demo(lambda c: "demo_fsd" in c["top_names"] and "demo_cotp" in c["top_names"])
             else (False, "請先點擊 13-7-2 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-7-3', '範例題', '執行演示：行末多餘空格 vs print(*ans) 解包', 4, ("demo_alst", "demo_gdstr"),
         lambda g: (
             (True, "已執行 13-7-3 演示：掌握乾淨無尾空格的輸出寫法！")
             if _has_demo(lambda c: "demo_alst" in c["top_names"] and "demo_gdstr" in c["top_names"])
             else (False, "請先點擊 13-7-3 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-7-4', '範例題', '執行演示：4 vs 4.0 與 f-string 補零對齊', 4, ("demo_vflt", "demo_fout"),
         lambda g: (
             (True, "已執行 13-7-4 演示：避免整數浮點誤印與 round() 漏零！")
             if _has_demo(lambda c: "demo_vflt" in c["top_names"] and "demo_fout" in c["top_names"])
             else (False, "請先點擊 13-7-4 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-7-5', '範例題', '執行演示：布林真值與大小寫嚴格對齊', 4, ("demo_tv137",),
         lambda g: (
             (True, "已執行 13-7-5 演示：區分 YES/NO、Yes/No 與 true/false！")
             if _has_demo(lambda c: "boolean_to_judgement" in c["top_names"] and "demo_tv137" in c["top_names"])
             else (False, "請先點擊 13-7-5 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),
        ('13-7-6', '範例題', '執行演示：旗標控制多組案例間空行分隔', 4, ("demo_blck", "demo_gdres"),
         lambda g: (
             (True, "已執行 13-7-6 演示：防止多行輸出末尾殘留多餘空行！")
             if _has_demo(lambda c: "demo_blck" in c["top_names"] and "demo_gdres" in c["top_names"])
             else (False, "請先點擊 13-7-6 程式碼演示格的 ▶ 播放鍵執行一次！")
         )),

        # 實作區 (5*3 + 4*15 = 75 分)
        ('13-7-1', '實作題', 'verify_exact_match 字元與換行完全吻合判定 True', 4, ("verify_exact_match",),
         lambda g: _chk_exact([(("AC\n", "AC\n"), True), (("Hello World", "Hello World"), True), (("AC", "AC\n"), False)])),
        ('13-7-1', '實作題', 'verify_exact_match 結尾多空格或少換行判定 False', 4, ("verify_exact_match",),
         lambda g: _chk_exact([(("AC", "AC\n"), False), (("1 2 3", "1 2 3 "), False), (("1  2", "1 2"), False), (("a\n\nb", "a\nb"), False), (("yes", "YES"), False), (("ok", "ok"), True)])),
        ('13-7-1', '實作題', 'verify_exact_match 空字串極端比對防禦', 4, ("verify_exact_match",),
         lambda g: _chk_exact([(("", ""), True), (("", " "), False), (("\n", ""), False)])),
        ('13-7-2', '實作題', 'clean_input_and_square 純淨 input 讀取與平方計算', 5, ("clean_input_and_square",),
         lambda g: _chk_clean_input([("12\n", 144), ("7\n", 49)])),
        ('13-7-2', '實作題', 'clean_input_and_square 負整數平方計算無瑕疵', 4, ("clean_input_and_square",),
         lambda g: _chk_clean_input([("-5\n", 25), ("-11\n", 121)])),
        ('13-7-2', '實作題', 'clean_input_and_square 零與邊界數值純淨讀取', 4, ("clean_input_and_square",),
         lambda g: _chk_clean_input([("0\n", 0), ("3\n", 9)])),
        ('13-7-3', '實作題', 'format_space_separated 多元素單一空格隔開且末尾無空格', 5, ("format_space_separated",),
         lambda g: _chk_space([([1, 2, 3], "1 2 3"), ([5, 15, 25], "5 15 25")])),
        ('13-7-3', '實作題', 'format_space_separated 單一元素與負數格式化', 4, ("format_space_separated",),
         lambda g: _chk_space([([42], "42"), ([-10, 20], "-10 20")])),
        ('13-7-3', '實作題', 'format_space_separated 空串列回傳空字串防禦', 4, ("format_space_separated",),
         lambda g: _chk_space([([], ""), ([0, 0], "0 0")])),
        ('13-7-4', '實作題', 'format_grade_report 總分整數與平均小數點後兩位格式化', 4, ("format_grade_report",),
         lambda g: _chk_report([([10, 20, 25], "Total: 55, Average: 18.33"), ([100, 95, 88], "Total: 283, Average: 94.33")])),
        ('13-7-4', '實作題', 'format_grade_report 整除時精準補足小數點後兩位零 (.00)', 4, ("format_grade_report",),
         lambda g: _chk_report([([80, 80, 80], "Total: 240, Average: 80.00"), ([0, 0], "Total: 0, Average: 0.00")])),
        ('13-7-4', '實作題', 'format_grade_report 兩筆元素與末尾單零 (.50) 補齊', 4, ("format_grade_report",),
         lambda g: _chk_report([([100, 50], "Total: 150, Average: 75.00"), ([3, 4], "Total: 7, Average: 3.50")])),
        ('13-7-5', '實作題', 'judge_prime_output YES_NO 風格全大寫嚴格對齊', 4, ("judge_prime_output",),
         lambda g: _chk_prime([((7, "YES_NO"), "YES"), ((9, "YES_NO"), "NO"), ((49, "YES_NO"), "NO")])),
        ('13-7-5', '實作題', 'judge_prime_output LOWER 風格全小寫 true/false 嚴格對齊', 4, ("judge_prime_output",),
         lambda g: _chk_prime([((2, "LOWER"), "true"), ((1, "LOWER"), "false"), ((0, "LOWER"), "false"), ((3, "LOWER"), "true")])),
        ('13-7-5', '實作題', 'judge_prime_output TITLE 風格 Prime/Not Prime 邊界判定', 4, ("judge_prime_output",),
         lambda g: _chk_prime([((13, "TITLE"), "Prime"), ((15, "TITLE"), "Not Prime"), ((29, "TITLE"), "Prime"), ((121, "TITLE"), "Not Prime")])),
        ('13-7-6', '實作題', 'format_grid_output 二維網格行內空格與各行換行', 5, ("format_grid_output",),
         lambda g: _chk_grid([([[1, 2], [3, 4]], "1 2\n3 4"), ([[1, 2, 3], [4, 5, 6]], "1 2 3\n4 5 6")])),
        ('13-7-6', '實作題', 'format_grid_output 單一元素與單行網格末尾無多餘換行或空格', 4, ("format_grid_output",),
         lambda g: _chk_grid([([[42]], "42"), ([[1, 2, 3]], "1 2 3"), ([[1], [2], [3]], "1\n2\n3")])),
        ('13-7-6', '實作題', 'format_grid_output 空網格安全回傳空字串', 4, ("format_grid_output",),
         lambda g: _chk_grid([([], ""), ([[7, 8]], "7 8")])),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通嚴格輸出排版與格式對齊，考場告別 PE 冤枉失分！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，無尾空格、補零與大小寫對齊都非常精準！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目再檢查空格、換行與提示文字！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各演示與實作格是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 13-7：輸出格式錯誤（Presentation Error）與嚴格排版對齊 —— 自動評分報告")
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
        "unit": "13-7",
        "unit_title": "輸出格式錯誤（Presentation Error）與嚴格排版對齊",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_13_7.py",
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
auto_grade_unit_13_7()

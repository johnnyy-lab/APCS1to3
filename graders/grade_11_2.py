# ==============================================================================
# 🧪 《PythAPCS123》單元 11-2：函數回傳值（return）、多值回傳與衛語句提早結束 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_11_2.py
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
NOTEBOOK_FILE = "PythAPCS123_11-2_function_return_and_guard_clauses.ipynb"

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



def auto_grade_unit_11_2(env=None):
    import io
    import copy
    import re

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

    def _is_demo_cell(cell):
        cm = _comment_lines(cell["src"])
        return cell["is_demo"] or "# 範例 11." in cm or "[2] Code 範例區" in cm

    def _is_tagged_other(cell, own_tag):
        cm = _comment_lines(cell["src"])
        return any(t != own_tag and t in cm for t in ALL_TAGS)

    def _find_demo_cell(pred):
        return _latest_cell(
            cells,
            lambda cell: _is_demo_cell(cell) and pred(cell),
            include_demo=True,
        )

    def _find_work_cell(own_tag, fallback_pred=None):
        c = _latest_cell(
            cells,
            lambda cell: not _is_demo_cell(cell) and own_tag in _comment_lines(cell["src"]),
        )
        if c is not None:
            return c
        if fallback_pred is None:
            return None
        return _latest_cell(
            cells,
            lambda cell: not _is_demo_cell(cell)
            and not _is_tagged_other(cell, own_tag)
            and fallback_pred(cell),
        )

    def _func_def_node(tree, fname):
        for n in ast.walk(tree):
            if isinstance(n, ast.FunctionDef) and n.name == fname:
                return n
        return None

    def _has_call(tree, name):
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                if isinstance(n.func, ast.Name) and n.func.id == name:
                    return True
                if isinstance(n.func, ast.Attribute) and n.func.attr == name:
                    return True
        return False

    def _is_static_false(node):
        return isinstance(node, ast.Constant) and not bool(node.value)

    def _is_static_true(node):
        return isinstance(node, ast.Constant) and bool(node.value)

    def _prune_dead_stmts(stmts):
        out = []
        for s in stmts:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(s, ast.If):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse))
                    continue
                if _is_static_true(s.test):
                    out.extend(_prune_dead_stmts(s.body))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, ast.While):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, (ast.For, ast.AsyncFor)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                out.append(ns)
                continue
            if isinstance(s, (ast.With, ast.AsyncWith)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                out.append(ns)
                continue
            if isinstance(s, ast.Try):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body)
                ns.orelse = _prune_dead_stmts(s.orelse)
                ns.finalbody = _prune_dead_stmts(s.finalbody)
                ns.handlers = []
                for h in s.handlers:
                    nh = copy.copy(h)
                    nh.body = _prune_dead_stmts(h.body)
                    ns.handlers.append(nh)
                out.append(ns)
                continue
            out.append(s)
        return out

    def _prune_dead_tree(tree):
        return ast.Module(body=_prune_dead_stmts(tree.body), type_ignores=[])

    def _nonempty_lines(out):
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def _run_cell_sandbox(tree, step_limit=50000):
        buf = io.StringIO()
        steps = [0]

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("程式執行步數超過上限（可能陷入無窮迴圈）")
            return _tracer

        old_stdout = sys.stdout
        old_stdin = sys.stdin
        old_trace = sys.gettrace()
        ns = {"__name__": "__main__"}
        sys.stdout = buf
        sys.stdin = io.StringIO("")
        try:
            code_obj = compile(copy.deepcopy(tree), "<student>", "exec")
            sys.settrace(_tracer)
            exec(code_obj, ns)
            return True, ns, buf.getvalue(), ""
        except RecursionError:
            return False, {}, buf.getvalue(), "超出遞迴深度上限"
        except Exception as exc:
            return False, {}, buf.getvalue(), f"{type(exc).__name__}: {exc}"
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stdin = old_stdin

    def _call_fn(fn, *args, step_limit=50000, **kwargs):
        buf = io.StringIO()
        steps = [0]

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("函數執行步數超過上限（可能陷入無窮迴圈）")
            return _tracer

        old_stdout = sys.stdout
        old_trace = sys.gettrace()
        sys.stdout = buf
        try:
            sys.settrace(_tracer)
            ret = fn(*args, **kwargs)
            return True, ret, buf.getvalue(), ""
        except RecursionError:
            return False, None, buf.getvalue(), "超出遞迴深度上限"
        except Exception as exc:
            return False, None, buf.getvalue(), f"{type(exc).__name__}: {exc}"
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout

    ALL_TAGS = (
        "# 填空題 11.2.1：",
        "# 練習題 11.2.1：",
        "# 挑戰題 11.2.1：",
        "# 填空題 11.2.2：",
        "# 練習題 11.2.2：",
        "# 挑戰題 11.2.2：",
        "# 填空題 11.2.3：",
        "# 練習題 11.2.3：",
        "# 挑戰題 11.2.3：",
        "# 填空題 11.2.4：",
        "# 練習題 11.2.4：",
        "# 挑戰題 11.2.4：",
        "# 填空題 11.2.5：",
        "# 練習題 11.2.5：",
        "# 挑戰題 11.2.5：",
        "# 填空題 11.2.6：",
        "# 練習題 11.2.6：",
        "# 挑戰題 11.2.6：",
    )

    def _chk_1121_demo():
        c = _find_demo_cell(lambda x: "demo_calc_rect_area" in x["top_names"])
        if c is None:
            return False, "請執行 11-2-1 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_totar") == 64 and ns.get("demo_d112") == 16:
            return True, "11-2-1 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1121_fill():
        c = _find_work_cell("# 填空題 11.2.1：", lambda x: "calc_trapezoid_area" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-1 填空題作答（calc_trapezoid_area）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calc_trapezoid_area")) or ns.get("trpz_ar") != 25.0:
            return False, f"請在 calc_trapezoid_area 補齊 return area（{err or ns.get('trpz_ar')}）"
        for args, exp in (((4, 6, 5), 25.0), ((3, 5, 4), 16.0), ((1, 2, 3), 4.5)):
            ok2, ret, _o, err2 = _call_fn(ns["calc_trapezoid_area"], *args)
            if not ok2 or ret != exp:
                return False, f"calc_trapezoid_area{args} 應回傳 {exp}（目前：{ret if ok2 else err2}）"
        return True, "11-2-1 填空通過！"

    def _chk_1121_prac():
        c = _find_work_cell("# 練習題 11.2.1：", lambda x: "calc_manhattan_dist" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-1 練習題作答（calc_manhattan_dist）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calc_manhattan_dist")):
            return False, f"請定義 calc_manhattan_dist(x1, y1, x2, y2)（{err or '找不到函數'}）"
        for args, exp in (((0, 0, 3, 4), 7), ((2, -5, -1, 3), 11), ((-3, -4, -3, -4), 0), ((10, 5, 3, 12), 14)):
            ok2, ret, _o, err2 = _call_fn(ns["calc_manhattan_dist"], *args)
            if not ok2 or type(ret) is not int or ret != exp:
                return False, f"calc_manhattan_dist{args} 應回傳整數 {exp}（目前：{repr(ret) if ok2 else err2}）"
        return True, "11-2-1 練習通過！"

    def _chk_1121_chal():
        c = _find_work_cell("# 挑戰題 11.2.1：", lambda x: "calc_square_area" in x["top_names"] and "calc_cube_surface_area" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-1 挑戰題作答（calc_square_area / calc_cube_surface_area）"
        fnode = _func_def_node(c["tree"], "calc_cube_surface_area")
        live_body = ast.Module(body=_prune_dead_stmts(fnode.body), type_ignores=[]) if fnode is not None else None
        if live_body is None or not _has_call(live_body, "calc_square_area"):
            return False, "calc_cube_surface_area 內部必須實際呼叫 calc_square_area"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calc_square_area")) or not callable(ns.get("calc_cube_surface_area")):
            return False, f"函數執行失敗（{err}）"
        orig_sq = ns["calc_square_area"]
        sq_called = [0]
        def _spy_sq(x):
            sq_called[0] += 1
            return orig_sq(x)
        ns["calc_square_area"] = _spy_sq
        try:
            ok_chk, r_chk, _oc, _ec = _call_fn(ns["calc_cube_surface_area"], 3)
        finally:
            ns["calc_square_area"] = orig_sq
        if not (ok_chk and r_chk == 54 and sq_called[0] >= 1):
            return False, "calc_cube_surface_area(3) 必須實際呼叫 calc_square_area 並回傳 54"
        for s, sq, cb in ((3, 9, 54), (4, 16, 96), (5, 25, 150), (1, 1, 6)):
            ok1, r1, _o1, _e1 = _call_fn(ns["calc_square_area"], s)
            ok2, r2, _o2, _e2 = _call_fn(ns["calc_cube_surface_area"], s)
            if not (ok1 and ok2 and r1 == sq and r2 == cb):
                return False, f"邊長 {s} 時 calc_square_area 應為 {sq}、calc_cube_surface_area 應為 {cb}"
        return True, "11-2-1 挑戰通過！"

    def _chk_1122_demo():
        c = _find_demo_cell(lambda x: "demo_bad_add" in x["top_names"] and "demo_good_add" in x["top_names"])
        if c is None:
            return False, "請執行 11-2-2 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_abad") is None and ns.get("demo_dout") == 60:
            return True, "11-2-2 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1122_fill():
        c = _find_work_cell("# 填空題 11.2.2：", lambda x: "get_max_element" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-2 填空題作答（get_max_element）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("get_max_element")) or ns.get("is_passed") is not True:
            return False, f"請將 print 改為 return（{err or 'is_passed 不為 True'}）"
        for lst, exp in (([45, 12, 89, 33], 89), ([-5, -1, -9], -1), ([7], 7)):
            ok2, ret, _o, err2 = _call_fn(ns["get_max_element"], lst)
            if not ok2 or ret != exp:
                return False, f"get_max_element({lst}) 應回傳 {exp}（目前：{ret if ok2 else err2}）"
        return True, "11-2-2 填空通過！"

    def _chk_1122_prac():
        c = _find_work_cell("# 練習題 11.2.2：", lambda x: "get_cleaned_length" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-2 練習題作答（get_cleaned_length）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("get_cleaned_length")):
            return False, f"請定義 get_cleaned_length(raw_text)（{err or '找不到函數'}）"
        for s, exp in (("  APCS Exam  ", 9), ("Python", 6), ("   ", 0), ("  a b  ", 3)):
            ok2, ret, o2, err2 = _call_fn(ns["get_cleaned_length"], s)
            if not ok2 or ret != exp:
                return False, f"get_cleaned_length({s!r}) 應回傳 {exp}（目前：{ret if ok2 else err2}）"
            if o2 != "":
                return False, "get_cleaned_length 內部嚴禁使用 print()，請只用 return"
        return True, "11-2-2 練習通過！"

    def _chk_1122_chal():
        c = _find_work_cell("# 挑戰題 11.2.2：", lambda x: "apply_curve" in x["top_names"] and "check_pass_status" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-2 挑戰題作答（apply_curve / check_pass_status）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("apply_curve")) or not callable(ns.get("check_pass_status")):
            return False, f"請定義 apply_curve 與 check_pass_status（{err or '找不到函數'}）"
        for s, exp in ((55, 65), (95, 100), (100, 100), (0, 10)):
            ok2, ret, _o, _e = _call_fn(ns["apply_curve"], s)
            if not ok2 or ret != exp:
                return False, f"apply_curve({s}) 應回傳 {exp}"
        for s, exp in ((60, "PASS"), (59, "FAIL"), (100, "PASS")):
            ok2, ret, _o, _e = _call_fn(ns["check_pass_status"], s)
            if not ok2 or ret != exp:
                return False, f"check_pass_status({s}) 應回傳 {exp!r}"
        return True, "11-2-2 挑戰通過！"

    def _chk_1123_demo():
        c = _find_demo_cell(lambda x: "safe_divide" in x["top_names"])
        if c is None:
            return False, "請執行 11-2-3 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("safe_divide")):
            return False, f"範例執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["safe_divide"], 100, 4)
        ok2, r2, _o2, _e2 = _call_fn(ns["safe_divide"], 100, 0)
        if ok1 and ok2 and r1 == 25.0 and r2 is None:
            return True, "11-2-3 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_1123_fill():
        c = _find_work_cell("# 填空題 11.2.3：", lambda x: "calc_ticket_price" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-3 填空題作答（calc_ticket_price）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calc_ticket_price")):
            return False, f"請在 calc_ticket_price 補上 return -1（{err or '找不到函數'}）"
        for a, exp in ((-5, -1), (150, -1), (121, -1), (0, 200), (64, 200), (65, 100), (120, 100)):
            ok2, ret, _o, _e = _call_fn(ns["calc_ticket_price"], a)
            if not ok2 or ret != exp:
                return False, f"calc_ticket_price({a}) 應回傳 {exp}"
        return True, "11-2-3 填空通過！"

    def _chk_1123_prac():
        c = _find_work_cell("# 練習題 11.2.3：", lambda x: "get_grid_value_safe" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-3 練習題作答（get_grid_value_safe）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("get_grid_value_safe")):
            return False, f"請定義 get_grid_value_safe(grid, r, c)（{err or '找不到函數'}）"
        m = [[10, 20, 30], [40, 50, 60]]
        for args, exp in (
            ((m, 0, 0), 10), ((m, 1, 2), 60), ((m, 2, 0), -1),
            ((m, -1, 1), -1), ((m, 0, 3), -1), ((m, 0, -1), -1),
            (([[99]], 0, 0), 99), (([[99]], 0, 1), -1),
        ):
            ok2, ret, _o, err2 = _call_fn(ns["get_grid_value_safe"], *args)
            if not ok2 or ret != exp:
                return False, f"get_grid_value_safe 座標 ({args[1]}, {args[2]}) 應回傳 {exp}（目前：{ret if ok2 else err2}）"
        return True, "11-2-3 練習通過！"

    def _chk_1123_chal():
        c = _find_work_cell("# 挑戰題 11.2.3：", lambda x: "calc_coupon_discount" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-3 挑戰題作答（calc_coupon_discount）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("calc_coupon_discount")):
            return False, f"請定義 calc_coupon_discount(total_amount, coupon_code)（{err or '找不到函數'}）"
        for args, exp in (
            ((500, "SAVE50"), 50), ((1, "SAVE50"), 50), ((0, "SAVE50"), 0),
            ((-10, "SAVE50"), 0), ((800, "SAVE100"), 0), ((999, "SAVE100"), 0),
            ((1000, "SAVE100"), 100), ((1200, "SAVE100"), 100), ((2000, "VIP"), 0),
        ):
            ok2, ret, _o, _e = _call_fn(ns["calc_coupon_discount"], *args)
            if not ok2 or ret != exp:
                return False, f"calc_coupon_discount{args} 應回傳 {exp}"
        return True, "11-2-3 挑戰通過！"

    def _chk_1124_demo():
        c = _find_demo_cell(lambda x: "flawed_grade" in x["top_names"] and "secure_grade" in x["top_names"])
        if c is None:
            return False, "請執行 11-2-4 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("flawed_grade")) or not callable(ns.get("secure_grade")):
            return False, f"範例執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["flawed_grade"], 50)
        ok2, r2, _o2, _e2 = _call_fn(ns["secure_grade"], 50)
        if ok1 and ok2 and r1 is None and r2 == "F":
            return True, "11-2-4 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_1124_fill():
        c = _find_work_cell("# 填空題 11.2.4：", lambda x: "get_number_sign" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-4 填空題作答（get_number_sign）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("get_number_sign")):
            return False, f"請補齊 get_number_sign 的 return 與 else（{err or '找不到函數'}）"
        for n, exp in ((42, "POSITIVE"), (-17, "NEGATIVE"), (0, "ZERO"), (1, "POSITIVE"), (-1, "NEGATIVE")):
            ok2, ret, _o, _e = _call_fn(ns["get_number_sign"], n)
            if not ok2 or ret != exp:
                return False, f"get_number_sign({n}) 應回傳 {exp!r}"
        return True, "11-2-4 填空通過！"

    def _chk_1124_prac():
        c = _find_work_cell("# 練習題 11.2.4：", lambda x: "get_apcs_level" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-4 練習題作答（get_apcs_level）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("get_apcs_level")):
            return False, f"請定義 get_apcs_level(score)（{err or '找不到函數'}）"
        for s, exp in ((400, "Level 4"), (300, "Level 4"), (299, "Level 3"), (200, "Level 3"), (199, "Level 2"), (100, "Level 2"), (99, "Level 1"), (0, "Level 1")):
            ok2, ret, _o, _e = _call_fn(ns["get_apcs_level"], s)
            if not ok2 or ret != exp:
                return False, f"get_apcs_level({s}) 應回傳 {exp!r}"
        return True, "11-2-4 練習通過！"

    def _chk_1124_chal():
        c = _find_work_cell("# 挑戰題 11.2.4：", lambda x: "rps_game" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-4 挑戰題作答（rps_game）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("rps_game")):
            return False, f"請定義 rps_game(player1, player2)（{err or '找不到函數'}）"
        table = {
            ("R", "R"): "TIE", ("P", "P"): "TIE", ("S", "S"): "TIE",
            ("R", "S"): "PLAYER 1", ("S", "P"): "PLAYER 1", ("P", "R"): "PLAYER 1",
            ("S", "R"): "PLAYER 2", ("P", "S"): "PLAYER 2", ("R", "P"): "PLAYER 2",
        }
        for (p1, p2), exp in table.items():
            ok2, ret, _o, _e = _call_fn(ns["rps_game"], p1, p2)
            if not ok2 or ret != exp:
                return False, f"rps_game({p1!r}, {p2!r}) 應回傳 {exp!r}"
        return True, "11-2-4 挑戰通過！"

    def _chk_1125_demo():
        c = _find_demo_cell(lambda x: "demo_get_array_stats" in x["top_names"])
        if c is None:
            return False, "請執行 11-2-5 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_low") == 78 and ns.get("demo_high") == 96 and ns.get("demo_total") == 439:
            return True, "11-2-5 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1125_fill():
        c = _find_work_cell("# 填空題 11.2.5：", lambda x: "custom_divmod" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-5 填空題作答（custom_divmod）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("custom_divmod")):
            return False, f"請在 custom_divmod 回傳 quotient, remainder（{err or '找不到函數'}）"
        for args, exp in (((17, 5), (3, 2)), ((20, 4), (5, 0)), ((7, 10), (0, 7))):
            ok2, ret, _o, _e = _call_fn(ns["custom_divmod"], *args)
            if not ok2 or not isinstance(ret, tuple) or ret != exp:
                return False, f"custom_divmod{args} 應回傳元組 {exp!r}"
        return True, "11-2-5 填空通過！"

    def _chk_1125_prac():
        c = _find_work_cell("# 練習題 11.2.5：", lambda x: "move_coordinate" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-5 練習題作答（move_coordinate）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("move_coordinate")):
            return False, f"請定義 move_coordinate(x, y, dx, dy)（{err or '找不到函數'}）"
        for args, exp in (((10, 20, 3, -5), (13, 15)), ((-4, -8, -2, 10), (-6, 2)), ((0, 0, 0, 0), (0, 0))):
            ok2, ret, _o, _e = _call_fn(ns["move_coordinate"], *args)
            if not ok2 or not isinstance(ret, tuple) or ret != exp:
                return False, f"move_coordinate{args} 應回傳元組 {exp!r}"
        return True, "11-2-5 練習通過！"

    def _chk_1125_chal():
        c = _find_work_cell("# 挑戰題 11.2.5：", lambda x: "analyze_prices" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-5 挑戰題作答（analyze_prices）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("analyze_prices")):
            return False, f"請定義 analyze_prices(price_list)（{err or '找不到函數'}）"
        for lst, exp in (([199, 450, 120, 880, 310], (120, 880, 760)), ([50, 50], (50, 50, 0)), ([10, 3, 99], (3, 99, 96))):
            ok2, ret, _o, _e = _call_fn(ns["analyze_prices"], lst)
            if not ok2 or not isinstance(ret, tuple) or ret != exp:
                return False, f"analyze_prices({lst}) 應回傳元組 {exp!r}"
        return True, "11-2-5 挑戰通過！"

    def _chk_1126_demo():
        c = _find_demo_cell(lambda x: "demo_is_leap_year" in x["top_names"])
        if c is None:
            return False, "請執行 11-2-6 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("demo_is_leap_year")):
            return False, f"範例執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["demo_is_leap_year"], 2000)
        ok2, r2, _o2, _e2 = _call_fn(ns["demo_is_leap_year"], 1900)
        if ok1 and ok2 and r1 is True and r2 is False:
            return True, "11-2-6 範例已執行通過！"
        return False, "範例執行結果不符預期"

    def _chk_1126_fill():
        c = _find_work_cell("# 填空題 11.2.6：", lambda x: "is_valid_triangle" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-6 填空題作答（is_valid_triangle）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("is_valid_triangle")):
            return False, f"請補齊 is_valid_triangle 三組邊長比較（{err or '找不到函數'}）"
        for args, exp in (((3, 4, 5), True), ((1, 2, 3), False), ((3, 1, 2), False), ((2, 3, 1), False), ((5, 5, 5), True), ((10, 2, 3), False)):
            ok2, ret, _o, _e = _call_fn(ns["is_valid_triangle"], *args)
            if not ok2 or ret is not exp:
                return False, f"is_valid_triangle{args} 應回傳 {exp}"
        return True, "11-2-6 填空通過！"

    def _chk_1126_prac():
        c = _find_work_cell("# 練習題 11.2.6：", lambda x: "is_multiple_of_six" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-6 練習題作答（is_multiple_of_six）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("is_multiple_of_six")):
            return False, f"請定義 is_multiple_of_six(n)（{err or '找不到函數'}）"
        for n, exp in ((18, True), (0, True), (6, True), (-12, True), (9, False), (20, False), (7, False)):
            ok2, ret, _o, _e = _call_fn(ns["is_multiple_of_six"], n)
            if not ok2 or ret is not exp:
                return False, f"is_multiple_of_six({n}) 應回傳 {exp}"
        return True, "11-2-6 練習通過！"

    def _chk_1126_chal():
        c = _find_work_cell("# 挑戰題 11.2.6：", lambda x: "is_palindrome" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-2-6 挑戰題作答（is_palindrome）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("is_palindrome")):
            return False, f"請定義 is_palindrome(chk_item)（{err or '找不到函數'}）"
        for v, exp in ((12321, True), ("radar", True), ("a", True), (1001, True), (12345, False), ("abc", False)):
            ok2, ret, _o, _e = _call_fn(ns["is_palindrome"], v)
            if not ok2 or ret is not exp:
                return False, f"is_palindrome({v!r}) 應回傳 {exp}"
        return True, "11-2-6 挑戰通過！"

    test_cases = [
        ("11-2-1", "範例題", "return 交接結果 demo_calc_rect_area", 5, _chk_1121_demo, "請執行 11-2-1 範例格", ("demo_totar",)),
        ("11-2-1", "填空題", "梯形面積函數 calc_trapezoid_area", 5, _chk_1121_fill, "補齊 return area", ("trpz_ar",)),
        ("11-2-1", "練習題", "曼哈頓距離 calc_manhattan_dist", 5, _chk_1121_prac, "回傳 abs(x1-x2)+abs(y1-y2)", ("calc_manhattan_dist",)),
        ("11-2-1", "挑戰題", "鏈式呼叫 calc_cube_surface_area", 5, _chk_1121_chal, "呼叫 calc_square_area 乘 6", ("calc_cube_surface_area",)),
        ("11-2-2", "範例題", "return vs print 範例對決", 4, _chk_1122_demo, "請執行 11-2-2 範例格", ("demo_dout",)),
        ("11-2-2", "填空題", "return max 替換 print", 4, _chk_1122_fill, "填入 return", ("is_passed",)),
        ("11-2-2", "練習題", "字串清理長度 get_cleaned_length", 4, _chk_1122_prac, "strip() 後回傳 len()，禁 print", ("get_cleaned_length",)),
        ("11-2-2", "挑戰題", "調分管道 apply_curve / check_pass_status", 4, _chk_1122_chal, "加 10 上限 100 並判及格", ("apply_curve", "check_pass_status")),
        ("11-2-3", "範例題", "衛語句安全除法 safe_divide", 4, _chk_1123_demo, "請執行 11-2-3 範例格", ("safe_divide",)),
        ("11-2-3", "填空題", "票價衛語句 calc_ticket_price", 4, _chk_1123_fill, "非法年齡提早 return -1", ("calc_ticket_price",)),
        ("11-2-3", "練習題", "網格越界防守 get_grid_value_safe", 4, _chk_1123_prac, "越界回傳 -1 否則 grid[r][c]", ("get_grid_value_safe",)),
        ("11-2-3", "挑戰題", "多重折價券衛語句 calc_coupon_discount", 4, _chk_1123_chal, "依序過濾金額、代碼與門檻", ("calc_coupon_discount",)),
        ("11-2-4", "範例題", "多分支完整性範例 secure_grade", 4, _chk_1124_demo, "請執行 11-2-4 範例格", ("secure_grade",)),
        ("11-2-4", "填空題", "正負零三向分類 get_number_sign", 4, _chk_1124_fill, "補齊 return 與 else", ("get_number_sign",)),
        ("11-2-4", "練習題", "APCS 等級分類 get_apcs_level", 4, _chk_1124_prac, "覆蓋 Level 1～4 四分支", ("get_apcs_level",)),
        ("11-2-4", "挑戰題", "剪刀石頭布判定 rps_game", 4, _chk_1124_chal, "回傳 TIE/PLAYER 1/PLAYER 2", ("rps_game",)),
        ("11-2-5", "範例題", "多值回傳與解包 demo_get_array_stats", 4, _chk_1125_demo, "請執行 11-2-5 範例格", ("demo_total",)),
        ("11-2-5", "填空題", "商餘雙回傳 custom_divmod", 4, _chk_1125_fill, "return quotient, remainder", ("custom_divmod",)),
        ("11-2-5", "練習題", "座標位移 move_coordinate", 4, _chk_1125_prac, "回傳 (new_x, new_y)", ("move_coordinate",)),
        ("11-2-5", "挑戰題", "價格全距 analyze_prices", 4, _chk_1125_chal, "回傳 (min, max, range)", ("analyze_prices",)),
        ("11-2-6", "範例題", "布林一行流閏年 demo_is_leap_year", 4, _chk_1126_demo, "請執行 11-2-6 範例格", ("demo_is_leap_year",)),
        ("11-2-6", "填空題", "三角形合法性 is_valid_triangle", 4, _chk_1126_fill, "補齊三組兩邊和大於第三邊", ("is_valid_triangle",)),
        ("11-2-6", "練習題", "六的倍數判定 is_multiple_of_six", 4, _chk_1126_prac, "回傳是否同時整除 2 與 3", ("is_multiple_of_six",)),
        ("11-2-6", "挑戰題", "全能迴文判定 is_palindrome", 4, _chk_1126_chal, "轉字串比對 [::-1]", ("is_palindrome",)),
    ]

    pass_count = 0
    item_results = []
    item_outputs = []

    for uid, qtype, name, pts, fn, hint, watch in test_cases:
        ok, msg = fn()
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 return、多值回傳與衛語句設計，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，回傳值觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 11-2：函數回傳值（return）、多值回傳與衛語句提早結束 —— 自動評分報告")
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
        "unit": "11-2",
        "unit_title": "函數回傳值（return）、多值回傳與衛語句提早結束",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_11_2.py",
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
auto_grade_unit_11_2()

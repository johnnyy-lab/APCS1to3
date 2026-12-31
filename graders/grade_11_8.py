# ==============================================================================
# 🧪 《PythAPCS123》單元 11-8：函數模組化解題實戰：Top-Down 拆題法與輔助函式庫 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_11_8.py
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
NOTEBOOK_FILE = "PythAPCS123_11-8_modular_decomposition_and_helper_functions.ipynb"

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



def auto_grade_unit_11_8(env=None):
    import io
    import copy
    import re
    import inspect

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

    def _has_call(node, name):
        if node is None:
            return False
        for n in ast.walk(node):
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

    def _call_fn_traced(fn, *args, step_limit=80000, **kwargs):
        buf = io.StringIO()
        steps = [0]
        call_counts = {}

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("函數執行步數超過上限（可能陷入無窮迴圈）")
            elif event == "call" and frame.f_code.co_filename == "<student>":
                nm = frame.f_code.co_name
                call_counts[nm] = call_counts.get(nm, 0) + 1
            return _tracer

        old_stdout = sys.stdout
        old_trace = sys.gettrace()
        sys.stdout = buf
        try:
            sys.settrace(_tracer)
            ret = fn(*args, **kwargs)
            return True, ret, buf.getvalue(), "", call_counts
        except RecursionError:
            return False, None, buf.getvalue(), "超出遞迴深度上限", call_counts
        except Exception as exc:
            return False, None, buf.getvalue(), f"{type(exc).__name__}: {exc}", call_counts
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout

    def _is_recursive(tree, fname):
        fnode = _func_def_node(tree, fname)
        if fnode is None:
            return False
        for stmt in fnode.body:
            if _has_call(stmt, fname):
                return True
        return False

    def _has_ast_type(node, types):
        if node is None:
            return False
        return any(isinstance(n, types) for n in ast.walk(node))

    def _nonempty_lines(out):
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def _run_cell_sandbox(tree, pre_ns=None, step_limit=80000):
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
        if pre_ns:
            ns.update(copy.deepcopy(pre_ns))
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

    def _call_fn(fn, *args, step_limit=80000, **kwargs):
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
        "# [3] Code 填空題 11.8.1",
        "# [4] Code 練習題 11.8.1",
        "# [5] Code 挑戰題 11.8.1",
        "# [3] Code 填空題 11.8.2",
        "# [4] Code 練習題 11.8.2",
        "# [5] Code 挑戰題 11.8.2",
        "# [3] Code 填空題 11.8.3",
        "# [4] Code 練習題 11.8.3",
        "# [5] Code 挑戰題 11.8.3",
        "# [3] Code 填空題 11.8.4",
        "# [4] Code 練習題 11.8.4",
        "# [5] Code 挑戰題 11.8.4",
        "# [3] Code 填空題 11.8.5",
        "# [4] Code 練習題 11.8.5",
        "# [5] Code 挑戰題 11.8.5",
        "# [3] Code 填空題 11.8.6",
        "# [4] Code 練習題 11.8.6",
        "# [5] Code 挑戰題 11.8.6",
    )

    def _helper_in_bound(r, c, H, W):
        return 0 <= r < H and 0 <= c < W

    def _helper_manhattan(p1, p2):
        return abs(p1[0] - p2[0]) + abs(p1[1] - p2[1])

    def _helper_euclidean_sq(p1, p2):
        return (p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2

    def _helper_is_prime(n):
        if n < 2:
            return False
        for d in range(2, int(n ** 0.5) + 1):
            if n % d == 0:
                return False
        return True

    def _helper_is_pal(n):
        s = str(n)
        return s == s[::-1]

    HELPER_PRE_NS = {
        "in_bound": _helper_in_bound,
        "manhattan": _helper_manhattan,
        "manhattan_dist": _helper_manhattan,
        "euclidean_dist_sq": _helper_euclidean_sq,
        "is_prime": _helper_is_prime,
        "is_palindrome_num": _helper_is_pal,
    }

    def _chk_1181_demo():
        c = _find_demo_cell(lambda x: "demo_process_semester_grades" in x["top_names"])
        if c is None:
            return False, "請執行 11-8-1 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_passed") == [85, 95, 60, 75] and isinstance(ns.get("demo_avg"), (int, float)) and abs(ns["demo_avg"] - 78.75) < 1e-6:
            return True, "11-8-1 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1181_fill():
        c = _find_work_cell("# [3] Code 填空題 11.8.1", lambda x: "checkout" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-1 填空題作答（checkout）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("checkout")):
            return False, f"執行錯誤：{err}"
        for prices, exp in (([400, 300, 500], 1100), ([200, 300, 500], 900), ([100, 200], 360), ([250, 250], 500)):
            ok2, ret, _o, _e = _call_fn(ns["checkout"], prices)
            if not ok2 or ret != exp:
                return False, f"checkout({prices}) 應回傳 {exp}"
        return True, "11-8-1 填空通過！"

    def _chk_1181_prac():
        c = _find_work_cell("# [4] Code 練習題 11.8.1", lambda x: "clean_and_format" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-1 練習題作答（clean_and_format）"
        fnode = _func_def_node(c["tree"], "clean_and_format")
        live_body = ast.Module(body=_prune_dead_stmts(fnode.body), type_ignores=[]) if fnode is not None else None
        if live_body is None or not _has_call(live_body, "strip_punctuation") or not _has_call(live_body, "to_uppercase"):
            return False, "clean_and_format 內部必須實際呼叫 strip_punctuation 與 to_uppercase"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("clean_and_format")):
            return False, f"執行錯誤：{err}"
        for s, exp in (("hello, world.", "HELLO WORLD"), ("python, apcs. ready.", "PYTHON APCS READY")):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["clean_and_format"], s)
            if not ok2 or ret != exp or (s == "hello, world." and (cc2.get("strip_punctuation", 0) < 1 or cc2.get("to_uppercase", 0) < 1)):
                return False, f"clean_and_format({s!r}) 應實際呼叫兩子函數並回傳 {exp!r}"
        return True, "11-8-1 練習通過！"

    def _chk_1181_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.8.1", lambda x: all(k in x["top_names"] for k in ("split_words", "filter_short_words", "count_frequency", "generate_word_report")))
        if c is None:
            return False, "尚未找到 11-8-1 挑戰題作答（split_words / filter_short_words / count_frequency / generate_word_report）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok:
            return False, f"執行錯誤：{err}"
        req_fns = ("split_words", "filter_short_words", "count_frequency", "generate_word_report")
        missing = [k for k in req_fns if not callable(ns.get(k))]
        if missing:
            return False, f"尚未定義或不可呼叫函式：{', '.join(missing)}"
        ok1, r1, _o1, _e1 = _call_fn(ns["split_words"], "a bb ccc")
        ok2, r2, _o2, _e2 = _call_fn(ns["filter_short_words"], ["a", "bb", "ccc"], 2)
        ok3, r3, _o3, _e3 = _call_fn(ns["count_frequency"], ["hi", "hi", "ok"])
        ok4, r4, o4, _e4, cc4 = _call_fn_traced(ns["generate_word_report"], "apple apple banana x")
        comb = (str(r4) if r4 is not None else "") + "\n" + o4
        if (
            ok1 and ok2 and ok3 and ok4
            and r1 == ["a", "bb", "ccc"]
            and r2 == ["bb", "ccc"]
            and r3 == {"hi": 2, "ok": 1}
            and all(cc4.get(fn, 0) >= 1 for fn in ("split_words", "filter_short_words", "count_frequency"))
            and all(tok in comb for tok in ("apple", "2", "banana", "1"))
        ):
            return True, "11-8-1 挑戰通過！"
        return False, "generate_word_report 應串聯呼叫三個子函數並輸出或回傳正確頻率報表"

    def _chk_1182_demo():
        c = _find_demo_cell(lambda x: "demo_in_bound" in x["top_names"] and "demo_get_neighbors" in x["top_names"])
        if c is None:
            return False, "請執行 11-8-2 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and ("[20, 50]" in out or "[50, 20]" in out):
            return True, "11-8-2 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1182_fill():
        c = _find_work_cell("# [3] Code 填空題 11.8.2", lambda x: "in_bound" in x["top_names"] and "sum_surrounding_8" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-2 填空題作答（in_bound / sum_surrounding_8）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("in_bound")) or not callable(ns.get("sum_surrounding_8")):
            return False, f"執行錯誤：{err}"
        ok1, b1, _o1, _e1 = _call_fn(ns["in_bound"], 0, 0, 3, 4)
        ok2, b2, _o2, _e2 = _call_fn(ns["in_bound"], 0, 4, 3, 4)
        ok3, s1, _o3, _e3 = _call_fn(ns["sum_surrounding_8"], [[1, 1, 1], [1, 9, 1], [1, 1, 1]], 1, 1)
        ok4, s2, _o4, _e4 = _call_fn(ns["sum_surrounding_8"], [[1, 2], [3, 4]], 0, 0)
        if ok1 and ok2 and ok3 and ok4 and b1 is True and b2 is False and s1 == 8 and s2 == 9:
            return True, "11-8-2 填空通過！"
        return False, "in_bound 或 sum_surrounding_8 計算不符預期"

    def _chk_1182_prac():
        c = _find_work_cell("# [4] Code 練習題 11.8.2", lambda x: "count_adjacent_mines" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-2 練習題作答（count_adjacent_mines）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("count_adjacent_mines")):
            return False, f"執行錯誤：{err}"
        b = [['*', '.', '*'], ['.', '.', '.'], ['*', '.', '*']]
        for (r, col), exp in (((1, 1), 0), ((0, 1), 2), ((1, 0), 2), ((0, 0), 0)):
            ok2, ret, _o, _e = _call_fn(ns["count_adjacent_mines"], b, r, col)
            if not ok2 or ret != exp:
                return False, f"count_adjacent_mines(board, {r}, {col}) 應回傳 {exp}"
        return True, "11-8-2 練習通過！"

    def _chk_1182_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.8.2", lambda x: "skier_slide_distance" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-2 挑戰題作答（skier_slide_distance）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("skier_slide_distance")):
            return False, f"執行錯誤：{err}"
        for args, exp in (
            ((2, 2, 0, 1, 5, 5), 2),
            ((2, 2, 0, -1, 5, 5), 2),
            ((2, 2, 1, 0, 5, 5), 2),
            ((0, 0, -1, 0, 5, 5), 0),
            ((0, 0, 1, 1, 3, 4), 2),
        ):
            ok2, ret, _o, _e = _call_fn(ns["skier_slide_distance"], *args)
            if not ok2 or ret != exp:
                return False, f"skier_slide_distance{args} 應回傳 {exp}"
        return True, "11-8-2 挑戰通過！"

    def _chk_1183_demo():
        c = _find_demo_cell(lambda x: "demo_manhattan_dist" in x["top_names"] and "demo_euclidean_dist_sq" in x["top_names"])
        if c is None:
            return False, "請執行 11-8-3 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "補給站C" in out:
            return True, "11-8-3 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1183_fill():
        c = _find_work_cell("# [3] Code 填空題 11.8.3", lambda x: "manhattan" in x["top_names"] and "calc_total_trip" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-3 填空題作答（manhattan / calc_total_trip）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("manhattan")) or not callable(ns.get("calc_total_trip")):
            return False, f"執行錯誤：{err}"
        ok1, m1, _o1, _e1 = _call_fn(ns["manhattan"], (0, 0), (2, 3))
        ok2, t1, _o2, _e2 = _call_fn(ns["calc_total_trip"], [(0, 0), (2, 3), (5, 3)])
        ok3, t2, _o3, _e3 = _call_fn(ns["calc_total_trip"], [(1, 1), (1, 1)])
        if ok1 and ok2 and ok3 and m1 == 5 and t1 == 8 and t2 == 0:
            return True, "11-8-3 填空通過！"
        return False, "manhattan 或 calc_total_trip 計算不符預期"

    def _chk_1183_prac():
        c = _find_work_cell("# [4] Code 練習題 11.8.3", lambda x: "find_targets_in_radius" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-3 練習題作答（find_targets_in_radius）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("find_targets_in_radius")):
            return False, f"執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["find_targets_in_radius"], (0, 0), 3, [(1, 2), (3, 0), (3, 1), (0, 3)])
        ok2, r2, _o2, _e2 = _call_fn(ns["find_targets_in_radius"], (2, 2), 1, [(2, 2), (2, 3), (3, 3)])
        if ok1 and ok2 and r1 == [(1, 2), (3, 0), (0, 3)] and r2 == [(2, 2), (2, 3)]:
            return True, "11-8-3 練習通過！"
        return False, "find_targets_in_radius 篩選結果不符預期"

    def _chk_1183_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.8.3", lambda x: "dispatch_taxi" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-3 挑戰題作答（dispatch_taxi）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("dispatch_taxi")):
            return False, f"執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["dispatch_taxi"], (0, 0), [("T2", (2, 2)), ("T1", (1, 3)), ("T3", (5, 0))])
        ok2, r2, _o2, _e2 = _call_fn(ns["dispatch_taxi"], (1, 1), [("A", (10, 10)), ("B", (1, 2))])
        if ok1 and ok2 and tuple(r1) == ("T1", 4) and tuple(r2) == ("B", 1):
            return True, "11-8-3 挑戰通過！"
        return False, "dispatch_taxi 應回傳 (最近且字典序最小之代號, 距離)"

    def _chk_1184_demo():
        c = _find_demo_cell(lambda x: "demo_is_prime" in x["top_names"] and "demo_count_divisors" in x["top_names"])
        if c is None:
            return False, "請執行 11-8-4 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and callable(ns.get("demo_count_divisors")) and isinstance(ns.get("demo_pprms"), list) and 101 in ns["demo_pprms"]:
            ok2, r2, _o, _e = _call_fn(ns["demo_count_divisors"], 36)
            if ok2 and r2 == 9:
                return True, "11-8-4 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1184_fill():
        c = _find_work_cell("# [3] Code 填空題 11.8.4", lambda x: "is_prime" in x["top_names"] and "is_perfect_square" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-4 填空題作答（is_prime / is_perfect_square）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("is_prime")) or not callable(ns.get("is_perfect_square")):
            return False, f"執行錯誤：{err}"
        for n, exp in ((1, False), (2, True), (17, True), (15, False)):
            ok2, r, _o, _e = _call_fn(ns["is_prime"], n)
            if not ok2 or r is not exp:
                return False, f"is_prime({n}) 應回傳 {exp}"
        for n, exp in ((49, True), (50, False), (0, True)):
            ok2, r, _o, _e = _call_fn(ns["is_perfect_square"], n)
            if not ok2 or r is not exp:
                return False, f"is_perfect_square({n}) 應回傳 {exp}"
        return True, "11-8-4 填空通過！"

    def _chk_1184_prac():
        c = _find_work_cell("# [4] Code 練習題 11.8.4", lambda x: "find_special_numbers" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-4 練習題作答（find_special_numbers）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("find_special_numbers")):
            return False, f"執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["find_special_numbers"], 10, 30)
        ok2, r2, _o2, _e2 = _call_fn(ns["find_special_numbers"], 30, 50)
        if ok1 and ok2 and r1 == [11, 23, 29] and r2 == [41, 43, 47]:
            return True, "11-8-4 練習通過！"
        return False, "find_special_numbers 篩選結果不符預期"

    def _chk_1184_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.8.4", lambda x: "find_twin_primes" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-4 挑戰題作答（find_twin_primes）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("find_twin_primes")):
            return False, f"執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["find_twin_primes"], 20)
        ok2, r2, _o2, _e2 = _call_fn(ns["find_twin_primes"], 10)
        if ok1 and ok2 and list(r1) == [(3, 5), (5, 7), (11, 13), (17, 19)] and list(r2) == [(3, 5), (5, 7)]:
            return True, "11-8-4 挑戰通過！"
        return False, "find_twin_primes 回傳之雙胞胎質數對不符預期"

    def _chk_1185_demo():
        c = _find_demo_cell(lambda x: "demo_find_best_power_station" in x["top_names"])
        if c is None:
            return False, "請執行 11-8-5 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_loc") == (1, 0) and ns.get("demo_pwr") == 13:
            return True, "11-8-5 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1185_fill():
        c = _find_work_cell("# [3] Code 填空題 11.8.5", lambda x: "count_valid_shelters" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-5 填空題作答（count_valid_shelters）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("count_valid_shelters")) or ns.get("shlt_cnt") != 2:
            return False, f"請補齊 cap 與 max_d（{err or ns.get('shlt_cnt')}）"
        ok1, r1, _o1, _e1 = _call_fn(ns["count_valid_shelters"], [[7, 4], [2, 5]], (0, 0), 2)
        ok2, r2, _o2, _e2 = _call_fn(ns["count_valid_shelters"], [[4, 6], [8, 9]], (0, 0), 2)
        if ok1 and ok2 and r1 == 3 and r2 == 0:
            return True, "11-8-5 填空通過！"
        return False, "count_valid_shelters 計算結果不符預期"

    def _chk_1185_prac():
        c = _find_work_cell("# [4] Code 練習題 11.8.5", lambda x: "find_max_alert" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-5 練習題作答（find_max_alert）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("find_max_alert")):
            return False, f"執行錯誤：{err}"
        g = [[10, 20, 30], [40, 50, 60], [70, 80, 90]]
        for args, exp in (((g, (1, 1), 1), 80), ((g, (0, 0), 1), 40), ((g, (0, 0), 2), 70)):
            ok2, ret, _o, _e = _call_fn(ns["find_max_alert"], *args)
            if not ok2 or ret != exp:
                return False, f"find_max_alert 中心 {args[1]} 半徑 {args[2]} 應回傳 {exp}"
        return True, "11-8-5 練習通過！"

    def _chk_1185_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.8.5", lambda x: "treasure_hunt" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-5 挑戰題作答（treasure_hunt）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], pre_ns=HELPER_PRE_NS)
        if not ok or not callable(ns.get("treasure_hunt")):
            return False, f"執行錯誤：{err}"
        g = [
            [11, 11, 4, 2],
            [13, 2, 7, 9],
            [5, 101, 8, 3],
            [31, 6, 11, 131],
        ]
        exp_coords = {(0, 1), (0, 3), (1, 2), (2, 1), (2, 3), (3, 2)}
        sig = inspect.signature(ns["treasure_hunt"])
        if len(sig.parameters) == 1:
            ok1, ret, out1, err1 = _call_fn(ns["treasure_hunt"], g)
        else:
            ok1, ret, out1, err1 = _call_fn(ns["treasure_hunt"], g, [])
        if not ok1:
            return False, f"treasure_hunt 執行錯誤：{err1}"
        combined1 = (str(ret) if ret is not None else "") + "\n" + out1
        if not (all(str(coord) in combined1 for coord in exp_coords) and "(0, 0)" not in combined1 and "(1, 1)" not in combined1):
            return False, "treasure_hunt 應找出所有距離奇數之迴文質數寶藏格（且不得含非目標座標）"
        g2 = [[2, 11], [7, 4]]
        if len(sig.parameters) == 1:
            ok2, ret2, out2, err2 = _call_fn(ns["treasure_hunt"], g2)
        else:
            ok2, ret2, out2, err2 = _call_fn(ns["treasure_hunt"], g2, [])
        if not ok2:
            return False, f"treasure_hunt 第二組地圖執行錯誤：{err2}"
        combined2 = (str(ret2) if ret2 is not None else "") + "\n" + out2
        if "(0, 1)" in combined2 and "(1, 0)" in combined2 and "(0, 0)" not in combined2 and "(1, 1)" not in combined2:
            return True, "11-8-5 挑戰通過！"
        return False, "treasure_hunt 第二組地圖篩選結果不符預期（不可寫死答案）"

    def _chk_1186_demo():
        c = _find_demo_cell(lambda x: "run_unit_tests" in x["top_names"])
        if c is None:
            return False, "請執行 11-8-6 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "抓出 BUG" in out:
            return True, "11-8-6 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1186_fill():
        c = _find_work_cell("# [3] Code 填空題 11.8.6", lambda x: "test_in_bound" in x["top_names"] and "in_bound" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-6 填空題作答（test_in_bound / in_bound）"
        ok, ns, out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("test_in_bound")) or "品質完美" not in out:
            return False, f"請補齊 True、True、False、False（{err}）"
        ok2, _r, _o, _e = _call_fn(ns["test_in_bound"])
        if ok2:
            return True, "11-8-6 填空通過！"
        return False, "單獨呼叫 test_in_bound() 未通過斷言"

    def _chk_1186_prac():
        c = _find_work_cell("# [4] Code 練習題 11.8.6", lambda x: "test_gcd" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-6 練習題作答（test_gcd）"
        import math
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("test_gcd")):
            return False, f"執行錯誤：{err}"
        if callable(ns.get("my_gcd")):
            for args, exp in (((12, 18), 6), ((13, 7), 1), ((5, 20), 5)):
                okg, rg, _og, _eg = _call_fn(ns["my_gcd"], *args)
                if not okg or rg != exp:
                    return False, f"my_gcd{args} 應回傳 {exp}"
        sig = inspect.signature(ns["test_gcd"])
        _broken_gcd = lambda a, b: 999
        if len(sig.parameters) == 1:
            okt, _rt, outt, _et = _call_fn(ns["test_gcd"], math.gcd)
            ok_bad, _rb, out_bad, _eb = _call_fn(ns["test_gcd"], _broken_gcd)
        else:
            okt, _rt, outt, _et = _call_fn(ns["test_gcd"])
            had_my = "my_gcd" in ns
            old_my = ns.get("my_gcd")
            had_g = "gcd" in ns
            old_g = ns.get("gcd")
            if had_my:
                ns["my_gcd"] = _broken_gcd
            if had_g:
                ns["gcd"] = _broken_gcd
            try:
                ok_bad, _rb, out_bad, _eb = _call_fn(ns["test_gcd"])
            finally:
                if had_my:
                    ns["my_gcd"] = old_my
                if had_g:
                    ns["gcd"] = old_g
        if not (okt and "GCD 模組驗證完畢" in outt):
            return False, "test_gcd 應驗證三組測資並印出「GCD 模組驗證完畢」"
        if ok_bad and "GCD 模組驗證完畢" in out_bad:
            return False, "test_gcd 未實際斷言驗證被測 GCD 函式（故障注入測試仍誤報通過）"
        return True, "11-8-6 練習通過！"

    def _chk_1186_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.8.6", lambda x: "fixed_prime" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-8-6 挑戰題作答（fixed_prime）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("fixed_prime")):
            return False, f"執行錯誤：{err}"
        for n in (-7, 0, 1, 4, 9, 15, 25):
            ok2, r, _o, _e = _call_fn(ns["fixed_prime"], n)
            if not ok2 or r is not False:
                return False, f"fixed_prime({n}) 應回傳 False"
        for n in (2, 3, 5, 7, 17, 97):
            ok2, r, _o, _e = _call_fn(ns["fixed_prime"], n)
            if not ok2 or r is not True:
                return False, f"fixed_prime({n}) 應回傳 True"
        return True, "11-8-6 挑戰通過！"

    test_cases = [
        ("11-8-1", "範例題", "Top-Down 成績結算範例", 5, _chk_1181_demo, "請執行 11-8-1 範例格", ("demo_avg",)),
        ("11-8-1", "填空題", "電商結帳模組 checkout", 5, _chk_1181_fill, "填入 subtotal 與 discounted", ("checkout",)),
        ("11-8-1", "練習題", "字串清洗流水線 clean_and_format", 5, _chk_1181_prac, "組合 strip_punctuation 與 to_uppercase", ("clean_and_format",)),
        ("11-8-1", "挑戰題", "單詞統計報表 generate_word_report", 5, _chk_1181_chal, "拆解分詞、過濾、頻率統計三子函數", ("generate_word_report",)),
        ("11-8-2", "範例題", "安全網格邊界檢查 demo_in_bound", 4, _chk_1182_demo, "請執行 11-8-2 範例格", ("demo_get_neighbors",)),
        ("11-8-2", "填空題", "八方向雷達 sum_surrounding_8", 4, _chk_1182_fill, "填入 W 與 in_bound", ("sum_8",)),
        ("11-8-2", "練習題", "踩地雷探測 count_adjacent_mines", 4, _chk_1182_prac, "檢查上下左右 4 方向地雷數", ("count_adjacent_mines",)),
        ("11-8-2", "挑戰題", "滑雪滑行距離 skier_slide_distance", 4, _chk_1182_chal, "while 搭配 in_bound 算可前進步數", ("skier_slide_distance",)),
        ("11-8-3", "範例題", "曼哈頓與歐式距離範例", 4, _chk_1183_demo, "請執行 11-8-3 範例格", ("demo_manh",)),
        ("11-8-3", "填空題", "外送總路程 calc_total_trip", 4, _chk_1183_fill, "填入 p1[1] 與 p2[1]", ("total_trip",)),
        ("11-8-3", "練習題", "圓形雷達探測 find_targets_in_radius", 4, _chk_1183_prac, "距離平方 <= radius**2", ("find_targets_in_radius",)),
        ("11-8-3", "挑戰題", "計程車指派 dispatch_taxi", 4, _chk_1183_chal, "挑曼哈頓最近且代號字典序最小", ("dispatch_taxi",)),
        ("11-8-4", "範例題", "數論三大工具函數範例", 4, _chk_1184_demo, "請執行 11-8-4 範例格", ("demo_pprms",)),
        ("11-8-4", "填空題", "質數與完全平方數判定", 4, _chk_1184_fill, "填入 2 與 n", ("is_perfect_square",)),
        ("11-8-4", "練習題", "特殊密碼數字 find_special_numbers", 4, _chk_1184_prac, "質數且各位數和亦為質數", ("find_special_numbers",)),
        ("11-8-4", "挑戰題", "雙胞胎質數 find_twin_primes", 4, _chk_1184_chal, "收集 (p, p+2) 皆為質數之數對", ("find_twin_primes",)),
        ("11-8-5", "範例題", "最強質數基地台綜合範例", 4, _chk_1185_demo, "請執行 11-8-5 範例格", ("demo_loc",)),
        ("11-8-5", "填空題", "庇護所篩選 count_valid_shelters", 4, _chk_1185_fill, "填入 cap 與 max_d", ("shlt_cnt",)),
        ("11-8-5", "練習題", "雷達最高警報點 find_max_alert", 4, _chk_1185_prac, "半徑內合法網格最大值", ("find_max_alert",)),
        ("11-8-5", "挑戰題", "神祕遺跡尋寶 treasure_hunt", 4, _chk_1185_chal, "找出距離奇數之迴文質數寶藏格", ("treasure_hunt",)),
        ("11-8-6", "範例題", "極速單元測試診斷範例", 4, _chk_1186_demo, "請執行 11-8-6 範例格", ("run_unit_tests",)),
        ("11-8-6", "填空題", "邊界測試斷言 test_in_bound", 4, _chk_1186_fill, "填入 True/True/False/False", ("test_in_bound",)),
        ("11-8-6", "練習題", "GCD 單元測試套件 test_gcd", 4, _chk_1186_prac, "驗證三組 GCD 並印出完畢訊息", ("test_gcd",)),
        ("11-8-6", "挑戰題", "修復質數邊界漏洞 fixed_prime", 4, _chk_1186_chal, "修復 n<2 與 int(n**0.5)+1", ("fixed_prime",)),
    ]

    pass_count = 0
    item_results = []
    item_outputs = []

    for uid, qtype, name, pts, fn, hint, watch in test_cases:
        try:
            ok, msg = fn()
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通 Top-Down 模組化拆題與單元測試，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，模組化開發觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 11-8：函數模組化解題實戰：Top-Down 拆題法與輔助函式庫 —— 自動評分報告")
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
        "unit": "11-8",
        "unit_title": "函數模組化解題實戰：Top-Down 拆題法與輔助函式庫",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_11_8.py",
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
auto_grade_unit_11_8()

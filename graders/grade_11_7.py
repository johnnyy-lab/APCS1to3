# ==============================================================================
# 🧪 《PythAPCS123》單元 11-7：樹狀分支遞迴與數論演算法 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_11_7.py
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
NOTEBOOK_FILE = "PythAPCS123_11-7_tree_recursion_and_number_theory.ipynb"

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



def auto_grade_unit_11_7(env=None):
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

    def _is_recursive(tree, fname):
        fnode = _func_def_node(tree, fname)
        if fnode is None:
            return False
        live_body = _prune_dead_stmts(fnode.body)
        for stmt in live_body:
            if _has_call(stmt, fname):
                return True
        return False

    def _run_cell_sandbox_traced(tree, pre_ns=None, step_limit=80000):
        buf = io.StringIO()
        steps = [0]
        call_counts = {}
        seen_exc_types = set()

        def _tracer(frame, event, arg):
            if event == "line":
                steps[0] += 1
                if steps[0] > step_limit:
                    raise RuntimeError("程式執行步數超過上限（可能陷入無窮迴圈）")
            elif event == "call" and frame.f_code.co_filename == "<student>":
                nm = frame.f_code.co_name
                call_counts[nm] = call_counts.get(nm, 0) + 1
            elif event == "exception" and arg:
                seen_exc_types.add(arg[0])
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
            return True, ns, buf.getvalue(), "", steps[0], call_counts, seen_exc_types
        except RecursionError:
            seen_exc_types.add(RecursionError)
            return False, {}, buf.getvalue(), "超出遞迴深度上限", steps[0], call_counts, seen_exc_types
        except Exception as exc:
            return False, {}, buf.getvalue(), f"{type(exc).__name__}: {exc}", steps[0], call_counts, seen_exc_types
        finally:
            sys.settrace(old_trace)
            sys.stdout = old_stdout
            sys.stdin = old_stdin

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
        "# [3] Code 填空題 11.7.1",
        "# [4] Code 練習題 11.7.1",
        "# [5] Code 挑戰題 11.7.1",
        "# [3] Code 填空題 11.7.2",
        "# [4] Code 練習題 11.7.2",
        "# [5] Code 挑戰題 11.7.2",
        "# [3] Code 填空題 11.7.3",
        "# [4] Code 練習題 11.7.3",
        "# [5] Code 挑戰題 11.7.3",
        "# [3] Code 填空題 11.7.4",
        "# [4] Code 練習題 11.7.4",
        "# [5] Code 挑戰題 11.7.4",
        "# [3] Code 填空題 11.7.5",
        "# [4] Code 練習題 11.7.5",
        "# [5] Code 挑戰題 11.7.5",
        "# [3] Code 填空題 11.7.6",
        "# [4] Code 練習題 11.7.6",
        "# [5] Code 挑戰題 11.7.6",
    )

    def _chk_1171_demo():
        c = _find_demo_cell(lambda x: "tree_explore" in x["top_names"])
        if c is None:
            return False, "請執行 11-7-1 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "根節點-左-左" in out and "探索圓滿結束" in out:
            return True, "11-7-1 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1171_fill():
        c = _find_work_cell("# [3] Code 填空題 11.7.1", lambda x: "count_leaves" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-1 填空題作答（count_leaves）"
        if not _is_recursive(c["tree"], "count_leaves"):
            return False, "count_leaves 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("count_leaves")) or ns.get("lvs_cnt") != 8:
            return False, f"請補齊 1 與 depth - 1（{err or ns.get('lvs_cnt')}）"
        for d, exp in ((0, 1), (1, 2), (4, 16)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["count_leaves"], d)
            if not ok2 or ret != exp or (d == 4 and cc2.get("count_leaves", 0) < 10):
                return False, f"count_leaves({d}) 應遞迴回傳 {exp}"
        return True, "11-7-1 填空通過！"

    def _chk_1171_prac():
        c = _find_work_cell("# [4] Code 練習題 11.7.1", lambda x: "branch_shapes" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-1 練習題作答（branch_shapes）"
        if not _is_recursive(c["tree"], "branch_shapes"):
            return False, "branch_shapes 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("branch_shapes")):
            return False, f"執行錯誤：{err}"
        for n, exp in ((0, "#"), (1, "[#|#]"), (2, "[[#|#]|[#|#]]")):
            ok2, _r, o2, _e, cc2 = _call_fn_traced(ns["branch_shapes"], n)
            if not ok2 or o2.strip() != exp or (n == 2 and cc2.get("branch_shapes", 0) < 5):
                return False, f"branch_shapes({n}) 應遞迴輸出 {exp!r}"
        return True, "11-7-1 練習通過！"

    def _chk_1171_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.7.1", lambda x: "tree_coins" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-1 挑戰題作答（tree_coins）"
        if not _is_recursive(c["tree"], "tree_coins"):
            return False, "tree_coins 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("tree_coins")):
            return False, f"執行錯誤：{err}"
        for lv, exp in ((1, 5), (2, 12), (3, 27), (4, 58)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["tree_coins"], lv)
            if not ok2 or ret != exp or (lv == 3 and cc2.get("tree_coins", 0) < 5):
                return False, f"tree_coins({lv}) 應遞迴回傳 {exp}"
        return True, "11-7-1 挑戰通過！"

    def _chk_1172_demo():
        c = _find_demo_cell(lambda x: "demo_fib" in x["top_names"])
        if c is None:
            return False, "請執行 11-7-2 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "F(7) = 13" in out:
            return True, "11-7-2 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1172_fill():
        c = _find_work_cell("# [3] Code 填空題 11.7.2", lambda x: "get_fib" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-2 填空題作答（get_fib）"
        if not _is_recursive(c["tree"], "get_fib"):
            return False, "get_fib 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("get_fib")):
            return False, f"執行錯誤：{err}"
        for n, exp in ((0, 0), (1, 1), (6, 8), (8, 21)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["get_fib"], n)
            if not ok2 or ret != exp or (n == 6 and cc2.get("get_fib", 0) < 10):
                return False, f"get_fib({n}) 應遞迴回傳 {exp}"
        return True, "11-7-2 填空通過！"

    def _chk_1172_prac():
        c = _find_work_cell("# [4] Code 練習題 11.7.2", lambda x: "trib" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-2 練習題作答（trib）"
        if not _is_recursive(c["tree"], "trib"):
            return False, "trib 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("trib")):
            return False, f"執行錯誤：{err}"
        for n, exp in ((0, 0), (1, 1), (2, 1), (3, 2), (4, 4), (5, 7), (6, 13)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["trib"], n)
            if not ok2 or ret != exp or (n == 5 and cc2.get("trib", 0) < 7):
                return False, f"trib({n}) 應遞迴回傳 {exp}"
        return True, "11-7-2 練習通過！"

    def _chk_1172_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.7.2", lambda x: "count_stair_ways" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-2 挑戰題作答（count_stair_ways）"
        if not _is_recursive(c["tree"], "count_stair_ways"):
            return False, "count_stair_ways 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("count_stair_ways")):
            return False, f"執行錯誤：{err}"
        for n, exp in ((1, 1), (2, 2), (3, 3), (4, 5), (5, 8), (6, 13)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["count_stair_ways"], n)
            if not ok2 or ret != exp or (n == 5 and cc2.get("count_stair_ways", 0) < 7):
                return False, f"count_stair_ways({n}) 應遞迴回傳 {exp}"
        return True, "11-7-2 挑戰通過！"

    def _chk_1173_demo():
        c = _find_demo_cell(lambda x: "demo_slow_fib" in x["top_names"] and "demo_fast_loop_fib" in x["top_names"])
        if c is None:
            return False, "請執行 11-7-3 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], step_limit=300000)
        if ok and ns.get("demo_ans50") == 12586269025:
            return True, "11-7-3 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1173_fill():
        c = _find_work_cell("# [3] Code 填空題 11.7.3", lambda x: "memo_fib" in x["top_names"] and "memo" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-3 填空題作答（memo_fib / memo）"
        if not _is_recursive(c["tree"], "memo_fib"):
            return False, "memo_fib 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"], step_limit=200000)
        if not ok or not callable(ns.get("memo_fib")) or not isinstance(ns.get("memo"), dict):
            return False, f"執行錯誤：{err}"
        if ns.get("memo_ans") != 6765 or ns.get("cll_cnt_mm", 9999) > 60:
            return False, f"memo_fib(20) 應得 6765 且呼叫次數 <= 60（目前：{ns.get('cll_cnt_mm')}）"
        ok2, r2, _o2, _e2 = _call_fn(ns["memo_fib"], 30)
        if not (ok2 and r2 == 832040 and 30 in ns["memo"]):
            return False, "memo_fib(30) 應回傳 832040 並寫入 memo[30]"
        ok3, r3, _o3, _e3, cc3 = _call_fn_traced(ns["memo_fib"], 35)
        cnt3 = cc3.get("memo_fib", 0)
        if ok3 and r3 == 9227465 and 35 in ns["memo"] and 2 <= cnt3 <= 75:
            return True, "11-7-3 填空通過！"
        return False, f"memo_fib(35) 應真實記憶化遞迴回傳 9227465（目前呼叫次數：{cnt3}）"

    def _chk_1173_prac():
        c = _find_work_cell("# [4] Code 練習題 11.7.3", lambda x: "count_target_calls" in x["top_names"] and "target_hit" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-3 練習題作答（count_target_calls / target_hit）"
        if not _is_recursive(c["tree"], "count_target_calls"):
            return False, "count_target_calls 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("count_target_calls")):
            return False, f"執行錯誤：{err}"
        ns["target_hit"] = 0
        _call_fn(ns["count_target_calls"], 5, 2)
        if ns.get("target_hit") != 3:
            return False, "計算 F(5) 時 F(2) 應被呼叫 3 次"
        ns["target_hit"] = 0
        _ok2, _r2, _o2, _e2, cc2 = _call_fn_traced(ns["count_target_calls"], 6, 2)
        if ns.get("target_hit") == 5 and cc2.get("count_target_calls", 0) >= 15:
            return True, "11-7-3 練習通過！"
        return False, "計算 F(6) 時 F(2) 應被遞迴呼叫 5 次"

    def _chk_1173_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.7.3", lambda x: "slow_fib" in x["top_names"] and "memo_fib" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-3 挑戰題作答（slow_fib / memo_fib）"
        if not _is_recursive(c["tree"], "slow_fib") or not _is_recursive(c["tree"], "memo_fib"):
            return False, "slow_fib 與 memo_fib 皆必須為遞迴函數"
        ok, ns, out, err = _run_cell_sandbox(c["tree"], step_limit=3000000)
        if not ok or not callable(ns.get("slow_fib")) or not callable(ns.get("memo_fib")):
            return False, f"執行錯誤：{err}"
        ok1, r1, _o1, _e1, cc1 = _call_fn_traced(ns["slow_fib"], 10)
        ok2, r2, _o2, _e2 = _call_fn(ns["memo_fib"], 25)
        ok3, r3, _o3, _e3, cc3 = _call_fn_traced(ns["memo_fib"], 40)
        if ok1 and ok2 and ok3 and r1 == 55 and cc1.get("slow_fib", 0) >= 50 and r2 == 75025 and "75025" in out and r3 == 102334155 and 10 <= cc3.get("memo_fib", 0) <= 100:
            return True, "11-7-3 挑戰通過！"
        return False, "請確認 slow_fib 為樸素遞迴、memo_fib 為記憶化遞迴（n=40 呼叫 <=100 次）並印出對比報表"

    def _chk_1174_demo():
        c = _find_demo_cell(lambda x: "demo_gcd" in x["top_names"] and "demo_lcm" in x["top_names"])
        if c is None:
            return False, "請執行 11-7-4 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_agcd") == 6 and ns.get("demo_alcm") == 36:
            return True, "11-7-4 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1174_fill():
        c = _find_work_cell("# [3] Code 填空題 11.7.4", lambda x: "fast_gcd" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-4 填空題作答（fast_gcd）"
        if not _is_recursive(c["tree"], "fast_gcd"):
            return False, "fast_gcd 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("fast_gcd")):
            return False, f"執行錯誤：{err}"
        for args, exp in (((54, 24), 6), ((17, 13), 1), ((48, 18), 6), ((0, 9), 9)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["fast_gcd"], *args)
            if not ok2 or ret != exp or (args == (54, 24) and cc2.get("fast_gcd", 0) < 3):
                return False, f"fast_gcd{args} 應遞迴回傳 {exp}"
        return True, "11-7-4 填空通過！"

    def _chk_1174_prac():
        c = _find_work_cell("# [4] Code 練習題 11.7.4", lambda x: "simplify_fraction" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-4 練習題作答（simplify_fraction）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("simplify_fraction")):
            return False, f"執行錯誤：{err}"
        for args, exp in (((18, 24), "3/4"), ((35, 7), "5"), ((12, 18), "2/3"), ((7, 13), "7/13"), ((10, 10), "1")):
            ok2, ret, _o, _e = _call_fn(ns["simplify_fraction"], *args)
            if not ok2 or ret != exp:
                return False, f"simplify_fraction{args} 應回傳字串 {exp!r}"
        return True, "11-7-4 練習通過！"

    def _chk_1174_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.7.4", lambda x: "gcd_three" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-4 挑戰題作答（gcd_three）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("gcd_three")):
            return False, f"執行錯誤：{err}"
        for args, exp in (((24, 36, 60), 12), ((15, 25, 35), 5), ((7, 11, 13), 1), ((48, 18, 30), 6)):
            ok2, ret, _o, _e = _call_fn(ns["gcd_three"], *args)
            if not ok2 or ret != exp:
                return False, f"gcd_three{args} 應回傳 {exp}"
        return True, "11-7-4 挑戰通過！"

    def _chk_1175_demo():
        c = _find_demo_cell(lambda x: "demo_fast_power" in x["top_names"])
        if c is None:
            return False, "請執行 11-7-5 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_apow") == 65536 and ns.get("demo_aodd") == 1594323:
            return True, "11-7-5 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1175_fill():
        c = _find_work_cell("# [3] Code 填空題 11.7.5", lambda x: "rec_pow" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-5 填空題作答（rec_pow）"
        if not _is_recursive(c["tree"], "rec_pow"):
            return False, "rec_pow 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("rec_pow")):
            return False, f"執行錯誤：{err}"
        for args, exp in (((5, 4), 625), ((2, 10), 1024), ((3, 0), 1), ((2, 20), 1048576)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["rec_pow"], *args)
            if not ok2 or ret != exp or (args == (2, 20) and cc2.get("rec_pow", 0) < 5):
                return False, f"rec_pow{args} 應遞迴回傳 {exp}"
        return True, "11-7-5 填空通過！"

    def _chk_1175_prac():
        c = _find_work_cell("# [4] Code 練習題 11.7.5", lambda x: "modular_pow" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-5 練習題作答（modular_pow）"
        if not _is_recursive(c["tree"], "modular_pow"):
            return False, "modular_pow 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("modular_pow")):
            return False, f"執行錯誤：{err}"
        big_exp = 10 ** 9
        big_mod = 1000000007
        for args, exp in (((2, 10, 1000), 24), ((3, 7, 100), 87), ((2, 0, 1000), 1), ((2, big_exp, big_mod), pow(2, big_exp, big_mod))):
            ok2, ret, _o, err2, cc2 = _call_fn_traced(ns["modular_pow"], *args)
            if not ok2 or ret != exp or (args[1] == big_exp and cc2.get("modular_pow", 0) < 25):
                return False, f"modular_pow{args} 失敗（需 O(log b) 遞迴快速冪）：{err2 or ret}"
        return True, "11-7-5 練習通過！"

    def _chk_1175_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.7.5", lambda x: _has_ast_type(x["tree"], (ast.For, ast.While)) and "100" in x["unparsed"] and "2" in x["unparsed"])
        if c is None:
            return False, "尚未找到 11-7-5 挑戰題作答（需對比迴圈累乘與遞迴快速冪計算 2^100）"
        live = _prune_dead_tree(c["tree"])
        has_live_loop = _has_ast_type(live, (ast.For, ast.While)) or any(
            isinstance(n, ast.FunctionDef)
            and not _is_recursive(c["tree"], n.name)
            and _has_ast_type(ast.Module(body=_prune_dead_stmts(n.body), type_ignores=[]), (ast.For, ast.While))
            for n in ast.walk(c["tree"])
        )
        if not has_live_loop:
            return False, "請包含實際的傳統迴圈累乘"
        rec_names = {n.name for n in ast.walk(c["tree"]) if isinstance(n, ast.FunctionDef) and _is_recursive(c["tree"], n.name)}
        if not rec_names:
            return False, "請包含遞迴版快速冪函數進行對比"
        ok, _ns, out, err, steps, cell_cc, _exc = _run_cell_sandbox_traced(c["tree"])
        if not ok:
            return False, f"執行錯誤：{err}"
        if steps < 100 or not any(cell_cc.get(nm, 0) >= 6 for nm in rec_names):
            return False, "請確實執行 100 次迴圈累乘並呼叫遞迴快速冪函數（不可放空迴圈或死碼）"
        if "1267650600228229401496703205376" in out or ("100" in out and re.search(r"\b(?:[6-9]|1[0-5])\b", out)):
            return True, "11-7-5 挑戰通過！"
        return False, "請印出 2^100 的計算結果或兩者乘法次數對比"

    def _chk_1176_demo():
        c = _find_demo_cell(lambda x: "demo_factorial_loop" in x["top_names"] and "demo_factorial_rec" in x["top_names"])
        if c is None:
            return False, "請執行 11-7-6 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "720" in out:
            return True, "11-7-6 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1176_fill():
        c = _find_work_cell("# [3] Code 填空題 11.7.6", lambda x: "square_sum_loop" in x["top_names"] and "square_sum_rec" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-6 填空題作答（square_sum_loop / square_sum_rec）"
        lnode = _func_def_node(c["tree"], "square_sum_loop")
        live_loop = ast.Module(body=_prune_dead_stmts(lnode.body), type_ignores=[]) if lnode is not None else None
        if live_loop is None or not _has_ast_type(live_loop, (ast.For, ast.While)):
            return False, "square_sum_loop 必須使用迴圈實作"
        if not _is_recursive(c["tree"], "square_sum_rec"):
            return False, "square_sum_rec 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok:
            return False, f"執行錯誤：{err}"
        for n, exp in ((3, 14), (5, 55), (0, 0)):
            ok1, r1, _o1, _e1 = _call_fn(ns["square_sum_loop"], n)
            ok2, r2, _o2, _e2, cc2 = _call_fn_traced(ns["square_sum_rec"], n)
            if not (ok1 and ok2 and r1 == exp and r2 == exp and (n != 5 or cc2.get("square_sum_rec", 0) >= 5)):
                return False, f"n={n} 時兩者皆應回傳 {exp} 且 square_sum_rec 為真實遞迴"
        return True, "11-7-6 填空通過！"

    def _chk_1176_prac():
        c = _find_work_cell("# [4] Code 練習題 11.7.6", lambda x: "count_steps_loop" in x["top_names"] and "count_steps_rec" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-6 練習題作答（count_steps_loop / count_steps_rec）"
        lnode = _func_def_node(c["tree"], "count_steps_loop")
        live_loop = ast.Module(body=_prune_dead_stmts(lnode.body), type_ignores=[]) if lnode is not None else None
        if live_loop is None or not _has_ast_type(live_loop, (ast.For, ast.While)):
            return False, "count_steps_loop 必須使用迴圈實作"
        if not _is_recursive(c["tree"], "count_steps_rec"):
            return False, "count_steps_rec 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok:
            return False, f"執行錯誤：{err}"
        for n, exp in ((16, 4), (100, 6), (1, 0), (2, 1)):
            ok1, r1, _o1, _e1 = _call_fn(ns["count_steps_loop"], n)
            ok2, r2, _o2, _e2, cc2 = _call_fn_traced(ns["count_steps_rec"], n)
            if not (ok1 and ok2 and r1 == exp and r2 == exp and (n != 100 or cc2.get("count_steps_rec", 0) >= 6)):
                return False, f"n={n} 時兩者折半次數皆應為 {exp} 且 count_steps_rec 為真實遞迴"
        return True, "11-7-6 練習通過！"

    def _chk_1176_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.7.6", lambda x: "algorithm_advisor" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-7-6 挑戰題作答（algorithm_advisor）"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("algorithm_advisor")):
            return False, f"執行錯誤：{err}"
        for args, kw in (
            (("linear", 2000), "迴圈"),
            (("linear", 100), "迴圈"),
            (("tree", 10), "遞迴"),
            (("divide_and_conquer", 100000), "遞迴"),
        ):
            ok2, ret, _o, _e = _call_fn(ns["algorithm_advisor"], *args)
            if not ok2 or kw not in str(ret):
                return False, f"algorithm_advisor{args} 回傳建議應包含「{kw}」"
        return True, "11-7-6 挑戰通過！"

    test_cases = [
        ("11-7-1", "範例題", "雙分支展開樹 tree_explore", 5, _chk_1171_demo, "請執行 11-7-1 範例格", ("tree_explore",)),
        ("11-7-1", "填空題", "二元樹葉節點 count_leaves", 5, _chk_1171_fill, "填入 1 與 depth - 1", ("lvs_cnt",)),
        ("11-7-1", "練習題", "對稱符號樹 branch_shapes", 5, _chk_1171_prac, "遞迴印出 [[#|#]|[#|#]]", ("branch_shapes",)),
        ("11-7-1", "挑戰題", "金幣累加樹 tree_coins", 5, _chk_1171_chal, "level==1 回傳 5 否則 level+2*子樹", ("tree_coins",)),
        ("11-7-2", "範例題", "樸素費氏數列 demo_fib", 4, _chk_1172_demo, "請執行 11-7-2 範例格", ("demo_fib",)),
        ("11-7-2", "填空題", "經典費氏數列 get_fib", 4, _chk_1172_fill, "填入 0、1 與 n - 2", ("fib_val",)),
        ("11-7-2", "練習題", "三分支變形數列 trib", 4, _chk_1172_prac, "回傳前三項總和", ("trib",)),
        ("11-7-2", "挑戰題", "爬樓梯遞迴 count_stair_ways", 4, _chk_1172_chal, "n==1 回傳 1, n==2 回傳 2", ("count_stair_ways",)),
        ("11-7-3", "範例題", "呼叫次數爆炸對照範例", 4, _chk_1173_demo, "請執行 11-7-3 範例格", ("demo_ans50",)),
        ("11-7-3", "填空題", "記憶化查表 memo_fib", 4, _chk_1173_fill, "填入 n 與 fib_val", ("cll_cnt_mm",)),
        ("11-7-3", "練習題", "重複呼叫統計 count_target_calls", 4, _chk_1173_prac, "統計計算 F(n) 時 F(target) 次數", ("target_hit",)),
        ("11-7-3", "挑戰題", "樸素 vs 記憶化效能對比", 4, _chk_1173_chal, "對比 slow_fib 與 memo_fib(25)", ("memo_fib",)),
        ("11-7-4", "範例題", "歐幾里得輾轉相除 demo_gcd", 4, _chk_1174_demo, "請執行 11-7-4 範例格", ("demo_agcd",)),
        ("11-7-4", "填空題", "一行流 fast_gcd", 4, _chk_1174_fill, "填入 0 與 b", ("fast_gcd",)),
        ("11-7-4", "練習題", "分數約分化簡 simplify_fraction", 4, _chk_1174_prac, "回傳最簡分數或整數字串", ("simplify_fraction",)),
        ("11-7-4", "挑戰題", "三數最大公因數 gcd_three", 4, _chk_1174_chal, "gcd(gcd(a, b), c)", ("gcd_three",)),
        ("11-7-5", "範例題", "遞迴快速冪 demo_fast_power", 4, _chk_1175_demo, "請執行 11-7-5 範例格", ("demo_apow",)),
        ("11-7-5", "填空題", "快速冪折半平方 rec_pow", 4, _chk_1175_fill, "填入 1、2 與 half", ("pow_val",)),
        ("11-7-5", "練習題", "取模快速冪 modular_pow", 4, _chk_1175_prac, "O(log b) 每次取模防溢位", ("modular_pow",)),
        ("11-7-5", "挑戰題", "快速冪 vs 累乘對比 2^100", 4, _chk_1175_chal, "比較兩者乘法次數與結果", ()),
        ("11-7-6", "範例題", "階乘雙思維對照範例", 4, _chk_1176_demo, "請執行 11-7-6 範例格", ("demo_tval",)),
        ("11-7-6", "填空題", "平方和 square_sum_loop / rec", 4, _chk_1176_fill, "填入 i 與 n - 1", ("square_sum_rec",)),
        ("11-7-6", "練習題", "折半步數 count_steps_loop / rec", 4, _chk_1176_prac, "迴圈與遞迴實作折半計數", ("count_steps_rec",)),
        ("11-7-6", "挑戰題", "演算法選型診斷 algorithm_advisor", 4, _chk_1176_chal, "依類型與規模給建議", ("algorithm_advisor",)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通樹狀遞迴、記憶化與數論分治演算法，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，分治與記憶化觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 11-7：樹狀分支遞迴與數論演算法 —— 自動評分報告")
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
        "unit": "11-7",
        "unit_title": "樹狀分支遞迴與數論演算法",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_11_7.py",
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
auto_grade_unit_11_7()

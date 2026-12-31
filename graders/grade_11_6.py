# ==============================================================================
# 🧪 《PythAPCS123》單元 11-6：線性遞迴：呼叫堆疊展開與終止條件 —— 官方智慧評分與日誌記錄器
# 存放位置：web/graders/grade_11_6.py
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
NOTEBOOK_FILE = "PythAPCS123_11-6_linear_recursion_and_call_stack.ipynb"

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



def auto_grade_unit_11_6(env=None):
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

    def _prune_dead_stmts(stmts, called_funcs=None):
        out = []
        for s in stmts:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if called_funcs is not None and s.name in called_funcs:
                    ns = copy.copy(s)
                    ns.body = _prune_dead_stmts(s.body, called_funcs)
                    out.append(ns)
                continue
            if isinstance(s, ast.ClassDef):
                continue
            if isinstance(s, ast.If):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse, called_funcs))
                    continue
                if _is_static_true(s.test):
                    out.extend(_prune_dead_stmts(s.body, called_funcs))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, called_funcs)
                ns.orelse = _prune_dead_stmts(s.orelse, called_funcs)
                out.append(ns)
                continue
            if isinstance(s, ast.While):
                if _is_static_false(s.test):
                    out.extend(_prune_dead_stmts(s.orelse, called_funcs))
                    continue
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, called_funcs)
                ns.orelse = _prune_dead_stmts(s.orelse, called_funcs)
                out.append(ns)
                continue
            if isinstance(s, (ast.For, ast.AsyncFor)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, called_funcs)
                ns.orelse = _prune_dead_stmts(s.orelse, called_funcs)
                out.append(ns)
                continue
            if isinstance(s, (ast.With, ast.AsyncWith)):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, called_funcs)
                out.append(ns)
                continue
            if isinstance(s, ast.Try):
                ns = copy.copy(s)
                ns.body = _prune_dead_stmts(s.body, called_funcs)
                ns.orelse = _prune_dead_stmts(s.orelse, called_funcs)
                ns.finalbody = _prune_dead_stmts(s.finalbody, called_funcs)
                ns.handlers = []
                for h in s.handlers:
                    nh = copy.copy(h)
                    nh.body = _prune_dead_stmts(h.body, called_funcs)
                    ns.handlers.append(nh)
                out.append(ns)
                continue
            out.append(s)
        return out

    def _prune_dead_tree(tree, called_funcs=None):
        return ast.Module(body=_prune_dead_stmts(tree.body, called_funcs), type_ignores=[])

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
        "# [3] Code 填空題 11.6.1",
        "# [4] Code 練習題 11.6.1",
        "# [5] Code 挑戰題 11.6.1",
        "# [3] Code 填空題 11.6.2",
        "# [4] Code 練習題 11.6.2",
        "# [5] Code 挑戰題 11.6.2",
        "# [3] Code 填空題 11.6.3",
        "# [4] Code 練習題 11.6.3",
        "# [5] Code 挑戰題 11.6.3",
        "# [3] Code 填空題 11.6.4",
        "# [4] Code 練習題 11.6.4",
        "# [5] Code 挑戰題 11.6.4",
        "# [3] Code 填空題 11.6.5",
        "# [4] Code 練習題 11.6.5",
        "# [5] Code 挑戰題 11.6.5",
        "# [3] Code 填空題 11.6.6",
        "# [4] Code 練習題 11.6.6",
        "# [5] Code 挑戰題 11.6.6",
    )

    def _chk_1161_demo():
        c = _find_demo_cell(lambda x: "countdown" in x["top_names"])
        if c is None:
            return False, "請執行 11-6-1 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "火箭發射" in out and "折返中" in out:
            return True, "11-6-1 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1161_fill():
        c = _find_work_cell("# [3] Code 填空題 11.6.1", lambda x: "rec_count" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-1 填空題作答（rec_count）"
        if not _is_recursive(c["tree"], "rec_count"):
            return False, "rec_count 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("rec_count")):
            return False, f"執行錯誤：{err}"
        ok1, _r1, o1, _e1, cc1 = _call_fn_traced(ns["rec_count"], 3)
        ok2, _r2, o2, _e2 = _call_fn(ns["rec_count"], 0)
        lines1 = _nonempty_lines(o1)
        if ok1 and ok2 and cc1.get("rec_count", 0) >= 4 and len(lines1) == 4 and "3" in lines1[0] and "2" in lines1[1] and "1" in lines1[2] and "報數完畢" in lines1[3] and "報數完畢" in o2 and "1" not in o2:
            return True, "11-6-1 填空通過！"
        return False, "rec_count(3)/(0) 遞迴報數輸出或遞迴次數不符預期"

    def _chk_1161_prac():
        c = _find_work_cell("# [4] Code 練習題 11.6.1", lambda x: "rec_cheer" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-1 練習題作答（rec_cheer）"
        if not _is_recursive(c["tree"], "rec_cheer"):
            return False, "rec_cheer 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("rec_cheer")):
            return False, f"執行錯誤：{err}"
        ok1, _r1, o1, _e1, cc1 = _call_fn_traced(ns["rec_cheer"], 3)
        ok2, _r2, o2, _e2 = _call_fn(ns["rec_cheer"], 1)
        l1, l2 = _nonempty_lines(o1), _nonempty_lines(o2)
        if ok1 and ok2 and cc1.get("rec_cheer", 0) >= 4 and len(l1) == 4 and "3" in l1[0] and "2" in l1[1] and "1" in l1[2] and "衝向終點" in l1[3] and len(l2) == 2 and "1" in l2[0] and "衝向終點" in l2[1]:
            return True, "11-6-1 練習通過！"
        return False, "rec_cheer(3)/(1) 輸出或遞迴次數不符預期"

    def _chk_1161_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.6.1", lambda x: "climb_stairs" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-1 挑戰題作答（climb_stairs）"
        if not _is_recursive(c["tree"], "climb_stairs"):
            return False, "climb_stairs 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("climb_stairs")):
            return False, f"執行錯誤：{err}"
        ok1, _r1, o1, _e1, cc1 = _call_fn_traced(ns["climb_stairs"], 1, 3)
        l1 = _nonempty_lines(o1)
        if ok1 and cc1.get("climb_stairs", 0) >= 4 and len(l1) == 4 and "1" in l1[0] and "2" in l1[1] and "3" in l1[2] and "登頂" in l1[3]:
            return True, "11-6-1 挑戰通過！"
        return False, "climb_stairs(1, 3) 應遞迴輸出 1、2、3 階與登頂訊息"

    def _chk_1162_demo():
        c = _find_demo_cell(lambda x: "explore_cave" in x["top_names"])
        if c is None:
            return False, "請執行 11-6-2 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "入洞 Push" in out and "神祕水晶" in out and "出洞 Pop" in out:
            return True, "11-6-2 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1162_fill():
        c = _find_work_cell("# [3] Code 填空題 11.6.2", lambda x: "mirror_box" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-2 填空題作答（mirror_box）"
        if not _is_recursive(c["tree"], "mirror_box"):
            return False, "mirror_box 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("mirror_box")):
            return False, f"執行錯誤：{err}"
        ok1, _r1, o1, _e1, cc1 = _call_fn_traced(ns["mirror_box"], 4)
        ok2, _r2, o2, _e2 = _call_fn(ns["mirror_box"], 2)
        if ok1 and ok2 and cc1.get("mirror_box", 0) >= 5 and o1.strip() == ">>>>[核心]<<<<" and o2.strip() == ">>[核心]<<":
            return True, "11-6-2 填空通過！"
        return False, "mirror_box(4)/(2) 鏡像輸出或遞迴次數不符預期"

    def _chk_1162_prac():
        c = _find_work_cell("# [4] Code 練習題 11.6.2", lambda x: "nested_brackets" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-2 練習題作答（nested_brackets）"
        if not _is_recursive(c["tree"], "nested_brackets"):
            return False, "nested_brackets 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("nested_brackets")):
            return False, f"執行錯誤：{err}"
        for k, exp in ((3, "(((點)))"), (1, "(點)"), (0, "點")):
            ok2, _r, o2, _e, cc2 = _call_fn_traced(ns["nested_brackets"], k)
            if not ok2 or o2.strip() != exp or (k == 3 and cc2.get("nested_brackets", 0) < 4):
                return False, f"nested_brackets({k}) 應遞迴輸出 {exp!r}"
        return True, "11-6-2 練習通過！"

    def _chk_1162_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.6.2", lambda x: "doll_tracker" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-2 挑戰題作答（doll_tracker）"
        if not _is_recursive(c["tree"], "doll_tracker"):
            return False, "doll_tracker 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("doll_tracker")):
            return False, f"執行錯誤：{err}"
        ok1, _r1, o1, _e1, cc1 = _call_fn_traced(ns["doll_tracker"], 3)
        if not ok1 or cc1.get("doll_tracker", 0) < 3 or "小金人" not in o1:
            return False, "doll_tracker(3) 應真實遞迴且輸出包含「小金人」"
        mid = o1.find("小金人")
        before, after = o1[:mid], o1[mid:]
        if 0 <= before.find("3") < before.find("2") and 0 <= after.find("2") < after.find("3"):
            return True, "11-6-2 挑戰通過！"
        return False, "doll_tracker(3) 去程與回程順序應對稱（去程 3→2→小金人→回程 2→3）"

    def _chk_1163_demo():
        c = _find_demo_cell(lambda x: "safe_countdown" in x["top_names"])
        if c is None:
            return False, "請執行 11-6-3 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "安全著陸" in out:
            return True, "11-6-3 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1163_fill():
        c = _find_work_cell("# [3] Code 填空題 11.6.3", lambda x: "count_halves" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-3 填空題作答（count_halves）"
        if not _is_recursive(c["tree"], "count_halves"):
            return False, "count_halves 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("count_halves")):
            return False, f"執行錯誤：{err}"
        ok1, _r1, o1, _e1, cc1 = _call_fn_traced(ns["count_halves"], 16)
        ok2, _r2, o2, _e2 = _call_fn(ns["count_halves"], 0)
        if ok1 and ok2 and cc1.get("count_halves", 0) >= 5 and "16 -> 減半為 8" in o1 and "8 -> 減半為 4" in o1 and "4 -> 減半為 2" in o1 and "2 -> 減半為 1" in o1 and "煞車停止" in o1 and "煞車停止" in o2:
            return True, "11-6-3 填空通過！"
        return False, "count_halves(16)/(0) 減半追蹤或煞車輸出不符預期"

    def _chk_1163_prac():
        c = _find_work_cell("# [4] Code 練習題 11.6.3", lambda x: "subtract_step" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-3 練習題作答（subtract_step）"
        if not _is_recursive(c["tree"], "subtract_step"):
            return False, "subtract_step 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("subtract_step")):
            return False, f"執行錯誤：{err}"
        ok1, _r1, o1, _e1, cc1 = _call_fn_traced(ns["subtract_step"], 7, 3)
        ok2, _r2, o2, _e2 = _call_fn(ns["subtract_step"], 4, 2)
        if ok1 and ok2 and cc1.get("subtract_step", 0) >= 4 and all(s in o1 for s in ("7", "4", "1", "-2", "煞車")) and all(s in o2 for s in ("4", "2", "0", "煞車")):
            return True, "11-6-3 練習通過！"
        return False, "subtract_step(7,3)/(4,2) 遞迴減法或煞車輸出不符預期"

    def _chk_1163_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.6.3", lambda x: "rec_mod" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-3 挑戰題作答（rec_mod）"
        fnode = _func_def_node(c["tree"], "rec_mod")
        if fnode is None or not _is_recursive(c["tree"], "rec_mod"):
            return False, "rec_mod 必須遞迴呼叫自己"
        if _has_ast_type(fnode, (ast.Mod, ast.FloorDiv, ast.Div)) or _has_call(fnode, "divmod"):
            return False, "rec_mod 嚴禁使用 %、//、/ 或 divmod()，請用減法與遞迴實作"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("rec_mod")):
            return False, f"執行錯誤：{err}"
        for args, exp in (((17, 5), 2), ((24, 6), 0), ((3, 7), 3), ((29, 4), 1)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["rec_mod"], *args)
            if not ok2 or ret != exp or (args == (17, 5) and cc2.get("rec_mod", 0) < 4):
                return False, f"rec_mod{args} 應遞迴回傳 {exp}"
        return True, "11-6-3 挑戰通過！"

    def _chk_1164_demo():
        c = _find_demo_cell(lambda x: "demo_factorial" in x["top_names"] and "demo_sum_1_to_n" in x["top_names"])
        if c is None:
            return False, "請執行 11-6-4 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_afct") == 24 and ns.get("demo_asum") == 15:
            return True, "11-6-4 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1164_fill():
        c = _find_work_cell("# [3] Code 填空題 11.6.4", lambda x: "power_of_two" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-4 填空題作答（power_of_two）"
        if not _is_recursive(c["tree"], "power_of_two"):
            return False, "power_of_two 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("power_of_two")):
            return False, f"執行錯誤：{err}"
        for n, exp in ((0, 1), (5, 32), (8, 256)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["power_of_two"], n)
            if not ok2 or ret != exp or (n == 5 and cc2.get("power_of_two", 0) < 5):
                return False, f"power_of_two({n}) 應遞迴回傳 {exp}"
        return True, "11-6-4 填空通過！"

    def _chk_1164_prac():
        c = _find_work_cell("# [4] Code 練習題 11.6.4", lambda x: "sum_odd" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-4 練習題作答（sum_odd）"
        if not _is_recursive(c["tree"], "sum_odd"):
            return False, "sum_odd 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("sum_odd")):
            return False, f"執行錯誤：{err}"
        for n, exp in ((5, 9), (6, 9), (4, 4), (1, 1), (0, 0)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["sum_odd"], n)
            if not ok2 or ret != exp or (n == 5 and cc2.get("sum_odd", 0) < 3):
                return False, f"sum_odd({n}) 應遞迴回傳小於等於 {n} 之正奇數和 {exp}"
        return True, "11-6-4 練習通過！"

    def _chk_1164_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.6.4", lambda x: "geometric_series" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-4 挑戰題作答（geometric_series）"
        if not _is_recursive(c["tree"], "geometric_series"):
            return False, "geometric_series 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("geometric_series")):
            return False, f"執行錯誤：{err}"
        for args, exp in (((3, 2, 4), 45), ((5, 3, 1), 5), ((2, 3, 3), 26)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["geometric_series"], *args)
            if not ok2 or ret != exp or (args == (3, 2, 4) and cc2.get("geometric_series", 0) < 4):
                return False, f"geometric_series{args} 應遞迴回傳 {exp}"
        return True, "11-6-4 挑戰通過！"

    def _chk_1165_demo():
        c = _find_demo_cell(lambda x: "demo_reverse_string" in x["top_names"] and "demo_is_palindrome_rec" in x["top_names"])
        if c is None:
            return False, "請執行 11-6-5 範例格"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if ok and ns.get("demo_rw116") == "nohtyp":
            return True, "11-6-5 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1165_fill():
        c = _find_work_cell("# [3] Code 填空題 11.6.5", lambda x: "rec_sum_list" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-5 填空題作答（rec_sum_list）"
        if not _is_recursive(c["tree"], "rec_sum_list"):
            return False, "rec_sum_list 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("rec_sum_list")):
            return False, f"執行錯誤：{err}"
        for arr, exp in (([3, 1, 4, 1, 5], 14), ([], 0), ([10, -3, 2], 9)):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["rec_sum_list"], arr)
            if not ok2 or ret != exp or (arr == [3, 1, 4, 1, 5] and cc2.get("rec_sum_list", 0) < 5):
                return False, f"rec_sum_list({arr}) 應遞迴回傳 {exp}"
        return True, "11-6-5 填空通過！"

    def _chk_1165_prac():
        c = _find_work_cell("# [4] Code 練習題 11.6.5", lambda x: "insert_hyphens" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-5 練習題作答（insert_hyphens）"
        if not _is_recursive(c["tree"], "insert_hyphens"):
            return False, "insert_hyphens 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("insert_hyphens")):
            return False, f"執行錯誤：{err}"
        for s, exp in (("APCS", "A-P-C-S"), ("GO", "G-O"), ("X", "X"), ("", "")):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["insert_hyphens"], s)
            if not ok2 or ret != exp or (s == "APCS" and cc2.get("insert_hyphens", 0) < 4):
                return False, f"insert_hyphens({s!r}) 應遞迴回傳 {exp!r}"
        return True, "11-6-5 練習通過！"

    def _chk_1165_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.6.5", lambda x: "remove_vowels" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-5 挑戰題作答（remove_vowels）"
        if not _is_recursive(c["tree"], "remove_vowels"):
            return False, "remove_vowels 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("remove_vowels")):
            return False, f"執行錯誤：{err}"
        for s, exp in (("Beautiful Python", "Btfl Pythn"), ("AEIOUxyz", "xyz"), ("", ""), ("apple", "ppl")):
            ok2, ret, _o, _e, cc2 = _call_fn_traced(ns["remove_vowels"], s)
            if not ok2 or ret != exp or (s == "Beautiful Python" and cc2.get("remove_vowels", 0) < 10):
                return False, f"remove_vowels({s!r}) 應遞迴回傳 {exp!r}"
        return True, "11-6-5 挑戰通過！"

    def _chk_1166_demo():
        c = _find_demo_cell(lambda x: "demo_dive_too_deep" in x["top_names"])
        if c is None:
            return False, "請執行 11-6-6 範例格"
        ok, _ns, out, err = _run_cell_sandbox(c["tree"])
        if ok and "成功攔截異常" in out:
            return True, "11-6-6 範例已執行通過！"
        return False, f"範例執行結果不符預期（{err}）"

    def _chk_1166_fill():
        c = _find_work_cell("# [3] Code 填空題 11.6.6", lambda x: "safe_dive" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-6 填空題作答（safe_dive）"
        if not _is_recursive(c["tree"], "safe_dive"):
            return False, "safe_dive 必須遞迴呼叫自己"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("safe_dive")) or ns.get("fnl_dpth") != 10:
            return False, f"請補齊 max_safe_depth 與 depth + 1（{err or ns.get('fnl_dpth')}）"
        ok1, r1, _o1, _e1, cc1 = _call_fn_traced(ns["safe_dive"], 0, 5)
        ok2, r2, _o2, _e2 = _call_fn(ns["safe_dive"], 3, 3)
        if ok1 and ok2 and cc1.get("safe_dive", 0) >= 5 and r1 == 5 and r2 == 3:
            return True, "11-6-6 填空通過！"
        return False, "safe_dive 回傳深度或遞迴次數不符預期"

    def _chk_1166_prac():
        c = _find_work_cell("# [4] Code 練習題 11.6.6", lambda x: "safe_rec_sum" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-6 練習題作答（safe_rec_sum）"
        has_any_rec = any(
            isinstance(n, ast.FunctionDef) and _is_recursive(c["tree"], n.name)
            for n in ast.walk(c["tree"])
        )
        if not has_any_rec:
            return False, "safe_rec_sum 需包含遞迴計算邏輯"
        ok, ns, _out, err = _run_cell_sandbox(c["tree"])
        if not ok or not callable(ns.get("safe_rec_sum")):
            return False, f"執行錯誤：{err}"
        ok1, r1, _o1, _e1 = _call_fn(ns["safe_rec_sum"], 100, 500)
        ok2, r2, _o2, _e2, cc2 = _call_fn_traced(ns["safe_rec_sum"], 10)
        ok3, r3, o3, _e3 = _call_fn(ns["safe_rec_sum"], 1200, 500)
        ok4, r4, _o4, _e4 = _call_fn(ns["safe_rec_sum"], 600)
        if ok1 and ok2 and ok3 and ok4 and sum(cc2.values()) >= 10 and r1 == 5050 and r2 == 55 and r3 == -1 and "警告" in o3 and r4 == -1:
            return True, "11-6-6 練習通過！"
        return False, "safe_rec_sum 須真實遞迴計算，且回傳結果或超過門檻警告不符預期"

    def _chk_1166_chal():
        c = _find_work_cell("# [5] Code 挑戰題 11.6.6", lambda x: "loop_sum" in x["top_names"] and "rec_sum" in x["top_names"])
        if c is None:
            return False, "尚未找到 11-6-6 挑戰題作答（loop_sum / rec_sum）"
        lnode = _func_def_node(c["tree"], "loop_sum")
        live_loop = ast.Module(body=_prune_dead_stmts(lnode.body), type_ignores=[]) if lnode is not None else None
        if live_loop is None or not _has_ast_type(live_loop, (ast.For, ast.While)):
            return False, "loop_sum 必須使用 for/while 迴圈實作"
        if not _is_recursive(c["tree"], "rec_sum"):
            return False, "rec_sum 必須使用遞迴實作"
        ok, ns, _out, err, _steps, cell_cc, seen_exc = _run_cell_sandbox_traced(c["tree"])
        if not ok or not callable(ns.get("loop_sum")) or not callable(ns.get("rec_sum")):
            return False, f"執行錯誤：{err}"
        called = {k for k, v in cell_cc.items() if v >= 1}
        live = _prune_dead_tree(c["tree"], called_funcs=called)
        if not _has_ast_type(live, ast.Try):
            return False, "請在模組層或實際執行的函數中使用 try-except 捕捉 rec_sum(2000) 觸發的 RecursionError（勿置於 if False 等死碼）"
        if RecursionError not in seen_exc and cell_cc.get("rec_sum", 0) < 500:
            return False, "主程式執行時必須實際觸發並捕捉 RecursionError（如呼叫 rec_sum(2000)）"
        ok1, r1, _o1, _e1 = _call_fn(ns["loop_sum"], 100)
        ok2, r2, _o2, _e2 = _call_fn(ns["loop_sum"], 2000)
        ok3, r3, _o3, _e3, cc3 = _call_fn_traced(ns["rec_sum"], 100)
        if ok1 and ok2 and ok3 and cc3.get("rec_sum", 0) >= 50 and r1 == 5050 and r2 == 2001000 and r3 == 5050:
            return True, "11-6-6 挑戰通過！"
        return False, "loop_sum 或 rec_sum 計算結果或遞迴次數不符預期"

    test_cases = [
        ("11-6-1", "範例題", "遞迴倒數計時器 countdown", 5, _chk_1161_demo, "請執行 11-6-1 範例格", ("countdown",)),
        ("11-6-1", "填空題", "遞迴報數小精靈 rec_count", 5, _chk_1161_fill, "填入 return 與 n - 1", ("rec_count",)),
        ("11-6-1", "練習題", "遞迴加油打氣機 rec_cheer", 5, _chk_1161_prac, "遞迴印出加油訊息", ("rec_cheer",)),
        ("11-6-1", "挑戰題", "遞迴爬樓梯打卡 climb_stairs", 5, _chk_1161_chal, "從 current_step 遞迴登頂", ("climb_stairs",)),
        ("11-6-2", "範例題", "Call Stack 對稱印記 explore_cave", 4, _chk_1162_demo, "請執行 11-6-2 範例格", ("explore_cave",)),
        ("11-6-2", "填空題", "鏡像輸出 mirror_box", 4, _chk_1162_fill, "填入 n - 1 輸出 >>>>[核心]<<<<", ("mirror_box",)),
        ("11-6-2", "練習題", "遞迴括號生成器 nested_brackets", 4, _chk_1162_prac, "對稱輸出 (((點)))", ("nested_brackets",)),
        ("11-6-2", "挑戰題", "俄羅斯套娃追蹤 doll_tracker", 4, _chk_1162_chal, "去程拆解、中心小金人、回程蓋緊", ("doll_tracker",)),
        ("11-6-3", "範例題", "防禦性煞車皮 safe_countdown", 4, _chk_1163_demo, "請執行 11-6-3 範例格", ("safe_countdown",)),
        ("11-6-3", "填空題", "減半計數器 count_halves", 4, _chk_1163_fill, "填入 1 與 n // 2", ("count_halves",)),
        ("11-6-3", "練習題", "安全減法遞迴 subtract_step", 4, _chk_1163_prac, "n <= 0 時煞車停止", ("subtract_step",)),
        ("11-6-3", "挑戰題", "純減法遞迴求餘數 rec_mod", 4, _chk_1163_chal, "禁用 % 與 //，遞迴減 b", ("rec_mod",)),
        ("11-6-4", "範例題", "階乘與累加遞迴範例", 4, _chk_1164_demo, "請執行 11-6-4 範例格", ("demo_afct",)),
        ("11-6-4", "填空題", "遞迴 2 的次方 power_of_two", 4, _chk_1164_fill, "填入 1 與 n - 1", ("power_val",)),
        ("11-6-4", "練習題", "連續奇數總和 sum_odd", 4, _chk_1164_prac, "遞迴計算 <= n 的正奇數和", ("sum_odd",)),
        ("11-6-4", "挑戰題", "等比數列總和 geometric_series", 4, _chk_1164_chal, "遞迴計算首項 a 公比 r 前 n 項和", ("geometric_series",)),
        ("11-6-5", "範例題", "字串反轉與迴文遞迴範例", 4, _chk_1165_demo, "請執行 11-6-5 範例格", ("demo_rw116",)),
        ("11-6-5", "填空題", "串列遞迴加總 rec_sum_list", 4, _chk_1165_fill, "填入 0 與 arr[1:]", ("tot116",)),
        ("11-6-5", "練習題", "插入連字號 insert_hyphens", 4, _chk_1165_prac, "遞迴在字元間插入 '-'", ("insert_hyphens",)),
        ("11-6-5", "挑戰題", "遞迴去除母音 remove_vowels", 4, _chk_1165_chal, "遞迴剔除大小寫母音", ("remove_vowels",)),
        ("11-6-6", "範例題", "遞迴上限與 RecursionError 範例", 4, _chk_1166_demo, "請執行 11-6-6 範例格", ("demo_clmt",)),
        ("11-6-6", "填空題", "安全深度下潛 safe_dive", 4, _chk_1166_fill, "填入 max_safe_depth 與 depth + 1", ("fnl_dpth",)),
        ("11-6-6", "練習題", "安全門檻累加 safe_rec_sum", 4, _chk_1166_prac, "超過 limit 印警告並回傳 -1", ("safe_rec_sum",)),
        ("11-6-6", "挑戰題", "遞迴 vs 迴圈對抗 loop_sum / rec_sum", 4, _chk_1166_chal, "實作兩函數並捕捉 RecursionError", ("loop_sum",)),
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
        badge = "🏆 傳奇大師（金牌徽章 🥇）—— 徹底精通線性遞迴、呼叫堆疊與防禦性煞車，考場零 WA！"
    elif total_score >= 80:
        badge = "🥈 卓越冒險者（銀牌徽章 🥈）—— 表現極佳，遞迴觀念清晰扎實！"
    elif total_score >= 60:
        badge = "🥉 扎根學徒（銅牌徽章 🥉）—— 基礎已建立，請針對紅叉題目稍作微調！"
    else:
        badge = "🌱 潛力新星 —— 請確認上方各題目是否都已按下播放鍵 ▶ 執行作答喔！"

    print("=" * 72)
    print(" 📊 《PythAPCS123》單元 11-6：線性遞迴：呼叫堆疊展開與終止條件 —— 自動評分報告")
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
        "unit": "11-6",
        "unit_title": "線性遞迴：呼叫堆疊展開與終止條件",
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
        "grader_source": os.environ.get("GRADER_SOURCE", "").strip() or "web/graders/grade_11_6.py",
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
auto_grade_unit_11_6()
